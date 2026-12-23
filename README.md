<div align="center">

<img src="screenshots/icon.png" width="96" alt="雲更新">

# 雲更新 (YunUpdate)

**开源目录 + 常规应用升级 + 驱动更新，一个软件全包**

安装包 12.4 MB · 免 UAC 权限 · 无需常驻服务 · 用本机 winget，不装第二个工具

</div>

---

## 这是什么

「雲更新」把四件事揉进了一个界面：

1. **发现开源软件** —— 内置 254 款 Windows 开源软件的目录（来自 [GetFoss](https://getfoss.space)），带 GitHub 星数、许可证、语言、版本，可直接搜。
2. **检查更新** —— 扫描你电脑上已安装的程序，自动与目录里的 GitHub 仓库匹配，再拉取最新 Release 做版本比对，告诉你哪些该升级。
3. **应用升级** —— 直接调本机 **winget**（Windows 10 1809+ / 11 自带），列出所有可升级的常规应用，逐个或一键升级；也能搜任意软件直接装、直接卸。**不用再装 UniGetUI 或别的更新工具。**
4. **驱动更新** —— 走 Windows Update 的驱动源（和「设置 → Windows 更新 → 可选更新 → 驱动程序」同一来源），列出可用驱动更新并可安装。
5. **管自己** —— 它也会检查自己有没有新版，在设置页给出提示和一键下载入口。

底层是 Python 标准库 `http.server` + `pywebview`（复用系统 Edge WebView2），不依赖 Electron，所以安装包只有 12 MB。

## 截图

**主界面** —— 254 款开源软件，图标本地缓存，滚动不卡

![主界面](screenshots/main.png)

**检查更新** —— 自动匹配已装版本，标出可更新项

![检查更新](screenshots/update.png)

**浅色外观** —— 跟随 Windows 深浅色设置自动切换，没有单独的开关

![浅色外观](screenshots/light.png)

**应用升级** —— winget 里所有可升级的常规应用，当前版本 → 可用版本一目了然

![应用升级](screenshots/winget.png)

**驱动更新** —— Windows Update 的驱动源，装前提示要管理员权限

![驱动更新](screenshots/drivers.png)

**设置** —— 静默安装开关、目录刷新，以及软件自身的版本更新检查

![设置](screenshots/settings.png)

## v2.0 有什么新东西

- **不再需要 UniGetUI** —— 应用升级改为直接调本机 winget，装完这一个软件就够，不用再去下别的更新工具。
- **新增「应用升级」页** —— 列出 winget 认为可升级的所有软件，显示「当前版本 → 可用版本」，可逐个升级或全部升级；顺手能搜任意软件直接装。
- **新增「驱动更新」页** —— 走 Windows Update 的驱动源，能查能装，和系统自带的驱动更新同源。
- **忽略某个版本**（v2.0.1）—— 应用升级和驱动更新的每条右边都有「忽略」，点掉这一版就不再出现在列表里；上游出了更新的版本会自动放回来，也可以在右上角「忽略设置」里手动恢复。忽略记录存在本地 `data\ignored.json`，不联网。
- **新图标与品牌区**（v2.0.2）—— 图标重画为三段青蓝渐变 + 顶部高光，云与下箭头更饱满；侧栏 logo 换成与 exe 图标同一套图形（内联 SVG，不占体积），下方直接显示「版本号」和「作者 雲晔」。
- **按 Apple HIG 走了一遍界面**（v2.0.3）—— 品牌区改成「v2.0.3 · 作者 雲晔」单行，作者可点开 GitHub；logo 放大到 42 px 并与 exe 图标共用一套坐标（应用图标内容也重新居中）；导航图标由杂牌字符换成统一的线性 SVG；修掉两处对比度不足（侧栏说明文字 2.68:1 → 6.6:1、次要文字 3.85:1 → 5.7:1）；补上键盘焦点环、「减少动态效果」支持、开关的 `role="switch"` 与命中区。
- **浅色模式**（v2.0.4）—— 跟随 Windows 的深浅色设置自动切换，不给多余的应用内开关。全部颜色改成语义变量（40 个 token）两套取值，浅色下重算过对比度，正文 16.5:1、次要文字 5.2:1、强调色 4.7:1，都过 WCAG AA。
- **设计系统入口藏起来**（v2.0.4）—— 侧栏底部原来的「查看设计系统 →」撤掉了，改成连点左上角 logo 5 次弹密码框，输对才打开。界面里不该长期摆一个给开发者自己看的入口。
- **修掉「未知版本」升不上去**（v2.0.5）—— 用 MSI/EXE 装的软件常读不出已装版本，列表里显示「未知」，点升级会被 winget 拒绝，报「无法确定此包的版本号」。现在升级命令带上了 `--include-unknown`，这类包能正常升了。顺手把任务状态改对：以前哪怕一条都没升成功，面板还是绿色的「完成」，现在会显示红色的失败和条数。
- **按 Windows 桌面应用的常规做法来** —— 用户级安装（`%LOCALAPPDATA%\Programs\雲更新`，装的时候不弹 UAC）、注册进「设置 → 应用」可正常卸载、桌面与开始菜单快捷方式、exe 带版本信息与发布者、卸载时清理缓存。调别人的安装也只用各自官方的静默参数（winget `--silent`、`/S`、`/VERYSILENT`），不往系统目录里塞东西。

## 安装

三种方式，挑一种。**不想折腾的直接选方式一。**

### 方式一：一键安装（推荐）

1. 点右上角绿色 `Code` → `Download ZIP`，解压到任意目录（或者 `git clone` 这个仓库）
2. 双击文件夹里的 **`一键安装.bat`**
3. 等它自己跑完，会自动打开软件

它做这些事，全程不需要你点「下一步」：

- 读你机器上已装的版本（没装过就当 0）
- 问 GitHub 要最新版本号，比一下，已经是最新就直接退出
- 下载安装包；直连 GitHub 卡住会自动换 `gh-proxy` 镜像
- 有 SHA256 就校验一遍，防半截文件
- 静默安装（`/VERYSILENT`），装完检查主程序确实在，再启动

> 只用到 Windows 自带的 PowerShell，不用预装任何东西。

### 方式二：直接下安装包

到 [Releases](../../releases) 下载最新的 `YunUpdate-x.x.x-setup.exe`，双击即可。

- 默认装到 `%LOCALAPPDATA%\Programs\雲更新`，**不弹 UAC**
- 自动创建桌面快捷方式和开始菜单项
- 卸载走「设置 → 应用」或开始菜单里的卸载项，会连带清理缓存
- 目录缓存、图标缓存都在安装目录的 `data\` 下，随时可备份或整个挪走

### 方式三：不安装，直接跑源码

双击 **`从源码运行.bat`**。没有 Python 的话脚本会用 winget 装一个，然后装依赖、启动。第一次大概 2–3 分钟，之后就是秒开。

## 从源码运行（手动）

需要 Python 3.10+（开发环境用的是 3.13）。

```bash
pip install pywebview requests

# 独立窗口
python -m app.main

# 或者只用浏览器
python -m app.main --browser
```

启动后本地服务在 `http://127.0.0.1:8766`，窗口关掉进程就退。

常用参数：

| 参数 | 作用 |
|---|---|
| `--browser` | 不开 WebView 窗口，改用默认浏览器打开 |
| `--console` | 保留控制台输出 |
| `--debug` | 打开 WebView 开发者工具 |

## 自己打包

```bash
# 1. 依赖
pip install pywebview requests pyinstaller pillow

# 2. 生成图标（改了配色或形状才需要重跑）
python make_icon.py

# 3. 打成 onedir 目录（约 25 MB）
pyinstaller --noconfirm YunUpdate.spec

# 4. 用 Inno Setup 6 编译安装包（约 12 MB）
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
```

> 安装包脚本用简体中文向导，需要把 `ChineseSimplified.isl` 放到 `build\langs\` 下（来自 [Inno Setup 中文翻译](https://gitee.com/kira96/Inno-Setup-Chinese-Simplified-Translation)）。

## 目录结构

```
YunUpdate/
├─ app/                 后端
│  ├─ config.py         路径、端口、常量（区分源码运行与 exe 运行）
│  ├─ catalog.py        GetFoss 目录抓取与磁盘缓存
│  ├─ installed.py      注册表扫描 + 目录匹配打分
│  ├─ github.py         Release 取数、安装包挑选、版本比较
│  ├─ winget.py         直驱 winget：可升级列表、搜索、升级/安装/卸载（表格解析）
│  ├─ drivers.py        驱动更新：Windows Update Agent COM 查询与安装
│  ├─ updater.py        下载、校验、静默安装/卸载
│  ├─ server.py         本地 API + 静态资源 + 图标缓存代理
│  └─ main.py           入口：起服务、开 WebView 窗口
├─ ui/                  前端（原生 HTML/CSS/JS，零框架）
│  ├─ index.html
│  ├─ app.js
│  ├─ style.css
│  └─ showcase.html     苹果风格设计系统演示页（/showcase）
├─ assets/app.ico       应用图标（快捷方式、窗口、安装器共用）
├─ 一键安装.bat          傻瓜安装入口（调 install.ps1）
├─ install.ps1          查最新版 → 下载 → 校验 → 静默安装 → 启动
├─ 从源码运行.bat        没有 Python 也能跑：自动装 Python 和依赖
├─ requirements.txt     运行依赖（打包还要 pyinstaller + pillow）
├─ run.py               PyInstaller 打包入口
├─ YunUpdate.spec       打包配置
├─ version_info.txt     exe 版本信息
├─ installer.iss        Inno Setup 安装包脚本
├─ installer-lang/      简体中文安装向导语言包
├─ make_icon.py         用 Pillow 画多尺寸图标
└─ check_contrast.py    设计系统页面的对比度校验
```

## 几个实现上的取舍

**为什么不用 Flask / FastAPI**
后端只用标准库 `ThreadingHTTPServer`。少一层依赖，打包体积小几 MB，也少一类运行时崩溃。

**为什么图标要走本地代理**
目录里的图标是 GitHub 头像直链，254 个逐个远程拉取，首屏一片灰、每次启动重拉一遍。现在后端做了一层磁盘缓存代理（`/api/icon`），实测第二次请求 **4 ms**，比直连快约 1300 倍。

**为什么头像优先走镜像**
实测 `avatars.githubusercontent.com` 直连平均 6.05 秒/张、8 张里失败 2 张；走 `gh-proxy.com` 只要 0.74 秒/张、8 张全成。所以优先镜像、直连兜底。

**安装包怎么挑**
每个 Release 有一堆资产（x64/arm64、User/Machine、安装版/便携版）。按后缀和关键词打分：`.exe` +35、`.msi` +30、`x64` +20、含 `setup/installer` +15，`arm64` −40，`.zip/.7z/.msig/.pdb` 直接排除。实测能从 PowerToys 的 4 个资产里正确挑出 `PowerToysUserSetup-x64.exe`。

**版本比较不用字符串比**
`1.10` 和 `1.9` 按字符串比会错。统一拆成元组逐段比较，非数字段降级处理。

**为什么绕开 UniGetUI 自己调 winget**
v1.x 是让 UniGetUI 当执行通道，用户得先装那个 200 MB 的软件，而且它一升级就可能改内部接口。v2.0 直接调 `winget.exe`：系统自带、不需要安装、命令稳定。代价是 winget **没有 JSON 输出**，只能解析人看的表格——所以 `app/winget.py` 里靠「ID 形态 + 从右往左」推断列：包 ID 必须是 `Publisher.Package` 的 ASCII 形态，版本以数字开头，`Unknown` 和 `< 3.14.7` 这类变体都单独兜了。

**驱动更新为什么走 COM 而不是 winget**
winget 不管驱动。Windows 的驱动更新只存在于 Windows Update 的目录里，所以用 `Microsoft.Update.Session` 的 COM 接口查 `IsInstalled=0 and Type='Driver'`。首次查询实测 **32 秒**（服务在启动 WUA 扫描），所以结果落盘缓存 1 小时，进页面先读缓存不重新查。安装必须管理员权限，用 `Start-Process -Verb RunAs` 提权跑独立脚本，进度写日志文件、主界面轮询日志尾部显示。

## 已知限制

- 只在 **Windows 10/11 x64** 上验证过，需要系统自带 WebView2（Win11 默认有，Win10 需装 Edge WebView2 Runtime）。
- 目录匹配靠名字 + 发布商的模糊打分，阈值 60 分。太小众的软件可能匹配不上。
- **应用升级**需要本机有 winget（Win10 1809+ / Win11 一般自带，缺了会提示去装「应用安装程序」）。
- **驱动更新**首次查询约 30 秒；安装需要管理员权限，装完可能要重启。
- GitHub 匿名 API 每小时 60 次，频繁点「检查全部更新」可能被限流，等一小时恢复。

## 数据来源与致谢

- 软件目录：[GetFoss](https://getfoss.space)
- 包管理与更新：winget（Windows 包管理器）、Windows Update Agent
- GitHub 加速：[gh-proxy](https://gh-proxy.com)
- 界面设计参考：Apple Human Interface Guidelines
- 早期版本曾用 [UniGetUI](https://github.com/Devolutions/UniGetUI) 当执行通道，v2.0 起已改为直连 winget

## 许可

[MIT](LICENSE)