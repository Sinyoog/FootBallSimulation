"""
ui/standings_window.py  ─  모달리스, 실시간 갱신
"""
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QWidget,
    QTableWidget, QTableWidgetItem, QHeaderView, QPushButton
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor

from game_engine import get_league_standings, get_player, get_state
from database import get_conn
from ui.form_cells import FORM_HEAD, FORM_TIP, form_label, results_from_scores, setup_form_column   # [2026-12-18] 최근 5경기

STYLE = """
QDialog { background:#1e1e1e; color:#ccc; }
QTableWidget { background:#1e1e1e; color:#ccc; gridline-color:#2a2a2a; border:none; font-size:12px; }
QHeaderView::section { background:#252525; color:#888; border:none; padding:4px; }
QTableWidget::item:selected { background:#2a6a2a; }
"""

# [2026-08 신설] 순위 칸을 구역 색으로 채울 때(_fill_table 참고) 그 배경
# 위에서 숫자가 확실히 튀어 보이도록 배경색별 대비 글자색을 지정한다 —
# 밝은 배경(옐로)은 검정, 어둡거나 채도 높은 배경(블루/오렌지/그린/레드)은
# 흰색이 가장 잘 읽힌다(실측 대비 확인).
_ZONE_TEXT_COLOR = {
    "#4466ff": "#ffffff",   # 챔스권 — 블루 배경 + 흰 글자
    "#ff7700": "#000000",   # 유로파권 — 오렌지 배경 + 검정 글자
    "#215131": "#ffffff",   # 컨퍼런스권 — 어두운 그린 배경 + 흰 글자
    "#ffee55": "#000000",   # 승강 PO권 — 옐로 배경 + 검정 글자
    "#ff3333": "#ffffff",   # 강등 확정 — 레드 배경 + 흰 글자
}

