#!/usr/bin/env python3
"""按 batch.json 出全部笔记：HTML 模板 → 无界面 Chrome 2 倍截图（2484×3312，3:4）→ 校验 → 预览。

用法:
  python3 -I build.py <项目>                                   # 全部（项目 = 输出项目/ 下的目录名或路径，或直接给 batch.json）
  python3 -I build.py <batch.json> --only 2                     # 只出笔记02
  python3 -I build.py <batch.json> --only 2 --img 1,3           # 只出笔记02 的第 1、3 张
  python3 -I build.py --test <spec.json> <out.png> [--root <项目>]   # 单张试样
  python3 -I build.py --compare <对标图> <我们的图> <对照.jpg>              # 对标复刻：并排对照

图片类型（type）见 references/material/layout.md：
  封面  poster 大字报 · firstpage 首页+大标题 · photo 实拍照片+描边大字 · collage 多拼 · product 产品展示 · free 自由排版（对标复刻）
  目录  page 目录页直出 · shot 截图 · filelist 文件列表 · toc 排版目录
  资料  page 直接截图 · retype 精排
  每张都可加 ann（手写批注），at:"auto" 自动找空白处。
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import sys as _s, pathlib as _p; _s.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / ".deps"))  # setup 装的依赖（python3 -I 也能找到）
from PIL import Image, ImageChops, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import compat  # noqa: E402  跨平台：找浏览器、没有 poppler 时用 pypdfium2
from prepare import is_ad, load_inventory, page_png  # noqa: E402
from paths import project  # noqa: E402

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SKILL = Path(__file__).resolve().parent.parent.parent
FONTS = json.loads((SKILL / "assets" / "fonts.json").read_text(encoding="utf-8"))
CHROME = None   # 渲染浏览器：compat.find_browser()（Mac 原来的 Chrome 路径排第一）
W, H = 1242, 1656          # CSS 画布（3:4）；出图 ×scale（默认 2 → 2484×3312）
MAX_IMAGES = 18

# ---------------------------------------------------------------- 颜色 / 字体
COLORS = {
    "ink": "#1a1a1a", "red": "#e0352b", "blue": "#2a5fc4", "green": "#2f8a4a",
    "orange": "#f0a03c", "gray": "#8a8f98",
}
HL = {  # 荧光笔 / 色块
    "yellow": "#ffe45c", "pink": "#f6b3c6", "blue": "#8ccbf2", "green": "#c4eb98",
    "orange": "#ffc98a", "purple": "#d6c5f5", "violet": "#b877e0",   # violet = 深一点的紫色荧光条（7403）
    "grass": "#a4e8a6", "cyan": "#86f1f4",   # grass = 浅绿底上的深一点绿（7410）；cyan = 青色荧光条（7414）
}
BOX = {"blue": "#4c9ee8", "red": "#e0352b", "yellow": "#ffd93b", "black": "#1a1a1a", "green": "#5cc27a",
       "pink": "#f38fb0"}
DISPLAY_FONTS = {   # 大标题 / 大字报
    "song": "'Songti SC', 'STSong', 'SimSun', serif; font-weight:900",
    "hei": "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'SimHei', sans-serif; font-weight:600; -webkit-text-stroke:.022em currentColor",
    "pf": "'PingFang SC', 'Microsoft YaHei', sans-serif; font-weight:600",
    # 特粗：用真正的特黑字重（兰亭黑 · 特黑），不用粗描边硬加粗——描边一粗，笔画间的空隙就被填死，字糊成一团
    "heavy": "'XHeavy', 'Lantinghei SC', 'PingFang SC', 'Microsoft YaHei', 'SimHei', sans-serif; font-weight:900; letter-spacing:.02em",   # 特粗黑体（7352 / 7353 / 7351）
    "songheavy": "'Songti SC', 'STSong', 'SimSun', serif; font-weight:900; letter-spacing:.02em",   # 宋体 Black（7355），同样不加描边
    "biaosong": "'FZDaBiaoSong-B06', 'Songti SC', 'SimSun', serif; font-weight:400",
}
BODY_FONT = "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif"


def hand_face():
    out = ["@font-face{font-family:'XHeavy';font-weight:900;src:local('Lantinghei SC Heavy'),local('FZLTZHK--GBK1-0')}"]
    for k, v in FONTS.items():
        if k.startswith("_"):
            continue
        uri = (SKILL / "assets" / v["file"]).as_uri()
        out.append(f"@font-face{{font-family:'hand{k}';src:url('{uri}');size-adjust:{v['sa']}%}}")
    return "\n".join(out)


def font_css(key, hand_default="09"):
    """'song' / 'hei' / 'hand' / 'hand01' → CSS font-family 声明。"""
    key = key or "song"
    if key.startswith("hand"):
        k = key[4:] or hand_default
        return f"'hand{k}', 'Kaiti SC', cursive; font-weight:400"
    return DISPLAY_FONTS.get(key, DISPLAY_FONTS["song"])


# ---------------------------------------------------------------- 标记语法
def md(s):
    """行内标记 → HTML。
    **红字**  __红字下划线__  ~~波浪线~~  ==荧光笔(主题色)==
    [文字]{hl-pink box-blue white red blue big small}  {b|蓝字} {r|红字} {g|灰字}   换行用 \\n
    """
    s = html.escape(str(s), quote=False)
    s = re.sub(r"\[([^\]]+)\]\{([\w\- ]+)\}", lambda m: f'<span class="{m.group(2)}">{m.group(1)}</span>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r'<span class="red">\1</span>', s)
    s = re.sub(r"__(.+?)__", r'<span class="u">\1</span>', s)
    s = re.sub(r"~~(.+?)~~", r'<span class="wave">\1</span>', s)
    s = re.sub(r"==(.+?)==", r'<span class="hl">\1</span>', s)
    s = re.sub(r"\{([brg])\|(.+?)\}", lambda m: f'<span class="{dict(b="blue", r="red", g="gray")[m.group(1)]}">{m.group(2)}</span>', s)
    return s.replace("\n", "<br>")


def mark_css(hl="yellow"):
    rules = [f".{k}{{color:{v}}}" for k, v in COLORS.items()]
    rules.append(".white{color:#fff}")
    for k, v in HL.items():
        rules.append(f".hl-{k}{{background:linear-gradient(transparent 46%,{v} 46%,{v} 94%,transparent 94%);"
                     "padding:0 .06em;-webkit-box-decoration-break:clone;box-decoration-break:clone}")
        rules.append(f".full-{k}{{background:{v};padding:0 .08em;-webkit-box-decoration-break:clone;box-decoration-break:clone}}")
        # 整行荧光条（7352）：压住字的下半截，大字报里从画布左边缘一直拉过来
        rules.append(f".bar-{k}{{background:linear-gradient(transparent 50%,{v} 50%,{v} 97%,transparent 97%);padding:0 .18em 0 0}}")
        # 笔刷（7355）：颜色淡一点、两头圆、略歪
        rules.append(f".brush-{k}{{background:linear-gradient(transparent 38%,{v}cc 38%,{v}cc 93%,transparent 93%);"
                     "padding:0 .16em;margin:0 -.08em;border-radius:.35em}")
    rules.append(f".hl{{background:linear-gradient(transparent 46%,{HL.get(hl, hl)} 46%,{HL.get(hl, hl)} 94%,transparent 94%);"
                 "padding:0 .06em;-webkit-box-decoration-break:clone;box-decoration-break:clone}")
    for k, v in BOX.items():
        rules.append(f".box-{k}{{background:{v};padding:.02em .14em;border-radius:.12em;"
                     "-webkit-box-decoration-break:clone;box-decoration-break:clone}")
    for k, v in HL.items():   # 浅色圆角色块，黑字（7394）
        rules.append(f".rbox-{k}{{background:{v};padding:0 .12em;border-radius:.16em;"
                     "-webkit-box-decoration-break:clone;box-decoration-break:clone}")
    rules.append(f".wave-red{{text-decoration:underline wavy #ea6a66;text-decoration-thickness:.07em;"
                 "text-underline-offset:.2em;text-decoration-skip-ink:none}")   # 红色波浪线（7398）
    rules.append(".wave-yellow{text-decoration:underline wavy #f7e36a;text-decoration-thickness:.075em;"
                 "text-underline-offset:.2em;text-decoration-skip-ink:none}")   # 黄色波浪线（7411）
    rules += [
        f".u{{color:{COLORS['red']};text-decoration:underline;text-decoration-thickness:.07em;text-underline-offset:.2em}}",
        f".wave{{text-decoration:underline wavy {COLORS['orange']};text-decoration-thickness:.075em;"
        "text-underline-offset:.24em;text-decoration-skip-ink:none}",
        f".ul-orange{{text-decoration:underline {COLORS['orange']};text-decoration-thickness:.1em;text-underline-offset:.1em;"
        "text-decoration-skip-ink:none}",
        f".wave-orange{{text-decoration:underline wavy {COLORS['orange']};text-decoration-thickness:.06em;"
        "text-underline-offset:.2em;text-decoration-skip-ink:none}",
        ".big{font-size:1.18em}.small{font-size:.78em}",
    ]
    return "\n".join(rules)


# ---------------------------------------------------------------- 图片预处理（PIL）
def content_box(im, thr=242, pad=10):
    """非白内容的外框。"""
    g = im.convert("L").point(lambda v: 255 if v < thr else 0)
    box = g.getbbox()
    if not box:
        return (0, 0, im.width, im.height)
    return (max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad), min(im.height, box[3] + pad))


def prep(root, ref, crop=None, cut=None, trim=True, inv=None):
    """资料页 / 截图 → 处理后的 PNG（缓存）。
    crop: [x0,y0,x1,y1] 相对原图的比例（0–1）；cut: [[y0,y1],…] 要整段删掉的纵向区间（比例，相对原图）
    trim: 去掉四周白边（crop 之后再去）。"""
    src = page_png(root, ref, inv)
    key = hashlib.md5(json.dumps([str(src), os.path.getmtime(src), crop, cut, trim]).encode()).hexdigest()[:12]
    target = Path(root) / "_cache" / f"{key}.png"
    meta_p = target.with_suffix(".json")
    if target.exists() and meta_p.exists():
        return target
    im = Image.open(src).convert("RGB")
    w, h = im.size
    H0 = h
    segs = [(0.0, 1.0)]          # 保留下来的原页纵向区间（比例），用来把原页坐标换算到处理后的图
    crop_box = None
    trim_box = None
    if cut:
        keep, y = [], 0.0
        for a, b in sorted(cut):
            if a > y:
                keep.append((y, a))
            y = max(y, b)
        if y < 1:
            keep.append((y, 1.0))
        keep = [(a, b) for a, b in keep if b - a > 0.001]
        segs = keep
        parts = [im.crop((0, round(a * h), w, round(b * h))) for a, b in keep]
        im = Image.new("RGB", (w, sum(p.height for p in parts)), "white")
        yy = 0
        for p in parts:
            im.paste(p, (0, yy))
            yy += p.height
        w, h = im.size
    if crop:
        x0, y0, x1, y1 = crop
        crop_box = (round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h))
        im = im.crop(crop_box)
    if trim:
        trim_box = content_box(im)
        im = im.crop(trim_box)
    target.parent.mkdir(parents=True, exist_ok=True)
    im.save(target)
    meta_p.write_text(json.dumps({"src": str(src), "H0": H0, "segs": segs, "crop": crop_box, "trim": trim_box}), encoding="utf-8")
    return target


def to_orig_frac(meta, y):
    """处理后图里的 y（px）→ 原页上的纵向比例。"""
    if meta.get("trim"):
        y += meta["trim"][1]
    if meta.get("crop"):
        y += meta["crop"][1]
    H0 = meta["H0"]
    for a, b in meta["segs"]:
        seg = (b - a) * H0
        if y <= seg:
            return a + y / H0
        y -= seg
    return 1.0


PARA_RE = re.compile(r"^\s*(\d+\s*[\.．、]|[（(]\s*\d+\s*[)）]|[一二三四五六七八九十]+\s*、|[①-⑳]|问\s|答\s|第\s*\d+\s*课|附录)")


def para_starts(ref, inv):
    """PDF 资料页里每个段落 / 条目开头那一行的上沿（原页比例）：编号 1. (1) 一、 ① 问 答 第X课 开头的行。"""
    if not isinstance(ref, str) or ":" not in ref or not ref.startswith("D") or not inv:
        return []
    did, pg = ref.split(":")
    doc = next((d for d in inv["docs"] if d["id"] == did), None)
    if not doc or doc.get("kind") == "image" or not str(doc.get("file", "")).lower().endswith(".pdf"):
        return []
    alt = compat.text_lines_bbox(doc["file"], int(pg))   # 没有 pdftotext 时：pypdfium2 按字符行近似
    if alt is not None:
        ph, rows = alt
        return [y / ph for y, text in rows if PARA_RE.match(text)]
    try:
        xml = subprocess.run(["pdftotext", "-f", pg, "-l", pg, "-bbox-layout", doc["file"], "-"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout
    except Exception:
        return []
    m = re.search(r'<page width="([\d.]+)" height="([\d.]+)"', xml)
    if not m:
        return []
    ph = float(m.group(2))
    out = []
    for lm in re.finditer(r'<line xMin="[\d.]+" yMin="([\d.]+)"[^>]*>(.*?)</line>', xml, re.S):
        text = "".join(re.findall(r">([^<]*)</word>", lm.group(2)))
        if PARA_RE.match(text):
            out.append(float(lm.group(1)) / ph)
    return out


def split_columns(path, n, root):
    """长截图拆成 n 栏：在目标切点附近找最"空"的一行下刀，避免切到字。"""
    im = Image.open(path).convert("RGB")
    g = im.convert("L")
    w, h = im.size
    cuts = [0]
    for i in range(1, n):
        target = round(h * i / n)
        best, best_score = target, None
        for y in range(max(1, target - h // (n * 6)), min(h - 1, target + h // (n * 6))):
            row = g.crop((0, y, w, y + 1))
            lo, hi = row.getextrema()
            score = hi - lo  # 越接近 0 越像空行 / 分隔线
            if best_score is None or score < best_score or (score == best_score and abs(y - target) < abs(best - target)):
                best, best_score = y, score
        cuts.append(best)
    cuts.append(h)
    out = []
    for i in range(n):
        p = Path(root) / "_cache" / f"{path.stem}-{int(os.path.getmtime(path))}-col{i + 1}of{n}.png"
        im.crop((0, cuts[i], w, cuts[i + 1])).save(p)
        out.append(p)
    return out


def uri(p):
    return Path(p).resolve().as_uri()


def img_size(p):
    with Image.open(p) as im:
        return im.size


# ---------------------------------------------------------------- 背景（大字报）
def torn_paper_svg(w, h, seed=3, color="#fffdf7"):
    import random
    rnd = random.Random(seed)
    pts = []
    for x in range(0, w + 1, 24):
        pts.append((x, rnd.uniform(0, 18)))
    for y in range(0, h + 1, 24):
        pts.append((w - rnd.uniform(0, 14), y))
    for x in range(w, -1, -24):
        pts.append((x, h - rnd.uniform(0, 18)))
    for y in range(h, -1, -24):
        pts.append((rnd.uniform(0, 14), y))
    d = "M" + " L".join(f"{x:.0f},{y:.0f}" for x, y in pts) + " Z"
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="position:absolute;inset:0;'
            f'filter:drop-shadow(0 6px 14px rgba(0,0,0,.12))"><path d="{d}" fill="{color}"/></svg>')


NOISE = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='300' height='300'>"
         "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/>"
         "<feColorMatrix values='0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 .09 0'/></filter>"
         "<rect width='300' height='300' filter='url(%23n)'/></svg>\")")


def poster_bg(kind, accent):
    """返回 (body 背景 CSS, 额外 HTML)。"""
    grid = lambda c, s, lw=1.6: (f"background-color:#fff;background-image:linear-gradient({c} {lw}px,transparent {lw}px),"
                                 f"linear-gradient(90deg,{c} {lw}px,transparent {lw}px);background-size:{s}px {s}px;")
    k = kind or "grid"
    if k == "grid":        # 浅青方格本
        return grid("#d9ece8", 62), ""
    if k == "finegrid":    # 细灰小方格
        return grid("#ececec", 26, 1.2), ""
    if k == "dots":        # 点阵本
        return ("background-color:#fffefb;background-image:radial-gradient(#d4d0c8 2.2px,transparent 2.6px);"
                "background-size:44px 44px;"), ""
    if k == "dotgrid":     # 白底细点阵（7352 / 7355）
        return ("background-color:#fff;background-image:radial-gradient(#d2d2d2 2.4px,transparent 2.8px);"
                "background-size:34px 34px;background-position:17px 17px;"), ""
    if k == "ivory":       # 米白纯色（7353）
        return "background:#fcf8eb;", ""
    if k == "plain":
        return "background:#fff;", ""
    if k == "mint":        # 浅绿纯色（7410）
        return "background:#e6fbd9;", ""
    if k == "cream":
        return "background:#fbf6ea;", '<div class="quote q1">“</div>'
    if k == "noise":       # 磨砂浅灰
        return f"background:#eceff1 {NOISE};", ""
    if k == "lined":       # 横线本
        return ("background-color:#fffdf8;background-image:linear-gradient(transparent 94px,#e3e6ee 94px,#e3e6ee 96px);"
                "background-size:100% 96px;background-position:0 40px;"), '<div class="margin-line"></div>'
    if k == "yellow":      # 几何：亮黄底 + 粉色引号
        return "background:#ffe352;", '<div class="quote q2">”</div>'
    if k == "pinkmist":    # 弥散粉
        return ("background:radial-gradient(60% 45% at 30% 85%,#ffc7d3 0,transparent 70%),"
                "radial-gradient(50% 40% at 85% 15%,#ffe0e6 0,transparent 70%),#fff7f8;"), ""
    if k == "memo":        # 备忘录
        return ("background-color:#fff;background-image:radial-gradient(#e2e2e2 2px,transparent 2.4px);background-size:40px 40px;"), \
            '<div class="memo-bar"><span>‹ 备忘录</span><span>⋯</span></div>'
    if k == "paper":       # 撕纸贴在方格上
        return grid("#d6e6f0", 56), torn_paper_svg(1060, 1180) .replace("position:absolute;inset:0;", "position:absolute;left:91px;top:238px;")
    if k == "circle":      # 大色圆
        return "background:#fff;", f'<div class="bigcircle" style="background:{accent}"></div>'
    raise SystemExit(f"❌ 大字报背景没有 {kind}，可选 grid finegrid dots dotgrid ivory plain mint cream noise lined yellow pinkmist memo paper circle")


# ---------------------------------------------------------------- 各类型 → HTML
def header_html(spec, size=96, sub_size=46):
    t = spec.get("title")
    if not t:
        return ""
    sub = spec.get("sub")
    f = font_css(spec.get("font", "song"))
    sub_html = (f'<div class="fit sub" data-max="{spec.get("sub_size", sub_size)}" style="font-family:{font_css(spec.get("sub_font", "song"))};'
                f'color:{COLORS.get(spec.get("sub_color", "blue"), spec.get("sub_color", "blue"))}">{md(sub)}</div>') if sub else ""
    return (f'<header><div class="fit title" data-max="{spec.get("title_size", size)}" style="font-family:{f}">{md(t)}</div>'
            f'{sub_html}</header>')


def t_collage(spec, ctx):
    pages = spec["pages"]
    n = len(pages)
    cols, rows = spec.get("grid") or {4: (2, 2), 9: (3, 3), 16: (4, 4), 2: (2, 1), 6: (3, 2), 8: (4, 2), 12: (4, 3)}.get(n, (3, 3))
    gap = spec.get("gap", 6)
    cells = []
    for ref in pages:
        p = prep(ctx["root"], ref, spec.get("crop"), spec.get("cut"), True, ctx["inv"])
        cells.append(f'<div class="cell"><img src="{uri(p)}"></div>')
    return f"""<style>
    body{{background:{spec.get('bg', '#d9d9d9')}}}
    .grid{{position:absolute;inset:0;display:grid;grid-template-columns:repeat({cols},1fr);grid-template-rows:repeat({rows},1fr);gap:{gap}px}}
    .cell{{background:#fff;overflow:hidden}}
    .cell img{{width:100%;height:100%;object-fit:cover;object-position:top center;display:block}}
    </style><div class="grid">{''.join(cells)}</div>"""


def line_items(lines, default_size):
    out = []
    for ln in lines:
        if isinstance(ln, str):
            ln = {"t": ln}
        out.append((ln["t"], ln.get("size", default_size), ln.get("font"), ln.get("gap")))
    return out


def t_product(spec, ctx):
    bg = spec.get("bg")
    bg_html = ""
    if isinstance(bg, list):
        # 资料做底：4 拼 / 9 拼（比单页更显“东西多”）
        n = len(bg)
        cols, rows = spec.get("grid") or {4: (2, 2), 9: (3, 3), 6: (3, 2), 16: (4, 4)}.get(n, (3, 3))
        cells = "".join(f'<div class="cell"><img src="{uri(prep(ctx["root"], r, None, spec.get("cut"), True, ctx["inv"]))}"></div>' for r in bg)
        bg_html = (f'<div class="bggrid" style="grid-template-columns:repeat({cols},1fr);grid-template-rows:repeat({rows},1fr)">{cells}</div>'
                   f'<div class="veil" style="opacity:{spec.get("veil", 0.5)}"></div>')
    elif bg:
        # 单页做底：一般是目录页，蒙版要淡，目录字能看清
        p = prep(ctx["root"], bg, spec.get("crop"), spec.get("cut"), True, ctx["inv"])
        bg_html = f'<img class="bgimg" src="{uri(p)}"><div class="veil" style="opacity:{spec.get("veil", 0.4)}"></div>'
    f = spec.get("font", "song")
    rows = []
    for t, size, lf, gap in line_items(spec["lines"], spec.get("size", 130)):
        rows.append(f'<div class="fit pl" data-max="{size}" style="font-family:{font_css(lf or f)};'
                    f'margin:{gap if gap is not None else spec.get("gap", 34)}px 0">{md(t)}</div>')
    return f"""<style>
    body{{background:{spec.get('bg_color', '#fff')}}}
    .bgimg{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:top center}}
    .veil{{position:absolute;inset:0;background:#fff}}
    .bggrid{{position:absolute;inset:0;display:grid;gap:6px;background:#d9d9d9}}
    .bggrid .cell{{background:#fff;overflow:hidden}}
    .bggrid img{{width:100%;height:100%;object-fit:cover;object-position:top center;display:block}}
    .stack{{position:absolute;left:0;right:0;top:{spec.get('top', 0)}px;bottom:0;display:flex;flex-direction:column;
           align-items:center;justify-content:{spec.get('valign', 'center')};text-align:center;color:{COLORS['ink']}}}
    .pl{{letter-spacing:.02em}}
    .halo .pl{{text-shadow:0 0 .06em #fff,0 0 .12em #fff,0 0 .22em #fff,0 0 .35em rgba(255,255,255,.9)}}
    .halo .pl [class*="box-"],.halo .pl [class*="full-"]{{text-shadow:none}}
    </style>{bg_html}<div class="stack{' halo' if bg else ''}" data-fitw="{W - 2 * spec.get('margin', 70)}">{''.join(rows)}</div>"""


def t_poster(spec, ctx):
    accent = spec.get("accent", "#e46370")
    bgcss, extra = poster_bg(spec.get("bg", "grid"), accent)
    f = spec.get("font", "hei")
    circle = spec.get("bg") == "circle"
    align = spec.get("align", "center" if circle else "left")
    margin = spec.get("margin", 96 if not circle else 230)
    rows = []
    for t, size, lf, gap in line_items(spec["lines"], spec.get("size", 150)):
        rows.append(f'<div class="pl" data-max="{size}" style="font-family:{font_css(lf or f)}">{md(t)}</div>')
    loop = ""
    if spec.get("deco") == "loop":   # 红笔大圈（7321 那种），两段弧留缺口
        loop = f"""<svg class="loop" viewBox="0 0 1242 1656"><g fill="none" stroke="{COLORS['red']}" stroke-width="22" stroke-linecap="round">
        <path d="M 640 360 C 380 300, 40 380, -40 640"/><path d="M 700 470 C 1000 470, 1260 560, 1290 640"/>
        <path d="M -60 1120 C 120 1330, 620 1330, 1300 1060"/></g></svg>"""
    if spec.get("deco") == "ring":   # 红笔一整圈（7399）：闭合的斜椭圆，起笔处甩出一条尾巴
        loop = """<svg class="loop" viewBox="0 0 1242 1656"><g fill="none" stroke="#c4281f" stroke-width="26" stroke-linecap="round" stroke-linejoin="round">
        <path d="M 170 530 C 300 440, 520 380, 700 330 C 560 380, 300 450, 200 500 C -40 620, -60 900, 60 1060
                 C 220 1260, 640 1250, 900 1130 C 1180 1000, 1290 760, 1180 560 C 1080 380, 800 330, 560 372 C 400 400, 250 450, 160 510"/></g></svg>"""
    v = spec.get("valign", "center")
    return f"""<style>
    body{{{bgcss}}}
    .quote{{position:absolute;font-family:'Songti SC','STSong','SimSun',serif;font-weight:900;line-height:1}}
    .q1{{left:80px;top:120px;font-size:200px;color:#ead9b8}}
    .q2{{right:70px;bottom:-60px;font-size:520px;color:#f59ad6}}
    .margin-line{{position:absolute;left:120px;top:0;bottom:0;width:3px;background:#f4b9b9}}
    .memo-bar{{position:absolute;left:44px;right:44px;top:40px;display:flex;justify-content:space-between;
               color:#e6a400;font:500 40px 'PingFang SC','Microsoft YaHei',sans-serif}}
    .bigcircle{{position:absolute;left:50%;top:50%;width:1180px;height:1180px;transform:translate(-50%,-50%);border-radius:50%}}
    .loop{{position:absolute;inset:0;width:100%;height:100%}}
    .stack{{position:absolute;left:{margin}px;right:{margin}px;top:{spec.get('top', 0)}px;bottom:{spec.get('bottom', 0)}px;
           display:flex;flex-direction:column;justify-content:{v};align-items:{'center' if align == 'center' else 'flex-start'};
           text-align:{align};color:{'#fff' if circle else COLORS['ink']}}}
    .pl{{white-space:nowrap;line-height:1.18;margin:{spec.get('line_gap', 26)}px 0;letter-spacing:.01em}}
    .poster [class*="bar-"]{{margin-left:-{margin}px;padding-left:{margin}px}}
    </style>{extra}{loop}<div class="stack poster" data-fitw="{W - 2 * margin}">{''.join(rows)}</div>"""


def safe_cuts(path, starts=()):
    """资料图里可以下刀的位置：整行纯白的空隙（行间 / 段间），返回 [(中线比例, 空隙高度px)]。
    浅色底框（提醒框、表格）里的行不算空白，所以不会切进框里、也不会切到字或图。"""
    im = Image.open(path).convert("L")
    w, h = im.size
    px = im.load()
    step = max(1, w // 600)
    mp = Path(path).with_suffix(".json")
    meta = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else None
    out, start = [], None
    for y in range(h):
        blank = sum(1 for x in range(0, w, step) if px[x, y] < 250) < 2
        if blank and start is None:
            start = y
        elif not blank and start is not None:
            if y - start >= 8 and start > 0:
                para = 0
                if starts and meta:
                    f = to_orig_frac(meta, y)          # 空隙下面那一行在原页的位置
                    para = int(any(abs(f - t) < 0.008 for t in starts))
                out.append((round((start + y) / 2 / h, 5), y - start, para))
            start = None
    return out


def page_mode(spec):
    """page 的展示方式：raw = 原样导出整页（A4 比例，不套 3:4）；其余为 3:4 画布。"""
    fit = spec.get("fit", "auto")
    if fit == "auto":
        fit = "raw" if not spec.get("crop") and not spec.get("title") else "width"
    return fit


def page_size(spec, ctx):
    """raw 模式的画布尺寸：宽 W，高按资料页自身比例。"""
    if spec.get("type") != "page" or page_mode(spec) != "raw":
        return None
    p = prep(ctx["root"], spec["ref"], None, spec.get("cut"), spec.get("trim", False), ctx["inv"])
    iw, ih = img_size(p)
    return W, round(W * ih / iw)


def t_page(spec, ctx):
    """资料页 / 目录页直出。
    默认 fit=raw：就像从 PDF 里截一整页——按资料页自己的比例（A4）原样导出，2 倍清晰度，不加画布、不加任何装饰。
    只有用 crop 取局部、或加了 title 时才放进 3:4 画布：width（铺满宽度，过长从底部裁）/ center / contain。"""
    fit = page_mode(spec)
    if fit == "raw" and spec.get("frame"):
        # 整篇统一边框（如笔记里封面、目录、资料页都套蓝框）：画布尺寸不变（仍是资料页比例），
        # 资料页裁掉上下页边距 / 页码和少量左右白边，按框内比例取景、等比放进框里——不拉伸、不缩小内容
        fw = spec.get("frame_w", 20)
        gap = spec.get("frame_gap", 14)
        p0 = prep(ctx["root"], spec["ref"], None, spec.get("cut"), False, ctx["inv"])
        iw, ih = img_size(p0)
        inner = (H - 2 * (fw + gap)) / (W - 2 * (fw + gap))
        y0, y1 = spec.get("frame_y", [0.025, 0.962])
        ch = (y1 - y0) * ih
        cw = ch / inner
        if cw > iw:                       # 页面不够宽：保留全宽，从底部少取一点
            cw, y1 = iw, y0 + iw * inner / ih
        x0 = (1 - cw / iw) / 2
        p = prep(ctx["root"], spec["ref"], [x0, y0, 1 - x0, y1], spec.get("cut"), False, ctx["inv"])
        col = HL.get(spec["frame"], spec["frame"])
        return f"""<style>body{{background:#fff}}
    .fr{{position:absolute;inset:0;border:{fw}px solid {col};box-sizing:border-box;z-index:5;pointer-events:none}}
    .raw{{position:absolute;left:{fw + gap}px;top:{fw + gap}px;width:{W - 2 * (fw + gap)}px;height:{H - 2 * (fw + gap)}px;
          object-fit:cover;display:block}}</style><img class="raw" src="{uri(p)}"><div class="fr"></div>"""
    if fit == "raw":
        p = prep(ctx["root"], spec["ref"], None, spec.get("cut"), spec.get("trim", False), ctx["inv"])
        return f"""<style>body{{background:#fff}}
    .raw{{position:absolute;inset:0;width:100%;height:100%;display:block}}</style><img class="raw" src="{uri(p)}">"""
    p = prep(ctx["root"], spec["ref"], spec.get("crop"), spec.get("cut"), spec.get("trim", True), ctx["inv"])
    iw, ih = img_size(p)
    cuts = ";".join(f"{c},{r},{q}" for c, r, q in safe_cuts(p, para_starts(spec["ref"], ctx["inv"])))
    pad = spec.get("pad", 34)
    hdr = header_html(spec)
    top_pad = spec.get("top_pad", pad)
    # 绝不拉伸 / 压缩：width、center 保持原比例、放不下就从底部裁掉（flex:none 防止被 flex 容器压扁）；contain 等比缩小整块放下
    img_css = {"width": "width:100%;height:auto;flex:none;", "center": "width:100%;height:auto;flex:none;",
               "contain": "max-width:100%;max-height:100%;object-fit:contain;"}[fit]
    if spec.get("shadow"):
        img_css += "box-shadow:0 6px 24px rgba(0,0,0,.12);"
    just = "center" if fit in ("center", "contain") else "flex-start"
    body = (f'<img src="{uri(p)}">' if fit == "contain" else
            f'<div class="clip" data-ratio="{ih / iw:.5f}" data-cuts="{cuts}"><img src="{uri(p)}"></div>')
    frame, band = spec.get("frame"), spec.get("band")
    fw = spec.get("frame_w", 20) if frame else 0
    frame_html = (f'<div class="frame" style="border:{fw}px solid {HL.get(frame, frame)}"></div>' if frame else "")
    band_css = (f"header .title{{background:{HL.get(band, band)};padding:.12em .4em;display:inline-block}}" if band else "")
    return f"""<style>
    body{{background:{spec.get('bg', '#fff')};display:flex;flex-direction:column;{'padding:%spx;box-sizing:border-box;' % fw if fw else ''}}}
    .frame{{position:absolute;inset:0;z-index:5;pointer-events:none}}
    {band_css}
    header{{padding:{spec.get('header_pad', 48)}px {50 if not band else 24}px 10px;text-align:center}}
    .sub{{margin-top:12px}}
    .area{{flex:1;min-height:0;padding:{top_pad}px {pad}px {pad}px;display:flex;flex-direction:column;align-items:center;
           justify-content:{just};overflow:hidden}}
    .area img{{{img_css}display:block}}
    .clip{{width:100%;overflow:hidden;flex:none}}
    </style>{frame_html}{hdr}<div class="area" data-bottom="{spec.get('bottom_pad', pad + 20)}">{body}</div>"""


def t_firstpage(spec, ctx):
    """资料首页 + 顶部醒目大标题：cut 删掉原标题和引言，内容紧接在大标题下面。"""
    spec = dict(spec)
    spec.setdefault("pad", 24)
    spec.setdefault("top_pad", 8)
    spec.setdefault("header_pad", 44)
    return t_page(spec, ctx)


PHOTO_TEXT = {   # 实拍照片上的大字（7347 / 7348 / 7354）：底层描边 + 上层填色叠在一起
    "stroke": ("color:#111;-webkit-text-stroke:.03em #111;", "color:#fff;-webkit-text-stroke:.2em #fff;text-shadow:0 .04em .12em rgba(0,0,0,.25);"),
    "bluebox": ("color:#fff;", "color:#3f6fdc;-webkit-text-stroke:.2em #3f6fdc;text-shadow:0 0 .18em rgba(70,120,235,.85);"),
}


def t_photo(spec, ctx):
    """实拍照片（如教材封面照）做底 + 描边大字，可加成绩表。src 相对资料包输出目录；照片等比铺满，不拉伸。"""
    src = Path(ctx["root"]) / spec["src"]
    if not src.exists():
        raise SystemExit(f"❌ 找不到照片 {src}")
    style = spec.get("style", "stroke")
    fill, stroke = PHOTO_TEXT[style]
    f = font_css(spec.get("font", "hei"), ctx["style"].get("hand", "09"))
    rows = []
    for t, size, lf, gap in line_items(spec["lines"], spec.get("size", 150)):
        ff = font_css(lf, ctx["style"].get("hand", "09")) if lf else f
        rows.append(f'<div class="fit pl" data-max="{size}" style="font-family:{ff};margin:{gap if gap is not None else spec.get("gap", 10)}px 0">'
                    f'<span class="sw"><span class="s1" style="{stroke}">{md(t)}</span><span class="s2" style="{fill}">{md(t)}</span></span></div>')
    table = ""
    if spec.get("table"):
        trs = "".join(f'<tr><td>{md(a)}</td><td class="v{" red" if i == 0 else ""}">{md(b)}</td></tr>'
                      for i, (a, b) in enumerate(spec["table"]))
        table = f'<table class="score" style="top:{spec.get("table_top", 1000)}px">{trs}</table>'
    return f"""<style>
    body{{background:#ddd}}
    .ph{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:{spec.get('pos', 'center top')};
         transform:scale({spec.get('zoom', 1)});transform-origin:{spec.get('origin', 'center top')}}}
    .stack{{position:absolute;left:0;right:0;top:{spec.get('top', 640)}px;display:flex;flex-direction:column;align-items:center;text-align:center}}
    .pl{{line-height:1.2;letter-spacing:.02em}}
    .sw{{display:inline-grid}} .sw>span{{grid-area:1/1;white-space:nowrap}}
    .score{{position:absolute;left:50%;transform:translateX(-50%);border-collapse:collapse;font:600 {spec.get('table_size', 70)}px 'PingFang SC','Microsoft YaHei',sans-serif;color:#111;
            box-shadow:0 6px 22px rgba(0,0,0,.18)}}
    .score td{{border:3px solid #2a2a2a;padding:22px 40px;white-space:nowrap;background:#fff;text-align:center;min-width:250px}}
    .score tr:first-child td{{background:#fbe3c8}}
    .score td.v{{font-size:1.45em;line-height:1;padding:12px 40px;min-width:300px}} .score td.v.red{{color:#d8342a}}
    </style><img class="ph" src="{uri(src)}"><div class="stack" data-fitw="{W - 2 * spec.get('margin', 60)}">{''.join(rows)}</div>{table}"""


def t_shot(spec, ctx):
    """截图（访达 / 百度网盘）放进 3:4：src 可以是一张或多张（上下叠放）；每张可裁剪、可拆成几栏；顶部可加标题。"""
    srcs = spec["src"] if isinstance(spec["src"], list) else [spec["src"]]
    rows = []
    for item in srcs:
        item = {"src": item} if isinstance(item, str) else item
        src = Path(item["src"]).expanduser()
        src = src if src.is_absolute() else Path(ctx["root"]) / src
        p = prep(ctx["root"], str(src), item.get("crop", spec.get("crop")), None, item.get("trim", False), ctx["inv"])
        cols = item.get("cols", spec.get("cols", 1))
        parts = split_columns(p, cols, ctx["root"]) if cols > 1 else [p]
        rows.append('<div class="shotrow">' + "".join(f'<img src="{uri(x)}">' for x in parts) + "</div>")
    hdr = header_html(spec)
    pad = spec.get("pad", 30)
    gap = spec.get("col_gap", 14)
    shadow = "box-shadow:0 10px 34px rgba(0,0,0,.16);border-radius:14px;" if spec.get("frame", "shadow") == "shadow" else ""
    return f"""<style>
    body{{background:{spec.get('bg', '#fff')};display:flex;flex-direction:column}}
    header{{padding:{spec.get('header_pad', 46)}px 44px 6px;text-align:center}}
    .sub{{margin-top:10px}}
    .area{{flex:1;min-height:0;padding:{spec.get('top_pad', 26)}px {pad}px {pad}px;display:flex;flex-direction:column;
           align-items:center;justify-content:{spec.get('valign', 'flex-start')};gap:{spec.get('row_gap', 26)}px}}
    .shotwrap{{display:contents}}
    .shotrow{{display:flex;gap:{gap}px;align-items:flex-start}}
    .shotrow img{{display:block;{shadow}}}
    </style>{hdr}<div class="area shotarea" data-gap="{gap}" data-rowgap="{spec.get('row_gap', 26)}" data-align="{spec.get('align', 'flex-start')}">{''.join(rows)}</div>"""


ICONS = {
    "dir": '<svg viewBox="0 0 40 32"><path d="M2 5a3 3 0 0 1 3-3h10l4 4h16a3 3 0 0 1 3 3v18a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3z" fill="#f7c143"/><path d="M2 11h36v16a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3z" fill="#fcd25c"/></svg>',
    "pdf": '<svg viewBox="0 0 32 40"><path d="M3 1h18l9 9v27a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2z" fill="#fff" stroke="#d9d9d9"/><path d="M21 1v9h9" fill="#eee"/><rect x="0" y="20" width="24" height="12" rx="2" fill="#e5412f"/><text x="12" y="29.5" font-size="8.5" font-family="Arial" font-weight="700" fill="#fff" text-anchor="middle">PDF</text></svg>',
    "doc": '<svg viewBox="0 0 32 40"><path d="M3 1h18l9 9v27a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2z" fill="#fff" stroke="#d9d9d9"/><rect x="0" y="20" width="24" height="12" rx="2" fill="#2b6fd6"/><text x="12" y="29.5" font-size="8.5" font-family="Arial" font-weight="700" fill="#fff" text-anchor="middle">DOC</text></svg>',
    "ppt": '<svg viewBox="0 0 32 40"><path d="M3 1h18l9 9v27a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2z" fill="#fff" stroke="#d9d9d9"/><rect x="0" y="20" width="24" height="12" rx="2" fill="#e8742a"/><text x="12" y="29.5" font-size="8.5" font-family="Arial" font-weight="700" fill="#fff" text-anchor="middle">PPT</text></svg>',
    "img": '<svg viewBox="0 0 32 40"><path d="M3 1h18l9 9v27a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2z" fill="#fff" stroke="#d9d9d9"/><rect x="0" y="20" width="24" height="12" rx="2" fill="#2fa86b"/><text x="12" y="29.5" font-size="8.5" font-family="Arial" font-weight="700" fill="#fff" text-anchor="middle">IMG</text></svg>',
}


def file_kind(name, is_dir):
    if is_dir:
        return "dir"
    ext = Path(name).suffix.lower()
    return {".pdf": "pdf", ".doc": "doc", ".docx": "doc", ".wps": "doc", ".ppt": "ppt", ".pptx": "ppt",
            ".png": "img", ".jpg": "img", ".jpeg": "img"}.get(ext, "doc")


def t_filelist(spec, ctx):
    """真实文件夹 → 文件列表图（名字、页数都是真的）。items 可手写覆盖。"""
    inv = ctx["inv"]
    pages = {d["src"]: d["pages"] for d in inv["docs"]}
    if "items" in spec:
        items = [{"name": x, "dir": x.endswith("/"), "depth": 1} if isinstance(x, str) else x for x in spec["items"]]
    else:
        depth = spec.get("depth", 1)
        hide = set(spec.get("hide", []))
        items = [x for x in inv["tree"] if 1 <= x["depth"] <= depth and x["name"] not in hide
                 and not any(h in x["name"] for h in spec.get("hide_contains", []))
                 and not (is_ad(x["name"]) and not spec.get("keep_ads"))]
    show_pages = spec.get("show_pages", True)
    show_ext = spec.get("show_ext", True)
    rows = []
    for it in items:
        name = it["name"].rstrip("/") if show_ext or it.get("dir") else Path(it["name"]).stem
        pg = pages.get(it.get("path", ""))
        meta = f'<span class="meta">{pg}页</span>' if show_pages and pg else ""
        indent = (it.get("depth", 1) - 1) * 1.4
        rows.append(f'<div class="fr" style="padding-left:{indent}em"><i>{ICONS[file_kind(it["name"], it.get("dir"))]}</i>'
                    f'<span class="nm">{html.escape(name)}</span>{meta}</div>')
    cols = spec.get("cols", 1 if len(rows) <= 22 else 2)
    hdr = header_html(spec)
    return f"""<style>
    body{{background:#fff;display:flex;flex-direction:column}}
    header{{padding:46px 44px 4px;text-align:center}}
    .sub{{margin-top:10px}}
    .list{{flex:1;min-height:0;margin:{spec.get('top_pad', 26)}px 40px 40px;columns:{cols};column-gap:34px;column-fill:auto;
           font-family:{BODY_FONT};color:#333;overflow:hidden}}
    .fr{{display:flex;align-items:center;gap:.55em;break-inside:avoid;height:2.3em;border-bottom:1px solid #f0f0f0;white-space:nowrap}}
    .fr i{{flex:none;width:1.25em;height:1.25em;display:flex}} .fr svg{{width:100%;height:100%}}
    .nm{{overflow:hidden;text-overflow:ellipsis;flex:1}}
    .meta{{color:#9aa0a8;font-size:.82em;flex:none}}
    </style>{hdr}<div class="list autofit" data-min="18" data-max="{spec.get('max_size', 40)}">{''.join(rows)}</div>"""


def t_toc(spec, ctx):
    """排版目录：标题 + 条目（"文字|页码" 自动加点线）。"""
    rows = []
    for it in spec["items"]:
        if isinstance(it, str) and it.startswith("## "):
            rows.append(f'<div class="sec">{md(it[3:])}</div>')
            continue
        text, _, pg = str(it).partition("|")
        lead = f'<span class="dots"></span><span class="pg">{html.escape(pg)}</span>' if pg else ""
        rows.append(f'<div class="ti">{"<span class=tt>" + md(text) + "</span>"}{lead}</div>')
    cols = spec.get("cols", 1)
    hdr = header_html(spec)
    return f"""<style>
    body{{background:{spec.get('bg', '#fff')};display:flex;flex-direction:column}}
    header{{padding:56px 44px 4px;text-align:center}}
    .sub{{margin-top:14px}}
    .list{{flex:1;min-height:0;margin:{spec.get('top_pad', 34)}px {spec.get('side', 70)}px 50px;columns:{cols};column-gap:40px;column-fill:auto;
           font-family:{font_css(spec.get('item_font', 'pf')) if spec.get('item_font') else BODY_FONT};color:#222;
           letter-spacing:{spec.get('spacing', '.08em')};overflow:hidden}}
    .ti{{display:flex;align-items:baseline;break-inside:avoid;line-height:1.75;white-space:nowrap}}
    .tt{{overflow:hidden;text-overflow:ellipsis}}
    .dots{{flex:1;border-bottom:2px dotted #bbb;margin:0 .3em;transform:translateY(-.25em)}}
    .pg{{color:#666;font-size:.9em}}
    .sec{{break-inside:avoid;break-after:avoid;margin:.5em 0 .2em;font-weight:700;color:{COLORS['blue']}}}
    </style>{hdr}<div class="list autofit" data-min="16" data-max="{spec.get('max_size', 52)}">{''.join(rows)}</div>"""


def body_html(text):
    out = []
    for raw in str(text).split("\n"):
        line = raw.rstrip()
        if not line.strip():
            out.append('<div class="gap"></div>')
        elif line.startswith("## "):
            out.append(f'<div class="sec">{md(line[3:])}</div>')
        elif line.startswith("# "):
            out.append(f'<div class="h">{md(line[2:])}</div>')
        elif line.startswith("> "):
            out.append(f'<div class="p ind">{md(line[2:])}</div>')
        else:
            out.append(f'<div class="p">{md(line)}</div>')
    return "".join(out)


def t_retype(spec, ctx):
    """资料精排：标题（黑+红）+ 正文（只排版、不改内容），字号自动撑满画面。"""
    cols = spec.get("cols", 1)
    hdr = header_html(spec, size=86)
    sec_bg = spec.get("sec_bg", "#e4f1d9")
    return f"""<style>
    body{{background:#fff;display:flex;flex-direction:column}}
    header{{padding:40px 40px 0;text-align:center}}
    .sub{{margin-top:8px}}
    .body{{flex:1;min-height:0;margin:{spec.get('top_pad', 22)}px 46px 40px;columns:{cols};column-gap:40px;column-fill:auto;
           font-family:{BODY_FONT};color:#222;line-height:1.72;overflow:hidden;text-align:justify}}
    .p{{margin:0}} .ind{{padding-left:2em}}
    .gap{{height:.45em}}
    .sec{{background:{sec_bg};text-align:center;font-weight:600;margin:.35em 0;padding:.05em 0;break-after:avoid}}
    .h{{text-align:center;color:{COLORS['blue']};font-weight:600;break-after:avoid}}
    .body .blue{{font-weight:500}}
    </style>{hdr}<div class="body autofit" data-min="18" data-max="{spec.get('max_size', 40)}">{body_html(spec['body'])}</div>"""


def subst(obj, vars_):
    """模板变量：字符串里的 $名字 换成 vars 里的值（整串就是 $名字 时可换成列表 / 数字）。"""
    if isinstance(obj, str):
        if obj.startswith("$") and obj[1:] in vars_:
            return vars_[obj[1:]]
        for k, v in vars_.items():
            obj = obj.replace("$" + k, str(v))
        return obj
    if isinstance(obj, list):
        return [subst(x, vars_) for x in obj]
    if isinstance(obj, dict):
        return {k: subst(v, vars_) for k, v in obj.items()}
    return obj


def load_template(spec):
    if not spec.get("template"):
        return spec
    tdir = SKILL / "assets" / "templates"
    tp = tdir / f"{spec['template']}.json"
    if tp.exists():
        tpl = json.loads(tp.read_text(encoding="utf-8"))
    else:   # 按模板里的 "name"（中文名）找
        tpl = next((t for t in (json.loads(f.read_text(encoding="utf-8")) for f in sorted(tdir.glob("*.json")))
                    if t.get("name") == spec["template"]), None)
        if tpl is None:
            raise SystemExit(f"❌ 没有模板 {spec['template']}（ls {tdir}）")
    merged = {k: v for k, v in tpl.items() if not k.startswith("_") and k not in ("name", "参考图", "说明", "变量")}
    merged.update({k: v for k, v in spec.items() if k not in ("template", "vars")})
    return subst(merged, spec.get("vars", {}))


def t_free(spec, ctx):
    """自由排版（对标复刻用）：按坐标摆放文字 / 资料图 / 截图 / 色块。坐标单位 CSS px，画布 1242×1656。"""
    spec = load_template(spec)
    bg = spec.get("bg", "#fff")
    extra = ""
    if isinstance(bg, dict):           # 资料页做底 + 白色蒙版
        p = prep(ctx["root"], bg["ref"], bg.get("crop"), bg.get("cut"), True, ctx["inv"])
        extra = (f'<img class="bgimg" src="{uri(p)}"><div class="veil" style="opacity:{bg.get("veil", 0.55)};'
                 f'background:{bg.get("veil_color", "#fff")}"></div>')
        bgcss = "background:#fff;"
    elif bg.startswith("#") or bg.startswith("rgb"):
        bgcss = f"background:{bg};"
    else:
        bgcss, extra = poster_bg(bg, spec.get("accent", "#e46370"))
    els = []
    for i, e in enumerate(spec.get("elements", [])):
        k = e.get("kind", "text")
        x, y = e.get("x", 0), e.get("y", 0)
        rot = f"transform:rotate({e['rot']}deg);" if e.get("rot") else ""
        z = f"z-index:{e.get('z', i + 1)};"
        if k == "text":
            w = e.get("w", W - x - 40)
            color = COLORS.get(e.get("color", "ink"), e.get("color", "ink"))
            align = e.get("align", "left")
            inner = f'<div class="fit" data-max="{e.get("size", 80)}">{md(e["t"])}</div>' if e.get("fit", True) and "\n" not in str(e["t"]) \
                else f'<div style="font-size:{e.get("size", 80)}px">{md(e["t"])}</div>'
            hand = font_css(e.get("font", "hei"), ctx["style"].get("hand", "09"))
            els.append(f'<div class="el fitbox" style="left:{x}px;top:{y}px;width:{w}px;text-align:{align};color:{color};'
                       f'font-family:{hand};line-height:{e.get("line", 1.25)};letter-spacing:{e.get("spacing", "0")};{rot}{z}">{inner}</div>')
        elif k in ("img", "shot"):
            p = prep(ctx["root"], e.get("ref") or e.get("src"), e.get("crop"), e.get("cut"), e.get("trim", k == "img"), ctx["inv"])
            w, h = e.get("w", 600), e.get("h")
            fit = e.get("fit", "cover")
            sty = (f"left:{x}px;top:{y}px;width:{w}px;{'height:%spx;' % h if h else ''}"
                   f"border-radius:{e.get('radius', 0)}px;{rot}{z}"
                   f"{'box-shadow:0 8px 28px rgba(0,0,0,.16);' if e.get('shadow') else ''}"
                   f"{'border:%spx solid %s;' % (e['border'], e.get('border_color', '#fff')) if e.get('border') else ''}")
            els.append(f'<img class="el" src="{uri(p)}" style="{sty}object-fit:{fit};object-position:{e.get("pos", "top center")};'
                       f'opacity:{e.get("opacity", 1)}">')
        elif k in ("rect", "circle"):
            r = "50%" if k == "circle" else f"{e.get('radius', 0)}px"
            els.append(f'<div class="el" style="left:{x}px;top:{y}px;width:{e.get("w", 100)}px;height:{e.get("h", 100)}px;'
                       f'background:{HL.get(e.get("color"), BOX.get(e.get("color"), e.get("color", "#eee")))};border-radius:{r};'
                       f'opacity:{e.get("opacity", 1)};{rot}{z}"></div>')
        else:
            raise SystemExit(f"❌ free 元素 kind 只能是 text / img / shot / rect / circle，不是 {k}")
    return f"""<style>
    body{{{bgcss}}}
    .bgimg{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:top center}}
    .veil{{position:absolute;inset:0}}
    .el{{position:absolute;display:block}}
    .quote{{position:absolute;font-family:'Songti SC','STSong','SimSun',serif;font-weight:900;line-height:1}}
    .q1{{left:80px;top:120px;font-size:200px;color:#ead9b8}} .q2{{right:70px;bottom:-60px;font-size:520px;color:#f59ad6}}
    .margin-line{{position:absolute;left:120px;top:0;bottom:0;width:3px;background:#f4b9b9}}
    .memo-bar{{position:absolute;left:44px;right:44px;top:40px;display:flex;justify-content:space-between;color:#e6a400;font:500 40px 'PingFang SC','Microsoft YaHei',sans-serif}}
    .bigcircle{{position:absolute;left:50%;top:50%;width:1180px;height:1180px;transform:translate(-50%,-50%);border-radius:50%}}
    </style>{extra}{''.join(els)}"""


def compare(ref, ours, out):
    """对标图和我们的图并排（同高），方便逐处对照。"""
    a, b = Image.open(ref).convert("RGB"), Image.open(ours).convert("RGB")
    h = 1200
    a = a.resize((round(a.width * h / a.height), h))
    b = b.resize((round(b.width * h / b.height), h))
    c = Image.new("RGB", (a.width + b.width + 30, h), (230, 60, 60))
    c.paste(a, (0, 0))
    c.paste(b, (a.width + 30, 0))
    c.save(out, quality=88)
    return out


TYPES = {"photo": t_photo, "collage": t_collage, "product": t_product, "poster": t_poster, "firstpage": t_firstpage, "free": t_free,
         "page": t_page, "shot": t_shot, "filelist": t_filelist, "toc": t_toc, "retype": t_retype}


# ---------------------------------------------------------------- 手写批注
def ann_html(anns, style):
    hand = style.get("hand", "09")
    out = []
    for a in anns:
        k = a.get("font", hand)
        fs = FONTS[k]
        size = a.get("size", 46)
        color = COLORS.get(a.get("color", "red"), a.get("color", "red"))
        cx, cy = a["_xy"]
        st = a.get("style", "plain")
        deco = ""
        if st == "hl":
            deco = (f"background:linear-gradient(transparent 50%,{HL.get(a.get('hl', 'yellow'))} 50%,"
                    f"{HL.get(a.get('hl', 'yellow'))} 92%,transparent 92%);padding:0 .15em;")
        elif st == "tag":
            deco = "background:#fffbe8;padding:.25em .55em;box-shadow:0 4px 12px rgba(0,0,0,.14);border-radius:4px;"
        elif st == "box":
            deco = f"border:3px solid {color};border-radius:.5em;padding:.1em .45em;"
        out.append(
            f'<div class="ann" style="left:{cx}px;top:{cy}px;transform:translate(-50%,-50%) rotate({a.get("rot", -3)}deg);'
            f'font-family:hand{k};font-size:{size}px;color:{color};letter-spacing:{fs["ls"]}px;'
            f'-webkit-text-stroke:{fs["sk"] * size / 30:.2f}px {color};{deco}">{md(a["t"])}</div>')
        if a.get("arrow"):  # 手绘箭头：从批注边缘指向目标点（比例坐标）
            tx, ty = a["arrow"][0] * W, a["arrow"][1] * H
            mx, my = (cx + tx) / 2 + (ty - cy) * 0.18, (cy + ty) / 2 - (tx - cx) * 0.18
            out.append(f'<svg class="arrow" viewBox="0 0 {W} {H}"><g fill="none" stroke="{color}" stroke-width="5" stroke-linecap="round">'
                       f'<path d="M{cx + (tx - cx) * 0.22:.0f},{cy + (ty - cy) * 0.22:.0f} Q{mx:.0f},{my:.0f} {tx:.0f},{ty:.0f}"/></g></svg>')
    return ('<style>.ann{position:absolute;white-space:nowrap;line-height:1.25;z-index:5}'
            '.arrow{position:absolute;inset:0;width:100%;height:100%;z-index:4}</style>' + "".join(out))


def ann_size(a):
    size = a.get("size", 46)
    lines = re.sub(r"\[([^\]]+)\]\{[^}]+\}|\*\*|__|~~|==", lambda m: m.group(1) or "", str(a["t"])).split("\n")
    w = max(len(x) for x in lines) * size * 0.98 + size * 0.8
    h = len(lines) * size * 1.3 + size * 0.5
    return w, h


def find_blank(png, anns, near=(0.72, 0.86)):
    """在已渲染的画面上找能放下每条批注的空白处（不压字），返回中心点（CSS px）。"""
    im = Image.open(png).convert("L").resize((W // 6, H // 6))
    ink = im.point(lambda v: 255 if v < 236 else 0).filter(ImageFilter.MaxFilter(5))
    gw, gh = ink.size
    px = ink.load()
    occ = [[1 if px[x, y] else 0 for x in range(gw)] for y in range(gh)]
    results = []
    for a in anns:
        if a.get("at", "auto") != "auto":
            fx, fy = a["at"]
            results.append((fx * W, fy * H))
            continue
        placed = None
        for shrink in (1.0, 0.88, 0.76):
            w, h = ann_size(a)
            bw, bh = int(w * shrink / 6) + 3, int(h * shrink / 6) + 3
            # 积分图
            S = [[0] * (gw + 1) for _ in range(gh + 1)]
            for y in range(gh):
                run_ = 0
                for x in range(gw):
                    run_ += occ[y][x]
                    S[y + 1][x + 1] = S[y][x + 1] + run_
            nx, ny = a.get("near", near)
            best = None
            for y in range(2, gh - bh - 2):
                for x in range(2, gw - bw - 2):
                    if S[y + bh][x + bw] - S[y][x + bw] - S[y + bh][x] + S[y][x] == 0:
                        cx, cy = (x + bw / 2) * 6, (y + bh / 2) * 6
                        dist = ((cx / W - nx) * 1.0) ** 2 + ((cy / H - ny) * 1.3) ** 2
                        if best is None or dist < best[0]:
                            best = (dist, cx, cy, x, y)
            if best:
                if shrink < 1:
                    a["size"] = round(a.get("size", 46) * shrink)
                placed = best
                break
        if not placed:
            print(f"   ⚠️ 批注「{a['t']}」找不到空白处，改成便签贴在 near 位置", file=sys.stderr)
            a["style"] = "tag"
            nx, ny = a.get("near", near)
            results.append((nx * W, ny * H))
            continue
        _, cx, cy, x, y = placed
        bw, bh = int(ann_size(a)[0] / 6) + 3, int(ann_size(a)[1] / 6) + 3
        for yy in range(max(0, y - 2), min(gh, y + bh + 2)):   # 占位，避免下一条叠上来
            for xx in range(max(0, x - 2), min(gw, x + bw + 2)):
                occ[yy][xx] = 1
        results.append((cx, cy))
    return results


# ---------------------------------------------------------------- 页面组装 + Chrome
FIT_JS = """
<script>
function fitWidth(){
  document.querySelectorAll('[data-fitw]').forEach(box=>{
    const maxw = +box.dataset.fitw;
    const kids = [...box.querySelectorAll('.pl, .fit')];
    const poster = box.classList.contains('poster');
    let k = 1;
    kids.forEach(el=>{ el.style.fontSize = el.dataset.max+'px'; el.style.display='inline-block'; el.style.whiteSpace='nowrap'; });
    if (poster) {  // 大字报：所有行同比缩放，保持字号层级
      kids.forEach(el=>{ k = Math.min(k, maxw / el.scrollWidth); });
      kids.forEach(el=>{ el.style.fontSize = (el.dataset.max*k)+'px'; });
      const stack = box; const avail = stack.clientHeight;  // 太高再整体缩
      if (stack.scrollHeight > avail) { const r = avail / stack.scrollHeight;
        kids.forEach(el=>{ el.style.fontSize = (parseFloat(el.style.fontSize)*r*0.98)+'px'; }); }
    } else {
      kids.forEach(el=>{ const r = Math.min(1, maxw / el.scrollWidth); el.style.fontSize = (el.dataset.max*r)+'px'; });
    }
  });
  document.querySelectorAll('header .fit, .fitbox .fit').forEach(el=>{
    const pcs = getComputedStyle(el.parentElement);
    const maxw = el.parentElement.clientWidth - parseFloat(pcs.paddingLeft) - parseFloat(pcs.paddingRight);  // 去掉内边距
    el.style.fontSize = el.dataset.max+'px'; el.style.display='inline-block'; el.style.whiteSpace='nowrap';
    const r = Math.min(1, maxw / el.scrollWidth); el.style.fontSize = (el.dataset.max*r)+'px';
  });
}
function fitBlocks(){  // 正文 / 列表：二分字号，撑满可用区域又不溢出
  document.querySelectorAll('.autofit').forEach(el=>{
    let lo = +el.dataset.min, hi = +el.dataset.max;
    const fits = s => { el.style.fontSize = s+'px'; return el.scrollHeight <= el.clientHeight + 1 && el.scrollWidth <= el.clientWidth + 1; };
    if (fits(hi)) return;
    for (let i=0;i<18;i++){ const mid=(lo+hi)/2; if (fits(mid)) lo=mid; else hi=mid; }
    fits(lo);
    if (!fits(lo)) document.body.dataset.overflow = '1';
  });
}
function fitShots(){  // 截图：所有截图用同一个缩放比例（字一样大），整体铺满宽度、超高再等比缩小
  document.querySelectorAll('.shotarea').forEach(area=>{
    const cs=getComputedStyle(area);
    const aw = area.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    const ah = area.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
    const gap=+area.dataset.gap, rg=+area.dataset.rowgap;
    const rows=[...area.querySelectorAll('.shotrow')].map(r=>[...r.querySelectorAll('img')]);
    const rowW = imgs => imgs.reduce((s,i)=>s+i.naturalWidth,0);
    const rowH = imgs => Math.max(...imgs.map(i=>i.naturalHeight));
    let k = Math.min(...rows.map(imgs => (aw - gap*(imgs.length-1)) / rowW(imgs)));   // 最宽那行铺满
    const total = rows.reduce((s,imgs)=>s+rowH(imgs)*k,0) + rg*(rows.length-1);
    if (total > ah) k *= ah/total;
    rows.forEach(imgs=>imgs.forEach(i=>{ i.style.width=(i.naturalWidth*k)+'px'; }));
    area.querySelectorAll('.shotrow').forEach(r=>{ r.style.alignSelf = area.dataset.align || 'center'; });
  });
}
function cutClips(){  // 资料图放不下时：在段落 / 条目之间的空白处下刀，底部留白，不切字；必要时整体等比略缩（≥0.88，不变形）
  document.querySelectorAll('.clip').forEach(c=>{
    const area = c.parentElement, img = c.querySelector('img');
    const w = c.clientWidth, full = w * parseFloat(c.dataset.ratio);
    const cs = getComputedStyle(area);
    const avail = area.clientHeight - parseFloat(cs.paddingTop) - parseFloat(area.dataset.bottom || 40);
    if (full <= avail) return;
    const all = (c.dataset.cuts || '').split(';').filter(Boolean).map(x=>x.split(',').map(Number));
    const MIN = 0.88;
    // 候选：段落 / 条目开头前的空隙、板块间大空隙；按“等比缩到 s 后能放下”算，s 不小于 MIN
    const fits = (list) => list.map(([f, r, q]) => [f, Math.min(1, avail / (f * full))]).filter(([f, s]) => s >= MIN);
    let cand = fits(all.filter(([f, r, q]) => q || r >= 36));
    if (!cand.length) cand = fits(all);
    let f, s;
    if (cand.length) {
      // 1) 原大小（s=1）就能放下、且底部空白 ≤ 8% 的，取最靠下的；
      // 2) 否则取“刚好放不下、略缩一点就行”的那个（s 最接近 1），缩完底部正好收住，不留大片空白
      const full1 = cand.filter(([f, s]) => s === 1 && avail - f * full <= avail * 0.08);
      if (full1.length) { [f, s] = full1.sort((a, b) => b[0] - a[0])[0]; }
      else {
        const shr = cand.filter(([f, s]) => s < 1).sort((a, b) => b[1] - a[1]);
        [f, s] = shr.length ? shr[0] : cand.sort((a, b) => b[0] - a[0])[0];
      }
    } else { f = avail / full; s = 1; }
    c.style.width = (s * 100) + '%';
    c.style.alignSelf = 'center';
    c.style.height = Math.round(f * full * s) + 'px';
    area.style.justifyContent = 'flex-start';
  });
}
document.fonts.ready.then(()=>{ fitWidth(); fitBlocks(); fitShots(); cutClips(); document.body.dataset.done='1'; });
</script>"""


def page_html(spec, ctx, anns_html=""):
    t = spec.get("type")
    if t not in TYPES:
        raise SystemExit(f"❌ 没有图片类型 {t}，可选 {' '.join(TYPES)}")
    style = ctx["style"]
    body = TYPES[t](spec, ctx)
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{hand_face()}
html,body{{margin:0;padding:0;width:{W}px;height:{H}px;overflow:hidden;position:relative;-webkit-font-smoothing:antialiased}}
body{{font-family:{BODY_FONT}}}
header .title{{color:{COLORS['ink']};line-height:1.25}}
{mark_css(spec.get('hl', style.get('hl', 'yellow')))}
</style></head><body>{body}{anns_html}{FIT_JS}</body></html>"""


def chrome_shot(html_path, png, scale, tries=2):
    for t in range(tries):
        try:
            return _chrome_shot(html_path, png, scale)
        except subprocess.TimeoutExpired:
            if t == tries - 1:
                raise
            print(f"  ⚠️ Chrome 超时，重试：{Path(png).name}")


def _chrome_shot(html_path, png, scale):
    with tempfile.TemporaryDirectory() as prof:
        subprocess.run([CHROME or compat.browser_or_exit(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files",
                        f"--user-data-dir={prof}", f"--force-device-scale-factor={scale}", f"--window-size={W},{H}",
                        "--virtual-time-budget=12000", f"--screenshot={png}", Path(html_path).as_uri()],
                       check=True, capture_output=True, timeout=120)
    im = Image.open(png)
    want = (round(W * scale), round(H * scale))
    if im.size != want:
        im.convert("RGB").crop((0, 0, *want)).save(png)


def _one(job):
    spec, ctx, png = job
    render(spec, ctx, png)
    return png


def render(spec, ctx, png):
    """出一张图。资料页 raw 模式时画布高度跟着资料页比例走（A4），渲染完恢复 3:4。"""
    global W, H
    size = page_size(spec, ctx)
    if not size:
        return _render(spec, ctx, png)
    saved = (W, H)
    W, H = size
    try:
        return _render(spec, ctx, png)
    finally:
        W, H = saved


def _render(spec, ctx, png):
    html_dir = Path(ctx["root"]) / "_html"
    html_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(png).stem + "-" + hashlib.md5(str(png).encode()).hexdigest()[:6]
    anns = [dict(a) for a in spec.get("ann", [])]
    anns_html = ""
    if anns:
        pre = html_dir / f"{stem}-pre.png"
        if any(a.get("at", "auto") == "auto" for a in anns):
            h0 = html_dir / f"{stem}-pre.html"
            h0.write_text(page_html(spec, ctx), encoding="utf-8")
            chrome_shot(h0, pre, ctx["scale"])   # 和成图同倍率，否则换行会不一样
            xy = find_blank(pre, anns)
        else:
            xy = [(a["at"][0] * W, a["at"][1] * H) for a in anns]
        for a, p in zip(anns, xy):
            a["_xy"] = (round(p[0]), round(p[1]))
        anns_html = ann_html(anns, ctx["style"])
    h1 = html_dir / f"{stem}.html"
    h1.write_text(page_html(spec, ctx, anns_html), encoding="utf-8")
    chrome_shot(h1, png, ctx["scale"])
    return png


# ---------------------------------------------------------------- 批量
def count_title(s):
    return len(s)


BANNED = ["姐妹们", "家人们", "宝子们", "私信", "私我", "扣1", "加V", "+V", "vx", "VX", "微信", "主页", "评论区领", "免费领", "最全", "第一", "绝对", "100%"]


def check_note(i, note, inv):
    """文案规范（references/material/copywriting.md）：标题 ≤20 字；正文一小段 40–200 字、不导流；标签 10 个；图 12–18 张。"""
    errs = []
    t = note.get("标题", "")
    if not 10 <= len(t) <= 20:
        errs.append(f"标题 {len(t)} 字（要 10–20 字，小红书上限 20）")
    body = note.get("正文", "")
    if not 40 <= len(body) <= 200:
        errs.append(f"正文 {len(body)} 字（一小段，40–200 字）")
    for w in BANNED:
        if w in t or w in body:
            errs.append(f"出现违规/导流词「{w}」")
    tags = [x for x in note.get("标签", "").split("#") if x.strip()]
    if len(tags) != 10:
        errs.append(f"标签 {len(tags)} 个（要 10 个）")
    n = len(note.get("images", []))
    lo = note.get("min_images", 12)
    if not lo <= n <= MAX_IMAGES:
        errs.append(f"图片 {n} 张（要 {lo}–{MAX_IMAGES} 张）")
    return [f"笔记{i:02d}：{e}" for e in errs]


def preview(paths, out):
    cols, cw = 6, 300
    ims = [Image.open(p).convert("RGB") for p in paths]
    ch = max(round(cw * im.height / im.width) for im in ims)   # 3:4 和 A4 混排：格子按最高的算，各自贴顶
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (cw + 10) + 10, rows * (ch + 10) + 10), (230, 230, 230))
    for k, im in enumerate(ims):
        sheet.paste(im.resize((cw, round(cw * im.height / im.width)), Image.LANCZOS),
                    (10 + (k % cols) * (cw + 10), 10 + (k // cols) * (ch + 10)))
    sheet.save(out, quality=88)


def build(batch_path, only=None, imgs=None):
    batch_path = Path(batch_path).resolve()
    root = batch_path.parent
    batch = json.loads(batch_path.read_text(encoding="utf-8"))
    inv = load_inventory(root)
    ctx = {"root": root, "inv": inv, "style": batch.get("style", {}), "scale": batch.get("scale", 2)}
    errs = []
    for i, note in enumerate(batch["notes"], 1):
        errs += check_note(i, note, inv)
    if errs:
        print("❌ 文案 / 张数校验没过：\n  " + "\n  ".join(errs))
        if not batch.get("ignore_checks"):
            sys.exit(1)
    uploaded = {}
    for log_name, label in (("上传记录.json", "飞书"), ("工作台上传记录.json", "工作台")):
        lp = root / log_name
        if lp.exists():
            for k, v in json.loads(lp.read_text(encoding="utf-8")).items():
                if isinstance(v, dict) and v.get("status") in ("uploaded", "partial"):
                    uploaded[k] = label
    from template_memory import Batch
    selected = set()
    for i in range(1, len(batch["notes"])+1):
        if only and i not in only:
            continue
        if f"笔记{i:02d}" in uploaded:
            print(f"跳过已上传的笔记{i:02d}，保留原图。")
            continue
        selected.add(i)
    if not selected:
        return
    memory = Batch(root, "material", batch, selected, imgs)
    with memory.stage() as staging:
        jobs = []
        for i, note in enumerate(batch["notes"], 1):
            if only and i not in only:
                continue
            if i not in memory.todo:
                continue
            nd = staging / f"笔记{i:02d}"
            for k, spec in enumerate(note["images"], 1):
                if imgs and k not in imgs:
                    continue
                jobs.append((spec, nd / f"{k:02d}.png"))
            meta = {"标题": note["标题"], "正文": note["正文"], "标签": note["标签"]}
            (nd / "note.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            (nd / "文案.md").write_text(f"# {note['标题']}\n\n{note['正文']}\n\n{note['标签']}\n", encoding="utf-8")

        # 用进程不用线程：资料页 raw 模式会临时改画布尺寸 W/H（模块全局），线程间会串
        with ProcessPoolExecutor(max_workers=4) as ex:
            for png in ex.map(_one, [(spec, ctx, png) for spec, png in jobs]):
                print("  ✓", png.relative_to(staging))

        for i in memory.todo:
            nd = staging / f"笔记{i:02d}"
            pngs = sorted(nd.glob("[0-9][0-9].png"))
            preview(pngs, nd / "预览.jpg")
    ledger = root / "记录.json"
    previous = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else []
    record = {r["笔记"]:r for r in previous if (root / r["笔记"] / "01.png").exists()}
    for i in memory.todo:
        note = batch["notes"][i-1]
        refs = []
        for sp in note["images"]:
            refs += [r for r in [sp.get("ref"), sp.get("bg")] + list(sp.get("pages", [])) if isinstance(r, str) and ":" in r]
        record[f"笔记{i:02d}"] = {"笔记": f"笔记{i:02d}", "封面": note.get("封面", note["images"][0].get("type")),
                       "角度": note.get("角度", ""), "标题": note["标题"], "资料页": refs}
    ledger.write_text(json.dumps([record[k] for k in sorted(record)], ensure_ascii=False, indent=1), encoding="utf-8")


def parse_list(s):
    return {int(x) for x in s.split(",") if x}


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "--compare":
        print(compare(a[1], a[2], a[3]))
        sys.exit()
    if a[0] == "--test":
        spec = json.loads(Path(a[1]).read_text(encoding="utf-8"))
        root = project(a[a.index("--root") + 1]) if "--root" in a else Path(a[1]).resolve().parent
        ctx = {"root": root, "inv": load_inventory(root) if (root / "inventory.json").exists() else {"docs": [], "tree": []},
               "style": spec.pop("_style", {}), "scale": spec.pop("_scale", 2)}
        print(render(spec, ctx, Path(a[2]).resolve()))
        sys.exit()
    only = parse_list(a[a.index("--only") + 1]) if "--only" in a else None
    imgs = parse_list(a[a.index("--img") + 1]) if "--img" in a else None
    bp = Path(a[0]).expanduser()
    build(bp if bp.is_file() else project(a[0]) / "batch.json", only, imgs)
