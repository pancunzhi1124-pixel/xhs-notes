#!/usr/bin/env python3
"""质检：把两条路线现有的校验和自查清单里能自动查的，统一查一遍，写《质检报告.md》。

用法: python3 qa.py <项目>

两级：
  ⛔ 拦截 —— 出图脚本原有的校验（规则 S 类）和规则里写明「不许」的硬项：必须改到清零才能交付
  ⚠️ 警告 —— 规范文档里的写作标准（如 PPT 正文 80–150 字、3–4 段）：逐条判断，改掉或说明理由
每条都标规则编号（见 references/rules-index.md），只查规则，不发明新规则。
"""
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths import project, route_of  # noqa: E402
from material.limits import check_images  # noqa: E402

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

RULES = json.loads((Path(__file__).resolve().parent / "rules.json").read_text(encoding="utf-8"))


class Report:
    def __init__(self):
        self.block, self.warn = [], []

    def b(self, rule, msg):
        self.block.append(f"[{rule}] {msg}")

    def w(self, rule, msg):
        self.warn.append(f"[{rule}] {msg}")


def img_size(p):
    try:
        from PIL import Image
        with Image.open(p) as im:
            return im.size
    except Exception:
        return None


def ann_texts(note):
    out = []
    for k, sp in enumerate(note.get("images", []), 1):
        for a in sp.get("ann", []) or []:
            out.append((k, a.get("t", "")))
    return out


def qa_material(proj, batch, r):
    R = RULES["material"]
    notes = batch.get("notes", [])
    titles, covers, combos, anns_all = Counter(), Counter(), Counter(), Counter()
    page_mentions = 0
    for i, n in enumerate(notes, 1):
        tag = f"笔记{i:02d}"
        t, body, tags = n.get("标题", ""), n.get("正文", ""), n.get("标签", "")
        lo, hi = R["title_len"]
        if not lo <= len(t) <= hi:
            r.b("S01/G04", f"{tag} 标题 {len(t)} 字（要 {lo}–{hi} 字）")
        lo, hi = R["body_len"]
        if not lo <= len(body) <= hi:
            r.b("S02/M73", f"{tag} 正文 {len(body)} 字（要 {lo}–{hi} 字）")
        for w in R["banned"]:
            if w in t + body:
                r.b("S03", f"{tag} 出现违规 / 导流词「{w}」")
        for w in R["doc_extreme_words"]:
            if w in t + body and w not in R["banned"]:
                r.w("M68", f"{tag} 出现极限词「{w}」（文案规范 1.4）")
        for w in R["doc_bookish_words"]:
            if w in body:
                r.w("M73", f"{tag} 正文有书面词「{w}」")
        tl = [x for x in tags.split("#") if x]
        if len(tl) != 10 or " " in tags:
            r.b("G03", f"{tag} 标签 {len(tl)} 个{'、含空格' if ' ' in tags else ''}（要 10 个，#a#b#c 不带空格）")
        ims = n.get("images", [])
        for issue in check_images(n):
            r.b("S04/M28", f"{tag} {issue}")
        if re.search(r"\d+\s*页", body):
            page_mentions += 1
        titles[t] += 1
        c = ims[0] if ims else {}
        covers[json.dumps(c.get("lines") or c.get("title") or c.get("pages") or c.get("bg"), ensure_ascii=False)] += 1
        combos[tuple(sp.get("ref") for sp in ims if sp.get("type") == "page")] += 1
        per_img = Counter()
        anns = ann_texts(n)
        for k, a in anns:
            per_img[k] += 1
            anns_all[a] += 1
            for w in R["ann_empty_words"]:
                if w in a:
                    r.b("M62", f"{tag} 第 {k} 张批注「{a}」是空话（{w}）：写这一页看得见的用处 / 用法 / 易错点")
            for line in a.split("\n"):
                if len(line) > 10:
                    r.w("M63", f"{tag} 第 {k} 张批注「{a}」一行超过 10 字")
        for k, c2 in per_img.items():
            if c2 > 2:
                r.w("M60", f"{tag} 第 {k} 张有 {c2} 条批注（一张最多 2 条）")
        if anns and not 3 <= len(anns) <= 8:
            r.w("M60", f"{tag} 批注 {len(anns)} 条（每篇 3–8 条）")
        nd = proj / tag
        pngs = sorted(nd.glob("[0-9][0-9].png"))
        if not pngs:
            r.b("出图", f"{tag} 还没出图")
            continue
        if len(pngs) > R["images"][1]:
            r.b("S04/M28", f"{tag} 实际出图 {len(pngs)} 张，含首图最多 {R['images'][1]} 张")
        if len(pngs) != len(ims):
            r.b("出图", f"{tag} 出了 {len(pngs)} 张，配置是 {len(ims)} 张")
        sz = img_size(pngs[0])
        if sz and sz != tuple(R["cover_size"]):
            r.w("M44", f"{tag} 封面 {sz[0]}×{sz[1]}（应为 {R['cover_size'][0]}×{R['cover_size'][1]}）")
        if not (nd / "note.json").exists() or not (nd / "预览.jpg").exists():
            r.b("G22", f"{tag} 缺 note.json 或 预览.jpg")
    for t, c in titles.items():
        if c > 1:
            r.b("M71", f"标题重复 {c} 次：「{t}」")
    for t, c in covers.items():
        if c > 1 and t not in ("null", '""'):
            r.w("M33", f"{c} 篇封面文案 / 底图一样：{t[:40]}")
    for t, c in combos.items():
        if c > 1 and t:
            r.w("M39", f"{c} 篇资料页组合完全一样（防查重）：{', '.join(x for x in t if x)[:60]}")
    for a, c in anns_all.items():
        if c > 1:
            r.w("M63", f"批注「{a}」在多篇里重复 {c} 次")
    if notes and page_mentions < len(notes) / 2:
        r.w("M02", f"正文写了 PDF 页数的只有 {page_mentions}/{len(notes)} 篇（要一半篇写）")


