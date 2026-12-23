<div align="center">

<img src="screenshots/icon.png" width="96" alt="雲更新">

# 雲更新 (YunUpdate)

**开源软件目录浏览 + 一键检查更新 + 静默安装的 Windows 桌面工具**

安装包 12.4 MB · 免 UAC 权限 · 无需常驻服务

</div>

---

## 这是什么

「雲更新」把三件事揉进了一个界面：

1. **发现开源软件** —— 内置 254 款 Windows 开源软件的目录（来自 [GetFoss](https://getfoss.space)），带 GitHub 星数、许可证、语言、版本，可直接搜。
2. **检查更新** —— 扫描你电脑上已安装的程序，自动与目录里的 GitHub 仓库匹配，再拉取最新 Release 做版本比对，告诉你哪些该升级。
3. **装 / 卸** —— 下载安装包（走镜像加速 + SHA256 校验），调静默参数直接装；也能走 winget / [UniGetUI](https://github.com/Devolutions/UniGetUI) 通道管理普通应用。
4. **管自己** —— 它也会检查自己有没有新版，在设置页给出提示和一键下载入口。

底层是 Python 标准库 `http.server` + `pywebview`（复用系统 Edge WebView2），不依赖 Electron，所以安装包只有 12 MB。

## 截图

**主界面** —— 254 款开源软件，图标本地缓存，滚动不卡

![主界面](screenshots/main.png)

**检查更新** —— 自动匹配已装版本，标出可更新项

![检查更新](screenshots/update.png)

**设置** —— 静默安装开关、目录刷新，以及软件自身的版本更新检查

![设置](screenshots/settings.png)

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
│  ├─ updater.py        下载、校验、静默安装/卸载、UniGetUI 通道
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

## 已知限制

- 只在 **Windows 10/11 x64** 上验证过，需要系统自带 WebView2（Win11 默认有，Win10 需装 Edge WebView2 Runtime）。
- 目录匹配靠名字 + 发布商的模糊打分，阈值 60 分。太小众的软件可能匹配不上，会在「常规应用」里显示。
- 「常规应用」的更新能力取决于本机是否装了 winget 或 UniGetUI，没有会优雅降级。
- GitHub 匿名 API 每小时 60 次，频繁点「检查全部更新」可能被限流，等一小时恢复。

## 数据来源与致谢

- 软件目录：[GetFoss](https://getfoss.space)
- 包管理与更新：[UniGetUI](https://github.com/Devolutions/UniGetUI)、winget
- GitHub 加速：[gh-proxy](https://gh-proxy.com)
- 界面设计参考：Apple Human Interface Guidelines

## 许可

[MIT](LICENSE)