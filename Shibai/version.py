# -*- coding: utf-8 -*-
"""拾白的版本号 —— 整个项目唯一的版本来源。

规矩：只改这一个文件（建议跑 tools\\bump.py 改，它会同步 安装包\\版本.inc 和使用说明）。
跟着读这里的地方：界面标题/侧栏版本号、updater 的比对基准、安装包的 AppVersion。

版本号用语义化三段：MAJOR.MINOR.PATCH
  加功能 -> 升 MINOR（1.5.0 -> 1.6.0）
  只修 bug -> 升 PATCH（1.5.0 -> 1.5.1）
  界面/数据结构不兼容大改 -> 升 MAJOR
"""

__version__ = "1.5.1"

APP_NAME = "拾白"
APP_TITLE = "拾白  ·  电商批量抠图"

# ---------------------------------------------------------------- 更新源
# 二选一即可；两个都填时先试 GITHUB_REPO，失败再试 UPDATE_JSON_URL。
# 都留空 = 不检查更新（"检查更新"按钮会提示未配置更新源）。
GITHUB_REPO = "qinjingg/shabai"      # 例："yourname/shibai"（注意不要带 https://github.com/）

# 自建静态源（国内更快、无 API 频率限制、仓库可保持私有），JSON 格式见 updater.py 顶部注释
UPDATE_JSON_URL = ""      # 例："https://shibai.oss-cn-hangzhou.aliyuncs.com/latest.json"


def version_tuple(v=None):
    """'1.5.10' -> (1, 5, 10)，用于比较大小（字符串比大小会踩 1.10 < 1.9 的坑）。"""
    parts = []
    for x in str(v or __version__).strip().lstrip("v").split("."):
        digits = "".join(ch for ch in x if ch.isdigit())
        if digits:
            parts.append(int(digits))
    return tuple(parts) or (0,)


def is_newer(remote, current=None):
    """remote 是否比 current 新。"""
    a, b = version_tuple(remote), version_tuple(current or __version__)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def short(version=None):
    """1.5.0 -> 1.5（文案里爱用的两位写法）。"""
    t = version_tuple(version)
    return ".".join(str(x) for x in t[:2]) if t else ""
