"""
ui/player_panel.py  ─  좌측 선수 정보 패널
"""
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QFrame, QPushButton
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QBrush, QColor, QPen

from game_engine import (get_player, get_team_rank, get_team_rank_with_zone_color, fmt_money, fmt_weekly_salary,
                         is_hard_mode, is_easy_mode, get_season_all_competition_appearances,
                         _get_season_total_matches, team_matches_played_in_window, get_state)
from constants import (ALL_STATS, STAT_KO, STAT_EN, _LEGACY_TALENT_ALIAS,
                       TALENT_TIER_KO, TALENT_TIER_EN, MANAGER_TYPES)

# [2026-08 수정, 신민용 확정: 9단계 확장] 예전엔 이 파일이 constants.py와
# 별개로 자기만의 5단계(worldclass~ordinary) 이름 복사본을 들고 있었다 —
# constants.py 쪽 주석("표시 문구가 여러 곳에서 따로 하드코딩되어 서로
# 어긋나는 걸 방지")이 무색하게, 실제로는 여기 하나가 안 맞춰져 있었다.
# 이름은 이제 TALENT_TIER_KO/EN을 그대로 가져다 쓰고, 색상만 이 파일
# 고유의 값이라 여기서 9단계 전부 채운다(신규 4개: god/superstar/
# amateur/untalented).
_TALENT_KO = TALENT_TIER_KO
_TALENT_EN = TALENT_TIER_EN
_TALENT_COLOR = {
    "god":         "#ff2266",  # 진한 핑크레드 — 최상위 GOAT급, 눈에 확 띄게
    "worldclass":  "#b8860b",  # 골드
    "superstar":   "#c9862f",  # 골드보다 살짝 옅은 브론즈골드
    "topclass":    "#a0522d",  # [2026-12-20] 탑클래스 — 브론즈골드와 퍼플 사이 시에나
    "elite":       "#7a4fc9",  # 퍼플
    "pro":         "#2a6a9e",  # 블루
    "semipro":     "#3d7a5c",  # 그린 계열(세미프로~아마추어 사이 구분용)
    "amateur":     "#555555",  # 그레이
    "ordinary":    "#3a3a3a",  # 다크그레이
    "untalented":  "#2a2a2a",  # 가장 어두운 그레이
}

# ════════════════════════════════════════════════════════════════
# [2026-08 신설] 신체(부상) 탭 — 부상 부위 실루엣 표시용 매핑.
#
# 주의: game_engine._apply_injury()는 아직 "구체 부상명"만 고르고
# 좌/우 및 신체 zone은 별도로 저장하지 않는다(부상 시스템 설계 문서
# 6번 항목 "초기에는 단일 게이지에서 결정"과 15번 항목 "좌우 구분"이
# 아직 미확정 상태인 것과 동일 맥락). 그래서 이 매핑은 DB에 새 컬럼을
# 추가하지 않고, 이미 존재하는 injury_detail 문자열만으로 어느 부위
# [2026-08 신설] 등급별 강조 색상(부상 시스템 설계 문서 13번 항목:
# 경미=노랑, 중간=주황, 심각=빨강, 매우심각=강한빨강).
INJURY_TIER_COLOR = {
    "경미":     QColor("#d4b106"),
    "중간":     QColor("#e07b1a"),
    "심각":     QColor("#cc3333"),
    "매우 심각": QColor("#8b0000"),
}

# [2026-08] 부상 부위 zone 키 -> 한글 표시명. game_engine._apply_injury()가
# injury_body_part에 실제 zone(예: 'l_knee', 'neck', 'r_hand')을 직접 저장해
# 주므로, 예전처럼 부상명에서 부위를 추측하거나 좌/우를 해시로 지어낼 필요가
# 없어졌다 — 여기서는 그 zone 키를 화면에 보여줄 한글 문구로만 바꿔준다.
ZONE_KO = {
    "head": "머리", "neck": "목", "chest": "가슴", "abdomen": "복부",
    "back": "허리", "pelvis": "골반",
    "shoulder": "어깨", "upper_arm": "팔", "elbow": "팔꿈치",
    "forearm": "팔뚝", "hand": "손",
    "thigh": "허벅지", "knee": "무릎", "calf": "종아리",
    "ankle": "발목", "foot": "발",
}
_SIDE_KO = {"l": "왼쪽", "r": "오른쪽"}


def zone_label_ko(zone_key: str) -> str:
    """'l_knee' -> '왼쪽 무릎', 'neck' -> '목' 처럼 zone 키를 표시용
    한글로 바꾼다. 실제 데이터가 없던 시절엔 이 좌/우를 이름 해시로
    추측했지만, 이제 injury_body_part에 실제 값이 저장되므로 그대로
    보여주면 된다."""
    if not zone_key:
        return "몸통"
    if "_" in zone_key and zone_key.split("_", 1)[0] in _SIDE_KO:
        side, base = zone_key.split("_", 1)
        return f"{_SIDE_KO[side]} {ZONE_KO.get(base, base)}"
    return ZONE_KO.get(zone_key, zone_key)


PANEL_STYLE = """
QWidget { background-color: #1e1e1e; color: #cccccc; font-size: 12px; }
#pName  { color: #00ff66; font-size: 16px; font-weight: bold; }
#ovrBadge { background-color: #2a6a2a; color: white;
            padding: 2px 8px; border-radius: 4px; font-size: 12px; }
#talentBadge { color: white; padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: bold; }
#injBadge { background-color: #8b0000; color: white;
            padding: 2px 6px; border-radius: 4px; font-size: 11px; }
#milBadge { background-color: #3a4a2a; color: #e8f0c8;
            padding: 2px 8px; border-radius: 4px; font-size: 12px; font-weight: bold; }
#slumpBadge { background-color: #555500; color: #ffff00;
              padding: 2px 6px; border-radius: 4px; font-size: 11px; }
#rankLabel  { color: #00cc44; font-size: 13px; font-weight: bold; }
#secTitle   { color: #888888; font-size: 11px;
              border-bottom: 1px solid #2a2a2a; padding-bottom: 2px; }
#divider    { background-color: #2a2a2a; }
QPushButton#renameBtn {
    background-color: rgba(255,255,255,18); color:#9a9a9a;
    border: 1px solid rgba(255,255,255,40); border-radius: 4px;
    padding: 1px 6px; font-size: 10px; font-weight: bold;
}
QPushButton#renameBtn:hover { background-color: rgba(255,255,255,40); color:#e0e0e0; }
QPushButton#tabBtn {
    background-color: rgba(255,255,255,18); color:#888888;
    border: 1px solid rgba(255,255,255,30); border-radius: 4px;
    padding: 4px 0px; font-size: 11px; font-weight: bold;
}
QPushButton#tabBtn:hover { background-color: rgba(255,255,255,35); color:#bbbbbb; }
QPushButton#tabBtn:checked {
    background-color: #2d5a2d; color: #ffffff; border: 1px solid #4caf50;
}
QProgressBar { background-color: #2a2a2a; border-radius: 3px; border: none; }
QProgressBar#stressBar::chunk { background-color: #cc4400; border-radius:3px; }
QProgressBar#happyBar::chunk  { background-color: #00aa44; border-radius:3px; }

/* ── 정보 행: 라벨칸 + 값칸을 테두리 박스로 구분 ── */
#infoRow  { background-color: transparent; }
#infoKey  { color: #9aa0a6; font-size: 11px; font-weight: bold;
            background-color: #262626; border: 1px solid #3a3a3a;
            border-right: none; border-top-left-radius: 4px;
            border-bottom-left-radius: 4px; padding: 4px 4px; }
#infoVal  { color: #e0e0e0; font-size: 12px;
            background-color: #1c1c1c; border: 1px solid #3a3a3a;
            border-top-right-radius: 4px; border-bottom-right-radius: 4px;
            padding: 4px 6px; }
/* [2026-08 신설] 감독관계처럼 값칸을 2개(숫자+성향)로 나눠 보여줄 때 —
   첫 번째 값칸은 오른쪽도 각지게(다음 칸과 맞닿음), 구분선만 얇게. */
#infoValMid { color: #e0e0e0; font-size: 12px;
              background-color: #1c1c1c; border: 1px solid #3a3a3a;
              border-right: 1px solid #2a2a2a; padding: 4px 6px; }
"""


