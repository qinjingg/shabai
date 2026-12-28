# -*- coding: utf-8 -*-
"""拾白 发码助手：双击 发码.bat 就能用，不需要懂命令行。

1 发新码：粘贴客户机器码 → 填天数 → 出 SB1 码
2 校验码：粘贴一张 SB1 码，看它有没有效、到期日、绑哪台机器
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'Shibai'))
import lic  # noqa: E402


def ask(msg, default=''):
    v = input(msg).strip()
    return v if v else default


def main():
    print('=' * 52)
    print('            拾白  发码助手')
    print('=' * 52)
    print('  1  发一张新激活码')
    print('  2  校验一张激活码')
    print('  直接回车 = 1')
    mode = ask('请选择: ', '1')

    if mode == '2':
        code = ask('粘贴激活码（SB1 开头整行）: ')
        if not code:
            print('没输入内容。')
        else:
            ok, p, why = lic.check(code)
            if ok:
                print()
                print('可用  客户: %s   到期: %s   绑定机器: %s'
                      % (p.get('id'), p.get('exp'), p.get('mc')))
            else:
                print()
                print('不可用：' + str(why))
    else:
        mc = ask('1) 粘贴客户机器码（形如 5418-54E4-8F44-CDE5）: ')
        if not mc:
            print('机器码不能空。客户在激活窗口点“复制机器码”发给你。')
            return 1
        note = ask('2) 客户备注，会显示在软件侧栏（可留空）: ')
        days = ask('3) 有效天数，直接回车 = 90: ', '90')
        try:
            n = int(days)
        except ValueError:
            print('天数要填数字，收到的是 %r' % days)
            return 1
        exp = (date.today() + timedelta(days=n)).isoformat()
        cid = ask('4) 订单标识，吊销时用它（可留空）: ', note or '客户')
        code = lic.issue(cid, mc, exp, note)
        print()
        print('-' * 52)
        print(code)
        print('-' * 52)
        print('客户: %s    到期: %s    绑定机器: %s' % (cid, exp, mc))
        if not lic.CHECK_URL:
            print('提醒: lic.py 里 CHECK_URL 还是空的，这张码只能靠到期日失效，')
            print('      不能远程吊销。填了域名重新打包之后才会有联网吊销。')
        print()
        print('把上面 SB1 开头那一整行发给客户，粘进激活窗口即可。')
    print()
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print()