def qa_ppt(proj, batch, r):
    R = RULES["ppt"]
    notes = batch.get("notes", [])
    titles, openers = Counter(), Counter()
    for i, n in enumerate(notes, 1):
        tag = f"笔记{i:02d}"
        t, body, tags = n.get("title", ""), n.get("body", ""), n.get("tags", [])
        lo, hi = R["title_len"]
        if not lo <= len(t) <= hi:
            r.b("S15/P32", f"{tag} 标题 {len(t)} 字（要写满 {lo}–{hi} 字）")
        chars = len(body.replace("\n", ""))
        paras = [p for p in body.split("\n\n") if p.strip()]
        lo, hi = R["body_len_check"]
        if not lo <= chars <= hi:
            r.b("S16", f"{tag} 正文 {chars} 字（脚本底线 {lo}–{hi}）")
        elif not R["body_len_doc"][0] <= chars <= R["body_len_doc"][1]:
            r.w("P39", f"{tag} 正文 {chars} 字（文案规范 80–150 字）")
        lo, hi = R["paras_check"]
        if not lo <= len(paras) <= hi:
            r.b("S16", f"{tag} 正文 {len(paras)} 段（脚本底线 {lo}–{hi} 段，段间空一行）")
        elif not R["paras_doc"][0] <= len(paras) <= R["paras_doc"][1]:
            r.w("P39", f"{tag} 正文 {len(paras)} 段（文案规范 3–4 段）")
        for w in R["doc_banned_words"]:
            if w in t + body:
                r.w("P37", f"{tag} 出现禁用说法「{w}」")
        if len(tags) != 10 or any("#" in x for x in tags):
            r.b("G03/P42", f"{tag} 标签 {len(tags)} 个（要正好 10 个、不带 #）")
        titles[t] += 1
        openers[(body.split("\n")[0] if body else "")] += 1
        nd = proj / batch.get("out_root", ".") / tag
        pngs = sorted(nd.glob("[0-9][0-9].png"))
        if not pngs:
            r.b("出图", f"{tag} 还没出图")
            continue
        planned = batch.get("approved_pages",{}).get(str(i))
        if planned and len(planned)!=len(pngs):
            r.b("P20", f"{tag} 配套规划共 {len(planned)} 张，实际 {len(pngs)} 张。")
        if len(pngs) > 18:
            r.b("G06", f"{tag} {len(pngs)} 张（最多 18 张）")
        sz = img_size(pngs[0])
        if sz and abs(sz[0] / sz[1] - 3 / 4) > 0.01:
            r.w("P08", f"{tag} 首图 {sz[0]}×{sz[1]} 不是 3:4")
        if not (nd / "note.json").exists() or not (nd / "预览.jpg").exists():
            r.b("G22", f"{tag} 缺 note.json 或 预览.jpg")
    for t, c in titles.items():
        if c > 1:
            r.b("S17/P35", f"标题重复 {c} 次：「{t}」")
    for t, c in openers.items():
        if c > 1 and t:
            r.w("P44", f"{c} 篇开头句一样：「{t[:30]}」")


def main(a):
    if not a:
        sys.exit(__doc__)
    proj = project(a[0])
    route = route_of(proj)
    bp = proj / "batch.json"
    if not bp.exists():
        sys.exit(f"❌ {proj} 还没有 batch.json")
    batch = json.loads(bp.read_text(encoding="utf-8"))
    r = Report()
    (qa_ppt if route == "ppt" else qa_material)(proj, batch, r)
    lines = [f"# 质检报告（{'PPT 笔记' if route == 'ppt' else '资料笔记'}）", "",
             f"⛔ 拦截 {len(r.block)} 条 · ⚠️ 警告 {len(r.warn)} 条", ""]
    if r.block:
        lines += ["## ⛔ 拦截（改到清零才能交付）", ""] + [f"- {x}" for x in r.block] + [""]
    if r.warn:
        lines += ["## ⚠️ 警告（逐条判断：改掉，或在交付时说明理由）", ""] + [f"- {x}" for x in r.warn] + [""]
    lines += ["## 还要人看的（脚本查不了）", "",
              "- 有看图能力时：逐篇看 预览.jpg 和封面大图，按路线的版式规范「出图后自查」核对（资料：版式规范第 7 节；PPT：版式规范第 8 节）",
              "- 批注是不是放在空白处、有没有压字：出图时脚本找不到空白会报 ⚠️（S08），看出图日志", ""]
    out = proj / "质检报告.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:3]))
    for x in r.block[:30]:
        print("  ⛔", x)
    for x in r.warn[:30]:
        print("  ⚠️", x)
    print(f"报告: {out}")
    if r.block:
        print("下一步：按拦截项改规划表 / batch.json，重跑 run.py plan（如改了规划表）→ run.py build → run.py qa，直到拦截清零")
        sys.exit(1)
    pyc = "python" if os.name == "nt" else "python3"
    run_py = Path(__file__).resolve().parent / "run.py"
    print(f'下一步：{pyc} "{run_py}" deliver "{proj}"')


if __name__ == "__main__":
    main(sys.argv[1:])
