#!/usr/bin/env python3
"""规划表.csv → batch.json。AI 只填规划表（每篇一行），这里按路线展开成出图配置；写法见 SKILL.md「③ 规划」末尾。

用法: python3 plan.py <项目>            # 读 <项目>/规划表.csv，写 <项目>/batch.json（已有 batch.json 先备份成 batch.bak.json）

展开只做「翻译」，不改任何规则：标题、正文、标签原样写入；张数、字数等由出图脚本的校验和 run.py qa 把关。
"""
import csv
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".deps"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths import project, route_of  # noqa: E402

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def cell(row, *names):
    for n in names:
        if n in row and row[n] is not None:
            return row[n].strip()
    return ""


def text(s):
    return s.replace("\\n", "\n")


def nums(s):
    """'1,2' / '2-23' / '2-5,8' → [..]"""
    out = []
    for part in re.split(r"[,，、\s]+", s.strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*[-–~]\s*(\d+)", part)
        out += list(range(int(m.group(1)), int(m.group(2)) + 1)) if m else [int(part)]
    return out


def refs(s):
    """'D01:3-8, D02:5' → ['D01:3', …, 'D02:5']；图片路径原样保留。"""
    out = []
    for part in re.split(r"[,，、;；\s]+", s.strip()):
        if not part:
            continue
        m = re.fullmatch(r"(D\d+):(\d+)\s*[-–~]\s*(\d+)", part)
        if m:
            out += [f"{m.group(1)}:{k}" for k in range(int(m.group(2)), int(m.group(3)) + 1)]
        else:
            out.append(part)
    return out


def tags_list(s):
    return [t for t in re.split(r"[#、,，\s]+", s) if t]


def tags_str(s):
    return "#" + "#".join(tags_list(s))


def jobj(s, where):
    if not s:
        return {}
    try:
        v = json.loads(s)
    except json.JSONDecodeError as e:
        sys.exit(f"❌ {where} 不是合法 JSON：{e}\n   内容：{s}")
    return v


def lines_of(s):
    return [x.strip() for x in re.split(r"\s*/\s*|\n|\\n", s) if x.strip()]


# ---------------------------------------------------------------- 资料路线
def anns_of(s):
    """'D01:3=这页必背; #2=先背这版' → {'D01:3': [...], '#2': [...]}"""
    out = {}
    for part in re.split(r"[;；]\s*", s.strip()):
        if "=" not in part:
            continue
        k, t = part.split("=", 1)
        out.setdefault(k.strip(), []).append({"t": t.strip(), "at": "auto"})
    return out


def material_note(row, i):
    ctype = cell(row, "封面类型") or "poster"
    cover = {"type": ctype}
    words = cell(row, "封面文案")
    if ctype == "firstpage":
        cover["title"] = text(words)
    elif words:
        cover["lines"] = lines_of(words)
    cover.update(jobj(cell(row, "封面参数"), f"第 {i} 篇「封面参数」"))
    frame = cell(row, "边框")
    if frame and ctype == "firstpage":
        cover.setdefault("frame", frame)
    anns = anns_of(cell(row, "批注"))
    images = [cover]
    shots = []

    def flush_shots():
        if shots:
            images.append({"type": "shot", "src": list(shots)})
            shots.clear()

    for item in [x.strip() for x in re.split(r"[;；]", cell(row, "目录")) if x.strip()]:
        if item.startswith("{"):
            flush_shots()
            images.append(jobj(item, f"第 {i} 篇「目录」"))
        elif re.search(r"\.(png|jpe?g|webp)$", item, re.I):
            shots.append(item)
        elif item == "filelist":
            flush_shots()
            images.append({"type": "filelist"})
        else:
            flush_shots()
            images += [{"type": "page", "ref": r} for r in refs(item)]
    flush_shots()
    images += [{"type": "page", "ref": r} for r in refs(cell(row, "资料页"))]
    for k, sp in enumerate(images, 1):
        key = sp.get("ref")
        got = anns.get(f"#{k}", []) + (anns.get(key, []) if key else [])
        if got and k > 1:
            sp["ann"] = got
        if frame and k > 1 and sp.get("type") == "page":
            sp.setdefault("frame", frame)
    note = {"封面": ctype, "角度": cell(row, "角度"), "标题": cell(row, "标题"),
            "正文": text(cell(row, "正文")), "标签": tags_str(cell(row, "标签")), "images": images}
    if cell(row, "最少张数"):
        note["min_images"] = int(cell(row, "最少张数"))
    return note


# ---------------------------------------------------------------- PPT 路线
SMALL_AS_INFO = {"vside", "vgrid"}


def ppt_note(row, i):
    layout = cell(row, "首图布局") or "sandwich"
    display = cell(row, "展示方式") or "pair"
    cover = {"layout": layout, "pages": nums(cell(row, "首图页码") or "1")}
    t = text(cell(row, "首图标题"))
    small = text(cell(row, "首图小字"))
    if t and layout not in ("strip", "scene"):
        cover["title"] = t
    if small and layout not in ("strip", "scene"):
        cover["info" if layout in SMALL_AS_INFO else "sub"] = small
    tpl = cell(row, "版式模板")
    if tpl:
        cover.update({"layout": "free", "template": tpl})
    note = {"title": cell(row, "标题"), "body": text(cell(row, "正文")), "tags": tags_list(cell(row, "标签")),
            "style": {}, "cover": cover, "display": display, "display_pages": nums(cell(row, "展示页码") or "")}
    if cell(row, "色卡"):
        note["style"]["palette"] = cell(row, "色卡")
    if cell(row, "字体"):
        note["style"]["font"] = cell(row, "字体")
    if cell(row, "品类"):
        note["category"] = cell(row, "品类")
    note.update(jobj(cell(row, "高级"), f"第 {i} 篇「高级」"))
    return note


def main(a):
    if not a:
        sys.exit(__doc__)
    proj = project(a[0])
    route = route_of(proj)
    csv_path = proj / "规划表.csv"
    if not csv_path.exists():
        sys.exit(f"❌ 没有 {csv_path}：先按 SKILL.md「③ 规划」填好规划表（用户确认过的规划）")
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]
    bp = proj / "batch.json"
    old = json.loads(bp.read_text(encoding="utf-8")) if bp.exists() else {}
    if route == "ppt":
        batch = {k: v for k, v in old.items() if k != "notes"} or {"slides_dir": "slides", "out_root": ".", "style": {}}
        mats = {d.name: f"materials/{d.name}" for d in sorted((proj / "materials").glob("*")) if d.is_dir()}
        if mats:
            batch.setdefault("materials", mats)
        batch["notes"] = [ppt_note(r, i) for i, r in enumerate(rows, 1)]
    else:
        batch = {k: v for k, v in old.items() if k != "notes"} or {"scale": 2, "style": {"hand": "09", "hl": "yellow"}}
        batch["notes"] = [material_note(r, i) for i, r in enumerate(rows, 1)]
    for row, note in zip(rows, batch["notes"]):
        for col, key in (("主推主题","topic"), ("主推页","focus_page")):
            if cell(row,col):
                note[key] = cell(row,col)
        if route == "material":
            if cell(row,"原封面"):
                note["images"][0]["cover_ref"] = cell(row,"原封面")
            if cell(row,"配色"):
                note["colors"] = [v for v in re.split(r"[，、,\s]+", cell(row,"配色")) if v]
            if cell(row,"品类"):
                note["category"] = cell(row,"品类")
    from template_memory import Batch
    draft = "--check" in a
    batch.pop("approved_pages",None)
    checked = Batch(proj, route, batch, draft=draft)
    if route == "ppt":
        from ppt.preflight import outline, report
        plan = report(proj, batch, checked.plans)
        print(plan)
        if not draft:
            batch["approved_pages"] = {str(i):outline(ims) for i,ims in checked.plans.items()}
            (proj/"配套排版.md").write_text(plan, encoding="utf-8")
    if draft:
        print("预检通过。未生图、未写 batch.json、未占用模板。")
        return
    if bp.exists():
        shutil.copy(bp, proj / "batch.bak.json")
    bp.write_text(json.dumps(batch, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"✓ {len(rows)} 篇 → {bp}" + ("（旧的已备份为 batch.bak.json）" if old else ""))
    pyc = "python" if os.name == "nt" else "python3"
    run_py = Path(__file__).resolve().parent / "run.py"
    print(f'下一步：{pyc} "{run_py}" build "{proj}"')


if __name__ == "__main__":
    main(sys.argv[1:])