class PlayerPanel(QWidget):
    def __init__(self, main_win=None):
        super().__init__()
        self.main_win = main_win
        self.setStyleSheet(PANEL_STYLE)
        self._build()

    # ── 빌드 ─────────────────────────────────────

    # [2026-08 신설, 신민용 확정: 탭 버튼 UI] 좌측 패널이 신체(부상 부위)
    # 이미지 추가로 인해 세로로 너무 길어지는 걸 막기 위해, OVR 뱃지 위에
    # "전체 | 기본 | 시즌 | 신체 | 스탯" 5개 토글 버튼을 두고 원하는
    # 섹션만 눌러서 볼 수 있게 한다.
    # - "전체": 지금까지 누른 개별 선택을 무시하고 기본→시즌→신체→스탯
    #   고정 순서로 전부 표시.
    # - 개별 4개 버튼: 다중 선택 가능(토글). 안 누르면 반투명, 누르면
    #   초록색으로 표시되며, 표시 순서는 "누른 순서" 그대로 위에서부터
    #   쌓인다(예: 신체→기본 순으로 누르면 신체 섹션이 기본보다 위).
    DEFAULT_ORDER = ["기본", "시즌", "신체", "스탯"]

    @staticmethod
    def _military_badge_text(p):
        """병역 대상(한국 국적 보유)이면 "면제"/"군필"/"미필"/"복무중", 아니면 "".
        세계 축구 기록실 선수 상세의 "군대" 칸과 같은 규칙(판정 전 = 미필)."""
        try:
            from military_service import (military_enabled, is_service_target,
                                          military_status_label, my_player_nationalities)
            if not military_enabled() or not is_service_target(my_player_nationalities(p)):
                return ""
            return military_status_label(p.get("military_status") or "") or "미필"
        except Exception:
            return ""

    def _build(self):
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(8,8,8,8)
        self.lay.setSpacing(4)
        self.lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        # 이름 + 재능 뱃지(같은 줄) / 그 아래 줄에 OVR + 부상·슬럼프 상태
        self.lbl_name  = QLabel("—"); self.lbl_name.setObjectName("pName")
        self.lbl_name.setWordWrap(True)          # 긴 이름 자동 줄바꿈
        self.lbl_ovr   = QLabel("OVR 0"); self.lbl_ovr.setObjectName("ovrBadge")
        self.lbl_talent = QLabel(""); self.lbl_talent.setObjectName("talentBadge")
        # [2026-10 신설, 신민용 요청: "플레이어가 한국인일 때 메인 화면에도 OVR 상자 옆에 군필·
        # 미필·면제가 표시되게 — 어려움 모드일 때는 여기에 군필·미필·면제만"] 병역 대상(국적 슬롯
        # 중 하나라도 한국)일 때만 보인다. 어려움 모드는 OVR 뱃지가 숨으므로 이 뱃지만 남는다.
        self.lbl_mil = QLabel(""); self.lbl_mil.setObjectName("milBadge"); self.lbl_mil.hide()
        self.lbl_state = QLabel(""); self.lbl_state.setObjectName("injBadge")
        self.lbl_state.setWordWrap(True)         # 부상 상세 텍스트가 길어도 잘리지 않고 줄바꿈

        # [2026-11-13 신민용 요청] 이름 옆엔 병역(군필·미필·면제·복무중), OVR 옆엔 재능 등급(★ 신 등) — 예전과 자리 맞바꿈.
        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.addWidget(self.lbl_name, 1)     # 이름이 늘어나면 이 쪽이 먼저 넓어짐
        # [2026-12-21 신설, 신민용 요청] 이름 옆 "변경" 버튼 — 플레이어 이름 바꾸기(game_engine.rename_my_player)
        self.btn_rename = QPushButton("변경"); self.btn_rename.setObjectName("renameBtn")
        self.btn_rename.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rename.setToolTip("플레이어 이름 변경")
        self.btn_rename.clicked.connect(self._on_rename)
        name_row.addWidget(self.btn_rename, 0, Qt.AlignmentFlag.AlignVCenter)
        name_row.addWidget(self.lbl_mil, 0)
        self.lay.addLayout(name_row)

        # 탭 버튼 행 (OVR 뱃지 바로 위)
        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(0, 3, 0, 3)
        tab_row.setSpacing(3)
        self.tab_buttons: dict[str, QPushButton] = {}
        self.btn_all = QPushButton("전체")
        self.btn_all.setObjectName("tabBtn")
        self.btn_all.setCheckable(True)
        self.btn_all.clicked.connect(self._on_click_all)
        tab_row.addWidget(self.btn_all)
        for key in self.DEFAULT_ORDER:
            b = QPushButton(key)
            b.setObjectName("tabBtn")
            b.setCheckable(True)
            b.clicked.connect(lambda _checked, k=key: self._on_click_tab(k))
            tab_row.addWidget(b)
            self.tab_buttons[key] = b
        self.lay.addLayout(tab_row)

        badge_row = QHBoxLayout()
        badge_row.setContentsMargins(0, 2, 0, 0)
        badge_row.addWidget(self.lbl_ovr, 0)
        badge_row.addWidget(self.lbl_talent, 0)
        badge_row.addWidget(self.lbl_state, 1)   # 부상 텍스트가 길면 이 라벨이 줄바꿈되며 늘어남
        self.lay.addLayout(badge_row)
        self._div()

        # ── 섹션별 콘텐츠(내용은 refresh()에서 채움) ──

        # 기본 정보 영역 (동적)
        self.info_frame = QWidget()
        self.info_lay   = QVBoxLayout(self.info_frame)
        self.info_lay.setSpacing(3); self.info_lay.setContentsMargins(0,0,0,0)

        # 시즌 섹션: 팀 순위 + 스트레스/행복도 + 이번 시즌 기록을 하나로 묶는다.
        self.sec_season = QWidget()
        season_v = QVBoxLayout(self.sec_season)
        season_v.setSpacing(4); season_v.setContentsMargins(0,0,0,0)

        # [2026-08 신설, 신민용 요청: "시즌 탭만 봐도 소속팀/리그/연봉이
        # 보이면 좋겠다 — 이것만 보려고 기본 탭까지 켜지 않게"] 등수 위에
        # 소속팀·리그(몇부)·연봉·감독관계를 요약해서 보여준다. "기본" 탭의
        # info_lay와 별개 위젯(season_top_lay)이라 refresh()에서 따로
        # 채운다.
        self.season_top_frame = QWidget()
        self.season_top_lay   = QVBoxLayout(self.season_top_frame)
        self.season_top_lay.setSpacing(3); self.season_top_lay.setContentsMargins(0,0,0,4)
        season_v.addWidget(self.season_top_frame)

        self.lbl_rank = QLabel(""); self.lbl_rank.setObjectName("rankLabel")
        season_v.addWidget(self.lbl_rank)
        season_v.addWidget(self._mk_div())

        self.vitals_frame = QWidget()
        vitals_v = QVBoxLayout(self.vitals_frame)
        vitals_v.setSpacing(4); vitals_v.setContentsMargins(0,0,0,0)
        self.lbl_stress = QLabel("스트레스  0")
        self.bar_stress = StatBar(bar_max=100); self.bar_stress.setFixedHeight(8)
        self.lbl_happy  = QLabel("행복도  0")
        self.bar_happy  = StatBar(bar_max=100); self.bar_happy.setFixedHeight(8)
        # [2026-08 신설, 부상 시스템 확장 2단계] 신체 부담(injury_load) —
        # 스트레스와 같은 원리(0~100, 훈련/경기로 증가·휴식으로 감소)로
        # 동작하지만 별개 축이다: 스트레스는 "지금 당장 얼마나 지쳤는가"
        # (짧은 주기로 오르내림), 신체 부담은 "장기간 얼마나 혹사됐는가"
        # (휴식으로도 절반만 풀림 — game_engine._process_training 참고).
        self.lbl_load = QLabel("신체 부담  0")
        self.bar_load = StatBar(bar_max=100); self.bar_load.setFixedHeight(8)
        for w in [self.lbl_stress, self.bar_stress, self.lbl_happy, self.bar_happy,
                  self.lbl_load, self.bar_load]:
            vitals_v.addWidget(w)
        season_v.addWidget(self.vitals_frame)
        season_v.addWidget(self._mk_div())

        season_title = QLabel("이번 시즌"); season_title.setObjectName("secTitle")
        season_v.addWidget(season_title)
        self.season_frame = QWidget()
        self.season_lay   = QVBoxLayout(self.season_frame)
        self.season_lay.setSpacing(2); self.season_lay.setContentsMargins(0,0,0,0)
        season_v.addWidget(self.season_frame)

        # 신체 섹션(NEW): 부상 부위를 신체 실루엣으로 표시.
        # (부상 시스템 설계 문서 10~13번 항목 — 해부학 도감이 아니라
        #  "부상 위치만 알려주는 자연스러운 인체 실루엣" 컨셉)
        self.sec_body = QWidget()
        body_v = QVBoxLayout(self.sec_body)
        body_v.setContentsMargins(0,0,0,0); body_v.setSpacing(6)

        self.body_silhouette = BodySilhouette()
        body_v.addWidget(self.body_silhouette)

        self.lbl_body_detail = QLabel("🩹 부상 없음")
        self.lbl_body_detail.setWordWrap(True)
        self.lbl_body_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_body_detail.setStyleSheet("color:#aaaaaa; font-size:12px; padding:2px 4px;")
        body_v.addWidget(self.lbl_body_detail)

        # 스탯 섹션: 신체(체력/스피드/점프/몸싸움) + 기술 + 정신 스탯 바.
        self.sec_stat = QWidget()
        stat_v = QVBoxLayout(self.sec_stat)
        stat_v.setSpacing(4); stat_v.setContentsMargins(0,0,0,0)
        self.stat_rows: dict[str, StatRow] = {}
        self.stat_section_labels = []
        _first = True
        for section, stats in [
            ("신체", ["stamina","speed","jump","strength"]),
            ("기술", ["shooting","passing","dribbling","tackling",
                      "heading","positioning","setpiece"]),
            ("정신", ["mental","confidence","leadership","concentration"]),
        ]:
            if not _first:
                stat_v.addWidget(self._mk_div())
            _first = False
            sl = QLabel(section); sl.setObjectName("secTitle")
            stat_v.addWidget(sl)
            self.stat_section_labels.append(sl)
            for s in stats:
                row = StatRow(s)
                self.stat_rows[s] = row
                stat_v.addWidget(row)

        self.sections = {
            "기본": self.info_frame,
            "시즌": self.sec_season,
            "신체": self.sec_body,
            "스탯": self.sec_stat,
        }

        # 선택된 섹션들이 "누른 순서"대로 쌓이는 콘텐츠 영역
        self.content_frame = QWidget()
        self.content_lay   = QVBoxLayout(self.content_frame)
        self.content_lay.setSpacing(4); self.content_lay.setContentsMargins(0,0,0,0)
        self.lay.addWidget(self.content_frame)

        # [2026-08 신설] _rebuild_content()에서 잠시 떼어낸 섹션 위젯을
        # 담아두는 "보관용" 위젯. 자세한 이유는 _rebuild_content() 주석 참고 —
        # 요약하면, 부모 없이(setParent(None)) 떼어두면 그 위젯이 잠깐
        # 최상위 창(=화면에 뜰 수 있는 창)이 되어버리기 때문에, 대신 항상
        # 숨겨져 있는 이 위젯 밑에 붙여둔다. 자기 자신도 숨김 상태라
        # 화면에는 아무것도 안 나온다.
        self._park = QWidget(self)
        self._park.hide()

        # [2026-08 신설, 신민용 요청: "전체/기본/시즌/신체/스탯 선택 후
        # 나갔다 들어오면 전체로 돌아가 있어서 매번 다시 세팅해야 한다"]
        # 저장해둔 탭 선택을 복원한다. 저장된 게 없거나 형식이 깨졌으면
        # 예전과 똑같이 전체 보기로 시작한다.
        self._order = self._load_saved_order()
        self._sync_tab_buttons()
        self._rebuild_content()

    # ── 탭 선택 상태 저장/복원 ───────────────────
    # [2026-08 신설] 세이브의 meta 표에 그대로 얹는다(플레이 진행 데이터가
    # 아니라 화면 설정이지만, 이 게임은 설정 파일을 따로 두지 않고 meta를
    # 잡다한 1회성 플래그 보관소로 이미 쓰고 있으므로 같은 방식을 따른다).
    # 저장/복원이 실패해도 게임 진행에는 아무 영향이 없어야 하므로 모든
    # 실패를 조용히 삼키고 기본값(전체 보기)으로 넘어간다.
    _ORDER_META_KEY = "ui_player_panel_order"

    def _on_rename(self):
        """[2026-12-21] 플레이어 이름 변경 창 — 저장하면 패널과 메인 화면을 다시 그린다."""
        from PyQt6.QtWidgets import QDialog, QLineEdit, QMessageBox
        from game_engine import rename_my_player, PLAYER_NAME_MAX_LEN
        p = get_player()
        if not p:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("플레이어 이름 변경")
        dlg.setStyleSheet("QDialog{background:#1e1e1e;color:#ccc;} QLabel{color:#ccc;}"
                          "QLineEdit{background:#2a2a2a;color:#eee;border:1px solid #444;padding:4px;}")
        dlg.setMinimumWidth(320)
        v = QVBoxLayout(dlg)
        v.addWidget(QLabel(f"지금 이름: {p.get('name') or ''}\n"
                           "지난 기록(수상·경기·가계도 등)도 새 이름으로 표시됩니다."))
        ed = QLineEdit(p.get("name") or "")
        ed.setMaxLength(PLAYER_NAME_MAX_LEN)
        ed.selectAll()
        v.addWidget(ed)
        row = QHBoxLayout()
        ok = QPushButton("저장"); no = QPushButton("취소")
        row.addStretch(1); row.addWidget(ok); row.addWidget(no)
        v.addLayout(row)
        ok.setDefault(True)
        ok.clicked.connect(dlg.accept); no.clicked.connect(dlg.reject)
        while True:
            if dlg.exec() != QDialog.DialogCode.Accepted:
                dlg.deleteLater()
                return
            done, msg = rename_my_player(ed.text())
            if done:
                break
            if msg == "지금 이름과 같습니다":
                dlg.deleteLater()
                return
            QMessageBox.warning(self, "이름 변경", msg)
        dlg.deleteLater()
        self.refresh()
        mw = self.main_win
        if mw is not None and hasattr(mw, "refresh_all"):
            try:
                mw.refresh_all()
            except Exception:
                pass

    def _load_saved_order(self):
        try:
            from database import get_conn
            row = get_conn().execute(
                "SELECT value FROM meta WHERE key=?", (self._ORDER_META_KEY,)).fetchone()
            if not row or not row["value"]:
                return list(self.DEFAULT_ORDER)
            # 값 형식: "기본,시즌" — 빈 문자열이면 "전부 해제"(전체 버튼
            # 두 번 누른 상태)라는 뜻이므로 빈 리스트가 정상이다.
            raw = row["value"]
            if raw == "-":
                return []
            saved = [k for k in raw.split(",") if k in self.sections]
            return saved
        except Exception:
            return list(self.DEFAULT_ORDER)

    def _save_order(self):
        try:
            from database import get_conn
            conn = get_conn()
            # 빈 리스트와 "저장된 적 없음"을 구분해야 해서 빈 값은 "-"로 적는다.
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
                         (self._ORDER_META_KEY, ",".join(self._order) if self._order else "-"))
            conn.commit()
        except Exception:
            pass

    def _div(self):
        self.lay.addWidget(self._mk_div())

    def _mk_div(self):
        f = QFrame(); f.setObjectName("divider"); f.setFixedHeight(1)
        return f

    # ── 탭 버튼 로직 ─────────────────────────────

    def _on_click_all(self):
        # [2026-08 수정, 신민용 요청: "전체를 한번 더 누르면 다 꺼진 걸로"]
        # 이미 전체(4개 다) 선택된 상태에서 다시 누르면 토글로 전부 해제.
        if set(self._order) == set(self.DEFAULT_ORDER):
            self._order = []
        else:
            self._order = list(self.DEFAULT_ORDER)
        self._sync_tab_buttons()
        self._rebuild_content()
        self._save_order()
        self._request_fit()

    def _request_fit(self):
        """[2026-11-13] 보이는 탭이 바뀌면 좌측 패널 폭을 내용에 다시 맞춘다(main_window._fit_left_panel)."""
        fn = getattr(self.window(), "_fit_left_panel", None)
        if fn is not None:
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, fn)

    def _on_click_tab(self, key):
        if key in self._order:
            self._order.remove(key)
        else:
            self._order.append(key)   # 누른 순서대로 맨 뒤(= 맨 아래)에 추가
        self._sync_tab_buttons()
        self._rebuild_content()
        self._save_order()
        self._request_fit()

    def _sync_tab_buttons(self):
        for k, b in self.tab_buttons.items():
            b.blockSignals(True)
            b.setChecked(k in self._order)
            b.blockSignals(False)
        self.btn_all.blockSignals(True)
        self.btn_all.setChecked(set(self._order) == set(self.DEFAULT_ORDER))
        self.btn_all.blockSignals(False)

    def _rebuild_content(self):
        """content_lay를 self._order 순서대로 다시 채운다.
        섹션 위젯은 삭제하지 않고 숨김 보관용 위젯(self._park)으로 잠시
        옮겨뒀다가 다음 rebuild에서 다시 붙인다.

        [2026-08 버그수정, 신민용 리포트: "국대 선택 창에서 선택하고 창이
        사라지면 흰색 창이 여러 개 0.1초 안에 와라락 떴다가 사라진다"]
        예전엔 여기서 떼어낸 위젯을 w.setParent(None)으로 놔뒀다. Qt에서
        부모가 없는 위젯은 그 자체로 "최상위 창"이다 — 즉 이 순간 섹션
        4개 + 구분선 3개가 한꺼번에 독립된 빈 창 후보가 됐다. 평소에는
        재배치가 같은 틱 안에서 끝나 눈에 안 띄지만, 대표팀 선택처럼
        다이얼로그가 닫히면서 refresh_all()이 도는 흐름에서는 그 중간에
        이벤트 루프가 한 번 돌아(refresh_all 맨 앞의 processEvents 포함)
        이 떼어진 위젯들이 실제로 네이티브 창으로 만들어졌다가 곧바로
        다시 부모가 붙으면서 사라진다 — "흰 창 여러 개가 와라락"이 정확히
        이 개수(7개)와 타이밍(0.1초)에 들어맞는다.

        고침 두 가지:
          ① 섹션은 부모 없이 두지 않고, 항상 숨겨져 있는 self._park 밑으로
             옮긴다. 부모가 있으니 최상위 창이 될 수 없고, 그 부모가
             숨김 상태라 화면에도 안 나온다. 재사용 목적(위젯을 살려두고
             다시 붙이기)은 그대로 달성된다.
          ② 구분선(_mk_div로 매번 새로 만드는 QFrame)은 재사용하지도
             않으면서 setParent(None)으로 계속 떠다니기만 했다 — 즉
             rebuild할 때마다 부모 없는 위젯이 계속 쌓이는 누수였다.
             이제 확실히 삭제한다.
        각 위젯을 옮기기 전에 hide()를 먼저 부르는 이유: setParent()가
        내부적으로 창을 다시 만드는 경로를 타더라도, 이미 숨김 상태면
        화면에 그려질 일이 없기 때문이다."""
        _section_ids = {id(w) for w in self.sections.values()}
        while self.content_lay.count():
            item = self.content_lay.takeAt(0)
            w = item.widget()
            if w is None:
                continue
            w.hide()
            if id(w) in _section_ids:
                w.setParent(self._park)     # 재사용할 섹션 → 숨김 보관
            else:
                # 구분선 → 폐기. setParent(None)을 거치지 않는 이유는 위와
                # 같다 — 부모를 뗀 그 찰나에 최상위 창이 되어버리므로,
                # 부모를 그대로 둔 채 숨기고 삭제만 예약한다(레이아웃에서는
                # 위 takeAt으로 이미 빠진 상태라 화면에 남지 않는다).
                w.deleteLater()
        _first = True
        for key in self._order:
            sec = self.sections.get(key)
            if sec is None:
                continue
            if not _first:
                self.content_lay.addWidget(self._mk_div())
            _first = False
            self.content_lay.addWidget(sec)
            sec.show()   # 위에서 hide()로 숨겨뒀으므로 다시 붙일 때 되살린다

    # ── 갱신 ─────────────────────────────────────

    def refresh(self):
        p = get_player()
        try:
            # [2026-12-01] 메인 화면 포메이션과 같은 자리(get_lineup_field_pos 주석 참고)
            from game_engine import get_lineup_field_pos as _gfp
            _cur_field_pos = _gfp(p) if p else "—"
        except Exception:
            _cur_field_pos = p.get("position", "—") if p else "—"
        if not p:
            return
        lang = p.get("language","ko")
        sn   = STAT_KO if lang=="ko" else STAT_EN

        self.lbl_name.setText(p["name"])

        # [2026-08 신설, 난이도 시스템] 어려움 난이도는 내 선수 포함 전원의
        # OVR·재능등급을 숨긴다(신민용 확정: "선수를 클릭해도 스탯이
        # 뜨지 않아야 하며" — 예외 없이 좌측 패널도 동일 원칙 적용).
        _hard = is_hard_mode(p)
        if _hard:
            self.lbl_ovr.hide()
            self.lbl_talent.hide()
        else:
            self.lbl_ovr.show()
            self.lbl_talent.show()
            # [2026-11-13 신민용 요청] 쉬움 난이도는 OVR 옆에 이 선수의 OVR 한계(재능 상한)도 — "OVR 44/101".
            # 한계 = talent_cap(신 등급은 그대로 100~105, 그 외는 OVR이 99를 못 넘으므로 min(99, cap)).
            if is_easy_mode(p):
                self.lbl_ovr.setText(f"OVR {p['ovr']}/{_ovr_limit(p)}")
            else:
                self.lbl_ovr.setText(f"OVR {p['ovr']}")

            # [신규] 재능 등급 뱃지. 구버전 세이브의 예전 티어명은
            # _LEGACY_TALENT_ALIAS로 새 이름으로 변환한 뒤 표시한다.
            _tier = p.get("talent_tier", "pro") or "pro"
            _tier = _LEGACY_TALENT_ALIAS.get(_tier, _tier)
            _tname = _TALENT_KO.get(_tier, _tier) if lang == "ko" else _TALENT_EN.get(_tier, _tier)
            _tcolor = _TALENT_COLOR.get(_tier, "#555555")
            self.lbl_talent.setText(f"★ {_tname}")
            self.lbl_talent.setStyleSheet(f"background-color: {_tcolor};")

        _mil = self._military_badge_text(p)
        if _mil:
            self.lbl_mil.setText(_mil); self.lbl_mil.show()
        else:
            self.lbl_mil.hide()

        # [2026-08 수정, 신민용 요청: "OVR 옆 빨간 부상 표시는 없애자,
        # 어차피 신체 탭에 뜨니까"] 부상 상세는 이제 신체 탭 전용 — 여기
        # 배지는 슬럼프 상태만 계속 담당한다.
        if p.get("slump") and not p.get("injured"):
            self.lbl_state.setText("😰 슬럼프")
            self.lbl_state.setObjectName("slumpBadge"); self.lbl_state.show()
        else:
            self.lbl_state.hide()

        # 신체 탭: 부상 부위 실루엣 강조 + 상세 텍스트
        # [2026-08] injury_body_part는 이제 game_engine._apply_injury()가
        # 실제로 저장하는 값(추측 아님) — 그대로 갖다 쓰면 된다.
        if p.get("injured"):
            _bdetail = p.get("injury_detail") or "부상"
            _btier   = p.get("injury_type") or "경미"
            _zone = p.get("injury_body_part") or "abdomen"
            _zone_ko = zone_label_ko(_zone)
            _bcolor = INJURY_TIER_COLOR.get(_btier, INJURY_TIER_COLOR["경미"])
            self.body_silhouette.set_highlight(_zone, _bcolor)
            self.lbl_body_detail.setText(
                f"🩹 {_zone_ko}\n{_bdetail}\n{_btier} · 회복까지 {p.get('injury_weeks',0)}일"
            )
        else:
            self.body_silhouette.set_highlight(None, None)
            self.lbl_body_detail.setText("🩹 부상 없음")

        # 기본 정보 재구성
        _clear_layout(self.info_lay)

        team_name   = "없음"
        league_name = "—"
        tier        = 0
        _raw_league_name = ""  # [2026-08 신설] team_matches_played_in_window에 넘길 원본 리그명
        if p.get("current_team_id"):
            from database import get_conn
            conn = get_conn()
            row = conn.execute(
                "SELECT t.name,l.name as lname,l.tier FROM teams t "
                "JOIN leagues l ON t.league_id=l.id WHERE t.id=?",
                (p["current_team_id"],)).fetchone()
            conn.close()
            if row:
                team_name   = row["name"]
                league_name = f"{row['lname']}({row['tier']}부)"
                _raw_league_name = row["lname"]
                tier        = row["tier"]
        elif p.get("vy_team_id"):
            # [2026-12-04 ③] 가상 유스 소속(리그 밖) — "모구단 U-18" 표시, 리그는 "유스(리그 없음)".
            try:
                from youth.my_youth import display_name as _vy_name
                team_name = _vy_name(p) or team_name
                league_name = "유스 (리그 없음) · 유스 이적 창: 매년 프리시즌 1주차"
            except Exception:
                pass
        elif p.get("vy_wait_parent"):
            # [2026-12-04 ③] 유스 이동 대기 — 다음 오퍼 창(프리시즌 1주차)까지 기다려야 한다는 안내
            team_name = "없음 (유스 이동 대기)"
            # [2026-12-11 신민용 리포트: "유스팀에서 나간 그 순간 바로 유스팀이나 성인팀에 입단할 수 있어야 하는데 다음 프리시즌이라고
            # 뜬다"] 유스 계약 종료는 연말(52주→새해) 처리라 이 표시가 처음 보이는 때가 이미 새 시즌 1주차 — 그 주엔 팀 입단 버튼으로
            # 곧바로 새 유스·성인 오퍼를 받는다. 1주차가 지난 뒤(입단 안 함)에만 다음 프리시즌 안내.
            try:
                from game_engine import get_state as _gs_w, preseason_offer_open as _pre_w
                _wk_w = (_gs_w() or {}).get("current_week") or 0
                _now_w = _pre_w(_wk_w)
            except Exception:
                _now_w = False
            league_name = ("지금(프리시즌 1주차) 팀 입단 버튼으로 새 유스·성인 오퍼를 받을 수 있습니다" if _now_w
                           else "다음 프리시즌 1주차 팀 입단 창에서 새 유스·성인 오퍼를 받을 수 있습니다")

        fame_lbl = _fame(p.get("fame",0), lang)
        salary   = p.get("salary",0)
        # [2026-07 수정, 신민용 지적: "축구는 월급이 아니라 주급으로 얘기하지
        # 않나"] 실제 축구는 유럽 기준 관례상 항상 '주급'으로 얘기한다
        # (손흥민 주급 X억 식) — 월급 표기를 주급으로 바꾼다.
        # [2026-11 버그수정] 주급은 원 단위로 연봉/52 — 예전 max(1, salary//52)는 저연봉에서 연봉과 같은 값이 떴다.
        weekly_txt = fmt_weekly_salary(salary)

        # 국적 표시 (복수국적: 본 국적 맨 앞 + ★, 나머지 병기)
        _nats = []
        for _nk, _fk in (("nationality","flag"),("nationality2","flag2"),("nationality3","flag3")):
            _n = p.get(_nk, "") or ""
            if _n:
                _nats.append((_n, p.get(_fk, "") or ""))
        _committed = p.get("intl_committed", "") or ""
        if _committed and any(n == _committed for n, f in _nats):
            _nats.sort(key=lambda nf: 0 if nf[0] == _committed else 1)
        # [2026-11-27 변경, 신민용 요청] 국기 이모지는 빼고 나라 이름만(윈도에서 "LR 라이베리아"처럼 글자로 보였다),
        # 국적이 여럿이면 " / "로 잇지 않고 한 줄에 하나씩 — 값 칸이 줄 수만큼 세로로 늘어난다(_info_row 줄바꿈).
        if _nats:
            _parts = []
            for _n, _f in _nats:
                _mark = "★" if (_committed and _n == _committed) else ""
                _parts.append(f"{_n}{_mark}")
            _nat_str = "\n".join(_parts)
        else:
            _nat_str = p.get('nationality', '') or ""

        rows = [
            ("나이",   f"{p['age']}세 ({p.get('birth_year', p['current_year'] - p['age'])}년생)"),
            ("국적",   _nat_str),
            ("소속",   team_name),
            ("리그",   league_name),
            # [2026-11-25 신민용 요청: "현 포지션 주포 부포 부포 이렇게 위치하게"] 순서 변경 — 부포 줄은 아래에서 넣는다.
            ("현 포지션",   _cur_field_pos),
            ("주포",       p["position"]),
        ]
        # [2026-10 주포·부포] 내 부포를 주포 바로 아래 줄에 넣는다.
        # [2026-11-17 변경, 신민용 요청: "플레이어 패널에도 주포 부포"] 포메이션 선수 창과 같은 이름(주포·부포)으로
        # 맞추고, 부포가 없어도 줄은 보이게 한다("—") — 예전엔 부포가 있을 때만 줄이 생겨서 평소엔 안 보였다.
        # [2026-11-25 신민용 요청: "부포 하나 더 늘려야지"] 부포 1·부포 2 두 줄(없으면 "—"), 같은 칸 부포는 "(전술 활용)".
        # [2026-11-26 신민용 요청: "플레이어 패널도 부포 창 절반으로 나눠서 부포2까지"] 다시 한 줄 "부포" — 값 칸을
        # 반으로 나눠 왼쪽 = 부포 1, 오른쪽 = 부포 2(없으면 "—", 같은 칸 부포는 "LM*", 칸에 마우스를 올리면 설명).
        try:
            from squad import sub_positions as _subp
            _my_subs = _subp.display_subs(_subp.MY_ID, p.get("position") or "")
        except Exception:
            _my_subs = []
        rows.insert(6, ("부포", _SubSplitRow(_my_subs)))
        # [2026-08 신설, 난이도 시스템] 성격/신체특징(부상·성장 관련 숨겨진
        # 특성)/감독관계는 어려움 난이도에서 비표시 — 키/몸무게/체형처럼
        # 겉으로 관찰 가능한 정보가 아니라 원래 내부 수치이기 때문에
        # OVR·재능등급과 같은 취급을 한다.
        if not _hard:
            rows.append(("성격",   p["personality"]))
            rows.append(("특징",   p.get("physical_trait", "무난함")))
        rows.append(("체형",   p.get("body_type", "-")))
        rows.append(("신체",   f"{p['height']}cm / {p['weight']}kg"))
        rows.append(("명성",   f"{p.get('fame',0)} [{fame_lbl}]"))
        rows.append(("인기도", str(p.get("popularity",0))))
        rows.append(("팬수",   f"{p.get('fans',0):,}명"))
        # [2026-08 수정, 신민용 리포트: "에이전트가 등급만 뜨고 어디 전문인지
        # 안 뜬다"] agent_window.py가 에이전트 계약 시 저장하는
        # agent_continent(대륙 전문 분야)를 같이 표시한다. 없으면(대륙
        # 배정이 안 된 예전 세이브 등) 등급만 그대로 표시.
        _ag_cont = p.get("agent_continent", "") or ""
        _ag_txt = f"[{p.get('agent_grade','없음')}등급 · {_ag_cont} 전문]" if _ag_cont \
                  else f"[{p.get('agent_grade','없음')}등급]"
        rows.append(("에이전트", _ag_txt))
        rows.append(("연봉",   "무급" if salary == 0 else
                     f"연 {fmt_money(salary)}  [주 {weekly_txt}]"))
        rows.append(("총자산", fmt_money(p.get("total_assets",0))))
        for k, v in rows:
            if isinstance(v, _SubSplitRow):
                self.info_lay.addWidget(_info_row_split(k, v.subs))
            else:
                self.info_lay.addWidget(_info_row(k, v))
        # [2026-08 수정, 신민용 리포트: "감독관계 성향 설명 문구가 쓸데없다 +
        # 팀이 없는데도 감독관계가 표시된다"] 감독 성향은 이름만 표시(desc
        # 문구 제거)하고, 소속팀이 없으면(current_team_id 없음) 애초에 감독이
        # 없는 상태이므로 호감도/성향 모두 "-"로 표시한다.
        _has_team = bool(p.get("current_team_id"))
        if not _hard:
            if _has_team:
                _mt = p.get("manager_type", "베테랑 신뢰")
                _rel_txt, _mt_txt = str(p.get("manager_relation", 50)), _mt
            else:
                _rel_txt, _mt_txt = "-", "-"
            self.info_lay.addWidget(_info_row_2val(
                "감독관계", _rel_txt, _mt_txt))
        # [2026-09 신설, 신민용 요청: "감독 관계와 구단 목표 사이에 감독
        # 전술이란 새로운 창을 넣고 거기엔 감독이 어떤 전술을 쓰는지 간단
        # 하게 표시"] 감독관계(성향=선수 관리 축)와 구단 목표 사이에, 감독의
        # **전술 축**을 한 줄로 넣는다. 두 축은 서로 독립이다 — "성과주의 +
        # 점유 빌드업"과 "성과주의 + 롱볼"이 둘 다 성립한다(감독 시스템
        # ②단계 참고). 값은 한 번만 조회해 기본/시즌 두 탭에서 같이 쓴다.
        _tac_txt, _tac_tip = _manager_tactic_texts(
            p.get("current_team_id") if _has_team else 0)
        if not _hard:
            _tac_row = _info_row("감독 전술", _tac_txt)
            if _tac_tip:
                _tac_row.setToolTip(_tac_tip)
            self.info_lay.addWidget(_tac_row)
        # [2026-08 신설, 신민용 요청: "감독관계 아래에 구단 목표도
        # 표시해달라 — 구단 목표: 중위권 안정 이런 식으로"] club_ambition은
        # 이미 "중위권 안정"/"우승 도전" 같은 한글 문구 그대로 저장돼
        # 있어서(_infer_team_ambition/입단 시 offer의 ambition을 그대로
        # 옮겨 씀) 별도 라벨 매핑 없이 값 그대로 쓴다. 소속팀이 없으면
        # 감독관계와 동일하게 "-"로 표시(어려움 난이도에서는 감독관계와
        # 같은 취급으로 같이 숨김).
        # [2026-11 구단 목표 2단계, 신민용 요청] 구단 목표를 두 줄로 — 리그 목표 아래에 클럽 대항전 목표.
        # 대항전은 7주차 추첨으로 참가가 확정된 뒤에 생기고, 미참가·추첨 전이면 "--".
        _cont_txt = _my_cont_goal_text(p) if (_has_team and not _hard) else "--"
        if not _hard:
            _amb_txt = p.get("club_ambition", "") if _has_team else "-"
            if _has_team:
                # [2026-12-01 신민용 요청] 구단 목표 칸과 그 아래 칸을 하나로 합쳐 값 칸에 줄을 나눠 쓴다
                # (리그 → 클럽 대항전 → 대회 이름). 라벨 칸 "구단 목표"는 두 줄 높이 가운데.
                self.info_lay.addWidget(_club_goal_row(_amb_txt, _cont_txt))
            else:
                self.info_lay.addWidget(_info_row("구단 목표", "-"))

        # [2026-08 신설] 시즌 탭 상단 요약(소속팀/리그(몇부)/연봉/감독관계).
        _clear_layout(self.season_top_lay)
        self.season_top_lay.addWidget(_info_row("소속", team_name))
        self.season_top_lay.addWidget(_info_row("리그", league_name))
        self.season_top_lay.addWidget(_info_row(
            "연봉", "무급" if salary == 0 else
            f"연 {fmt_money(salary)}  [주 {weekly_txt}]"))
        if not _hard:
            if _has_team:
                _mt2 = p.get("manager_type", "베테랑 신뢰")
                _rel2_txt, _mt2_txt = str(p.get("manager_relation", 50)), _mt2
            else:
                _rel2_txt, _mt2_txt = "-", "-"
            self.season_top_lay.addWidget(_info_row_2val(
                "감독관계", _rel2_txt, _mt2_txt))
        # 기본 탭과 동일하게 시즌 탭에도 감독관계 바로 아래 / 구단 목표 위에
        # 같은 줄을 넣는다(위 기본 탭 주석 참고 — 조회 결과를 재사용한다).
        if not _hard:
            _tac_row2 = _info_row("감독 전술", _tac_txt)
            if _tac_tip:
                _tac_row2.setToolTip(_tac_tip)
            self.season_top_lay.addWidget(_tac_row2)
        # [2026-08 신설, 신민용 요청] 기본 탭과 동일하게 시즌 탭 요약에도
        # 감독관계 바로 아래에 구단 목표를 추가 — season_top_frame이
        # lbl_rank(순위, "공동 10위/14팀") 바로 위에 배치돼 있으므로
        # (season_v.addWidget 순서), 여기 마지막 줄로 추가하면 자연스럽게
        # "감독관계 아래 / 순위 위" 자리에 들어간다.
        if not _hard:
            _amb2_txt = p.get("club_ambition", "") if _has_team else "-"
            if _has_team:
                self.season_top_lay.addWidget(_club_goal_row(_amb2_txt, _cont_txt))   # [2026-12-01] 한 칸으로
            else:
                self.season_top_lay.addWidget(_info_row("구단 목표", "-"))


        # 순위
        # [2026-08 수정, 신민용 요청: "확정 강등권이면 빨간색, 확정
        # 승격권이면 파란색으로"] 정적 QSS(#rankLabel 항상 초록)로는
        # 상태별 색을 못 바꾸므로, 매번 인라인 스타일시트로 덮어쓴다.
        if p.get("current_team_id"):
            _rank_text, _rank_color = get_team_rank_with_zone_color(p["current_team_id"])
            self.lbl_rank.setText(_rank_text)
            self.lbl_rank.setStyleSheet(
                f"color:{_rank_color}; font-size:13px; font-weight:bold;")
        else:
            self.lbl_rank.setText("팀 없음" if lang=="ko" else "No Team")
            self.lbl_rank.setStyleSheet("")

        # 스트레스/행복도/신체 부담
        # [2026-08 신설, 신민용 확정: "스트레스나 행복도 그리고 신체 부담
        # 얘네가 어려움 모드에서는 안보여야해"] OVR·재능등급·스탯바와 같은
        # 취급 — 하드모드에서는 내부 컨디션 수치를 전부 숨긴다.
        self.vitals_frame.setVisible(not _hard)
        if p.get("injured"):
            _idetail2 = p.get("injury_detail") or "부상"
            self.lbl_stress.setText(f"스트레스  {p['stress']}   🚑 {_idetail2} {p['injury_weeks']}일 남음")
        else:
            self.lbl_stress.setText(f"스트레스  {p['stress']}")
        self.lbl_happy.setText(f"행복도  {p['happiness']}")
        self.lbl_load.setText(f"신체 부담  {p.get('injury_load', 0)}")
        self.bar_stress.set_values(p['stress'], 100)
        self.bar_stress._cur_color = QColor("#cc4400")
        self.bar_happy.set_values(p['happiness'], 100)
        self.bar_happy._cur_color = QColor("#00aa44")
        self.bar_load.set_values(p.get('injury_load', 0), 100)
        self.bar_load._cur_color = QColor("#a0522d")

        # 이번 시즌
        _clear_layout(self.season_lay)
        sm = p.get("season_matches",0)
        sg = p.get("season_goals",0)
        sa = p.get("season_assists",0)
        ss = p.get("season_saves",0)
        sga = p.get("season_goals_against",0)
        rc = p.get("season_rating_cnt",0)
        rs = p.get("season_rating_sum",0.0)
        avg_r = round(rs/rc,1) if rc else 0.0
        # 세부 지표
        d_sh  = p.get("season_shots",0)
        d_sho = p.get("season_shots_on",0)
        d_kp  = p.get("season_key_passes",0)
        d_drb = p.get("season_dribbles",0)
        d_blk = p.get("season_blocks",0)
        _pac_c = p.get("season_pass_acc_cnt",0)
        d_pac = round(p.get("season_pass_acc_sum",0.0)/_pac_c*100) if _pac_c else 0
        try:
            from game_engine import _calc_clean_sheets_for_player
            _cs = _calc_clean_sheets_for_player(p)
        except Exception:
            _cs = 0

        # [2026-08 수정, 신민용 리포트: "5주차인데 리그 경기가 1경기밖에
        # 없는데 왜 출전이 0/22로 뜨냐, 0/1이어야 하고 리그가 진행되면서
        # 커리어의 팀 이력 출전처럼 늘어나야 한다"] 예전 요청("N/전체
        # 형식으로")을 분모=시즌 전체 예정 경기수(_get_season_total_matches,
        # 예: 22)로 구현했었는데, 그러면 시즌 초반엔 실제로 열린 경기보다
        # 분모가 훨씬 커서 "0/22"처럼 아직 일어나지도 않은 경기까지 이미
        # 다 센 것처럼 보였다 — 커리어 탭의 "팀 이력" 출전(team_matches_
        # played_in_window)은 애초에 "그 기간 동안 실제로 열린 경기 수"만
        # 세는 방식이라 이 문제가 없다(진행 중인 시즌은 자동으로 현재
        # 주차까지만). 같은 함수를 그대로 재사용해 "이번 시즌 시작(1주차)
        # ~ 지금"까지 실제로 열린 리그 경기 수로 분모를 바꾼다 — 시즌이
        # 끝나면 자연히 전체 경기수(22 등)와 같아진다.
        _cur_year = get_state().get("current_year") or 0
        _league_total = None
        if p.get("current_team_id") and _raw_league_name and _cur_year:
            _league_total = team_matches_played_in_window(
                p["current_team_id"], _raw_league_name, _cur_year, 1, 0, 0)
        if not _league_total:
            _league_total = _get_season_total_matches(p.get("current_team_id"))
        # [2026-08 안전장치, 신민용 리포트: "출전이 137%로 뜬다"] 근본 원인은
        # game_engine._end_of_season의 season_matches 리셋이 함수 뒷부분
        # 로직 실패 시 통째로 스킵되던 버그였고 그건 별도로 고쳤다(리셋을
        # 스냅샷 직후로 이동) — 다만 화면 표시 자체도, 승격/강등으로 리그
        # 팀 수(=분모)가 바뀌는 등의 드문 경계 상황에서 실제 출전(sm)이
        # 분모를 넘어서더라도 100% 초과로 보이지 않게 표시만 클램프한다
        # (실제 경기 수 sm/_league_total 값 자체는 그대로 보여줌 — 숨기는
        # 건 %뿐).
        _league_rate = min(100.0, round(sm / _league_total * 100, 1)) if _league_total else 0.0
        _all_played, _all_total = get_season_all_competition_appearances(p)
        # [2026-10 신설] 리그 선발 출전 수(교체 제외) — 임대 육성 판정의 선발 비율 기준.
        _starts = p.get("season_league_starts", 0) or 0
        _appear_text = f"{sm}/{_league_total} ({_league_rate}%) · 선발 {_starts} · 총 {_all_played}경기"

        from constants import position_group
        pos = p.get("position","")
        grp = position_group(pos)

        if grp == "GK":
            total_shots = ss + sga
            save_rate = round(ss / total_shots * 100, 1) if total_shots > 0 else 0.0
            s_rows = [
                ("출전",     _appear_text),
                ("선방",     f"{ss}회 ({save_rate}%)"),
                ("실점",     f"{sga}골"),
                ("무실점",   f"{_cs}경기"),
                ("패스성공", f"{d_pac}%"),
                ("평균평점", str(avg_r)),
            ]
        elif grp == "DEF":
            # 수비수: 무실점·차단·패스성공이 핵심. 골/어시는 보조.
            s_rows = [
                ("출전",     _appear_text),
                ("무실점",   f"{_cs}경기"),
                ("차단",     f"{d_blk}회"),
                ("패스성공", f"{d_pac}%"),
                ("평균평점", str(avg_r)),
                ("공격P",    f"{sg}골 {sa}A"),
            ]
        elif pos in ("CM", "CDM", "CAM"):
            # 미드필더: 골/어시 + 기회창출·패스·차단
            s_rows = [
                ("출전",     _appear_text),
                ("골/어시",  f"{sg}골 {sa}A"),
                ("기회창출", f"{d_kp}회"),
                ("패스성공", f"{d_pac}%"),
                ("차단",     f"{d_blk}회"),
                ("평균평점", str(avg_r)),
            ]
        else:
            # 공격수/윙어: 골/어시 + 슈팅·유효슈팅·기회창출·드리블
            s_rows = [
                ("출전",     _appear_text),
                ("골/어시",  f"{sg}골 {sa}A"),
                ("슈팅",     f"{d_sh} (유효 {d_sho})"),
                ("기회창출", f"{d_kp}회"),
                ("드리블",   f"{d_drb}회"),
                ("평균평점", str(avg_r)),
            ]
        for k,v in s_rows:
            self.season_lay.addWidget(_info_row(k, v))

        # 스탯 바
        # [2026-08 신설, 난이도 시스템] 어려움 난이도는 이 신체/기술/정신
        # 스탯바 섹션 전체를 숨긴다(신민용 확정: "좌측 player_panel 아래에
        # 신체 스탯도 안떠야 해") — 상대 선수든 내 선수든 예외 없음.
        for sl in self.stat_section_labels:
            sl.setVisible(not _hard)
        _easy = is_easy_mode(p)
        for s, row in self.stat_rows.items():
            row.setVisible(not _hard)
            if not _hard:
                cur = p.get(s,40)
                mx  = p.get(f"{s}_max",80)
                # [2026-11-13 신민용 요청] 쉬움 난이도는 "현재/지금 천장 | 한계"(한계 = 고강도 훈련으로 끝까지
                # 끌어올릴 수 있는 그 스탯의 최대치 — _stat_limit).
                row.update(sn.get(s,s), cur, mx, lim=(_stat_limit(p, s, mx) if _easy else None))

        # [2026-08] 어려움 난이도에서는 스탯 바가 전부 숨겨지므로 "스탯" 탭
        # 버튼 자체도 숨긴다. 이미 선택돼 있었다면 표시 목록에서도 뺀다.
        self.tab_buttons["스탯"].setVisible(not _hard)
        if _hard and "스탯" in self._order:
            self._order.remove("스탯")
            self._sync_tab_buttons()
            self._rebuild_content()


