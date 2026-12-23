"""直接驱动 winget（Windows 包管理器）。

v2.0 起不再依赖 UniGetUI：winget 是微软官方组件，Windows 10 1809+ / 11 自带，
装完本软件就能管常规应用的安装与升级，不用再装第二个工具。

麻烦之处：winget 只输出人看的表格，没有 JSON（`--output` 不存在），
所以这里靠「ID 形态 + 从右往左」来解析，能兼容这几种真实情况：

    名称                  ID                  版本       可用
    -------------------------------------------------------
    CAD快速看图v6.5.4.106 Glodon.CADReader.CN Unknown    6.5.4.106   ← 中文名溢出列宽
    Python Launcher       Python.Launcher     < 3.14.7   3.15.3      ← 版本带 '< ' 前缀
    夸克                  Alibaba.Quark       7.6.5.1100 7.7.0.1113  ← 常规

ID 判据：ASCII、不含空格、形如 Publisher.Package。
winget 的包 ID 规范就要求带点，所以「从右往左第一个符合条件的 token」
基本就是 ID；名称里的中文和空格不会误伤。
"""

from __future__ import annotations

import os
import re
import subprocess

WINGET = 'winget.exe'

# Publisher.Package —— ASCII，至少一个点，不含空格（Notepad++ 这类带 + 的 ID 也要认）
ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._+\-]*\.[A-Za-z0-9._+\-]+$')
# 版本号：数字开头，可能带 '< ' 前缀
VER_RE = re.compile(r'^<?\d')
# 汇总行：「3 升级可用。」/「3 upgrades available.」
SUMMARY_RE = re.compile(r'^\d+\s+\S*(升级|upgrade)', re.I)
# search 表最后那列「匹配」，形如 `Tag: 7zip`、`Moniker: nodejs`
MATCH_COL_RE = re.compile(r'\s+(?:Tag|Moniker|Command|标签):\s*.*$', re.I)
SEP_CHARS = set('-─')

_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

_CAP = {'ok': None, 'version': ''}


# ---------- 能力探测 ----------

def available():
    """winget 在不在（结果缓存，不用每次起进程）。"""
    if _CAP['ok'] is None:
        try:
            r = subprocess.run([WINGET, '--version'], capture_output=True,
                               timeout=25, creationflags=_NO_WINDOW)
            out = (r.stdout or b'').decode('utf-8', 'replace').strip()
            _CAP['ok'] = r.returncode == 0 and bool(out)
            _CAP['version'] = out
        except Exception:
            _CAP['ok'] = False
            _CAP['version'] = ''
    return _CAP['ok']


def version():
    available()
    return _CAP['version']


# ---------- 执行 ----------

