"""
ui/schedule_window.py  ─  모달리스, 실시간 갱신
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QPushButton, QTabWidget, QWidget, QMenu
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QGuiApplication, QKeySequence, QShortcut

from game_engine import get_schedule, get_player, get_state
from database import get_conn

# [2026-08 신설, 신민용 리포트: "경기 일정에서 팀명 복사하면 국기/국가까지
# 같이 복사된다"] ui/world_browser_window.py의 _CLEAN_TEXT_ROLE +
# _enable_plain_copy와 완전히 동일한 패턴 — 화면엔 국기/팀명/국가를 같이
# 보여주되, 복사는 팀명(또는 국가명)만 되게 한다. 두 파일이 서로 import하는
# 관계가 아니라(순환 참조 방지) 여기 schedule_window.py에도 동일하게
# 복제해서 둔다.
_CLEAN_TEXT_ROLE = Qt.ItemDataRole.UserRole + 50


def _enable_plain_copy(tbl):
    """이 테이블 셀을 우클릭(복사) 또는 Ctrl+C 하면, 화면에 보이는
    장식(국기·국가)이 아니라 _CLEAN_TEXT_ROLE에 저장해둔 순수 이름만
    클립보드에 복사한다. 그 롤이 없는 셀은 item.text()를 그대로 쓴다."""
    def _clean_text_of(item):
        if item is None:
            return ""
        v = item.data(_CLEAN_TEXT_ROLE)
        return v if v else item.text()

    def _copy_selected():
        items = tbl.selectedItems()
        if not items:
            return
        rows = sorted({it.row() for it in items})
        cols = sorted({it.column() for it in items})
        if len(rows) == 1 and len(cols) == 1:
            QGuiApplication.clipboard().setText(_clean_text_of(items[0]))
            return
        lines = []
        for r in rows:
            line = [_clean_text_of(tbl.item(r, c)) for c in cols if tbl.item(r, c) in items]
            lines.append("\t".join(line))
        QGuiApplication.clipboard().setText("\n".join(lines))

    tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def _show_menu(pos):
        item = tbl.itemAt(pos)
        if item is None:
            return
        if item not in tbl.selectedItems():
            tbl.setCurrentItem(item)
        menu = QMenu(tbl)
        act = menu.addAction("복사")
        act.triggered.connect(_copy_selected)
        menu.exec(tbl.viewport().mapToGlobal(pos))

    tbl.customContextMenuRequested.connect(_show_menu)
    sc = QShortcut(QKeySequence.StandardKey.Copy, tbl)
    sc.setContext(Qt.ShortcutContext.WidgetShortcut)
    sc.activated.connect(_copy_selected)

STYLE = """
QDialog { background:#1e1e1e; color:#ccc; }
QTabWidget::pane { border:1px solid #333; background:#1e1e1e; }
QTabBar::tab { background:#252525; color:#888; padding:6px 16px; }
QTabBar::tab:selected { background:#1e1e1e; color:#00cc44; border-bottom:2px solid #00cc44; }
QTableWidget { background:#1e1e1e; color:#ccc; gridline-color:#2a2a2a; border:none; font-size:12px; }
QHeaderView::section { background:#252525; color:#888; border:none; padding:4px; }
"""

# ── 색상 상수 ──────────────────────────────────────────────────
COLOR_ADVANCE   = QColor("#00cc44")   # 진출 확정 (초록) — 국제대회/챔스 통일
COLOR_MY        = QColor("#66ccff")   # 내 팀/내 국가 (청록)
COLOR_THIRD     = QColor("#ffaa00")   # 3위 진출권 경쟁 중 (주황) — 아직 미확정
COLOR_THIRD_OK  = QColor("#88dd44")   # 3위 중 진출 확정 (연두)
COLOR_ELIM      = QColor("#888888")   # 탈락/미진출 (회색)
COLOR_PENDING   = QColor("#555555")   # 경기 미진행
# [2026-11] 내 경기 결과 색 — 리그 일정 표(_make_table)와 같은 값. 무승부는 흰색(신민용 요청: 반투명으로 남지 않게).
COLOR_RESULT_WIN  = QColor("#00cc44")
COLOR_RESULT_LOSS = QColor("#cc4444")
COLOR_RESULT_DRAW = QColor("#ffffff")


def _intl_advance_count(t):
    """대회 종류/시대에 따라 조별리그에서 직접 진출하는 팀 수(상위 N팀) 반환.
    반환: (직행팀수, 3위진출여부)
      - 직행팀수: 조 순위에서 이 순위 이하면 무조건 진출
      - 3위진출여부: True면 3위 팀들 중 일부도 진출 가능(주황 표시)
    """
    from constants import wc_tier, WC_BEST_THIRDS_BY_TIER
    kind = t.get("kind", "")
    year = t.get("year", 0)

    if kind == "world":
        # 48개국(2002~): 12조 → 조 1·2위 직행 + 3위 일부 진출.
        # [2026-09 신설] 64팀 체제는 조 1·2위(32팀)가 브래킷과 딱 맞아서
        # 3위 구제가 없다(WC_BEST_THIRDS_BY_TIER[64]==0) — wc_tier로
        # 32/48/64를 구분해 has_thirds를 정확히 판정한다.
        has_thirds = WC_BEST_THIRDS_BY_TIER[wc_tier(year)] > 0
        return 2, has_thirds

    elif kind == "continent":
        # 대륙컵 24개국: 6조 → 조 1·2위 직행 + 3위 일부(CONT_BEST_THIRDS)
        return 2, True

    elif kind == "region":
        # [2026-08 버그수정, 신민용 리포트: "상위 2팀만 올라가는 지역컵인데
        # 3위 팀 순위표가 뜬다"] 이전엔 지역컵이면 무조건 has_thirds=True로
        # 고정해서, regional_cup_format의 best_thirds가 실제로 0인 대회
        # (예: 8개국 2조처럼 조 1·2위(4팀)만으로 브래킷이 딱 맞아 와일드
        # 카드 자리가 아예 없는 경우)에서도 "3위 팀 순위표"가 그려지고,
        # 그 안의 팀들이 실제로는 탈락인데도 색이 진출 확정(연두)으로
        # 잘못 표시됐다. 이 대회의 실제 참가국 수로 regional_cup_format을
        # 다시 계산해 best_thirds가 0보다 클 때만 has_thirds=True로 준다.
        from constants import regional_cup_format
        from database import get_conn as _gc2
        _conn3 = _gc2()
        _n_entries2 = _conn3.execute(
            "SELECT COUNT(*) n FROM intl_entries WHERE tournament_id=?", (t["id"],)).fetchone()["n"]
        _conn3.close()
        _best_thirds = regional_cup_format(_n_entries2)["best_thirds"]
        return 2, _best_thirds > 0

    elif kind in ("wc_qual", "cont_qual"):
        # 예선: 조 1위 직행(나머지는 성적순 탈락 또는 와일드카드)
        # UI상 1위만 초록, 나머지는 회색으로 표시
        return 1, False

    return 2, False


def _intl_third_qualified(t):
    """조별리그 종료 후 3위 중 실제 진출 확정된 국가 집합 반환.
    아직 조별리그 진행 중이면 빈 집합(주황으로 표시할 후보는 별도 처리).
    """
    from constants import wc_tier, WC_BEST_THIRDS_BY_TIER, CONT_BEST_THIRDS
    from database import get_conn as _gc
    import intl_engine

    if t.get("status") not in ("ko", "done"):
        return set()

    kind = t.get("kind", "")
    year = t.get("year", 0)
    tid  = t["id"]

    # 3위 진출이 없는 대회 (64팀 체제는 조 1·2위만으로 브래킷이 딱 맞아
    # 3위 구제 자체가 없다 — wc_tier로 32/48/64를 구분해서 판정)
    if kind == "world" and WC_BEST_THIRDS_BY_TIER[wc_tier(year)] == 0:
        return set()
    if kind not in ("world", "continent", "region"):
        return set()

    # 3위 팀들 수집 후 성적순 정렬 → 상위 N팀
    conn = _gc()
    grps = [r["grp"] for r in conn.execute(
        "SELECT DISTINCT grp FROM intl_entries WHERE tournament_id=? ORDER BY grp",
        (tid,)).fetchall()]
    conn.close()

    thirds = []
    for g in grps:
        rows = intl_engine.get_group_standings(tid, g)
        if len(rows) >= 3:
            thirds.append(rows[2])

    if not thirds:
        return set()

    # 몇 팀이 진출하는가
    if kind == "world":
        # 48/64개국: 조당 3위 → 상위 N팀(64팀은 위에서 이미 걸러져 여기 도달 안 함)
        n_adv = WC_BEST_THIRDS_BY_TIER[wc_tier(year)]
    elif kind == "region":
        # [2026-08 신설] 지역컵은 규모가 대회마다 달라서 CONT_BEST_THIRDS
        # 고정값이 아니라, 그 대회 실제 참가국 수로 regional_cup_format을
        # 다시 계산해 정확한 와일드카드 수를 구한다.
        from constants import regional_cup_format
        _conn2 = _gc()
        _n_entries = _conn2.execute(
            "SELECT COUNT(*) n FROM intl_entries WHERE tournament_id=?", (tid,)).fetchone()["n"]
        _conn2.close()
        n_adv = regional_cup_format(_n_entries)["best_thirds"]
    else:
        n_adv = CONT_BEST_THIRDS

    thirds.sort(key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r["ovr"]), reverse=True)
    return {r["country"] for r in thirds[:n_adv]}



def _my_group_of(match_rows, nat, groups=None):
    """[2026-11 신설] 조별리그 경기 목록(grp·home·away)에서 내 나라(nat)가 뛰는 조. 못 찾으면 None."""
    if not nat:
        return None
    for m in match_rows or ():
        g = m.get("grp")
        if g and nat in (m.get("home"), m.get("away")) and (groups is None or g in groups):
            return g
    return None


def _my_group_first(groups, my_grp):
    """[2026-11 신설, 신민용 요청] 조 목록에서 내 조를 맨 앞으로 — 나머지는 원래 순서(D조면 D A B C)."""
    groups = list(groups or [])
    if my_grp in groups:
        return [my_grp] + [g for g in groups if g != my_grp]
    return groups

class ScheduleWindow(QDialog):
    def __init__(self, league_id, my_team_id, season, lang="ko", parent=None):
        super().__init__(parent)
        from PyQt6.QtCore import Qt
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle("경기 일정")
        self.setMinimumSize(680, 500)
        self.setStyleSheet(STYLE)
        self.league_id  = league_id
        self.my_team_id = my_team_id
        self.season     = season
        self.lang       = lang
        self._build()
        # [최적화] main_window.refresh_all()이 부르는 self.refresh()는 항상
        #   그대로 즉시 전체 탭을 다시 그린다(기존 동작 100% 유지 — 이적/
        #   승강/국가대표 선발 등 즉시 반영돼야 하는 명시적 갱신 경로).
        #   반대로 5초짜리 배경 타이머는 "창을 그냥 열어두고 보고 있는" 동안
        #   최대 9개 탭(국제대회/챔스/컵대회 브래킷 포함)을 통째로 부수고
        #   다시 그리는 게 렉의 주요 원인이었다. 이 창의 모든 표시 내용은
        #   하루가 실제로 진행되기 전까진 절대 안 바뀌므로, 타이머 폴링에서만
        #   "직전과 조건이 같으면 건너뛰기"를 적용한다 — 사용자가 보는 결과는
        #   항상 기존과 동일하게 유지된다.
        self._last_sig = self._compute_sig()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll_refresh)
        self._timer.start(5000)

    def pause_refresh(self):
        """[스레드 안전] 백그라운드 워커(시즌/주차 진행)가 DB에 쓰는 동안
        이 5초 타이머가 같은 커넥션으로 SELECT를 던지지 않도록 잠시 멈춘다.
        setEnabled(False)는 사용자 입력만 막을 뿐 QTimer 콜백은 그대로
        돌기 때문에, 이 메서드로 명시적으로 멈춰야 한다."""
        self._timer.stop()

    def resume_refresh(self):
        self._timer.start(5000)

    def _build(self):
        self._root = QVBoxLayout(self)

        conn = get_conn()
        row  = conn.execute("SELECT name, tier FROM leagues WHERE id=?", (self.league_id,)).fetchone()
        conn.close()
        lname = f"{row['name']} ({row['tier']}부)" if row else "리그"
        self._lbl = QLabel(f"📅 {lname}")
        self._lbl.setStyleSheet("color:#00cc44;font-size:15px;font-weight:bold;")
        self._root.addWidget(self._lbl)

        self._tab = QTabWidget()
        self._root.addWidget(self._tab)
        # [2026-08 신설, 신민용 요청: "내가 참여 안 하는 경기까지 뜰 때
        # 렉이 있는데, 이거 없애면 버퍼링이 줄어들까"] "전체 일정"/
        # "컵대회(전체 일정)" 탭은 그 리그·컵대회 전체 경기(수백 건)를
        # 담는 유일한 탭들이라 매번 다시 그리는 비용이 가장 크다(PERF-SCHED
        # 계측으로 확인됨) — 그렇다고 정보 자체를 없애면 라이벌 팀 결과
        # 확인 같은 실사용 가치가 사라지므로, "지금 안 보고 있으면 안
        # 그린다"는 지연 로딩으로 바꾼다(world_browser_window.py의
        # _lazy_tabs와 동일 패턴). 탭을 실제로 클릭하는 순간에만 빌드.
        self._sched_lazy_builders = {}
        self._tab.currentChanged.connect(self._lazy_show_sched_tab)
        self._fill_tabs()

        btn = QPushButton("닫기"); btn.clicked.connect(self.close)
        btn.setStyleSheet("background:#2a2a2a;color:#ccc;border:1px solid #444;"
                          "border-radius:4px;padding:6px;")
        self._root.addWidget(btn)

    def _compute_sig(self, league_id=None, my_team_id=None, season=None):
        """탭에 표시되는 모든 내용(국내 일정 + 국제대회/챔스/컵대회)이
        달라질 수 있는 최소 조건 스냅샷. 타이머 폴링 전용 — 이 값이
        안 바뀌면 advance_days()가 한 번도 안 불렸다는 뜻이라 모든 탭의
        내용이 기존과 완전히 동일함이 보장된다."""
        st = get_state()
        return (self.league_id if league_id is None else league_id,
                self.my_team_id if my_team_id is None else my_team_id,
                self.season if season is None else season,
                st.get("current_day") if st else None)

    def _poll_refresh(self):
        """5초 배경 타이머 전용 갱신. refresh()와 같은 저비용 조회(내 팀/리그
        재확인)만 먼저 해보고, 그 결과로 만든 시그니처가 직전과 같으면
        무거운 _fill_tabs()를 건너뛴다(성능 최적화). 조건이 하나라도
        바뀌었으면 refresh()를 그대로 호출해 완전히 다시 그린다 — 즉
        사용자가 보는 결과는 항상 기존과 동일하다."""
        p = get_player(); st = get_state()
        league_id = self.league_id
        my_team_id = self.my_team_id
        season = st["current_season"] if st else self.season
        if p and p.get("current_team_id"):
            my_team_id = p["current_team_id"]
            # [버그수정 2026-08, 신민용 리포트: "승강전에서 승급/강등되면
            # 바로 반영되는거 같은데, 다음 연도 1주차에 반영돼야 하지
            # 않나 — 경기 일정 다 사라지고 정보 없음 뜨더라"] teams.
            # league_id는 43주 승강 처리 즉시 새 리그로 바뀌지만, 44~52주
            # 국제대회 기간엔 이번 시즌 실제 경기가 전부 옛 리그에
            # 남아있다. _team_league_id_for_season으로 이번 시즌에 실제로
            # 뛴 리그를 먼저 찾고, 없으면(막 이적 직후 등) 지금 소속
            # 리그로 폴백한다.
            from game_engine import _team_league_id_for_season
            conn = get_conn()
            c = conn.cursor()
            _season_lid = _team_league_id_for_season(c, my_team_id, season)
            if _season_lid is not None:
                league_id = _season_lid
            else:
                row = c.execute(
                    "SELECT l.id FROM teams t JOIN leagues l ON t.league_id=l.id WHERE t.id=?",
                    (my_team_id,)).fetchone()
                if row:
                    league_id = row["id"]
            conn.close()
        sig = self._compute_sig(league_id, my_team_id, season)
        if sig == self._last_sig:
            return
        self.refresh()

    def refresh(self):
        p = get_player(); st = get_state()
        if p and p.get("current_team_id"):
            season = st["current_season"] if st else self.season
            from game_engine import _team_league_id_for_season
            conn = get_conn()
            c = conn.cursor()
            _season_lid = _team_league_id_for_season(c, p["current_team_id"], season)
            if _season_lid is not None:
                row = c.execute("SELECT name, tier FROM leagues WHERE id=?",
                                (_season_lid,)).fetchone()
                if row:
                    self.league_id = _season_lid
                    lname = f"{row['name']} ({row['tier']}부)"
                    self._lbl.setText(f"📅 {lname}")
            else:
                row = c.execute(
                    "SELECT l.id, l.name, l.tier FROM teams t JOIN leagues l ON t.league_id=l.id WHERE t.id=?",
                    (p["current_team_id"],)).fetchone()
                if row:
                    self.league_id = row["id"]
                    lname = f"{row['name']} ({row['tier']}부)"
                    self._lbl.setText(f"📅 {lname}")
            conn.close()
            self.my_team_id = p["current_team_id"]
        if st: self.season = st["current_season"]
        self._drop_cat_widget_cache()
        self._fill_tabs()
        self._last_sig = self._compute_sig()

    # ══════════════════════════════════════════════════════════════
    # [2026-09 재설계, 신민용 요청: "경기 일정도 좀 더 깔끔하게 만들려고
    # 하는데, 지금은 위에 전체 줄에 '챔피언스리그 | 챔피언스리그(본선) |
    # 컵대회(내 경기) | 컵대회(전체일정)' 이렇게 뜨는데, 맨 위 대분류에는
    # '국제대회 | 챔피언스리그 | 컵대회' 이렇게 뜨고 그걸 클릭하면 화면
    # 맨 위에 챔피언스리그 기준으로 말하면 '리그스테이지 | 본선' 이런 식
    # 으로 나눠서 화면을 볼 수 있게 하고 싶어. 월드컵 같은 경우는 월드컵
    # 클릭하면 '예선전 | 조별리그 | 본선' 이렇게 뜨며"]
    #
    # 예전에는 QTabWidget 하나에 최대 20개 탭(대회 × 단계)을 평면으로
    # 전부 붙였다 — 탭 바가 스크롤될 만큼 길어지고, 같은 대회의 리그
    # 스테이지와 본선이 멀리 떨어져 붙는 일도 있었다. 이제 2단이다:
    #   1단(대분류) = 대회. 창 맨 위 버튼 줄(_cat_bar).
    #   2단(단계)   = 그 대회의 예선/조별리그/본선/내 경기/전체 일정.
    #                 기존 QTabWidget(self._tab)을 그대로 재사용한다 —
    #                 스크롤 위치 복원·지연 로딩(_sched_lazy_builders)
    #                 같은 기존 장치가 전부 그대로 살아있다.
    #
    # 부수 효과로 성능도 좋아진다: 지금 보고 있는 대회 하나의 단계 탭만
    # 만들므로, 창을 열 때 세우는 위젯 수가 20개대에서 2~4개로 줄어든다
    # (기존 [PERF-SCHED] 계측의 "탭 렌더링 고정비용"이 곧 이 개수였다).
    #
    # "내가 예선에서 탈락하면 조별리그·본선이 떠도 내 팀은 안 뜬다"는
    # 요청사항은 각 _make_*_tab이 이미 '내가 참가한 대회만 내 경기로
    # 표시'하는 구조라 이 재편으로 달라지는 것이 없다(대분류가 보이는
    # 것과 그 안에 내 경기가 있는 것은 별개).
    # ══════════════════════════════════════════════════════════════
    _SCHED_EMPTY_LABEL = "일정 없음"

    def _sched_category_defs(self):
        """[(대분류 라벨, [(단계 라벨, 빌더, 지연여부), ...]), ...].

        빌더는 위젯을 만들거나 내용이 없으면 None을 돌려주는 콜러블이다
        (기존 _make_*_tab들의 계약 그대로). 지연여부=True면 그 탭을 실제로
        클릭할 때까지 안 만든다 — 행이 수백 개까지 가는 '전체 일정' 계열만
        해당하며, 이건 예전 구조에서 쓰던 기준을 그대로 옮긴 것이다.
        """
        from competition import europa_engine, conference_engine, super_cup_engine

        def _league_data():
            if getattr(self, "_sched_data_cache", None) is None:
                _all = get_schedule(self.league_id, self.season)
                _mine = [r for r in _all
                         if r["home_team_id"] == self.my_team_id
                         or r["away_team_id"] == self.my_team_id]
                self._sched_data_cache = (_all, _mine)
            return self._sched_data_cache

        defs = [
            ("📅 리그", [
                ("내 경기", lambda: self._make_table(_league_data()[1], my_view=True), False),
                ("전체 일정", lambda: self._make_table(_league_data()[0], my_view=False), True),
            ]),
            # 월드컵·대륙컵·지역컵 — 신민용 요청의 "예선전 | 조별리그 | 본선".
            # 예선 플레이오프는 그 체제(아시아/북미/아프리카 등)에서만 경기가
            # 생기므로 빌더가 None을 돌려주면 자동으로 빠진다.
            # [2026-09 확장, 신민용 리포트 19번] 2단계 예선(아시아/북미/
            # 아프리카 월드컵 예선)은 1차·2차를 각각 자기 탭으로 둔다 —
            # 예전엔 탭 하나를 갈아끼워서 2차가 시작되면 1차가 사라졌다.
            # 단일 예선 대회는 "예선 2차" 빌더가 None을 돌려줘 자동으로
            # 탭이 안 생긴다. 랭킹 평가전(power_eval)은 예선이 아니라
            # 별도 대회라 자기 탭을 갖는다(예전엔 get_my_tournament의
            # kind 화이트리스트에 없어 어디에도 안 떴다).
            # [2026-10 재설계, 신민용 리포트: "그 해 국제대회가 다 떠야 하는데 네이션스가 있을 땐
            # 지역 예선 봤던 게 안 뜨고, 그 예선의 본선이 오면 네이션스 기록이 사라진다"] 단계 탭을
            # 대회마다 따로 만든다(_intl_sched_subs) — 예전엔 예선 칸·본선 칸이 대회 하나씩만 골라
            # 같은 해 두 번째 대회가 첫 대회를 밀어냈다.
            ("🌍 국제대회", self._intl_sched_subs()),
            # [2026-10 4단계] U-23 올림픽 — 예선(월드컵 예선 엔진)·본선(월드컵 본선 일정).
            # 올림픽이 꺼져 있고 기록도 없으면 대분류 자체를 만들지 않는다(아래 _oly_defs).
            *self._oly_sched_defs(),
            ("🏆 챔피언스리그", [
                (self._cont_league_tab_label(), lambda: self._make_champions_tab("groups"), False),
                ("본선", lambda: self._make_champions_tab("ko"), False),
            ]),
            ("🥈 유로파리그", [
                (self._cont_league_tab_label(), lambda: self._make_champions_tab(
                    "groups", engine=europa_engine, comp_title="유로파리그",
                    header_color="#F28C28"), False),
                ("본선", lambda: self._make_champions_tab(
                    "ko", engine=europa_engine, comp_title="유로파리그",
                    header_color="#F28C28"), False),
            ]),
            ("🥉 컨퍼런스리그", [
                (self._cont_league_tab_label(), lambda: self._make_champions_tab(
                    "groups", engine=conference_engine, comp_title="컨퍼런스리그",
                    header_color="#A3C940"), False),
                ("본선", lambda: self._make_champions_tab(
                    "ko", engine=conference_engine, comp_title="컨퍼런스리그",
                    header_color="#A3C940"), False),
            ]),
            # 슈퍼컵은 리그 스테이지가 없는 4팀 다이렉트 토너먼트 —
            # 예전과 같이 대진표 한 장뿐이다(색상도 기존 버건디 유지).
            # [2026-11-15 신민용 요청: "리그 슈퍼컵 | 대륙 슈퍼컵 이렇게 2개로 — 안 나간 대회는 안 뜨게"]
            # 국내(리그) 슈퍼컵 탭을 앞에 둔다. 각 빌더는 내가 그 대회에 없으면 None → 탭이 안 생긴다.
            ("🏵 슈퍼컵", [
                ("리그 슈퍼컵", lambda: self._make_domestic_sc_tab(), False),
                ("대륙 슈퍼컵", lambda: self._make_champions_tab(
                    "ko", engine=super_cup_engine, comp_title="슈퍼컵",
                    header_color="#800020"), False),
            ]),
            ("🌎 클럽 월드컵", [
                ("조별리그", lambda: self._make_cwc_tab(), False),
                ("본선", lambda: self._make_cwc_bracket_tab(), False),
            ]),
            ("🎖️ 컵대회", [
                ("내 경기", lambda: self._make_cup_tab(my_view=True), False),
                ("전체 일정", lambda: self._make_cup_tab(my_view=False), True),
                ("본선", lambda: self._make_cup_bracket_tab(), False),
                # [2026-12-14 신민용 확정: "컵 대회 안에서 카라바오컵 예선 이런식으로"] 카라바오컵(잉글랜드 리그컵)은
                # 따로 대분류를 두지 않고 컵대회 안에 단계 탭으로 — 예선(예비 라운드·1·2라운드 전체 경기 표)과
                # 본선(32강~결승 대진표). 내 팀이 그 해 카라바오컵에 없으면 빌더가 None → 두 탭 모두 안 생긴다.
                ("카라바오컵 예선", lambda: self._make_carabao_tab(prelim=True), False),
                ("카라바오컵 본선", lambda: self._make_carabao_bracket_tab(), False),
            ]),
            ("🎗️ 3부·4부컵", [
                ("내 경기", lambda: self._make_lower_cup_tab(my_view=True), False),
                ("전체 일정", lambda: self._make_lower_cup_tab(my_view=False), True),
                ("본선", lambda: self._make_lower_cup_bracket_tab(), False),   # [2026-12] 컵대회와 같은 본선 대진표
            ]),
            ("⚖ 플레이오프", [
                ("대진표", lambda: self._make_po_tab(), False),
            ]),
        ]
        return defs

    # 대회 하나에 붙는 단계 탭: (단계 라벨, mode, stage).
    _INTL_QUAL_STAGES = (("예선 1차", "groups", 1), ("예선 2차", "groups", 2),
                         ("예선 플레이오프", "qual_po", None))
    _INTL_FINAL_STAGES = (("조별리그", "groups", None), ("본선", "ko", None))

    @staticmethod
    def _intl_short_name(t):
        """탭 라벨용 대회 이름 — 앞의 연도("2002 ")는 위 연도 표시와 겹쳐 뺀다."""
        import re as _re
        nm = (t.get("name") or "").strip()
        return _re.sub(r"^\d{4}\s+", "", nm) or nm

    def _intl_sched_subs(self):
        """🌍 국제대회 대분류의 단계 탭 목록. 그 해 내 대회(intl_engine.get_my_tournaments)마다
        예선(1차·2차·플레이오프) 또는 본선(조별리그·본선) 탭을 만든다. 대회가 하나뿐인 칸은 예전과
        같은 라벨("예선 1차" 등), 같은 칸에 대회가 둘 이상이면 "대회명 · 단계"로 구분한다. 랭킹
        평가전은 예전처럼 자기 탭. 빌더가 None이면(그 단계 경기가 없음) 탭이 안 생기는 건 그대로."""
        import intl_engine
        from game_engine import get_state
        st = get_state()
        year = st["current_year"] if st else None
        subs = []
        try:
            groups = ((intl_engine.get_my_tournaments(year, qual=True), self._INTL_QUAL_STAGES, True),
                      (intl_engine.get_my_tournaments(year, qual=False), self._INTL_FINAL_STAGES, False))
        except Exception:
            groups = ()
        for ts, stages, is_qual in groups:
            multi = len(ts) > 1
            for t in ts:
                _short = self._intl_short_name(t)
                for _lbl, _mode, _stage in stages:
                    # [2026-11-29 신민용 요청: "조별리그·본선에도 대회명을 붙여 — 월드컵 조별리그 | 월드컵 본선,
                    # 아시안컵 조별리그 | 아시안컵 본선. 국제대회는 한 칸에 모이니까"] 본선 대회는 대회가 하나여도
                    # 항상 "대회명 단계"로 붙인다. 예선은 예전 그대로(둘 이상일 때만 "대회명 · 단계").
                    if not is_qual:
                        label = f"{_short} {_lbl}"
                    else:
                        label = f"{_short} · {_lbl}" if multi else _lbl
                    subs.append((label, (lambda tid=t["id"], m=_mode, sg=_stage, q=is_qual:
                                         self._make_intl_tab(m, qual=q, stage=sg, tid=tid)), False))
        subs.append(("랭킹 평가전", lambda: self._make_intl_tab(
            "groups", kinds=("power_eval", "power_eval_extra")), False))
        subs.append(("랭킹 평가전 본선", lambda: self._make_intl_tab(
            "ko", kinds=("power_eval",)), False))
        return subs

    _OLY_CAT = "🏅 U-23 올림픽"

    def _oly_sched_defs(self):
        try:
            from competition import olympics as _O
            if not (_O.enabled() or _O.olympic_tournament_ids()):
                return []
        except Exception:
            return []
        q, f = ("oly_qual",), ("olympic",)
        return [(self._OLY_CAT, [
            ("예선 1차", lambda: self._make_intl_tab("groups", qual=True, stage=1, kinds=q), False),
            ("예선 2차", lambda: self._make_intl_tab("groups", qual=True, stage=2, kinds=q), False),
            ("예선 플레이오프", lambda: self._make_intl_tab("qual_po", qual=True, kinds=q), False),
            ("조별리그", lambda: self._make_intl_tab("groups", qual=False, kinds=f), False),
            ("본선", lambda: self._make_intl_tab("ko", qual=False, kinds=f), False),
        ])]

    def _sched_lazy_tab_exists(self, cat_label, sub_label):
        """지연 로딩 탭은 만들어보지 않고 존재 여부를 판단해야 한다 —
        예전 구조가 쓰던 싼 COUNT 프로브(_cup_all_exists / _lower_cup_all_
        exists)를 그대로 재사용한다. 리그 '전체 일정'은 이미 조회해둔
        데이터라 행이 있는지만 본다."""
        if cat_label == "🎖️ 컵대회":
            return self._cup_all_exists()
        if cat_label == "🎗️ 3부·4부컵":
            return self._lower_cup_all_exists()
        return True

    # [2026-10 신설, 신민용 요청: "일정이 있는 대회는 위 상자 색이 칠해지게 — 선택 표시(녹색)와
    # 안 겹치게"] 일정이 있는 대분류 버튼은 남색으로 칠한다. 선택된 버튼(checked)은 예전처럼
    # 녹색이 우선한다.
    _CAT_QSS_BASE = (
        "QPushButton{background:#242424;color:#bbb;border:1px solid #3a3a3a;"
        "border-radius:4px;padding:5px 10px;font-size:12px;}"
        "QPushButton:hover{background:#2e2e2e;color:#eee;}"
        "QPushButton:checked{background:#00cc44;color:#111;font-weight:bold;"
        "border:1px solid #00cc44;}")
    _CAT_QSS_HAS = (
        "QPushButton{background:#1f3b5c;color:#d6e9ff;border:1px solid #3f6f9f;"
        "border-radius:4px;padding:5px 10px;font-size:12px;}"
        "QPushButton:hover{background:#28507a;color:#ffffff;}"
        "QPushButton:checked{background:#00cc44;color:#111;font-weight:bold;"
        "border:1px solid #00cc44;}")

    def _sched_category_has_data(self, cat_label):
        """대분류에 보여줄 일정이 있는지 싸게 확인한다(탭 위젯은 안 만든다). 각 단계 빌더가
        None을 돌려주는 첫 조건(내 팀이 그 대회에 있는가)과 같은 조회만 한다 — 빌더 안쪽의 드문
        예외로 어긋나면, 그 대분류를 실제로 열었을 때 결과로 바로잡는다(_fill_tabs 참고)."""
        st = get_state(); p = get_player()
        if not st or not p:
            return False
        year = st["current_year"]
        my_tid = p.get("current_team_id") or 0
        try:
            if cat_label == "📅 리그":
                if not self.my_team_id or not self.league_id:
                    return False
                if getattr(self, "_sched_data_cache", None) is None:
                    _all = get_schedule(self.league_id, self.season)
                    _mine = [r for r in _all
                             if r["home_team_id"] == self.my_team_id
                             or r["away_team_id"] == self.my_team_id]
                    self._sched_data_cache = (_all, _mine)
                return bool(self._sched_data_cache[1])
            if cat_label == "🌍 국제대회":
                import intl_engine
                # [2026-10 버그수정] 내가 참여한 대회만(get_my_schedule_tournament) — 미참가 대회로
                # 대분류가 칠해지지 않게.
                return any(intl_engine.get_my_schedule_tournament(year, qual=q, kinds=k) for q, k in (
                    (True, None), (False, None), (None, ("power_eval", "power_eval_extra"))))
            if cat_label == self._OLY_CAT:
                import intl_engine
                return any(intl_engine.get_my_schedule_tournament(year, kinds=k)
                           for k in (("oly_qual",), ("olympic",)))
            if not my_tid:
                return False
            if cat_label == "🏵 슈퍼컵":
                from competition import domestic_super_cup_engine as _dsc
                if _dsc.get_my_domestic_sc_matches_for_schedule(year):
                    return True
            if cat_label in ("🏆 챔피언스리그", "🥈 유로파리그", "🥉 컨퍼런스리그", "🏵 슈퍼컵"):
                from competition import champions_engine, europa_engine, conference_engine, super_cup_engine
                engine = {"🏆 챔피언스리그": champions_engine, "🥈 유로파리그": europa_engine,
                          "🥉 컨퍼런스리그": conference_engine, "🏵 슈퍼컵": super_cup_engine}[cat_label]
                _key = (id(engine), year)
                _cache = getattr(self, "_champ_fetch_cache", None)
                if _cache is not None and _key in _cache:
                    return bool(_cache[_key])
                fn = (getattr(engine, "get_my_champions_matches", None)
                      or getattr(engine, "get_my_europa_matches", None)
                      or getattr(engine, "get_my_conference_matches", None)
                      or getattr(engine, "get_my_super_cup_matches", None))
                matches = fn(year)
                if _cache is not None:
                    _cache[_key] = matches
                return bool(matches)
            if cat_label == "🌎 클럽 월드컵":
                conn = get_conn()
                try:
                    return bool(conn.execute("SELECT 1 FROM cwc_tournaments WHERE year=? AND my_in=1 LIMIT 1",
                                             (year,)).fetchone())
                finally:
                    conn.close()
            if cat_label == "🎖️ 컵대회":
                from competition import cup_engine
                return (bool(cup_engine._my_cup_tournament(p, year)) or bool(self._cup_all_exists())
                        or self._my_carabao_t(p, year) is not None)   # [2026-12-14] 카라바오컵도 이 대분류 안
            if cat_label == "🎗️ 3부·4부컵":
                from competition import lower_cup_engine
                _lt = lower_cup_engine._my_lower_cup_tournament(p, year)
                return bool(_lt) and self._my_team_in_lower_cup(_lt["id"], my_tid)
            if cat_label == "⚖ 플레이오프":
                from competition import promotion_playoff_engine as ppe
                t = ppe.get_my_po_tournament(my_tid, year)
                return bool(t) and bool(ppe.get_po_bracket_matches(t["id"]))
        except Exception:
            return False
        return False

    def _update_category_colors(self, cur_cat, cur_has):
        """대분류 버튼 색 갱신. 확인 결과는 날짜(시그니처)가 바뀔 때까지 재사용하고, 지금 연
        대분류는 실제로 그린 결과(cur_has)로 덮어쓴다."""
        sig = self._compute_sig()
        cache = getattr(self, "_cat_has_cache", None)
        if not cache or cache[0] != sig:
            cache = (sig, {})
            self._cat_has_cache = cache
        has = cache[1]
        has[cur_cat] = cur_has
        for label, btn in self._cat_buttons.items():
            if label not in has:
                has[label] = self._sched_category_has_data(label)
            qss = self._CAT_QSS_HAS if has[label] else self._CAT_QSS_BASE
            if btn.property("_qss_kind") != has[label]:
                btn.setStyleSheet(qss)
                btn.setProperty("_qss_kind", has[label])

    def _build_category_bar(self, cat_labels):
        """대분류 버튼 줄. 목록(대회 종류)은 세이브 진행과 무관하게 고정이라
        한 번만 만들고, 이후 _fill_tabs에서는 선택 표시만 갱신한다."""
        self._cat_buttons = {}
        row = QHBoxLayout()
        row.setSpacing(4)
        for label in cat_labels:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setMinimumWidth(96)
            btn.setStyleSheet(self._CAT_QSS_BASE)
            btn.setProperty("_qss_kind", False)
            btn.clicked.connect(lambda _c, l=label: self._on_sched_category_clicked(l))
            row.addWidget(btn)
            self._cat_buttons[label] = btn
        row.addStretch(1)
        return row

    def _on_sched_category_clicked(self, cat_label):
        self._sched_current_cat = cat_label
        self._fill_tabs(use_cache=True)

    # [2026-10 최적화, 신민용 리포트 20번: "경기 일정에서 클릭할 때 렉이 있다"] 대분류 버튼을 누를
    # 때마다 보고 있던 대분류의 탭 위젯을 전부 지우고 새 대분류 탭을 처음부터 다시 그렸다 — 같은
    # 날 안에서 대분류를 오가도 매번 같은 내용을 다시 만든 셈이다. 이제 대분류를 떠날 때 그 탭
    # 위젯들을 지우지 않고 보관했다가, 날짜(시그니처)가 같은 동안 다시 누르면 그대로 붙인다. 날짜가
    # 바뀌거나 refresh()(진행·이적 등 명시적 갱신)가 불리면 보관분을 전부 버리고 새로 그린다 —
    # 화면에 보이는 내용은 예전과 같다.
    def _drop_cat_widget_cache(self):
        cache = getattr(self, "_cat_widget_cache", None)
        cache = cache if isinstance(cache, dict) else {}
        for _v in cache.values():
            for _label, w, _lazy in _v[1]:
                if w is not None:
                    w.deleteLater()
        self._cat_widget_cache = {}

    def _fill_tabs(self, use_cache=False):
        # [2026-08 계측 추가, 신민용 리포트: "경기 일정 클릭할 때 약간
        # 렉이 있거든"] 구간별 시간을 찍어 어느 단계가 무거운지 본다.
        # [2026-09] 2단 구조로 바뀐 뒤로는 "지금 고른 대분류 하나"만
        # 세우므로 계측 대상도 그만큼 줄었다.
        import time as _time_sw
        _sw_t0 = _time_sw.perf_counter()
        _sw_marks = []
        # [2026-08 최적화] 이번 _fill_tabs() 호출 1회 동안만 유효한 캐시 —
        # _make_champions_tab의 groups/ko 중복 호출 제거용. 자세한 설명은
        # _make_champions_tab 내부 주석 참고.
        self._champ_fetch_cache = {}
        self._sched_data_cache = None

        cur = self._tab.currentIndex()
        cur_label = self._tab.tabText(cur) if 0 <= cur < self._tab.count() else None

        from PyQt6.QtWidgets import QAbstractScrollArea
        scroll_pos = {}
        for i in range(self._tab.count()):
            w = self._tab.widget(i)
            sa = w if isinstance(w, QAbstractScrollArea) else \
                 (w.findChild(QAbstractScrollArea) if w else None)
            if sa:
                scroll_pos[i] = sa.verticalScrollBar().value()

        # [2026-08 신설] 탭을 지우고 다시 채우는 동안 currentChanged가
        # 매번 튀면 _lazy_show_sched_tab이 지금 재구성 중인(아직 유효하지
        # 않은) 인덱스를 붙잡고 오작동할 수 있다 — 재구성이 끝날 때까지
        # 시그널을 막아둔다.
        self._tab.blockSignals(True)
        _prev_cat = getattr(self, "_sched_displayed_cat", None)
        _prev_cat = _prev_cat if isinstance(_prev_cat, str) else None
        _prev_sig = getattr(self, "_sched_displayed_sig", None)   # 지금 떠 있는 탭들을 그린 날짜
        _sig_now = self._compute_sig()
        if not isinstance(getattr(self, "_cat_widget_cache", None), dict):
            self._cat_widget_cache = {}
        # 날짜가 바뀐 보관분은 버린다(진행 중 5초 폴링은 refresh()를 거치지만 안전하게 한 번 더).
        for _k in [k for k, v in self._cat_widget_cache.items() if v[0] != _sig_now]:
            for _l, _w, _lz in self._cat_widget_cache.pop(_k)[1]:
                if _w is not None:
                    _w.deleteLater()
        _stash = []
        _idx0 = 0
        while self._tab.count():
            w = self._tab.widget(0)
            label = self._tab.tabText(0)
            self._tab.removeTab(0)
            if use_cache and _prev_cat and _prev_sig == _sig_now:
                _stash.append((label, w, self._sched_lazy_builders.get(_idx0)))
            elif w:
                w.deleteLater()
            _idx0 += 1
        if use_cache and _prev_cat and _prev_sig == _sig_now and _stash:
            self._cat_widget_cache[_prev_cat] = (_sig_now, _stash, cur)
        self._sched_lazy_builders = {}

        defs = self._sched_category_defs()
        cat_labels = [c[0] for c in defs]
        if not getattr(self, "_cat_buttons", None):
            self._root.insertLayout(1, self._build_category_bar(cat_labels))
        cat = getattr(self, "_sched_current_cat", None)
        if cat not in cat_labels:
            cat = cat_labels[0]
        self._sched_current_cat = cat
        for _label, _btn in self._cat_buttons.items():
            _btn.setChecked(_label == cat)

        subs = dict(defs)[cat]
        _hit = self._cat_widget_cache.pop(cat, None) if use_cache else None
        _hit_idx = None
        if _hit is not None and _hit[0] == _sig_now:
            for _label, _w, _lazy in _hit[1]:
                _idx = self._tab.addTab(_w, _label)
                if _lazy is not None:
                    self._sched_lazy_builders[_idx] = _lazy
            _hit_idx = _hit[2]
            _sw_marks.append((f"{cat}(보관분 재사용)", _time_sw.perf_counter()))
            subs = []
        elif _hit is not None:
            for _l, _w, _lz in _hit[1]:
                if _w is not None:
                    _w.deleteLater()
        for sub_label, builder, lazy in subs:
            if lazy:
                if not self._sched_lazy_tab_exists(cat, sub_label):
                    continue
                if cur_label == sub_label:
                    # 지금 보고 있던 단계면 지연시키지 않고 바로 만든다
                    # (탭을 다시 눌러야 내용이 나오는 어색함 방지).
                    _w = builder()
                    if _w:
                        self._tab.addTab(_w, sub_label)
                    continue
                _idx = self._tab.addTab(QWidget(), sub_label)
                self._sched_lazy_builders[_idx] = builder
            else:
                _w = builder()
                if _w:
                    self._tab.addTab(_w, sub_label)
            _sw_marks.append((f"{cat}/{sub_label}", _time_sw.perf_counter()))

        if self._tab.count() == 0:
            # 그 대회가 아직 시작 전이거나 내 팀과 무관한 시즌 — 대분류
            # 버튼은 항상 같은 자리에 있어야 하므로(버튼이 나타났다 사라지면
            # 위치가 계속 바뀐다) 탭을 없애는 대신 안내 한 장을 둔다.
            _empty = QWidget()
            _elay = QVBoxLayout(_empty)
            _msg = QLabel("아직 이 대회의 일정이 없습니다.")
            _msg.setStyleSheet("color:#777;font-size:12px;")
            _msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            _elay.addWidget(_msg)
            self._tab.addTab(_empty, self._SCHED_EMPTY_LABEL)
        if not _sw_marks:
            _sw_marks.append((f"{cat}(빈 대회)", _time_sw.perf_counter()))
        try:
            _cur_has = not (self._tab.count() == 1
                            and self._tab.tabText(0) == self._SCHED_EMPTY_LABEL)
            self._update_category_colors(cat, _cur_has)
        except Exception as _e:
            print(f"[SCHED] 대분류 색 갱신 실패: {_e}")

        _sw_total = _sw_marks[-1][1] - _sw_t0
        if _sw_total >= 0.03:
            _prev = _sw_t0
            _parts = []
            for _name, _t in _sw_marks:
                _parts.append(f"{_name} {_t-_prev:.3f}s")
                _prev = _t
            _extra = ""
            if self._sched_data_cache:
                _extra = (f" | 내경기={len(self._sched_data_cache[1])}행"
                          f" 전체일정={len(self._sched_data_cache[0])}행")
            if getattr(self, "_last_cup_all_rows", None) is not None:
                _extra += f" 컵대회(전체)={self._last_cup_all_rows}행"
            print(f"[PERF-SCHED] _fill_tabs({cat}) 총 {_sw_total:.3f}s — "
                  + " | ".join(_parts) + _extra)

        # 같은 단계 라벨이 그대로 있으면 그 자리로 돌아간다(주 진행 중
        # 자동 갱신에서 보고 있던 화면이 튀지 않게).
        _restore_idx = 0
        if _hit_idx is not None and 0 <= _hit_idx < self._tab.count():
            _restore_idx = _hit_idx          # 보관분: 그 대분류에서 보던 단계 탭으로
        elif cur_label:
            for i in range(self._tab.count()):
                if self._tab.tabText(i) == cur_label:
                    _restore_idx = i
                    break
        self._tab.setCurrentIndex(_restore_idx)
        self._tab.blockSignals(False)
        self._sched_displayed_cat = cat
        self._sched_displayed_sig = _sig_now
        # 보던 탭의 지연 빌더가 남아 있으면(보관분의 '전체 일정' 자리 등) 바로 채운다.
        if self._sched_lazy_builders.get(_restore_idx) is not None:
            self._lazy_show_sched_tab(_restore_idx)

        # 스크롤 위치 복원은 같은 대분류를 다시 그렸을 때만(다른 대분류의 탭 번호에 대입하지 않게).
        if scroll_pos and cat == _prev_cat and _hit_idx is None:
            def _restore():
                for i, v in scroll_pos.items():
                    if i >= self._tab.count():
                        continue
                    w = self._tab.widget(i)
                    sa = w if isinstance(w, QAbstractScrollArea) else \
                         (w.findChild(QAbstractScrollArea) if w else None)
                    if sa:
                        sa.verticalScrollBar().setValue(v)
            QTimer.singleShot(0, _restore)

    def _lazy_show_sched_tab(self, idx):
        """[2026-08 신설] "전체 일정"/"컵대회(전체 일정)" 자리에 넣어둔
        플레이스홀더를, 사용자가 실제로 그 탭을 클릭하는 순간에만 진짜
        내용으로 교체한다 — world_browser_window.py의 _lazy_show_wb_tab과
        동일 패턴. 이미 실빌드된 탭이거나 대상이 아니면 아무 것도 안 함."""
        pending = self._sched_lazy_builders.get(idx)
        if pending is None:
            return
        builder = pending
        del self._sched_lazy_builders[idx]
        label = self._tab.tabText(idx)
        real_widget = builder() or QWidget()
        old_widget = self._tab.widget(idx)
        self._tab.blockSignals(True)
        self._tab.removeTab(idx)
        self._tab.insertTab(idx, real_widget, label)
        self._tab.setCurrentIndex(idx)
        self._tab.blockSignals(False)
        if old_widget:
            old_widget.deleteLater()

    def _cup_all_exists(self):
        """[2026-08 신설] "컵대회(전체 일정)" 탭을 보여줘야 하는지만 싸게
        확인 — _make_cup_tab(my_view=False)처럼 전체 행을 가져와 표
        위젯까지 만드는 대신 COUNT 쿼리 한 번으로 끝낸다. 지금 그 탭을
        보고 있지 않을 때(=지연 로딩 대상일 때)만 쓰인다."""
        from competition import cup_engine
        from game_engine import get_state, get_player
        st = get_state(); p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return False
        t = cup_engine._my_cup_tournament(p, st["current_year"])
        if not t:
            return False
        conn = get_conn()
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM cup_matches WHERE tournament_id=?",
            (t["id"],)).fetchone()["c"]
        conn.close()
        return n > 0

    @staticmethod
    def _my_team_in_lower_cup(tournament_id, my_tid):
        """[2026-10 버그수정, 신민용 리포트: "1부 팀이라 3부/4부컵에 안 나가는데 3·4부컵 일정이
        뜬다"] _my_lower_cup_tournament는 "내 나라의 그 해 3·4부컵"을 돌려줄 뿐, 내 팀이 참가
        팀인지는 보지 않는다. 내 팀이 참가팀(lower_cup_entries)이거나 경기에 한 번이라도 들어
        있을 때만 이 대회 일정을 보여준다."""
        if not tournament_id or not my_tid:
            return False
        conn = get_conn()
        try:
            if conn.execute("SELECT 1 FROM lower_cup_entries WHERE tournament_id=? AND team_id=? LIMIT 1",
                            (tournament_id, my_tid)).fetchone():
                return True
            return bool(conn.execute(
                "SELECT 1 FROM lower_cup_matches WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?) "
                "LIMIT 1", (tournament_id, my_tid, my_tid)).fetchone())
        finally:
            conn.close()

    def _lower_cup_all_exists(self):
        """3부·4부컵 버전 — _cup_all_exists와 완전히 같은 패턴, 대상
        테이블만 lower_cup_tournaments/lower_cup_matches로 교체."""
        from competition import lower_cup_engine
        from game_engine import get_state, get_player
        st = get_state(); p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return False
        t = lower_cup_engine._my_lower_cup_tournament(p, st["current_year"])
        if not t or not self._my_team_in_lower_cup(t["id"], p["current_team_id"]):
            return False
        conn = get_conn()
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM lower_cup_matches WHERE tournament_id=?",
            (t["id"],)).fetchone()["c"]
        conn.close()
        return n > 0

    # ── 카라바오컵(잉글랜드 리그컵) ─────────────────
    # [2026-12-13 신설] 색 — center_panel(일정 카드)·log_panel(로그 상자)·세계 기록실과 같은 값.
    # [2026-12-14] 대분류는 없앴다 — 컵대회 대분류 안의 "카라바오컵 예선"/"카라바오컵 본선" 탭.
    _CARABAO_COLOR = "#008F5E"
    _CARABAO_PRELIM_ROUNDS = ("예비 라운드", "1라운드", "2라운드")

    def _my_carabao_t(self, p, year):
        """그 해 내 나라 카라바오컵 대회 — 내 팀이 참가팀(carabao_entries)이거나 경기에 들어 있을 때만(3·4부컵
        _my_team_in_lower_cup과 같은 기준, 이적 전 팀으로 뛴 경기는 is_my로 남는다). 아니면 None."""
        from competition import carabao_engine
        my_tid = (p or {}).get("current_team_id") or 0
        if not my_tid:
            return None
        t = carabao_engine._my_carabao_tournament(p, year)
        if not t:
            return None
        conn = get_conn()
        try:
            if conn.execute("SELECT 1 FROM carabao_entries WHERE tournament_id=? AND team_id=? LIMIT 1",
                            (t["id"], my_tid)).fetchone():
                return t
            if conn.execute("SELECT 1 FROM carabao_matches WHERE tournament_id=? AND (is_my=1 OR home_team_id=? "
                            "OR away_team_id=?) LIMIT 1", (t["id"], my_tid, my_tid)).fetchone():
                return t
        finally:
            conn.close()
        return None

    def _make_intl_tab(self, mode="groups", qual=False, kinds=None, stage=None, tid=None):
        """[2026-09 확장, 신민용 리포트 19번: "랭킹 평가전은 경기 일정에
        안 뜨며, 월드컵같이 2중으로 예선전 하는 거에서 처음 예선전만 뜬다"]

        kinds: 대회 종류를 직접 지정(예: 랭킹 평가전 전용 탭). None이면
            기존대로 qual 플래그로 고른다.
        stage: 2단계 예선(아시아/북미/아프리카 월드컵 예선)에서 어느 차수를
            볼지 — 1=1차 조별리그, 2=2차 조별리그. 예전엔 이 함수가 "2차가
            이미 생겼으면 2차만 보여준다"로 하나의 탭에서 갈아끼워서, 2차가
            시작되는 순간 1차 조별리그·순위표가 화면에서 통째로 사라졌다
            (반대로 2차 시작 전에는 2차를 볼 방법이 없었다). 이제 차수별로
            탭을 따로 두고 각자 자기 차수만 그린다. None이면 기존 동작
            (2차가 있으면 2차, 없으면 1차)."""
        import intl_engine
        from game_engine import get_state, get_player
        st = get_state()
        if not st:
            return None
        if tid is not None:
            # [2026-10] 대회를 직접 지정(_intl_sched_subs — 같은 해 대회마다 탭을 따로 만든다).
            t = next((x for x in intl_engine.get_tournaments(st["current_year"]) if x["id"] == tid), None)
        else:
            # [2026-10 버그수정] 일정표는 내가 참여한 대회만 — get_my_tournament의 표시용 폴백
            # (미참가 대회)을 쓰면 안 나간 대회가 탭으로 떴다.
            t = intl_engine.get_my_schedule_tournament(st["current_year"], qual=qual, kinds=kinds)
        if not t:
            return None
        if qual and mode == "ko":
            return None
        if mode == "qual_po" and not qual:
            return None
        _is_qual = t.get("kind") in ("wc_qual", "cont_qual", "oly_qual")
        _is_oly_t = t.get("kind") in ("oly_qual", "olympic")      # [2026-10 4단계]

        from PyQt6.QtWidgets import QScrollArea, QFrame
        p   = get_player()
        nat = intl_engine._my_nat(t, p)

        # [2026-08 계측 추가, 신민용 리포트: "43→44주, 44→45주도 렉걸리네"]
        # [PERF-SCHED] 로그에서 국제대회 탭이 0.9초까지 튀는 게 확인돼서
        # (국제대회 기간=43주 이후와 시점이 겹침), DB조회/그룹순위계산/
        # 위젯렌더링 중 어느 게 무거운지 원인 확정 전이므로 로직은 그대로
        # 두고 시간만 찍는다. 아래 그룹 순위 계산(intl_engine 호출)은 코드상
        # "조별 순위표"용과 "3위 팀 순위표"용 두 곳에서 같은 그룹을 두 번
        # 계산하고 있어 — 이것도 실제로 무거우면 캐싱 여지가 있다.
        import time as _time_it
        _it_t0 = _time_it.perf_counter()
        _it_standings_calc = 0.0

        outer = QScrollArea(); outer.setWidgetResizable(True)
        outer.setStyleSheet("QScrollArea{border:none;background:#1e1e1e;}")
        body  = QWidget(); lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8); lay.setSpacing(10)

        # 헤더
        if _is_qual:
            if mode == "qual_po":
                status_txt = "플레이오프 진행 중" if t["status"] == "qual_po" else \
                             f"플레이오프 종료  |  결과: {t.get('my_result','') or '─'}"
            else:
                status_txt = "예선 진행 중"
                if t["status"] in ("done", "qual_po"):
                    status_txt = f"예선 종료  |  결과: {t.get('my_result','') or '─'}"
            icon = "🌏"
        else:
            status_txt = {"group": "조별리그 진행 중", "ko": "토너먼트 진행 중"}.get(t["status"], "")
            if t["status"] == "done":
                status_txt = f"종료  |  🏆 우승: {t['winner']}"
            icon = "🌍"
        if _is_oly_t:
            icon = "🏅"
            if t["status"] == "done" and not _is_qual:
                status_txt = f"종료  |  🥇 금메달: {t['winner']}"
        hdr = QLabel(f"{icon} {t['name']}  ─  {status_txt}")
        # [2026-07 색상 규칙 개편, 신민용 요청] 예전엔 국제대회 전부(월드컵/
        # 대륙컵/예선)가 파란색 하나로 뭉뚱그려 표시됐다. 이제 리그=초록,
        # 컵=보라, 챔스=황금과 같은 급으로 국제대회도 종류별로 나눈다:
        #   - 월드컵·대륙컵(본선, kind in world/continent) → 주황
        #   - 그 외 국가대표 대회(예선 wc_qual 등) → 빨강
        _hdr_color = "#ff9933" if t.get("kind") in ("world", "continent", "region") else "#ff5555"
        if _is_oly_t:
            _hdr_color = "#C0C0C0"
        hdr.setStyleSheet(f"color:{_hdr_color};font-size:14px;font-weight:bold;")
        lay.addWidget(hdr)
        if t["my_selected"] == 1:
            sub = QLabel(f"📣 {nat} 국가대표 소집")
        elif t["my_selected"] == 0:
            sub = QLabel(f"📋 {nat} 국가대표 미선발")
        elif _is_qual:
            sub = QLabel(f"📋 {nat} 예선 참가")
        else:
            sub = QLabel(f"📋 {nat} 예선 탈락")
        sub.setStyleSheet("color:#888;font-size:11px;")
        lay.addWidget(sub)

        conn = get_conn()
        groups = [r["grp"] for r in conn.execute(
            "SELECT DISTINCT grp FROM intl_entries WHERE tournament_id=? ORDER BY grp",
            (t["id"],)).fetchall()]
        # [2026-09 신설] 2단계 예선(북미/아시아/아프리카, wc_qual)은 같은
        # 대회 안에 1차 조("A".."L")와 2차 조("S2-A"..)가 함께 있다 —
        # 2차가 이미 생겼으면(1차가 끝났다는 뜻) 2차 조만 "지금의"
        # 조별리그로 보여주고, 아직 1차뿐이면 1차 그대로 보여준다.
        # [2026-09 재설계, 위 stage 인자 주석 참고] 차수를 지정해 부르면
        # 그 차수만 그린다 — 지정된 차수의 조가 아직 없으면 탭 자체를
        # 만들지 않는다(None 반환). stage=None이면 예전 동작 그대로.
        _has_stage2 = any(g.startswith("S2-") for g in groups)
        if _is_qual and stage == 2:
            if not _has_stage2:
                return None
            groups = [g for g in groups if g.startswith("S2-")]
            _use_stage2 = True
        elif _is_qual and stage == 1:
            groups = [g for g in groups if not g.startswith("S2-")]
            if not groups:
                return None
            _use_stage2 = False
        else:
            if _has_stage2:
                groups = [g for g in groups if g.startswith("S2-")]
            _use_stage2 = _has_stage2
        _grp_stage = ("qual_group2" if _use_stage2 else "qual_group") if _is_qual else "group"
        if _is_qual and mode == "qual_po":
            ko_rows = [dict(r) for r in conn.execute(
                """SELECT * FROM intl_matches WHERE tournament_id=? AND stage='qual_po'
                   ORDER BY week, id""", (t["id"],)).fetchall()]
        elif _is_qual:
            ko_rows = []
        else:
            ko_rows = [dict(r) for r in conn.execute(
                """SELECT * FROM intl_matches WHERE tournament_id=? AND stage!='group'
                   ORDER BY week, slot""", (t["id"],)).fetchall()]
        # [2026-07 신설] 조별리그 화면 우측에 보여줄 '누가 언제 붙는지' 일정.
        grp_match_rows = [dict(r) for r in conn.execute(
            """SELECT * FROM intl_matches WHERE tournament_id=? AND stage=?
               ORDER BY week, grp, id""", (t["id"], _grp_stage)).fetchall()]
        flags = {r["country"]: r["flag"] for r in conn.execute(
            "SELECT country, flag FROM intl_entries WHERE tournament_id=?",
            (t["id"],)).fetchall()}
        conn.close()
        _it_t_dbdone = _time_it.perf_counter()

        if mode == "ko" and not ko_rows:
            return None
        if mode == "qual_po" and not ko_rows:
            return None

        # ── 조별리그 순위표 (좌: 조별 순위 / 우: 경기 일정, 2026-07 2단 레이아웃) ──
        if mode == "groups":
            split_row = QHBoxLayout()
            split_row.setSpacing(14)
            left_widget = QWidget()
            lay_orig = lay          # 아래 기존 코드가 'lay.addWidget(...)'를
            lay = QVBoxLayout(left_widget)   # 그대로 쓰도록 lay를 잠시 왼쪽 컬럼으로 바꿔치기
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(10)
            _max_left_w = 0   # [2026-07 버그수정] 국가명 길이만큼 필요한 폭 추적용

            # 진출 기준 계산
            advance_n, has_thirds = _intl_advance_count(t)
            # 조별리그 종료 후 3위 진출 확정팀
            third_ok = _intl_third_qualified(t) if has_thirds else set()
            # 아직 진행 중이면 3위 후보 전체를 주황으로 표시
            thirds_in_progress = (has_thirds and t.get("status") == "group")

            # [2026-08 버그수정, 신민용 리포트: "국제대회(예선) 탭에서
            # 실제로 본선 올라가는 팀들이 초록색으로 안 뜨고 조 1위만
            # 뜬다"] 예선(wc_qual/cont_qual)은 위 _intl_advance_count가
            # 무조건 "조 1위만 직행"으로 뭉뚱그렸다 — 실제로는 유로처럼
            # 2위도 전원 직행하거나, 2위 중 성적순 와일드카드/플레이오프가
            # 있는 대회도 있다. intl_engine.get_qual_advance_status가
            # 실제 대회 설정을 그대로 재현해 국가별 상태를 계산해준다.
            # [2026-10 버그수정] 2단계 예선의 1차 탭은 "2차 진출" 기준으로 색칠한다
            # (get_qual_advance_status의 stage=1 주석 참고). 2차 탭·단일단계는 예전 그대로.
            _qual_status = (intl_engine.get_qual_advance_status(
                t, stage=(1 if (_has_stage2 and not _use_stage2) else None))
                if _is_qual else {})

            lbl_g = QLabel("◼ 조별리그")
            lbl_g.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
            lay.addWidget(lbl_g)

            # [2026-08 최적화, 신민용 리포트: "43→44→45주, 52→1주 렉 없애자"]
            # 예전엔 이 아래 루프와 "3위 팀 순위표" 루프가 같은 그룹의 순위를
            # 각각 따로 계산했다(그룹당 2번) — 결과는 똑같은데 계산만 중복.
            # 여기서 한 번 계산해서 캐싱해두고 아래 3위 팀 루프에서 재사용한다.
            _group_rows_cache = {}
            # [2026-11 신민용 요청: "조별리그에서 내가 속한 조가 맨 위 — D조면 D A B C, 옆 경기 일정도 같은 순서"]
            # 내 나라가 있는 조를 맨 위로(나머지는 원래 A→Z 순서). 아래 2위·3위 비교표는 성적순이라 그대로.
            _my_grp = _my_group_of(grp_match_rows, nat, groups)
            for g in _my_group_first(groups, _my_grp):
                _it_gs0 = _time_it.perf_counter()
                if _is_qual:
                    rows = intl_engine._qual_group_standings(t["id"], g, stage=_grp_stage)
                    for r in rows:
                        r.setdefault("w", 0); r.setdefault("d", 0); r.setdefault("l", 0)
                else:
                    rows = intl_engine.get_group_standings(t["id"], g)
                _it_standings_calc += _time_it.perf_counter() - _it_gs0
                _group_rows_cache[g] = rows

                gt = QTableWidget(len(rows), 7)
                gt.setHorizontalHeaderLabels([f"{g}조", "경기", "승", "무", "패", "득실", "승점"])
                gt.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
                gt.verticalHeader().setVisible(False)
                gt.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                gt.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                # [2026-08 최적화, 신민용 리포트: "43→44→45주, 52→1주 렉
                # 없애자"] ResizeToContents 모드를 행 채우기 "전"에 걸어두면
                # setItem() 호출마다(조당 최대 수십 회) Qt가 전체 컬럼 폭을
                # 매번 다시 계산한다 — 아래에서 행을 다 채운 뒤 어차피
                # resizeColumnsToContents()를 명시적으로 한 번 더 부르므로,
                # 모드 적용을 그 뒤로 옮겨서 이 반복 재계산을 없앤다. 최종
                # 컬럼 폭·화면은 완전히 동일하다.
                # [2026-07 버그수정, 신민용 리포트: "이름이 너무 길어서
                # 잘리는 경우가 있는데 이름 크기만큼 창이 늘어나서 다
                # 보이게 하고 싶다"] 0번 컬럼(국가명)이 Stretch라 left_widget
                # 고정폭(기존 420)에 맞춰 긴 이름이 잘렸다. Stretch를 빼서
                # 실제 필요한 폭만큼 컬럼이 넓어지게 하고, 그 폭을 아래에서
                # 창 크기 계산에 반영한다.
                gt.setStyleSheet(
                    "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:1px solid #2a2a2a;}"
                    "QHeaderView::section{background:#252525;color:#888;border:none;padding:3px;}")

                for i, r in enumerate(rows):
                    country = r.get("country", "")
                    gd = r["gf"] - r["ga"]
                    vals = [f"{r['flag']}{country}", str(r["p"]), str(r["w"]),
                            str(r["d"]), str(r["l"]), f"{'+' if gd>0 else ''}{gd}", str(r["pts"])]

                    # 색상 결정
                    if country == nat:
                        color = COLOR_MY
                    elif _is_qual:
                        # 예선: 대회 설정(직행/와일드카드/플레이오프)을
                        # 실제로 반영한 상태를 그대로 색으로 매핑한다.
                        qstat = _qual_status.get(country, "eliminated")
                        if qstat == "direct":
                            color = COLOR_ADVANCE       # 직행 확정 (초록)
                        elif qstat == "po_ok":
                            color = COLOR_THIRD_OK      # 플레이오프 승리로 진출 확정 (연두)
                        elif qstat == "po_bubble":
                            color = COLOR_THIRD         # 플레이오프 경쟁 중 (주황)
                        else:
                            color = COLOR_ELIM          # 탈락 (회색)
                    elif i < advance_n:
                        color = COLOR_ADVANCE       # 직접 진출 (초록)
                    elif i == advance_n and has_thirds:
                        # 3위 자리
                        if country in third_ok:
                            color = COLOR_THIRD_OK  # 3위 진출 확정 (연두)
                        elif thirds_in_progress:
                            color = COLOR_THIRD     # 3위 진출 경쟁 중 (주황)
                        else:
                            color = COLOR_ELIM      # 탈락
                    else:
                        color = COLOR_ELIM          # 탈락 (회색)

                    for j, v in enumerate(vals):
                        item = QTableWidgetItem(v)
                        if j > 0: item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        item.setForeground(color)
                        if j == 0:
                            item.setData(_CLEAN_TEXT_ROLE, country)
                        gt.setItem(i, j, item)

                gt.setFixedHeight(gt.verticalHeader().defaultSectionSize() * len(rows) + 28)
                gt.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
                gt.resizeColumnsToContents()
                _need_w = sum(gt.columnWidth(j) for j in range(gt.columnCount())) + 24
                gt.setMinimumWidth(_need_w)
                _max_left_w = max(_max_left_w, _need_w)
                _enable_plain_copy(gt)
                lay.addWidget(gt)

            # ── PO/와일드카드 경쟁팀 순위표 (예선 전용) ──
            # [2026-08 신설, 신민용 리포트: "예선 3등이여도 점수 높아서
            # 토너먼트 가는 경우가 있는데 이것도 표시해줘"] 국제대회
            # 본선의 "3위 팀 순위표"와 같은 발상을, 조 2위(또는 조
            # 1위)끼리 성적순으로 경쟁하는 예선 체제(와일드카드/플레이오프)
            # 에도 적용한다.
            #
            # [2026-08 버그수정, 신민용 리포트: "아프리카는 1등팀들끼리
            # 플레이오프 하는 거 아니야?"] 처음엔 이 표가 무조건 조 2위
            # (rows[1])만 모았는데, direct=0인 체제(32팀 예선 아시아/
            # 아프리카)는 실제로 조 1위 전원이 직행 없이 바로 플레이오프로
            # 가는 방식이라(_finalize_qual 참고) 조 2위가 아니라 조 1위가
            # 경쟁 대상이다 — 대회 설정을 봐서 어느 순위가 실제 PO/와일드
            # 카드 후보인지 판단한다.
            if _is_qual:
                from constants import WC_QUAL_BY_TIER, wc_tier, EURO_QUAL
                _qcontinent = intl_engine._conf_key((t.get("continent") or "").strip() or "유럽")
                _race_rank_idx = None
                if t.get("kind") == "cont_qual":
                    _qcfg = EURO_QUAL.get(_qcontinent, {})
                    _direct_n_for_race = _qcfg.get("direct", len(groups))
                    _race_rank_idx = 0 if _direct_n_for_race == 0 else 1
                else:
                    # [2026-09 재설계] 신규 스키마(direct_top/wildcard_rank/
                    # po_pool_rank)에 맞춰 "실제로 경쟁하는 순위"를 계산.
                    # 2단계 체제(북미/아시아/아프리카)는 1차 진행 중엔
                    # (아직 2차 조가 없으면=_has_stage2 False) 애초에
                    # 직행/와일드카드/PO 개념 자체가 없으니 이 표를 스킵.
                    _root_cfg = WC_QUAL_BY_TIER[wc_tier(t.get("year", 0))].get(_qcontinent, {})
                    _two_stage = "stage2" in _root_cfg
                    # [2026-10] 1차 탭(2차 조가 이미 생긴 뒤 1차를 다시 볼 때 포함)도 스킵 —
                    # 1차는 조 상위권 전원이 2차로 가므로 2차 규칙의 직행/PO 경쟁표가 맞지 않는다.
                    if not (_two_stage and (not _has_stage2 or not _use_stage2)):
                        _active_cfg = _root_cfg.get("stage2") if _two_stage else _root_cfg
                        _rr = _active_cfg.get("wildcard_rank") or _active_cfg.get("po_pool_rank")
                        if _rr:
                            _race_rank_idx = _rr - 1

                if _race_rank_idx is not None:
                    _race_label = f"{_race_rank_idx + 1}위"

                    runner_rows = []
                    for g in groups:
                        rows = _group_rows_cache.get(g)
                        if rows and len(rows) >= _race_rank_idx + 1:
                            r2 = dict(rows[_race_rank_idx])
                            r2["grp"] = g
                            runner_rows.append(r2)

                    # 경쟁이 실제로 존재하는 경우에만 표를 그린다 — 전원이
                    # 그냥 직행(status가 전부 'direct')이면 굳이 안 보여준다.
                    _has_runner_race = any(
                        _qual_status.get(r["country"], "eliminated") != "direct" for r in runner_rows)
                else:
                    runner_rows, _has_runner_race = [], False

                if runner_rows and _has_runner_race:
                    runner_rows.sort(
                        key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r.get("ovr", 0)),
                        reverse=True)

                    n_direct_runners = sum(
                        1 for r in runner_rows if _qual_status.get(r["country"]) == "direct")
                    n_po = sum(
                        1 for r in runner_rows
                        if _qual_status.get(r["country"]) in ("po_bubble", "po_ok"))

                    if n_po > 0:
                        lbl_r_title = f"◼ {_race_label} 팀 순위 (상위 {n_direct_runners}팀 직행, 이후 {n_po}팀 PO행)"
                    else:
                        lbl_r_title = f"◼ {_race_label} 팀 순위 (상위 {n_direct_runners}팀 와일드카드 직행)"
                    lbl_r = QLabel(lbl_r_title)
                    lbl_r.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;margin-top:6px;")
                    lay.addWidget(lbl_r)

                    # 컷라인(직행 경계) 표시용 구분 행
                    cut_at_r = n_direct_runners if 0 < n_direct_runners < len(runner_rows) else None
                    total_rows_r = len(runner_rows) + (1 if cut_at_r is not None else 0)

                    rt = QTableWidget(total_rows_r, 8)
                    rt.setHorizontalHeaderLabels(
                        ["순위", "조", "국가", "경기", "승", "무", "패", "득실/승점"])
                    rt.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
                    rt.verticalHeader().setVisible(False)
                    rt.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                    rt.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                    rt.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
                    rt.setStyleSheet(
                        "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:1px solid #2a2a2a;}"
                        "QHeaderView::section{background:#252525;color:#888;border:none;padding:3px;}")

                    row_i_r = 0
                    for rank, r in enumerate(runner_rows, start=1):
                        country = r.get("country", "")
                        gd = r["gf"] - r["ga"]
                        vals = [str(rank), f"{r['grp']}조", f"{r['flag']}{country}",
                                str(r["p"]), str(r["w"]), str(r["d"]), str(r["l"]),
                                f"{'+' if gd > 0 else ''}{gd} / {r['pts']}점"]

                        if country == nat:
                            color = COLOR_MY
                        else:
                            qstat = _qual_status.get(country, "eliminated")
                            if qstat == "direct":
                                color = COLOR_ADVANCE
                            elif qstat == "po_ok":
                                color = COLOR_THIRD_OK
                            elif qstat == "po_bubble":
                                color = COLOR_THIRD
                            else:
                                color = COLOR_ELIM

                        for j, v in enumerate(vals):
                            item = QTableWidgetItem(v)
                            if j > 0:
                                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                            item.setForeground(color)
                            if j == 2:
                                item.setData(_CLEAN_TEXT_ROLE, country)
                            rt.setItem(row_i_r, j, item)
                        row_i_r += 1

                        if cut_at_r is not None and rank == cut_at_r:
                            rt.setSpan(row_i_r, 0, 1, 8)
                            cut_item_r = QTableWidgetItem("▲ 직행 컷라인 (이후는 PO/탈락) ▲")
                            cut_item_r.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                            cut_item_r.setForeground(QColor("#666666"))
                            rt.setItem(row_i_r, 0, cut_item_r)
                            rt.setRowHeight(row_i_r, 18)
                            row_i_r += 1

                    rt.setFixedHeight(rt.verticalHeader().defaultSectionSize() * total_rows_r + 28)
                    rt.resizeColumnsToContents()
                    _need_w_rt = sum(rt.columnWidth(j) for j in range(rt.columnCount())) + 24
                    rt.setMinimumWidth(_need_w_rt)
                    _max_left_w = max(_max_left_w, _need_w_rt)
                    _enable_plain_copy(rt)
                    lay.addWidget(rt)

            # ── 3위 팀 순위표 (3위 진출 대회만: 48개국 월드컵/대륙컵) ──
            # 실제 2026 월드컵 중계처럼, 각 조 3위끼리 성적순으로 줄 세워서
            # 상위 N팀만 진출/나머지는 탈락인지 한눈에 보여준다.
            if has_thirds:
                third_rows = []
                for g in groups:
                    rows = _group_rows_cache.get(g)
                    if rows is None:
                        _it_gs0b = _time_it.perf_counter()
                        if _is_qual:
                            rows = intl_engine._qual_group_standings(t["id"], g)
                            for r in rows:
                                r.setdefault("w", 0); r.setdefault("d", 0); r.setdefault("l", 0)
                        else:
                            rows = intl_engine.get_group_standings(t["id"], g)
                        _it_standings_calc += _time_it.perf_counter() - _it_gs0b
                    if len(rows) >= 3:
                        r3 = dict(rows[2])
                        r3["grp"] = g
                        third_rows.append(r3)

                if third_rows:
                    third_rows.sort(
                        key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r.get("ovr", 0)),
                        reverse=True)

                    if t.get("kind") == "world":
                        from constants import WC_BEST_THIRDS_BIG
                        n_adv3 = WC_BEST_THIRDS_BIG
                    elif t.get("kind") == "region":
                        # [2026-08 버그수정, 신민용 리포트: "상위 2팀만
                        # 올라가는 지역컵인데 3위 팀 순위표에 '상위 4팀
                        # 진출'로 뜬다"] 지역컵은 대회마다 참가국 규모가
                        # 달라 CONT_BEST_THIRDS(대륙컵 24개국 고정값)를
                        # 그대로 쓰면 틀린다 — _intl_third_qualified와
                        # 동일하게 이 대회의 실제 참가국 수로
                        # regional_cup_format을 다시 계산한다.
                        from constants import regional_cup_format
                        from database import get_conn as _gc3
                        _conn4 = _gc3()
                        _n_entries3 = _conn4.execute(
                            "SELECT COUNT(*) n FROM intl_entries WHERE tournament_id=?",
                            (t["id"],)).fetchone()["n"]
                        _conn4.close()
                        n_adv3 = regional_cup_format(_n_entries3)["best_thirds"]
                    else:
                        from constants import CONT_BEST_THIRDS
                        n_adv3 = CONT_BEST_THIRDS

                    lbl_t = QLabel(f"◼ 3위 팀 순위 (상위 {n_adv3}팀 진출)")
                    lbl_t.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;margin-top:6px;")

                    # [2026-08 버그수정] n_adv3<=0(진출 가능한 3위 자리 자체가
                    # 없는 대회 — 예: 지역컵 8개국 2조처럼 조 1·2위 4팀만
                    # 으로 브래킷이 딱 맞아 와일드카드 자리가 아예 없는
                    # 경우)이면 예전엔 그대로 컷라인이 None이 되면서 "컷
                    # 라인 없음=전원 진출확정"으로 잘못 해석해 아무도 실제
                    # 진출 못 하는 3위 팀들을 연두(진출확정)로 표시했다.
                    # n_adv3<=0이면 이 표 자체를 아예 그리지 않는다.
                    if n_adv3 <= 0:
                        third_rows = []
                    else:
                        lay.addWidget(lbl_t)

                    # 컷라인(진출/탈락 경계) 표시용 구분 행을 진출팀 수만큼 뒤에 끼워 넣는다.
                    if third_rows:
                        cut_at = n_adv3 if 0 < n_adv3 < len(third_rows) else None
                        total_rows = len(third_rows) + (1 if cut_at is not None else 0)

                        tt = QTableWidget(total_rows, 8)
                        tt.setHorizontalHeaderLabels(
                            ["순위", "조", "국가", "경기", "승", "무", "패", "득실/승점"])
                        tt.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
                        tt.verticalHeader().setVisible(False)
                        tt.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                        tt.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                        tt.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
                        # [2026-07 버그수정] 위 조별 순위표와 동일한 이유로 국가명
                        # Stretch 제거 — 이름 잘림 방지.
                        tt.setStyleSheet(
                            "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:1px solid #2a2a2a;}"
                            "QHeaderView::section{background:#252525;color:#888;border:none;padding:3px;}")

                        row_i = 0
                        for rank, r in enumerate(third_rows, start=1):
                            country = r.get("country", "")
                            gd = r["gf"] - r["ga"]
                            vals = [str(rank), f"{r['grp']}조", f"{r['flag']}{country}",
                                    str(r["p"]), str(r["w"]), str(r["d"]), str(r["l"]),
                                    f"{'+' if gd > 0 else ''}{gd} / {r['pts']}점"]

                            if country == nat:
                                color = COLOR_MY
                            elif cut_at is not None and rank <= cut_at:
                                color = COLOR_THIRD_OK if not thirds_in_progress else COLOR_THIRD
                            elif cut_at is None and thirds_in_progress:
                                color = COLOR_THIRD
                            elif cut_at is None:
                                color = COLOR_THIRD_OK
                            else:
                                color = COLOR_ELIM

                            for j, v in enumerate(vals):
                                item = QTableWidgetItem(v)
                                if j > 0:
                                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                                item.setForeground(color)
                                if j == 2:
                                    item.setData(_CLEAN_TEXT_ROLE, country)
                                tt.setItem(row_i, j, item)
                            row_i += 1

                            # 진출 컷라인 — 진출 확정 인원 바로 뒤에 구분선 행 삽입
                            if cut_at is not None and rank == cut_at:
                                tt.setSpan(row_i, 0, 1, 8)
                                cut_item = QTableWidgetItem(
                                    "▲ 진출 컷라인 (여기까지 진출) ▲" if not thirds_in_progress
                                    else "▲ 현재 컷라인 — 남은 경기에 따라 바뀔 수 있음 ▲")
                                cut_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                                cut_item.setForeground(QColor("#666666"))
                                tt.setItem(row_i, 0, cut_item)
                                tt.setRowHeight(row_i, 18)
                                row_i += 1

                        tt.setFixedHeight(tt.verticalHeader().defaultSectionSize() * total_rows + 28)
                        tt.resizeColumnsToContents()
                        _need_w_tt = sum(tt.columnWidth(j) for j in range(tt.columnCount())) + 24
                        tt.setMinimumWidth(_need_w_tt)
                        _max_left_w = max(_max_left_w, _need_w_tt)
                        _enable_plain_copy(tt)
                        lay.addWidget(tt)

            # 범례
            hint_parts = ["🟢진출확정", "🔵내 국가"]
            if has_thirds:
                hint_parts.append("🟡3위진출경쟁")
                hint_parts.append("🟩3위진출확정")
            elif _is_qual:
                hint_parts.append("🟡플레이오프경쟁")
                hint_parts.append("🟩플레이오프진출확정")
            hint_parts.append("⬜탈락")
            hint = QLabel("  ".join(hint_parts))
            hint.setStyleSheet("color:#666;font-size:10px;margin-top:4px;")
            lay.addWidget(hint)
            lay.addStretch()

            # 우측: 조별 경기 일정('누가 언제 붙는지') — 창이 넓어져도 왼쪽
            # 조별 순위표만 늘어나 잉여 공간이 생기던 문제를 2단 분할로 해소.
            right_widget = QWidget()
            right_lay = QVBoxLayout(right_widget)
            right_lay.setContentsMargins(0, 0, 0, 0)
            right_lay.setSpacing(6)
            lbl_sched = QLabel("◼ 경기 일정")
            lbl_sched.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
            right_lay.addWidget(lbl_sched)
            right_lay.addWidget(self._build_grouped_fixture_column(
                grp_match_rows, flags, nat, p, t["year"],
                group_key="grp", group_label_fmt="{}조 일정", first_key=_my_grp))
            right_lay.addStretch()

            left_widget.setMinimumWidth(_max_left_w)
            split_row.addWidget(left_widget, 0)
            split_row.addWidget(right_widget, 1)
            lay = lay_orig
            lay.addLayout(split_row)

            # [2026-07 버그수정] left_widget 고정폭(기존 420) 캡을 없앤 대신,
            # 실제 필요한 폭(_max_left_w)을 창 크기 계산에 반영 — CL 탭과
            # 동일한 이유(_build_grouped_fixture_column의 자체 resize는
            # 왼쪽 폭을 고정값으로 가정하므로, 이름이 길어 그보다 넓어지면
            # 여기서 다시 한번 정확히 계산해줘야 한다).
            _want_total = _max_left_w + getattr(self, "_max_fixture_w_seen", 0) + 60
            if _want_total > self.width():
                from PyQt6.QtWidgets import QApplication
                scr = QApplication.primaryScreen()
                max_w = (scr.availableGeometry().width() - 40) if scr else 1600
                self.resize(min(_want_total, max_w), self.height())

        # ── 토너먼트 브래킷 (본선 KO / 예선 PO 공용) ──
        if mode in ("ko", "qual_po") and ko_rows:
            from ui.bracket_widget import BracketWidget, build_rounds_from_matches
            lbl_k = QLabel("◼ 토너먼트")
            lbl_k.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;margin-top:6px;")
            lay.addWidget(lbl_k)

            stage_order = {}
            for m in ko_rows:
                stg = intl_engine.STAGE_KO.get(m["stage"], m["stage"])
                if stg not in stage_order:
                    stage_order[stg] = len(stage_order)

            bracket_matches = []
            for m in ko_rows:
                hs, as_ = m["home_score"], m["away_score"]
                played  = hs is not None and hs >= 0
                if played:
                    winner = m["pso_winner"] or (m["home"] if hs > as_ else m["away"])
                else:
                    winner = ""
                if nat and nat == m["home"]:
                    my_side = "home"
                elif nat and nat == m["away"]:
                    my_side = "away"
                else:
                    my_side = None
                # [2026-07 신설, 신민용 리포트: "8강 칸이 그냥 텅 비어
                # 보인다"] intl_engine._precreate_ko_shell로 대회 시작
                # 시점에 미리 만들어둔 placeholder 행은 home/away가 빈
                # 문자열이다 — BracketWidget에 그대로 넘기면 팀명 칸이
                # 완전히 공백으로 그려져서(원래 텍스트가 "" 자체) 아무
                # 정보도 없어 보인다. 아직 안 정해진 자리는 "미정"으로
                # 명시해서, 최소한 "이 라운드가 존재하고 대진만 안 정해진
                # 상태"라는 게 눈에 보이게 한다.
                _home_disp = m["home"] or "미정"
                _away_disp = m["away"] or "미정"
                bracket_matches.append({
                    "stage": intl_engine.STAGE_KO.get(m["stage"], m["stage"]),
                    "week": m["week"],
                    "home": _home_disp, "away": _away_disp,
                    "home_flag": flags.get(m["home"], ""),
                    "away_flag": flags.get(m["away"], ""),
                    "hs": hs if played else -1, "as_": as_ if played else -1,
                    "winner": winner,
                    "pso": m["pso_score"] if m["pso_winner"] else "",
                    "my_side": my_side,
                })

            rounds = build_rounds_from_matches(bracket_matches, stage_order)
            bracket = BracketWidget(rounds)
            lay.addWidget(bracket)
            self._fit_to_bracket(bracket)

        lay.addStretch()
        outer.setWidget(body)
        _it_total = _time_it.perf_counter() - _it_t0
        # [2026-08 정리] PERF-SCHED와 동일한 이유로 로그 제거(원인 진단 완료).
        # if _it_total >= 0.05:
        #     print(f"[PERF-INTLTAB] _make_intl_tab(mode={mode}, qual={qual}) 총 "
        #           f"{_it_total:.3f}s — DB조회 {_it_t_dbdone-_it_t0:.3f}s | "
        #           f"그룹순위계산누적({len(groups)}개조×2회) {_it_standings_calc:.3f}s | "
        #           f"나머지(위젯렌더링) {_it_total-(_it_t_dbdone-_it_t0)-_it_standings_calc:.3f}s")
        return outer

    # ── 챔피언스리그 탭 ──────────────────────────

    def _cont_league_tab_label(self):
        """[2026-12-21] 대륙대항전 첫 단계 탭 이름 — 2024년까지 유럽은 "조별리그", 그 밖은 "리그 스테이지"."""
        try:
            from game_engine import get_state, get_player
            from competition.competition_common import uses_group_format
            from competition import champions_engine as _cle
            st_, p_ = get_state(), get_player()
            if st_ and p_ and uses_group_format(st_["current_year"], _cle._my_continent(p_)):
                return "조별리그"
        except Exception:
            pass
        return "리그 스테이지"

    def _make_champions_tab(self, mode="groups", engine=None, comp_title="챔피언스리그",
                             header_color="#ffcc00", cup_name_fallback=None):
        """[2026-08 확장, 신민용 요청: 유로파/컨퍼런스도 같은 화면 재사용]
        engine: champions_engine/europa_engine/conference_engine 모듈을 그대로
        받는다 — get_my_champions_matches/get_my_cl_league_standings에 해당하는
        각 엔진의 함수(get_my_europa_matches/get_my_el_league_standings 등)를
        engine 모듈에서 동적으로 찾아 호출한다. engine=None(기본값)이면 기존
        챔스 그대로 동작(하위 호환)."""
        if engine is None:
            try:
                from competition import champions_engine as engine
            except ImportError:
                return None
        from game_engine import get_state, get_player

        st = get_state()
        if not st:
            return None

        p = get_player()
        if not p or not p.get("current_team_id"):
            return None

        conn = get_conn()
        team_info = conn.execute("""
            SELECT t.id, t.name, l.id as league_id, l.name as league_name,
                   cn.id as country_id, cn.name as country_name, cn.continent
            FROM teams t
            JOIN leagues l ON t.league_id = l.id
            JOIN countries cn ON l.country_id = cn.id
            WHERE t.id = ?
        """, (p["current_team_id"],)).fetchone()
        conn.close()

        if not team_info:
            return None

        my_team_id = team_info["id"]
        # [2026-08 최적화, 신민용 리포트: "경기 일정 창 켜놓고 진행하면 렉"]
        # 이 탭은 "groups"/"ko" 두 모드로 각각 호출되는데(챔스/유로파/
        # 컨퍼런스 3개 대회 × 2모드 = 6번), 예전엔 모드가 달라도 매번
        # get_my_*_matches/get_my_*_standings를 처음부터 다시 계산했다 —
        # 같은 _fill_tabs() 호출 안에서 같은 대회(engine)·같은 연도의
        # 결과는 완전히 동일하므로, _fill_tabs 시작 시 초기화하는
        # self._champ_fetch_cache에 담아 두 번째 호출(ko 모드)에서
        # 재사용한다. 데이터/화면 결과는 기존과 100% 동일하다.
        _cache_key = (id(engine), st["current_year"])
        _cache = getattr(self, "_champ_fetch_cache", None)
        if _cache is not None and _cache_key in _cache:
            matches = _cache[_cache_key]
        else:
            _get_matches_fn = getattr(engine, "get_my_champions_matches", None) or \
                               getattr(engine, "get_my_europa_matches", None) or \
                               getattr(engine, "get_my_conference_matches", None) or \
                               getattr(engine, "get_my_super_cup_matches", None)
            matches = _get_matches_fn(st["current_year"])
            if _cache is not None:
                _cache[_cache_key] = matches
        if not matches:
            return None

        from PyQt6.QtWidgets import QScrollArea

        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setStyleSheet("QScrollArea{border:none;background:#1e1e1e;}")
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        cont = team_info["continent"]
        from competition.champions_engine import CONTINENT_MAP
        cl_cont = CONTINENT_MAP.get(cont, cont)
        _name_map = getattr(engine, "CL_CUP_NAME", None) or \
                    getattr(engine, "EL_CUP_NAME", None) or \
                    getattr(engine, "ECL_CUP_NAME", None) or \
                    getattr(engine, "SUPER_CUP_NAME", None) or {}
        league_name = _name_map.get(cl_cont, f"{cl_cont} {comp_title}")

        hdr = QLabel(f"🏆 {st['current_year']}년 {league_name}")
        hdr.setStyleSheet(f"color:{header_color};font-size:14px;font-weight:bold;")
        lay.addWidget(hdr)

        sub = QLabel(f"팀: {team_info['name']} ({team_info['league_name']})")
        sub.setStyleSheet("color:#888;font-size:11px;")
        lay.addWidget(sub)

        # ── 리그 스테이지 순위표 (2026-07 스위스 방식 개편 - 조별리그 폐지) ──
        # [2026-07] 좌: 순위표 / 우: 경기 일정 2단 분할 — 국제대회 탭과 동일한 개편.
        _standings_cache_key = (id(engine), st["current_year"], "standings")
        if _cache is not None and _standings_cache_key in _cache:
            league_info = _cache[_standings_cache_key]
        else:
            _get_standings_fn = getattr(engine, "get_my_cl_league_standings", None) or \
                                getattr(engine, "get_my_el_league_standings", None) or \
                                getattr(engine, "get_my_ecl_league_standings", None)
            # [2026-08 신설, 11순위] 슈퍼컵은 리그 스테이지가 아예 없어서
            # (4팀 다이렉트 토너먼트) get_my_*_league_standings에 해당하는
            # 함수가 애초에 없다 — 없으면 그냥 league_info=None으로 두면,
            # 아래 "if mode=='groups' and league_info:" 조건이 자연히
            # False가 돼서 순위표 섹션을 건너뛰고 바로 대진표(브래킷)만
            # 그린다(그게 슈퍼컵 화면에 맞는 그림이다).
            league_info = _get_standings_fn(st["current_year"]) if _get_standings_fn else None
            if _cache is not None:
                _cache[_standings_cache_key] = league_info
        if mode == "groups" and league_info:
            split_row = QHBoxLayout()
            split_row.setSpacing(14)
            left_widget = QWidget()
            left_lay = QVBoxLayout(left_widget)
            left_lay.setContentsMargins(0, 0, 0, 0)
            left_lay.setSpacing(10)

            my_tid_g = league_info["my_team_id"]
            direct_cut = league_info["direct_cut"]
            playoff_cut = league_info["playoff_cut"]
            # [2026-12-21] 2024년까지 유럽 대회는 조별리그 — 내 조 4팀 표(league_info["group"])
            _grp_lbl = league_info.get("group")
            lbl_g = QLabel(f"◼ 조별리그 {_grp_lbl}조" if _grp_lbl else "◼ 리그 스테이지")
            lbl_g.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
            left_lay.addWidget(lbl_g)

            rows = league_info["standings"]
            gt = QTableWidget(len(rows), 8)
            gt.setHorizontalHeaderLabels(["순위", "팀", "경기", "승", "무", "패", "득실", "승점"])
            gt.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            gt.verticalHeader().setVisible(False)
            gt.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            # [2026-07 버그수정, 신민용 리포트: "바르셀로나... 처럼 이름이
            # 잘린다"] 팀명 컬럼(1번)이 Stretch라 left_widget의 고정 최대폭
            # (기존 460)에 맞춰 긴 이름이 그냥 잘렸다. ResizeToContents로
            # 바꿔서 테이블이 이름 길이만큼 필요한 폭을 요구하게 하고,
            # 그 폭에 맞춰 왼쪽 컬럼·창을 늘린다(아래 결과 채운 뒤 처리).
            gt.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            gt.setStyleSheet(
                "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:1px solid #2a2a2a;}"
                "QHeaderView::section{background:#252525;color:#888;border:none;padding:3px;}")

            for i, r in enumerate(rows):
                gd = r["gf"] - r["ga"]
                ctry = r.get("country", "")
                nm = f"{r.get('flag','')}{r['team_name']}"
                if ctry:
                    nm = f"{nm} ({ctry})"
                vals = [str(i + 1), nm, str(r["p"]), str(r["w"]),
                        str(r["d"]), str(r["l"]), f"{'+' if gd>0 else ''}{gd}", str(r["pts"])]

                # 색상: 초록=직행권, 주황=플레이오프권, 청록=내 팀, 회색=광탈권
                if r["team_id"] == my_tid_g:
                    color = COLOR_MY
                elif i < direct_cut:
                    color = COLOR_ADVANCE
                elif i < playoff_cut:
                    color = COLOR_THIRD
                else:
                    color = COLOR_ELIM

                for j, v in enumerate(vals):
                    item = QTableWidgetItem(v)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    item.setForeground(color)
                    # [2026-08 신설, 신민용 리포트: "복사하면 국기/국가까지
                    # 같이 복사된다"] 팀명 칸(1번)만 순수 팀명으로 복사되게.
                    if j == 1:
                        item.setData(_CLEAN_TEXT_ROLE, r["team_name"])
                    gt.setItem(i, j, item)

            gt.setFixedHeight(gt.verticalHeader().defaultSectionSize() * len(rows) + 28)
            gt.resizeColumnsToContents()
            _need_w = sum(gt.columnWidth(j) for j in range(gt.columnCount())) + 24
            gt.setMinimumWidth(_need_w)
            left_widget.setMinimumWidth(_need_w)
            _enable_plain_copy(gt)
            left_lay.addWidget(gt)

            if _grp_lbl:
                hint = QLabel(f"🟢1~{direct_cut}위 16강 진출  🔵내 팀  ⬜{direct_cut+1}위 이하 탈락")
            else:
                hint = QLabel(f"🟢1~{direct_cut}위 직행  🟡{direct_cut+1}~{playoff_cut}위 플레이오프  "
                              f"🔵내 팀  ⬜{playoff_cut+1}위 이하 광탈")
            hint.setStyleSheet("color:#666;font-size:10px;margin-top:4px;")
            left_lay.addWidget(hint)
            left_lay.addStretch()

            # 우측: 리그 스테이지 경기 일정('누가 언제 붙는지')
            right_widget = QWidget()
            right_lay = QVBoxLayout(right_widget)
            right_lay.setContentsMargins(0, 0, 0, 0)
            right_lay.setSpacing(6)
            lbl_sched = QLabel("◼ 경기 일정")
            lbl_sched.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
            right_lay.addWidget(lbl_sched)

            fixture_rows = []
            _grp_ids = {r["team_id"] for r in rows} if _grp_lbl else None   # 조별리그면 내 조 경기만
            for m in matches:
                if m.get("stage_raw") != "league":
                    continue
                if _grp_ids is not None and (m["home_id"] not in _grp_ids or m["away_id"] not in _grp_ids):
                    continue
                home_nm = m["home_name"] + (f" ({m['home_league']})" if m.get("home_league") else "")
                away_nm = m["away_name"] + (f" ({m['away_league']})" if m.get("away_league") else "")
                fixture_rows.append({
                    "week": m["week"], "day": m.get("day"), "home": home_nm, "away": away_nm,
                    "home_score": m["home_score"], "away_score": m["away_score"],
                    "pso_winner": m["pso_winner"],
                    "is_my": m["home_id"] == my_team_id or m["away_id"] == my_team_id,
                    # [2026-11] 맨 위 "내 경기" 표의 승패 색용(내 팀이 홈/원정 어느 쪽인지)
                    "my_side": ("home" if m["home_id"] == my_team_id else
                                ("away" if m["away_id"] == my_team_id else None)),
                })
            right_lay.addWidget(self._build_grouped_fixture_column(
                fixture_rows, {}, None, p, st["current_year"],
                group_key="week", group_label_fmt="{}주차 전체 경기",
                my_first_label="◼ 내 경기"))
            right_lay.addStretch()

            split_row.addWidget(left_widget, 0)
            split_row.addWidget(right_widget, 1)
            lay.addLayout(split_row)

            # [2026-07 버그수정] left_widget의 고정 maxWidth(460)를 없앤 대신,
            # 실제로 필요한 폭(_need_w, 팀명 길이 반영)을 창 크기 계산에
            # 반영한다 — _build_grouped_fixture_column 내부의 자체 resize는
            # 왼쪽 폭을 고정 360으로 가정해서, 이름이 길어 왼쪽이 그보다
            # 넓어지면 그 가정이 틀려 창이 다시 좁게 잡힐 수 있다.
            _want_total = _need_w + getattr(self, "_max_fixture_w_seen", 0) + 60
            if _want_total > self.width():
                from PyQt6.QtWidgets import QApplication
                scr = QApplication.primaryScreen()
                max_w = (scr.availableGeometry().width() - 40) if scr else 1600
                self.resize(min(_want_total, max_w), self.height())

        # ── 토너먼트 브래킷 (플레이오프 포함) ──
        from ui.bracket_widget import BracketWidget, build_rounds_from_matches
        # [2026-07 버그수정, 신민용 리포트: "북남미 챔피언스리그 대진표가
        # 뒤죽박죽이다 — 32강이 8강 뒤에 와있다"] 이 표에 "32강"이 아예
        # 빠져있었다 — build_rounds_from_matches가 정렬 기준을
        # stage_order.get(stage, 99)로 찾는데, "32강"이 여기 없어서 항상
        # 99(맨 뒤)로 밀려나 실제로는 제일 먼저 열리는 라운드인데 화면상
        # 결승보다도 뒤에(사실상 맨 끝에) 그려졌다. 북남미/남미처럼 참가
        # 규모가 커서 32강부터 시작하는 대회도 있으므로 여기 추가한다.
        stage_order = {"플레이오프": 0, "32강": 1, "16강": 2, "8강": 3, "4강": 4,
                        "결승": 5, "3/4위전": 5}

        bracket_matches = []
        # [2026-11-13 신설, 홈·원정 2경기] 1·2차전은 대진표에서 한 칸으로 합친다 — 2차전 홈팀(상위 시드)을
        # 위, 스코어는 합산, 진출팀은 합산(동점이면 2차전 승부차기)으로. 1차전만 끝났으면 1차전까지의
        # 합산만 보여주고 승자는 비워 둔다(1차전으로 진출팀을 정하지 않는다).
        _legs = {}
        for m in matches:
            if m.get("leg") in (1, 2) and m.get("stage_raw") != "league":
                _legs.setdefault((m.get("stage_raw"), m.get("slot")), {})[m["leg"]] = m
        _merged = []
        _seen = set()
        for m in matches:
            if m.get("leg") not in (1, 2) or m.get("stage_raw") == "league":
                _merged.append(m)
                continue
            key = (m.get("stage_raw"), m.get("slot"))
            if key in _seen:
                continue
            _seen.add(key)
            l1, l2 = _legs[key].get(1), _legs[key].get(2)
            if not l1 or not l2:
                _merged.append(m)
                continue
            d1 = l1["home_score"] is not None and l1["home_score"] >= 0
            d2 = l2["home_score"] is not None and l2["home_score"] >= 0
            ga = (l2["home_score"] if d2 else 0) + (l1["away_score"] if d1 else 0)
            gb = (l2["away_score"] if d2 else 0) + (l1["home_score"] if d1 else 0)
            mm = dict(l2)
            mm["week"] = l1["week"]
            mm["home_score"], mm["away_score"] = (ga, gb) if (d1 or d2) else (-1, -1)
            mm["pso_winner"] = l2["pso_winner"] if d2 else ""
            # [2026-11-15 신민용 요청: "1차전 A팀/B팀, 2차전 B팀/A팀으로 — '1차 1-1 · 2차 1-3'은 안 쓰게"]
            # 대진표 칸을 1차전 두 줄 + 2차전 두 줄로 그린다(각 줄 = 그 경기 홈/원정과 그 경기 스코어).
            mm["_legs"] = (l1 if d1 else dict(l1, home_score=-1, away_score=-1),
                           l2 if d2 else dict(l2, home_score=-1, away_score=-1))
            mm["_note"] = ""
            mm["_undecided"] = not (d1 and d2)
            _merged.append(mm)
        for m in _merged:
            # 리그 스테이지는 위에서 이미 순위표로 보여줬으니 브래킷에서는 제외.
            # 플레이오프(PO)부터는 진짜 토너먼트라 브래킷에 포함한다.
            if m.get("stage_raw") == "league" or m["stage"] == "리그 스테이지":
                continue
            hs, as_ = m["home_score"], m["away_score"]
            played  = hs is not None and hs >= 0
            if played and not m.get("_undecided"):
                winner = m["pso_winner"] or (m["home_name"] if hs > as_ else m["away_name"])
            else:
                winner = ""
            if m["home_id"] == my_team_id:
                my_side = "home"
            elif m["away_id"] == my_team_id:
                my_side = "away"
            else:
                my_side = None
            home_nm = m["home_name"]
            away_nm = m["away_name"]
            h_ctry = m.get("home_league", "")
            a_ctry = m.get("away_league", "")
            if h_ctry:
                home_nm = f"{home_nm} ({h_ctry})"
            if a_ctry:
                away_nm = f"{away_nm} ({a_ctry})"
            if played and winner:
                if winner == m["away_name"]:
                    winner = away_nm
                else:
                    winner = home_nm
            _bm = {
                "stage": m["stage"], "week": m["week"],
                "home": home_nm, "away": away_nm,
                "home_flag": "", "away_flag": "",
                "hs": hs if played else -1, "as_": as_ if played else -1,
                "winner": winner, "pso": m["pso_score"] if m["pso_winner"] else "",
                "my_side": my_side,
                "note": m.get("_note", ""),
            }
            if m.get("_legs"):
                # [2026-11-15] 1·2차전 줄 — 이름은 위 home_nm/away_nm과 같은 표기("팀명 (국가)")라 승자 색칠·
                # 다음 라운드 연결(이름 매칭)이 그대로 맞는다. 칸의 home/away(이름 매칭용)는 2차전 기준 그대로.
                def _disp(_nm, _lg):
                    return f"{_nm} ({_lg})" if _lg else _nm
                _bm["legs"] = [
                    {"label": f"{_i}차전",
                     "home": _disp(_l["home_name"], _l.get("home_league", "")),
                     "away": _disp(_l["away_name"], _l.get("away_league", "")),
                     "hs": _l["home_score"] if (_l["home_score"] is not None and _l["home_score"] >= 0) else -1,
                     "as_": _l["away_score"] if (_l["home_score"] is not None and _l["home_score"] >= 0) else -1,
                     "home_mine": _l["home_id"] == my_team_id, "away_mine": _l["away_id"] == my_team_id}
                    for _i, _l in ((1, m["_legs"][0]), (2, m["_legs"][1]))]
            bracket_matches.append(_bm)

        if mode == "ko" and not bracket_matches:
            return None

        if mode == "ko" and bracket_matches:
            lbl_t = QLabel("◼ 토너먼트")
            lbl_t.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
            lay.addWidget(lbl_t)
            rounds = build_rounds_from_matches(bracket_matches, stage_order)
            bracket = BracketWidget(rounds)
            lay.addWidget(bracket)
            self._fit_to_bracket(bracket)

        lay.addStretch()
        outer.setWidget(body)
        return outer

    def _make_domestic_sc_tab(self):
        """[2026-11-15 신설] 🏵 슈퍼컵 > 리그 슈퍼컵 — 국내 슈퍼컵(리그 우승팀 vs 컵 우승팀 단판 결승).
        내 팀이 그 해 우리나라 대회에 없으면 None(탭 안 생김)."""
        from competition import domestic_super_cup_engine as _dsc
        from game_engine import get_state, get_player
        st = get_state(); p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None
        year = st["current_year"]
        matches = _dsc.get_my_domestic_sc_matches_for_schedule(year)
        if not matches:
            return None
        t = _dsc.get_domestic_sc_tournament(year, _dsc._my_country_id(p)) or {}
        my_team_id = p["current_team_id"]

        from PyQt6.QtWidgets import QScrollArea
        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setStyleSheet("QScrollArea{border:none;background:#1e1e1e;}")
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)
        hdr = QLabel(f"🏵 {year}년 {t.get('name') or '리그 슈퍼컵'}")
        hdr.setStyleSheet("color:#d9955b;font-size:14px;font-weight:bold;")
        lay.addWidget(hdr)

        bracket_matches = []
        for m in matches:
            hs, as_ = m["home_score"], m["away_score"]
            played = hs is not None and hs >= 0
            winner = ""
            if played:
                winner = m["pso_winner"] or (m["home_name"] if hs > as_ else m["away_name"])
            my_side = "home" if m["home_id"] == my_team_id else ("away" if m["away_id"] == my_team_id else None)
            bracket_matches.append({
                "stage": "결승", "week": m["week"],
                "home": m["home_name"], "away": m["away_name"],
                "home_flag": "", "away_flag": "",
                "hs": hs if played else -1, "as_": as_ if played else -1,
                "winner": winner, "pso": m["pso_score"] if m["pso_winner"] else "",
                "my_side": my_side, "note": "",
            })
        lbl_t = QLabel("◼ 결승 (단판)")
        lbl_t.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
        lay.addWidget(lbl_t)
        from ui.bracket_widget import BracketWidget, build_rounds_from_matches
        bracket = BracketWidget(build_rounds_from_matches(bracket_matches, {"결승": 0}))
        lay.addWidget(bracket)
        self._fit_to_bracket(bracket)
        lay.addStretch()
        outer.setWidget(body)
        return outer

    def _fit_to_bracket(self, bracket):
        from PyQt6.QtWidgets import QApplication
        sh = bracket.sizeHint()
        want_w = sh.width()  + 80
        want_h = sh.height() + 200
        scr = QApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else None
        max_w = avail.width()  - 40 if avail else 1600
        max_h = avail.height() - 80 if avail else 1000
        target_w = min(max(self.width(),  want_w), max_w)
        target_h = min(max(self.height(), want_h), max_h)
        if target_w > self.width() or target_h > self.height():
            self.resize(target_w, target_h)

    def _make_cwc_tab(self):
        """[2026-07 신설, 신민용 리포트: "클럽월드컵이 경기 일정에 안 뜬다"]
        [2026-07 개편, 신민용 리포트: "클럽월드컵이 컵대회처럼 단순 표로
        뜨는데, 국제대회 예선처럼 좌측 조별 순위표 / 우측 조별 일정으로
        나눠서 보고 싶다"] 조별리그 8개조×4팀 구조는 국제대회 조별리그와
        똑같은 형태이므로, 컵대회식 단순 표 대신 _make_intl_tab의 "groups"
        모드와 같은 2단 분할 레이아웃(좌: 조별 순위표 / 우: 조별 일정,
        _build_grouped_fixture_column 재사용)으로 통일한다. 토너먼트 단계는
        여전히 _make_cwc_bracket_tab에서 따로 그린다."""
        from competition import club_world_cup_engine as cwe
        from game_engine import get_state, get_player
        from PyQt6.QtWidgets import QScrollArea

        st = get_state()
        p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None

        conn = get_conn()
        t = conn.execute(
            "SELECT * FROM cwc_tournaments WHERE year=? AND my_in=1",
            (st["current_year"],)).fetchone()
        if not t:
            conn.close()
            return None
        t = dict(t)
        groups = [r["grp"] for r in conn.execute(
            "SELECT DISTINCT grp FROM cwc_entries WHERE tournament_id=? ORDER BY grp",
            (t["id"],)).fetchall()]
        grp_match_rows = [dict(r) for r in conn.execute(
            """SELECT * FROM cwc_matches WHERE tournament_id=? AND stage='group'
               ORDER BY week, grp, id""", (t["id"],)).fetchall()]
        entries = {e["team_id"]: dict(e) for e in conn.execute(
            "SELECT team_id, team_name, country FROM cwc_entries WHERE tournament_id=?",
            (t["id"],)).fetchall()}
        conn.close()
        if not groups:
            return None

        my_tid = p["current_team_id"]

        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setStyleSheet("QScrollArea{border:none;background:#1e1e1e;}")
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        hdr = QLabel(f"🌍 {t['year']}년 클럽 월드컵 (조별리그)" +
                     (f"  —  현재 성적: {t['my_result']}" if t.get("my_result") else ""))
        hdr.setStyleSheet("color:#4dd2ff;font-size:14px;font-weight:bold;")
        lay.addWidget(hdr)

        # ── 좌: 조별 순위표 / 우: 조별 경기 일정 (2026-07 국제대회 탭과 동일한 2단 레이아웃) ──
        split_row = QHBoxLayout()
        split_row.setSpacing(14)
        left_widget = QWidget()
        left_lay = QVBoxLayout(left_widget)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(10)

        lbl_g = QLabel("◼ 조별리그")
        lbl_g.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
        left_lay.addWidget(lbl_g)

        # [2026-07] 팀명 컬럼은 국가명까지 붙어 길어질 수 있어(예: "레알
        # 마드리드(스페인)") Stretch 대신 ResizeToContents로 실제 필요한
        # 폭을 요구하게 하고, 그 폭에 맞춰 왼쪽 컬럼과 창을 넓힌다 —
        # _build_grouped_fixture_column에서 이미 쓰던 것과 동일한 패턴.
        _max_left_w = 0
        # [2026-11 신민용 요청] 내 팀이 있는 조를 맨 위로(옆 경기 일정도 같은 순서) — 국가대표 조별리그와 같은 규칙.
        _my_grp = next((m["grp"] for m in grp_match_rows
                        if my_tid and my_tid in (m["home_team_id"], m["away_team_id"])), None)
        for g in _my_group_first(groups, _my_grp):
            rows = cwe.get_cwc_group_standings(t["id"], g)
            gt = QTableWidget(len(rows), 7)
            gt.setHorizontalHeaderLabels([f"{g}조", "경기", "승", "무", "패", "득실", "승점"])
            gt.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            gt.verticalHeader().setVisible(False)
            gt.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            gt.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            gt.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            gt.setStyleSheet(
                "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:1px solid #2a2a2a;}"
                "QHeaderView::section{background:#252525;color:#888;border:none;padding:3px;}")

            for i, r in enumerate(rows):
                name = cwe.team_display(r["team_name"], r["country"])
                gd = r["gf"] - r["ga"]
                vals = [name, str(r["p"]), str(r["w"]), str(r["d"]), str(r["l"]),
                        f"{'+' if gd>0 else ''}{gd}", str(r["pts"])]
                is_my = r["team_id"] == my_tid
                color = COLOR_MY if is_my else (COLOR_ADVANCE if i < 2 else COLOR_ELIM)
                for j, v in enumerate(vals):
                    item = QTableWidgetItem(v)
                    if j > 0: item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    item.setForeground(color)
                    gt.setItem(i, j, item)

            gt.setFixedHeight(gt.verticalHeader().defaultSectionSize() * max(len(rows), 1) + 28)
            gt.resizeColumnsToContents()
            _need_w = sum(gt.columnWidth(j) for j in range(gt.columnCount())) + 24
            gt.setMinimumWidth(_need_w)
            _max_left_w = max(_max_left_w, _need_w)
            left_lay.addWidget(gt)

        hint = QLabel("🟢조 1~2위(16강 진출)  🔵내 팀  ⬜조 3~4위(탈락)")
        hint.setStyleSheet("color:#666;font-size:10px;margin-top:4px;")
        left_lay.addWidget(hint)
        left_lay.addStretch()
        left_widget.setMinimumWidth(_max_left_w)

        # 우측: 조별 경기 일정
        right_widget = QWidget()
        right_lay = QVBoxLayout(right_widget)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(6)
        lbl_sched = QLabel("◼ 경기 일정")
        lbl_sched.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
        right_lay.addWidget(lbl_sched)

        fixture_rows = []
        for m in grp_match_rows:
            he = entries.get(m["home_team_id"])
            ae = entries.get(m["away_team_id"])
            fixture_rows.append({
                "week": m["week"], "day": m.get("day"), "grp": m["grp"],
                "home": cwe.team_display(he["team_name"], he["country"]) if he else "?",
                "away": cwe.team_display(ae["team_name"], ae["country"]) if ae else "?",
                "home_score": m["home_score"], "away_score": m["away_score"],
                "pso_winner": m["pso_winner"],
                "is_my": m["home_team_id"] == my_tid or m["away_team_id"] == my_tid,
            })
        right_lay.addWidget(self._build_grouped_fixture_column(
            fixture_rows, {}, None, p, t["year"],
            group_key="grp", group_label_fmt="{}조 일정", first_key=_my_grp))
        right_lay.addStretch()

        split_row.addWidget(left_widget, 0)
        split_row.addWidget(right_widget, 1)
        lay.addLayout(split_row)
        lay.addStretch()

        _want_total = _max_left_w + getattr(self, "_max_fixture_w_seen", 0) + 60
        if _want_total > self.width():
            from PyQt6.QtWidgets import QApplication
            scr = QApplication.primaryScreen()
            max_w = (scr.availableGeometry().width() - 40) if scr else 1600
            self.resize(min(_want_total, max_w), self.height())

        outer.setWidget(body)
        return outer

    def _make_cwc_bracket_tab(self):
        """[2026-07 신설, 신민용 확정: "클럽월드컵도 기본탭/본선으로 나눠야"]
        16강~결승/3·4위전을 챔스·컵대회와 같은 토너먼트 대진표로 보여준다."""
        from competition import club_world_cup_engine as cwe
        from game_engine import get_state, get_player

        st = get_state()
        p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None

        conn = get_conn()
        t = conn.execute(
            "SELECT * FROM cwc_tournaments WHERE year=? AND my_in=1",
            (st["current_year"],)).fetchone()
        if not t:
            conn.close()
            return None
        t = dict(t)

        my_tid = p["current_team_id"]
        rows = [dict(r) for r in conn.execute(
            """SELECT * FROM cwc_matches WHERE tournament_id=?
               AND stage IN ('R16','QF','SF','TP','F')
               ORDER BY CASE stage WHEN 'R16' THEN 0 WHEN 'QF' THEN 1
                        WHEN 'SF' THEN 2 WHEN 'TP' THEN 3 WHEN 'F' THEN 3 END,
               id ASC""", (t["id"],)).fetchall()]
        if not rows:
            conn.close()
            return None

        entries = {r["team_id"]: dict(r) for r in conn.execute(
            "SELECT * FROM cwc_entries WHERE tournament_id=?", (t["id"],)).fetchall()}
        conn.close()

        def _nm(team_id):
            if not team_id:
                return "미정"   # _precreate_cwc_ko_shell의 placeholder(0) — 아직 진출팀 미정
            e = entries.get(team_id)
            return cwe.team_display(e["team_name"], e["country"]) if e else "?"

        stage_ko = {"R16": "16강", "QF": "8강", "SF": "4강", "F": "결승", "TP": "3/4위전"}
        stage_order = {"R16": 0, "QF": 1, "SF": 2, "F": 3, "TP": 3}

        bracket_matches = []
        for m in rows:
            hs, as_ = m["home_score"], m["away_score"]
            played = hs is not None and hs >= 0
            home_nm, away_nm = _nm(m["home_team_id"]), _nm(m["away_team_id"])
            if played:
                winner_id = m["pso_winner"] or (m["home_team_id"] if hs > as_ else m["away_team_id"])
                winner = home_nm if winner_id == m["home_team_id"] else away_nm
            else:
                winner = ""
            if m["home_team_id"] == my_tid: my_side = "home"
            elif m["away_team_id"] == my_tid: my_side = "away"
            else: my_side = None
            bracket_matches.append({
                "stage": stage_ko.get(m["stage"], m["stage"]), "week": m["week"],
                "home": home_nm, "away": away_nm, "home_flag": "", "away_flag": "",
                "hs": hs if played else -1, "as_": as_ if played else -1,
                "winner": winner, "pso": m["pso_score"] if m["pso_winner"] else "",
                "my_side": my_side,
            })

        from PyQt6.QtWidgets import QScrollArea
        from ui.bracket_widget import BracketWidget, build_rounds_from_matches

        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setStyleSheet("QScrollArea{border:none;background:#1e1e1e;}")
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        hdr = QLabel(f"🌍 {t['year']}년 클럽 월드컵  (본선: 16강~)" +
                     (f"  —  현재 성적: {t['my_result']}" if t.get("my_result") else ""))
        hdr.setStyleSheet("color:#4dd2ff;font-size:14px;font-weight:bold;")
        lay.addWidget(hdr)

        lbl_t = QLabel("◼ 토너먼트")
        lbl_t.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
        lay.addWidget(lbl_t)

        stage_order_named = {stage_ko.get(k, k): v for k, v in stage_order.items()}
        rounds = build_rounds_from_matches(bracket_matches, stage_order_named)
        bracket = BracketWidget(rounds)
        lay.addWidget(bracket)
        self._fit_to_bracket(bracket)

        lay.addStretch()
        outer.setWidget(body)
        return outer

    def _make_po_tab(self):
        """[2026-07 신설, 신민용 리포트: "경기 일정 창에 승강전 탭이 안
        뜬다"] 클럽월드컵 본선 탭과 동일한 패턴 — 44주에 내 팀이 승강
        플레이오프에 걸렸으면(브래킷 어느 자리든) 대진표로 보여준다."""
        from competition import promotion_playoff_engine as ppe
        from game_engine import get_state, get_player

        st = get_state()
        p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None

        t = ppe.get_my_po_tournament(p["current_team_id"], st["current_year"])
        if not t:
            return None

        bracket_matches = ppe.get_po_bracket_matches(t["id"])
        if not bracket_matches:
            return None

        from PyQt6.QtWidgets import QScrollArea
        from ui.bracket_widget import BracketWidget, build_rounds_from_matches

        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setStyleSheet("QScrollArea{border:none;background:#1e1e1e;}")
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        # [2026-12-22 권역 리그] 미국 1부는 같은 탭에 MLS컵 플레이오프 대진표가 뜬다(38~43주)
        from competition import league_regions as _LR
        _mls = t["rule_id"] == _LR.MLS_RULE_ID
        hdr = QLabel(f"🏆 {t['year']}년 {_LR.COMP_LABEL}  (38~43주 · 1라운드는 3전 2선승 — 승수 표시)" if _mls
                     else f"⚖ {t['year']}년 승강 플레이오프  (44주)")
        hdr.setStyleSheet("color:#ffee55;font-size:14px;font-weight:bold;")
        lay.addWidget(hdr)

        lbl_t = QLabel("◼ 대진표")
        lbl_t.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
        lay.addWidget(lbl_t)

        # bracket_matches의 stage는 이미 한글("예선"/"준결승"/"하위리그
        # 결승"/"최종 승강전")이라 stage_order도 한글 키로 바로 준다 —
        # promotion_playoff_engine.get_po_bracket_matches 참고.
        stage_order_named = {"예선": 0, "준결승": 0, "하위리그 결승": 1, "최종 승강전": 2}
        if _mls:
            stage_order_named = _LR.STAGE_ORDER
            # 와일드카드(권역별 1경기)는 1라운드 8칸 중 2칸에만 이어져 대진표 연결선이 맞지 않는다 — 위에 한 줄씩 따로
            for _m in [m for m in bracket_matches if m["stage"] == "와일드카드"]:
                _sc = f"{_m['hs']} - {_m['as_']}" if _m["hs"] >= 0 else "vs"
                _sc += f" (승부차기 {_m['pso']})" if _m["pso"] else ""
                _wl = QLabel(f"와일드카드  {_m['home']}  {_sc}  {_m['away']}"
                             + (f"   →  {_m['winner']} 1라운드 진출" if _m["winner"] else ""))
                _wl.setStyleSheet("color:#ccc;font-size:12px;")
                lay.addWidget(_wl)
            bracket_matches = [m for m in bracket_matches if m["stage"] != "와일드카드"]
        rounds = build_rounds_from_matches(bracket_matches, stage_order_named)
        bracket = BracketWidget(rounds)
        lay.addWidget(bracket)
        self._fit_to_bracket(bracket)

        lay.addStretch()
        outer.setWidget(body)
        return outer

    def _make_cup_tab(self, my_view=False):
        """[2026-07 신설] 국내 컵대회(FA컵식) 일정/결과 탭. 챔스처럼 별도
        브래킷 위젯 대신, 라운드가 유동적(팀 수에 따라 N라운드로 이름이
        달라짐)이라 간단한 표로 보여준다 — 라운드/홈팀/스코어/원정팀/결과.

        [2026-07 수정, 신민용 리포트: "컵대회도 내 경기 전체일정처럼 나누는
        게 시각적으로 더 좋지 않아?"] 예전엔 탭 하나에 그 대회 전체 경기를
        (초반 라운드는 팀이 많아 수십 줄) 다 우겨넣고 내 경기만 보라색으로
        구분했는데, 리그 일정 탭처럼 '내 경기'/'전체 일정'으로 아예 탭을
        나눈다 — my_view=True면 내가 낀 경기만 필터링해서 보여준다."""
        from competition import cup_engine
        from game_engine import get_state, get_player, day_to_full_date_str

        st = get_state()
        p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None

        t = cup_engine._my_cup_tournament(p, st["current_year"])
        if not t:
            return None

        conn = get_conn()
        rows = conn.execute(
            """SELECT * FROM cup_matches WHERE tournament_id=?
               ORDER BY round_idx ASC, slot ASC""", (t["id"],)).fetchall()
        conn.close()
        if not rows:
            return None

        # [2026-08 계측 추가] '전체 일정'(my_view=False) 행 수를 _fill_tabs의
        # [PERF-SCHED] 로그에 같이 찍기 위해 저장해둔다 — 팀 수 증가가 실제로
        # 이 탭 크기와 비례하는지 실측으로 확인하기 위함(추측 금지).
        if not my_view:
            self._last_cup_all_rows = len(rows)

        my_tid = p["current_team_id"]
        if my_view:
            # [2026-09 수정, 신민용 리포트: "여름 이적하면 컵 일정이 이상해진다"]
            # 예전엔 "지금 소속팀"만으로 걸러서, 시즌 중 이적하면 이적 전 팀에서
            # 이미 뛴 컵 경기가 이 탭에서 통째로 사라졌다(커리어 기록에는 남아
            # 있는데 일정 화면에서만 안 보임). 경기 행의 is_my(그 경기를 내가
            # 뛴 경기로 확정 기록한 플래그)도 같이 본다 — 이적 전 경기는 is_my로,
            # 이적 후 새 팀 경기는 my_tid로 들어온다.
            rows = [r for r in rows
                    if r["is_my"] or r["home_team_id"] == my_tid or r["away_team_id"] == my_tid]
            if not rows:
                return None

        outer = QWidget()
        lay = QVBoxLayout(outer)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        hdr = QLabel(f"🎖️ {t['year']}년 {t['name']}" +
                     (f"  —  현재 성적: {t['my_result']}" if t.get("my_result") else "") +
                     ("  (내 경기)" if my_view else "  (전체 일정)"))
        hdr.setStyleSheet("color:#c48aff;font-size:14px;font-weight:bold;")
        lay.addWidget(hdr)

        cols = ["라운드", "날짜", "홈팀", "스코어", "원정팀", "결과"]
        tbl = QTableWidget(len(rows), len(cols))
        tbl.setHorizontalHeaderLabels(cols)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        tbl.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        tbl.setStyleSheet(
            "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:none;}"
            "QHeaderView::section{background:#252525;color:#888;border:none;padding:4px;}")

        conn = get_conn()
        # [2026-08 최적화, 신민용 요청] 경기 행마다 cup_entries를 2번씩(홈/원정)
        # 개별 조회하던 N+1 쿼리를, 대회 참가팀 전체를 1회 조회해 team_id→
        # (team_name,tier) 딕셔너리로 캐싱하는 방식으로 바꿨다. 순수 UI
        # 렌더링(화면 표시용 문자열 조립)이라 RNG나 시뮬레이션 결과와는
        # 전혀 무관해 순서를 신경 쓸 필요가 없다.
        entry_map = {
            er["team_id"]: (er["team_name"], er["tier"])
            for er in conn.execute(
                "SELECT team_id, team_name, tier FROM cup_entries WHERE tournament_id=?",
                (t["id"],)).fetchall()
        }
        for i, r in enumerate(rows):
            he = entry_map.get(r["home_team_id"])
            ae = entry_map.get(r["away_team_id"])
            hn = f"{he[0]} ({he[1]}부)" if he else "?"
            an = f"{ae[0]} ({ae[1]}부)" if ae else "?"
            played = r["home_score"] != -1
            score = f"{r['home_score']}-{r['away_score']}" if played else "예정"
            if played and r["pso_winner"]:
                score += f" (승부차기 {r['pso_score']})"
            is_my = r["home_team_id"] == my_tid or r["away_team_id"] == my_tid
            if not played:
                result = ""
            elif r["pso_winner"]:
                result = "승" if r["pso_winner"] == my_tid else "패"
            else:
                w = r["home_team_id"] if r["home_score"] > r["away_score"] else r["away_team_id"]
                result = "승" if w == my_tid else ("무" if r["home_score"] == r["away_score"] else "패")
            from game_engine import _week_intl_cl_day
            # [2026-07 버그 수정] 저장된 day가 있으면 그대로 쓰고, 없을
            # 때만(컵대회는 아직 Phase 2 생성 시점 day 배정 전이라 대부분
            # 이 경로) 예전 방식으로 근사.
            # [2026-07 버그 수정] rows가 sqlite3.Row라 .get()이 없음
            # (AttributeError). "day" in r.keys()로 존재 여부 확인 후 접근.
            _stored_day = r["day"] if ("day" in r.keys() and r["day"]) else None
            _cup_day = _stored_day or (_week_intl_cl_day(r["week"], p) if r["week"] is not None else 1)
            date_str = day_to_full_date_str(t["year"], _cup_day)
            # my_view 탭은 어차피 전부 내 경기라서 결과를 항상 보여주고,
            # 전체 일정 탭은 예전처럼 내 경기가 아니면 결과란을 비운다.
            vals = [r["round_name"], date_str, hn, score, an, result if (my_view or is_my) else ""]
            for j, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                if j in (0, 1, 3, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if is_my:
                    item.setForeground(QColor("#c48aff"))
                tbl.setItem(i, j, item)
        conn.close()
        lay.addWidget(tbl)
        return outer

    def _make_lower_cup_tab(self, my_view=False):
        """3·4부컵 일정/결과 탭 — _make_cup_tab과 100% 동일한 패턴,
        cup_matches/cup_entries 대신 lower_cup_matches/lower_cup_entries,
        보라(#c48aff) 대신 청록(#00A6A6). lower_cup_matches.day는 항상
        실제 값이 채워져 있어(예선 유무와 무관하게 start_lower_cup 단계
        에서 이미 확정) 컵대회처럼 _week_intl_cl_day로 근사할 필요가 없다."""
        from competition import lower_cup_engine
        from game_engine import get_state, get_player, day_to_full_date_str

        st = get_state()
        p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None

        t = lower_cup_engine._my_lower_cup_tournament(p, st["current_year"])
        if not t or not self._my_team_in_lower_cup(t["id"], p["current_team_id"]):
            return None
        return self._cup_table_widget(t, p, "lower_cup_matches", "lower_cup_entries", "🎗️", "#00A6A6", my_view)

    def _make_carabao_tab(self, my_view=False, prelim=False):
        """[2026-12-13 신설] 카라바오컵 일정/결과 표 — 3·4부컵과 같은 표(_cup_table_widget)에 표 이름·아이콘·색만
        바꿔 넘긴다. [2026-12-14] prelim=True면 예선 라운드(예비 라운드·1·2라운드) 전체 경기만 — 내 경기는 색으로 강조."""
        from game_engine import get_state, get_player
        st = get_state(); p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None
        t = self._my_carabao_t(p, st["current_year"])
        if not t:
            return None
        return self._cup_table_widget(t, p, "carabao_matches", "carabao_entries", "🥤", self._CARABAO_COLOR, my_view,
                                      rounds=(self._CARABAO_PRELIM_ROUNDS if prelim else None),
                                      view_label=("예선" if prelim else None))

    def _make_carabao_bracket_tab(self):
        """[2026-12-13 신설] 카라바오컵 본선 대진표(32강~결승) — 국내컵·3·4부컵 공용 _cup_bracket_widget 재사용."""
        from game_engine import get_state, get_player
        st = get_state(); p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None
        t = self._my_carabao_t(p, st["current_year"])
        if not t:
            return None
        return self._cup_bracket_widget(t, p, "carabao_matches", "carabao_entries", "🥤", self._CARABAO_COLOR)

    def _cup_table_widget(self, t, p, match_tbl, entry_tbl, icon, color, my_view=False, rounds=None, view_label=None):
        """3·4부컵·카라바오컵 공용 일정/결과 표(예전 _make_lower_cup_tab 본문 — 표 이름·아이콘·색만 인자로).
        rounds: 이 라운드 이름들만(None = 전부). view_label: 제목 끝 괄호 글자(None = 내 경기/전체 일정)."""
        from game_engine import day_to_full_date_str
        conn = get_conn()
        rows = conn.execute(
            f"""SELECT * FROM {match_tbl} WHERE tournament_id=?
               ORDER BY round_idx ASC, slot ASC""", (t["id"],)).fetchall()
        conn.close()
        if rounds is not None:
            rows = [r for r in rows if r["round_name"] in rounds]
        if not rows:
            return None

        my_tid = p["current_team_id"]
        if my_view:
            # [2026-09 수정, 신민용 리포트: "여름 이적하면 컵 일정이 이상해진다"]
            # 예전엔 "지금 소속팀"만으로 걸러서, 시즌 중 이적하면 이적 전 팀에서
            # 이미 뛴 컵 경기가 이 탭에서 통째로 사라졌다(커리어 기록에는 남아
            # 있는데 일정 화면에서만 안 보임). 경기 행의 is_my(그 경기를 내가
            # 뛴 경기로 확정 기록한 플래그)도 같이 본다 — 이적 전 경기는 is_my로,
            # 이적 후 새 팀 경기는 my_tid로 들어온다.
            rows = [r for r in rows
                    if r["is_my"] or r["home_team_id"] == my_tid or r["away_team_id"] == my_tid]
            if not rows:
                return None

        outer = QWidget()
        lay = QVBoxLayout(outer)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        hdr = QLabel(f"{icon} {t['year']}년 {t['name']}" +
                     (f"  —  현재 성적: {t['my_result']}" if t.get("my_result") else "") +
                     (f"  ({view_label})" if view_label else ("  (내 경기)" if my_view else "  (전체 일정)")))
        hdr.setStyleSheet(f"color:{color};font-size:14px;font-weight:bold;")
        lay.addWidget(hdr)

        cols = ["라운드", "날짜", "홈팀", "스코어", "원정팀", "결과"]
        tbl = QTableWidget(len(rows), len(cols))
        tbl.setHorizontalHeaderLabels(cols)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        tbl.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        tbl.setStyleSheet(
            "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:none;}"
            "QHeaderView::section{background:#252525;color:#888;border:none;padding:4px;}")

        conn = get_conn()
        entry_map = {
            er["team_id"]: (er["team_name"], er["tier"])
            for er in conn.execute(
                f"SELECT team_id, team_name, tier FROM {entry_tbl} WHERE tournament_id=?",
                (t["id"],)).fetchall()
        }
        for i, r in enumerate(rows):
            he = entry_map.get(r["home_team_id"])
            ae = entry_map.get(r["away_team_id"])
            hn = f"{he[0]} ({he[1]}부)" if he else "?"
            an = f"{ae[0]} ({ae[1]}부)" if ae else "?"
            played = r["home_score"] != -1
            score = f"{r['home_score']}-{r['away_score']}" if played else "예정"
            if played and r["pso_winner"]:
                score += f" (승부차기 {r['pso_score']})"
            is_my = r["home_team_id"] == my_tid or r["away_team_id"] == my_tid
            if not played:
                result = ""
            elif r["pso_winner"]:
                result = "승" if r["pso_winner"] == my_tid else "패"
            else:
                w2 = r["home_team_id"] if r["home_score"] > r["away_score"] else r["away_team_id"]
                result = "승" if w2 == my_tid else ("무" if r["home_score"] == r["away_score"] else "패")
            # [2026-12-13] 카라바오컵은 라운드가 만들어진 뒤 그 주 직전에 날짜가 배정된다(배정 전 day=0) — 배정 전이면
            # 주차만 보여준다. 3·4부컵은 day가 항상 채워져 있어 예전과 같다.
            date_str = (day_to_full_date_str(t["year"], r["day"]) if r["day"]
                        else f"{r['week']}주차 (날짜 미정)")
            vals = [r["round_name"], date_str, hn, score, an, result if (my_view or is_my) else ""]
            for j, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                if j in (0, 1, 3, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if is_my:
                    item.setForeground(QColor(color))
                tbl.setItem(i, j, item)
        conn.close()
        lay.addWidget(tbl)
        return outer

    def _make_cup_bracket_tab(self):
        """[2026-07 신설, 개편] 국내 컵대회를 챔피언스/국제대회와 같은
        토너먼트 대진표(브래킷)로 보여준다. 컵대회는 하위 티어부터
        시작해 라운드가 진행될수록 상위 티어가 합류하는 '단계적 합류'
        구조라, 초반 라운드는 참가팀 수가 뒤죽박죽이고 라운드명도
        32강/16강처럼 정형화되지 않는다(_round_name 참고) — 이 상태로
        전체 라운드를 브래킷 하나에 다 우겨넣으면 화면이 지저분해진다는
        지적을 받아, 이 탭은 대진이 안정된 이후(=본선, cup_engine.
        _round_name이 is_pure_ko=True로 표준 강수 이름을 붙이기 시작한
        시점)만 그린다. 그 이전 라운드는 기존 '🎖️ 컵대회' 표 탭에서
        계속 볼 수 있다.

        [2026-08 버그수정, 신민용 리포트: "본선은 라운드가 아닌 ㅁㅁ강으로
        시작하는 것부터인데, 16강부터 시작하는 나라가 8강부터 뜬다"]
        예전엔 본선 시작을 무조건 '8강'으로 하드코딩해서(round_name IN
        ('8강','4강','결승','3·4위전')), 컵대회 참가팀이 많아 본선이
        16강/32강/64강부터 시작하는 나라는 그 앞 표준 강수 라운드들이
        통째로 잘려나갔다 — _round_name이 이미 "표준 강수 이름이 붙었으면
        그게 곧 본선 시작"이라는 판정을 끝내주므로, 여기서 다시 '8강'
        하나로 하드코딩할 필요가 없다. 표준 강수 이름 집합 전체를 걸러서
        실제로 존재하는 가장 이른 라운드부터(64강이든 16강이든 8강이든)
        자동으로 잡는다."""
        from competition import cup_engine
        from game_engine import get_state, get_player

        st = get_state()
        p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None

        t = cup_engine._my_cup_tournament(p, st["current_year"])
        if not t:
            return None
        return self._cup_bracket_widget(t, p, "cup_matches", "cup_entries", "🎖️", "#c48aff")

    def _make_lower_cup_bracket_tab(self):
        """[2026-12 신설, 신민용 리포트: "컵 대회는 본선 토너먼트가 뜨는데 3부/4부컵은 안 뜬다"] 3·4부컵도 국내
        컵대회와 같은 본선 대진표 — 3·4부컵은 국내컵과 같은 라운드 이름 규칙(cup_engine._round_name)을 쓰므로
        같은 그리기(_cup_bracket_widget)에 표 이름·색만 바꿔 넘긴다. 내 팀이 참가하지 않은 3·4부컵이면 탭 없음."""
        from competition import lower_cup_engine
        from game_engine import get_state, get_player

        st = get_state()
        p = get_player()
        if not st or not p or not p.get("current_team_id"):
            return None
        t = lower_cup_engine._my_lower_cup_tournament(p, st["current_year"])
        if not t or not self._my_team_in_lower_cup(t["id"], p["current_team_id"]):
            return None
        return self._cup_bracket_widget(t, p, "lower_cup_matches", "lower_cup_entries", "🎗️", "#00A6A6")

    def _cup_bracket_widget(self, t, p, match_tbl, entry_tbl, icon, color):
        """국내컵·3·4부컵 공용 본선 대진표(예전 _make_cup_bracket_tab 본문 — 표 이름·아이콘·색만 인자로)."""
        # cup_engine._round_name의 표준 강수 명칭 전체(챔스처럼 64강까지
        # 갈 수 있는 대형 컵대회도 커버) — is_pure_ko=True일 때만 붙는
        # 이름들이라, 이 이름이 붙어있다는 것 자체가 "이미 본선"이라는 뜻.
        _STANDARD_STAGES = ["64강", "32강", "16강", "8강", "4강", "결승"]

        my_tid = p["current_team_id"]
        conn = get_conn()
        rows = [dict(r) for r in conn.execute(
            f"""SELECT * FROM {match_tbl} WHERE tournament_id=?
               AND round_name IN (?,?,?,?,?,?,'3·4위전')
               ORDER BY round_idx ASC, id ASC""",
            (t["id"], *_STANDARD_STAGES)).fetchall()]
        if not rows:
            conn.close()
            return None

        entries = {r["team_id"]: dict(r) for r in conn.execute(
            f"SELECT * FROM {entry_tbl} WHERE tournament_id=?", (t["id"],)).fetchall()}
        conn.close()

        def _nm(team_id):
            e = entries.get(team_id)
            if not e:
                return "?"
            return f"{e['team_name']} ({e['tier']}부)"

        # 라운드 순서 — 실제로 존재하는 표준 강수만 뽑아서(64강이든 16강
        # 이든 8강이든, 그 대회가 실제로 본선을 시작하는 지점부터) 순서를
        # 매긴다. 3·4위전은 결승과 같은 주차라 옆에 배치(기존과 동일).
        present_stages = [s for s in _STANDARD_STAGES
                           if any(r["round_name"] == s for r in rows)]
        stage_order = {name: i for i, name in enumerate(present_stages)}
        if "결승" in stage_order:
            stage_order["3·4위전"] = stage_order["결승"]
        _start_stage = present_stages[0] if present_stages else "8강"

        bracket_matches = []
        for m in rows:
            hs, as_ = m["home_score"], m["away_score"]
            played = hs is not None and hs >= 0
            home_nm = _nm(m["home_team_id"])
            away_nm = _nm(m["away_team_id"])
            if played:
                winner_id = m["pso_winner"] or (m["home_team_id"] if hs > as_ else m["away_team_id"])
                winner = home_nm if winner_id == m["home_team_id"] else away_nm
            else:
                winner = ""
            if m["home_team_id"] == my_tid:
                my_side = "home"
            elif m["away_team_id"] == my_tid:
                my_side = "away"
            else:
                my_side = None
            bracket_matches.append({
                "stage": m["round_name"], "week": m["week"],
                "home": home_nm, "away": away_nm,
                "home_flag": "", "away_flag": "",
                "hs": hs if played else -1, "as_": as_ if played else -1,
                "winner": winner, "pso": m["pso_score"] if m["pso_winner"] else "",
                "my_side": my_side,
            })

        from PyQt6.QtWidgets import QScrollArea
        from ui.bracket_widget import BracketWidget, build_rounds_from_matches

        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setStyleSheet("QScrollArea{border:none;background:#1e1e1e;}")
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        hdr = QLabel(f"{icon} {t['year']}년 {t['name']}  (본선: {_start_stage}~)" +
                     (f"  —  현재 성적: {t['my_result']}" if t.get("my_result") else ""))
        hdr.setStyleSheet(f"color:{color};font-size:14px;font-weight:bold;")
        lay.addWidget(hdr)

        lbl_t = QLabel("◼ 토너먼트")
        lbl_t.setStyleSheet("color:#00cc44;font-weight:bold;font-size:12px;")
        lay.addWidget(lbl_t)

        rounds = build_rounds_from_matches(bracket_matches, stage_order)
        bracket = BracketWidget(rounds)
        lay.addWidget(bracket)
        self._fit_to_bracket(bracket)

        lay.addStretch()
        outer.setWidget(body)
        return outer

    def _build_grouped_fixture_column(self, rows, flags, nat, p, year,
                                       group_key="grp", group_label_fmt="{}조", first_key=None,
                                       my_first_label=None):
        """[2026-07 개편] '경기 일정'을 좌측 조별 순위표와 같은 톤으로,
        그룹(또는 라운드)별 카드로 나눠서 보여준다. 예전엔 표 하나에
        모든 그룹이 뒤섞여 있어서 좌측과 스타일이 안 맞고 알아보기
        어려웠다. 날짜도 'N주차' 대신 실제 달력 날짜로 표시한다
        (컵대회 탭에서 쓰던 _week_intl_cl_day + day_to_full_date_str 조합
        재사용 — 그 주 국제/컵 경기가 실제로 열리는 요일을 그대로 따름)."""
        from game_engine import _week_intl_cl_day, day_to_full_date_str

        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)

        by_group = {}
        for m in rows:
            by_group.setdefault(m.get(group_key), []).append(m)

        # [2026-11] first_key(내가 속한 조)가 있으면 그 조를 맨 위로 — 나머지는 예전 순서.
        _groups = []
        for key in sorted(by_group.keys(), key=lambda k: (first_key is None or k != first_key, k is None, k)):
            _groups.append((group_label_fmt.format(key) if key not in (None, "") else "일정",
                            by_group[key], False))
        # [2026-11-15 신민용 요청: "챔스처럼 리그 스테이지가 있으면 맨 위에 내 경기만 모아둔 일정, 그 아래 모든
        # 팀 일정"] my_first_label이 오면 내 팀 경기만 날짜순으로 모은 표를 맨 위에 하나 더 둔다(아래 주차별
        # 전체 일정은 그대로 — 내 경기도 거기 같이 남는다).
        if my_first_label:
            _mine = sorted((m for m in rows if m.get("is_my")),
                           key=lambda m: (m.get("week") or 0, m.get("day") or 0))
            if _mine:
                _groups.insert(0, (my_first_label, _mine, True))

        for label_txt, group_rows, _is_mine_box in _groups:
            lbl = QLabel(label_txt)
            lbl.setStyleSheet("color:#66ccff;font-size:12px;font-weight:bold;" if _is_mine_box
                              else "color:#888;font-size:11px;font-weight:bold;")
            col.addWidget(lbl)

            tbl = QTableWidget(len(group_rows), 4)
            tbl.setHorizontalHeaderLabels(["날짜", "홈", "스코어", "원정"])
            tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            tbl.verticalHeader().setVisible(False)
            tbl.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            tbl.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            # [2026-07 버그수정, 신민용 리포트] 예전엔 홈/원정 컬럼이 Stretch라
            # 창 폭에 맞춰 팀명이 그냥 잘렸다("...") — ResizeToContents로 바꿔서
            # 테이블 자체가 팀명 길이만큼 필요한 폭을 요구하게 하고, 아래에서
            # 창 크기를 그 폭에 맞춰 늘려준다.
            tbl.setStyleSheet(
                "QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:1px solid #2a2a2a;}"
                "QHeaderView::section{background:#252525;color:#888;border:none;padding:3px;}")

            for i, m in enumerate(group_rows):
                home, away = m["home"], m["away"]
                home_flag = flags.get(home, "")
                away_flag = flags.get(away, "")
                hs, as_ = m["home_score"], m["away_score"]
                played = hs is not None and hs >= 0
                score = f"{hs}-{as_}" if played else "예정"
                if played and m.get("pso_winner"):
                    score += "(PSO)"
                is_my = m["is_my"] if "is_my" in m else bool(nat and nat in (home, away))
                # [2026-07 버그 수정] 예전엔 m["day"](Phase 2에서 생성 시점에
                # 미리 계산해둔 실제 날짜)를 무시하고 매번 _week_intl_cl_day로
                # 새로 계산했다 — 여러 라운드가 같은 week 번호를 공유하는
                # 경우(예선처럼 라운드 간격이 7일 미만) 서로 다른 라운드가
                # 같은 날짜로 뭉쳐 보이는 원인이었다. 이제 저장된 day가
                # 있으면 그대로 쓰고, 없을 때(옛 세이브 등)만 예전 방식으로
                # 근사한다.
                day = m.get("day") or _week_intl_cl_day(m["week"], p)
                date_str = day_to_full_date_str(year, day)
                vals = [date_str, f"{home_flag}{home}", score, f"{away_flag}{away}"]
                # [2026-11 신민용 요청: "맨 위 내 경기는 어차피 다 내 경기라 따로 표시할 필요가 없으니, 경기 전엔
                # 리그처럼 반투명, 결과에 따라 승리 초록·패배 빨강·무승부 흰색"] 맨 위 내 경기 표만 결과 색 —
                # 아래 주차별 전체 일정 표에서는 예전처럼 내 경기를 청록으로 구분한다.
                _row_fg = None
                if _is_mine_box:
                    _side = m.get("my_side")
                    if not played or _side is None:
                        _row_fg = COLOR_PENDING
                    else:
                        _mine, _opp = (hs, as_) if _side == "home" else (as_, hs)
                        if _mine == _opp and m.get("pso_winner"):
                            _won = str(m["pso_winner"]) in str(home if _side == "home" else away)
                            _row_fg = COLOR_RESULT_WIN if _won else COLOR_RESULT_LOSS
                        else:
                            _row_fg = (COLOR_RESULT_WIN if _mine > _opp else
                                       (COLOR_RESULT_LOSS if _mine < _opp else COLOR_RESULT_DRAW))
                elif is_my:
                    _row_fg = COLOR_MY
                elif not played:
                    _row_fg = COLOR_PENDING
                for j, v in enumerate(vals):
                    item = QTableWidgetItem(v)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if _row_fg is not None:
                        item.setForeground(_row_fg)
                    tbl.setItem(i, j, item)
            tbl.setFixedHeight(tbl.verticalHeader().defaultSectionSize() * max(len(group_rows), 1) + 28)
            tbl.resizeColumnsToContents()
            _need_w = sum(tbl.columnWidth(j) for j in range(tbl.columnCount())) + 40
            tbl.setMinimumWidth(_need_w)
            col.addWidget(tbl)
            _max_fixture_w = max(getattr(self, "_max_fixture_w_seen", 0), _need_w)
            self._max_fixture_w_seen = _max_fixture_w

        # [2026-07 버그수정] 위에서 계산한 '팀명이 안 잘리는 최소 폭'만큼
        # 창이 좁으면 늘려준다 — 왼쪽 순위표 폭(대략 320)까지 감안.
        _want_total = getattr(self, "_max_fixture_w_seen", 0) + 360
        if _want_total > self.width():
            from PyQt6.QtWidgets import QApplication
            scr = QApplication.primaryScreen()
            max_w = (scr.availableGeometry().width() - 40) if scr else 1600
            self.resize(min(_want_total, max_w), self.height())

        return box

    def _make_table(self, data, my_view=True):
        """리그 일정 표.
        [2026-10 신설, 신민용 요청: "전체 일정에서 상세 필터로 각 팀들 기록을 확인할 수
        있게 — 매년 리그에 속한 팀이 바뀌는 것도 생각해야 해 / 내 경기에도 내가 붙었던
        상대 팀 하나를 고르면 그 팀이랑 붙었던 기록만 뜨게"] 표 위에 팀 필터를 둔다.
          - 전체 일정: 필터 목록은 teams.league_id(43주 승강 즉시 바뀜)가 아니라 이 탭이
            보여주는 그 시즌 그 리그의 실제 경기(data)에 나온 팀들로 만든다 — 그래서
            해마다 승강으로 구성이 바뀌어도, 시즌 막판(44~52주) 승강 직후에도 그 시즌에
            실제로 뛴 팀만 뜬다. 팀을 고르면 그 팀 경기만 남기고 승패·색은 그 팀 기준.
          - 내 경기: 목록은 이번 시즌 내가 실제로 만난 상대 팀들. 고르면 그 팀과의
            경기만 남긴다(승패는 원래대로 내 기준).
        필터 위에 고른 팀의 전적(치른 경기만: 승·무·패, 득·실, 남은 경기)을 보여준다.
        "전체"를 고르면 표 내용·색은 예전과 완전히 같다. 고른 팀은 창이 갱신돼
        표를 다시 만들 때도(하루 진행 등) 유지한다 — 새 목록에 없으면 "전체"로."""
        from PyQt6.QtWidgets import QComboBox
        w   = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0,0,0,0)

        # ── 팀 필터 ──
        my_tid = self.my_team_id
        names = {}
        for r in data:
            names.setdefault(r["home_team_id"], r.get("home_name", "") or "")
            names.setdefault(r["away_team_id"], r.get("away_name", "") or "")
        if my_view:
            opts = sorted(((tid, nm) for tid, nm in names.items() if tid != my_tid),
                          key=lambda x: x[1])
            all_label = "전체 상대"
        else:
            opts = sorted(names.items(), key=lambda x: x[1])
            all_label = "전체 팀"
        bar = QHBoxLayout(); bar.setContentsMargins(0, 0, 0, 4)
        flbl = QLabel("상대 팀" if my_view else "팀")
        flbl.setStyleSheet("color:#888;font-size:12px;")
        combo = QComboBox()
        combo.setFixedHeight(26)
        combo.setStyleSheet(
            "QComboBox{background:#2a2a2a;color:#cccccc;border:1px solid #444;"
            "border-radius:4px;padding:2px 8px;font-size:12px;min-width:180px;}"
            "QComboBox:hover{border:1px solid #888;background:#383838;}"
            "QComboBox::drop-down{border:none;width:18px;}"
            "QComboBox QAbstractItemView{background:#1e1e1e;color:#ccc;"
            "selection-background-color:#3a6a3a;border:1px solid #444;outline:none;}")
        combo.addItem(all_label, None)
        for tid, nm in opts:
            combo.addItem(nm, tid)
        summary = QLabel("")
        summary.setStyleSheet("color:#bbbbbb;font-size:12px;padding-left:8px;")
        bar.addWidget(flbl); bar.addWidget(combo); bar.addWidget(summary); bar.addStretch(1)
        lay.addLayout(bar)

        cols = ["날짜", "홈팀", "스코어", "원정팀", "승패"]
        tbl  = QTableWidget(0, len(cols))
        tbl.setHorizontalHeaderLabels(cols)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        tbl.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tbl.setStyleSheet("""
            QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:none;}
            QHeaderView::section{background:#252525;color:#888;border:none;padding:4px;}
        """)

        # [2026-08 최적화, 신민용 리포트: "43→44→45주, 52→1주 렉 없애자"]
        # 예전엔 이 아래 for문 안에서 매 행마다 `from constants import ...`
        # (그리고 심지어 get_state는 game_engine에서 또)를 실행하고 있었다 —
        # "전체 일정" 탭은 리그 시즌 전체 경기(수백 건)를 담으므로 행마다
        # import 문을 도는 오버헤드가 그대로 쌓였다. get_state는 이미 이
        # 파일 맨 위에서 import돼 있어 그대로 재사용하면 되고, constants
        # 쪽 3개만 루프 밖으로 한 번만 꺼내둔다. 결과는 완전히 동일하다.
        from constants import day_to_full_date_str, day_to_week, DAYS_PER_WEEK
        _st0 = get_state()
        _fallback_year = _st0["current_year"] if _st0 else 2000

        def _fill(rows, persp):
            """rows를 표에 채운다. persp = 승패·색을 매길 기준 팀(기본은 내 팀)."""
            tbl.setRowCount(len(rows))
            for i, r in enumerate(rows):
                hs  = r["home_score"]; as_ = r["away_score"]
                score   = f"{hs} - {as_}" if hs >= 0 else "예정"
                is_my   = r["home_team_id"]==persp or r["away_team_id"]==persp
                played  = hs >= 0

                if not played or not is_my:
                    col_wdl = ""
                    wdl_color = "#555555"
                else:
                    if r["home_team_id"] == persp:
                        col_wdl = "승" if hs>as_ else ("무" if hs==as_ else "패")
                    else:
                        col_wdl = "패" if hs>as_ else ("무" if hs==as_ else "승")
                    # [2026-11 신민용 요청] 무승부는 반투명(회색)으로 남지 않게 흰색
                    wdl_color = "#00cc44" if col_wdl=="승" else ("#ffffff" if col_wdl=="무" else "#cc4444")

                if not played:
                    row_color = QColor("#555555")
                elif is_my:
                    if col_wdl == "승":   row_color = QColor("#00cc44")
                    elif col_wdl == "무": row_color = QColor("#ffffff")
                    else:                  row_color = QColor("#cc4444")
                else:
                    row_color = QColor("#aaaaaa")

                _day = r["day"] if r["day"] else (r["week"] - 1) * DAYS_PER_WEEK + 1
                _base_year = r["year"] if r["year"] else _fallback_year
                vals = [day_to_full_date_str(_base_year, _day), r.get("home_name",""), score,
                        r.get("away_name",""), col_wdl]

                for j, v in enumerate(vals):
                    item = QTableWidgetItem(v)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if j == 4:
                        item.setForeground(QColor(wdl_color))
                    else:
                        item.setForeground(row_color)
                    tbl.setItem(i, j, item)

        def _record_text(rows, persp, opp=None):
            """persp 팀의 치른 경기 전적. opp가 있으면 그 상대와의 상대 전적 문구."""
            w_ = d_ = l_ = gf = ga = left = 0
            for r in rows:
                hs = r["home_score"]; as_ = r["away_score"]
                if hs < 0:
                    left += 1
                    continue
                mine, theirs = (hs, as_) if r["home_team_id"] == persp else (as_, hs)
                gf += mine; ga += theirs
                if mine > theirs: w_ += 1
                elif mine == theirs: d_ += 1
                else: l_ += 1
            played = w_ + d_ + l_
            head = f"상대 전적 {played}경기" if opp is not None else f"{played}경기"
            txt = f"{head}  {w_}승 {d_}무 {l_}패 · 득 {gf} 실 {ga}"
            if left:
                txt += f" · 남은 경기 {left}"
            return txt

        if not hasattr(self, "_sched_team_filter"):
            self._sched_team_filter = {}

        def _apply(_idx=None):
            sel = combo.currentData()
            self._sched_team_filter[my_view] = sel
            if sel is None:
                _fill(data, my_tid)
                summary.setText("")
                return
            rows = [r for r in data if r["home_team_id"] == sel or r["away_team_id"] == sel]
            if my_view:
                _fill(rows, my_tid)
                summary.setText(_record_text(rows, my_tid, opp=sel))
            else:
                _fill(rows, sel)
                summary.setText(_record_text(rows, sel))

        # 직전에 고른 팀 복원(새 목록에 있을 때만) — 시그널 연결 전에 맞춰 두고 한 번만 채운다.
        _prev = self._sched_team_filter.get(my_view)
        if _prev is not None:
            _pi = combo.findData(_prev)
            if _pi > 0:
                combo.setCurrentIndex(_pi)
        _apply()
        combo.currentIndexChanged.connect(_apply)

        # [2026-08 최적화, 신민용 리포트: "43→44→45주, 52→1주 렉 없애자"]
        # ResizeToContents 모드를 행 채우기 "전"에 걸어두면 setItem() 호출
        # (전체 일정이면 시즌 전체 경기 수만큼, 수백 회)마다 Qt가 컬럼 폭을
        # 매번 다시 계산했다 — 행을 다 채운 뒤 모드를 적용하면 Qt가 그
        # 시점에 한 번만 계산해서 최종 폭·화면은 완전히 동일하다.
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(tbl)

        tbl.resizeColumnsToContents()
        total_w = sum(tbl.columnWidth(j) for j in range(tbl.columnCount())) + 60
        self.setMinimumWidth(max(700, total_w))
        if self.width() < total_w:
            self.resize(total_w, self.height())

        return w