def _manager_tactic_texts(team_id):
    """[2026-09 신설, 신민용 요청: "감독 관계와 구단 목표 사이에 감독 전술
    이란 새로운 창을 넣고 거기엔 감독이 어떤 전술을 쓰는지 간단하게 표시"]

    그 팀 현재 감독의 전술 3축을 (한 줄 축약, 툴팁 전체) 두 벌로 돌려준다.
    감독이 없거나(구세이브·무소속) 조회에 실패하면 ("-", "") — 호출부는
    감독관계/구단 목표와 똑같이 "-"로 표시한다.

    3축의 의미는 constants.MANAGER_BUILDUP_STYLES 주석 참고:
      공격 성향(style_attack) / 빌드업(style_buildup) / 압박(style_press).
    좁은 한 줄에 다 넣어야 해서 본문은 축약 표기(*_SHORT_KO)를 쓰고,
    전체 표기는 툴팁으로 붙인다.
    """
    if not team_id:
        return "-", ""
    try:
        from database import get_team_manager
        m = get_team_manager(team_id)
    except Exception:
        m = None
    if not m:
        return "-", ""
    from constants import (TACTIC_TENDENCY_KO, MANAGER_BUILDUP_KO, MANAGER_PRESS_KO,
                           MANAGER_BUILDUP_SHORT_KO, MANAGER_PRESS_SHORT_KO)
    atk = TACTIC_TENDENCY_KO.get(m.get("style_attack"), "")
    bld_s = MANAGER_BUILDUP_SHORT_KO.get(m.get("style_buildup"), "")
    prs_s = MANAGER_PRESS_SHORT_KO.get(m.get("style_press"), "")
    short = " · ".join(x for x in (atk, bld_s, prs_s) if x) or "-"

    bld = MANAGER_BUILDUP_KO.get(m.get("style_buildup"), "")
    prs = MANAGER_PRESS_KO.get(m.get("style_press"), "")
    _name = (m.get("name") or "").strip()
    # [2026-10] 지은 이름·선수 출신(선수 이름이 원본)까지 — 감독 이름 해석은 한 곳에서.
    try:
        from database import get_manager_name_info
        _ni = get_manager_name_info([m.get("id")]).get(m.get("id")) or {}
        _name = _ni.get("custom") or _ni.get("fallback") or _name
    except Exception:
        pass
    _tip_lines = [f"{_name} 감독" if _name else "현재 감독"]
    if atk:
        _tip_lines.append(f"공격 성향: {atk}")
    if bld:
        _tip_lines.append(f"빌드업: {bld}")
    if prs:
        _tip_lines.append(f"수비 라인: {prs}")
    return short, "\n".join(_tip_lines)


