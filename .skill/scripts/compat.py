"""跨平台适配：浏览器、PDF 工具、Office 转换、界面字体。只管「怎么跑」，不改任何出图规则。

- 渲染浏览器：Chrome → Edge → Chromium（Mac / Windows / Linux 常见位置 + PATH）
- PDF：有 poppler（pdftoppm / pdftotext / pdfinfo）就用 poppler（和原来完全一样）；没有就用 pypdfium2
- Office / PPT 转 PDF：LibreOffice（soffice）；Mac 上 .key 用 Keynote 导出；
  Windows 没有 LibreOffice（或转换失败）时，用本机的 Microsoft Office / WPS（PowerShell 调 COM）导出
- 界面字体（缩略图页码等）：按系统找一个中文字体
"""
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

IS_MAC = sys.platform == "darwin"
IS_WIN = os.name == "nt"


# ---------------------------------------------------------------- 浏览器
def _win_dirs():
    return [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if os.environ.get(k)]


def find_browser():
    env = os.environ.get("XHS_BROWSER")
    if env and Path(env).exists():
        return env
    cands = []
    if IS_MAC:
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                  "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    elif IS_WIN:
        for d in _win_dirs():
            cands += [os.path.join(d, r"Google\Chrome\Application\chrome.exe"),
                      os.path.join(d, r"Microsoft\Edge\Application\msedge.exe")]
    for c in cands:
        if c and Path(c).exists():
            return c
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "msedge", "chrome"):
        w = shutil.which(name)
        if w:
            return w
    return None


def browser_or_exit():
    b = find_browser()
    if not b:
        raise SystemExit("❌ 找不到 Chrome / Edge 浏览器（出图要用）。Mac 装 Chrome；Windows 一般自带 Edge。"
                         "装好后重跑；装在特殊位置时设环境变量 XHS_BROWSER=<浏览器路径>")
    return b


# ---------------------------------------------------------------- PDF
def has_poppler():
    return all(shutil.which(t) for t in ("pdftoppm", "pdftotext", "pdfinfo"))


def _pdfium():
    try:
        import pypdfium2 as pdfium  # noqa
        return pdfium
    except ImportError:
        raise SystemExit("❌ 没有 poppler，也没有 pypdfium2。运行：python3 <skill>/scripts/run.py setup")


def pdf_pages(pdf):
    if shutil.which("pdfinfo"):
        out = subprocess.run(["pdfinfo", str(pdf)], check=True, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        for line in out.splitlines():
            if line.startswith("Pages:"):
                return int(line.split()[1])
        return 0
    return len(_pdfium().PdfDocument(str(pdf)))


def pdf_text(pdf, out_txt):
    """逐页文字，页与页之间用 \\f 分隔（和 pdftotext -layout 一样）。"""
    if shutil.which("pdftotext"):
        subprocess.run(["pdftotext", "-layout", str(pdf), str(out_txt)], check=True, capture_output=True)
        return
    doc = _pdfium().PdfDocument(str(pdf))
    parts = []
    for i in range(len(doc)):
        tp = doc[i].get_textpage()
        parts.append(tp.get_text_range())
    Path(out_txt).write_text("\f".join(parts), encoding="utf-8")


def render_page(pdf, page, png, dpi):
    """单页渲染成 PNG（page 从 1 开始）。"""
    if shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-f", str(page), "-l", str(page), "-singlefile",
                        str(pdf), str(Path(png).with_suffix(""))], check=True, capture_output=True)
        return
    doc = _pdfium().PdfDocument(str(pdf))
    doc[page - 1].render(scale=dpi / 72).to_pil().save(png)


def render_range(pdf, out_prefix, dpi=None, last=None, fmt="png", width=None, first=1):
    """多页渲染：输出 <out_prefix>-1.png …（和 pdftoppm 命名一致：页数多时补零）。"""
    if shutil.which("pdftoppm"):
        cmd = ["pdftoppm", f"-{'jpeg' if fmt == 'jpg' else 'png'}"]
        if width:
            cmd += ["-scale-to-x", str(width), "-scale-to-y", "-1"]
        if dpi:
            cmd += ["-r", str(dpi)]
        if first != 1 or last:
            cmd += ["-f", str(first)]
        if last:
            cmd += ["-l", str(last)]
        subprocess.run(cmd + [str(pdf), str(out_prefix)], check=True, capture_output=True)
        return
    pdfium = _pdfium()
    doc = pdfium.PdfDocument(str(pdf))
    n = len(doc)
    last = min(last or n, n)
    digits = len(str(n))
    for i in range(first, last + 1):
        page = doc[i - 1]
        if width:
            scale = width / page.get_width()
        else:
            scale = (dpi or 150) / 72
        im = page.render(scale=scale).to_pil().convert("RGB")
        im.save(f"{out_prefix}-{i:0{digits}d}.{fmt}", quality=85)


