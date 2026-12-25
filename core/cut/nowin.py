"""Windows 上叫外部程式（ffmpeg、powershell…）一律不跳黑色視窗。
各程式開頭 import nowin 就好；有自己指定 creationflags 的照它的。"""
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
