"""雲更新 入口：启动本地后端 + WebView2 窗口。"""
import os
import socket
import sys
import threading
import time
import webbrowser

from . import config, server

BANNER = r'''
  __   __              _   _           _
  \ \ / /   _ _ __    | | | |_ __   __| | __ _| |_ ___
   \ V / | | | '_ \   | | | | '_ \ / _` |/ _` | __/ _ \
    | || |_| | | | |  | |_| | |_) | (_| | (_| | ||  __/
    |_| \__,_|_| |_|   \___/| .__/ \__,_|\__,_|\__\___|
                            |_|
'''


def _ensure_streams():
    """--windowed 打包后 sys.stdout/stderr 为 None，任何 print 都会抛异常。"""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        os.makedirs(config.DATA, exist_ok=True)
        log = open(os.path.join(config.DATA, 'console.log'), 'a',
                   encoding='utf-8', buffering=1)
    except Exception:
        return
    if sys.stdout is None:
        sys.stdout = log
    if sys.stderr is None:
        sys.stderr = log


def port_in_use(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((host, port)) == 0


def main():
    _ensure_streams()

    if '--console' not in sys.argv:
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass

    print(BANNER)
    print(f'  {config.APP_NAME} v{config.VERSION}')
    print(f'  数据目录：{config.DATA}\n')

    if port_in_use(config.HOST, config.PORT):
        print(f'  端口 {config.PORT} 已被占用，可能已有一个实例在跑，'
              f'直接用浏览器打开即可。')
        if '--browser' in sys.argv or '--console' in sys.argv:
            webbrowser.open(f'http://{config.HOST}:{config.PORT}/')
        return 0

    server.start_server()
    url = f'http://{config.HOST}:{config.PORT}/'
    print(f'  后端已就绪：{url}')

    # 等端口真正可连接，避免 WebView 抢在监听前加载
    for _ in range(50):
        if port_in_use(config.HOST, config.PORT):
            break
        time.sleep(0.1)

    if '--browser' in sys.argv:
        print('  已在浏览器打开（--browser 模式）')
        webbrowser.open(url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0

    try:
        import webview
    except ImportError:
        print('  没有安装 pywebview，改用浏览器打开。')
        print('  安装：pip install pywebview')
        webbrowser.open(url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0

    win = webview.create_window(
        config.APP_NAME,
        url,
        width=1320,
        height=860,
        min_size=(1040, 660),
        background_color='#0b0f14',
        text_select=True,
    )

    def on_closed():
        print('  窗口已关闭，退出。')

    if win is not None:
        win.events.closed += on_closed

    webview.start(
        debug='--debug' in sys.argv,
        private_mode=False,
        storage_path=os.path.join(config.DATA, 'webview'),
    )
    return 0


if __name__ == '__main__':
    sys.exit(main())