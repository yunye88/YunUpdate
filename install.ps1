<#
    雲更新 · 一键安装脚本

    给不想碰命令行的人用：双击同目录的「一键安装.bat」即可。
    做的事情：查最新版本 → 下载安装包 → 静默安装 → 启动程序。
    不需要管理员权限，装到当前用户目录（%LOCALAPPDATA%\Programs\雲更新）。
#>

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}

try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$Repo   = 'yunye88/YunUpdate'
$Mirror = 'https://gh-proxy.com/'
$AppDir = Join-Path $env:LOCALAPPDATA 'Programs\雲更新'
$AppExe = Join-Path $AppDir 'YunUpdate.exe'
$ApiHdr = @{ 'User-Agent' = 'YunUpdate-Installer'; Accept = 'application/vnd.github+json' }

function Say     ($m) { Write-Host ("  " + $m) }
function SayStep ($m) { Write-Host ("  · " + $m) -ForegroundColor DarkGray }
function SayOk   ($m) { Write-Host ("  OK  " + $m) -ForegroundColor Green }
function SayWarn ($m) { Write-Host ("  !   " + $m) -ForegroundColor Yellow }
function SayErr  ($m) { Write-Host ("  X   " + $m) -ForegroundColor Red }

Write-Host ""
Write-Host "  雲更新  YunUpdate" -ForegroundColor Cyan
Write-Host "  ──────────────────────────────────────" -ForegroundColor DarkGray
Write-Host ""

# ── 1. 检查已装版本 ────────────────────────────────
$installed = $null
if (Test-Path $AppExe) {
    try { $installed = (Get-Item $AppExe).VersionInfo.ProductVersion } catch {}
    if ($installed) { SayStep ("检测到已安装 v" + $installed) }
    else { SayStep '检测到已安装（版本未知）' }
}

# ── 2. 查询最新版本 ────────────────────────────────
SayStep '正在查询最新版本…'
$rel = $null
foreach ($u in @("https://api.github.com/repos/$Repo/releases/latest",
                 ($Mirror + "https://api.github.com/repos/$Repo/releases/latest"))) {
    if ($rel) { break }
    try {
        $rel = Invoke-RestMethod -Uri $u -Headers $ApiHdr -TimeoutSec 20
        if (-not $rel.tag_name) { $rel = $null }
    } catch { $rel = $null }
}

if (-not $rel) {
    SayErr '连不上 GitHub，取不到最新版本。'
    Say    '请手动打开下面的页面下载安装包：'
    Write-Host ("      https://github.com/" + $Repo + "/releases/latest") -ForegroundColor Cyan
    Write-Host ""
    return 1
}

$latest = ($rel.tag_name -replace '^v', '')
SayOk ("最新版本 v" + $latest)

$asset = @($rel.assets | Where-Object { $_.name -like '*.exe' }) | Select-Object -First 1
if (-not $asset) {
    SayErr '这个版本没有可用的 exe 安装包，请去 Release 页面手动下载。'
    Write-Host ("      " + $rel.html_url) -ForegroundColor Cyan
    return 1
}

# ── 2.5 已经是最新就别重复下载 ──────────────────
if ($installed) {
    $cur = $null; $new = $null
    try { $cur = [version](($installed -split '-')[0]) } catch {}
    try { $new = [version](($latest -split '-')[0]) } catch {}
    if ($cur -and $new -and $cur -ge $new) {
        SayOk ('你的 v' + $installed + ' 已经是最新，不需要重新安装。')
        SayStep '正在为你打开…'
        Start-Process $AppExe
        Write-Host ''
        return 0
    }
}

# ── 3. 下载 ────────────────────────────────────────
$sizeMb = [math]::Round($asset.size / 1MB, 1)
SayStep ("正在下载 " + $asset.name + "（" + $sizeMb + " MB）…")

$tmp = Join-Path $env:TEMP $asset.name
if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }

$ok = $false
foreach ($u in @($asset.browser_download_url, ($Mirror + $asset.browser_download_url))) {
    if ($ok) { break }
    try {
        Invoke-WebRequest -Uri $u -OutFile $tmp -TimeoutSec 600 -UseBasicParsing
        if ((Get-Item $tmp).Length -gt 1MB) { $ok = $true }
    } catch {
        SayWarn '这个下载源不通，换镜像重试…'
    }
}

if (-not $ok) {
    SayErr '下载失败，请检查网络后重试，或去 Release 页面手动下载：'
    Write-Host ("      " + $rel.html_url) -ForegroundColor Cyan
    Write-Host ""
    return 1
}
SayOk ("下载完成（" + [math]::Round((Get-Item $tmp).Length / 1MB, 1) + " MB）")

# ── 4. 校验（有摘要就比一下） ───────────────────────
$actual = $null
if ($asset.digest) {
    SayStep '正在校验文件完整性…'
    try {
        # 用 .NET 直接算，避开 Get-FileHash 在某些环境的模块加载问题
        $sha = [Security.Cryptography.SHA256]::Create()
        $fs  = [IO.File]::OpenRead($tmp)
        try { $actual = ([BitConverter]::ToString($sha.ComputeHash($fs)) -replace '-', '').ToLower() }
        finally { $fs.Dispose(); $sha.Dispose() }
    }
    catch { SayWarn ('算不出 SHA256：' + $_.Exception.Message) }
    if ($actual) {
        # GitHub 返回的是 "sha256:<64位>",把前缀剥掉再比
        $expect = ($asset.digest -replace '^sha256:', '').Trim().ToLower()
        if ($actual -eq $expect) {
            SayOk 'SHA256 校验通过'
        } else {
            SayErr 'SHA256 和官方摘要对不上，文件可能在传输中被改过，已停止安装。'
            Say    ('      实际 ' + $actual)
            Say    ('      官方 ' + $expect)
            Say    '可以手动去 Releases 页面下载安装包：'
            Write-Host '      https://github.com/yunye88/YunUpdate/releases/latest' -ForegroundColor Cyan
            Write-Host ''
            return 1
        }
    }
} else {
    SayWarn '这个版本没给校验摘要，跳过完整性校验'
}

# ── 5. 静默安装 ────────────────────────────────────
SayStep '正在安装…'
$p = Start-Process -FilePath $tmp -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/NOCANCEL' -Wait -PassThru

if ($p.ExitCode -ne 0) {
    SayErr ("安装器返回码 " + $p.ExitCode + "，安装可能没成功。")
    Say    '可以手动双击这个文件安装：'
    Write-Host ("      " + $tmp) -ForegroundColor Cyan
    Write-Host ""
    return 1
}

if (-not (Test-Path $AppExe)) {
    SayErr '安装完成了，但没找到主程序，请检查安装目录：'
    Write-Host ("      " + $AppDir) -ForegroundColor Cyan
    Write-Host ""
    return 1
}
SayOk ("安装完成 → " + $AppDir)

# ── 6. 清理 + 启动 ─────────────────────────────────
try { Remove-Item $tmp -Force -ErrorAction SilentlyContinue } catch {}

$desktop = [Environment]::GetFolderPath('Desktop')
$lnk = Join-Path $desktop '雲更新.lnk'
if (Test-Path $lnk) { SayOk '桌面快捷方式已就绪' }

Start-Sleep -Milliseconds 400
Start-Process -FilePath $AppExe -WorkingDirectory $AppDir

Write-Host ""
Write-Host "  全部搞定，正在启动…" -ForegroundColor Green
Write-Host "  以后从桌面「雲更新」图标打开就行。" -ForegroundColor DarkGray
Write-Host ""
return 0