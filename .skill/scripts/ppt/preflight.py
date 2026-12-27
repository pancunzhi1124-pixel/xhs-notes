"""Freeze only page assignments and Word templates, never local absolute paths."""
from pathlib import Path
import json

from ppt.sequence import page_numbers, EXT

NAMES = {"frame":"单页细框", "rail":"单页侧边条", "corners":"单页角标", "bands":"单页上下色带",
         "side_by_side":"双页左右并排", "stacked":"双页上下排列"}


def outline(images):
    return [[im["material"], im["doc_pages"], im["doc_style"]] if im["layout"]=="doc"
            else [im["layout"], page_numbers(im)] for im in images]


def report(root, batch, plans):
    root = Path(root)
    info = json.loads((root/"project.json").read_text(encoding="utf-8-sig"))
    sources = info.get("materials", {})
    lines=["# PPT 与配套出图安排", ""]
    for i, images in sorted(plans.items()):
        note = batch["notes"][i-1]
        docs = [(n,item) for n,item in enumerate(images,1) if item["layout"]=="doc"]
        lines += [f"## 笔记 {i:02d}", ""]
        for key, folder in (note.get("materials", batch.get("materials")) or {}).items():
            count = sum(p.is_file() and p.suffix.lower() in EXT and not p.name.startswith(".")
                        for p in (root/folder).iterdir())
            chosen = sum(im["material"]==key for n,im in docs)
            lines.append(f"- {key}　{Path(sources.get(key,key)).name}　共 {count} 页，选排 {chosen} 张")
        lines += [f"- 正文前的首图与 PPT 展示共 {len(images)-len(docs)} 张，配套 {len(docs)} 张，合计 {len(images)}/18 张。",
                  "- 配套沿用首图配色，只套用版式，保留完整原页。"] if docs else [
                  f"- PPT 共 {len(images)}/18 张。"]
        for n, im in docs:
            pages = "、".join(map(str,im["doc_pages"]))
            lines.append(f"- 第 {n:02d} 张　{im['material']} 第 {pages} 页　{NAMES[im['doc_style']]}")
        lines += [""]
        for n, im in enumerate(images,1):
            if im["layout"]!="doc":
                lines.append(f"- 第 {n:02d} 张　{im['layout']}　PPT 页 "+"、".join(map(str,page_numbers(im))))
        lines += [""]
    return "\n".join(lines)
