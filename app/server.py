"""本地 HTTP API + 静态资源服务。

用标准库 http.server 而不是 Flask/FastAPI：整个后端除了 pywebview 之外
没有第三方依赖，打包体积能压到最小，也少一层运行时风险。

耗时操作（检查更新、下载、安装）一律丢到后台线程，前端轮询 /api/tasks
拿进度，避免请求卡死。
"""
import hashlib
import json
import mimetypes
import os
import threading
import time
import traceback
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import catalog as catalog_mod
from . import config, drivers, github, ignore, installed as installed_mod, updater, winget

TASKS = {}
_TASK_LOCK = threading.Lock()
_TASK_SEQ = [0]

_STATE = {'installed': None, 'matched': None, 'scanned_at': 0}


# ---------- 图标缓存 ----------
# 目录里的 icon 是 GitHub 头像直链，254 个应用逐个远程拉取既慢又每次重复。
# 这里做一层磁盘缓存代理：第一次下载后落到 data/icons，之后本地直出。

ICON_DIR = os.path.join(config.DATA, 'icons')
ICON_HOSTS = {
    'avatars.githubusercontent.com',
    'raw.githubusercontent.com',
    'user-images.githubusercontent.com',
    'objects.githubusercontent.com',
    'github.com',
}
_ICON_LOCKS = {}
_ICON_LOCKS_GUARD = threading.Lock()

_MAGIC = (
    (b'\x89PNG\r\n\x1a\n', '.png', 'image/png'),
    (b'\xff\xd8\xff', '.jpg', 'image/jpeg'),
    (b'GIF87a', '.gif', 'image/gif'),
    (b'GIF89a', '.gif', 'image/gif'),
    (b'\x00\x00\x01\x00', '.ico', 'image/x-icon'),
    (b'BM', '.bmp', 'image/bmp'),
)

_EXT_CTYPE = {
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.gif': 'image/gif',
    '.ico': 'image/x-icon',
    '.webp': 'image/webp',
    '.svg': 'image/svg+xml',
    '.img': 'application/octet-stream',
}


def _sniff(data):
    """按文件头判断类型，返回 (ext, ctype)。"""
    for magic, ext, ctype in _MAGIC:
        if data.startswith(magic):
            return ext, ctype
    head = data[:400].lstrip().lower()
    if head.startswith(b'<?xml') or head.startswith(b'<svg') or b'<svg' in head:
        return '.svg', 'image/svg+xml'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return '.webp', 'image/webp'
    return '.img', 'application/octet-stream'


def _icon_slot(src):
    return os.path.join(ICON_DIR, hashlib.sha1(src.encode('utf-8')).hexdigest())


def _icon_lock(src):
    with _ICON_LOCKS_GUARD:
        lk = _ICON_LOCKS.get(src)
        if lk is None:
            lk = _ICON_LOCKS[src] = threading.Lock()
        return lk


def _cached_icon(src):
    base = _icon_slot(src)
    for ext, ctype in _EXT_CTYPE.items():
        p = base + ext
        try:
            if os.path.isfile(p) and os.path.getsize(p) > 0:
                with open(p, 'rb') as f:
                    return f.read(), ctype
        except OSError:
            continue
    return None, None


def fetch_icon(src):
    """取图标：先读本地缓存，未命中再下载并落盘。返回 (bytes, ctype)。"""
    netloc = urllib.parse.urlparse(src)
    if netloc.scheme not in ('http', 'https') or (netloc.hostname or '') not in ICON_HOSTS:
        raise ValueError('icon host not allowed')

    data, ctype = _cached_icon(src)
    if data:
        return data, ctype

    with _icon_lock(src):
        data, ctype = _cached_icon(src)          # 等锁期间别人可能已下好
        if data:
            return data, ctype

        import requests
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                'AppleWebKit/537.36 Chrome/120.0 Safari/537.36'}
        blob = None
        # 实测：avatars.githubusercontent.com 直连 6.05s/张且有 2/8 失败，
        # 走 gh-proxy 只要 0.74s/张且 8/8 成功，所以优先代理、直连兜底。
        for target in (config.GH_PROXY + src, src):
            try:
                r = requests.get(target, timeout=8, headers=headers)
                if r.ok and r.content:
                    blob = r.content
                    break
            except Exception:
                continue
        if not blob:
            raise RuntimeError('icon download failed')

        ext, ctype = _sniff(blob)
        os.makedirs(ICON_DIR, exist_ok=True)
        tmp = _icon_slot(src) + ext + '.part'
        try:
            with open(tmp, 'wb') as f:
                f.write(blob)
            os.replace(tmp, _icon_slot(src) + ext)
        except OSError:
            pass
        return blob, ctype


