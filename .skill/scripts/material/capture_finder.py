#!/usr/bin/env python3
"""真截屏：在访达里打开资料文件夹（列表视图），截下这个窗口（Retina 原生 2 倍清晰度）。

用法:
  python3 -I capture_finder.py <文件夹> <输出.png> [--size 980x900] [--text 15] [--sidebar] [--expand] [--keep-open]

- --size   窗口大小（pt）。屏幕 1512×982 时最高约 940；文件多就加高、文件少就降低，让截图里不留大片空白
- --text   列表文字字号（12–16），文件名长时用小一点
- 默认裁成只剩「图标 + 文件名」（去掉标题栏、工具栏、表头、日期/大小/种类列、空行、空白）
  --keep all 保留所有列；--no-trim 完全不裁
- --sidebar 保留左侧边栏（默认隐藏，画面更聚焦）
- 默认先建去掉广告/导流项的硬链接镜像再截（--raw 直接截原文件夹）
- --expand  展开所有子文件夹（需要给运行 Claude 的 App「辅助功能」权限）
需要「屏幕录制」权限；第一次运行 macOS 会弹窗，允许后重跑即可。
截完再用 build.py 的 shot 类型放进 3:4（可裁剪、拆两栏、加标题和手写批注）。
"""
import os
import shutil
import subprocess
import sys
import time

import sys as _s, pathlib as _p; _s.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / ".deps"))  # setup 装的依赖（python3 -I 也能找到）
from PIL import Image, ImageStat
from pathlib import Path

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = Path(__file__).resolve().parent
SWIFT = r'''
import CoreGraphics

let want = CommandLine.arguments[1]
let pid = Int(CommandLine.arguments[2])!   // 按进程号匹配：中文系统里进程名是「访达」
let l = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as! [[String: Any]]
for w in l where (w["kCGWindowOwnerPID"] as? Int) == pid && (w["kCGWindowName"] as? String) == want && (w["kCGWindowLayer"] as? Int) == 0 {
  print(w["kCGWindowNumber"]!); break
}
'''


def winid_tool():
    b = HERE / ".bin" / "finder_winid"
    if not b.exists():
        b.parent.mkdir(exist_ok=True)
        src = b.with_suffix(".swift")
        src.write_text(SWIFT, encoding="utf-8")
        subprocess.run(["swiftc", "-O", "-o", str(b), str(src)], check=True, capture_output=True)
    return b


def smart_trim(im, top_pt=80, keep="name"):
    """只留有字的部分：去掉标题栏/工具栏/表头（顶部 top_pt）、右侧空预览栏、名字后面的空白、列表下方空行。
    深色、浅色模式都适用（看的是"有没有字"，不是"是不是白"）。"""
    im = im.crop((0, top_pt * 2, im.width, im.height))
    W, H = im.size
    g = im.convert("L")
    has_ink = lambda box: ImageStat.Stat(g.crop(box)).stddev[0] > 24
    # 下：最后一行有字的位置
    bottom = H
    for y in range(H - 4, 0, -3):
        if has_ink((int(W * 0.02), y, int(W * 0.6), y + 3)):
            bottom = min(H, y + 30)
            break
    # 右：最右边有字的列（预览栏、空白都去掉）。行条纹是横向的，竖着看的标准差不受影响
    right = W
    for x in range(W - 4, int(W * 0.2), -4):
        if has_ink((x, 0, x + 4, bottom)):
            right = min(W, x + 44)
            break
    if keep == "name":   # 只留名称列：从左往右找第一道"整列没字"且足够宽的空隙（名称列和日期列之间）
        run, start = 0, None
        for x in range(int(W * 0.25), right, 3):
            if has_ink((x, 0, x + 3, bottom)):
                if run >= 60:      # ≥ 60px（30pt）的空隙 = 列间距
                    right = start + 30
                    break
                run, start = 0, None
            else:
                run += 3
                start = start if start is not None else x
    return im.crop((12, 0, right, bottom))


def close_win(name):
    """只关我们开的那个窗口（按标题），没有就算了。"""
    subprocess.run(["osascript", "-e", f'''tell application "Finder"
      repeat with w in (every Finder window)
        try
          if name of w is "{name}" then close w
        end try
      end repeat
    end tell'''], capture_output=True)


