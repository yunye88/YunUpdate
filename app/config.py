"""雲更新 - 全局配置与路径。"""
import os
import sys

APP_NAME = '雲更新'
APP_ID = 'yun-update'
VERSION = '2.0.3'
REPO = 'yunye88/YunUpdate'       # 自己的发布仓库，用于检查软件自身更新

# 打包成 exe 后 sys.frozen=True，此时以 exe 所在目录为根；
# 源码运行时以项目根目录为根。
if getattr(sys, 'frozen', False):
    ROOT = os.path.dirname(sys.executable)
    RES = os.path.join(sys._MEIPASS)
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    RES = ROOT

DATA = os.path.join(ROOT, 'data')
CACHE_FILE = os.path.join(DATA, 'catalog.json')
SUBS_FILE = os.path.join(DATA, 'subs.json')
STATE_FILE = os.path.join(DATA, 'state.json')
LOG_FILE = os.path.join(DATA, 'yunupdate.log')
UI_DIR = os.path.join(RES, 'ui')

HOST = '127.0.0.1'
PORT = 8766

UNIGETUI = r'C:\Users\ZY\AppData\Local\Programs\UniGetUI\UniGetUI.exe'

GH_PROXY = 'https://gh-proxy.com/'
CATALOG_URL = 'https://getfoss.space/platform/windows'
CATALOG_TTL = 12 * 3600      # 目录缓存 12 小时
API_TIMEOUT = 25

os.makedirs(DATA, exist_ok=True)