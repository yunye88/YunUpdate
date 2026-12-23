"""PyInstaller 打包入口。

源码运行用 `python -m app.main`；打包后从 exe 启动走这个文件。
"""
import sys

from app.main import main

if __name__ == '__main__':
    sys.exit(main())