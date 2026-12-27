"""Canonical, read-only page planning for PPT checks and rendering (stdlib only)."""
import json
from pathlib import Path
import re


ASSETS = Path(__file__).resolve().parents[2] / "assets"
LIMIT = 18
SINGLE_DOC = ("frame", "rail", "corners", "bands")
DOUBLE_DOC = ("side_by_side", "stacked")
DOC_STYLES = SINGLE_DOC + DOUBLE_DOC
EXT = {".png", ".jpg", ".jpeg", ".webp"}


def load_layout(name):
    files = sorted((ASSETS / "layouts").glob("*.json"))
    for file in files:
        if file.stem == name:
            return json.loads(file.read_text(encoding="utf-8-sig"))
    for file in files:
        layout = json.loads(file.read_text(encoding="utf-8-sig"))
        if layout.get("name") == name:
            return layout
    raise ValueError(f"没有版式模板「{name}」")


def scenes_for(category):
    file = ASSETS / "scenes" / "scenes.json"
    if not category or not file.exists():
        return []
    scenes = json.loads(file.read_text(encoding="utf-8-sig"))
    return [k for k, v in scenes.items() if category in v.get("categories", [])]


def page_numbers(im):
    """Actual PPT slots in logical order: primary slides, then the thumbnail rail."""
    layout = im.get("layout")
    pages = list(im.get("pages", []))
    if layout == "doc":
        return []
    if layout == "strip":
        return pages + list(im.get("thumbs") or [])
    if layout != "free":
        return pages
    src = load_layout(im["template"]) if im.get("template") else im
    used = []
    for el in src.get("elements", []):
        if el.get("type") != "slide":
            continue
        if "slot" in el:
            slot = el["slot"]
            if type(slot) is not int or slot < 1:
                raise ValueError("自定义图位从 1 开始")
            if slot <= len(pages):  # lay_free omits optional empty slots.
                used.append(pages[slot - 1])
        else:
            used.append(el["page"])
    return used


def _check_order(pages, count, label):
    if any(type(p) is not int or not 1 <= p <= count for p in pages):
        raise ValueError(f"{label}页码越界，原课件共 {count} 页")
    if len(set(pages)) != len(pages):
        raise ValueError(f"{label}原页重复")
    if pages != sorted(pages):
        raise ValueError(f"{label}须按原页顺序展示")


