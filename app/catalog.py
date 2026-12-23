"""GetFoss 目录抓取与缓存。

GetFoss（getfoss.space）把 GitHub 上带发布安装包的开源项目整理成目录。
它本身只提供元数据，安装包仍来自各项目自己的 GitHub Release ——
这正是「雲更新」的做法：不囤包，按需取。

页面是 Next.js，数据以 RSC payload（self.__next_f.push）内嵌在 HTML 里，
没有公开 API，所以这里做一次 payload 提取 + JSON 反序列化。
"""
import json
import os
import re
import ssl
import time
import urllib.request

from . import config

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
HDR = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) YunUpdate/1.0'}

_PUSH = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', re.S)


def _get(url, timeout=40, raw=False):
    req = urllib.request.Request(url, headers=HDR)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        data = r.read()
    return data if raw else data.decode('utf-8', 'ignore')


def _extract_apps(html):
    """从 RSC payload 里取出 apps 数组。"""
    blob = []
    for seg in _PUSH.findall(html):
        try:
            blob.append(json.loads(seg))
        except Exception:
            continue
    text = ''.join(blob)
    if not text:
        return []

    # 优先按完整 JSON 对象解析，失败再退回数组解析
    for anchor in ('"apps":[{', '"apps":['):
        i = text.find(anchor)
        if i >= 0:
            start = text.find('[', i)
            break
    else:
        return []

    dec = json.JSONDecoder()
    try:
        arr, _ = dec.raw_decode(text[start:])
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def _normalize(app):
    """统一成雲更新自己的结构，去掉页面专用字段。"""
    dl = (app.get('downloads') or {}).get('windows') or {}
    return {
        'id': app.get('fullName') or '',
        'owner': app.get('owner') or '',
        'name': app.get('name') or '',
        'fullName': app.get('fullName') or '',
        'title': app.get('name') or '',
        'description': app.get('description') or '',
        'stars': app.get('stars') or 0,
        'forks': app.get('forks') or 0,
        'license': app.get('license') or '',
        'topics': app.get('topics') or [],
        'language': app.get('language') or '',
        'homepage': app.get('homepage') or '',
        'repo': app.get('url') or '',
        'pushedAt': app.get('pushedAt') or '',
        'version': (app.get('version') or '').lstrip('vV'),
        'icon': app.get('avatar') or '',
        'download': {
            'url': dl.get('url') or '',
            'name': dl.get('name') or '',
            'size': dl.get('size') or 0,
            'file': dl.get('file') or '',
        },
    }


def fetch_catalog():
    """在线抓取完整目录。"""
    html = _get(config.CATALOG_URL)
    apps = _extract_apps(html)
    items = [_normalize(a) for a in apps if a.get('fullName')]
    items.sort(key=lambda x: -x['stars'])
    return items


def _read_cache():
    try:
        with open(config.CACHE_FILE, encoding='utf-8') as f:
            d = json.load(f)
        return d
    except Exception:
        return None


def _write_cache(items):
    try:
        with open(config.CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump({'at': time.time(), 'items': items}, f, ensure_ascii=False)
    except Exception as e:
        print('[catalog] 缓存写入失败', e)


def load_catalog(force=False):
    """读目录：缓存优先，过期或强制刷新时在线抓取，失败退回旧缓存。"""
    d = _read_cache()
    fresh = d and (time.time() - d.get('at', 0) < config.CATALOG_TTL)
    if fresh and not force:
        return d['items'], d.get('at', 0)

    try:
        items = fetch_catalog()
        if items:
            _write_cache(items)
            return items, time.time()
    except Exception as e:
        print('[catalog] 抓取失败', type(e).__name__, e)

    if d:
        return d['items'], d.get('at', 0)
    return [], 0


if __name__ == '__main__':
    items, at = load_catalog(force=True)
    print('条目数', len(items))
    if items:
        print(json.dumps(items[0], ensure_ascii=False, indent=2)[:800])