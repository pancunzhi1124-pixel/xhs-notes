"""Local-only, versioned content IDs. No paths, names, text or media leave this module.

OOXML compares logical text and embedded media, not layout or document properties.
PDF uses PDFium text and rendered pages (font substitution can affect rendering).
Legacy Office, Keynote and unsupported embedded codecs use exact bytes. No cross-
format matching. Directory inputs are sets; copies and filesystem order do not count.
"""
import hashlib
import os
import posixpath
from pathlib import Path
import re
import unicodedata
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile


_PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
_DECKS = {".ppt", ".pptx", ".key"}
_MATERIAL = _PICTURES | {".ppt", ".pptx", ".doc", ".docx", ".wps", ".pdf", ".xls", ".xlsx"}
_OFFICE = {
    ".pptx": ("ppt", r"slides/slide\d+\.xml"),
    ".docx": ("word", r"(?:document|header\d+|footer\d+|footnotes|endnotes)\.xml"),
    ".xlsx": ("xl", r"(?:sharedStrings|worksheets/sheet\d+)\.xml"),
}


def _digest(kind, parts):
    h = hashlib.blake2b(digest_size=16, person=b"xhs.source.v1")
    h.update(kind + b"\0")
    count = 0
    for part in parts:
        h.update(len(part).to_bytes(8, "big"))
        h.update(part)
        count += 1
    if not count:
        raise ValueError("没有可识别的素材内容")
    return h.digest()


def _pixels(im):
    if im.width * im.height > 80_000_000:
        raise ValueError("单幅图片过大，请缩小后再试")
    return _digest(b"rgba", (str(im.size).encode(), im.convert("RGBA").tobytes()))


def _picture(stream):
    from PIL import Image
    with Image.open(stream) as image:
        return _pixels(image)


def _text(value):
    return unicodedata.normalize("NFC", " ".join(value.split())).encode("utf-8")


def _pdf(path):
    import pypdfium2 as pdfium
    try:
        doc = pdfium.PdfDocument(str(path))
        pages = []
        try:
            for i in range(len(doc)):
                page = doc[i]
                try:
                    text = _text(page.get_textpage().get_text_range())
                    bitmap = page.render(scale=960 / max(page.get_size()))
                    pages.append(_digest(b"page", (text, _pixels(bitmap.to_pil()))))
                finally:
                    page.close()
        finally:
            doc.close()
    except pdfium.PdfiumError as exc:
        raise ValueError("无法读取 PDF 内容") from exc
    return _digest(b"pdf", pages)


def _xml(z, entry):
    if entry.file_size > 64 * 1024**2:
        raise ValueError("Office 文档的单个 XML 部件过大")
    data = z.read(entry)
    if b"<!DOCTYPE" in data.replace(b"\x00", b""):
        raise ValueError("不接受含 DTD 的 Office 文档")
    return ET.fromstring(data)


def _xml_text(xml):
    # Ignore namespace prefixes, run boundaries, edit IDs and formatting.
    parts = []
    for node in xml.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag in ("p", "c", "si", "br", "tab", "v", "f"):
            parts.append(" ")
        if tag in ("t", "v", "f") and node.text:
            parts.append(node.text)
    return _text("".join(parts))


def _images(z, name, xml, media):
    # Only look up archive members. Never dereference a file or network link.
    folder, filename = posixpath.split(name)
    try:
        rels = z.getinfo(folder + "/_rels/" + filename + ".rels")
    except KeyError:
        return []
    links = {rel.get("Id"): posixpath.normpath(posixpath.join(folder, rel.get("Target", ""))).lstrip("/")
             for rel in _xml(z, rels) if rel.get("TargetMode") != "External"}
    return [media[links[value]] for node in xml.iter() for key, value in node.attrib.items()
            if key.rsplit("}", 1)[-1] in ("embed", "id") and links.get(value) in media]


