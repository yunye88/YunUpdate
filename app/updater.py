"""执行层：下载、安装、卸载。

两条执行通道：
- 开源项目（GetFoss 目录）→ 自己下载 Release 安装包再静默安装；
- 常规应用（winget 管的包）→ 见 app/winget.py，直接调 winget，不再经 UniGetUI；
- 卸载 → 直接跑注册表里的卸载命令，不依赖任何第三方。

静默参数不硬编码猜：读安装包文件头认 Inno / NSIS / Squirrel，
按类型套对应的静默参数。
"""
import hashlib
import json
import os
import re
import subprocess
import urllib.request

from . import config, github

DL_DIR = os.path.join(config.DATA, 'downloads')
PROBE_CACHE = os.path.join(config.DATA, 'probe_cache.json')

# 各安装器的静默参数
SILENT_ARGS = {
    'inno': ['/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-'],
    'nsis': ['/S'],
    'msi': ['/qn', '/norestart'],
    'squirrel': ['--silent'],
}


# ---------- 工具 ----------

def sha256_file(path, chunk=1048576):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def human_size(n):
    n = float(n or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.1f} {unit}'
        n /= 1024


# ---------- 下载 ----------

def _stream(url, dest, on_progress=None, expect=0, timeout=180):
    req = urllib.request.Request(url, headers=github.HDR)
    with urllib.request.urlopen(req, timeout=timeout,
                                context=github.CTX) as r:
        total = int(r.headers.get('Content-Length') or 0) or expect
        done = 0
        with open(dest, 'wb') as f:
            while True:
                b = r.read(262144)
                if not b:
                    break
                f.write(b)
                done += len(b)
                if on_progress:
                    on_progress(done, total)
    return done


def download(asset, on_progress=None):
    """下载安装包到 data/downloads，已存在且校验通过则直接复用。"""
    os.makedirs(DL_DIR, exist_ok=True)
    dest = os.path.join(DL_DIR, asset['name'])

    if os.path.exists(dest):
        size_ok = not asset.get('size') or os.path.getsize(dest) == asset['size']
        if size_ok:
            if not asset.get('digest') or sha256_file(dest) == asset['digest']:
                if on_progress:
                    on_progress(os.path.getsize(dest), os.path.getsize(dest))
                return dest

    # 先走镜像（国内直连 GitHub 下载大概率超时），失败再试官方地址
    urls = [config.GH_PROXY + asset['url'], asset['url']]
    err = None
    for u in urls:
        try:
            _stream(u, dest, on_progress, asset.get('size') or 0)
            break
        except Exception as e:
            err = e
            continue
    else:
        raise RuntimeError(f'下载失败：{err}')

    if asset.get('digest'):
        got = sha256_file(dest)
        if got != asset['digest']:
            os.remove(dest)
            raise RuntimeError(f'sha256 校验失败（期望 {asset["digest"][:12]}，实际 {got[:12]}）')
    return dest


# ---------- 安装器类型探测 ----------

def _load_probe_cache():
    try:
        with open(PROBE_CACHE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def _save_probe_cache(d):
    try:
        with open(PROBE_CACHE, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _probe_by_header(path):
    """按文件头特征粗判安装器类型。"""
    low = path.lower()
    if low.endswith('.msi'):
        return 'msi'
    try:
        with open(path, 'rb') as f:
            head = f.read(2 * 1024 * 1024)
    except Exception:
        return 'nsis'
    if b'Inno Setup' in head or b'InnoSetup' in head:
        return 'inno'
    if b'Nullsoft' in head or b'NSIS' in head:
        return 'nsis'
    if b'Squirrel' in head:
        return 'squirrel'
    return 'nsis'


def detect_installer(path):
    """返回 {'kind','install_args'}，带磁盘缓存。

    v2.0 起不再借 UniGetUI 的 pkg-index 来判别安装器：
    直接读文件头认 Inno / NSIS / Squirrel，对绝大多数开源软件够用，
    也省掉一个外部依赖。
    """
    cache = _load_probe_cache()
    key = os.path.basename(path).lower()
    if key in cache:
        return cache[key]

    kind = _probe_by_header(path)
    result = {'kind': kind,
              'install_args': ' '.join(SILENT_ARGS.get(kind, ['/S']))}

    cache[key] = result
    _save_probe_cache(cache)
    return result


# ---------- 安装 / 卸载 ----------

def install_package(path, silent=True, wait=False, on_event=None):
    """运行安装包。silent=True 时带静默参数。"""
    if not os.path.exists(path):
        raise RuntimeError('安装包不存在：' + path)

    info = detect_installer(path)
    kind = info.get('kind') or ''
    args_str = info.get('install_args') or ' '.join(SILENT_ARGS.get(kind, ['/S']))

    cmd = [path]
    if silent:
        if path.lower().endswith('.msi'):
            cmd = ['msiexec', '/i', path]
        cmd += [a for a in args_str.split() if a]

    if on_event:
        on_event(f'执行：{os.path.basename(path)} {" ".join(cmd[1:])}')

    p = subprocess.Popen(cmd, cwd=os.path.dirname(path) or None)
    if wait:
        p.wait()
        return p.returncode
    return p.pid


def uninstall(inst, silent=True, wait=False):
    """按注册表里的卸载命令卸载。"""
    cmd = ''
    if silent:
        cmd = inst.get('quiet_uninstall') or ''
    if not cmd:
        cmd = inst.get('uninstall') or ''
    if not cmd:
        raise RuntimeError('这条记录没有卸载命令')

    if 'msiexec' in cmd.lower() and silent and '/qn' not in cmd.lower():
        cmd = cmd + ' /qn /norestart'
    elif silent and re.search(r'unins\d*\.exe', cmd, re.I) and '/S' not in cmd:
        cmd = cmd + ' /S'

    p = subprocess.Popen(cmd, shell=True)
    if wait:
        p.wait()
        return p.returncode
    return p.pid
