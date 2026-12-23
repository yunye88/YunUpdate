param(
  [string]$Url = 'http://127.0.0.1:8766/?view=winget',
  [string]$Out = 'D:\YunUpdate\data\shot.png',
  [int]$Width = 1240,
  [int]$Height = 700,
  [int]$WaitMs = 7000,
  [string]$Js = '',
  [int]$Port = 9333,
  [double]$Scale = 1,
  [string]$ColorScheme = ''
)

$edge = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
$prof = Join-Path $env:TEMP ('cdp_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $prof -Force | Out-Null

$proc = Start-Process -FilePath $edge -PassThru -WindowStyle Hidden -ArgumentList @(
  '--headless=new', '--disable-gpu', '--hide-scrollbars', '--mute-audio',
  '--no-first-run', '--no-default-browser-check',
  "--remote-debugging-port=$Port",
  "--user-data-dir=$prof",
  "about:blank"
)

$wsUrl = $null
for ($i = 0; $i -lt 40; $i++) {
  Start-Sleep -Milliseconds 400
  try {
    $tabs = Invoke-RestMethod "http://127.0.0.1:$Port/json/list" -TimeoutSec 3
    $page = $tabs | Where-Object { $_.type -eq 'page' } | Select-Object -First 1
    if ($page -and $page.webSocketDebuggerUrl) { $wsUrl = $page.webSocketDebuggerUrl; break }
  } catch { }
}
if (-not $wsUrl) { Write-Host '拿不到调试地址'; $proc | Stop-Process -Force; exit 1 }

$ws = [System.Net.WebSockets.ClientWebSocket]::new()
$ws.ConnectAsync([Uri]$wsUrl, [Threading.CancellationToken]::None).Wait(10000) | Out-Null

function Send-Json([string]$json) {
  $bytes = [Text.Encoding]::UTF8.GetBytes($json)
  $seg = [System.ArraySegment[byte]]::new($bytes)
  $ws.SendAsync($seg, [Net.WebSockets.WebSocketMessageType]::Text, $true,
                [Threading.CancellationToken]::None).Wait(10000) | Out-Null
}

function Recv-Json() {
  $ms = [IO.MemoryStream]::new()
  $buf = [byte[]]::new(1MB)
  do {
    $seg = [System.ArraySegment[byte]]::new($buf)
    $r = $ws.ReceiveAsync($seg, [Threading.CancellationToken]::None).Result
    $ms.Write($buf, 0, $r.Count)
  } while (-not $r.EndOfMessage)
  $s = [Text.Encoding]::UTF8.GetString($ms.ToArray())
  $ms.Dispose()
  return $s
}

Send-Json '{"id":1,"method":"Page.enable"}'
Send-Json ('{"id":2,"method":"Emulation.setDeviceMetricsOverride","params":{"width":' + $Width + ',"height":' + $Height + ',"deviceScaleFactor":' + $Scale + ',"mobile":false}}')
if ($ColorScheme) {
  Send-Json ('{"id":4,"method":"Emulation.setEmulatedMedia","params":{"features":[{"name":"prefers-color-scheme","value":"' + $ColorScheme + '"}]}}')
}
Send-Json ('{"id":3,"method":"Page.navigate","params":{"url":"' + $Url + '"}}')

Start-Sleep -Milliseconds $WaitMs

if ($Js) {
  $payload = @{ id = 7; method = 'Runtime.evaluate'; params = @{ expression = $Js; awaitPromise = $true } } | ConvertTo-Json -Compress -Depth 6
  Send-Json $payload
  Start-Sleep -Milliseconds 2200
}

Send-Json '{"id":9,"method":"Page.captureScreenshot","params":{"format":"png","captureBeyondViewport":false}}'

$png = $null
for ($i = 0; $i -lt 60; $i++) {
  $msg = Recv-Json
  if ($msg -match '"id":9') {
    $o = $msg | ConvertFrom-Json
    if ($o.result -and $o.result.data) { $png = [Convert]::FromBase64String($o.result.data); break }
    Write-Host ('截图失败: ' + $msg.Substring(0, [Math]::Min(300, $msg.Length)))
    break
  }
}

$ws.Dispose()
$proc | Stop-Process -Force
Remove-Item $prof -Recurse -Force -ErrorAction SilentlyContinue

if ($png) {
  [IO.File]::WriteAllBytes($Out, $png)
  Write-Host ('OK ' + [math]::Round($png.Length / 1KB) + ' KB -> ' + $Out)
} else {
  Write-Host 'FAIL'
  exit 1
}