def text_lines_bbox(pdf, page):
    """返回 (页高, [(行上沿 y, 行文字)])，用于找段落开头；没有 pdftotext 时用 pypdfium2 按字符行近似。"""
    if shutil.which("pdftotext"):
        return None   # 调用方用原来的 pdftotext -bbox-layout 逻辑
    try:
        pdfium = _pdfium()
    except SystemExit:
        return (1, [])
    doc = pdfium.PdfDocument(str(pdf))
    pg = doc[page - 1]
    h = pg.get_height()
    tp = pg.get_textpage()
    lines = {}
    for i in range(tp.count_chars()):
        box = tp.get_charbox(i)
        ch = tp.get_text_range(i, 1)
        if not ch.strip():
            continue
        top = round((h - box[3]) / 4) * 4          # 4pt 一档把同一行的字归到一起
        lines.setdefault(top, []).append((box[0], ch))
    out = [(float(t), "".join(c for _, c in sorted(v))) for t, v in sorted(lines.items())]
    return (h, out)


# ---------------------------------------------------------------- Office / Keynote → PDF
def find_soffice():
    w = shutil.which("soffice") or shutil.which("libreoffice")
    if w:
        return w
    cands = ["/Applications/LibreOffice.app/Contents/MacOS/soffice"]
    for d in _win_dirs():
        cands.append(os.path.join(d, r"LibreOffice\program\soffice.exe"))
    return next((c for c in cands if Path(c).exists()), None)


def office_to_pdf(src, outdir, profile=None):
    """转 PDF，返回 PDF 路径；转不了返回 None（调用方提示用户自己导出 PDF）。"""
    src = Path(src)
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".key" and IS_MAC:
        target = outdir / (src.stem + ".pdf")
        script = (f'tell application "Keynote"\nset d to open POSIX file "{src}"\n'
                  f'export d to POSIX file "{target}" as PDF\nclose d saving no\nend tell')
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        return target if r.returncode == 0 and target.exists() else None
    so = find_soffice()
    if not so:
        return _office_com_to_pdf(src, outdir) if IS_WIN else None
    cmd = [so]
    if profile:
        cmd.append(f"-env:UserInstallation={Path(profile).as_uri()}")
    cmd += ["--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(src)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=300)
    except Exception:
        return _office_com_to_pdf(src, outdir) if IS_WIN else None
    made = outdir / (src.stem + ".pdf")
    made = made if made.exists() else next(outdir.glob("*.pdf"), None)
    return made or (_office_com_to_pdf(src, outdir) if IS_WIN else None)


# Windows：Microsoft Office 和 WPS 都提供同样的 COM 接口（WPS 的 ProgID 是 KWPS / KWPP / KET）
_COM_PS = {
    "word": ("Word.Application", "KWPS.Application", """
$d = $app.Documents.Open($env:XHS_SRC, $false, $true)
$d.ExportAsFixedFormat($env:XHS_OUT, 17)
$d.Close(0)"""),
    "ppt": ("PowerPoint.Application", "KWPP.Application", """
$d = $app.Presentations.Open($env:XHS_SRC, -1, 0, 0)
$d.SaveAs($env:XHS_OUT, 32)
$d.Close()"""),
    "excel": ("Excel.Application", "KET.Application", """
$d = $app.Workbooks.Open($env:XHS_SRC, 0, $true)
$d.ExportAsFixedFormat(0, $env:XHS_OUT)
$d.Close($false)"""),
}
_COM_KIND = {".doc": "word", ".docx": "word", ".wps": "word", ".rtf": "word",
             ".ppt": "ppt", ".pptx": "ppt", ".dps": "ppt", ".xls": "excel", ".xlsx": "excel", ".et": "excel"}


def _office_com_to_pdf(src, outdir):
    """Windows 兜底：依次试 Microsoft Office、WPS，导出 PDF；都没有返回 None。"""
    kind = _COM_KIND.get(src.suffix.lower())
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not kind or not ps:
        return None
    target = Path(outdir) / (src.stem + ".pdf")
    env = dict(os.environ, XHS_SRC=str(src.resolve()), XHS_OUT=str(target.resolve()))
    for progid in _COM_PS[kind][:2]:
        script = (f"$ErrorActionPreference = 'Stop'\n$app = New-Object -ComObject {progid}\n"
                  "try { try { $app.DisplayAlerts = 0 } catch {}" + _COM_PS[kind][2] + "\n} finally { $app.Quit() }")
        try:
            subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", script],
                           env=env, capture_output=True, timeout=300)
        except Exception:
            continue
        if target.exists():
            return target
    return None


# ---------------------------------------------------------------- 界面字体
UI_FONT_CANDIDATES = [
    ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
    ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
    ("C:/Windows/Fonts/msyh.ttc", 0),
    ("C:/Windows/Fonts/simhei.ttf", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
    ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", 0),
]


def ui_font_path():
    for p, i in UI_FONT_CANDIDATES:
        if Path(p).exists():
            return p, i
    return None, 0


def ui_font(size):
    from PIL import ImageFont
    p, i = ui_font_path()
    return ImageFont.truetype(p, size, index=i) if p else ImageFont.load_default()


def system_name():
    return {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, platform.system())
