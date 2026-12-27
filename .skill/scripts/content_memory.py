"""Per-layout topic and source-use metadata. Only integers, fixed enums, colors and digests leave the device."""
from collections import defaultdict
import hashlib
from pathlib import Path
import re
import unicodedata

from visual_codes import link

TOPICS = ("其他","计划","复习","预习","检测","实践","活动","评语","解题","班会","家长会","教学","游戏","配套","阅读","统计","灯谜","闯关")
KINDS = dict(b="原封面", f="重点", c="首图", i="内页", k="原卡", w="配套")
META = ("u1","r1","c1","c2","v1","j1")
REF = re.compile(r"D(\d+):(\d+)", re.I)


def _digest(text):
    return hashlib.blake2s(text.encode("utf8"),digest_size=7).hexdigest()


def _topic(note, tag):
    value = note.get("topic") or note.get("角度") or note.get("title") or note.get("标题")
    if not value:
        return set()
    normalized = re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC",str(value)).casefold())
    if not normalized:
        raise SystemExit("主推主题需写出具体内容。")
    category = max(range(1,len(TOPICS)),key=lambda n:normalized.rfind(TOPICS[n]))
    if TOPICS[category] not in normalized:
        category=0
    flag = "t" if note.get("topic") else "a"
    return {"u1"+tag+flag+f"{category:02d}"+_digest(normalized)}


def _runs(nums):
    start = end = None
    for n in sorted(set(nums)):
        if end is not None and n != end+1:
            yield f"{start}-{end}" if start != end else str(start)
            start = None
        if start is None:
            start = n
        end = n
    if end is not None:
        yield f"{start}-{end}" if start != end else str(start)


def _ranges(tag, kind, doc, nums):
    prefix = f"r1{tag}{kind}{doc}_"
    code = prefix
    for seg in _runs(nums):
        if len(prefix+seg)>32:
            raise SystemExit("原页或原卡编号过长，请检查规划。")
        if len(code)+1+len(seg)>32 and code!=prefix:
            yield code
            code = prefix
        code += ("_" if code!=prefix else "") + seg
    if code!=prefix:
        yield code


def _sources(im):
    """Extract visible references including backgrounds, thumbnails, shots and free template slots."""
    from material.limits import resolved
    im = resolved(im)
    def one(v):
        if isinstance(v, dict):
            return v.get("ref") or v.get("src"), v.get("card")
        return v, None
    kind = im.get("type")
    if im.get("ref"):
        yield im["ref"], None
    if kind in ("free","product"):
        bg = im.get("bg")
        if bg:
            for v in bg if isinstance(bg,list) else [bg]:
                if isinstance(v,dict) or (isinstance(v,str) and not v.startswith("#")):
                    yield one(v)
    for v in im.get("pages", []):
        yield one(v)
    if kind in ("shot","photo") and im.get("src"):
        src = im["src"]
        for v in src if isinstance(src,list) else [src]:
            yield one(v)
    for e in im.get("elements",[]):
        if e.get("kind") in ("img","shot") and e.get("role")!="decoration":
            yield one(e)


def book_shape(im):
    """A book and the same-size inserts cannot be renewed just by moving them."""
    if not im.get("cover_ref"):
        return None
    from material.limits import resolved
    slots = sorted((int(e.get("w",0)), int(e.get("h",0))) for e in resolved(im).get("elements",[])
                   if e.get("kind") in ("img","shot") and e.get("role")!="decoration"
                   and _canonical(e.get("ref") or e.get("src")))
    return "j1"+_digest(str(slots)) if slots else None


def _file_id(root, src):
    path = Path(root) / src
    if path.is_file():
        from source_identity import identify_file
        return identify_file(path)[:16]
    return _digest(str(path.resolve()))


def _canonical(ref):
    m = REF.fullmatch(str(ref))
    if m:
        return str(int(m[1])), int(m[2])
    m = re.search(r"(?:^|/)pages/D(\d+)/p-(\d+)\.png$", str(ref).replace("\\","/"), re.I)
    if m:
        return str(int(m[1])), int(m[2])
    return None