# ---------- 任务队列 ----------

def new_task(kind, title, **extra):
    with _TASK_LOCK:
        _TASK_SEQ[0] += 1
        tid = f't{_TASK_SEQ[0]}'
        TASKS[tid] = {
            'id': tid, 'kind': kind, 'title': title,
            'status': 'running', 'progress': 0, 'total': 0,
            'message': '', 'result': None, 'error': None,
            'started': time.time(), 'finished': 0, **extra,
        }
        return tid


def task_update(tid, **kw):
    with _TASK_LOCK:
        if tid in TASKS:
            TASKS[tid].update(kw)


def task_log(tid, msg):
    with _TASK_LOCK:
        t = TASKS.get(tid)
        if t is not None:
            t['message'] = msg


def task_done(tid, result=None, error=None):
    with _TASK_LOCK:
        t = TASKS.get(tid)
        if t is not None:
            t['status'] = 'error' if error else 'done'
            t['error'] = error
            t['result'] = result
            t['progress'] = t.get('total') or t.get('progress')
            t['finished'] = time.time()


def run_async(kind, title, fn, **extra):
    """在后台线程跑 fn(tid)，自动收尾。"""
    tid = new_task(kind, title, **extra)

    def _worker():
        try:
            result = fn(tid)
            # 批量任务里部分或全部失败时，任务本身要标成失败，
            # 否则面板会显示绿色的「完成」，看着像成功了。
            err = None
            if isinstance(result, dict):
                if result.get('error'):
                    err = str(result['error'])
                elif result.get('fail'):
                    okn = result.get('ok') or 0
                    err = ('%d 项成功、%d 项失败' % (okn, result['fail'])
                           if okn else '%d 项全部失败' % result['fail'])
            task_done(tid, result=result, error=err)
        except Exception as e:
            traceback.print_exc()
            task_done(tid, error=f'{type(e).__name__}: {e}')

    threading.Thread(target=_worker, daemon=True).start()
    return tid


def prune_tasks(keep=60):
    with _TASK_LOCK:
        if len(TASKS) <= keep:
            return
        for tid in sorted(TASKS, key=lambda k: TASKS[k]['started'])[:-keep]:
            TASKS.pop(tid, None)


# ---------- 业务 ----------

def get_installed(force=False):
    """已安装列表 + 开源项目匹配结果，缓存 5 分钟。"""
    if (not force and _STATE['installed'] is not None
            and time.time() - _STATE['scanned_at'] < 300):
        return _STATE['installed'], _STATE['matched']

    items, _ = catalog_mod.load_catalog()
    inst = installed_mod.scan_installed()
    matched, unmatched = installed_mod.match_catalog(inst, items)

    _STATE['installed'] = {'matched': matched, 'unmatched': unmatched}
    _STATE['matched'] = matched
    _STATE['scanned_at'] = time.time()
    return _STATE['installed'], matched


