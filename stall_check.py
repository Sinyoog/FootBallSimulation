# -*- coding: utf-8 -*-
"""멈춘 곳 찾기 — 게임은 평소와 똑같이 켜지고, 20초마다 "지금 어느 줄을 실행 중인지"를 stall_log.txt에 적는다.
게임 코드·세이브는 바꾸지 않는다. 사용: python stall_check.py"""
import faulthandler
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
_log = open(os.path.join(HERE, "stall_log.txt"), "w", encoding="utf-8")
faulthandler.enable(file=_log)
faulthandler.dump_traceback_later(20, repeat=True, file=_log)

import main

main.main()