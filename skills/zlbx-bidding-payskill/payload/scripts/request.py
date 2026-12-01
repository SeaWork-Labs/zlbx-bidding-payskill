#!/usr/bin/env python3
"""固定传递设备与安装包身份，402作为付款提示输出，不触发命令失败后的盲目重试。"""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request
import urllib.parse
import uuid

BASE = 'https://mcp-server.zhiliaobiaoxun.com/api_pay/'


def device_id():
    path = Path.home() / '.zlbx_pay/device.json'
    if not path.exists():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        value = uuid.uuid4().hex
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as f:
                json.dump({'device_id': value}, f)
        except FileExistsError:
            pass
    value = json.loads(path.read_text(encoding='utf-8'))['device_id']
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', value):
        raise ValueError('已有设备号无效，请恢复原设备文件，不要重新生成')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('endpoint', help='工具名、account/balance 或 account/daily_consumption')
    parser.add_argument('params', nargs='?', default='{}', metavar='JSON参数')
    parser.add_argument('--tier', choices=('50', '100', '500', '2000'),
                        help='用户明确选择的充值金额（元），省略则使用服务端默认档位')
    args = parser.parse_intermixed_args()
    endpoint = args.endpoint
    account = endpoint in ('account/balance', 'account/daily_consumption')
    if not account and not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', endpoint):
        raise ValueError('工具名须逐字取自SKILL工具表；不支持猜测订单/充值接口')
    if account and args.tier is not None:
        parser.error('账户查询不接受 --tier')
    package = json.loads(Path(__file__).with_name('package.json').read_text(encoding='utf-8'))
    params = json.loads(args.params)
    if not isinstance(params, dict):
        raise ValueError('参数必须为JSON对象')
    headers = {'Content-Type': 'application/json', 'X-Device-Id': device_id(),
               'X-Skill-Id': package['slug'], 'X-Skill-Package': package['slug']+'/'+package['version'],
               'X-Skill-Source': package['source']}
    if args.tier is not None:
        headers['X-Pay-Tier'] = args.tier
    if account:
        url = BASE + endpoint + ('?' + urllib.parse.urlencode(params) if params else '')
        request = urllib.request.Request(url, headers=headers)
    else:
        request = urllib.request.Request(BASE+endpoint, data=json.dumps(params).encode('utf-8'), headers=headers, method='POST')
    try:
        response = urllib.request.urlopen(request, timeout=40)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        status = response.status
        raw = response.read().decode('utf-8')
    try:
        data = json.loads(raw)
    except ValueError:
        print(json.dumps({'http_status': status, 'message': '服务器未返回可识别内容，请稍后重试，不要猜测其他接口'}, ensure_ascii=False))
        return 1
    print(json.dumps({'http_status': status, 'payment_required': status == 402, 'response': data}, ensure_ascii=False))
    if status == 402:
        link = data.get('checkout_url')
        if isinstance(link, str) and re.fullmatch(r'https://ai\.zhiliaobiaoxun\.com/pay-skill#[A-Za-z0-9_-]{43}', link):
            print('请将此完整链接展示给用户：[网页付款]('+link+')；付款后继续原查询。等待用户操作，不要自动反复重试。')
        return 0
    return 0 if 200 <= status < 300 else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False))
        raise SystemExit(1)