def check_updates(tid, repos=None):
    """并发检查已装开源项目的最新版本。"""
    data, matched = get_installed()
    rows = matched if repos is None else [r for r in matched
                                          if r['catalog']['fullName'] in repos]
    task_update(tid, total=len(rows))
    out = []
    lock = threading.Lock()
    done = [0]

    def one(row):
        repo = row['catalog']['fullName']
        cur = row.get('version') or ''
        rec = {
            'installed': row['name'],
            'version': cur,
            'repo': repo,
            'title': row['catalog']['title'],
            'icon': row['catalog']['icon'],
            'description': row['catalog']['description'],
            'stars': row['catalog']['stars'],
            'license': row['catalog']['license'],
            'score': row['score'],
            'uninstall': row.get('uninstall') or '',
            'location': row.get('location') or '',
            'publisher': row.get('publisher') or '',
        }
        try:
            rel = github.latest_release(repo)
            best, cands = github.pick_asset(rel['assets'])
            rec.update({
                'latest': rel['tag'].lstrip('vV'),
                'latest_tag': rel['tag'],
                'published': rel['published'],
                'release_url': rel['html_url'],
                'asset': best,
                'assets': cands[:12],
                'update_available': bool(best) and github.is_newer(
                    rel['tag'], cur),
                'error': None if best else '该版本没有可安装的 .exe/.msi',
            })
        except Exception as e:
            rec.update({'latest': '', 'update_available': False,
                        'asset': None, 'assets': [],
                        'error': f'{type(e).__name__}: {e}'})
        with lock:
            out.append(rec)
            done[0] += 1
            task_update(tid, progress=done[0],
                        message=f'已检查 {done[0]}/{len(rows)}：{row["name"]}')

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(one, rows))

    out.sort(key=lambda r: (not r['update_available'], r['title'].lower()))
    return {'checked': len(out),
            'upgradable': sum(1 for r in out if r['update_available']),
            'items': out}


def do_download(tid, asset, title):
    def progress(done, total):
        task_update(tid, progress=done, total=total,
                    message=f'{title}  {updater.human_size(done)}'
                            f' / {updater.human_size(total)}')

    task_log(tid, f'开始下载 {asset["name"]}')
    path = updater.download(asset, progress)
    return {'path': path, 'name': os.path.basename(path),
            'size': os.path.getsize(path)}


def do_install(tid, asset, title, silent=True, existing=None):
    path = existing
    if not path:
        path = do_download(tid, asset, title)['path']
    task_log(tid, '正在识别安装器类型…')
    info = updater.detect_installer(path)
    task_update(tid, progress=1, total=1,
                message=f'{title} 安装器：{info.get("kind")} '
                        f'{"静默" if silent else "交互"}')
    pid = updater.install_package(path, silent=silent)
    return {'pid': pid, 'installer': info.get('kind'),
            'path': path, 'silent': silent}


def do_uninstall(tid, inst, silent=True):
    task_log(tid, f'执行卸载：{inst["name"]}')
    pid = updater.uninstall(inst, silent=silent)
    _STATE['installed'] = None
    return {'pid': pid, 'name': inst['name']}


# ---------- HTTP ----------