def display_images(n_slides, mode, pages=None, max_images=17, scenes=None):
    """Evenly spread unused pages over available pictures without copying the tail."""
    pages = list(range(1, n_slides + 1)) if pages is None else list(pages)
    _check_order(pages, n_slides, "展示图")
    if not pages or max_images <= 0:
        return []
    capacity = {"pair": 2, "trio": 3, "strip": 12, "scene": 1}.get(mode)
    if not capacity:
        raise ValueError(f"不支持的展示方式 {mode}")
    if mode == "scene" and not scenes:
        raise ValueError("场景透视缺少适用品类或场景")
    total = min(len(pages), max_images * capacity)
    if len(pages) > total:
        pages = [pages[round(i * (len(pages) - 1) / max(1, total - 1))] for i in range(total)]
    result = []
    for offset in range(0, total, capacity):
        block = pages[offset:offset + capacity]
        if mode == "scene":
            result.append(dict(layout="scene", pages=block, scene=scenes[offset % len(scenes)]))
        elif mode == "strip" and len(block) >= 3:
            main = min(3, len(block) // 3)
            result.append(dict(layout="strip", pages=block[:main], thumbs=block[main:],
                               n_thumbs=len(block) - main))
        else:
            result.append(dict(layout="pair", pages=block))
    return result


def _natural(path):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", path.name)]


def _page_files(folder):
    if not folder.is_dir():
        raise ValueError(f"找不到配套目录：{folder.name}")
    files = sorted((p for p in folder.iterdir() if p.is_file() and
                    p.suffix.lower() in EXT and not p.name.startswith(".")), key=_natural)
    return [p.resolve() for p in files]


def plan_documents(root, batch, note):
    """One word_plan entry per output picture, for example 教案: [{pages:[1,3],doc_style:'stacked'}]."""
    root = Path(root)
    materials = note.get("materials", batch.get("materials")) or {}
    plan = note.get("word_plan", batch.get("word_plan")) or {}
    if not isinstance(materials, dict) or not isinstance(plan, dict):
        raise ValueError("materials 和 word_plan 均须按资料名称分组")
    if set(plan) - set(materials):
        raise ValueError("word_plan 找不到对应资料：" + "、".join(sorted(set(plan) - set(materials))))
    folders = {name: (root / d).resolve() for name, d in materials.items()}
    aliases = {d: k for k, d in folders.items()}
    if len(aliases) != len(folders):
        raise ValueError("配套目录重复")
    # Manual doc entries are the complete selection for their own file, not additional pages.
    selected = {}
    for im in note.get("images") or []:
        if im.get("layout") != "doc":
            continue
        files = im.get("files") or [im["file"]]
        if not isinstance(files, list):
            raise ValueError("配套 files 必须是图片路径数组")
        files = [(root / f).resolve() for f in files]
        folder = files[0].parent
        name = im.get("material") or aliases.get(folder, folder.name)
        if name in plan or (folder in aliases and aliases[folder] != name):
            raise ValueError(f"{name} 的显式配套图与其他配置冲突")
        if folders.setdefault(name, folder) != folder or any(f.parent != folder for f in files):
            raise ValueError("同一张配套图只能展示一份文档的原页")
        selected.setdefault(name, []).append(dict(im, files=files))
    docs, seen = [], set()
    for name, folder in folders.items():
        if plan.get(name) == []:
            continue
        originals = _page_files(folder)
        if not originals:
            raise ValueError(f"{name} 没有可用的配套页")
        entries = selected.get(name) or plan.get(name, [1, 2][:len(originals)])
        if not isinstance(entries, list):
            raise ValueError(f"{name} 请按每张成图填写 word_plan 数组")
        for item in entries:
            if type(item) is int:
                item = {"pages": [item]}
            if not isinstance(item, dict):
                raise ValueError(f"{name} 配套图须指定 pages")
            if name in selected:
                if any(p not in originals for p in item["files"]):
                    raise ValueError(f"{name} 指定的配套原页不存在")
                numbers = [originals.index(p) + 1 for p in item["files"]]
            else:
                numbers = item.get("pages")
            if not isinstance(numbers, list) or len(numbers) not in (1, 2):
                raise ValueError(f"{name} 每张配套图可放一至两页")
            if any(type(n) is not int or not 1 <= n <= len(originals) for n in numbers):
                raise ValueError(f"{name} 页码越界，实际共 {len(originals)} 页")
            files = [originals[n - 1] for n in numbers]
            if len(set(files)) != len(files) or seen.intersection(files):
                raise ValueError(f"{name} 配套页重复")
            seen.update(files)
            variants = SINGLE_DOC if len(files) == 1 else DOUBLE_DOC
            style = item.get("doc_style", variants[(len(docs)+note.get("_doc_offset",0)) % len(variants)])
            if style not in variants:
                raise ValueError(f"{name} 的 {len(files)} 页配套只支持 {'、'.join(variants)}")
            docs.append(dict(layout="doc", material=name, doc_style=style, doc_pages=list(numbers),
                             file=str(files[0]), files=list(map(str, files))))
    return docs


def material_images(materials, max_images, root="."):
    docs = plan_documents(root, {"materials": materials}, {})
    if len(docs) > max_images:
        raise ValueError(f"配套共 {len(docs)} 张，可用位置仅 {max_images} 张，请拆分笔记")
    return docs


def plan_images(root, batch, note, n_slides):
    """Return exactly what is rendered, without mutating notes used by the memory check."""
    manual = note.get("images") or ([note["cover"]] if note.get("cover") else [])
    images = [dict(im) for im in manual if im.get("layout") != "doc"]
    docs = plan_documents(root, batch, note)
    if len(docs) + max(1, len(images)) > LIMIT:
        raise ValueError(f"配套 {len(docs)} 张与指定 PPT 图超出 {LIMIT} 张，请拆分笔记")
    scenes = note.get("scenes") or scenes_for(note.get("category"))
    previous = 0
    seen = set()
    for i, im in enumerate(images):
        layout = im.get("layout")
        if layout == "scene" and not im.get("scene"):
            if not scenes:
                raise ValueError("场景透视缺少适用品类或场景")
            im["scene"] = scenes[i % len(scenes)]
        pages = page_numbers(im)
        if not pages:
            raise ValueError(f"第 {i+1} 张缺少 PPT 原页")
        _check_order(pages, n_slides, f"第 {i+1} 张")
        if layout == "sandwich" and len(pages) == 1:
            im["layout"] = "pair"
        limits = {"scene": 1, "sandwich": 2, "strip": 3, "hero": 7, "vgrid": 7, "grid8": 8}
        if len(im.get("pages", [])) > limits.get(layout, n_slides):
            raise ValueError(f"第 {i+1} 张的 PPT 页数超过版式可用位置")
        if layout == "strip" and im.get("thumbs"):
            im["n_thumbs"] = len(im["thumbs"])
        if seen.intersection(pages):
            raise ValueError(f"第 {i+1} 张与前图原页重复")
        if i:
            if pages[0] <= previous:
                raise ValueError(f"第 {i+1} 张展示图须按原页顺序展示")
            previous = pages[-1]
        seen.update(pages)

    choices = list((note.get("display_pages") if not note.get("images") else None) or range(1, n_slides + 1))
    _check_order(choices, n_slides, "展示图")
    pool = [p for p in choices if p not in seen and p > previous]
    slots = LIMIT - len(images) - len(docs)
    if images and images[0]["layout"] == "strip" and "thumbs" not in images[0]:
        first = images[0]
        capacity = first.get("n_thumbs", 9)
        if type(capacity) is not int or capacity < 0:
            raise ValueError("n_thumbs 须为非负整数")
        first["thumbs"] = [p for p in pool if p > first["pages"][-1]][:capacity]
        first["n_thumbs"] = len(first["thumbs"])
        pool = [p for p in pool if p not in first["thumbs"]]
    for im in images:
        if im["layout"] == "strip" and not im.get("thumbs"):
            im["layout"] = "pair"
    if not note.get("images") and note.get("display"):
        images.extend(display_images(n_slides, note["display"], pool, slots, scenes))
    if not images:
        raise ValueError("没有可用的 PPT 原页")
    front = images[0].get("style", {})
    for doc in docs:
        doc["style"] = {k: v for k, v in front.items()
                        if k in ("palette", "bg", "bg2", "text", "accent", "texture")}
    return images + docs
