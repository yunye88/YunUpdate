"""已安装软件扫描 + 与开源目录的匹配。

数据源是 Windows 注册表的 Uninstall 键（64 位、32 位、当前用户三处），
这是控制面板「程序和功能」列表的原始出处，比枚举开始菜单准确。

匹配的目标是回答一个问题：**这台机器上装的东西，哪些其实来自 GitHub 开源项目** ——
只有这些才谈得上"用开源项目的最新 Release 去更新它"。
"""
import json
import os
import re
import winreg

UNINSTALL_ROOTS = (
    (winreg.HKEY_LOCAL_MACHINE,
     r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
     winreg.KEY_WOW64_64KEY, 'machine64'),
    (winreg.HKEY_LOCAL_MACHINE,
     r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
     winreg.KEY_WOW64_32KEY, 'machine32'),
    (winreg.HKEY_CURRENT_USER,
     r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
     0, 'user'),
)

_STR_FIELDS = {
    'DisplayName': 'name',
    'DisplayVersion': 'version',
    'Publisher': 'publisher',
    'InstallLocation': 'location',
    'UninstallString': 'uninstall',
    'QuietUninstallString': 'quiet_uninstall',
    'DisplayIcon': 'icon',
    'InstallDate': 'install_date',
    'URLInfoAbout': 'url',
}


def _read_key(key):
    d = {}
    for reg_name, prop in _STR_FIELDS.items():
        try:
            v, _ = winreg.QueryValueEx(key, reg_name)
            if isinstance(v, str):
                v = v.strip()
            d[prop] = v
        except OSError:
            continue
    for reg_name, prop in (('EstimatedSize', 'size_kb'),
                           ('SystemComponent', 'system'),
                           ('NoModify', 'nomodify')):
        try:
            d[prop], _ = winreg.QueryValueEx(key, reg_name)
        except OSError:
            continue
    return d


def scan_installed():
    """枚举所有已安装程序。"""
    out = []
    seen = set()
    for hive, path, wow, scope in UNINSTALL_ROOTS:
        try:
            root = winreg.OpenKey(hive, path, 0, winreg.KEY_READ | wow)
        except OSError:
            continue
        idx = 0
        while True:
            try:
                sub = winreg.EnumKey(root, idx)
            except OSError:
                break
            idx += 1
            try:
                with winreg.OpenKey(root, sub, 0, winreg.KEY_READ | wow) as k:
                    d = _read_key(k)
            except OSError:
                continue
            name = d.get('name')
            if not name:
                continue
            # 系统组件和更新补丁不是"软件"
            if d.get('system') == 1:
                continue
            if name.startswith(('KB', 'Update for', 'Security Update')):
                continue
            if not d.get('uninstall') and not d.get('quiet_uninstall'):
                continue
            sig = (name.lower(), (d.get('version') or '').lower())
            if sig in seen:
                continue
            seen.add(sig)
            out.append({
                'key': sub,
                'scope': scope,
                'name': name,
                'version': d.get('version') or '',
                'publisher': d.get('publisher') or '',
                'location': d.get('location') or '',
                'uninstall': d.get('uninstall') or '',
                'quiet_uninstall': d.get('quiet_uninstall') or '',
                'icon': d.get('icon') or '',
                'url': d.get('url') or '',
                'size_kb': d.get('size_kb') or 0,
                'install_date': d.get('install_date') or '',
            })
    out.sort(key=lambda x: x['name'].lower())
    return out


def _norm(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


def match_score(inst, item):
    """给"已装程序 ↔ 开源项目"这一对打匹配分，越高越可信。

    这里的门槛刻意设得保守：宁可漏掉一个真项目，也不要把
    ".NET Desktop Runtime" 认成某个叫 desktop 的仓库 ——
    误配会直接导致用户点"更新"时装错东西。
    """
    iname = _norm(inst['name'])
    cname = _norm(item['name'])
    ctitle = _norm(item['title'])
    cowner = _norm(item['owner'])
    ipub = _norm(inst['publisher'])

    if not iname or not cname:
        return 0

    def ratio(a, b):
        return len(a) / max(len(b), 1)

    score = 0
    if iname in (cname, ctitle):
        score = 100
    elif len(cname) >= 5 and cname in iname and ratio(cname, iname) >= 0.4:
        score = 70
    elif len(iname) >= 5 and iname in cname and ratio(iname, cname) >= 0.5:
        score = 65
    elif (len(ctitle) >= 5 and ctitle != cname and ctitle in iname
          and ratio(ctitle, iname) >= 0.6):
        score = 55
    else:
        return 0

    # 发布者能对上仓库 owner 或项目名，显著加分
    if ipub and cowner and (cowner in ipub or ipub in cowner):
        score += 25
    if ipub and cname in ipub:
        score += 10

    # 安装目录里出现项目名，也是强证据
    loc = _norm(inst.get('location') or '')
    if loc and cname in loc:
        score += 12

    return score


def match_catalog(installed, catalog, threshold=60):
    """把已装程序映射到开源项目。

    返回 (matched, unmatched)：matched 里每项带 catalog 条目与置信分。
    """
    by_name = {}
    for item in catalog:
        by_name.setdefault(_norm(item['name']), []).append(item)

    matched, unmatched = [], []
    for inst in installed:
        name_low = inst['name'].lower()
        pub_low = (inst.get('publisher') or '').lower()
        # 微软自家运行时/组件不是 GitHub 开源项目，直接排除
        if 'microsoft' in pub_low or name_low.startswith('microsoft'):
            unmatched.append(inst)
            continue

        iname = _norm(inst['name'])
        cands = []
        for key, items in by_name.items():
            if not key or len(key) < 4:
                continue
            if key == iname:
                cands.extend(items)
            elif len(key) >= 5 and key in iname and len(key) / len(iname) >= 0.4:
                cands.extend(items)
            elif len(iname) >= 5 and iname in key and len(iname) / len(key) >= 0.5:
                cands.extend(items)

        best, best_score = None, 0
        for item in cands:
            s = match_score(inst, item)
            if s > best_score:
                best, best_score = item, s

        if best and best_score >= threshold:
            row = dict(inst)
            row['catalog'] = best
            row['score'] = best_score
            matched.append(row)
        else:
            unmatched.append(inst)

    matched.sort(key=lambda x: -x['score'])
    return matched, unmatched


if __name__ == '__main__':
    from . import catalog as cat_mod
    items, _ = cat_mod.load_catalog()
    inst = scan_installed()
    print('已安装程序', len(inst))
    m, u = match_catalog(inst, items)
    print('匹配到开源项目', len(m))
    for r in m[:25]:
        print(f"  {r['score']:4}  {r['name']}  [{r['version']}]  ->  {r['catalog']['fullName']}")