def _my_cont_goal_text(p):
    """[2026-11 구단 목표 2단계] 내 소속팀의 올해 클럽 대항전 목표 문구. 실패하면 '--'.
    [2026-11-28 신민용 요청] 목표와 대회 이름을 두 줄로 — "16강 진출\nCAF 아프리카 클럽 챌린지컵"
    (호출부가 앞에 "클럽 대항전 : "을 붙여 첫 줄이 "클럽 대항전 : 16강 진출", 둘째 줄이 대회 이름)."""
    try:
        from club import club_goals as _cg
        from database import get_conn as _gc
        from game_engine import get_state as _gs
        tid = (p or {}).get("current_team_id") or 0
        yr = (_gs() or {}).get("current_year")
        if not tid or not yr:
            return "--"
        conn = _gc()
        try:
            part = _cg.cont_goal_parts(conn, tid, [yr]).get(int(yr))
        finally:
            conn.close()
        if not part:
            return "--"
        goal, name = part
        return f"{goal}\n{name}" if name else goal
    except Exception:
        return "--"


def _info_row(key, val):
    """이미지처럼 '라벨칸 + 값칸'을 테두리 박스로 감싼 한 행.
    - 라벨칸: 고정폭(키 텍스트), 값칸: 남는 공간 전부 차지(글자 길어도 줄바꿈).
    - 값이 길어 잘릴 일은 WordWrap으로 처리하고, 패널 폭 자체는
      MainWindow의 스플리터 최소폭으로 확보한다.
    """
    w = QFrame()
    w.setObjectName("infoRow")
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)

    kl = QLabel(key)
    kl.setObjectName("infoKey")
    kl.setFixedWidth(64)
    kl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter)

    vl = QLabel(val)
    vl.setObjectName("infoVal")
    vl.setWordWrap(True)
    vl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

    h.addWidget(kl)
    h.addWidget(vl, 1)   # 값칸이 남는 폭을 모두 차지
    return w


