"""驱动更新：走 Windows Update Agent（WUA）。

驱动不在 winget 里，它由 Windows Update 分发。这里用的 WUA COM 接口，
和「设置 → Windows 更新 → 高级选项 → 可选更新 → 驱动程序」是同一个来源，
属于微软官方渠道，不需要任何第三方驱动工具。

两点现实约束：
- 检测不用管理员，但首次要连微软服务器，实测约 30 秒，所以结果缓存 1 小时
- 安装必须管理员，走 UAC 提权另起进程，进度写日志文件让前端轮询

PowerShell 脚本一律用 -EncodedCommand（base64/UTF-16LE）传，
这样中文和引号都不用做转义，也不会被控制台代码页搞坏。
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import time

from . import config

CACHE_FILE = os.path.join(config.DATA, 'drivers.json')
LOG_FILE = os.path.join(config.DATA, 'driver-install.log')
CACHE_TTL = 3600

_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

_PS = 'powershell.exe'
_PS_ARGS = ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass']


# ---------- PowerShell 脚本 ----------

_PROBE = r'''
$ErrorActionPreference = 'Stop'
$out = '__OUT__'
try {
    $session  = New-Object -ComObject Microsoft.Update.Session
    $searcher = $session.CreateUpdateSearcher()
    $result   = $searcher.Search("IsInstalled=0 and Type='Driver'")

    $items = @()
    foreach ($u in $result.Updates) {
        $date = ''
        try { if ($u.DriverVerDate) { $date = $u.DriverVerDate.ToString('yyyy-MM-dd') } } catch {}
        $items += [pscustomobject]@{
            id     = [string]$u.Identity.UpdateID
            title  = [string]$u.Title
            klass  = [string]$u.DriverClass
            vendor = [string]$u.DriverManufacturer
            model  = [string]$u.DriverModel
            date   = $date
            size   = [int64]$u.MaxDownloadSize
            reboot = [int]$u.InstallationBehavior.RebootBehavior
        }
    }
    $payload = [pscustomobject]@{ ok = $true; items = @($items) }
} catch {
    $payload = [pscustomobject]@{ ok = $false; error = [string]$_.Exception.Message }
}
$json = $payload | ConvertTo-Json -Depth 6 -Compress
[IO.File]::WriteAllText($out, $json, (New-Object Text.UTF8Encoding($false)))
'''

_INSTALL = r'''
$ErrorActionPreference = 'Stop'
$log = '__LOG__'
$ids = @(__IDS__)

function W($m) {
    $line = '[' + (Get-Date -Format 'HH:mm:ss') + '] ' + $m
    Add-Content -LiteralPath $log -Value $line -Encoding UTF8
}

W ('开始安装驱动，共 ' + $ids.Count + ' 个')
try {
    $session  = New-Object -ComObject Microsoft.Update.Session
    $searcher = $session.CreateUpdateSearcher()
    W '正在重新列举可安装的驱动…'
    $result = $searcher.Search("IsInstalled=0 and Type='Driver'")

    $coll = New-Object -ComObject Microsoft.Update.UpdateColl
    foreach ($u in $result.Updates) {
        if ($ids -contains [string]$u.Identity.UpdateID) {
            $coll.Add($u) | Out-Null
            W ('  选中：' + $u.Title)
        }
    }
    if ($coll.Count -eq 0) {
        W '[X] 列表里已经没有这些驱动了，可能已经装好或已不是推荐状态'
        exit 2
    }

    W ('正在下载 ' + $coll.Count + ' 个驱动…')
    $dl = $session.CreateUpdateDownloader()
    $dl.Updates = $coll
    $dr = $dl.Download()
    W ('  下载结果 ' + [string]$dr.ResultCode)

    W '正在安装…'
    $ins = $session.CreateUpdateInstaller()
    $ins.Updates = $coll
    $ir = $ins.Install()
    W ('  安装结果 ' + [string]$ir.ResultCode + '（2 = 成功，3 = 成功但需重启）')
    if ($ir.RebootRequired) { W '需要重启电脑才能完全生效' }
    W '[OK] 全部结束'
} catch {
    W ('[X] ' + $_.Exception.Message)
    exit 1
}
'''


def _enc(script):
    return base64.b64encode(script.encode('utf-16-le')).decode('ascii')


def _run_ps(script, timeout=300):
    """在当前权限下跑一段 PowerShell。返回 (返回码, 错误文本)。"""
    try:
        r = subprocess.run([_PS] + _PS_ARGS + ['-EncodedCommand', _enc(script)],
                           capture_output=True, timeout=timeout,
                           creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return 1, '超时（%d 秒）' % timeout
    except Exception as e:
        return 1, '%s: %s' % (type(e).__name__, e)
    err = (r.stderr or b'').decode('utf-8', 'replace').strip()
    return r.returncode, err


# ---------- 检测 ----------

def _load_cache():
    try:
        with open(CACHE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def _save_cache(data):
    try:
        os.makedirs(config.DATA, exist_ok=True)
        tmp = CACHE_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, CACHE_FILE)
    except Exception:
        pass


def cached():
    """只读磁盘缓存，不触发查询（页面首屏用）。"""
    cache = _load_cache()
    if not cache:
        return {'ok': True, 'items': [], 'checked': 0, 'cached': False, 'error': ''}
    cache['cached'] = True
    return cache


def check(force=False):
    """查询可安装的驱动更新。返回 dict：ok / items / checked / cached / error。"""
    now = int(time.time())

    if not force:
        cache = _load_cache()
        if cache and now - int(cache.get('checked') or 0) < CACHE_TTL:
            cache['cached'] = True
            return cache

    out_file = os.path.join(config.DATA, 'drivers-raw.json')
    script = _PROBE.replace('__OUT__', out_file.replace('\\', '\\\\'))
    code, err = _run_ps(script, timeout=360)

    result = {'ok': False, 'items': [], 'checked': now, 'cached': False, 'error': ''}

    if os.path.exists(out_file):
        try:
            with open(out_file, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            items = raw.get('items') or []
            if isinstance(items, dict):      # ConvertTo-Json 单元素不返回数组
                items = [items]
            if raw.get('ok'):
                result['ok'] = True
                result['items'] = items
            else:
                result['error'] = raw.get('error') or '查询失败'
        except Exception as e:
            result['error'] = '解析结果失败：%s' % e
        finally:
            try:
                os.remove(out_file)
            except Exception:
                pass
    else:
        result['error'] = err or 'Windows 更新接口没有返回结果（返回码 %s）' % code

    if result['ok']:
        _save_cache(result)
    return result


# ---------- 安装（需要管理员） ----------

def install(update_ids):
    """提权安装指定驱动。返回 (是否已启动, 说明)。

    进度写到 LOG_FILE，前端轮询 /api/drivers/log 看。
    """
    if not update_ids:
        return False, '没有选中任何驱动'

    try:
        with open(LOG_FILE, 'w', encoding='utf-8') as f:
            f.write('')

        quoted = ','.join("'%s'" % str(x).replace("'", "''") for x in update_ids)
        script = (_INSTALL
                  .replace('__LOG__', LOG_FILE.replace('\\', '\\\\'))
                  .replace('__IDS__', quoted))

        launched = (
            "Start-Process powershell -Verb RunAs -WindowStyle Normal "
            "-ArgumentList @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',"
            "'-EncodedCommand','%s')" % _enc(script)
        )
        r = subprocess.run([_PS] + _PS_ARGS + ['-Command', launched],
                           capture_output=True, timeout=60,
                           creationflags=_NO_WINDOW)
        err = (r.stderr or b'').decode('utf-8', 'replace')
        if r.returncode != 0 or err.strip():
            low = (err or '').lower()
            if 'canceled' in low or '取消' in err:
                return False, 'UAC 提示被取消了'
            return False, err.strip() or '启动管理员进程失败'
        return True, '已在管理员窗口里开始安装'
    except subprocess.TimeoutExpired:
        return False, '等待 UAC 超时'
    except Exception as e:
        return False, '%s: %s' % (type(e).__name__, e)


def read_log(max_bytes=12000):
    """读安装日志（尾部）。"""
    try:
        if not os.path.exists(LOG_FILE):
            return ''
        with open(LOG_FILE, 'rb') as f:
            data = f.read()
        return data[-max_bytes:].decode('utf-8', 'replace')
    except Exception:
        return ''