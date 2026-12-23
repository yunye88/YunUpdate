"""忽略某条更新（本地状态，存在 data/ignored.json）。

规则：记下「被忽略的目标版本」。
下次扫描时如果目标版本还是这个，就不显示；一旦上游出了更新的版本，
这条记录自动失效，重新出现在列表里——忽略的只是这一个版本，不是永久屏蔽。

    {"winget":  {"Alibaba.Quark": "7.7.0.1113"},
     "drivers": {"56c796f0-...": "HP - Printer - 3.13.59.0"}}
"""

from __future__ import annotations

import json
import os
import threading
import time

from . import config

_LOCK = threading.Lock()
_FILE = os.path.join(config.DATA, 'ignored.json')
KINDS = ('winget', 'drivers')


def _load():
    try:
        with open(_FILE, 'r', encoding='utf-8') as f:
            raw = json.load(f)
    except Exception:
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    out = {}
    for k in KINDS:
        v = raw.get(k)
        out[k] = dict(v) if isinstance(v, dict) else {}
    out['updated'] = raw.get('updated') or 0
    return out


def _save(d):
    try:
        os.makedirs(config.DATA, exist_ok=True)
        d['updated'] = int(time.time())
        tmp = _FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, _FILE)
    except Exception:
        pass


def snapshot():
    """给前端的管理面板用。"""
    with _LOCK:
        d = _load()
    return {'winget': d['winget'], 'drivers': d['drivers']}


def add(kind, key, version):
    if kind not in KINDS or not key:
        return False
    with _LOCK:
        d = _load()
        d[kind][key] = version or ''
        _save(d)
    return True


def remove(kind, key):
    if kind not in KINDS or not key:
        return False
    with _LOCK:
        d = _load()
        if key in d[kind]:
            d[kind].pop(key)
            _save(d)
    return True


def split(kind, items, version_of):
    """把列表拆成 (该显示的, 被忽略的条数)。目标版本变了就自动放出来。"""
    with _LOCK:
        d = _load()
    ig = d.get(kind) or {}
    if not ig:
        return list(items), 0

    keep, hidden = [], 0
    for it in items:
        key = it.get('id') or ''
        ver = version_of(it) or ''
        if key in ig and ig[key] == ver:
            hidden += 1
        else:
            keep.append(it)
    return keep, hidden