def _club_goal_row(league_goal, cont_txt):
    """[2026-12-01 신설, 신민용 요청: "구단 목표랑 그 아래 상자를 연결한 후 클럽 대항전이 구단 목표 아래에 써지게"]
    예전엔 "구단 목표 | 리그 : …" 줄과 라벨이 빈 "| 클럽 대항전 : …" 줄 두 개였다. 이제 한 상자 — 라벨 칸 "구단 목표"
    하나(세로 가운데), 값 칸은 첫 줄 "리그 : …", 둘째 줄 "클럽 대항전 : …"(목표가 있으면 셋째 줄에 대회 이름).
    값 칸은 줄바꿈되며 세로로 늘어나므로 칸이 모자라 잘리지 않는다. 대항전 목표는 7주차 추첨으로 참가가 확정된
    뒤에 생기고, 그 전·미참가면 "--"."""
    return _info_row("구단 목표", f"리그 : {league_goal or '-'}\n클럽 대항전 : {cont_txt or '--'}")


class _SubSplitRow:
    """[2026-11-26] rows 목록 안에서 "부포 반반 줄"을 표시하는 표식(값 = display_subs 결과)."""
    __slots__ = ("subs",)

    def __init__(self, subs):
        self.subs = list(subs or [])


def _info_row_split(key, subs):
    """[2026-11-26 신설, 신민용 요청: "부포 창 절반으로 나눠서 부포2까지"] _info_row와 같은 라벨칸 + 값칸을
    1:1로 나눈 두 칸 — 왼쪽부터 부포 1, 부포 2. 없으면 "—", 같은 칸 부포는 "LM*". 칸마다 툴팁으로 설명."""
    try:
        from ui import sub_split as _ssplit
        halves = _ssplit.halves(subs)
    except Exception:
        halves = [((subs[i][0] if i < len(subs) and subs[i][0] else "—"), "", bool(i < len(subs) and subs[i][0]))
                  for i in range(2)]
    w = QFrame()
    w.setObjectName("infoRow")
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)

    kl = QLabel(key)
    kl.setObjectName("infoKey")
    kl.setFixedWidth(64)
    kl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter)
    kl.setToolTip("왼쪽 = 부포 1, 오른쪽 = 부포 2 (* = 같은 칸 부포, 전술 활용)")
    h.addWidget(kl)
    for i, (txt, tip, has) in enumerate(halves):
        vl = QLabel(txt if has else "—")
        vl.setObjectName("infoValMid" if i == 0 else "infoVal")
        vl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        if not has:
            vl.setStyleSheet("color: #777777;")
        if tip:
            vl.setToolTip(tip)
        h.addWidget(vl, 1)
    return w


