"""按 apple-design › web-build.md › Verify 的算法检查文字对比度。

步骤：半透明色逐通道混合到不透明底色 → 线性化 → 相对亮度 → (L1+0.05)/(L2+0.05)。
阈值：技能规定所有文字 4.5:1（比 Apple 对大字号/粗体的 3:1 更严）。
"""
import sys


def parse(color):
    """把一个 css 颜色转成 (r, g, b, a) 0-255 / 0-1。"""
    c = color.strip()
    if c.startswith('#'):
        h = c[1:]
        if len(h) == 3:
            h = ''.join(ch * 2 for ch in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    if c.startswith('rgba'):
        inner = c[c.index('(') + 1:c.rindex(')')]
        parts = [p.strip() for p in inner.split(',')]
        return (float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3]))
    if c.startswith('rgb'):
        inner = c[c.index('(') + 1:c.rindex(')')]
        parts = [p.strip() for p in inner.split(',')]
        return (float(parts[0]), float(parts[1]), float(parts[2]), 1.0)
    raise ValueError('无法解析颜色: ' + color)


def blend(layers):
    """layers 从最上层到最底层；从底往上逐层合成，返回不透明 rgb。"""
    order = list(reversed(layers))          # bottom -> top
    r, g, b, a = parse(order[0])
    assert a == 1.0, '底层必须不透明：' + order[0]
    for c in order[1:]:
        cr, cg, cb, ca = parse(c)
        r = ca * cr + (1 - ca) * r
        g = ca * cg + (1 - ca) * g
        b = ca * cb + (1 - ca) * b
    return (r, g, b)


def lum(rgb):
    def lin(v):
        c = v / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(x) for x in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(fg_layers, bg_layers):
    """前景层要先叠到底色上才是眼睛看到的颜色。"""
    L1 = lum(blend(list(fg_layers) + list(bg_layers)))
    L2 = lum(blend(list(bg_layers)))
    hi, lo = max(L1, L2), min(L1, L2)
    return (hi + 0.05) / (lo + 0.05)


# ---- 被测组合：与 ui/showcase.html 里的实际取值一致 ----
LIGHT = {
    'cell': '#ffffff',
    'grouped': '#f2f2f7',
    'fill2': 'rgba(120, 120, 128, 0.12)',
    'label': '#000000',
    'label2': 'rgba(60, 60, 67, 0.73)',
    'label3': 'rgba(60, 60, 67, 0.3)',
    'placeholder': 'rgba(60, 60, 67, 0.76)',
    'accent_fill': '#0071ec',
    'accent_text': '#0062ce',
    'white': '#ffffff',
}
DARK = {
    'cell': '#1c1c1e',
    'grouped': '#000000',
    'fill2': 'rgba(120, 120, 128, 0.24)',
    'label': '#ffffff',
    'label2': 'rgba(235, 235, 245, 0.6)',
    'label3': 'rgba(235, 235, 245, 0.3)',
    'placeholder': 'rgba(235, 235, 245, 0.6)',
    'accent_fill': '#0974df',
    'accent_text': '#3f9eff',
    'white': '#ffffff',
}

CASES = [
    # (说明, 前景层栈, 背景层栈)
    ('主文字 on 卡片',        ['label'], ['cell']),
    ('主文字 on 分组背景',    ['label'], ['grouped']),
    ('次要文字 on 卡片',      ['label2'], ['cell']),
    ('次要文字 on 分组背景',  ['label2'], ['grouped']),
    ('占位文字 on 输入框',    ['placeholder', 'fill2'], ['cell']),
    ('强调文字 on 卡片',      ['accent_text'], ['cell']),
    ('强调文字 on 淡填充',    ['accent_text', 'fill2'], ['cell']),
    ('按钮白字 on 主按钮',    ['white'], ['accent_fill']),
]

# label-3（30% 不透明度）按 Apple 的用法只承担图标、箭头与装饰，
# 不承载可读文字，所以不纳入 4.5:1 的文字判定，但值要如实记录。
DECOR = [
    ('三级别色（仅图标/装饰，非文字）', ['label3'], ['cell']),
]

BEFORE_LIGHT = {
    'cell': '#ffffff',
    'label2': 'rgba(0, 0, 0, 0.38)',
    'accent_fill': '#4c9aff',
}
BEFORE_CASES = [
    ('[优化前] 次要文字 38% on 白', ['label2'], ['cell']),
    ('[优化前] 白字 on #4c9aff 按钮', ['white'], ['accent_fill']),
]


def run(name, table, cases, strict=True):
    print(f'\n=== {name} ===')
    bad = 0
    for desc, fg, bg in cases:
        fg_layers = [table[k] for k in fg]
        bg_layers = [table[k] for k in bg]
        r = ratio(fg_layers, bg_layers)
        ok = r >= 4.5
        if not ok:
            bad += 1
        mark = 'PASS' if ok else 'FAIL'
        print(f'  [{mark}] {r:5.2f}:1  {desc}')
    return bad


def main():
    ok_light = run('浅色模式 · 文字', LIGHT, CASES)
    ok_dark = run('深色模式 · 文字', DARK, CASES)

    print('\n--- 装饰性元素（不参与文字判定，仅记录实际值）---')
    for desc, fg, bg in DECOR:
        for mode, table in (('浅色', LIGHT), ('深色', DARK)):
            r = ratio([table[k] for k in fg], [table[k] for k in bg])
            print(f'  [ -- ] {r:5.2f}:1  {mode} {desc}')

    # 优化前模式故意失败，用来证明对比有效；这里只做展示不参与判定
    bad_before = run('优化前（反面示例，预期不达标）', dict(BEFORE_LIGHT, white='#ffffff'),
                     BEFORE_CASES)

    print('\n---- 结论 ----')
    print(f'浅色不达标：{ok_light} 项')
    print(f'深色不达标：{ok_dark} 项')
    print(f'优化前示例不达标：{bad_before} 项（这是设计意图，用于对照）')
    if ok_light or ok_dark:
        print('结果：需修正 --label-2 / --placeholder / 强调色')
        return 1
    print('结果：优化后模式全部 PASS（≥4.5:1）')
    return 0


if __name__ == '__main__':
    sys.exit(main())