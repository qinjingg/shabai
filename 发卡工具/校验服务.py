# -*- coding: utf-8 -*-
"""拾白 在线校验服务（示例）。放到你自己的服务器上跑，给 lic.py 的 CHECK_URL 用。

同目录放两个文本文件（用记事本改，改完立即生效，不用重启服务）：
  licenses.txt   已授权的客户，每行一个 id；写成  id,mc  则额外限定机器码。
                 文件不存在 = 不限制（只靠到期日）。
  revoked.txt    要停用的客户，每行一个 id。加一行，对方下次联网打开就停用。

启动：python 校验服务.py 8080
接口：GET /shibai/check?id=客户A&mc=A1B2C3D4E5F67788   ->   ok  /  deny
"""
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parent
LIC = ROOT / 'licenses.txt'
REV = ROOT / 'revoked.txt'


def lines(p):
    try:
        return [x.strip() for x in p.read_text('utf-8').splitlines() if x.strip() and not x.strip().startswith('#')]
    except Exception:
        return []


def decide(ident, mc):
    revoked = {x.split(',')[0].strip() for x in lines(REV)}
    if ident in revoked:
        return 'deny', '吊销名单命中'
    allowed = lines(LIC)
    if not allowed:
        return 'ok', '未启用白名单'
    for row in allowed:
        parts = [x.strip() for x in row.split(',')]
        if parts[0] != ident:
            continue
        if len(parts) > 1 and parts[1] and parts[1].upper() != mc.upper():
            return 'deny', '机器码不匹配'
        return 'ok', '白名单通过'
    return 'deny', '不在白名单'


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        ident = (q.get('id') or [''])[0]
        mc = (q.get('mc') or [''])[0]
        if not u.path.rstrip('/').endswith('/check'):
            return self.send(404, 'not found')
        state, reason = decide(ident, mc)
        print('%s  id=%s mc=%s -> %s (%s)' % (self.client_address[0], ident, mc, state, reason), flush=True)
        self.send(200, state)

    def send(self, code, text):
        body = text.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    print('拾白校验服务已启动：http://0.0.0.0:%d/shibai/check' % port)
    print('白名单：%s（%d 条）  吊销：%s（%d 条）' % (LIC, len(lines(LIC)), REV, len(lines(REV))))
    ThreadingHTTPServer(('0.0.0.0', port), H).serve_forever()
