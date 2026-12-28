# -*- coding: utf-8 -*-
"""拾白授权（激活码）公共模块，只依赖标准库。

激活码 =  SB1.<base64(payload)>.<hmac 前16位>   payload={id, mc, exp, n}
  id  : 客户/订单标识，远程吊销时用它
  mc  : 绑定的机器码；* 表示不限机器
  exp : 到期日 YYYY-MM-DD，过期即不可用
  n   : 备注（显示在软件里）

重要：本文件随软件一起发出去，SECRET 是可以被有技术的人读出来的。
它能把普通用户挡在门外、能远程停用授权，但挡不住会改 Python 源码的人。
真正要防破解只能上编译/授权服务器，那是另一套工程。
"""

import base64, hashlib, hmac, json, os
from datetime import date, datetime
from urllib.parse import quote
from urllib.request import urlopen

SECRET = bytes.fromhex('6f3a9c1e5b8d2470c4f1a6e93b7d5802af19c6e4b2d7093f8c5a1e6d4b30729c')

# 你的校验地址。留空 = 只做"到期 + 一机一码"，没有远程吊销。
# 例：'https://abc.你的域名.com/shibai/check'
# 也可以用环境变量 SHIBAI_CHECK_URL 覆盖（方便先测试再上线）。
CHECK_URL = os.environ.get('SHIBAI_CHECK_URL', '').strip()

# 联网校验不上时，最长允许脱机多少天（超过就要求联网）
GRACE_DAYS = 7
PREFIX = 'SB1'


def machine_code():
    """本机机器码（16 位十六进制，大写），换硬盘/重装系统一般会变。"""
    parts = []
    if os.name == 'nt':
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Cryptography')
            parts.append(str(winreg.QueryValueEx(k, 'MachineGuid')[0]))
            winreg.CloseKey(k)
        except Exception:
            pass
    parts.append(os.environ.get('COMPUTERNAME', ''))
    try:
        import uuid
        parts.append(str(uuid.getnode()))
    except Exception:
        pass
    return hashlib.sha256('|'.join(parts).encode('utf-8')).hexdigest()[:16].upper()


def machine_display(mc=None):
    mc = (mc or machine_code()).upper()
    return '-'.join(mc[i:i + 4] for i in range(0, len(mc), 4))


def _sig(body):
    return hmac.new(SECRET, body.encode('ascii'), hashlib.sha256).hexdigest()[:16]


def issue(ident, mc, exp, note=''):
    """发一张激活码。mc 传 '*' 表示不限机器。"""
    payload = {'id': str(ident), 'mc': (mc or '*').replace('-', '').replace(' ', '').upper(),
               'exp': str(exp), 'n': note}
    body = base64.urlsafe_b64encode(
        json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    ).decode('ascii').rstrip('=')
    return '%s.%s.%s' % (PREFIX, body, _sig(body))


def decode(code):
    """只校验签名，返回 payload；失败抛 ValueError（中文原因）。"""
    code = (code or '').strip().replace('\r', '').replace('\n', '').replace(' ', '')
    parts = code.split('.')
    if len(parts) != 3 or parts[0].upper() != PREFIX:
        raise ValueError('激活码格式不对，请把整串一次性完整复制')
    if _sig(parts[1]) != parts[2].lower():
        raise ValueError('激活码校验失败：可能没复制全，或者不是这套软件的码')
    raw = parts[1] + '=' * (-len(parts[1]) % 4)
    try:
        p = json.loads(base64.urlsafe_b64decode(raw.encode('ascii')).decode('utf-8'))
    except Exception:
        raise ValueError('激活码内容损坏，请重新复制')
    if not isinstance(p, dict) or 'exp' not in p or 'mc' not in p:
        raise ValueError('激活码内容损坏，请重新复制')
    return p


def check(code, mc=None):
    """本地校验 -> (是否可用, payload, 失败原因)"""
    mc = (mc or machine_code()).upper()
    try:
        p = decode(code)
    except ValueError as e:
        return False, None, str(e)
    if p['mc'] != '*' and p['mc'] != mc:
        return False, p, '这张激活码绑定的不是这台电脑\n\n本机机器码：%s\n请把这串发给提供方换码。' % machine_display(mc)
    try:
        exp = datetime.strptime(str(p['exp']), '%Y-%m-%d').date()
    except Exception:
        return False, p, '激活码里的到期日无效'
    if date.today() > exp:
        return False, p, '这张激活码已于 %s 到期，请联系提供方续期。' % exp
    return True, p, ''


def remote_state(payload, mc=None):
    """联网查吊销：返回 ok / deny / offline / skip"""
    if not CHECK_URL:
        return 'skip'
    mc = (mc or machine_code()).upper()
    url = '%s%sid=%s&mc=%s' % (CHECK_URL, '&' if '?' in CHECK_URL else '?',
                               quote(str(payload.get('id', ''))), mc)
    try:
        with urlopen(url, timeout=4) as r:
            text = r.read(200).decode('utf-8', 'replace').strip().lower()
    except Exception:
        return 'offline'
    return 'ok' if text.startswith('ok') else 'deny'


# ---------------------------------------------------------------- 未激活试用
TRIAL_DAYS = 7
CONF_DIR = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'Shibai')
TRIAL_FILE = os.path.join(CONF_DIR, 'trial.txt')
REG_PATH = r'Software\Shibai'


def _reg_read(name):
    if os.name != 'nt':
        return ''
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except Exception:
        return ''


def _reg_write(name, val):
    if os.name != 'nt':
        return
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, str(val))
    except Exception:
        pass


def _ok_day(s):
    try:
        datetime.strptime(s[:10], '%Y-%m-%d')
        return s[:10]
    except Exception:
        return ''


def trial_start():
    """首次运行日期。文件和注册表各存一份，取更早的那个，单删一处也重置不了。"""
    fv = ''
    try:
        with open(TRIAL_FILE, encoding='utf-8') as f:
            fv = _ok_day(f.read().strip())
    except Exception:
        pass
    rv = _ok_day(_reg_read('trial').strip())
    vals = [v for v in (fv, rv) if v]
    if vals:
        first = min(vals)
        if fv != first or rv != first:      # 有一处被删/被改，按更早的时间补齐两处
            _save_trial(first)
        return first
    first = date.today().isoformat()
    _save_trial(first)
    return first


def _save_trial(first):
    try:
        os.makedirs(CONF_DIR, exist_ok=True)
        with open(TRIAL_FILE, 'w', encoding='utf-8') as f:
            f.write(first)
    except Exception:
        pass
    _reg_write('trial', first)


def trial():
    """未激活试用状态 -> {'first','used','left','expired'}（共 TRIAL_DAYS 天）"""
    first = trial_start()
    try:
        used = (date.today() - datetime.strptime(first, '%Y-%m-%d').date()).days
    except Exception:
        used = 0
    used = max(0, used)
    left = TRIAL_DAYS - used
    return {'first': first, 'used': used, 'left': max(0, left), 'expired': left <= 0}