def _office(path, suffix):
    root, body = _OFFICE[suffix]
    contents, media, parts = [], {}, []
    with ZipFile(path) as z:
        if sum(x.file_size for x in z.infolist()) > 2 * 1024**3:
            raise ValueError("Office 文档解包后过大")
        for entry in z.infolist():
            if entry.is_dir() or not entry.filename.startswith(root + "/"):
                continue
            part = entry.filename.partition("/")[2]
            if re.fullmatch(body, part) or re.fullmatch(r"(?:charts/chart|diagrams/data)\d+\.xml", part):
                parts.append(entry)
            elif part.startswith("media/") and entry.file_size:
                with z.open(entry) as stream:
                    if Path(part).suffix.lower() in _PICTURES:
                        media[entry.filename] = _picture(stream)
                    else:
                        media[entry.filename] = _digest(b"media", iter(lambda: stream.read(1024**2), b""))
        if not any(re.fullmatch(root + "/" + body, entry.filename) for entry in parts):
            raise ValueError("Office 文档缺少正文")
        for entry in parts:
            xml = _xml(z, entry)
            text = _xml_text(xml)
            images = _images(z, entry.filename, xml, media) if media else []
            if text or images:
                contents.append(_digest(b"part", [text] + images))
    return _digest(root.encode(), sorted(contents) + sorted(set(media.values())))


def identify_file(path):
    """Return a 32-character ID of a single supported file, or raise ValueError."""
    path = Path(path)
    suffix = path.suffix.lower()
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("源文件不存在或为空")
    try:
        if suffix in _OFFICE:
            return _office(path, suffix).hex()
        if suffix in _PICTURES:
            return _picture(path).hex()
        if suffix == ".pdf":
            return _pdf(path).hex()
        if suffix in _MATERIAL | _DECKS:
            with path.open("rb") as f:
                return _digest(b"binary", iter(lambda: f.read(1024**2), b"")).hex()
    except (BadZipFile, ET.ParseError, OSError, RuntimeError) as exc:
        raise ValueError("无法读取源文件内容") from exc
    raise ValueError("不支持的源文件类型")


def _include(name):
    return not name.startswith((".", "~$")) and name.lower() not in {
        "__macosx", "$recycle.bin", "system volume information", "thumbs.db", "desktop.ini"
    }


def _files(sources, allowed):
    for src in sources:
        path = Path(src)
        if path.is_file():
            if _include(path.name) and path.suffix.lower() in allowed:
                yield path
        elif path.is_dir():
            for folder, dirs, names in os.walk(path, onerror=_raise):
                dirs[:] = [d for d in dirs if _include(d)]
                for name in names:
                    p = Path(folder, name)
                    if _include(name) and p.suffix.lower() in allowed and not p.is_symlink():
                        yield p
        else:
            raise ValueError("素材路径不存在")


def _raise(error):
    raise error


def identify(route, sources, main=None):
    """Identify main PPT only (or an exported slide folder), or a material set."""
    if route not in ("ppt", "material"):
        raise ValueError("未知的素材路线")
    if route == "ppt" and main:
        path = Path(main)
        if not path.is_dir():
            return identify_file(path)
        # ppt_to_slides converts only top-level image files from an export folder.
        files = [p for p in path.iterdir() if _include(p.name) and p.is_file()
                 and not p.is_symlink() and p.suffix.lower() in _PICTURES]
    elif route == "ppt":
        files = set(_files(sources, _DECKS | _PICTURES | {".pdf"}))
        for choices in (_DECKS, {".pdf"}):
            matches = [p for p in files if p.suffix.lower() in choices]
            if len(matches) > 1:
                raise ValueError("有多份候选主文件，请指定 main")
            if matches:
                return identify_file(matches[0])
    else:
        files = _files(sources, _MATERIAL)
    ids = sorted({bytes.fromhex(identify_file(p)) for p in files})
    return (ids[0] if len(ids) == 1 else _digest(b"set", ids)).hex()