def _info_row_2val(key, val1, val2, ratio=(1, 2)):
    """[2026-08 신설, 신민용 요청: "감독 호감도 표시하는 상자를 1대2로
    나눠서 2에 감독의 목표(성향)를 넣는 게 좋을 거 같은데"] _info_row와
    같은 라벨칸 + 그 옆에 값칸을 2개(좁은 쪽=수치, 넓은 쪽=성향 텍스트)
    1:2 비율로 배치. 감독관계(숫자)+감독 성향 표시 전용."""
    w = QFrame()
    w.setObjectName("infoRow")
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)

    kl = QLabel(key)
    kl.setObjectName("infoKey")
    kl.setFixedWidth(64)
    kl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter)

    vl1 = QLabel(val1)
    vl1.setObjectName("infoValMid")
    vl1.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignCenter)

    vl2 = QLabel(val2)
    vl2.setObjectName("infoVal")
    vl2.setWordWrap(True)
    vl2.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

    h.addWidget(kl)
    h.addWidget(vl1, ratio[0])
    h.addWidget(vl2, ratio[1])
    return w


def _clear_layout(lay):
    while lay.count():
        item = lay.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


def _fame(fame, lang):
    if fame >= 90: return "레전드"   if lang=="ko" else "Legend"
    if fame >= 70: return "월드클래스" if lang=="ko" else "World Class"
    if fame >= 50: return "유명"     if lang=="ko" else "Famous"
    if fame >= 30: return "알려짐"   if lang=="ko" else "Known"
    if fame >= 10: return "신인"     if lang=="ko" else "Rookie"
    return "무명" if lang=="ko" else "Unknown"


