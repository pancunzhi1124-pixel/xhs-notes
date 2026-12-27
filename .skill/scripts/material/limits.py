"""资料路线正式出图、试样、预检和 QA 共享的规则。"""
import json
import math
import re
from pathlib import Path


SKILL = Path(__file__).resolve().parents[2]
MIN_IMAGES, MAX_IMAGES = json.loads((SKILL / "scripts/rules.json").read_text(encoding="utf-8"))["material"]["images"]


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


def resolved(spec):
    """用渲染时的同一套变量和覆盖顺序展开模板，预检不依赖浏览器。"""
    if spec.get("type", "free") != "free" or not spec.get("template"):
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


def _full_slot(e):
    """完整显示的显式书封位置。旋转时也检查四角会否出画。"""
    if (e.get("crop") or e.get("cut") or e.get("frame") or e.get("trim", e.get("kind") != "shot")
            or e.get("fit") != "contain" or e.get("opacity", 1) != 1):
        return False
    if e.get("type") == "firstpage" and not e.get("kind"):
        return True
    x, y, w, h, rotation = (e.get(k, 0) for k in ("x", "y", "w", "h", "rot"))
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (x, y, w, h, rotation)):
        return False
    theta = math.radians(rotation)
    c, s = abs(math.cos(theta)), abs(math.sin(theta))
    dx, dy = (w*c + h*s)/2, (h*c + w*s)/2
    return w > 0 and h > 0 and dx <= x+w/2 <= 1242-dx and dy <= y+h/2 <= 1656-dy


def _cover_ok(spec):
    ref = spec["cover_ref"]
    if spec.get("type") == "firstpage":
        return spec.get("ref") == ref and _full_slot(spec)
    if spec.get("type") == "page":
        return (spec.get("ref") == ref and not any(spec.get(k) for k in ("cut", "crop", "frame", "trim", "title"))
                and spec.get("fit", "auto") in ("auto", "raw"))
    slots = [e for e in spec.get("elements", []) if e.get("kind") in ("img", "shot")
             and (e.get("ref") or e.get("src")) == ref]
    return spec.get("type") == "free" and len(slots) == 1 and _full_slot(slots[0])


def _cards(images):
    errors, seen, boxes, sources = [], set(), set(), set()
    for i, raw in enumerate(images, 1):
        image = resolved(raw)
        elements = image.get("elements", [])
        cards = [e for e in elements if "card" in e]
        if image.get("cover_ref") or any("card" not in e and
                re.fullmatch(r"D[0-9]+:[0-9]+", str(e.get("ref") or e.get("src"))) for e in elements):
            errors.append(f"第{i}张评语不另拼书封或整页，原卡需标明 card。")
        if image.get("type") != "free" or len(cards) not in (6, 8):
            errors.append(f"第{i}张评语需在 free 版式排 6 或 8 条独立原卡。")
        for card in cards:
            ref, index, crop = card.get("ref", ""), card["card"], card.get("crop")
            if (card.get("kind") != "img" or not re.fullmatch(r"D[0-9]+:[1-9][0-9]*", str(ref))
                    or type(index) is not int or index < 1):
                errors.append(f"第{i}张评语请标明原 PDF 页 ref 和正整数原卡编号 card。")
                continue
            sources.add(ref.split(":")[0])
            if (not isinstance(crop, list) or len(crop) != 4 or any(type(v) not in (int, float) for v in crop)
                    or not (0 <= crop[0] < crop[2] <= 1 and 0 <= crop[1] < crop[3] <= 1)
                    or card.get("fit") != "contain" or card.get("cut") or card.get("trim", True)):
                errors.append(f"第{i}张 {ref} 第{index}卡需用 crop 框出整卡、fit=contain、trim=false。")
                continue
            if (ref, index) in seen or (ref, tuple(crop)) in boxes:
                errors.append(f"第{i}张 {ref} 第{index}卡与本篇已有评语重复。")
            seen.add((ref, index))
            boxes.add((ref, tuple(crop)))
    if len(sources) > 1:
        errors.append("同一篇评语不得跨 PDF 混排。")
    return errors


def check_images(note):
    """保留显式的每个位置。超限先调整规划，不能截断或重复补齐。"""
    images = note.get("images")
    if not isinstance(images, list) or not images:
        return ["至少需要一张成图，首图计入总数。"]
    lo = note.get("min_images", MIN_IMAGES)
    if type(lo) is not int or not MIN_IMAGES <= lo <= MAX_IMAGES:
        return [f"最少张数 min_images 须为 {MIN_IMAGES}–{MAX_IMAGES}，请调整旧规划。"]
    if not lo <= len(images) <= MAX_IMAGES:
        return [f"图片 {len(images)} 张（含首图共 {lo}–{MAX_IMAGES} 张），请调整规划，不自动裁减。"]
    first = resolved(images[0])
    if any(s.get("category") == "评语" or s.get("品类") == "评语" for s in (note, first)):
        return _cards(images)
    if first.get("cover_ref") and not _cover_ok(first):
        return ["首图需完整展示自制册原封面 cover_ref，不裁切、不移出画面，请使用 fit=contain、trim=false。"]
    return []
