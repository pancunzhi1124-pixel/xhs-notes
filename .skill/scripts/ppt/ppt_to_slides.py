#!/usr/bin/env python3
"""把 PPT / PDF / Word / 图片文件夹统一转成按页编号的 PNG（宽 1920）。ppt_to_slides.py 的跨平台版，规则不变。

用法: python3 ppt_to_slides.py <输入: .pptx|.ppt|.key|.pdf|.docx|.doc|图片文件夹> <输出目录> [最多页数]
  教案、逐字稿等资料也用它转，第三个参数只转前几页（如 3）。
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import compat  # noqa: E402

import sys as _s, pathlib as _p; _s.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / ".deps"))  # setup 装的依赖（python3 -I 也能找到）
from PIL import Image  # noqa: E402

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
CJK_FAMILIES = ["PingFang SC", "Hiragino Sans GB", "STHeiti", "Songti SC", "Kaiti SC", "Yuanti SC"]


def natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def render_pdf(pdf, out, maxp):
    compat.render_range(pdf, out / "p", width=1920, last=maxp)


def lo_profile():
    """LibreOffice 在部分环境读不到系统中文字体，会把中文渲染成空白 / 方块：用专用配置目录并复制系统中文字体（只在第一次复制）。"""
    prof = Path(tempfile.gettempdir()) / "xhs-notes_lo_profile"
    fonts = prof / "user" / "fonts"
    fonts.mkdir(parents=True, exist_ok=True)
    if not any(fonts.iterdir()) and shutil.which("fc-list"):
        for fam in CJK_FAMILIES:
            r = subprocess.run(["fc-list", "-f", "%{file}\n", f":family={fam}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
            for f in sorted(set(r.stdout.split())):
                if os.path.isfile(f) and not (fonts / Path(f).name).exists():
                    try:
                        shutil.copy(f, fonts)
                    except OSError:
                        pass
    return prof


def main(a):
    if len(a) < 2:
        sys.exit(__doc__)
    src, out = Path(a[0]).expanduser(), Path(a[1]).expanduser()
    maxp = int(a[2]) if len(a) > 2 and a[2] else None
    out.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        files = sorted((f for f in src.iterdir() if f.is_file() and f.suffix.lower() in IMG_EXT), key=lambda f: natural(f.name))
        for i, f in enumerate(files, 1):
            Image.open(f).save(out / f"p-{i:02d}.png")
    elif src.suffix.lower() == ".pdf":
        render_pdf(src, out, maxp)
    else:
        with tempfile.TemporaryDirectory() as td:
            pdf = compat.office_to_pdf(src, td, profile=lo_profile())
            if not pdf:
                sys.exit(f"转换失败: {src}（没有可用的转换工具（LibreOffice；Mac 的 Keynote；Windows 的 Microsoft Office / WPS）：请用户导出 PDF，PPT 优先导出图片版 PDF）")
            # 检查是否嵌入了中文字体，没嵌入多半是中文丢了，提示人工核对
            if shutil.which("pdffonts"):
                r = subprocess.run(["pdffonts", str(pdf)], capture_output=True, text=True, encoding="utf-8", errors="replace")
                if not re.search(r"Hei|Song|Kai|PingFang|Hiragino|Yuan|CJK|SC|YaHei|SimSun", r.stdout, re.I):
                    print("警告: 转换结果没有中文字体，请看一眼页面图是否丢字；有 PDF 版优先用 PDF", file=sys.stderr)
            render_pdf(pdf, out, maxp)
    print("页数:", len(list(out.glob("*.png"))))


if __name__ == "__main__":
    main(sys.argv[1:])
