#!/usr/bin/env python3
"""第一步：盘点资料包 → 编号、抽文字、出缩略总览。高清页面在出图时按需渲染（300dpi，≥2480px 宽）。

用法:
  python3 -I prepare.py <资料文件夹或文件>... [--out <项目名或路径>]
  python3 -I prepare.py --page <项目> D03:5        # 单独渲染一页高清图，打印路径

  资料可以写 输入资料/ 下的名字；不写 --out 时项目建在 输出项目/<今天>_<资料名>/；
  --out 只写名字时也放进 输出项目/（建议「学科年级_资料名」，如 七上历史_知识点总结）。

产出（都在项目目录下）:
  inventory.json        资料清单：编号 D01…、名称、页数、文件、相对路径、文件夹结构
  text/D01.txt          逐页文字（页与页之间用 \f 分隔；扫描件为空，需 OCR）
  thumbs/D01-1.jpg      每份资料的缩略总览（每张最多 40 页，带页码），用来挑页
  pages/D01/p-005.png   高清页（出图时自动生成并缓存）
"""
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import sys as _s, pathlib as _p; _s.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / ".deps"))  # setup 装的依赖（python3 -I 也能找到）
from PIL import Image, ImageDraw, ImageFont

DOC_EXT = {".pdf"}
OFFICE_EXT = {".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".wps"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
SKIP_NAMES = {".DS_Store"}
HI_DPI = 300
# 导流 / 广告：联系方式、加群、打印店等。资料清单和目录图里都自动去掉，避免小红书判导流
AD_RE = re.compile(r"(\+ ?V|加V|加v|[vV][xX]|微信|wx|qq|QQ|扣扣|公众号|扫码|二维码|打印店|云上印|广告|更新通知|更多资料|联系方式|联系我|客服|淘宝|闲鱼|拼多多|资料库|网盘群)")


_TB_WORD = re.compile(r"(电子课本|电子教材|课本|教科书)")
_TB_PUB = re.compile(r"(人教|部编|统编|北师|苏教|外研|湘教|沪教|浙教|冀教|鲁教|译林|新教材)")
_TB_VOL = re.compile(r"(上册|下册|必修|选择性必修)")
_TB_NOT = re.compile(r"(练|题|复习|知识|讲义|笔记|课件|教案|试卷|总结|清单|提纲|答案|解析|梳理|学案|导学|背诵|默写|专项|专题|手册|问题)")


def is_textbook(name):
    """教材 / 电子课本（笔记里不能出现，版权风险）。教辅、练习、复习资料不算。"""
    if _TB_WORD.search(name):
        return True
    return bool(_TB_PUB.search(name) and _TB_VOL.search(name) and not _TB_NOT.search(name))


class _TB:
    search = staticmethod(is_textbook)


TEXTBOOK_RE = _TB


def is_ad(name):
    return bool(AD_RE.search(name))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import compat  # noqa: E402  跨平台：poppler 没有时用 pypdfium2，界面字体按系统找

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def pdf_pages(pdf):
    return compat.pdf_pages(pdf)


def to_pdf(src, cache):
    """Office 文档转 PDF（LibreOffice），缓存在 out/_pdf/。"""
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / (src.stem + ".pdf")
    if target.exists() and target.stat().st_mtime >= src.stat().st_mtime:
        return target
    with tempfile.TemporaryDirectory() as td:
        made = compat.office_to_pdf(src, td)
        if not made:
            raise RuntimeError("没有可用的转换工具（LibreOffice；Mac 的 Keynote；Windows 的 Microsoft Office / WPS），转不了 PDF：请用户自己另存为 PDF 后再放进来")
        shutil.move(str(made), target)
    return target


def scan(inputs):
    """返回 [(源文件 Path, 相对路径 str)]，按文件夹顺序、文件名排序。"""
    found = []
    for inp in inputs:
        p = Path(inp).expanduser().resolve()
        if p.is_file():
            found.append((p, p.name))
            continue
        for root, dirs, files in os.walk(p):
            natural = lambda name: [int(t) if t.isdigit() else t.casefold() for t in re.split(r"(\d+)", name)]
            dirs[:] = sorted((d for d in dirs if not d.startswith((".", "_"))), key=natural)
            for f in sorted(files, key=natural):
                fp = Path(root) / f
                if f in SKIP_NAMES or f.startswith("."):
                    continue
                if any(is_ad(x) for x in fp.relative_to(p).parts):
                    print(f"⏭  疑似广告/导流，已跳过：{fp.relative_to(p)}", file=sys.stderr)
                    continue
                if fp.suffix.lower() in DOC_EXT | OFFICE_EXT | IMG_EXT:
                    found.append((fp, str(fp.relative_to(p.parent))))
    return found


def tree(inputs):
    """真实文件夹结构（给目录页 filelist 用）。"""
    out = []
    for inp in inputs:
        p = Path(inp).expanduser().resolve()
        if p.is_file():
            continue

        def walk(d, depth):
            items = sorted(d.iterdir(), key=lambda x: (not x.is_dir(), x.name))
            for it in items:
                if it.name.startswith(".") or it.name in SKIP_NAMES:
                    continue
                if is_ad(it.name):
                    continue
                out.append({"name": it.name, "dir": it.is_dir(), "depth": depth,
                            "path": str(it)})
                if it.is_dir():
                    walk(it, depth + 1)
        out.append({"name": p.name, "dir": True, "depth": 0, "path": str(p)})
        walk(p, 1)
    return out


def thumb_sheets(doc, out):
    """缩略总览：5 列 × 8 行，每格带页码。"""
    tdir = out / "thumbs"
    tdir.mkdir(parents=True, exist_ok=True)
    n = doc["pages"]
    if doc["kind"] == "image":
        ims = [Image.open(doc["file"]).convert("RGB")]
    else:
        with tempfile.TemporaryDirectory() as td:
            compat.render_range(doc["file"], f"{td}/t", dpi=40, last=min(n, 400), fmt="jpg")
            ims = [Image.open(f).convert("RGB") for f in sorted(Path(td).glob("t-*.jpg"))]
    cols, rows, cw = 5, 8, 300
    font = compat.ui_font(30)
    sheets = []
    for s in range(0, len(ims), cols * rows):
        chunk = ims[s:s + cols * rows]
        ch = max(round(im.height * cw / im.width) for im in chunk)
        r = (len(chunk) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (cw + 12) + 12, r * (ch + 12) + 12 + 60), (225, 225, 225))
        d = ImageDraw.Draw(sheet)
        d.text((14, 12), f"{doc['id']}  {doc['name']}  共{n}页", font=font, fill=(200, 30, 30))
        for i, im in enumerate(chunk):
            x = 12 + (i % cols) * (cw + 12)
            y = 72 + (i // cols) * (ch + 12)
            sheet.paste(im.resize((cw, round(im.height * cw / im.width))), (x, y))
            label = str(s + i + 1)
            d.rectangle((x, y, x + 22 + 18 * len(label), y + 38), fill=(200, 30, 30))
            d.text((x + 8, y + 2), label, font=font, fill="white")
        path = tdir / f"{doc['id']}-{s // (cols * rows) + 1}.jpg"
        sheet.save(path, quality=80)
        sheets.append(str(path.relative_to(out)))
    return sheets


def prepare(inputs, out):
    out.mkdir(parents=True, exist_ok=True)
    (out / "text").mkdir(exist_ok=True)
    docs = []
    for i, (src, rel) in enumerate(scan(inputs), 1):
        did = f"D{i:02d}"
        ext = src.suffix.lower()
        try:
            if ext in IMG_EXT:
                kind, f, n = "image", src, 1
            else:
                f = src if ext in DOC_EXT else to_pdf(src, out / "_pdf")
                kind, n = "pdf", pdf_pages(f)
        except Exception as e:  # 转换失败：记下来，不中断
            print(f"⚠️ {rel} 转换失败：{e}", file=sys.stderr)
            continue
        doc = {"id": did, "name": src.stem, "rel": rel, "src": str(src), "file": str(f),
               "kind": kind, "pages": n}
        if kind == "pdf":
            tf = out / "text" / f"{did}.txt"
            compat.pdf_text(f, tf)
            txt = tf.read_text(encoding="utf-8", errors="replace")
            (out / "text" / f"{did}.txt").write_text(txt, encoding="utf-8")
            doc["chars"] = len(txt.replace("\f", "").strip())
            doc["scanned"] = doc["chars"] < 30 * n  # 每页平均不足 30 字 → 多半是扫描件
            # 页眉页脚里的水印 / 导流（公众号、微信号等）：截图时必须用 cut/crop 去掉
            marks = {}
            for k, pg in enumerate(txt.split("\f"), 1):
                lines = [x.strip() for x in pg.splitlines() if x.strip()]
                for x in lines[:3] + lines[-3:]:
                    if is_ad(x):
                        marks.setdefault(x, []).append(k)
            marks = {x: v for x, v in marks.items() if n == 1 or len(v) >= max(2, n * 0.3)}  # 页眉页脚会重复出现
            if marks:
                doc["watermarks"] = {x: f"{len(v)}页（如第{v[0]}页）" for x, v in marks.items()}
        doc["thumbs"] = thumb_sheets(doc, out)
        docs.append(doc)
        flag = "（扫描件，需 OCR）" if doc.get("scanned") else ""
        if TEXTBOOK_RE.search(src.stem):
            doc["textbook"] = True
            flag += "\n      ⛔ 像是教材 / 电子课本：笔记里不要用它的封面和原页（版权风险）"
        for x, where in doc.get("watermarks", {}).items():
            flag += f"\n      ⚠️ 文字层里有水印/导流「{x}」（{where}）：渲染后看一眼是否可见，可见就用 cut 裁掉"
        print(f"{did}  {n:>4}页  {rel}{flag}")
    inv = {"inputs": [str(Path(p).expanduser().resolve()) for p in inputs],
           "docs": docs, "tree": tree(inputs),
           "total_pages": sum(d["pages"] for d in docs)}
    (out / "inventory.json").write_text(json.dumps(inv, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"共 {len(docs)} 份 · {inv['total_pages']} 页 → {out}/inventory.json")


# ---------- 高清页（build.py 也调用） ----------
def load_inventory(out):
    return json.loads((Path(out) / "inventory.json").read_text(encoding="utf-8"))


def page_png(out, ref, inv=None):
    """'D03:5' → 高清 PNG 路径（300dpi，缓存）。ref 也可以是图片的绝对/相对路径。"""
    out = Path(out)
    if not re.fullmatch(r"D\d+:\d+", ref):  # D: 盘符不是资料编号
        p = Path(ref).expanduser()
        return p if p.is_absolute() else out / p
    did, pg = ref.split(":")
    pg = int(pg)
    inv = inv or load_inventory(out)
    doc = next((d for d in inv["docs"] if d["id"] == did), None)
    if not doc:
        raise SystemExit(f"❌ 没有资料 {did}")
    if not 1 <= pg <= doc["pages"]:
        raise SystemExit(f"❌ {did} 只有 {doc['pages']} 页，没有第 {pg} 页")
    if doc["kind"] == "image":
        return Path(doc["file"])
    target = out / "pages" / did / f"p-{pg:03d}.png"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        compat.render_page(doc["file"], pg, target, HI_DPI)
    return target


if __name__ == "__main__":
    args = sys.argv[1:]
    from paths import OUTPUT, new_project, project, source
    if args[:1] == ["--page"]:
        print(page_png(project(args[1]), args[2]))
        sys.exit()
    if not args:
        sys.exit(__doc__)
    out = None
    if "--out" in args:
        k = args.index("--out")
        out = args[k + 1]
        args = args[:k] + args[k + 2:]
    srcs = [str(source(a)) for a in args]
    if out is None:
        out = new_project(Path(srcs[0]).stem)
    elif not Path(out).is_absolute() and Path(out).name == out:
        out = OUTPUT / out if out[:4].isdigit() else new_project(out)
    out = Path(out).expanduser()
    print(f"项目目录: {out}")
    prepare(srcs, out)
