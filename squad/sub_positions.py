# -*- coding: utf-8 -*-
"""[2026-12-25] 이 파일은 subpos/sub_positions.py로 옮겼다. 예전 경로(squad.sub_positions)로 부르는 파일이 그대로 돌게 하는
연결 파일 — 같은 모듈 객체를 돌려주므로 캐시·상태도 하나다. 새 코드는 subpos에서 불러온다."""
import sys

from subpos import sub_positions as _real

sys.modules[__name__] = _real