# -*- coding: utf-8 -*-
"""가문(자녀) 시스템 — 가족 관련 파일은 전부 이 폴더에 둔다.
  core.py         데이터 처리·판정(결혼·임신·출산·재능·국적·배우자)
  test_family.py  단위 테스트(python3 -m family.test_family)
게임 쪽에서 부르는 입구는 아래뿐이다."""
from family.core import ensure_player_root, on_week, youth_entry  # noqa: F401
# [2단계] 플레이어 결혼·출산 — 버튼 UI 전까지 테스트용 임시 진입점
from family.core import (player_marry, player_try_birth, player_birth_status,  # noqa: F401
                         player_set_stop_births)