# -*- coding: utf-8 -*-
"""打「代码包」—— 日常发版真正要发的东西，几百 KB。

用 Python 的 zipfile 而不是 PowerShell 的 Compress-Archive：中文文件名（使用说明.txt、
拾白.ico）用 Compress-Archive 打出来会乱码，Python 的 UTF-8 标记能保证解压端正确还原。

用法：
    Shibai\\runtime\\python.exe -X utf8 tools\\mkcode.py
输出：dist\\Shibai-code-<版本>.zip
"""

import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "Shibai"
DIST = ROOT / "dist"

sys.path.insert(0, str(SRC))
import updater            # noqa: E402  白名单只在一处定义
import version            # noqa: E402


def collect():
    files = []
    for name in sorted(updater.CODE_FILES):
        p = SRC / name
        if p.is_file():
            files.append((p, name))
    for rel in updater.CODE_DIRS:
        d = SRC / rel.rstrip("/")
        if d.is_dir():
            for p in sorted(d.rglob("*")):
                if p.is_file():
                    files.append((p, p.relative_to(SRC).as_posix()))
    return files


def main():
    ver = version.__version__
    files = collect()
    if not files:
        print("白名单里的文件一个都没找到，检查 updater.CODE_FILES")
        return 1
    DIST.mkdir(exist_ok=True)
    out = DIST / ("Shibai-code-%s.zip" % ver)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p, name in files:
            # 中文名加 UTF-8 标记，避免在别的解压工具里乱码
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.flag_bits |= 0x800
            info.external_attr = 0o644 << 16
            zf.writestr(info, p.read_bytes())
    data = out.read_bytes()
    print("代码包：%s" % out)
    print("  版本  : %s" % ver)
    print("  文件  : %d 个（%s）" % (len(files), "、".join(n for _, n in files[:6]) + ("…" if len(files) > 6 else "")))
    print("  体积  : %.1f KB" % (len(data) / 1024))
    print("  SHA256: %s" % hashlib.sha256(data).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
