"""Structural template IDs. Palette, topic, filenames and original page numbers are not IDs."""
import hashlib
import json
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
PPT = {
    "ps": "两图中间标题", "p2": "顶部标题双图", "p3": "顶部标题三图", "pv": "左竖标题三图",
    "p10": "单主图", "p12": "上一下二", "p14": "上一下四", "p16": "上一下六",
    "pvg": "右竖标题七图", "p8": "八宫格", "pst": "左缩略右大图", "psc": "场景透视",
}
POSTERS = {"plain": "纯底", "grid": "方格", "dots": "点阵", "lined": "横线",
           "cream": "引号", "noise": "磨砂", "pinkmist": "弥散", "memo": "备忘录",
           "paper": "撕纸", "circle": "圆形"}
MATERIAL = {"mf": "首页加大标题", "mph": "实拍标题", "mpt": "实拍加表格",
            "mpd": "目录底产品展示", "mp0": "纯底产品展示",
            **{"mt"+k: "大字报·"+v for k, v in POSTERS.items()}}
GRIDS = {2:(2,1), 4:(2,2), 6:(3,2), 8:(4,2), 9:(3,3), 12:(4,3), 16:(4,4)}
for n, (cols, rows) in GRIDS.items():
    MATERIAL[f"mc{cols}x{rows}"] = f"{n}页拼图（{cols}列）"
    if n in (4, 6, 9, 16):
        MATERIAL[f"mp{cols}x{rows}"] = f"{n}拼背景产品展示"


def _library(route):
    folder = ASSETS / ("layouts" if route == "ppt" else "templates")
    for file in sorted(folder.glob("*.json")):
        data = json.loads(file.read_text(encoding="utf-8-sig"))
        yield file.stem, data.get("name") or file.stem, data


def _geometry(route, elements):
    shape, pictures, texts = [], [], []
    for el in elements:
        kind = el.get("type") or el.get("kind")
        if kind in ("rect", "line"):
            continue
        coords = {k: el[k] for k in ("box","xy","x","y","w","h","y0","y1") if k in el}
        shape.append(json.dumps([kind, coords], sort_keys=True, separators=(",",":")))
        if kind == "slide":
            pictures.append(el["box"][:3])
        if kind == "text" and el.get("xy"):
            texts.append(el["xy"][1])
    if not shape:
        raise SystemExit("缺少可识别的自由模板结构，请检查 elements。")
    if route == "ppt" and pictures:
        # Recognise built-in aliases including the two bundled top-title variants.
        xs, ys, widths = zip(*pictures)
        above = not texts or max(texts) < min(ys)
        if above and max(xs)-min(xs)<60 and min(widths)>900 and len(xs) in (2,3):
            return "p"+str(len(xs))
        if (above and len(xs)==8 and max(widths)-min(widths)<60 and
                len(set(xs))==2 and len(set(ys))==4):
            return "p8"
    signature = "\n".join(sorted(shape)).encode()
    return route[0]+"x"+hashlib.blake2s(signature, digest_size=12).hexdigest()


def _free(route, spec):
    name = spec.get("template")
    elements = spec.get("elements")
    if name:
        lib = list(_library(route))
        match = next((data for stem, _, data in lib if stem == name), None)
        if match is None:
            match = next((data for _, label, data in lib if label == name), None)
        if match is None:
            raise SystemExit(f"找不到自定义模板 {name}")
        if route == "ppt" or elements is None:
            elements = match.get("elements")
    return _geometry(route, elements or [])


def catalog(route):
    choices = dict(PPT if route == "ppt" else MATERIAL)
    for stem, label, data in _library(route):
        code = _geometry(route, data.get("elements", []))
        choices[code] = (choices[code]+" / " if code in choices else "") + label
    return choices


def template(route, spec):
    kind = spec.get("layout" if route == "ppt" else "type")
    if kind == "free":
        return _free(route, spec)
    n = len(spec.get("pages", []))
    if route == "ppt":
        if kind == "pair":
            return "p10" if n == 1 else "p"+str(n)
        if kind == "hero":
            return "p1"+str(min(6,max(0,n-1)))
        key = {"sandwich":"ps", "vside":"pv", "vgrid":"pvg", "grid8":"p8",
               "strip":"pst", "scene":"psc", "doc":"pdoc"}.get(kind)
    else:
        if kind == "poster":
            bg = spec.get("bg") or "grid"
            bg = {"ivory":"plain","mint":"plain","finegrid":"grid","dotgrid":"dots",
                  "yellow":"cream"}.get(bg,bg)
            if bg not in POSTERS:
                raise SystemExit("大字报底图未注册，请检查背景类型。")
            return "mt"+bg
        if kind == "photo":
            return "mpt" if spec.get("table") else "mph"
        if kind in ("product","collage"):
            if kind == "product":
                bg = spec.get("bg")
                if not isinstance(bg, list):
                    return "mpd" if bg else "mp0"
                n = len(bg)
                if n not in (4,6,9,16):
                    n = 9
            cols, rows = spec.get("grid") or GRIDS.get(n,(3,3))
            return ("mp" if kind=="product" else "mc")+f"{int(cols)}x{int(rows)}"
        key = {"firstpage":"mf","page":"mpage","shot":"mshot","filelist":"mfiles",
               "toc":"mtoc","retype":"mrt"}.get(kind)
    if not key:
        raise SystemExit(f"无法确定模板结构 {kind}，未生成。")
    return key


def keys(route, note):
    # Explicit images override cover. Count a named layout once within one note.
    images = note.get("images") or [note.get("cover") or {"layout":note.get("display")}]
    keys = {template(route, images[0])}
    for spec in images[1:]:
        if spec.get("template"):
            keys.add(template(route, spec))
    return keys
