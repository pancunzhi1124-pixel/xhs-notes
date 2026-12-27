#!/usr/bin/env python3
"""PPT 路线的出图入口：按 batch.json 一次生成一份 PPT 的全部笔记（套图 + 标题/正文/标签），并校验。

用法:
  python3 build_batch.py <输出/PPT名>/batch.json        # 出图 + 写文案 + 校验
  python3 build_batch.py --sheet <slides目录> <总览.jpg>  # 整套页面拼一张总览图，方便读内容

batch.json 放在 输出/<PPT名>/ 下，里面的路径都相对 batch.json 所在目录（也可写绝对路径）。
完整字段见 references/ppt/batch-schema.md，示例见 references/ppt/batch-example.json。

输出: 输出/<PPT名>/笔记XX/ 下 01.png… + note.json（{"标题","正文","标签"}，第二步上传用）+ 文案.md + 预览.jpg
"""
import importlib.util
import json
import os
import sys

import sys as _s, pathlib as _p; _s.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / ".deps"))  # setup 装的依赖（python3 -I 也能找到）
from PIL import Image, ImageDraw

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from template_memory import Batch

_spec = importlib.util.spec_from_file_location("compose", os.path.join(HERE, "compose.py"))
compose = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(compose)


def title_len(s):
    return len(s)


def sheet(paths, out, cols=6, w=300):
    ims = [Image.open(p).convert("RGB") for p in paths]
    h = round(w * ims[0].height / ims[0].width)
    rows = (len(ims) + cols - 1) // cols
    c = Image.new("RGB", (cols * (w + 8) + 8, rows * (h + 30) + 8), "white")
    d = ImageDraw.Draw(c)
    for i, im in enumerate(ims):
        x, y = 8 + (i % cols) * (w + 8), 8 + (i // cols) * (h + 30)
        c.paste(im.resize((w, h)), (x, y + 22))
        d.text((x, y + 2), str(i + 1), font=compose.font(18), fill=(200, 30, 30))
    c.save(out, quality=85)


BATCH = {}


def expand(note, n_slides):
    """cover（首图，带主题字）+ display（pair|strip，自动展示全部页）→ images。写了 images 就原样用。"""
    if note.get("images"):
        return note["images"]
    scenes = note.get("scenes") or (compose.scenes_for(note["category"]) if note.get("category") else [])
    cover = dict(note["cover"]) if note.get("cover") else None
    if cover and cover.get("layout") == "scene" and not cover.get("scene"):
        cover["scene"] = scenes[0]
    imgs = [cover] if cover else []
    materials = note.get("materials", BATCH.get("materials"))
    n_mat = len(compose.material_images(materials, 18)) if materials else 0
    if note.get("display"):
        if note["display"] == "scene" and not scenes:
            sys.exit(f"「{note.get('title')}」用场景透视，但没指定 scenes，品类「{note.get('category')}」在场景库里也没有对应场景")
        imgs += compose.display_images(n_slides, note["display"], note.get("display_pages"), 18 - len(imgs) - n_mat, scenes)
    imgs += compose.material_images(materials, 18 - len(imgs))   # 教案/逐字稿等资料页放在最后
    return imgs


def validate(note, n_slides):
    errs = []
    if not note.get("title"):
        errs.append("缺标题")
    elif not 18 <= title_len(note["title"]) <= 20:
        errs.append(f"标题要写满18–20字(现在{title_len(note['title'])}字)")
    body = note.get("body", "")
    n_chars = len(body.replace("\n", ""))
    if not 60 <= n_chars <= 220:
        errs.append(f"正文长度 {n_chars} 不在 60–220")
    paras = [p for p in body.split("\n\n") if p.strip()]
    if not 3 <= len(paras) <= 5:
        errs.append(f"正文要分 3–4 段（段间空一行），现在 {len(paras)} 段")
    tags = note.get("tags", [])
    if len(tags) != 10:
        errs.append(f"标签 {len(tags)} 个，应为 10 个")
    if any(t.startswith("#") for t in tags):
        errs.append("标签不要带 #")
    if not 1 <= len(note.get("images", [])) <= 18:
        errs.append("图片数应为 1–18")
    for im in note.get("images", []):
        if any(not 1 <= p <= n_slides for p in compose.page_list(im)):
            errs.append(f"页码越界: {im.get('pages')}")
    return errs


def main():
    if sys.argv[1] == "--sheet":
        sheet(compose.load_slides(sys.argv[2]), sys.argv[3])
        print(sys.argv[3])
        return
    batch_path = os.path.abspath(sys.argv[1])
    batch = json.load(open(batch_path, encoding="utf-8"))
    here = os.path.dirname(batch_path)
    rel = lambda p: p if os.path.isabs(p) else os.path.normpath(os.path.join(here, p))
    batch["_project_root"] = here
    batch["slides_dir"] = rel(batch.get("slides_dir", "slides"))
    batch["out_root"] = rel(batch.get("out_root", "."))
    if batch.get("materials"):
        batch["materials"] = {k: rel(v) for k, v in batch["materials"].items()}
    slides = compose.load_slides(batch["slides_dir"])
    all_errs = {}
    BATCH.update(batch)
    memory = Batch(here, "ppt", batch)
    for note in batch["notes"]:
        note["images"] = expand(note, len(slides))
    for i, note in enumerate(batch["notes"], 1):
        e = validate(note, len(slides))
        if e:
            all_errs[f"笔记{i:02d}"] = e
    titles = [n["title"] for n in batch["notes"]]
    if len(set(titles)) != len(titles):
        all_errs["批次"] = ["标题有重复"]
    if all_errs:
        print(json.dumps({"ok": False, "errors": all_errs}, ensure_ascii=False, indent=1))
        sys.exit(1)

    first = Image.open(slides[0])
    ratio = first.width / first.height
    report = []
    with memory.stage() as staging:
        for i, note in enumerate(batch["notes"], 1):
            if i not in memory.todo:
                continue
            out = os.path.join(staging, f"笔记{i:02d}")
            os.makedirs(out, exist_ok=True)
            paths = []
            for j, im in enumerate(note["images"], 1):
                im = dict(im, style={**note.get("style", {}), **im.get("style", {})})  # 篇级 style 覆盖全局
                img = compose.render(im, batch, slides, ratio)
                p = os.path.join(out, f"{j:02d}.png")
                img.save(p, optimize=True)
                paths.append(p)
            tags = "".join("#" + t for t in note["tags"])
            json.dump({"标题": note["title"], "正文": note["body"], "标签": tags},
                      open(os.path.join(out, "note.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            with open(os.path.join(out, "文案.md"), "w", encoding="utf-8") as f:
                f.write(f"# {note['title']}\n\n{note['body']}\n\n{tags}\n")
            sheet(paths, os.path.join(out, "预览.jpg"), cols=min(len(paths), 5), w=260)
            report.append({"dir": str(memory.out / f"笔记{i:02d}"), "images": len(paths), "title": note["title"]})
    print(json.dumps({"ok": True, "notes": report}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