def _fmt_stat(v):
    """[2026-11-16 신민용 리포트: "상세 스탯에 105.80000000001처럼 나온다"] 스탯 값 표시 — 소수 계산 오차를
    없애려고 소수 첫째 자리로 반올림하고, 정수면 소수점 없이 보인다(105.8 / 72). 값 자체는 바꾸지 않는다(표시 전용)."""
    try:
        f = round(float(v), 1)
    except (TypeError, ValueError):
        return str(v)
    return str(int(f)) if f.is_integer() else f"{f:.1f}"


class StatRow(QWidget):
    def __init__(self, stat_key):
        super().__init__()
        lay = QHBoxLayout(self); lay.setContentsMargins(0,1,0,1); lay.setSpacing(4)

        self.lbl_name = QLabel(stat_key); self.lbl_name.setFixedWidth(55)
        self.lbl_name.setStyleSheet("color:#888888;font-size:11px;")

        self.bar_widget = StatBar()
        self.bar_widget.setFixedHeight(10)

        self.lbl_val = QLabel("0/0"); self.lbl_val.setFixedWidth(58)
        self.lbl_val.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.lbl_val.setStyleSheet("color:#aaaaaa;font-size:11px;")
        # [2026-11-13 신설, 신민용 요청] 쉬움 난이도 전용 "| 한계" 칸 — 다른 난이도에선 숨긴다.
        self.lbl_lim = QLabel(""); self.lbl_lim.setFixedWidth(36)
        self.lbl_lim.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.lbl_lim.setStyleSheet("color:#7fb8ff;font-size:11px;")
        self.lbl_lim.setToolTip("한계 — 고강도 훈련으로 끝까지 끌어올릴 수 있는 이 스탯의 최대치")
        self.lbl_lim.hide()

        lay.addWidget(self.lbl_name); lay.addWidget(self.bar_widget); lay.addWidget(self.lbl_val)
        lay.addWidget(self.lbl_lim)

    def update(self, name, cur, mx, lim=None):
        self.lbl_name.setText(name)
        self.bar_widget.set_values(cur, mx)
        self.lbl_val.setText(f"{_fmt_stat(cur)}/{_fmt_stat(mx)}")
        if lim is None:
            self.lbl_lim.hide()
        else:
            self.lbl_lim.setText(f"| {_fmt_stat(lim)}")
            self.lbl_lim.show()


def _ovr_limit(p):
    """[2026-11-13] 이 선수 OVR의 한계 — 신 등급은 talent_cap(100~105) 그대로, 그 외 등급은 OVR이 99로
    클램프되므로(game_engine 훈련 처리) min(99, talent_cap)."""
    cap = int(p.get("talent_cap") or 0) or 99
    return cap if p.get("talent_tier") == "god" else min(99, cap)


