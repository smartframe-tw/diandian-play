# -*- coding: utf-8 -*-
# 點點剪 1.2.0（Muse 版）　© 智影視界 SMART FRAME　授權見最外層 LICENSE.txt
import os
import subprocess

if os.name == "nt" and not getattr(subprocess, "_nowin", False):
    _Popen = subprocess.Popen

    class _NoWinPopen(_Popen):
        def __init__(self, *a, **k):
            if not k.get("creationflags"):
                k["creationflags"] = 0x08000000
            super().__init__(*a, **k)

    subprocess.Popen = _NoWinPopen
    subprocess._nowin = True
