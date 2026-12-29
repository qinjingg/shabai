# -*- coding: utf-8 -*-
"""拾白升级模块：查新版本、下载、校验、落地。只依赖标准库（PySide6 仅用来包线程）。

为什么分两条通道
----------------
安装目录里 runtime/ 有 590 MB、models/ 有 1.85 GB，但每次改版真正变的只有 app.py 等
几十 KB 的脚本。所以：

  code —— 代码包（几百 KB）：只覆盖白名单里的程序文件，不碰 runtime/ 和 models/，秒级完成，
          已抠好的成品、输出目录、激活信息、试用记录全部不受影响。日常发版走这条。
  full —— 全量安装包（约 1.7 GB）：静默覆盖安装，只在「模型或运行库变了」和「首次安装」时用。

更新源（在 version.py 里配，都填则先 GitHub 后静态源；可用环境变量 SHIBAI_UPDATE_URL 覆盖）
--------------------------------------------------------------------------------
1) GITHUB_REPO = "owner/repo"，读 Releases 的 latest：
   - 资产名里带 code 且是 .zip  -> 代码包
   - 资产名是 .exe              -> 全量安装包
2) UPDATE_JSON_URL 指向一个静态 JSON（自建 OSS/CDN，适合国内和私有仓库）：
   {
     "version": "1.5.1",
     "notes": "修复……\\n- 第二条",
     "code": {"url": "https://.../Shibai-code-1.5.1.zip", "size": 51234, "sha256": "…（可选）"},
     "full": {"url": "https://.../拾白-1.5.1-安装包.exe", "size": 1700000000, "sha256": "…"}
   }

命令行自检（不启动界面）：
   "<安装目录>\\runtime\\python.exe" -X utf8 updater.py
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from urllib.request import Request, urlopen

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONF_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Shibai")
USER_AGENT = "Shibai-Updater"
TIMEOUT = 15
CHUNK = 256 * 1024

# 代码包允许覆盖的文件（其余一律拒绝，防止「代码包」偷偷换掉 runtime 或模型）
CODE_FILES = {
    "app.py", "worker.py", "clipboard14.py", "lic.py", "updater.py", "version.py",
    "check.py", "Check.cmd", "Start.cmd", "使用说明.txt", "NOTICE.txt", "拾白.ico",
}
CODE_DIRS = ("assets/",)


class UpdaterError(RuntimeError):
    """带中文说明的升级错误，界面直接显示 str(e)。"""


# ------------------------------------------------------------------ 数据结构
@dataclass
class Asset:
    name: str
    url: str
    size: int = 0
    sha256: str = ""


@dataclass
class Release:
    version: str
    notes: str = ""
    code: Asset | None = None
    full: Asset | None = None
    source: str = ""


# ------------------------------------------------------------------ 版本比较
def ver_tuple(v):
    parts = []
    for x in str(v or "").strip().lstrip("v").split("."):
        digits = "".join(ch for ch in x if ch.isdigit())
        if digits:
            parts.append(int(digits))
    return tuple(parts) or (0,)


def is_newer(remote, current):
    a, b = ver_tuple(remote), ver_tuple(current)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


# ------------------------------------------------------------------ 取源与解析
def sources():
    """返回 [(kind, target)]，kind 为 'github' 或 'json'。"""
    try:
        import version as v
    except Exception:                                   # 极端情况：version.py 丢了
        return []
    env = os.environ.get("SHIBAI_UPDATE_URL", "").strip()
    json_url = env or (getattr(v, "UPDATE_JSON_URL", "") or "").strip()
    repo = (getattr(v, "GITHUB_REPO", "") or "").strip().strip("/")

    out = []
    if env:
        out.append(("json", env))                       # 调试时最高优先级
    if repo:
        out.append(("github", repo))
    if json_url and not env:
        out.append(("json", json_url))
    return out


def _get(url, timeout=TIMEOUT):
    req = Request(url, headers={"User-Agent": USER_AGENT,
                                "Accept": "application/vnd.github+json"})
    with urlopen(req, timeout=timeout) as r:
        return r.read()


def _from_github(repo):
    raw = _get("https://api.github.com/repos/%s/releases/latest" % repo)
    data = json.loads(raw.decode("utf-8"))
    ver = str(data.get("tag_name") or data.get("name") or "").strip().lstrip("v")
    rel = Release(version=ver, notes=str(data.get("body") or "").strip(), source="github")
    for a in data.get("assets") or []:
        name = str(a.get("name") or "")
        url = str(a.get("browser_download_url") or "")
        if not url:
            continue
        sha = str(a.get("digest") or "")
        if sha.startswith("sha256:"):
            sha = sha[7:]
        asset = Asset(name=name, url=url, size=int(a.get("size") or 0), sha256=sha.lower())
        low = name.lower()
        if low.endswith(".zip") and "code" in low:
            rel.code = asset
        elif low.endswith(".exe"):
            rel.full = asset
    return rel


def _from_json(url):
    data = json.loads(_get(url).decode("utf-8"))

    def pick(obj):
        if not isinstance(obj, dict):
            return None
        u = str(obj.get("url") or "")
        if not u:
            return None
        name = str(obj.get("name") or os.path.basename(u.split("?")[0]))
        return Asset(name=name, url=u, size=int(obj.get("size") or 0),
                     sha256=str(obj.get("sha256") or "").strip().lower())

    return Release(version=str(data.get("version") or data.get("tag") or "").strip().lstrip("v"),
                   notes=str(data.get("notes") or data.get("body") or "").strip(),
                   code=pick(data.get("code")), full=pick(data.get("full")),
                   source=url)


def fetch_release(current=None, timeout=TIMEOUT):
    """有更新返回 Release，已是最新或未配置源返回 None；网络/解析失败抛 UpdaterError。"""
    srcs = sources()
    if not srcs:
        raise UpdaterError("没有配置更新源。\n\n"
                           "请在 version.py 里填 GITHUB_REPO 或 UPDATE_JSON_URL 后再发版；"
                           "未配置时本机不会联网检查。")
    errs = []
    for kind, target in srcs:
        try:
            rel = _from_github(target) if kind == "github" else _from_json(target)
        except Exception as e:
            errs.append("%s：%s" % (kind, e))
            continue
        if not rel.version:
            errs.append("%s：返回里没有版本号" % kind)
            continue
        if not rel.code and not rel.full:
            errs.append("%s：这个版本没有可下载的文件" % kind)
            continue
        if current and not is_newer(rel.version, current):
            return None
        return rel
    raise UpdaterError("检查更新失败：\n" + "\n".join(errs))


def plan(rel):
    """决定走哪条通道：('code', asset) 或 ('full', asset)；没有可用资产抛错。"""
    if rel.code and rel.code.url:
        return "code", rel.code
    if rel.full and rel.full.url:
        return "full", rel.full
    raise UpdaterError("这个版本没有可下载的更新文件。")


# ------------------------------------------------------------------ 下载与校验
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def download(asset, dst, progress=None, cancelled=None, timeout=TIMEOUT):
    """下载到 dst 并返回路径；progress(已下载, 总大小, 速度B/s)。"""
    os.makedirs(os.path.dirname(os.path.abspath(dst)) or ".", exist_ok=True)
    req = Request(asset.url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=timeout) as r, open(dst, "wb") as f:
        total = int(r.headers.get("Content-Length") or asset.size or 0)
        got = 0
        t0 = time.time()
        while True:
            if cancelled and cancelled():
                raise UpdaterError("已取消")
            chunk = r.read(CHUNK)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if progress:
                progress(got, total, got / max(0.001, time.time() - t0))
    if asset.size and got < asset.size:
        raise UpdaterError("下载不完整（%d / %d 字节），请重试" % (got, asset.size))
    return dst


def verify_file(path, asset):
    """SHA256 校验。发布方给了校验值就必须一致；没给（旧版 Release）放行但返回 False。"""
    if not asset.sha256:
        return False
    got = sha256_file(path)
    if got.lower() != asset.sha256.lower():
        raise UpdaterError("文件校验不通过，已停止安装。\n\n"
                           "期望 %s\n实际 %s\n\n请重试；多次出现请联系提供方。"
                           % (asset.sha256.lower(), got))
    return True


# ------------------------------------------------------------------ 代码包落地
def _norm(name):
    n = name.replace("\\", "/")
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise UpdaterError("代码包里有非法路径：%s" % name)
    return "/".join(parts)


def _allowed(rel):
    return rel in CODE_FILES or any(rel.startswith(d) for d in CODE_DIRS)


def _entries(zf):
    """返回 [(规范化名, ZipInfo)]，自动去掉唯一的顶层目录（Shibai/xx -> xx）。"""
    items = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        items.append((_norm(info.filename), info))
    if not items:
        raise UpdaterError("代码包是空的")
    tops = {n.split("/")[0] for n, _ in items}
    if len(tops) == 1 and all("/" in n for n, _ in items):
        cut = tops.pop() + "/"
        items = [(n[len(cut):], i) for n, i in items]
    return items


def zip_version(zip_path):
    """读代码包里的 version.py 拿到它的版本号；不是拾白的包就返回空串。"""
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for name, info in _entries(zf):
                if name == "version.py":
                    src = zf.read(info).decode("utf-8", "replace")
                    m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)", src)
                    return m.group(1).strip() if m else ""
    except zipfile.BadZipFile:
        raise UpdaterError("这个文件不是有效的 zip，可能下载没下完。")
    return ""


def check_code_zip(zip_path, expect_version=None):
    """预检：包内文件是否都在白名单、版本号是否与发布版本一致。返回文件清单。"""
    with zipfile.ZipFile(zip_path) as zf:
        items = _entries(zf)
        bad = [n for n, _ in items if not _allowed(n)]
        if bad:
            raise UpdaterError("代码包里有不该出现的文件，已拒绝安装：\n" +
                               "\n".join(bad[:8]) + ("\n…" if len(bad) > 8 else ""))
        if expect_version:
            for n, info in items:
                if n != "version.py":
                    continue
                src = zf.read(info).decode("utf-8", "replace")
                m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)", src)
                if m and m.group(1).strip() != str(expect_version).strip():
                    raise UpdaterError("代码包版本是 %s，发布版本是 %s，对不上。\n"
                                       "请改用完整安装包更新。"
                                       % (m.group(1), expect_version))
        return [n for n, _ in items]


def apply_code_zip(zip_path, expect_version=None, app_dir=APP_DIR):
    """把代码包覆盖到安装目录，旧的先备份。返回 (改动的文件, 备份目录)。"""
    items_names = check_code_zip(zip_path, expect_version)
    backup = os.path.join(CONF_DIR, "backup", time.strftime("%Y%m%d-%H%M%S"))
    with zipfile.ZipFile(zip_path) as zf:
        items = dict(_entries(zf))
        # 1) 备份将被覆盖的旧文件
        for rel in items_names:
            src = os.path.join(app_dir, rel.replace("/", os.sep))
            if os.path.isfile(src):
                dst = os.path.join(backup, rel.replace("/", os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                try:
                    shutil.copy2(src, dst)
                except Exception:
                    pass
        # 2) 覆盖写入
        for rel in items_names:
            dst = os.path.join(app_dir, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with zf.open(items[rel]) as s, open(dst, "wb") as d:
                shutil.copyfileobj(s, d)
    # 3) 清掉可能残留的 pyc（版本号变了，旧缓存没用）
    cache = os.path.join(app_dir, "__pycache__")
    if os.path.isdir(cache):
        shutil.rmtree(cache, ignore_errors=True)
    return items_names, backup


# ------------------------------------------------------------------ 启动/重启
def _win_flags():
    if os.name != "nt":
        return {}
    return {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
            "close_fds": True}


def _pythonw():
    exe = sys.executable or ""
    if os.path.basename(exe).lower() == "pythonw.exe":
        return exe
    cand = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return cand if os.path.isfile(cand) else exe


def _app_env(app_dir):
    env = os.environ.copy()
    env["QT_PLUGIN_PATH"] = ""
    env["QT_QPA_PLATFORM_PLUGIN_PATH"] = ""
    env["QT_QPA_PLATFORM"] = "windows"
    env["PATH"] = os.path.join(app_dir, "runtime") + ";" + env.get("PATH", "")
    return env


def restart(app_dir=APP_DIR):
    """重新拉起自己（等价于点桌面快捷方式）。"""
    subprocess.Popen([_pythonw(), "-X", "utf8", os.path.join(app_dir, "app.py")],
                     cwd=app_dir, env=_app_env(app_dir), **_win_flags())


def schedule_installer(installer, app_dir=APP_DIR):
    """静默覆盖安装，装完自动重新打开。用独立的小脚本做，避免本进程退出把它带走。

    注意：脚本用 UTF-8 写、由 pythonw 执行，所以安装包路径或安装目录带中文都不会出错。
    """
    helper = os.path.join(tempfile.gettempdir(), "shibai_update_run.py")
    code = (
        "# -*- coding: utf-8 -*-\n"
        "import os, subprocess, sys, time\n"
        "inst, app = sys.argv[1], sys.argv[2]\n"
        "time.sleep(1.5)                      # 等主程序真正退出\n"
        "subprocess.run([inst, '/SILENT', '/NORESTART', '/CLOSEAPPLICATIONS'],\n"
        "               creationflags=0x08000000)\n"
        "pyw = os.path.join(app, 'runtime', 'pythonw.exe')\n"
        "env = os.environ.copy()\n"
        "env['QT_PLUGIN_PATH'] = ''\n"
        "env['QT_QPA_PLATFORM_PLUGIN_PATH'] = ''\n"
        "env['QT_QPA_PLATFORM'] = 'windows'\n"
        "env['PATH'] = os.path.join(app, 'runtime') + ';' + env.get('PATH', '')\n"
        "subprocess.Popen([pyw, '-X', 'utf8', os.path.join(app, 'app.py')], cwd=app, env=env,\n"
        "                 creationflags=0x08000000, close_fds=True)\n"
    )
    with open(helper, "w", encoding="utf-8") as f:
        f.write(code)
    subprocess.Popen([_pythonw(), helper, os.path.abspath(installer), os.path.abspath(app_dir)],
                     **_win_flags())


# ------------------------------------------------------------------ Qt 线程封装
try:
    from PySide6.QtCore import QThread, Signal
except Exception:                                      # 命令行自检时没有 Qt 也能用
    QThread = None
    Signal = None

CheckThread = None
DownloadThread = None

if QThread is not None:

    class _CheckThreadImpl(QThread):
        """后台检查更新，不阻塞界面。done 传 Release 或 None，failed 传中文原因。"""
        done = Signal(object)
        failed = Signal(str)

        def __init__(self, current, parent=None):
            super().__init__(parent)
            self.current = current

        def run(self):
            try:
                self.done.emit(fetch_release(self.current))
            except Exception as e:
                self.failed.emit(str(e))

    class _DownloadThreadImpl(QThread):
        """后台下载，tick 传 (已下载, 总大小, 速度B/s)。"""
        tick = Signal(int, int, float)
        done = Signal(str)
        failed = Signal(str)

        def __init__(self, asset, dst, parent=None):
            super().__init__(parent)
            self.asset = asset
            self.dst = dst
            self._cancel = False

        def cancel(self):
            self._cancel = True

        def run(self):
            try:
                download(self.asset, self.dst,
                         progress=lambda g, t, s: self.tick.emit(g, t, s),
                         cancelled=lambda: self._cancel)
                self.done.emit(self.dst)
            except Exception as e:
                self.failed.emit(str(e))

    CheckThread = _CheckThreadImpl
    DownloadThread = _DownloadThreadImpl


# ------------------------------------------------------------------ 命令行自检
def _selftest():
    import version
    print("当前版本      : %s" % version.__version__)
    print("安装目录      : %s" % APP_DIR)
    print("更新源        : %s" % (sources() or "未配置"))
    if not sources():
        print("结果          : 未配置更新源，不联网检查（这是正常的初始状态）")
        return 0
    try:
        rel = fetch_release(version.__version__)
    except Exception as e:
        print("结果          : 检查失败 -> %s" % e)
        return 1
    if rel is None:
        print("结果          : 已是最新")
        return 0
    ch, asset = plan(rel)
    print("发现新版本    : %s（%s）" % (rel.version, ch))
    print("待下载        : %s  %s" % (asset.name, asset.url))
    print("说明          : %s" % (rel.notes or "（无）").split("\n")[0])
    return 0


if __name__ == "__main__":
    sys.exit(_selftest())