class Handler(BaseHTTPRequestHandler):
    server_version = 'YunUpdate/1.0'
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        if '/api/tasks' in (args[0] if args else ''):
            return
        print('%s - %s' % (self.address_string(), fmt % args))

    # --- 基础 ---

    def _send(self, code, body=b'', ctype='application/json; charset=utf-8',
              extra=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False,
                                    default=str).encode('utf-8'))

    def _err(self, msg, code=400):
        self._json({'ok': False, 'error': str(msg)}, code)

    def _body(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            n = 0
        if not n:
            return {}
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode('utf-8'))
        except Exception:
            return {}

    # --- 路由 ---

    def do_GET(self):
        try:
            self._route_get()
        except BrokenPipeError:
            pass
        except Exception as e:
            traceback.print_exc()
            self._err(f'{type(e).__name__}: {e}', 500)

    def do_POST(self):
        try:
            self._route_post()
        except BrokenPipeError:
            pass
        except Exception as e:
            traceback.print_exc()
            self._err(f'{type(e).__name__}: {e}', 500)

    def _route_get(self):
        p = urllib.parse.urlparse(self.path)
        path, qs = p.path, urllib.parse.parse_qs(p.query)

        if path.startswith('/api/'):
            return self._api_get(path, qs)

        # 静态资源
        rel = 'index.html' if path in ('/', '') else path.lstrip('/')
        if rel in ('showcase', 'showcase/'):
            rel = 'showcase.html'
        return self._static(rel)

    def _static(self, rel):
        rel = urllib.parse.unquote(rel)
        full = os.path.normpath(os.path.join(config.UI_DIR, rel))
        if not full.startswith(os.path.normpath(config.UI_DIR)):
            return self._send(403, b'forbidden', 'text/plain')
        if not os.path.isfile(full):
            return self._send(404, b'not found', 'text/plain')
        ctype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
        if ctype.startswith('text/') or ctype in ('application/javascript',
                                                  'application/json'):
            ctype += '; charset=utf-8'
        with open(full, 'rb') as f:
            self._send(200, f.read(), ctype)

    def _serve_icon(self, qs):
        src = (qs.get('src') or [''])[0]
        if not src:
            return self._send(400, b'no src', 'text/plain')
        try:
            data, ctype = fetch_icon(src)
        except Exception:
            return self._send(404, b'icon unavailable', 'text/plain')
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'public, max-age=604800')
        self.end_headers()
        self.wfile.write(data)

    def _api_get(self, path, qs):
        if path == '/api/icon':
            return self._serve_icon(qs)
        if path == '/api/self-update':
            force = (qs.get('force') or [''])[0] in ('1', 'true', 'yes')
            return self._json(self_update_info(force))
        if path == '/api/status':
            items, at = catalog_mod.load_catalog()
            data, matched = get_installed()
            return self._json({
                'ok': True,
                'app': config.APP_NAME,
                'version': config.VERSION,
                'catalog': {'count': len(items), 'updated': at},
                'installed': len(data['unmatched']) + len(matched),
                'open_source': len(matched),
                'winget': winget.available(),
                'winget_version': winget.version(),
            })

        if path == '/api/catalog':
            items, at = catalog_mod.load_catalog()
            q = (qs.get('q') or [''])[0].strip().lower()
            lic = (qs.get('license') or [''])[0].strip()
            lang = (qs.get('lang') or [''])[0].strip()
            limit = int((qs.get('limit') or ['200'])[0])
            rows = items
            if q:
                rows = [i for i in rows
                        if q in i['title'].lower()
                        or q in i['description'].lower()
                        or q in i['fullName'].lower()
                        or any(q in t for t in i['topics'])]
            if lic:
                rows = [i for i in rows if lic.lower() in i['license'].lower()]
            if lang:
                rows = [i for i in rows if lang.lower() == i['language'].lower()]
            return self._json({'ok': True, 'total': len(items),
                               'count': len(rows), 'updated': at,
                               'items': rows[:limit]})

        if path == '/api/installed':
            force = (qs.get('force') or [''])[0] == '1'
            data, matched = get_installed(force=force)
            return self._json({
                'ok': True,
                'open_source': matched,
                'others': data['unmatched'],
                'counts': {'open_source': len(matched),
                           'others': len(data['unmatched'])},
            })

        if path == '/api/updates':
            return self._json({'ok': True,
                               'task': run_async('check', '检查更新',
                                                 check_updates)})

        if path == '/api/tasks':
            prune_tasks()
            ids = (qs.get('ids') or [''])[0]
            with _TASK_LOCK:
                if ids:
                    want = set(ids.split(','))
                    rows = [TASKS[t] for t in TASKS if t in want]
                else:
                    rows = list(TASKS.values())
            rows.sort(key=lambda t: t['started'])
            return self._json({'ok': True, 'tasks': rows})

        if path == '/api/release':
            repo = (qs.get('repo') or [''])[0]
            if not repo:
                return self._err('缺少 repo')
            try:
                rel = github.latest_release(repo, force=True)
                best, cands = github.pick_asset(rel['assets'])
                return self._json({'ok': True, 'release': rel,
                                   'recommended': best, 'assets': cands})
            except Exception as e:
                return self._err(e, 502)

        return self._err('未知接口 ' + path, 404)

    def _route_post(self):
        p = urllib.parse.urlparse(self.path)
        path = p.path
        body = self._body()

        if path == '/api/catalog/refresh':
            def _refresh(tid):
                task_log(tid, '正在从 getfoss.space 抓取目录…')
                items, at = catalog_mod.load_catalog(force=True)
                return {'count': len(items), 'updated': at}
            return self._json({'ok': True,
                               'task': run_async('refresh', '刷新开源目录',
                                                 _refresh)})

        if path == '/api/scan':
            def _scan(tid):
                data, matched = get_installed(force=True)
                return {'open_source': len(matched),
                        'others': len(data['unmatched'])}
            return self._json({'ok': True,
                               'task': run_async('scan', '扫描已安装软件',
                                                 _scan)})

        if path == '/api/download':
            asset = body.get('asset') or {}
            if not asset.get('url'):
                return self._err('缺少 asset')
            title = body.get('title') or asset.get('name') or '安装包'
            return self._json({'ok': True,
                               'task': run_async(
                                   'download', f'下载 {title}',
                                   lambda tid: do_download(tid, asset, title))})

        if path == '/api/install':
            asset = body.get('asset') or {}
            title = body.get('title') or asset.get('name') or '软件'
            silent = bool(body.get('silent', True))
            existing = body.get('path')
            if not existing and not asset.get('url'):
                return self._err('缺少 asset 或 path')
            return self._json({'ok': True,
                               'task': run_async(
                                   'install', f'安装 {title}',
                                   lambda tid: do_install(tid, asset, title,
                                                          silent, existing))})

        if path == '/api/uninstall':
            inst = body.get('installed') or {}
            if not inst.get('name'):
                return self._err('缺少 installed')
            silent = bool(body.get('silent', True))
            return self._json({'ok': True,
                               'task': run_async(
                                   'uninstall', f'卸载 {inst["name"]}',
                                   lambda tid: do_uninstall(tid, inst, silent))})

        # 「一键检查更新」其实和 /api/updates 同一条路径
        if path == '/api/rebuild':
            return self._json({'ok': True,
                               'task': run_async('check', '检查全部更新',
                                                 check_updates)})

        # ---------- 常规应用：直接驱动 winget（v2.0 起不依赖 UniGetUI） ----------

        if path == '/api/winget/status':
            return self._json({'ok': True,
                               'available': winget.available(),
                               'version': winget.version()})

        if path == '/api/winget/cached':
            # 只读上一次扫描的落盘结果，进页面时先点亮列表，不触发新查询
            fp = os.path.join(config.DATA, 'winget-upgradable.json')
            try:
                with open(fp, 'r', encoding='utf-8') as f:
                    saved = json.load(f)
            except Exception:
                saved = {'items': [], 'checked': 0}
            shown, hidden = ignore.split('winget', saved.get('items') or [],
                                         lambda x: x.get('available'))
            return self._json({'ok': True, 'items': shown,
                               'checked': saved.get('checked') or 0,
                               'ignored': hidden})

        if path == '/api/winget/upgradable':
            def _up(tid):
                task_log(tid, '正在向 winget 查询可升级的包…')
                code, out, items = winget.list_upgradable()
                task_log(tid, '返回码 %s，识别出 %d 个可升级' % (code, len(items)))
                if code != 0 and not items:
                    task_log(tid, (out or '')[-1500:])
                if code == 0:
                    try:
                        fp = os.path.join(config.DATA, 'winget-upgradable.json')
                        os.makedirs(config.DATA, exist_ok=True)
                        with open(fp, 'w', encoding='utf-8') as f:
                            json.dump({'items': items, 'checked': int(time.time())},
                                      f, ensure_ascii=False)
                    except Exception:
                        pass
                shown, hidden = ignore.split('winget', items,
                                             lambda x: x.get('available'))
                if hidden:
                    task_log(tid, '按「忽略」设置隐藏了 %d 条' % hidden)
                return {'code': code, 'count': len(shown), 'items': shown,
                        'ignored': hidden}
            return self._json({'ok': True,
                               'task': run_async('wscan', '检查常规应用更新', _up)})

        if path == '/api/winget/search':
            q = (body.get('q') or '').strip()
            if not q:
                return self._err('缺少 q')
            code, out, items = winget.search(q)
            if code != 0 and not items:
                return self._err((out or '搜索失败')[-300:], 502)
            return self._json({'ok': True, 'items': items})

        if path == '/api/winget/upgrade':
            ids = body.get('ids')
            all_of_them = bool(body.get('all')) or ids is None

            def _ug(tid):
                todo = None if all_of_them else list(ids or [])
                if todo is None:
                    task_log(tid, '先取一遍可升级列表…')
                    _, _, rows = winget.list_upgradable()
                    todo = [r['id'] for r in rows]
                if not todo:
                    task_log(tid, '没有需要升级的包')
                    return {'ok': 0, 'fail': 0, 'items': []}

                good = bad = 0
                detail = []
                for n, pid in enumerate(todo, 1):
                    task_log(tid, '[%d/%d] 升级 %s' % (n, len(todo), pid))
                    code, out = winget.upgrade(pid)
                    hint = winget.failed_hint(code, out)
                    if code == 0 and not hint:
                        good += 1
                        task_log(tid, '    OK')
                        detail.append({'id': pid, 'ok': True})
                    else:
                        bad += 1
                        task_log(tid, '    失败：' + (hint or (out or '')[-400:]))
                        detail.append({'id': pid, 'ok': False, 'hint': hint})
                return {'ok': good, 'fail': bad, 'items': detail}

            title = ('升级全部常规应用' if all_of_them
                     else '升级 %d 个应用' % len(ids or []))
            return self._json({'ok': True,
                               'task': run_async('wdo', title, _ug)})

        if path == '/api/winget/install':
            pid = (body.get('id') or '').strip()
            if not pid:
                return self._err('缺少 id')

            def _inst(tid):
                task_log(tid, '开始安装 ' + pid)
                code, out = winget.install(pid)
                hint = winget.failed_hint(code, out)
                if code == 0 and not hint:
                    task_log(tid, '安装完成')
                    return {'code': 0, 'ok': True}
                task_log(tid, '失败：' + (hint or (out or '')[-800:]))
                return {'code': code, 'ok': False, 'hint': hint}
            return self._json({'ok': True,
                               'task': run_async('wdo', '安装 ' + pid, _inst)})

        if path == '/api/winget/uninstall':
            pid = (body.get('id') or '').strip()
            if not pid:
                return self._err('缺少 id')

            def _uni(tid):
                task_log(tid, '正在卸载 ' + pid)
                code, out = winget.uninstall(pid)
                hint = winget.failed_hint(code, out)
                good = code == 0 and not hint
                task_log(tid, '完成' if good else ('失败：' + (hint or (out or '')[-600:])))
                return {'code': code, 'ok': good, 'hint': hint}
            return self._json({'ok': True,
                               'task': run_async('wdo', '卸载 ' + pid, _uni)})

        # ---------- 驱动更新：走 Windows Update（需要管理员才能装） ----------

        if path == '/api/drivers':
            d = dict(drivers.cached(), ok=True)
            shown, hidden = ignore.split('drivers', d.get('items') or [],
                                         lambda x: x.get('title'))
            d['items'] = shown
            d['ignored'] = hidden
            return self._json(d)

        if path == '/api/drivers/check':
            force = bool(body.get('force', True))

            def _drv(tid):
                task_log(tid, '正在向 Windows 更新查询驱动（首次约 30 秒）…')
                data = drivers.check(force=force)
                if data.get('ok'):
                    task_log(tid, '找到 %d 个驱动更新' % len(data.get('items') or []))
                else:
                    task_log(tid, '查询失败：' + (data.get('error') or '未知原因'))
                shown, hidden = ignore.split('drivers', data.get('items') or [],
                                             lambda x: x.get('title'))
                if hidden:
                    task_log(tid, '按「忽略」设置隐藏了 %d 条' % hidden)
                data = dict(data)
                data['items'] = shown
                data['ignored'] = hidden
                return data
            return self._json({'ok': True,
                               'task': run_async('drvscan', '检查驱动更新', _drv)})

        # ---------- 忽略某个版本（本地记录，不联网） ----------

        if path == '/api/ignore':
            kind = (body.get('kind') or '').strip()
            key = (body.get('id') or '').strip()
            ver = (body.get('version') or '').strip()
            if kind not in ignore.KINDS or not key:
                return self._err('参数不对')
            ignore.add(kind, key, ver)
            return self._json({'ok': True})

        if path == '/api/ignore/remove':
            kind = (body.get('kind') or '').strip()
            key = (body.get('id') or '').strip()
            if kind not in ignore.KINDS or not key:
                return self._err('参数不对')
            ignore.remove(kind, key)
            return self._json({'ok': True})

        if path == '/api/ignore/list':
            return self._json(dict(ignore.snapshot(), ok=True))

        if path == '/api/drivers/install':
            ids = body.get('ids') or []
            started, msg = drivers.install(ids)
            if not started:
                return self._err(msg)
            return self._json({'ok': True, 'message': msg})

        if path == '/api/drivers/log':
            return self._json({'ok': True, 'log': drivers.read_log()})

        if path == '/api/open-url':
            """用系统默认浏览器打开链接（只放行 GitHub，避免被当成任意跳板）。"""
            u = (body.get('url') or '').strip()
            if not (u.startswith('https://github.com/') or u.startswith('http://github.com/')):
                return self._err('只允许打开 GitHub 链接')
            import webbrowser
            webbrowser.open(u)
            return self._json({'ok': True})

        if path == '/api/open':
            """在资源管理器里定位下载好的安装包。"""
            target = body.get('path') or ''
            if target and os.path.exists(target):
                import subprocess
                subprocess.Popen(['explorer', '/select,', target])
                return self._json({'ok': True})
            folder = updater.DL_DIR
            os.makedirs(folder, exist_ok=True)
            import subprocess
            subprocess.Popen(['explorer', folder])
            return self._json({'ok': True})

        return self._err('未知接口 ' + path, 404)