class StandingsWindow(QDialog):
    def __init__(self, league_id, my_team_id, lang="ko", parent=None):
        super().__init__(parent)
        from PyQt6.QtCore import Qt
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle("리그 순위표")
        self.setMinimumSize(620, 420)
        self.setStyleSheet(STYLE)
        self.league_id   = league_id
        self.my_team_id  = my_team_id
        self.lang        = lang
        self._build()
        # [최적화] main_window.refresh_all()이 부르는 self.refresh()는 항상
        #   그대로 즉시 다시 그린다(기존 동작 100% 유지 — 이적/승강/국가대표
        #   선발 등 즉시 반영돼야 하는 명시적 갱신 경로).
        #   반대로 5초짜리 배경 타이머는 "창을 그냥 열어두고 보고 있는" 동안
        #   불필요하게 테이블을 통째로 부수고 다시 그리는 게 렉의 원인이었다.
        #   순위표는 하루가 실제로 진행되기 전까진 절대 안 바뀌므로, 타이머
        #   폴링에서만 "직전과 조건이 같으면 건너뛰기"를 적용한다 —
        #   사용자가 보는 결과는 항상 기존과 동일하게 유지된다.
        self._last_sig = self._compute_sig()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll_refresh)
        self._timer.start(5000)

    def pause_refresh(self):
        """[스레드 안전] 백그라운드 워커가 DB에 쓰는 동안 5초 타이머가
        같은 커넥션에 SELECT를 던지지 않도록 잠시 멈춘다."""
        self._timer.stop()

    def resume_refresh(self):
        self._timer.start(5000)

    def _build(self):
        self._lay = QVBoxLayout(self)
        conn = get_conn()
        row  = conn.execute("SELECT name, tier, country_id FROM leagues WHERE id=?",
                             (self.league_id,)).fetchone()
        conn.close()
        self._lname = f"{row['name']} ({row['tier']}부)" if row else "리그"
        self._tier = row["tier"] if row else None
        self._country_id = row["country_id"] if row else None

        self._lbl = QLabel(f"📊 {self._lname}")
        self._lbl.setStyleSheet("color:#00cc44;font-size:15px;font-weight:bold;")
        self._lay.addWidget(self._lbl)

        # [2026-12-22 권역 리그] 미국 1부: 동부 | 서부 | 통합 보기 버튼(권역 시즌이 아니면 숨김)
        self._region_view = None          # None = 내 팀 권역(없으면 첫 권역), 0·1 = 권역, 2 = 통합
        self._region_bar = QWidget()
        _rb = QHBoxLayout(self._region_bar)
        _rb.setContentsMargins(0, 0, 0, 0)
        self._region_btns = []
        for _i in range(3):
            _b = QPushButton("")
            _b.setCheckable(True)
            _b.setStyleSheet("QPushButton{background:#2a2a2a;color:#ccc;border:1px solid #444;border-radius:4px;"
                             "padding:4px 14px;}QPushButton:checked{background:#1a3a1a;color:#00ff66;border-color:#00cc44;}")
            _b.clicked.connect(lambda _c=False, _k=_i: self._on_region_clicked(_k))
            _rb.addWidget(_b)
            self._region_btns.append(_b)
        self._region_note = QLabel("")
        self._region_note.setStyleSheet("color:#888;font-size:11px;")
        _rb.addWidget(self._region_note, 1)
        self._region_bar.hide()
        self._lay.addWidget(self._region_bar)

        # [2026-12-01 신설, 신민용 요청] 순위표 오른쪽에 이번 시즌 리그 득점·도움 순위(1~10위, 실시간 — league_live)
        _hb = QHBoxLayout()
        self._tbl_holder = QVBoxLayout()
        _hb.addLayout(self._tbl_holder, 1)
        # [2026-12-01] 두 표 너비는 내용(선수 이름·팀 이름 길이)에 맞춰 _fit_rank_tables가 정한다 — 창도 그만큼 넓어진다.
        self._rank_panel = QWidget()
        _rp = QVBoxLayout(self._rank_panel)
        _rp.setContentsMargins(6, 0, 0, 0)
        _rp.setSpacing(4)
        _rv = QHBoxLayout()
        _rv.setContentsMargins(0, 0, 0, 0)
        _rv.setSpacing(self._RANK_GAP)
        _rp.addLayout(_rv, 1)

        self._rank_tbls = {}
        self._rank_pids = {}        # 표별 줄 → 선수 id(league_live.ranking의 player_id, 내 선수 = -1)
        self._rank_sel_pid = None   # 마지막으로 이름을 누른 선수(같은 이름을 다시 누르면 상세 창)
        self._rank_popup = None

        for key, title, unit in (("goals", "⚽ 득점 순위", "골"), ("assists", "🅰 도움 순위", "도움")):
            panel = QWidget()
            pv = QVBoxLayout(panel)
            pv.setContentsMargins(0, 0, 0, 0)
            pv.setSpacing(4)

            lb = QLabel(title)
            lb.setStyleSheet("color:#00cc44;font-size:12px;font-weight:bold;")
            pv.addWidget(lb)

            # [2026-12 신민용 요청] 순위 | 선수 | 국적 | 포지션 | 팀 | 골(도움)
            t = QTableWidget(0, 6)
            t.setHorizontalHeaderLabels(["순위", "선수", "국적", "포지션", "팀", unit])
            t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            t.verticalHeader().setVisible(False)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            t.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            # [2026-12-05 신설, 신민용 요청] 선수 이름을 한 번 누르면 그 줄 선택, 같은 이름을 한 번 더 누르면
            # 메인 화면 포메이션에서 선수를 눌렀을 때와 같은 선수 상세 창(이름·OVR·국적 수정 포함)이 뜬다.
            t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
            t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
            t.cellClicked.connect(lambda r, col, _k=key: self._on_rank_cell_clicked(_k, r, col))

            pv.addWidget(t, 1)
            _rv.addWidget(panel)
            self._rank_tbls[key] = t
        # 안내 문구는 두 표 아래 한 줄(예전엔 세 번째 칸으로 붙어 표 폭을 잡아먹었다)
        _note = QLabel("이번 시즌 리그 경기 · 1~10위(같은 기록은 같은 순위 — 그 순위 동점자는 전부 표시)")
        _note.setStyleSheet("color:#666;font-size:10px;")
        _rp.addWidget(_note)
        _hb.addWidget(self._rank_panel)
        self._lay.addLayout(_hb, 1)
        self._tbl = None
        self._fill_table()

        btn = QPushButton("닫기"); btn.clicked.connect(self.close)
        btn.setStyleSheet("background:#2a2a2a;color:#ccc;border:1px solid #444;"
                          "border-radius:4px;padding:6px;")
        self._lay.addWidget(btn)

    def _compute_sig(self, league_id=None, my_team_id=None):
        """순위표가 달라질 수 있는 최소 조건 스냅샷(리그/내팀/진행일자).
        타이머 폴링 전용 — 이 값이 안 바뀌면 하루가 진행되지 않았다는
        뜻이라 순위표 내용은 100% 그대로다."""
        st = get_state()
        return (self.league_id if league_id is None else league_id,
                self.my_team_id if my_team_id is None else my_team_id,
                st.get("current_day") if st else None,
                st.get("current_season") if st else None)

    def _poll_refresh(self):
        """5초 배경 타이머 전용 갱신. refresh()와 같은 저비용 조회(내 팀/리그
        재확인)만 먼저 해보고, 그 결과로 만든 시그니처가 직전과 같으면
        무거운 테이블 재조회·재렌더링을 건너뛴다(성능 최적화). 조건이
        하나라도 바뀌었으면 refresh()를 그대로 호출해 완전히 다시 그린다
        — 즉 사용자가 보는 결과는 항상 기존과 동일하다."""
        p = get_player()
        st = get_state()
        league_id = self.league_id
        my_team_id = self.my_team_id
        if p and p.get("current_team_id"):
            my_team_id = p["current_team_id"]
            # [버그수정 2026-08, 신민용 리포트: "승강전에서 승급/강등되면
            # 바로 반영되는거 같은데, 다음 연도 1주차에 반영돼야 하지
            # 않나 — 경기 일정 다 사라지고 좌측에 정보 없음 뜨더라"]
            # teams.league_id는 43주 승강 처리 즉시 새 리그로 바뀌지만,
            # 44~52주 국제대회 기간엔 이번 시즌 실제 경기가 전부 옛
            # 리그에 남아있다 — _team_league_id_for_season으로 이번
            # 시즌에 실제로 뛴 리그를 먼저 찾고, 없으면(막 이적 직후 등)
            # 지금 소속 리그로 폴백한다.
            from game_engine import _team_league_id_for_season
            conn = get_conn()
            c = conn.cursor()
            season = st.get("current_season") if st else None
            _season_lid = _team_league_id_for_season(c, my_team_id, season) if season else None
            if _season_lid is not None:
                league_id = _season_lid
            else:
                row = c.execute(
                    "SELECT l.id AS lid FROM teams t JOIN leagues l ON t.league_id=l.id WHERE t.id=?",
                    (my_team_id,)).fetchone()
                if row:
                    league_id = row["lid"]
            conn.close()
        sig = self._compute_sig(league_id, my_team_id)
        if sig == self._last_sig:
            return
        self.refresh()

    def refresh(self):
        # 내 팀의 '현재' 소속 리그와 팀 ID를 재조회한다.
        #   - 이적: current_team_id 가 바뀜 → my_team_id 갱신(하이라이트 정확)
        #   - 승강: 같은 팀이라도 소속 league_id 가 바뀜 → league_id 갱신
        # [버그수정 2026-08] _poll_refresh와 동일한 이유로, teams.league_id
        # (지금 소속, 승강 반영 후)가 아니라 이번 시즌에 실제로 뛴 리그를
        # 우선 쓴다. 이번 시즌 경기가 아직 없으면(막 이적 직후) 기존처럼
        # teams.league_id로 폴백한다.
        p = get_player()
        st = get_state()
        if p and p.get("current_team_id"):
            tid = p["current_team_id"]
            self.my_team_id = tid
            from game_engine import _team_league_id_for_season
            conn = get_conn()
            c = conn.cursor()
            season = st.get("current_season") if st else None
            _season_lid = _team_league_id_for_season(c, tid, season) if season else None
            if _season_lid is not None:
                row = c.execute(
                    "SELECT name AS lname, tier, country_id FROM leagues WHERE id=?",
                    (_season_lid,)).fetchone()
                if row:
                    self.league_id = _season_lid
                    self._tier = row["tier"]
                    self._country_id = row["country_id"]
                    new_name = f"{row['lname']} ({row['tier']}부)"
                    if new_name != self._lname:
                        self._lname = new_name
                        self._lbl.setText(f"📊 {self._lname}")
            else:
                row = c.execute(
                    "SELECT l.id AS lid, l.name AS lname, l.tier AS tier, l.country_id AS country_id "
                    "FROM teams t JOIN leagues l ON t.league_id=l.id WHERE t.id=?",
                    (tid,)).fetchone()
                if row:
                    self.league_id = row["lid"]
                    self._tier = row["tier"]
                    self._country_id = row["country_id"]
                    new_name = f"{row['lname']} ({row['tier']}부)"
                    if new_name != self._lname:
                        self._lname = new_name
                        self._lbl.setText(f"📊 {self._lname}")
            conn.close()
        self._fill_table()
        self._last_sig = self._compute_sig()

    _RANK_GAP = 8          # 득점 표와 도움 표 사이
    _RANK_EMPTY_W = 170    # 기록이 없을 때 표 하나 너비

    def _fit_rank_tables(self):
        """[2026-12-01] 두 순위 표를 내용 너비에 딱 맞추고(가로 스크롤·잘림 없음), 오른쪽 패널 전체 너비를 돌려준다.
        높이는 행이 다 보이게(동률이 많아 행이 길면 세로 스크롤)."""
        total = 0
        for t in self._rank_tbls.values():
            t.resizeColumnsToContents()
            w = sum(t.columnWidth(j) for j in range(t.columnCount()))
            w += t.verticalScrollBar().sizeHint().width() + 2 * t.frameWidth() + 4
            if t.rowCount() == 1 and t.columnSpan(0, 0) > 1:   # "아직 기록이 없습니다"
                w = max(w, self._RANK_EMPTY_W)
            t.setFixedWidth(w)
            rows = min(t.rowCount(), 15)
            h = t.horizontalHeader().height() + sum(t.rowHeight(i) for i in range(rows)) + 2 * t.frameWidth() + 2
            t.setMinimumHeight(h)
            total += w
        return total + self._RANK_GAP * (len(self._rank_tbls) - 1) + 6 + 4   # 표 사이 + 패널 왼쪽 여백 + 여유

    def _fill_player_ranks(self):
        """[2026-12-01 신설] 오른쪽 득점·도움 순위 — league_live.ranking(내 리그 이번 시즌, 1~10위)."""
        if not getattr(self, "_rank_tbls", None):
            return
        try:
            from competition import league_live as _ll
            st = get_state() or {}
            conn = get_conn()
            try:
                data = _ll.ranking(conn, self.league_id, st.get("current_year"))
            finally:
                conn.close()
        except Exception as e:
            print("[STANDINGS] 득점·도움 순위 조회 실패:", e)
            data = {}
        for key, t in self._rank_tbls.items():
            rows = data.get(key) or []
            self._rank_pids[key] = [r.get("player_id") for r in rows]
            t.clearSelection()
            t.setRowCount(max(1, len(rows)))
            if not rows:
                t.setSpan(0, 0, 1, t.columnCount())
                it = QTableWidgetItem("아직 기록이 없습니다")
                it.setForeground(QColor("#666"))
                t.setItem(0, 0, it)
                continue
            t.clearSpans()
            for i, r in enumerate(rows):
                _nat = r.get("nationality") or ""   # 국기 이모지는 윈도에서 "KR"처럼 글자로 보여 나라 이름만
                vals = (str(r["rank"]), r["name"], _nat, r.get("position") or "", r["team_name"], str(r["value"]))
                for j, v in enumerate(vals):
                    it = QTableWidgetItem(v)
                    if j in (0, 3, 5):
                        it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if r.get("is_me"):
                        it.setBackground(QColor("#1a3a1a"))
                        it.setForeground(QColor("#00ff66"))
                    t.setItem(i, j, it)
        self._rank_w = self._fit_rank_tables()
        # 갱신으로 표를 다시 그려도 이름을 눌러 둔 선수는 선택 표시를 되살린다(한 번 더 누르면 상세 창).
        _sel = self._rank_sel_pid
        if _sel is not None:
            for key, t in self._rank_tbls.items():
                if _sel in self._rank_pids.get(key, []):
                    t.selectRow(self._rank_pids[key].index(_sel))
                    break
            else:
                self._rank_sel_pid = None

    _RANK_NAME_COL = 1

    def _on_rank_cell_clicked(self, key, row, col):
        """[2026-12-05 신설, 신민용 요청] 이름 칸: 처음 누르면 선택만, 같은 선수 이름을 다시 누르면 선수 상세 창.
        다른 칸을 누르면 선택만 바뀌고 '같은 이름 두 번' 기억은 지운다."""
        pids = self._rank_pids.get(key) or []
        pid = pids[row] if 0 <= row < len(pids) else None
        for k, t in self._rank_tbls.items():   # 다른 표(득점↔도움)의 선택 표시는 지운다
            if k != key:
                t.clearSelection()
        if pid is None or col != self._RANK_NAME_COL:
            self._rank_sel_pid = None
            return
        if self._rank_sel_pid == pid:
            self._open_rank_player_popup(pid)
            return
        self._rank_sel_pid = pid

    def _rank_player_dict(self, pid):
        """선수 상세 창(PlayerStatPopup)에 넘길 선수 정보 — 메인 화면 포메이션과 같은 모양.
        내 선수는 my_player, AI는 ai_players(포메이션과 같은 표시 이름) + 지금 소속 팀·리그. 은퇴 등으로 없으면 None."""
        from competition.league_live import MY_PLAYER_ID
        if pid == MY_PLAYER_ID:
            from constants import ALL_STATS
            p = get_player()
            if not p:
                return None
            pl = {"id": -1, "name": p.get("name", "나"), "position": p.get("position", "MF"),
                  "ovr": p.get("ovr", 40), "is_me": True, "injured": bool(p.get("injured")),
                  "age": p.get("age", 0), "nationality": p.get("nationality", ""),
                  "nationality2": p.get("nationality2", ""), "nationality3": p.get("nationality3", ""),
                  "nationality4": p.get("nationality4", ""),
                  "foot": p.get("foot") or "", "sub_role": p.get("sub_role") or "",
                  **{s_: p.get(s_, 0) for s_ in ALL_STATS}}
            team_id = p.get("current_team_id")
        else:
            from ui.formation_widget import _fetch_single_ai_player
            pl = _fetch_single_ai_player(pid)
            if pl is None:
                return None
            team_id = pl.get("team_id")
        if team_id:
            conn = get_conn()
            try:
                r = conn.execute("SELECT t.name AS club, t.current_tier AS tier, cn.name AS country "
                                 "FROM teams t LEFT JOIN leagues l ON l.id=t.league_id "
                                 "LEFT JOIN countries cn ON cn.id=l.country_id WHERE t.id=?", (team_id,)).fetchone()
            finally:
                conn.close()
            if r:
                pl["club"] = r["club"] or ""
                pl["club_tier"] = r["tier"]
                pl["club_country"] = r["country"] or ""
        return pl

    def _open_rank_player_popup(self, pid):
        pl = self._rank_player_dict(pid)
        if pl is None:
            return
        from ui.formation_widget import PlayerStatPopup
        popup = self._rank_popup
        if popup is not None:
            try:
                popup.isVisible()   # 이미 닫혀 지워진 창인지 확인
            except RuntimeError:
                popup = None
        if popup is not None:
            popup.load_player(pl)   # 이미 떠 있으면 창은 그대로 두고 내용만 바꾼다(포메이션과 같다)
        else:
            popup = PlayerStatPopup(pl, self)
            popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            popup.finished.connect(self._on_rank_popup_closed)
            self._rank_popup = popup
        if not popup.isVisible():
            popup.show()
        popup.raise_()
        popup.activateWindow()

    def _on_rank_popup_closed(self, *_a):
        """상세 창에서 이름을 바꿨을 수 있으니 순위 표 이름을 다시 읽는다."""
        self._rank_popup = None
        try:
            self._fill_table()   # 이름 길이가 바뀌면 순위 표 너비·창 너비도 같이 맞춘다
        except RuntimeError:
            pass   # 순위표 창이 먼저 닫힌 경우

    _CONT_TABLES = (("champions", "cl_tournaments", "cl_entries"),
                    ("europa", "el_tournaments", "el_entries"),
                    ("conference", "ecl_tournaments", "ecl_entries"))
    _CONT_COLOR = {"champions": "#4466ff", "europa": "#ff7700", "conference": "#215131"}

    def _cont_bucket(self, c):
        """이 리그 나라의 대륙대회 대륙 이름(champions_engine.CONTINENT_MAP) — 없으면 None."""
        crow = c.execute("SELECT continent FROM countries WHERE id=?", (self._country_id,)).fetchone()
        if not crow or not crow["continent"]:
            return None
        from competition.champions_engine import CONTINENT_MAP
        return CONTINENT_MAP.get(crow["continent"])

    def season_half(self) -> str:
        """[2026-11-26 신설, 신민용 확정] 순위표 표시 기준 — "first"(상반기) / "second"(하반기).
        날짜가 아니라 대륙대회 상태로 가른다: 이 리그 대륙의 올해 클럽 대회(챔스·유로파·컨퍼런스) 중 하나라도
        끝나지 않았으면 상반기, 전부 끝났으면 하반기. 올해 대회가 아직 안 만들어졌으면(추첨 주 CL_START_WEEK 전)
        상반기, 이 대륙에 올해 대회가 아예 없으면(참가팀 부족 등) 추첨 주부터 하반기로 본다."""
        st = get_state() or {}
        year = st.get("current_year")
        week = st.get("current_week") or 1
        if not year or not self._country_id:
            return "second"
        conn = get_conn()
        try:
            c = conn.cursor()
            cont = self._cont_bucket(c)
            statuses = []
            if cont:
                for _k, ttbl, _e in self._CONT_TABLES:
                    statuses += [r[0] for r in c.execute(
                        f"SELECT status FROM {ttbl} WHERE year=? AND continent=?", (year, cont))]
        finally:
            conn.close()
        if statuses:
            return "first" if any(s != "done" for s in statuses) else "second"
        from competition.champions_engine import CL_START_WEEK
        return "first" if week < CL_START_WEEK else "second"

    def _current_continental_colors(self) -> dict:
        """[2026-11-26 신설] 상반기 — 올해 실제로 대륙대회에 나가는 팀 → 색. 대회가 만들어졌으면 참가 명단(entries)
        그대로, 아직이면(추첨 주 전) 대회 생성과 같은 계산(직전 시즌 최종 순위 워터폴 — start_champions_league ·
        continental_qualification이 쓰는 allocate_continental_slots(대륙, 직전 시즌, 올해))."""
        colors: dict = {}
        st = get_state() or {}
        year, season = st.get("current_year"), st.get("current_season")
        if not year or season is None:
            return colors
        conn = get_conn()
        try:
            c = conn.cursor()
            cont = self._cont_bucket(c)
            if not cont:
                return colors
            made = False
            for comp, ttbl, etbl in self._CONT_TABLES:
                for (tid,) in c.execute(
                        f"""SELECT e.team_id FROM {etbl} e JOIN {ttbl} t ON t.id = e.tournament_id
                            WHERE t.year=? AND t.continent=?""", (year, cont)):
                    made = True
                    colors.setdefault(tid, self._CONT_COLOR[comp])
        finally:
            conn.close()
        if made or season - 1 < 0:
            return colors
        try:
            from competition.continental_qualification import allocate_continental_slots
            alloc = allocate_continental_slots(cont, season - 1, year)
            for comp, color in self._CONT_COLOR.items():
                if len(alloc.get(comp, [])) < 4:   # start_all_continental_competitions — 4팀 미만이면 대회를 안 만든다
                    continue
                for entry in alloc.get(comp, []):
                    colors.setdefault(entry["team_id"], color)
        except Exception:
            pass
        return colors

    def _compute_zone_colors(self, rows) -> dict:
        """[2026-08 v3.5 신설, 신민용 요청] 리그 순위표 각 팀의 글자색을
        승격/강등/대륙대항전 진출 구간에 맞춰 정한다 — 상자(배경) 색이
        아니라 글자색만 바꾼다.

        규칙:
          - 1부 리그: 챔스(블루)/유로파(오렌지)/컨퍼런스(연두) 진출 구간
            — center_panel 주간 일정 카드와 같은 색. 국내 순위표에서
            "지금 이대로 시즌이 끝나면 어디 나가는지" 실시간 미리보기다
            (continental_qualification.allocate_continental_slots를 그대로
            재사용 — 실제 대회 배정과 완전히 같은 워터폴 로직).
          - 승격 가능 리그(자기보다 위 부가 있는 리그): 자동 승격(블루) +
            승강 플레이오프권(옐로).
          - 강등 가능 리그(자기보다 아래 부가 있는 리그): 자동 강등(레드) +
            승강 플레이오프권(옐로) — game_engine._get_promotion_policy/
            _get_po_bracket_size를 그대로 재사용해서 실제 승강 로직과
            정확히 같은 인원수를 쓴다.
          - 겹치는 경우(작은 나라라 대륙대항전 슬롯이 강등권까지 파고드는
            드문 케이스): 대륙대항전 색이 항상 우선(더 특수한 상태라서) —
            그 팀의 대륙대항전 진출이 실제로 끝나면(시즌 종료 시점에
            워터폴 배정이 최종 확정되면) 자연히 다음 시즌부턴 강등 표시로
            넘어간다.
        """
        colors: dict = {}
        if not self._tier or not self._country_id:
            return colors
        # [2026-11-26 신설, 신민용 확정] 상반기·하반기 표시 기준 분리 — season_half() 참고.
        #   상반기: 올해 실제로 대륙대회(챔스·유로파·컨퍼런스)에 나가는 팀만(1부), 승격·강등·PO 표시 없음.
        #   하반기: 아래 기존 표시 그대로(다음 시즌 진출 예상 순위 + 승격·강등·PO).
        if self.season_half() == "first":
            return self._current_continental_colors() if self._tier == 1 else colors
        # [2026-10 병역 시스템 6단계] 군데스리가: 클럽대항전 없음, 자동 승강 없음 —
        # 승강 표시만 뜬다. 2부 1~4위 = 승격 플레이오프권, 1부 6위(최하위) = 승강전권(옐로).
        try:
            from military_service import get_military_country_id
            from constants import MILITARY_PLAYOFF_TEAMS
            _mc = get_conn()
            try:
                _is_mil = get_military_country_id(_mc) == self._country_id
            finally:
                _mc.close()
        except Exception:
            _is_mil = False
        if _is_mil:
            if self._tier == 1:
                if rows:
                    colors[rows[-1]["id"]] = "#ffee55"
            else:
                for r in rows[:MILITARY_PLAYOFF_TEAMS]:
                    colors[r["id"]] = "#ffee55"
            return colors
        conn = get_conn()
        c = conn.cursor()

        # 1) 대륙대항전 진출 구간 (1부 리그만)
        # [2026-08 v3.5 재수정, 신민용 확정: "원래대로 다음 년도 챔스 등이
        # 나갈 것을 표시하게" — 즉 실제 프리미어리그 순위표처럼 "지금
        # 이대로 시즌이 끝나면 다음 시즌 챔스/유로파/컨퍼런스에 나갈
        # 팀"을 라이브로 보여주는 게 맞다.] 직전 시즌 최종 순위로
        # 실제 대회 참가팀이 확정된다는 사실 자체는 맞지만(그건 이미
        # 배정되어 지금 뛰고 있는 대회 얘기), 이 순위표가 보여줘야 하는
        # 건 "그 사실"이 아니라 "지금 순위가 이대로 굳으면 다음 시즌엔
        # 누가 나가는가"라는 실시간 예측이다 — 실제 축구 중계에서
        # 순위표에 챔스권을 색칠하는 것과 같은 개념. continental_
        # qualification.allocate_continental_slots를 현재 시즌 순위로
        # 그대로 재사용(실제 대회 배정과 완전히 같은 워터폴 로직 — 나라별
        # 슬롯 수도 champions_engine.get_cl_slots/유로파·컨퍼런스 순위
        # 기반 배정을 그대로 따르므로, 잉글랜드처럼 슬롯이 많은 나라와
        # 튀르키예처럼 적은 나라 차이도 자동으로 반영된다).
        if self._tier == 1:
            try:
                crow = c.execute("SELECT continent FROM countries WHERE id=?",
                                  (self._country_id,)).fetchone()
                if crow and crow["continent"]:
                    from competition.champions_engine import CONTINENT_MAP
                    cont_bucket = CONTINENT_MAP.get(crow["continent"])
                    if cont_bucket:
                        st = get_state()
                        season = st.get("current_season") if st else None
                        year = st.get("current_year") if st else None
                        if season and year:
                            from competition.continental_qualification import (
                                allocate_continental_slots)
                            alloc = allocate_continental_slots(cont_bucket, season, year)
                            _CONT_COLOR = {"champions": "#4466ff", "europa": "#ff7700",
                                           "conference": "#215131"}
                            for comp_name, color in _CONT_COLOR.items():
                                for entry in alloc.get(comp_name, []):
                                    colors[entry["team_id"]] = color
            except Exception:
                pass

        from game_engine import _get_promotion_policy, _get_po_bracket_size
        team_count = len(rows)

        # 2) 승격 구간(위 부가 존재할 때만)
        upper = c.execute("SELECT id FROM leagues WHERE country_id=? AND tier=?",
                           (self._country_id, self._tier - 1)).fetchone() if self._tier else None
        from competition.league_regions import is_closed      # [2026-12-22] 승강이 없는 경계(미국 1부↔2부 등)는 승격·강등 구간이 없다
        if upper and is_closed(self._country_id, self._tier - 1, c):
            upper = None
        if upper:
            upper_count = c.execute("SELECT COUNT(*) FROM teams WHERE league_id=?",
                                     (upper["id"],)).fetchone()[0]
            policy = _get_promotion_policy(upper_count)
            auto_n = policy["auto"]
            po_n = _get_po_bracket_size(team_count) if policy["po"] else 0
            for i, r in enumerate(rows, start=1):
                if i <= auto_n:
                    colors.setdefault(r["id"], "#4466ff")   # 승격 확정 — 블루
                elif i <= auto_n + po_n:
                    colors.setdefault(r["id"], "#ffee55")   # 승강 PO권 — 옐로

        # 3) 강등 구간(아래 부가 존재할 때만)
        lower = c.execute("SELECT id FROM leagues WHERE country_id=? AND tier=?",
                           (self._country_id, self._tier + 1)).fetchone()
        if lower and is_closed(self._country_id, self._tier, c):
            lower = None
        if lower:
            policy = _get_promotion_policy(team_count)   # 이 리그가 "위 리그" 기준
            auto_n = policy["auto"]
            # [2026-08 v3.5 버그수정, 신민용 리포트: "강등은 확정강등 위에
            # 한 팀만 PO에 참여하는데 왜 4팀이 노란색이야?"] 정확한
            # 지적 — _get_promotion_policy 설계 자체가 "PO는 항상 4팀
            # 브래킷이 마지막 생존권 1장을 놓고 경쟁하지만, 상위 리그는
            # 항상 1팀만 위태로움"이다. 4팀 브래킷은 전부 "아래" 리그
            # 쪽 몫(_get_po_bracket_size)이고, 이 리그(위 리그 역할)는
            # policy["po"] 그대로(0 또는 1)가 PO권 인원이다 — 승격 쪽
            # (아래 리그 자기 자신을 보는 코드, 위 2번 블록)과 혼동해서
            # 여기도 _get_po_bracket_size를 잘못 썼던 게 원인.
            po_n = policy["po"]
            n = team_count
            for i, r in enumerate(rows, start=1):
                if i > n - auto_n:
                    colors.setdefault(r["id"], "#ff3333")   # 강등 확정 — 레드
                elif i > n - auto_n - po_n:
                    colors.setdefault(r["id"], "#ffee55")   # 승강 PO권 — 옐로

        conn.close()
        return colors

    def _on_region_clicked(self, k):
        self._region_view = k
        self._fill_table()

    def _region_rows(self, rows, zone_colors):
        """[2026-12-22 권역 리그] 권역 시즌이면 지금 고른 보기(동부·서부·통합)의 행과 색을 돌려준다. 아니면 그대로."""
        from competition import league_regions as LR
        st = get_state() or {}
        tabs = LR.region_tables(self.league_id, rows, st.get("current_season"))
        self._region_bar.setVisible(bool(tabs))
        if not tabs:
            return rows, zone_colors
        k = self._region_view
        if k is None:
            k = next((i for i, (_n, rs) in enumerate(tabs) if any(r["id"] == self.my_team_id for r in rs)), 0)
        for i, b in enumerate(self._region_btns):
            b.setText(tabs[i][0] if i < 2 else "통합")
            b.setChecked(i == k)
        ch = LR.champion_id(self.league_id, season=st.get("current_season"))
        note = ""
        if ch:
            note = "🏆 MLS컵 우승: " + next((r["name"] for r in rows if r["id"] == ch), "?")
        if k == 2:                       # 통합 = 정규 시즌 순위(승점순), 색은 기존(대항전·강등) 그대로
            self._region_note.setText((note or "정규 시즌 전체 순위" + (
                "" if LR.is_closed(self._country_id, self._tier) else " — 아래쪽 강등은 이 순위 기준")) + (
                "  ·  색 = 올해 대항전 출전팀" if self.season_half() == "first" else
                "  ·  색 = 다음 시즌 대항전 진출권(우승팀 → 동부·서부 1위 → 2위 순서)"))
            return sorted(rows, key=lambda r: (-r["pts"], -r["gd"], -r["goals_for"])), zone_colors
        shown = tabs[k][1]
        # 상반기는 올해 대항전 출전팀 색 그대로, 하반기는 순위 칸을 MLS컵 진출 구간에 쓴다(대항전 진출권은 "통합"에서).
        first = self.season_half() == "first"
        colors = dict(zone_colors) if first else {t: c for t, c in zone_colors.items() if c in ("#ff3333", "#ffee55")}
        if not first:
            for i, r in enumerate(shown[:LR.SEEDS_PER_REGION]):
                colors[r["id"]] = "#00aa66" if i < 7 else "#ff9900"
        self._region_note.setText(note or ("상위 9팀이 MLS컵 플레이오프 진출  ·  색 = 올해 대항전 출전팀" if first else
                                           "초록 = 플레이오프 1라운드(1~7위) · 주황 = 와일드카드(8~9위)"))
        return shown, colors

    def _recent_league_games(self):
        """[2026-12-18] 이번 시즌 이 리그의 치른 경기 [(홈, 원정, 홈 점수, 원정 점수)] — 날짜 순(같은 날은 기록 순).
        순위표(get_league_standings)와 같은 시즌·같은 리그·같은 원본(match_results)만 읽는다."""
        try:
            st = get_state()
            season = st["current_season"] if st else None
            if season is None:
                return []
            conn = get_conn()
            try:
                rows = conn.execute(
                    "SELECT home_team_id, away_team_id, home_score, away_score FROM match_results "
                    "WHERE league_id=? AND season=? AND home_score>=0 AND away_score>=0 "
                    "ORDER BY COALESCE(day, week * 7), id", (self.league_id, season)).fetchall()
            finally:
                conn.close()
            return [tuple(r) for r in rows]
        except Exception as _e:
            print(f"[STANDINGS] 최근 5경기 조회 실패(빈 칸으로 표시): {_e}")
            return []

    def _fill_table(self):
        # [2026-08 계측 추가, 신민용 리포트: "순위표 버튼도 혹시 모르고"]
        # 구조가 단순해서 크게 안 느릴 걸로 예상되지만 확인 차원에서 추가.
        import time as _time_st
        _st_t0 = _time_st.perf_counter()

        if self._tbl:
            self._tbl_holder.removeWidget(self._tbl)
            self._tbl.deleteLater()

        rows = get_league_standings(self.league_id)
        try:                                          # [2026-12-19] 구단주가 바꾼 구단 이름은 화면에서만 바꿔 보인다
            from club import club_owner as _CO
            _cn = _CO.display_team_names([r["id"] for r in rows])
            if _cn:
                rows = [dict(r, name=_cn.get(r["id"], r["name"])) for r in rows]
        except Exception:
            pass
        _st_t1 = _time_st.perf_counter()
        zone_colors = self._compute_zone_colors(rows)
        rows, zone_colors = self._region_rows(rows, zone_colors)   # [2026-12-22 권역 리그]
        # [2026-12-18 신민용 요청: "순위표 우측 끝에 최근 5경기"] 마지막 칸 — ui.form_cells(게임 모드 순위표와 같은 표시)
        cols = ["순위","팀명","승","무","패","득점","실점","득실","승점", FORM_HEAD]
        tbl  = QTableWidget(len(rows), len(cols))
        tbl.setHorizontalHeaderLabels(cols)
        tbl.horizontalHeaderItem(len(cols) - 1).setToolTip(FORM_TIP)
        _games = self._recent_league_games()
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        # 팀명만 늘어나고 나머지는 내용에 맞게 고정
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        setup_form_column(tbl, len(cols) - 1)   # [2026-12-19] 아이콘 5개가 잘리지 않게 고정 폭
        tbl.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tbl.setStyleSheet("""
            QTableWidget{background:#1e1e1e;color:#ccc;gridline-color:#2a2a2a;border:none;}
            QHeaderView::section{background:#252525;color:#888;border:none;padding:4px;}
        """)

        for i, r in enumerate(rows):
            vals = [str(i+1), r["name"], str(r["wins"]), str(r["draws"]), str(r["losses"]),
                    str(r["goals_for"]), str(r["goals_against"]),
                    str(r["goals_for"]-r["goals_against"]), str(r["pts"])]
            _zone_color = zone_colors.get(r["id"])
            # [2026-08 신설, 신민용 요청: "챔스/강등 등 구역 표시가 팀명까지
            # 통째로 물들여서 가독성이 떨어진다 — 순위 칸만 색 상자로
            # 채우고, 내 팀 형광 표시는 그 순위 칸에는 적용하지 말아 달라"]
            # 예전엔 이 구역 색을 행 전체(모든 칸)의 글자색으로 칠했고, 내 팀
            # 강조(연두 형광)도 행 전체(배경+글자색)에 걸었다 — 그래서 내 팀이
            # 승격/강등권에 걸리면 두 표시가 뒤섞여 어느 쪽인지 알아보기
            # 힘들었다. 이제 역할을 분리한다: 순위(0번 칸)는 구역 색이 있으면
            # "배경을 그 색으로 채우고 글자는 그 배경 위에서 튀는 색"으로
            # 표시하는 전용 배지가 되고(내 팀이어도 이 칸은 형광 대신 항상
            # 구역 색 배지를 우선한다), 나머지 칸(팀명 포함)은 구역 색을
            # 더 이상 입히지 않고 내 팀 형광(연두 글자+어두운 연두 배경)만
            # 그대로 적용한다.
            for j, v in enumerate(vals):
                item = QTableWidgetItem(v)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if j == 0 and _zone_color:
                    item.setBackground(QColor(_zone_color))
                    item.setForeground(QColor(_ZONE_TEXT_COLOR.get(_zone_color, "#ffffff")))
                elif j != 0 and r["id"] == self.my_team_id:
                    item.setBackground(QColor("#1a3a1a"))
                    item.setForeground(QColor("#00ff66"))
                tbl.setItem(i, j, item)
            tbl.setCellWidget(i, len(cols) - 1, form_label(results_from_scores(r["id"], _games)))

        self._tbl = tbl
        self._tbl_holder.addWidget(tbl)

        # 창 너비를 테이블 전체 너비에 맞게 자동 조정
        tbl.resizeColumnsToContents()
        total_w = sum(tbl.columnWidth(i) for i in range(tbl.columnCount()))
        total_w += tbl.verticalHeader().width() + 40  # 여백
        # [2026-12-01] 오른쪽 득점·도움 순위 — 내용에 맞춘 실제 너비만큼 창을 넓힌다(표가 잘리지 않게)
        self._fill_player_ranks()
        total_w += getattr(self, "_rank_w", 0)
        self.setMinimumWidth(max(620, total_w))
        self.resize(max(self.width(), total_w), self.height())
        _st_t2 = _time_st.perf_counter()
        _st_total = _st_t2 - _st_t0
        if _st_total >= 0.05:
            print(f"[PERF-STAND] _fill_table 총 {_st_total:.3f}s — "
                  f"get_league_standings {_st_t1-_st_t0:.3f}s | "
                  f"테이블렌더링 {_st_t2-_st_t1:.3f}s ({len(rows)}팀)")