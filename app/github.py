"""GitHub Release 取数与版本比较。

两条取数路径：
1. REST API —— 一次拿到 tag / asset 大小 / sha256 digest，最省事；
   但匿名配额只有 60 次/小时，批量检查更新时很容易打满。
2. 网页解析 —— API 打满时自动切换，走 github.com 普通页面
   （/releases/latest 取 tag，/releases/expanded_assets 取文件名），
   不消耗任何 API 配额，代价是要额外 HEAD 一次拿准确大小。

两条路径都失败时才向上抛错，由调用方退回旧缓存。
"""
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
HDR = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) YunUpdate/1.0'}
API_HDR = dict(HDR, Accept='application/vnd.github+json')

TOKEN = os.environ.get('GITHUB_TOKEN', '').strip()
if TOKEN:
    API_HDR['Authorization'] = 'Bearer ' + TOKEN

_MEM = {}          # repo -> (at, release)
MEM_TTL = 600      # 10 分钟内同一仓库不重复请求

# 明确不是"装到系统里"的资产，一律跳过
BAD_EXT = ('.sig', '.sha256', '.sha512', '.asc', '.pdb', '.blockmap',
           '.zip', '.7z', '.tar.gz', '.tgz', '.rar', '.msix', '.msixbundle',
           '.appx', '.dmg', '.pkg', '.deb', '.rpm', '.appimage', '.apk',
           '.json', '.txt', '.yml', '.yaml', '.nupkg')


def _open(url, headers=None, timeout=None, method=None):
    req = urllib.request.Request(url, headers=headers or HDR, method=method)
    return urllib.request.urlopen(req, timeout=timeout or config.API_TIMEOUT,
                                  context=CTX)


def _api(path):
    with _open('https://api.github.com' + path, API_HDR) as r:
        return json.load(r)


def _from_api(repo):
    rel = _api(f'/repos/{repo}/releases/latest')
    assets = []
    for a in rel.get('assets') or []:
        assets.append({
            'name': a['name'],
            'size': a.get('size') or 0,
            'digest': (a.get('digest') or '').replace('sha256:', ''),
            'url': a.get('browser_download_url') or '',
            'downloads': a.get('download_count') or 0,
        })
    return {
        'repo': repo,
        'tag': rel.get('tag_name') or '',
        'name': rel.get('name') or '',
        'published': rel.get('published_at') or '',
        'prerelease': bool(rel.get('prerelease')),
        'body': (rel.get('body') or '')[:4000],
        'html_url': rel.get('html_url') or '',
        'assets': assets,
        'via': 'api',
    }


def _content_length(url):
    for u in (config.GH_PROXY + url, url):
        try:
            with _open(u, HDR, method='HEAD', timeout=20) as r:
                cl = r.headers.get('Content-Length')
                if cl:
                    return int(cl)
        except Exception:
            continue
    return 0


def _from_html(repo):
    with _open(f'https://github.com/{repo}/releases/latest') as r:
        final = r.geturl()
    tag = urllib.parse.unquote(final.rstrip('/').rsplit('/', 1)[-1])

    url = f'https://github.com/{repo}/releases/expanded_assets/{tag}'
    with _open(url) as r:
        html = r.read().decode('utf-8', 'ignore')

    assets = []
    for blk in re.split(r'<li\b', html):
        m = re.search(r'href="(/[^"]+/releases/download/[^"]+)"', blk)
        if not m:
            continue
        href = m.group(1)
        name = urllib.parse.unquote(href.rsplit('/', 1)[-1])
        size = 0
        ms = re.search(r'>\s*([\d.]+)\s*(B|KB|MB|GB)\s*<', blk)
        if ms:
            size = int(float(ms.group(1)) *
                       {'B': 1, 'KB': 1024,
                        'MB': 1048576, 'GB': 1073741824}[ms.group(2)])
        assets.append({
            'name': name,
            'size': size,
            'digest': '',
            'url': 'https://github.com' + href,
            'downloads': 0,
        })

    for a in assets:
        if not a['size']:
            a['size'] = _content_length(a['url'])

    return {
        'repo': repo,
        'tag': tag,
        'name': tag,
        'published': '',
        'prerelease': False,
        'body': '',
        'html_url': f'https://github.com/{repo}/releases/tag/{tag}',
        'assets': assets,
        'via': 'html',
    }


def latest_release(repo, force=False):
    """取最新 Release。内存缓存 10 分钟。"""
    now = time.time()
    hit = _MEM.get(repo)
    if hit and not force and now - hit[0] < MEM_TTL:
        return hit[1]

    try:
        rel = _from_api(repo)
    except Exception as e:
        if isinstance(e, urllib.error.HTTPError) and e.code == 404:
            raise
        rel = _from_html(repo)

    _MEM[repo] = (now, rel)
    return rel


# ---------- 安装包挑选 ----------

_ARCH_ARM = re.compile(r'(arm64|aarch64|armv[78])', re.I)
_ARCH_32 = re.compile(r'(x86(?!_64)|i[3-6]86|win32|ia32)', re.I)
_ARCH_64 = re.compile(r'(x64|x86_64|amd64|win64|64bit|64-bit)', re.I)


def rank_asset(name):
    """给 asset 打安装优先级分：越高越应该默认推荐。"""
    low = name.lower()
    if low.endswith(BAD_EXT) or 'portable' in low or 'green' in low:
        return -100
    score = 0
    if low.endswith('.msi'):
        score += 30
    elif low.endswith('.exe'):
        score += 35
    elif low.endswith('.msix'):
        score += 10
    else:
        return -100

    if _ARCH_ARM.search(low):
        score -= 40
    if _ARCH_64.search(low):
        score += 20
    elif _ARCH_32.search(low):
        score -= 10

    if re.search(r'(setup|installer|install|winsetup)', low):
        score += 15
    if 'debug' in low or 'symbol' in low or 'test' in low:
        score -= 30
    # 内置运行时的特殊变体体积翻好几倍，不是常规选择
    if 'fixed_webview2' in low or 'offline' in low or 'full' == low.rsplit('.', 1)[0][-4:]:
        score -= 20
    return score


def pick_asset(assets):
    """返回 (最佳资产, 所有候选按分数排序)。没有可装的返回 (None, [])。"""
    scored = [(rank_asset(a['name']), a) for a in assets or []]
    ok = [(s, a) for s, a in scored if s > 0]
    # 同分时优先体积小的：通常是标准安装包，不带额外运行时
    ok.sort(key=lambda x: (-x[0], x[1].get('size', 0)))
    if not ok:
        return None, []
    return ok[0][1], [a for _, a in ok]


# ---------- 版本比较 ----------

def ver_tuple(v):
    """把版本串转成可比较元组，忽略前缀 v、预发布后缀和多余段落。"""
    if not v:
        return (0,)
    s = str(v).strip().lstrip('vV')
    s = re.split(r'[-+ ]', s)[0]          # 去掉 -beta / +build
    nums = re.findall(r'\d+', s)
    if not nums:
        return (0,)
    return tuple(int(x) for x in nums[:4])


def is_newer(latest, current):
    a, b = ver_tuple(latest), ver_tuple(current)
    n = max(len(a), len(b))
    a = a + (0,) * (n - len(a))
    b = b + (0,) * (n - len(b))
    return a > b