#!/usr/bin/env python3
"""zeroline 启动入口（对应 SilverServerReborn 的 ssr.py）。

用法：
    py -3.12 zeroline.py serve [options]
    py -3.12 zeroline.py print-player [input] [options]
    py -3.12 zeroline.py pack-player [input] [options]
    py -3.12 zeroline.py version

服务端驻留当前终端；Ctrl+C 或结束进程即可停止。
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.zeroline_server import main

if __name__ == "__main__":
    raise SystemExit(main())

