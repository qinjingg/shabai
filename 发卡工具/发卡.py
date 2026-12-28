# -*- coding: utf-8 -*-
"""拾白 发卡工具（自己留着用，不要发给客户）。

用法：
  生成：python 发卡.py --id 客户A --mc A1B2-C3D4-E5F6-7788 --days 90 --note 张三
  不限机器：--mc *
  指定到期日：--exp 2027-03-31
  校验一张码：python 发卡.py --verify "SB1.xxxx.yyyy"
"""
import argparse, sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'Shibai'))
import lic


def main():
    ap = argparse.ArgumentParser(description='拾白激活码生成 / 校验')
    ap.add_argument('--id', help='客户或订单标识，吊销时用它')
    ap.add_argument('--mc', help='客户机器码，如 A1B2-C3D4-E5F6-7788；* 表示不限机器')
    ap.add_argument('--days', type=int, help='有效天数，从今天算')
    ap.add_argument('--exp', help='直接指定到期日 YYYY-MM-DD')
    ap.add_argument('--note', help='备注，会显示在软件侧栏')
    ap.add_argument('--verify', help='只校验一张激活码，不生成新码')
    a = ap.parse_args()

    if a.verify:
        ok, p, why = lic.check(a.verify)
        if ok:
            print('可用：客户 %s，到期 %s，绑定 %s' % (p.get('id'), p.get('exp'), p.get('mc')))
        else:
            print('不可用：' + why)
        return 0 if ok else 1

    if not a.id or not a.mc:
        ap.error('生成激活码需要 --id 和 --mc')
    if a.exp:
        exp = a.exp
    elif a.days:
        exp = (date.today() + timedelta(days=a.days)).isoformat()
    else:
        ap.error('--days 或 --exp 至少给一个')

    code = lic.issue(a.id, a.mc, exp, a.note or '')
    bar = '-' * 60
    print(bar)
    print(code)
    print(bar)
    print('客户：%s    到期：%s    绑定机器：%s' % (a.id, exp, a.mc))
    if not lic.CHECK_URL:
        print('提示：lic.py 里 CHECK_URL 仍为空，这张码只能靠到期日失效，无法远程吊销。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
