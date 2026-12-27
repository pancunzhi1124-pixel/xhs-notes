"""PPT-only checks based on rendered slide sizes, before any artwork is required."""
import hashlib
from pathlib import Path

from PIL import Image
from ppt import compose
from source_identity import identify_file
from template_layouts import template
from visual_codes import pack, link, details


def geometry(boxes):
    """Sort into rows, then columns. Text, whole-group translation and draw order are immaterial."""
    rows = []
    for x,y,w,h in sorted(boxes, key=lambda b:b[1]+b[3]/2):
        if min(w,h) <= 0:
            raise SystemExit("原页区域没有可用空间，请缩减标题或调整构图。")
        if not rows or abs(y+h/2-rows[-1][0][1]) > .35*min(h,rows[-1][0][3]):
            rows.append([])
        rows[-1].append((x+w/2,y+h/2,w,h))
    if not rows:
        raise SystemExit("定制封面缺少真实 PPT 原页。")
    shape = "".join(format(len(row),"x") for row in rows)
    sizes = [(w,h) for row in rows for _,_,w,h in sorted(row)]
    # Include each box in the signature. Keep representative dimensions readable.
    widths = list(dict.fromkeys(sizes))
    size = "_".join(f"{w}x{h}" for w,h in widths)
    if len(widths)==1 and len(shape)<=8:
        return "g"+shape+"_"+size
    if shape in ("12","122","1222") and len(set(sizes[1:]))==1:
        return "g"+shape+"_"+size
    digest = hashlib.blake2s(str((shape,sizes)).encode(),digest_size=7).hexdigest()
    return "g"+shape[:6]+"_"+str(max(w for w,h in sizes))+"_"+digest


def label(code):
    if not code.startswith("g"):
        return code
    shape, *sizes = code[1:].split("_")
    name = {"122":"上一下四","12":"上一下二","1222":"上一下六","11":"上下双图",
            "111":"竖排三图","2222":"八宫格","222":"六宫格","1":"单主图"}.get(shape,"各行图数 "+shape)
    if "x" in sizes[0]:
        return name+"（"+"、".join(s.replace("x","×") for s in sizes)+" px）"
    return f"{name}（最大宽 {sizes[0]} px）"


def _title(im, style, colors):
    kind = im["layout"]
    font = style["font"]
    if kind == "free":
        els = (compose.load_layout(im["template"]) if im.get("template") else im).get("elements",[])
        for el in els:
            if el["type"] not in ("text","vtext"):
                continue
            t = el.get("text","")
            if not t or (t.startswith("$") and not im.get(t[1:])):
                continue
            fg = el.get("color")
            if fg:
                colors[2] = colors[("bg","bg2","text","accent").index(fg[1:])] if fg in (
                    "@bg","@bg2","@text","@accent") else fg
            if el["type"]=="text" and not el.get("max_w"):
                font = el.get("font") or font
            return font, "自由"
    if not im.get("title"):
        return font, "无标题"
    return font, {"vgrid":"右竖","vside":"左竖","sandwich":"中间"}.get(kind,"顶部")


def design(root, batch, note, slides, ratio, draft=False):
    """Resolve exactly the cover style from the same three layers as compose.render."""
    images = note.get("images") or [note.get("cover") or
              {"layout":"pair" if note.get("display")=="trio" else note.get("display"),
               "pages":(note.get("display_pages") or list(range(1,len(slides)+1)))[:3 if note.get("display")!="pair" else 2]}]
    ids = set()
    cover = images[0]
    primary = None
    for i, im in enumerate(images):
        if any(not 1 <= p <= len(slides) for p in compose.page_list(im)):
            raise ValueError("PPT 页码越界")
        if i and not (im.get("template") or im.get("layout") in ("free","hero","vgrid","grid8","strip")):
            continue
        if im.get("layout") in ("scene","doc"):
            ids.add(template("ppt",im))
            continue
        spec = dict(im,style={**note.get("style",{}), **im.get("style",{})})
        code = geometry(compose.measure_slots(spec,batch,slides,ratio))
        ids.add(code)
        if i==0:
            primary = code
    if primary is None:
        return ids
    style = {**compose.DEFAULT_STYLE, **batch.get("style",{}), **note.get("style",{}), **cover.get("style",{})}
    palette = compose.PALETTES.get(style["palette"])
    if not palette:
        raise SystemExit("未知色卡，请选择内置色卡或在 style 设置四个色值。")
    colors = [style.get(k) or palette[k] for k in ("bg","bg2","text","accent")]
    if style["texture"] != "gradient":
        colors[1] = colors[0]
    if style.get("line") and style["line"]!="none":
        colors[3]=style["line"]
    font, title = _title(cover, style, colors)
    art = style.get("art_bg")
    stickers = style.get("decorations",[])
    media = int(bool(art))+2*int(bool(stickers))
    visual = pack(primary, colors, font, title, style.get("motif","无"),
                  style.get("illustration","简洁"),style["texture"],media)
    ids.add(visual)
    print(label(primary),"·",details(visual))
    if draft:
        print("生图用色要求：沿用本方案的主题色，避开以上历史色组和同批其他方案；给真实原页及标题留白。")
    if not draft:
        assets = ([art] if art else []) + [item["src"] for item in stickers]
        for other in images[1:]:
            if other.get("layout") in ("doc","scene"):
                continue
            page_style = {**batch.get("style",{}), **note.get("style",{}), **other.get("style",{})}
            if page_style.get("art_bg"):
                assets.append(page_style["art_bg"])
            assets.extend(item["src"] for item in page_style.get("decorations",[]))
        for name in dict.fromkeys(assets):
            path = compose.art_path(root,name)
            ids.add("a1"+identify_file(path)[:24])
            if name != art and not any(item["src"]==name for item in stickers):
                continue
            # Store just the dominant colors of actual art, never the generated image.
            with Image.open(path) as image:
                image.thumbnail((96,96))
                rgba = image.convert("RGBA")
                pixels = rgba.get_flattened_data() if hasattr(rgba,"get_flattened_data") else rgba.getdata()
                opaque = [(r,g,b) for r,g,b,a in pixels if a >= 96]
            if opaque:
                small = Image.new("RGB",(len(opaque),1))
                small.putdata(opaque)
                q = small.quantize(colors=4).convert("RGB")
                top = sorted(q.getcolors(),reverse=True)[:2]
                ids.add("y1"+link(primary)+("b" if art==name else "d")+
                        "".join(bytes(rgb).hex() for _,rgb in top))
    return ids


def load_slides(root, batch):
    slides = compose.load_slides(str(Path(root)/batch.get("slides_dir","slides")))
    with Image.open(slides[0]) as im:
        ratio = im.width / im.height
    return slides,ratio
