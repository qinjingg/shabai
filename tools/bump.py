# -*- coding: utf-8 -*-
"""改版本号 —— 只改这一处，其余全跟着同步。

用法（在仓库根目录）：
    Shibai\\runtime\\python.exe -X utf8 tools\\bump.py 1.5.1
    Shibai\\runtime\\python.exe -X utf8 tools\\bump.py 1.6.0 -m "新增批量导出"

它做四件事：
  1. 改 Shibai\\version.py 的 __version__
  2. 生成 安装包\\版本.inc（Inno 编译时读，含三段版和四段版）
  3. 同步 Shibai\\使用说明.txt 里的版本号与安装包文件名
  4. 打印下一步该跑的命令
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VER_PY = ROOT / "Shibai" / "version.py"
INC = ROOT / "安装包" / "版本.inc"
README = ROOT / "Shibai" / "使用说明.txt"


def main(argv):
    args = [a for a in argv if not a.startswith("-")]
    if not args:
        print("用法：bump.py 1.5.1 [-m 说明]")
        return 2
    ver = args[0].strip().lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        print("版本号要三段数字，例如 1.5.1（你现在给的是 %r）" % ver)
        return 2

    major, minor, patch = ver.split(".")
    inc = (
        "; 本文件由 tools\\bump.py 自动生成，不要手改（真源是 Shibai\\version.py）\n"
        "#define AppVer \"%s\"\n"
        "#define AppVerShort \"%s.%s\"\n"
        "#define AppVer4 \"%s.%s.%s.0\"\n" % (ver, major, minor, major, minor, patch)
    )

    src = VER_PY.read_text(encoding="utf-8")
    new, n = re.subn(r'__version__\s*=\s*["\'][^"\']*["\']',
                     '__version__ = "%s"' % ver, src, count=1)
    if not n:
        print("在 %s 里找不到 __version__，请检查文件是否被改坏了" % VER_PY)
        return 1
    VER_PY.write_text(new, encoding="utf-8")

    INC.parent.mkdir(parents=True, exist_ok=True)
    INC.write_text(inc, encoding="utf-8-sig")

    if README.is_file():
        text = README.read_text(encoding="utf-8")
        text = re.sub(r"^拾白 Windows 11 x64 离线版 .*$",
                      "拾白 Windows 11 x64 离线版 %s" % ver, text, count=1, flags=re.M)
        text = re.sub(r"拾白-[\d.]+-安装包", "拾白-%s-安装包" % ver, text)
        README.write_text(text, encoding="utf-8")

    print("版本号已改为 %s" % ver)
    print("  已写 %s" % VER_PY.name)
    print("  已写 %s" % INC.relative_to(ROOT))
    if README.is_file():
        print("  已同步 %s" % README.name)
    print("\n下一步：tools\\发布.ps1 -Full        （打完整安装包，模型没变就不要加 -Full）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
