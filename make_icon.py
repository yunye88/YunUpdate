"""生成「雲更新」应用图标：青蓝渐变圆角底 + 白色云与下箭头。

v2 版式：三段渐变 + 顶部径向高光（玻璃质感），云的轮廓更饱满，箭头杆加粗。
输出 assets/app.ico（多尺寸）与 assets/app.png（512，用于文档/商店图）。
"""
import os

from PIL import Image, ImageChops, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, 'assets')
os.makedirs(ASSETS, exist_ok=True)

SS = 4                 # 超采样倍数，先画大图再缩
S = 512 * SS           # 画布边长（含超采样）

# 三段渐变：亮青 → 湖蓝 → 深青蓝
STOPS = [
    (0.00, (79, 201, 255)),   # #4fc9ff
    (0.52, (34, 211, 238)),   # #22d3ee
    (1.00, (12, 128, 176)),   # #0c80b0
]


def _ramp(t):
    for i in range(len(STOPS) - 1):
        p0, c0 = STOPS[i]
        p1, c1 = STOPS[i + 1]
        if p0 <= t <= p1:
            k = (t - p0) / (p1 - p0) if p1 > p0 else 0
            return tuple(round(c0[j] + (c1[j] - c0[j]) * k) for j in range(3))
    return STOPS[-1][1]


# ---------- 1. 垂直渐变底 ----------
grad = Image.new('RGB', (1, S))
for y in range(S):
    grad.putpixel((0, y), _ramp(y / (S - 1)))
grad = grad.resize((S, S), Image.BILINEAR)

# ---------- 2. 圆角遮罩 ----------
mask = Image.new('L', (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle(
    [0, 0, S - 1, S - 1], radius=int(S * 0.225), fill=255)

icon = Image.new('RGBA', (S, S), (0, 0, 0, 0))
icon.paste(grad, (0, 0), mask)

# ---------- 3. 顶部径向高光（玻璃感） ----------
GRID = 128
hl = Image.new('L', (GRID, GRID), 0)
hp = hl.load()
for y in range(GRID):
    for x in range(GRID):
        dx = (x - GRID / 2) / (GRID / 2)
        dy = (y - GRID * 0.22) / (GRID * 0.66)
        r = (dx * dx + dy * dy) ** 0.5
        v = max(0.0, 1.0 - r)
        hp[x, y] = int(255 * (v ** 2) * 0.40)
hl = ImageChops.multiply(hl.resize((S, S), Image.BICUBIC), mask)
glow = Image.merge('RGBA', (Image.new('L', (S, S), 255),
                            Image.new('L', (S, S), 255),
                            Image.new('L', (S, S), 255), hl))
icon = Image.alpha_composite(icon, glow)

d = ImageDraw.Draw(icon)
WHITE = (255, 255, 255, 255)


def sx(v):
    """把 512 坐标系换算到超采样画布。"""
    return int(v * SS)


# ---------- 4. 云（三圆 + 底座，轮廓更饱满；整体上移 34 使内容居中） ----------
d.ellipse([sx(96), sx(154), sx(220), sx(278)], fill=WHITE)    # 左
d.ellipse([sx(162), sx(94), sx(348), sx(280)], fill=WHITE)    # 中上
d.ellipse([sx(292), sx(154), sx(416), sx(278)], fill=WHITE)   # 右
d.rounded_rectangle([sx(102), sx(196), sx(410), sx(270)],
                    radius=sx(37), fill=WHITE)

# ---------- 5. 下箭头（加粗的杆 + 三角头，杆与三角叠接） ----------
d.rounded_rectangle([sx(226), sx(286), sx(286), sx(358)],
                    radius=sx(14), fill=WHITE)
d.polygon([(sx(192), sx(346)), (sx(320), sx(346)), (sx(256), sx(418))], fill=WHITE)

# ---------- 6. 收尾：缩采样并导出 ----------
icon = icon.resize((512, 512), Image.LANCZOS)
png_path = os.path.join(ASSETS, 'app.png')
icon.save(png_path, 'PNG')

ico_path = os.path.join(ASSETS, 'app.ico')
icon.save(ico_path, format='ICO',
          sizes=[(16, 16), (20, 20), (24, 24), (32, 32),
                 (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])

print('PNG :', png_path, os.path.getsize(png_path), 'bytes')
print('ICO :', ico_path, os.path.getsize(ico_path), 'bytes')