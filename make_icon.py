"""生成「雲更新」应用图标：青蓝渐变圆角底 + 白色云与下箭头。

输出 assets/app.ico（多尺寸）与 assets/app.png（512，用于文档/商店图）。
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, 'assets')
os.makedirs(ASSETS, exist_ok=True)

SS = 4                 # 超采样倍数，先画大图再缩
S = 512 * SS           # 画布边长（含超采样）

TOP = (53, 160, 245)   # #35a0f5
BOTTOM = (26, 96, 190) # #1a60be

# ---------- 1. 垂直渐变底 ----------
grad = Image.new('RGB', (1, S))
for y in range(S):
    t = y / (S - 1)
    grad.putpixel((0, y), (
        round(TOP[0] + (BOTTOM[0] - TOP[0]) * t),
        round(TOP[1] + (BOTTOM[1] - TOP[1]) * t),
        round(TOP[2] + (BOTTOM[2] - TOP[2]) * t),
    ))
grad = grad.resize((S, S), Image.BILINEAR)

# ---------- 2. 圆角遮罩 ----------
mask = Image.new('L', (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle(
    [0, 0, S - 1, S - 1], radius=int(S * 0.225), fill=255)

icon = Image.new('RGBA', (S, S), (0, 0, 0, 0))
icon.paste(grad, (0, 0), mask)

d = ImageDraw.Draw(icon)
WHITE = (255, 255, 255, 255)


def sx(v):
    """把 512 坐标系换算到超采样画布。"""
    return int(v * SS)


# ---------- 3. 云 ----------
# 三个圆 + 底部圆角矩形，拼成经典云朵轮廓
d.ellipse([sx(104), sx(196), sx(104 + 116), sx(196 + 116)], fill=WHITE)   # 左
d.ellipse([sx(170), sx(140), sx(170 + 172), sx(140 + 172)], fill=WHITE)   # 中上
d.ellipse([sx(292), sx(196), sx(292 + 116), sx(196 + 116)], fill=WHITE)   # 右
d.rounded_rectangle([sx(110), sx(238), sx(400), sx(300)],
                    radius=sx(31), fill=WHITE)

# ---------- 4. 下箭头 ----------
# 竖杆 + 三角头，与云底留出 22 的间隙
d.rounded_rectangle([sx(230), sx(324), sx(282), sx(400)],
                    radius=sx(26), fill=WHITE)
d.polygon([(sx(198), sx(392)), (sx(314), sx(392)), (sx(256), sx(452))], fill=WHITE)

# ---------- 5. 收尾：缩采样并导出 ----------
icon = icon.resize((512, 512), Image.LANCZOS)
png_path = os.path.join(ASSETS, 'app.png')
icon.save(png_path, 'PNG')

ico_path = os.path.join(ASSETS, 'app.ico')
icon.save(ico_path, format='ICO',
          sizes=[(16, 16), (20, 20), (24, 24), (32, 32),
                 (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])

print('PNG :', png_path, os.path.getsize(png_path), 'bytes')
print('ICO :', ico_path, os.path.getsize(ico_path), 'bytes')