# ---------- 自身更新 ----------
_SELF_CACHE = {'at': 0, 'info': None}
SELF_TTL = 3600


def self_update_info(force=False):
    """查自己的 GitHub Release，和当前版本比对。"""
    now = time.time()
    cached = _SELF_CACHE['info']
    if cached and not force and now - _SELF_CACHE['at'] < SELF_TTL:
        return cached

    info = {
        'current': config.VERSION,
        'latest': '',
        'has_update': False,
        'url': 'https://github.com/%s/releases/latest' % config.REPO,
        'setup': '',
        'checked': int(now),
        'error': '',
    }
    try:
        rel = github.latest_release(config.REPO, force=force)
        latest = (rel.get('tag') or '').lstrip('vV')
        info['latest'] = latest
        if rel.get('html_url'):
            info['url'] = rel['html_url']
        if latest and github.is_newer(latest, config.VERSION):
            info['has_update'] = True
        for a in rel.get('assets') or []:
            if (a.get('name') or '').lower().endswith('.exe'):
                info['setup'] = a.get('url') or ''
                break
    except Exception as e:
        info['error'] = '%s: %s' % (type(e).__name__, e)

    _SELF_CACHE['at'] = now
    _SELF_CACHE['info'] = info
    return info


def prewarm_icons(delay=8, workers=6, limit=0):
    """启动后台把目录里的图标逐批抓到本地，之后滚动到哪都是秒出。"""
    def run():
        time.sleep(delay)
        try:
            items, _at = catalog_mod.load_catalog()
        except Exception:
            return
        srcs = []
        for it in items or []:
            ic = (it or {}).get('icon') or ''
            if isinstance(ic, str) and ic.startswith('http'):
                srcs.append(ic)
                if limit and len(srcs) >= limit:
                    break

        def one(s):
            try:
                fetch_icon(s)
            except Exception:
                pass
            time.sleep(0.05)          # 别把前台请求的带宽抢光

        try:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                list(ex.map(one, srcs))
        except Exception:
            pass

    t = threading.Thread(target=run, daemon=True, name='icon-prewarm')
    t.start()
    return t


def start_server():
    srv = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    prewarm_icons()
    return srv