def _run(args, timeout=1800):
    """跑一条 winget 命令，返回 (返回码, 合并后的文本)。"""
    try:
        r = subprocess.run([WINGET] + list(args), capture_output=True,
                           timeout=timeout, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return 1, '超时（%d 秒没有结束）' % timeout
    except FileNotFoundError:
        return 1, '系统里没有找到 winget'
    except Exception as e:
        return 1, '%s: %s' % (type(e).__name__, e)

    out = (r.stdout or b'').decode('utf-8', 'replace')
    err = (r.stderr or b'').decode('utf-8', 'replace')
    text = out + (('\n' + err) if err.strip() else '')
    return r.returncode, text.strip()


# ---------- 解析 ----------

def _is_id(tok):
    return bool(ID_RE.match(tok))


def _skip(s):
    """表头、分隔线、汇总行、空行。"""
    if not s:
        return True
    if set(s) <= SEP_CHARS:
        return True
    if SUMMARY_RE.match(s):
        return True
    low = s.lower()
    if ('名称' in s or 'name' in low) and 'id' in low:
        return True
    return False


def _lines(text):
    """winget 用 \\r 刷进度条，统一按换行切开并丢空行。"""
    return [ln.strip() for ln in text.replace('\r', '\n').split('\n')]


def parse_upgradable(text):
    """解析 `winget list --upgrade-available` 的表格。"""
    items = []
    for s in _lines(text):
        if _skip(s):
            continue
        toks = s.split()
        if len(toks) < 3:
            continue

        avail = toks[-1]
        i = len(toks) - 2

        # 当前版本（可能是 Unknown，也可能带 '< ' 前缀）
        cur = ''
        if i >= 0 and (VER_RE.match(toks[i]) or toks[i].lower() == 'unknown'):
            cur = toks[i]
            i -= 1
            if i >= 0 and toks[i] == '<':
                cur = '< ' + cur
                i -= 1

        # 从右往左找 ID
        idx = None
        for j in range(i, -1, -1):
            if _is_id(toks[j]):
                idx = j
                break
        if idx is None:
            continue

        items.append({
            'id': toks[idx],
            'name': ' '.join(toks[:idx]) or toks[idx],
            'current': '未知' if cur.lower() == 'unknown' else cur,
            'available': avail,
        })
    return items


def parse_search(text):
    """解析 `winget search` 的表格（名称 / ID / 版本 / 匹配）。

    比可升级表多一列「匹配」，形态是 `Tag: 7zip`、`Moniker: nodejs`，
    先把这一列整段切掉，剩下的「最右是版本、版本左边是 ID」才站得住。
    """
    items = []
    for s in _lines(text):
        if _skip(s):
            continue
        s = MATCH_COL_RE.sub('', s).strip()
        toks = s.split()
        if len(toks) < 2:
            continue

        # 最右边是版本（26.06 / 7.0.1935.0 / 26.02-v1.5.7-R2）
        i = len(toks) - 1
        ver = ''
        if i >= 0 and VER_RE.match(toks[i]):
            ver = toks[i]
            i -= 1

        # 版本左边第一个「含字母且形如 Publisher.Package」的才是 ID，
        # 纯数字的 26.06 不能当 ID。
        idx = None
        for j in range(i, -1, -1):
            if _is_id(toks[j]) and re.search(r'[A-Za-z]', toks[j]):
                idx = j
                break
        if idx is None:
            continue
        items.append({
            'id': toks[idx],
            'name': ' '.join(toks[:idx]) or toks[idx],
            'version': ver,
        })
    return items


# ---------- 对外操作 ----------

def list_upgradable(timeout=300):
    """返回 (返回码, 原始文本, 解析后的列表)。"""
    code, out = _run(['list', '--upgrade-available', '--include-unknown',
                      '--accept-source-agreements', '--disable-interactivity'],
                     timeout)
    return code, out, parse_upgradable(out)


def search(query, timeout=180):
    code, out = _run(['search', '--query', query,
                      '--accept-source-agreements', '--disable-interactivity'],
                     timeout)
    return code, out, parse_search(out)


def upgrade(pkg_id, timeout=3600):
    """升级一个已装的包。winget 自己按清单决定要不要提权。

    --include-unknown 是必须的：用 MSI/EXE 装的软件常常读不出已装版本，
    list 会把它列成「未知」。不加这个参数，upgrade 会直接拒绝，
    报「无法确定此包的版本号」。
    """
    return _run(['upgrade', '--id', pkg_id, '--exact', '--include-unknown',
                 '--silent', '--accept-package-agreements',
                 '--accept-source-agreements', '--disable-interactivity'], timeout)


def install(pkg_id, timeout=3600):
    return _run(['install', '--id', pkg_id, '--exact', '--silent',
                 '--accept-package-agreements', '--accept-source-agreements',
                 '--disable-interactivity'], timeout)


def uninstall(pkg_id, timeout=1800):
    return _run(['uninstall', '--id', pkg_id, '--exact', '--silent',
                 '--disable-interactivity'], timeout)


def failed_hint(code, out):
    """把常见失败原因翻成人话。"""
    low = (out or '').lower()
    if code == 0:
        return ''
    if 'no applicable' in low or '没有可用' in low or '未找到' in low:
        return '没有找到可升级的版本'
    if 'include-unknown' in low or '无法确定此包的版本号' in low:
        return '读不出已装版本号，winget 不敢动它；可以先 `winget list --upgrade-available --include-unknown` 确认包 ID 再装新版覆盖'
    if '0x8a150014' in low or 'package not found' in low:
        return '这个包在源里已经不存在了'
    if '0x8a150061' in low or 'installer failed' in low:
        return '安装程序执行失败，可能需要更高权限'
    if 'cancelled' in low or '已取消' in low:
        return '被取消（可能是 UAC 提示被拒绝了）'
    if 'path' in low and 'not' in low:
        return 'winget 不在 PATH 里'
    return ''