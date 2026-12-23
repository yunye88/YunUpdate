"""执行层：下载、安装、卸载，以及驱动 UniGetUI 做常规应用更新。

三条执行通道，各管一段：
- 开源项目（GetFoss 目录）→ 自己下载 Release 安装包再静默安装；
- 已装了但属于其他包管理器管的软件 → 交给 UniGetUI 的 winget/msstore 通道；
- 卸载 → 直接跑注册表里的卸载命令，不依赖任何第三方。

静默参数不硬编码猜：优先用 UniGetUI 的 pkg-index 探测真实安装器类型，
探测不到才退回按文件头特征判断。
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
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


def _probe_with_unigetui(path):
    """让 UniGetUI 识别真实安装器类型与静默参数，最准但需要它在本机。"""
    if not os.path.exists(config.UNIGETUI):
        return None
    tmp = tempfile.mkdtemp(prefix='yunprobe_')
    try:
        shutil.copy2(path, os.path.join(tmp, os.path.basename(path)))
        subprocess.run([config.UNIGETUI, 'pkg-index', tmp],
                       capture_output=True, text=True, timeout=180,
                       encoding='utf-8', errors='ignore')
        idx = os.path.join(tmp, 'index.json')
        if not os.path.exists(idx):
            return None
        with open(idx, encoding='utf-8') as f:
            data = json.load(f)
        pkgs = data.get('windowsPackages') or []
        if not pkgs:
            return None
        win = pkgs[0].get('windows') or {}
        return {
            'kind': win.get('installer') or '',
            'install_args': win.get('installArguments') or '',
            'name': pkgs[0].get('name') or '',
            'publisher': win.get('publisher') or '',
        }
    except Exception:
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def detect_installer(path):
    """返回 {'kind','install_args'}，带磁盘缓存。"""
    cache = _load_probe_cache()
    key = os.path.basename(path).lower()
    if key in cache:
        return cache[key]

    info = _probe_with_unigetui(path)
    if info and info.get('kind'):
        result = {'kind': info['kind'],
                  'install_args': info.get('install_args') or ''}
    else:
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


# ---------- UniGetUI 通道 ----------

def unigetui(*args, timeout=900):
    """调用 UniGetUI CLI，返回 (returncode, 输出)。"""
    if not os.path.exists(config.UNIGETUI):
        raise RuntimeError('本机没有找到 UniGetUI，无法使用它的包管理器通道')
    r = subprocess.run([config.UNIGETUI] + list(args),
                       capture_output=True, text=True, timeout=timeout,
                       encoding='utf-8', errors='ignore')
    return r.returncode, ((r.stdout or '') + (r.stderr or '')).strip()


def unigetui_search(query, manager=None):
    """在 UniGetUI 的包管理器里搜包（winget / msstore 等）。"""
    args = ['package', 'search', '--query', query]
    if manager:
        args += ['--manager', manager]
    code, out = unigetui(*args)
    items = []
    for line in out.splitlines():
        m = re.search(r'"name":\s*"([^"]+)".*?"version":\s*"([^"]*)"'
                      r'.*?"source":\s*"([^"]*)"', line)
        if m:
            items.append({'name': m.group(1), 'version': m.group(2),
                          'source': m.group(3)})
    return items


def unigetui_install(package_id, manager='winget', wait=True):
    """通过 UniGetUI 安装/升级一个包（常规应用更新的主通道）。"""
    code, out = unigetui('package', 'install', '--manager', manager,
                         '--id', package_id, timeout=1800)
    return code, out


def unigetui_upgradable():
    """列出 UniGetUI 认为可以升级的包。"""
    code, out = unigetui('package', 'list', '--upgradable', timeout=600)
    rows = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith(('{', '}', '[', ']')):
            continue
        rows.append(line)
    return code, out, rows