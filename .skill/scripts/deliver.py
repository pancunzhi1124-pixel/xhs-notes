"""Copy final note images into one fresh, source-ordered directory per delivery."""
import argparse
from collections import defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths
from template_layouts import MATERIAL, PPT, template


def default_root():
    return Path("D:/") if os.name == "nt" else Path.home() / "笔记图"


def _json(path):
    if path.is_symlink():
        raise SystemExit(f"不读取链接的项目文件：{path}")
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}


def _label(text):
    # Names, including template titles and project metadata, are never paths.
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(text)).strip(" .")[:80].rstrip(" .")
    value = re.sub(r"\.{2,}", "_", value)
    if re.fullmatch(r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?", value):
        value = "_" + value
    return value or "未命名"


def _new_output(root, name):
    label = _label(name or datetime.now().strftime("笔记图_%Y%m%d_%H%M%S"))
    root.mkdir(parents=True, exist_ok=True)
    for number in range(1, 1000000):
        candidate = root / (label if number == 1 else f"{label}_{number:02d}")
        try:
            candidate.mkdir(exist_ok=False)
            return candidate
        except FileExistsError:
            continue
    raise SystemExit("交付目录重名过多，请改用另一个名称。")


def _inside(root, path):
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise SystemExit(f"拒绝读取项目外的文件或链接：{path}")
    return path


def _indices(items):
    if items is None:
        return None
    if isinstance(items, str):
        items = items.split(",")
    if isinstance(items, int):
        items = [items]
    try:
        result = {int(str(n)) for n in items}
    except ValueError:
        raise SystemExit("--only 请填写正整数篇号，用逗号分开。")
    if not result or min(result) < 1:
        raise SystemExit("没有有效的交付篇号。")
    return result


def _images(folder, note):
    files = {}
    for image in folder.iterdir():
        match = re.fullmatch(r"([0-9]{2})\.(?:png|jpe?g|webp)", image.name, re.I)
        if not match or match[1] == "00":
            continue
        _inside(folder.resolve(), image)
        n = int(match[1])
        if n in files or not image.is_file() or not image.stat().st_size:
            raise SystemExit(f"成品图号重复或文件无效：{image}")
        files[n] = image
    count = note.get("_planned_count") or len(note.get("images") or files)
    if not count or set(files) != set(range(1, count + 1)):
        raise SystemExit(f"成品缺图或图号与本篇规划不符：{folder}")
    return [files[k] for k in sorted(files)]


def _layout(note, route, number):
    cover = (note.get("images") or [note.get("cover") or {}])[0]
    if isinstance(cover, dict):
        if cover.get("template"):
            return cover["template"]
        if cover.get("layout") or cover.get("type"):
            try:
                code = template(route, cover)
                label = (PPT if route == "ppt" else MATERIAL).get(code)
                if label:
                    return label
            except (SystemExit, KeyError, TypeError, ValueError):
                pass  # Older templates may have been removed since rendering.
    return note.get("角度") or note.get("title") or note.get("标题") or f"笔记{number:02d}"


def _project(proj, only):
    info = _json(proj / "project.json")
    batch = _json(proj / "batch.json")
    route = info.get("route") or paths.route_of(proj)
    output = _inside(proj, proj / batch.get("out_root", ".")) if route == "ppt" else proj
    notes = batch.get("notes")
    ready = {}
    for folder in output.glob("笔记[0-9]*"):
        match = re.fullmatch("笔记([0-9]{2,})", folder.name)
        if match and folder.is_dir():
            i = int(match[1])
            if i and (notes is None or i <= len(notes)) and folder.name == f"笔记{i:02d}":
                ready[i] = folder
    if not ready or (only is not None and only - ready.keys()):
        raise SystemExit(f"找不到要导出的成品笔记：{proj}")
    inputs = [Path(p).expanduser() for p in info.get("sources", [])]
    source = info.get("identity_main") or info.get("main") or (inputs[0] if inputs else proj)
    source = (proj / Path(source).expanduser()).resolve()
    roots = info.get("source_roots") or [p for p in inputs if p == source or p in source.parents]
    order = info.get("source_order") or []
    entries = []
    for i in sorted(only if only is not None else ready):
        note = notes[i - 1] if notes else {}
        if route == "ppt":
            plan = batch.get("approved_pages",{}).get(str(i))
            if plan:
                note = dict(note, _planned_count=len(plan))
            elif note.get("materials",batch.get("materials")):
                note = dict(note, images=[])
        folder = _inside(proj, ready[i])
        files = _images(folder, note)
        entries.append((_layout(note, route, i), files))
    return source, entries, [(proj / p).resolve() for p in roots], [(proj / p).resolve() for p in order]


def _natural(p):
    return tuple((0, int(x)) if x.isascii() and x.isdigit() else (1, x.casefold())
                 for x in re.split("([0-9]+)", p.as_posix()))


def _rank(source, order):
    return next((i for i, p in enumerate(order) if p == source or p in source.parents), len(order))


def _destinations(groups, roots, order):
    """Preserve nested source folders and give each sibling a stable ordinal."""
    if order or roots:
        sequence = sorted(groups, key=lambda s: (_rank(s, order), _rank(s, roots), _natural(s)))
    else:
        sequence = list(groups)
    parents = [s.parent for s in sequence]
    parents.extend(p.parent for p in roots if p not in groups and any(p in s.parents for s in groups))
    try:
        base = Path(os.path.commonpath(parents))
    except ValueError:  # Material from several drives.
        base = None
    siblings = defaultdict(dict)
    for src in sequence:
        path = Path()
        folders = src.parent.relative_to(base).parts if base else src.parent.parts[1:]
        for idx, text in enumerate((*folders, src.name)):
            leaf = idx == len(folders)
            key = (text, leaf)
            children = siblings[path]
            if key not in children:
                label = src.stem if leaf and not src.is_dir() else text
                number = f"{len(children) + 1:02d}"
                label = _label(label)
                # A correctly numbered source directory keeps its original prefix.
                children[key] = label if re.match(number + r"[ _.\-、]", label) else f"{number}_{label}"
            path /= children[key]
        notes = groups[src]
        for idx, (title, files) in enumerate(notes, 1):
            sub = path / f"{idx:02d}_{_label(title)}" if len(notes) > 1 else path
            yield sub, files


def export(projects, only=None, root=None, name=None, sources=None):
    """Return the new directory. 'only' accepts note numbers or a per-project map."""
    if isinstance(projects, (str, Path)):
        projects = [projects]
    groups = defaultdict(list)
    roots, order = [], []
    if isinstance(only, dict):
        only = {paths.project(k).resolve(): _indices(v) for k, v in only.items()}
    else:
        only = _indices(only)
    for proj in dict.fromkeys(paths.project(p).resolve() for p in projects):
        if isinstance(only, dict) and proj not in only:
            continue
        selected = only[proj] if isinstance(only, dict) else only
        src, notes, parents, sequence = _project(proj, selected)
        groups[src].extend(notes)
        roots.extend(parents)
        order.extend(sequence)
    if not groups:
        raise SystemExit("没有可交付的笔记。")
    if sources:
        if isinstance(sources, (str, Path)):
            sources = [sources]
        roots = [Path(p).expanduser().resolve() for p in sources]
        order = []
        if any(_rank(src, roots) == len(roots) for src in groups):
            raise SystemExit("--source 没有包含全部待交付的源文件。")
    plan = list(_destinations(groups, list(dict.fromkeys(roots)), list(dict.fromkeys(order))))
    dest = _new_output(Path(root or default_root()).expanduser().resolve(), name)
    for relative, files in plan:
        folder = _inside(dest, dest / relative)
        folder.mkdir(parents=True, exist_ok=False)
        for image in files:
            with image.open("rb") as source, (folder / image.name).open("xb") as target:
                shutil.copyfileobj(source, target)
    print(f"已导出 {len(plan)} 组、{sum(len(f) for _, f in plan)} 张笔记图：{dest}")
    return dest


def main(a=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+")
    parser.add_argument("--only", help="只导出指定篇号，例如 1,3")
    parser.add_argument("--source", action="append", help="按原顺序指定源文件或目录，可重复")
    parser.add_argument("--root", help="交付根目录")
    parser.add_argument("--name", help="本次总目录名，重名自动顺延")
    args = parser.parse_args(a)
    projects = list(dict.fromkeys(paths.project(p).resolve() for p in args.projects))
    result = export(projects, args.only, args.root, args.name, args.source)
    return result, projects


if __name__ == "__main__":
    main()