def collect(root, route, note, images, primary):
    tag = link(primary)
    info = _topic(note,tag)
    groups = defaultdict(set)
    seen, cover_refs, docs = {}, [], {}
    book = images[0].get("cover_ref")
    focus = note.get("focus_page")
    chosen = _canonical(focus)
    if route=="ppt" and focus and str(focus).isdigit():
        chosen = ("0", int(focus))
    def add(key, pos):
        if key in seen:
            raise SystemExit(f"篇内原页重复，图 {seen[key]} 与图 {pos} 使用了同一原页或原卡，请换页。")
        seen[key]=pos
    for pos, im in enumerate(images,1):
        if route=="ppt":
            from ppt.sequence import page_numbers
            if im.get("layout")=="doc":
                for j,fp in enumerate(im.get("files") or [im["file"]]):
                    fp=Path(fp)
                    fid = _file_id(root,fp)
                    add(("file",fid),pos)
                    info.add("v1"+tag+"w"+fid)
                    match=re.search(r"(\d+)$",fp.stem)
                    doc = docs.setdefault(im.get("material"), len(docs)+1)
                    n = im.get("doc_pages") or []
                    groups["w",str(doc)].add(n[j] if j<len(n) else (int(match[1]) if match else pos))
                continue
            refs = [(("0",n),None,None) for n in page_numbers(im)]
        else:
            refs = [(_canonical(src),card,src) for src,card in _sources(im) if src]
        for key,card,src in refs:
            if key is None:
                fid = _file_id(root,src)
                add(("file",fid),pos)
                info.add("v1"+tag+("c" if pos==1 else "i")+fid)
                continue
            doc, page = key
            if page <= 0:
                raise SystemExit("原页从第 1 页开始。")
            if card is not None:
                if key in seen or type(card) is not int or card<1:
                    raise SystemExit("原卡重复使用整页或卡号无效。")
                add((doc,page,card),pos)
                groups["k",f"{doc}-{page}"].add(card)
                continue
            if ("k",f"{doc}-{page}") in groups:
                raise SystemExit("整页和其中的原卡重复。")
            add(key,pos)
            kind = "i" if pos!=1 else ("b" if key==_canonical(book) else "c")
            groups[kind,doc].add(page)
            if kind=="c":
                cover_refs.append(key)
    if focus and chosen not in cover_refs:
        raise SystemExit("主推页须为首图中实际展示的重点内页，不得填作原封面。")
    if book and (not chosen or not note.get("topic")):
        raise SystemExit("自制册需指定不同于原封面的主推页，并写明主推主题。")
    if chosen:
        groups["f",chosen[0]].add(chosen[1])
    for (kind,doc), nums in groups.items():
        info.update(_ranges(tag,kind,doc,nums))
    if route=="material" and note.get("colors"):
        colors = note["colors"]
        if not isinstance(colors,list) or not 1<=len(colors)<=4 or not all(
                re.fullmatch(r"#[a-fA-F0-9]{6}",str(c)) for c in colors):
            raise SystemExit("资料配色请按底色、主色、文字、强调色填 1–4 个 #RRGGBB。")
        info.add("c1"+tag+"".join(c[1:].lower() for c in colors))
    return info


def sampled(primary, path):
    from PIL import Image
    with Image.open(path) as im:
        im.thumbnail((96,128))
        top = sorted(im.convert("RGB").quantize(colors=6).convert("RGB").getcolors(),reverse=True)[:4]
    return "c2"+link(primary)+"".join(bytes(rgb).hex() for _,rgb in top)


def verify(history, new, warn=True):
    """Metadata is tied to the layout. Reuse of a supporting page is a preference, not a veto."""
    topics = {v[11:] for v in history if v.startswith("u1")}
    focus = {v[9:] for v in history if v.startswith("r1") and v[8]=="f"}
    palettes = [bytes.fromhex(v[8:]) for v in history if v.startswith("c1")]
    for v in sorted(new):
        if v.startswith("u1") and v[8]=="t":
            if v[11:] in topics:
                raise SystemExit("主推主题已用过，请换一个具体问题或任务。")
            topics.add(v[11:])
        if v.startswith("r1") and v[8]=="f":
            if v[9:] in focus and warn:
                print("⚠️ 主推页曾用过，有其他合适原页时优先换页，页少时复核新问题与组合。")
            focus.add(v[9:])
        if v.startswith("c1"):
            rgb=bytes.fromhex(v[8:])
            if any(len(old)==len(rgb) and max(abs(x-y) for x,y in zip(old,rgb))<=12 for old in palettes):
                raise SystemExit("资料配色与同批或历史过近，请另选色组。")
            palettes.append(rgb)


def describe(values):
    rows=defaultdict(list)
    for v in sorted(values):
        if v.startswith("u1"):
            rows[v[2:8]].append("主题 "+TOPICS[int(v[9:11])]+" #"+v[11:19])
        elif v.startswith("r1"):
            doc, pages = v[9:].split("_",1)
            label = ("PPT" if doc=="0" else ("配套"+doc if v[8]=="w" else "D"+doc.zfill(2)))
            rows[v[2:8]].append(f"{KINDS[v[8]]} {label}:{pages.replace('_',',')}")
        elif v.startswith(("c1","c2")):
            rows[v[2:8]].append("配色 "+" ".join("#"+v[j:j+6].upper() for j in range(8,len(v),6)))
        elif v.startswith("v1"):
            rows[v[2:8]].append(("配套" if v[8]=="w" else "图片")+" #"+v[9:17])
    for tag, fields in sorted(rows.items()):
        print("内容",tag," · ","；".join(fields))