def stage_clean(folder, stage_root):
    """建一个去掉广告/导流项的镜像文件夹（硬链接：访达里名字、大小、日期都一样，不占空间、不动原文件夹）。"""
    sys.path.insert(0, str(HERE))
    from prepare import is_ad
    dst = stage_root / folder.name
    if dst.exists():
        shutil.rmtree(dst)
    skipped = []
    for root, dirs, files in os.walk(folder):
        r = Path(root)
        rel = r.relative_to(folder)
        dirs[:] = [d for d in dirs if not (is_ad(d) and not skipped.append(str(rel / d)))]
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for f in files:
            if f.startswith(".") or is_ad(f):
                if not f.startswith("."):
                    skipped.append(str(rel / f))
                continue
            try:
                os.link(r / f, dst / rel / f)
            except OSError:
                shutil.copy2(r / f, dst / rel / f)
        shutil.copystat(r, dst / rel)
    for root, dirs, _ in os.walk(dst, topdown=False):   # 文件夹日期还原
        src = folder / Path(root).relative_to(dst)
        if src.exists():
            shutil.copystat(src, root)
    if skipped:
        print("⏭  截图里去掉了广告/导流项：" + "、".join(skipped), file=sys.stderr)
    return dst


def osa(script):
    return subprocess.run(["osascript", "-e", script], check=True, capture_output=True, text=True).stdout.strip()


def main(a):
    if sys.platform != "darwin":   # 访达真截屏只有 macOS 有；其他系统用 filelist（按真实文件夹生成）兜底
        raise SystemExit("⚠️ 访达真截屏只支持 macOS。这台电脑请在 batch.json 里用 filelist 类型做目录图（按真实文件夹生成），并告诉用户。")
    folder = Path(a[0]).expanduser().resolve()
    out = Path(a[1]).expanduser().resolve()
    if "--raw" not in a:   # 默认截干净的镜像
        folder = stage_clean(folder, out.parent / "_stage")
    opt = lambda k, d: a[a.index(k) + 1] if k in a else d
    text = int(opt("--text", "15"))
    n_items = len([x for x in folder.iterdir() if not x.name.startswith(".")])
    row = round(text * 1.47)            # 列表视图行高（pt）
    auto_h = 52 + 30 + n_items * row + 34  # 工具栏 + 表头 + 行 + 底部状态栏
    size = opt("--size", f"1380x{min(940, auto_h)}")   # 窗口开宽，名称列才放得下完整文件名
    w, h = (int(x) for x in size.split("x"))
    if n_items * row > h - 110:
        print(f"⚠️ {n_items} 项放不下，截图只到窗口底部；可拆子文件夹分别截，或加 --text 12", file=sys.stderr)
    x0, y0 = 40, 40
    sidebar = 180 if "--sidebar" in a else 0
    osa(f'''
    tell application "Finder"
      activate
      set win to make new Finder window to (POSIX file "{folder}" as alias)
      set current view of win to list view
      set toolbar visible of win to true
      set statusbar visible of win to true
      set sidebar width of win to {sidebar}
      set bounds of win to {{{x0}, {y0}, {x0 + w}, {y0 + h}}}
    end tell''')
    time.sleep(0.7)   # 新窗口会先套默认视图，等它稳定后再设列
    cols_script = f'''
    tell application "Finder"
      set win to front Finder window
      tell list view options of win
        set text size to {text}
        set sort column to name column
        set calculates folder sizes to false
        try
          set visible of column id modification date column to false
        end try
        try
          set visible of column id kind column to false
        end try
        try
          set visible of column id size column to {"true" if "--size-col" in a else "false"}
        end try
        try
          set width of column id name column to {int(w * (0.72 if "--size-col" in a else 0.92))}
        end try
      end tell
    end tell'''
    for _ in range(2):
        osa(cols_script)
        time.sleep(0.4)

    time.sleep(0.8)
    if "--expand" in a:  # 全选 + ⌥→ 展开全部子文件夹
        osa('tell application "System Events" to tell process "Finder" to keystroke "a" using command down')
        osa('tell application "System Events" to tell process "Finder" to key code 124 using option down')
        time.sleep(0.6)
        osa('tell application "System Events" to tell process "Finder" to key code 53')  # Esc 取消选中
        osa(f'tell application "Finder" to select (POSIX file "{folder}" as alias)')
        osa('tell application "Finder" to set selection to {}')
        time.sleep(0.4)
    pid = subprocess.run(["pgrep", "-x", "Finder"], capture_output=True, text=True).stdout.split()[0]
    wid = subprocess.run([str(winid_tool()), folder.name, pid], capture_output=True, text=True).stdout.strip()
    if not wid:
        close_win(folder.name)
        sys.exit("❌ 没找到访达窗口（窗口标题要等于文件夹名）")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["screencapture", "-x", "-o", "-l", wid, str(out)], check=True)
    if "--keep-open" not in a:
        close_win(folder.name)
    im = Image.open(out).convert("RGB")
    if im.size[0] < w * 1.9:
        print("⚠️ 截图不是 2 倍清晰度（外接普通显示器？），换到 Retina 屏上截", file=sys.stderr)
    if "--no-trim" not in a:
        im = smart_trim(im, int(opt("--top", "80")), opt("--keep", "name"))
        im.save(out)
    print(out, im.size)

if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1:])
