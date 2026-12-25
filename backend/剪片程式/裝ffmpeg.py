"""安裝用：把 static-ffmpeg 下載的 ffmpeg、ffprobe 連到 .venv/bin，讓剪片程式找得到。"""
import os
import sys
import static_ffmpeg.run as r

b = os.path.join(sys.prefix, "bin")
for n, p in zip(("ffmpeg", "ffprobe"), r.get_or_fetch_platform_executables_else_raise()):
    t = os.path.join(b, n)
    if os.path.lexists(t):
        os.unlink(t)
    os.symlink(p, t)