def _stat_limit(p, stat, mx):
    """[2026-11-13] 스탯 하나의 한계 — 고강도 훈련으로 이 선수가 그 스탯을 끌어올릴 수 있는 최대치
    (game_engine.stat_break_cap: 주특기 재능+12 / 평범 재능+2 / 약점 재능−6). 지금 _max가 이미 더 높으면
    (규칙 변경 전에 오른 값) _max. 신체 스탯은 나이별 신체 상한(35세+)이 있으면 그 아래로."""
    from constants import PHYSICAL_STATS, get_physical_age_cap, get_physical_age_cap_god
    from game_engine import stat_break_cap
    lim = stat_break_cap(p.get("position"), p.get("body_type"), stat, p.get("talent_cap"))
    if stat in PHYSICAL_STATS:
        _pc = (get_physical_age_cap_god(p.get("age") or 0) if p.get("talent_tier") == "god"
               else get_physical_age_cap(p.get("age") or 0))
        if _pc is not None:
            lim = min(lim, _pc)
    try:
        return int(max(round(float(mx)), lim))
    except (TypeError, ValueError):
        return lim


class StatBar(QWidget):
    """0~125 기준 바. 노란색=현재스탯, 회색반투명=한계스탯 위치 표시.
    스페셜리스트의 100 초과 스탯도 막대 길이에 반영되도록 상한을 125로 둔다."""
    BAR_MAX = 125
    def __init__(self, bar_max=None):
        super().__init__()
        self._cur = 0
        self._mx  = 80
        self._cur_color = None  # None이면 비율로 자동 결정
        # 스탯바는 0~125(스페셜리스트 100 초과 반영), 스트레스/행복도 등
        # 0~100이 최대인 값은 bar_max=100을 줘서 100에서 바가 꽉 차게 한다.
        if bar_max is not None:
            self.BAR_MAX = bar_max
        self.setMinimumWidth(60)

    def set_values(self, cur, mx):
        self._cur = max(0, min(self.BAR_MAX, cur))
        self._mx  = max(0, min(self.BAR_MAX, mx))
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtGui import QPainter, QBrush, QColor, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        r = 3  # border-radius

        # 배경 (0~BAR_MAX)
        p.setBrush(QBrush(QColor("#2a2a2a")))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(0, 0, w, h, r, r)

        # 한계스탯 영역 (반투명 회색)
        mx_w = int(w * self._mx / self.BAR_MAX)
        if mx_w > 0:
            p.setBrush(QBrush(QColor(120, 120, 120, 60)))
            p.drawRoundedRect(0, 0, mx_w, h, r, r)

        # 현재 스탯 바 (색상)
        cur_w = int(w * self._cur / self.BAR_MAX)
        if cur_w > 0:
            if self._cur_color:
                color = self._cur_color
            else:
                ratio = self._cur / self._mx if self._mx > 0 else 0
                if ratio >= 0.85:
                    color = QColor("#00cc44")
                elif ratio >= 0.60:
                    color = QColor("#ccaa00")
                else:
                    color = QColor("#cc4400")
            p.setBrush(QBrush(color))
            p.drawRoundedRect(0, 0, cur_w, h, r, r)

        # 한계스탯 경계선 (흰색 세로줄) — 반투명 한계바 끝에 정확히 일치시킨다.
        #   (버그수정) 기존엔 /100 으로 그려 BAR_MAX(125) 기준인 반투명바와
        #   스케일이 어긋나 선이 오른쪽으로 밀려 있었다.
        mx_x = int(w * self._mx / self.BAR_MAX)
        if 0 < mx_x < w:
            p.setPen(QPen(QColor(200, 200, 200, 140), 1))
            p.drawLine(mx_x, 0, mx_x, h)

        p.end()

class BodySilhouette(QWidget):
    """부상 부위를 강조해서 보여주는 신체 실루엣 위젯.

    부상 시스템 설계 문서 10~13번 항목 컨셉대로, 해부학 도감이 아니라
    "부상 위치만 알려주는 자연스러운 실루엣"으로 그린다. 별도 SVG 에셋
    파일 없이 코드베이스의 StatBar와 동일하게 QPainter로 직접 그려서
    파일 하나만 옮겨도 바로 동작하게 했다(추후 진짜 삽화로 바꾸고
    싶으면 paintEvent만 QSvgRenderer로 교체하면 됨).

    [2026-08 확장, 신민용 요청] 부상 데이터 풀이 145종(목/어깨/골반/
    허리/손목/발 등)으로 늘어나면서 예전 구조(가슴/배/팔/다리만 존재)로는
    표시가 안 되는 부위가 많아졌다 — 목·어깨를 별도 zone으로 새로 쪼개고,
    허리(back)·골반(pelvis) zone을 추가했고, 다리 끝에 발(foot) zone도
    새로 붙였다(발가락 부상은 요청대로 별도 zone 없이 발에 포함). 손가락/
    손목도 마찬가지로 손(hand) zone 하나로 통합.
    """
    # 디자인 좌표계(위→아래 170×336) 기준 각 부위 사각형: (x, y, w, h, 모서리반지름)
    # [2026-08 수정, 신민용 리포트: "우측 팔이 엉덩이랑 붙어있다"] 팔(손/팔뚝)과
    # 다리(허벅지 이하) 열의 중심이 캔버스 중심(x=85)을 기준으로 좌우 정확히
    # 대칭이 아니었다 — 특히 pelvis가 85가 아니라 88 중심으로 3만큼 밀려있고,
    # 다리 전체(허벅지~발)가 좌측은 중심에서 11만큼, 우측은 19만큼 떨어져
    # 있어(비대칭) 우측 팔뚝/손이 골반·허벅지와 실제로 겹쳤다. 모든 좌우 쌍을
    # 캔버스 중심 기준 정확히 같은 거리로 재배치하고, 인접하지 않은 부위끼리
    # 겹치는 곳이 없는지 좌표 검증까지 마쳤다(팔/다리/골반/어깨 전 쌍 대칭
    # 확인 + 전체 zone 쌍 겹침 0건 확인).
    ZONE_RECTS = {
        "neck":        (78, 42, 14, 10, 3),
        "l_shoulder":  (40, 52, 26, 23, 9),
        "r_shoulder":  (104, 52, 26, 23, 9),
        "chest":       (66, 52, 38, 38, 8),
        "abdomen":     (68, 90, 34, 35, 8),
        "back":        (68, 125, 34, 18, 6),
        "pelvis":      (59, 143, 52, 24, 10),
        "l_upper_arm": (36, 75, 22, 44, 10),
        "l_elbow":     (37, 119, 20, 14, 6),
        "l_forearm":   (38, 133, 18, 44, 8),
        "l_hand":      (35, 177, 24, 24, 10),
        "r_upper_arm": (112, 75, 22, 44, 10),
        "r_elbow":     (113, 119, 20, 14, 6),
        "r_forearm":   (114, 133, 18, 44, 8),
        "r_hand":      (111, 177, 24, 24, 10),
        "l_thigh": (61, 167, 22, 64, 10),
        "r_thigh": (87, 167, 22, 64, 10),
        "l_knee":  (63, 231, 18, 16, 6),
        "r_knee":  (89, 231, 18, 16, 6),
        "l_calf":  (62, 247, 20, 52, 8),
        "r_calf":  (88, 247, 20, 52, 8),
        "l_ankle": (64, 299, 16, 14, 5),
        "r_ankle": (90, 299, 16, 14, 5),
        "l_foot":  (61, 313, 22, 16, 6),
        "r_foot":  (87, 313, 22, 16, 6),
    }
    HEAD_RECT = (68, 6, 34, 36)   # 원(머리) — x,y,w,h
    DESIGN_W, DESIGN_H = 170, 336
    DEFAULT_COLOR = QColor("#3a3a3a")

    def __init__(self):
        super().__init__()
        self.setMinimumSize(95, 190)
        self._zone = None
        self._color = None

    def set_highlight(self, zone: str | None, color):
        """zone=None이면 부상 없음(전부 기본색). zone은 ZONE_RECTS 키거나 'head'."""
        self._zone = zone
        self._color = color
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        avail_w, avail_h = self.width(), self.height()
        scale = max(0.01, min(avail_w / self.DESIGN_W, avail_h / self.DESIGN_H))
        off_x = (avail_w - self.DESIGN_W * scale) / 2
        off_y = (avail_h - self.DESIGN_H * scale) / 2
        p.translate(off_x, off_y)
        p.scale(scale, scale)
        p.setPen(Qt.PenStyle.NoPen)

        # 머리
        hx, hy, hw, hh = self.HEAD_RECT
        p.setBrush(QBrush(self._color if self._zone == "head" else self.DEFAULT_COLOR))
        p.drawEllipse(hx, hy, hw, hh)

        # 목 / 어깨 / 몸통 / 팔 / 다리
        for zone, (x, y, w, h, r) in self.ZONE_RECTS.items():
            p.setBrush(QBrush(self._color if zone == self._zone else self.DEFAULT_COLOR))
            p.drawRoundedRect(x, y, w, h, r, r)

        # 강조 부위 하이라이트 테두리 (한 번 더 눈에 띄게)
        if self._zone:
            p.setPen(QPen(QColor(255, 255, 255, 170), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            if self._zone == "head":
                p.drawEllipse(hx, hy, hw, hh)
            elif self._zone in self.ZONE_RECTS:
                x, y, w, h, r = self.ZONE_RECTS[self._zone]
                p.drawRoundedRect(x, y, w, h, r, r)

        p.end()