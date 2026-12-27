#!/usr/bin/env python3
"""小红书笔记 skill 统一入口（Mac 写 python3，Windows 写 python）。

  run.py setup                         装依赖、建工作区、装 Claude Code 快捷指令、自检
  run.py doctor                        环境自检（缺什么、怎么补）
  run.py prefs [--set k=v] [--add-root <老项目目录>]   查看 / 修改用户偏好
  run.py new <资料或PPT>... [--route material|ppt] [--each] [--name 名称]
                                       建项目 + 入库：自动判断路线；资料 → 盘点；PPT → 转图 + 配套资料 + 总览
  run.py facts <项目>                  核对《资料卡.md》里卖点的数字能不能在资料文字里找到
  run.py plan <项目> [--check]         规划表.csv → batch.json，--check 只预检，不占用模板或内容记录
  run.py build <项目> [--only 3,5] [--img 1,4]   出图（按路线调用原出图脚本）
  run.py qa <项目>                     质检，写《质检报告.md》
  run.py deliver <项目...> [--only 1,3] [--source 原目录] [--root 输出根]  质检后按源顺序交付新目录
  run.py more <项目>                   补笔记前：列出用过的封面类型、角度、资料页、标题
  run.py upload feishu <项目> [--dry-run|--replace 1,4|--update-text 1,3]
  run.py upload workbench <项目>       生成工作台上传清单（实际上传由 agent 按 工作台上传.md 调流量蜂 MCP）
  run.py memory [项目或素材] [--route ppt|material] [--count N]  查云端已用和未用模板
  run.py new --last                    沿用本机最近的原素材，新建独立批次
  run.py theme                         列出可选主题 / 已沉淀的模板
  run.py target [feishu|workbench|none] 查看 / 设置发布目标（首次使用时引导）：
         target feishu --url <多维表格链接> | --create [--name 名称]    飞书多维表格（只发小红书）
         target workbench                                            流量蜂矩阵工作台（多平台发布）
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SKILL / ".deps"))

PY = sys.executable
PYCMD = "python" if os.name == "nt" else "python3"   # 给用户 / AI 看的命令写法
PPT_EXT = {".pptx", ".ppt", ".key"}
WORD_EXT = {".docx", ".doc", ".wps"}
DOC_EXT = {".pdf", ".docx", ".doc", ".wps", ".xls", ".xlsx"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MAT_WORDS = ("教案", "逐字稿", "讲稿", "说课稿", "发言稿")           # P04
PPT_NAME_WORDS = ("课件", "班会", "家长会", "答辩", "述职", "模板", "PPT", "ppt", "公开课", "说课")
MAT_NAME_WORDS = ("知识点", "练习", "试卷", "真题", "复习", "背诵", "默写", "手册", "清单", "提纲", "专项", "笔记")


def say_next(s):
    print(f"下一步：{s}", flush=True)


def script(*parts):
    return str(HERE.joinpath(*parts))


def call(args, **kw):
    r = subprocess.run([PY, *map(str, args)], **kw)
    if r.returncode != 0:
        sys.exit(r.returncode)
    return r


# ---------------------------------------------------------------- setup / doctor / prefs
def _ours(p):
    """~/.claude/skills 下的同名项是不是本 skill 装的（不是就不动，免得删掉别人的 skill）。"""
    if p.is_symlink() or not p.exists():
        return True
    f = p / "SKILL.md" if p.is_dir() else p
    try:
        return "小红书笔记" in f.read_text(encoding="utf-8")
    except Exception:
        return False


def _clear(p):
    if p.is_symlink() or p.is_file():
        p.unlink()
    elif p.exists():
        shutil.rmtree(p)


def setup(a):
    import paths
    deps = ["Pillow", "pypdfium2"]
    print("1) 安装 Python 依赖：", " ".join(deps))
    target = SKILL / ".deps"
    r = subprocess.run([PY, "-m", "pip", "install", "--quiet", "--upgrade", "--target", str(target), *deps],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("   ✓ 装到 .skill/.deps（python3 -I 也能找到）" if r.returncode == 0 else f"   ❌ pip 失败：{r.stderr[-400:]}")
    ws = paths.ROOT
    for d in ("输入资料", "输出项目"):
        (ws / d).mkdir(parents=True, exist_ok=True)
    paths.USER_DIR.mkdir(parents=True, exist_ok=True)
    prefs = paths.user_prefs()
    prefs.setdefault("workspace", str(ws))
    paths.USER_PREFS.write_text(json.dumps(prefs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"2) 工作区：{ws}（已建 输入资料/ 输出项目/，记进 {paths.USER_PREFS}）")
    claude = Path.home() / ".claude" / "skills"
    if claude.parent.exists():
        claude.mkdir(parents=True, exist_ok=True)
        # 主 skill：软链接到本目录（Windows 不能建链接时，写一个指路的 SKILL.md）
        main = claude / "xhs-notes"
        if not _ours(main):
            sys.exit(f"❌ {main} 已被别的 skill 占用，请先手动挪走再重跑 setup")
        _clear(main)
        try:
            main.symlink_to(SKILL, target_is_directory=True)
        except OSError:
            main.mkdir()
            head = (SKILL / "SKILL.md").read_text(encoding="utf-8").split("\n---\n", 1)[0] + "\n---\n"
            (main / "SKILL.md").write_text(head + f"\n读取并执行 `{SKILL / 'SKILL.md'}`（小红书笔记 skill 本体）。\n", encoding="utf-8")
        print(f"   主 skill 已登记：{main}")
        for sc in sorted((SKILL / "shortcuts").iterdir()):
            if not (sc / "SKILL.md").exists():
                continue
            # 快捷指令名取 frontmatter 的 name（如「资料笔记」→ /资料笔记），目录名本身是英文
            m = re.search(r"^name:\s*(.+)$", (sc / "SKILL.md").read_text(encoding="utf-8"), re.M)
            dst = claude / (m.group(1).strip() if m else sc.name)
            if not _ours(dst):
                print(f"   ⚠️ {dst} 是别的 skill，跳过（这个快捷指令不装）")
                continue
            _clear(dst)
            dst.mkdir(parents=True)
            text = (sc / "SKILL.md").read_text(encoding="utf-8").replace("<SKILL_DIR>", str(SKILL))
            (dst / "SKILL.md").write_text(text, encoding="utf-8")
        print(f"3) Claude Code 快捷指令已装到 {claude}：/资料笔记 /PPT笔记 /上传飞书 /上传工作台")
    else:
        print("3) 没找到 Claude Code（~/.claude），跳过快捷指令；其他平台直接说「把这个做成小红书笔记」即可")
    tgt = paths.user_prefs().get("publish_target")
    if tgt:
        print(f"4) 发布目标：{TARGETS.get(tgt, tgt)}（改用 run.py target）")
    else:
        print("4) 发布目标：还没选。做好的笔记要发到哪里？\n" + TARGET_MENU)
    print()
    doctor([])


def doctor(a):
    import compat
    import paths
    ok_all = True

    def line(ok, msg, fix=""):
        nonlocal ok_all
        mark = "✅" if ok is True else ("⚠️" if ok is None else "❌")
        if ok is False:
            ok_all = False
        print(f"{mark} {msg}" + (f"\n     → {fix}" if fix and ok is not True else ""))

    print(f"系统：{compat.system_name()} · Python {sys.version.split()[0]}")
    line(sys.version_info >= (3, 9), "Python ≥ 3.9", "到 python.org 装新版 Python（Windows 勾选 Add to PATH）")
    for mod, pip in (("PIL", "Pillow"), ("pypdfium2", "pypdfium2")):
        try:
            __import__(mod)
            line(True, f"{pip}")
        except ImportError:
            line(False, f"{pip} 未安装", "运行 run.py setup")
    b = compat.find_browser()
    line(bool(b), f"渲染浏览器：{b or '未找到'}", "Mac 装 Google Chrome；Windows 自带 Edge；特殊位置设 XHS_BROWSER")
    line(True if compat.has_poppler() else None, "poppler（pdftoppm / pdftotext）" + ("" if compat.has_poppler() else "未装：用 pypdfium2 代替，资料页按段落裁剪会稍粗"),
         "Mac：brew install poppler；Windows：winget install oschwartz10612.Poppler（可选）")
    so = compat.find_soffice()
    line(True if so else None, f"LibreOffice：{so or '未装'}",
         "Word / PPT 要转 PDF 时才需要；Windows 没有时会改用本机的 Microsoft Office / WPS 导出；都没有就请用户自己导出 PDF"
         if compat.IS_WIN else "Word / PPT 要转 PDF 时才需要；没有就请用户自己导出 PDF")
    fonts = json.loads((SKILL / "assets" / "fonts.json").read_text(encoding="utf-8"))
    miss = [v["file"] for k, v in fonts.items() if not k.startswith("_") and not (SKILL / "assets" / v["file"]).exists()]
    line(not miss, "随包 6 款手写字体" + (f"缺 {miss}" if miss else ""), "重新解压完整的包")
    if compat.IS_MAC:
        sysf = ["/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc"]
    elif compat.IS_WIN:
        sysf = ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simsun.ttc"]
    else:
        sysf = []
    have = [f for f in sysf if Path(f).exists()]
    line(bool(have) if sysf else None, f"封面用的系统中文字体：{', '.join(Path(f).name for f in have) or '未找到'}",
         "Mac：字体册里下载「兰亭黑」「宋体-简」；Windows：系统自带微软雅黑 / 宋体")
    if compat.IS_MAC:
        line(True, "访达真截屏：macOS 可用（需给运行 AI 的 App「屏幕录制」权限）")
    else:
        line(None, "访达真截屏：仅 macOS；这台电脑目录图用 filelist（按真实文件夹生成）")
    line(True if shutil.which("lark-cli") else None, "飞书 CLI lark-cli" + ("" if shutil.which("lark-cli") else " 未装（要上传飞书才需要）"),
         "npm install -g @larksuite/cli，再 lark-cli auth login")
    import importlib
    sys.path.insert(0, str(HERE / "upload"))
    fc = importlib.import_module("feishu_config").load(required=False)
    tgt = paths.user_prefs().get("publish_target")
    if not tgt:
        line(None, "发布目标：还没选（首次使用要引导用户选：飞书多维表格 / 流量蜂矩阵工作台）", "run.py target 查看两种方式；见 references/setup.md 第 3 节")
    elif tgt == "feishu":
        line(bool(fc), f"发布目标：{TARGETS['feishu']} · 配置 {fc['_path'] if fc else '缺失'}", "run.py target feishu --url <多维表格链接>（或 --create 新建）")
    elif tgt == "workbench":
        line(None, f"发布目标：{TARGETS['workbench']} · MCP 脚本查不到，由 AI 在会话里检查工具是否可用（见 references/setup.md 第 3.2 节）")
    else:
        line(True, f"发布目标：{TARGETS.get(tgt, tgt)}")
    if tgt != "feishu" and fc:
        line(True, f"飞书上传目标（备用）：{fc['_path']}")
    print(f"工作区：{paths.ROOT}")
    print("结论：" + ("可以用了" if ok_all else "有 ❌ 项要先处理"))


TARGETS = {"feishu": "飞书多维表格（只发小红书）", "workbench": "流量蜂矩阵工作台（多平台发布）", "none": "暂不上传，只做笔记"}
TARGET_MENU = ("   A. 飞书多维表格：笔记存进一张表（标题 / 正文 / 标签 / 图片），自己在小红书发；适合只发小红书。\n"
               "      → run.py target feishu --url <已有多维表格链接>，或 run.py target feishu --create 新建一张\n"
               "   B. 流量蜂矩阵工作台：笔记存进工作台草稿箱，可以分发到多个平台、多个账号。\n"
               "      → 先在 AI 工具里接入 liuliangfeng-publisher MCP（密钥自己粘贴），再 run.py target workbench\n"
               "   C. 暂时不上传 → run.py target none")


def target(a):
    """查看 / 设置发布目标；首次使用时由 AI 引导用户选。"""
    import paths
    prefs = paths.user_prefs()
    if not a:
        cur = prefs.get("publish_target")
        print(f"当前发布目标：{TARGETS.get(cur, '还没选')}\n\n可选：\n{TARGET_MENU}")
        return
    kind = a[0]
    if kind not in TARGETS:
        sys.exit(f"❌ 没有发布目标 {kind}，可选：feishu / workbench / none")
    if kind == "feishu":
        sys.path.insert(0, str(HERE / "upload"))
        import feishu_setup
        feishu_setup.setup(a[1:])
    prefs["publish_target"] = kind
    paths.USER_DIR.mkdir(parents=True, exist_ok=True)
    paths.USER_PREFS.write_text(json.dumps(prefs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"✓ 发布目标：{TARGETS[kind]}（记在 {paths.USER_PREFS}）")
    if kind == "feishu":
        say_next("找一个做好的项目演练：run.py upload feishu <项目> --dry-run")
    elif kind == "workbench":
        say_next("AI 在会话里只读调用流量蜂 get_state 确认工具可用；看不到工具就让用户按 references/setup.md 第 3.2 节接入 MCP 后新开会话")


def prefs_cmd(a):
    import paths
    p = paths.user_prefs()
    if "--set" in a:
        k, v = a[a.index("--set") + 1].split("=", 1)
        p[k] = v
    if "--add-root" in a:
        root = str(Path(a[a.index("--add-root") + 1]).expanduser().resolve())
        p.setdefault("extra_project_roots", [])
        if root not in p["extra_project_roots"]:
            p["extra_project_roots"].append(root)
    if "--set" in a or "--add-root" in a:
        paths.USER_DIR.mkdir(parents=True, exist_ok=True)
        paths.USER_PREFS.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(p, ensure_ascii=False, indent=1))
    if len(a) and a[0] not in ("--set", "--add-root"):
        proj = paths.project(a[0])
        pf = proj / "偏好.md"
        print(f"\n项目偏好 {pf}：\n" + (pf.read_text(encoding="utf-8") if pf.exists() else "（无）"))


# ---------------------------------------------------------------- 路线判断 + 建项目
def pdf_landscape(pdf):
    try:
        import pypdfium2 as pdfium
        pg = pdfium.PdfDocument(str(pdf))[0]
        return pg.get_width() > pg.get_height()
    except Exception:
        out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout if shutil.which("pdfinfo") else ""
        m = re.search(r"Page size:\s*([\d.]+) x ([\d.]+)", out)
        return bool(m) and float(m.group(1)) > float(m.group(2))


def img_landscape(f):
    """图片是否横版（按 EXIF 方向校正：手机竖拍的照片原始宽高是横的）。"""
    try:
        from PIL import Image
        with Image.open(f) as im:
            w, h = im.size
            if im.getexif().get(0x0112) in (5, 6, 7, 8):
                w, h = h, w
        return w > h
    except Exception:
        return False


def natural(path):
    return [int(s) if s.isdigit() else s.casefold() for s in re.split(r"(\d+)", str(path))]


def list_files(inputs):
    out = []
    for i in inputs:
        p = Path(i).expanduser()
        if p.is_file():
            out.append(p)
        elif p.is_dir():
            out += [f for f in sorted(p.rglob("*"), key=natural) if f.is_file() and not any(x.startswith((".", "_")) for x in f.relative_to(p).parts)]
    return out


def detect(inputs):
    """返回 (route, 得分说明)。PPT 和资料各自打分，高的胜出。"""
    files = list_files(inputs)
    ppt = mat = 0
    why = []
    n_ppt = sum(f.suffix.lower() in PPT_EXT for f in files)
    n_doc = sum(f.suffix.lower() in DOC_EXT - {".pdf"} for f in files)
    pdfs = [f for f in files if f.suffix.lower() == ".pdf"]
    if n_ppt:
        ppt += 3 * n_ppt
        why.append(f"{n_ppt} 个 PPT 文件")
    if n_doc:
        mat += 2 * n_doc
        why.append(f"{n_doc} 个 Word / 表格文件")
    land = sum(pdf_landscape(f) for f in pdfs[:20])
    if pdfs:
        ppt += 3 * land
        mat += 2 * (min(len(pdfs), 20) - land)
        why.append(f"PDF 横版 {land} 份、竖版 {min(len(pdfs), 20) - land} 份")
    imgs = [f for f in files if f.suffix.lower() in IMG_EXT and "图片素材" not in str(f)][:20]
    if imgs:   # 一整个文件夹的页面图片：横版多 = PPT 截图，竖版多 = 资料拍照 / 扫描
        iland = sum(img_landscape(f) for f in imgs)
        if iland * 2 > len(imgs):
            ppt += 3
        else:
            mat += 2
        why.append(f"图片横版 {iland} 张、竖版 {len(imgs) - iland} 张")
    mats = [f for f in files if any(w in f.name for w in MAT_WORDS)]
    if mats and (n_ppt or land):
        ppt += 2
        why.append("有配套教案 / 逐字稿")
    names = " ".join(str(i) for i in inputs) + " " + " ".join(f.name for f in files[:200])
    kp = sum(w in names for w in PPT_NAME_WORDS)
    km = sum(w in names for w in MAT_NAME_WORDS)
    ppt += kp
    mat += km
    if kp or km:
        why.append(f"文件名关键词：PPT 类 {kp} 个、资料类 {km} 个")
    if len(files) > 3 and not n_ppt:
        mat += 2
        why.append(f"共 {len(files)} 份文件")
    route = "ppt" if ppt > mat else "material"
    return route, f"PPT {ppt} 分 vs 资料 {mat} 分（{'；'.join(why) or '无明显特征'}）"


def ppt_name(stem):
    """P03：PPT 名去掉「｜图片版PPT」等后缀。"""
    s = re.sub(r"\s*[｜|丨].*$", "", stem)
    s = re.sub(r"[_\-\s]*(图片版|可编辑|可搜索)[^/]*$", "", s)
    s = re.sub(r"\s*[（(]\d+[)）]$", "", s)
    return s.strip() or stem


def ppt_sources(inputs):
    """P04：主 PPT 优先图片版 PDF，其次 .pptx；教案 / 逐字稿等是配套资料（有 PDF 用 PDF）；图片素材文件夹、.md 跳过。"""
    files = [f for f in list_files(inputs) if f.suffix.lower() != ".md" and "图片素材" not in str(f)]
    files = [f for f in files if not f.name.startswith("~$")]
    mats, main, companions = {}, [], {}
    word_stems = {f.with_suffix("") for f in files if f.suffix.lower() in WORD_EXT}
    decks = {f.with_suffix("") for f in files if f.suffix.lower() in PPT_EXT}
    for f in files:
        ext = f.suffix.lower()
        label = next((w for w in MAT_WORDS if w in f.name), None)
        stem = f.with_suffix("")
        if ext in PPT_EXT or (ext == ".pdf" and (stem in decks or (not label and stem not in word_stems))):
            main.append(f)
        elif ext in WORD_EXT or (ext in DOC_EXT and (label or stem in word_stems)):
            # Pair only a Word file and its own export. Preserve all distinct files of one kind.
            if stem not in companions or ext == ".pdf":
                companions[stem] = (label or "配套", f)
    for i, (label, f) in enumerate(companions.values(), 1):
        mats[f"{i:02d}_{label}"] = f
    if not main:
        imgs = [Path(i) for i in inputs if Path(i).is_dir() and any(x.suffix.lower() in IMG_EXT for x in Path(i).iterdir())]
        return (imgs[0] if imgs else None), mats, files
    main.sort(key=lambda f: (f.suffix.lower() != ".pdf", "图片版" not in f.name, f.name))
    return main[0], mats, files


def memory(a):
    import argparse
    import paths
    import template_memory as tm
    parser = argparse.ArgumentParser(description="查询私有模板记忆，不写入")
    parser.add_argument("source", nargs="?")
    parser.add_argument("--route", choices=["ppt","material"])
    parser.add_argument("--each", action="store_true")
    parser.add_argument("--count", type=int, default=0)
    args = parser.parse_args(a)
    if not args.source:
        recent = tm.last()
        project = Path(recent["project"])
        if not recent["project"] or not (project/"project.json").exists():
            items = recent["sources"]
            args.each = args.each or recent.get("each",False)
            args.route = args.route or recent["route"]
        else:
            items = None
    else:
        project = paths.source(args.source).resolve()
        if not project.exists():
            project = paths.project(args.source)
        items = None if (project/"project.json").is_file() else [str(project)]
    if items is None:
        route = paths.route_of(project)
        entries = [(project.name, tm.project_source(project, route))]
    else:
        decks = deck_files(items)
        route = args.route or ("material" if args.each else ("ppt" if decks else detect(items)[0]))
        if args.each and route == "material":
            entries = [(p.name, tm.source(dict(route=route,sources=[str(p)]))) for p in list_files(items) if p.suffix.lower() in DOC_EXT | IMG_EXT and not p.name.startswith("~$")]
        elif route == "ppt" and decks:
            entries = [(p.name, tm.source(dict(route=route, sources=[str(p)], main=str(p)))) for p in decks]
        else:
            main = ppt_sources(items)[0] if route == "ppt" else None
            entries = [(Path(items[0]).name, tm.source(dict(route=route,sources=items,main=main)))]
    records = tm.Cloud().read()
    for label, key in entries:
        print(label, "·", key[:8])
        tm.describe(route, key, records, args.count)


def deck_files(inputs):
    return [f for f in list_files(inputs) if f.suffix.lower() in PPT_EXT and not f.name.startswith("~$")]


def fresh_project(name):
    import paths
    base = paths.new_project(name)
    proj = base
    i = 1
    while True:
        try:
            proj.mkdir(parents=True, exist_ok=False)
            return proj
        except FileExistsError:
            i += 1
            proj = base.with_name(base.name + f"_{i:02d}")


def new(a, source_roots=None):
    import paths
    each = "--each" in a
    a = [v for v in a if v != "--each"]
    route = None
    name = None
    if "--route" in a:
        k = a.index("--route")
        route = a[k + 1]
        a = a[:k] + a[k + 2:]
    if "--name" in a:
        k = a.index("--name")
        name = a[k + 1]
        a = a[:k] + a[k + 2:]
    if not a:
        sys.exit("用法：run.py new <资料或PPT>... [--route material|ppt] [--each] [--name 名称]")
    import template_memory as tm
    if a == ["--last"]:
        recent = tm.last()
        route, a = route or recent["route"], recent["sources"]
        each = each or recent.get("each", False)
    srcs = [str(paths.source(x).resolve()) for x in a]
    for s in srcs:
        if not Path(s).exists():
            sys.exit(f"❌ 找不到 {s}")
    auto, why = detect(srcs)
    reason = f"用户指定：{route}" if route else f"自动判断：{why}"
    route = route or ("material" if each else ("ppt" if deck_files(srcs) else auto))
    if route == "material" and each and source_roots is None:
        files = [f for f in list_files(srcs) if f.suffix.lower() in DOC_EXT | IMG_EXT and not f.name.startswith("~$")]
        if not files:
            sys.exit("没有找到可逐份处理的资料")
        for f in files:
            new([str(f), "--route", "material", "--name", (name+"_" if name else "")+f.stem], srcs)
        tm.remember(None, {"route":route, "sources":srcs, "each":True})
        return
    if route == "ppt":
        decks = deck_files(srcs)
        if len(decks) > 1:
            # Separate projects prevent notes or companions spilling into another deck.
            from collections import Counter
            counts = Counter(p.parent for p in decks)
            sources = list_files(srcs)
            def owner(f):
                possible = [d for d in decks if d.parent==f.parent and
                            (counts[d.parent]==1 or f.stem.casefold().startswith(d.stem.casefold()))]
                return max(possible,key=lambda d:len(d.stem),default=None)
            unclear = [f.name for f in sources if f.suffix.lower() in WORD_EXT and
                       not f.name.startswith("~$") and owner(f) is None]
            if unclear:
                sys.exit("以下配套与多份 PPT 的归属不明确，请先逐份匹配："+"、".join(unclear))
            seen = set()
            for deck in decks:
                key = tm.source({"route":"ppt", "sources":[str(deck)], "main":str(deck)})
                if key in seen:
                    print(f"同一内容在本批已出现，跳过 {deck.name}")
                    continue
                seen.add(key)
                companions = [str(f) for f in sources if f.parent == deck.parent and
                              f.suffix.lower() in DOC_EXT and not f.name.startswith("~$") and
                              owner(f)==deck and
                              (f.suffix.lower() in WORD_EXT or any(w in f.name for w in MAT_WORDS) or
                               (f.suffix.lower()==".pdf" and f.stem==deck.stem))]
                label = (name + "_" if name else "") + ppt_name(deck.stem)
                new([str(deck), *companions, "--route", "ppt", "--name", label], srcs)
            tm.remember(None, {"route":route, "sources":srcs})
            return
        main, mats, files = ppt_sources(srcs)
        if decks and (not main or main.suffix.lower() != ".pdf" or
                      main.stem.replace("图片版", "").strip(" -_（）()") != decks[0].stem):
            main = decks[0]
        mats = {k:v for k,v in mats.items() if v != main}
        if not main:
            sys.exit("❌ 没找到 PPT 本体（.pptx / .ppt / .key / PDF / 页面图片文件夹）")
        name = name or ppt_name(main.stem if main.is_file() else main.name)
        proj = fresh_project(name)
        print(f"项目目录: {proj}\n路线：PPT 笔记（{reason}）\n主 PPT：{main}", flush=True)
        call([script("ppt", "ppt_to_slides.py"), main, proj / "slides"])
        for w, f in mats.items():
            print(f"配套资料：{w} ← {f.name}（逐份清点，按规划选页）")
            dest = proj / "materials" / w
            call([script("ppt", "ppt_to_slides.py"), f, dest])
            print(f"  {w} 可选 {len(list(dest.glob('*.png')))} 页")
        call([script("ppt", "build_batch.py"), "--sheet", proj / "slides", proj / "总览.jpg"])
        skipped = [str(f) for f in files if f != main and f not in mats.values()]
        info = {"route": "ppt", "reason": reason, "sources": srcs, "main": str(main),
                "materials": {k: str(v) for k, v in mats.items()}, "skipped": skipped, "created": str(date.today())}
    else:
        name = name or Path(srcs[0]).stem
        proj = fresh_project(name)
        print(f"路线：资料笔记（{reason}）", flush=True)
        call([script("material", "prepare.py"), *srcs, "--out", str(proj)])
        info = {"route": "material", "reason": reason, "sources": srcs, "created": str(date.today())}
    if route == "ppt" and decks:
        info["identity_main"] = str(decks[0])
    info["source_roots"] = source_roots or srcs
    info["content_id"] = tm.source(info)
    (proj / "project.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    write_templates(proj, route)
    tm.remember(proj, info)
    tm.describe(route, info["content_id"], tm.Cloud().read())
    print(f"✓ 项目：{proj}")
    say_next("读总览（资料：thumbs/；PPT：总览.jpg）→ 填《资料卡.md》→ run.py facts → 写《规划.md》+《规划表.csv》给用户确认")


def write_templates(proj, route):
    card = proj / "资料卡.md"
    if not card.exists():
        card.write_text(TEMPLATE_CARD.format(route="PPT 笔记" if route == "ppt" else "资料笔记"), encoding="utf-8")
    t = proj / "规划表.csv"
    if not t.exists():
        head = (PPT_COLUMNS if route == "ppt" else MAT_COLUMNS) + ["主推主题", "主推页"]
        with open(t, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerow(head)


TEMPLATE_CARD = """# 资料卡

- 路线：{route}（判断依据见 project.json；不对就在规划里说明，重跑 run.py new --route）
- 品类：
- 是什么：（年级学科版本 / 主题、几份几页、每份的结构；只写真有的）

## 事实（每条带出处）

| 事实 | 出处（D01 第 3 页 / 文件名 / PPT 第 2 页） |
|---|---|
|  |  |

## 候选卖点（只从上面的事实里提，请用户圈定）

- 卖点：
"""
MAT_COLUMNS = ["篇", "封面类型", "封面文案", "封面参数", "标题", "正文", "标签", "角度", "目录", "资料页", "批注", "边框", "原封面", "配色", "品类"]
PPT_COLUMNS = ["篇", "标题", "正文", "标签", "首图布局", "首图页码", "首图标题", "首图小字", "展示方式", "展示页码", "品类", "色卡", "字体", "版式模板", "高级"]


# ---------------------------------------------------------------- facts
def facts(a):
    import paths
    proj = paths.project(a[0])
    card = proj / "资料卡.md"
    if not card.exists():
        sys.exit(f"❌ 没有 {card}")
    text = card.read_text(encoding="utf-8")
    corpus = ""
    for t in sorted((proj / "text").glob("*.txt")):
        corpus += t.read_text(encoding="utf-8", errors="replace")
    inv = proj / "inventory.json"
    if inv.exists():
        d = json.loads(inv.read_text(encoding="utf-8"))
        corpus += json.dumps(d, ensure_ascii=False)
    pj = proj / "project.json"
    if pj.exists():
        corpus += pj.read_text(encoding="utf-8")
    sec = text.split("## 候选卖点")[-1]
    bad = []
    for line in sec.splitlines():
        for n in re.findall(r"\d+(?:\.\d+)?", line):
            if n not in corpus:
                bad.append((n, line.strip()))
    if not corpus.strip():
        print("⚠️ 没有可核对的文字（PPT 路线 / 扫描件）：卖点数字请对照总览图或页面逐个核对")
    if bad:
        print("⚠️ 这些数字在资料文字和文件名里没找到，确认出处后再用：")
        for n, line in bad:
            print(f"   「{n}」 ← {line}")
    else:
        print("✓ 候选卖点里的数字都能在资料里找到")
    say_next("写《规划.md》+《规划表.csv》，把规划贴给用户确认（唯一确认点）")


# ---------------------------------------------------------------- plan / build / qa
def plan_cmd(a):
    call([script("plan.py"), *a])


def build(a):
    import paths
    proj = paths.project(a[0])
    route = paths.route_of(proj)
    if route == "ppt":
        if len(a) > 1:
            print("（PPT 路线出图不支持 --only / --img，整批重出）")
        call([script("ppt", "build_batch.py"), proj / "batch.json"], cwd=str(proj))   # batch 里的相对路径按项目目录算
    else:
        call([script("material", "build.py"), proj, *a[1:]])
        if "--img" in a:
            return
    say_next(f"{PYCMD} \"{script('run.py')}\" qa \"{proj}\"")


def qa_cmd(a):
    call([script("qa.py"), *a])


# ---------------------------------------------------------------- deliver / more
def note_meta(nd, route):
    p = nd / "note.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def deliver(a):
    import deliver as delivery
    out, projects = delivery.main(a)
    for proj in projects:
        summary(proj)
    print(f"本批笔记图（保留所有旧版）：{out}")


def summary(proj):
    import paths
    from PIL import Image
    route = paths.route_of(proj)
    folder = proj
    if route == "ppt" and (proj/"batch.json").exists():
        folder = proj / json.loads((proj/"batch.json").read_text(encoding="utf-8-sig")).get("out_root", ".")
    notes = sorted(folder.glob("笔记[0-9][0-9]"))
    if not notes:
        sys.exit("❌ 还没出图")
    qa_rep = proj / "质检报告.md"
    if not qa_rep.exists() or "⛔ 拦截 0 条" not in qa_rep.read_text(encoding="utf-8"):
        print("⚠️ 质检报告还没通过（或没跑过）：先 run.py qa，拦截清零再交付")
    lines = [f"# 交付清单（{'PPT 笔记' if route == 'ppt' else '资料笔记'}）", "", f"项目：{proj}", ""]
    covers = []
    for nd in notes:
        m = note_meta(nd, route)
        pngs = sorted(nd.glob("[0-9][0-9].png"))
        if pngs:
            covers.append(pngs[0])
        lines += [f"## {nd.name} · {len(pngs)} 张", "", f"**标题**：{m.get('标题', '')}", "", m.get("正文", ""), "",
                  f"**标签**：{m.get('标签', '')}", "", f"预览：{nd / '预览.jpg'}", ""]
    if covers:
        w = 360
        ims = [Image.open(c).convert("RGB") for c in covers]
        hs = [round(im.height * w / im.width) for im in ims]
        cols = min(len(ims), 7)
        rows = (len(ims) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (w + 16) + 16, rows * (max(hs) + 16) + 16), (235, 235, 235))
        for k, im in enumerate(ims):
            sheet.paste(im.resize((w, hs[k])), (16 + (k % cols) * (w + 16), 16 + (k // cols) * (max(hs) + 16)))
        sheet.save(proj / "封面总览.jpg", quality=85)
        lines += [f"封面总览：{proj / '封面总览.jpg'}", ""]
    (proj / "交付.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    import paths
    tgt = paths.user_prefs().get("publish_target")
    up = {"feishu": "/上传飞书（已设为发布目标）", "workbench": "/上传工作台（已设为发布目标）"}.get(tgt, "/上传飞书 或 /上传工作台")
    say_next(f"把每篇标题 / 正文 / 标签和各篇 预览.jpg 发给用户；要上传就 {up}")


def more(a):
    import paths
    proj = paths.project(a[0])
    route = paths.route_of(proj)
    memory([str(proj)])
    rec = proj / "记录.json"
    bp = proj / "batch.json"
    used = []
    if rec.exists():
        used = json.loads(rec.read_text(encoding="utf-8"))
    elif bp.exists():
        b = json.loads(bp.read_text(encoding="utf-8"))
        for i, n in enumerate(b.get("notes", []), 1):
            c = n.get("cover", {})
            used.append({"笔记": f"笔记{i:02d}", "封面": c.get("layout"), "标题": n.get("title"),
                         "页码": c.get("pages", []) + n.get("display_pages", [])[:6], "展示": n.get("display")})
    done = {p.name for p in proj.glob("笔记[0-9][0-9]") if (p/"01.png").exists()}
    for u in used:
        if u.get("笔记") in done:
            print(json.dumps(u, ensure_ascii=False))
    planned = len(json.loads(bp.read_text(encoding="utf-8")).get("notes", [])) if bp.exists() else 0
    n = max([planned] + [int(k[2:]) for k in done])
    print(f"\n已有 {len(done)} 篇；补的从 笔记{n + 1:02d} 开始。换没用过的资料页 / 页码、标题和封面文案；同素材只选云端未使用的模板。")
    say_next("在规划表.csv 末尾追加新篇 → 给用户确认 → run.py plan → run.py build <项目>" + (" --only <新篇号>" if route == "material" else ""))


# ---------------------------------------------------------------- upload
def upload(a):
    import paths
    if not a or a[0] not in ("feishu", "workbench"):
        sys.exit("用法：run.py upload feishu|workbench <项目> …")
    proj = paths.project(a[1])
    if a[0] == "feishu":
        call([script("upload", "upload_batch.py"), proj, *a[2:]])
        return
    notes = []
    for nd in sorted(proj.glob("笔记[0-9][0-9]")):
        m = note_meta(nd, None)
        imgs = sorted(nd.glob("[0-9][0-9].png"))[:18]                      # G16
        tags = [t.strip() for t in m.get("标签", "").split("#") if t.strip()]   # G17
        notes.append({"笔记": nd.name, "path": str(nd.resolve()), "title": m.get("标题"), "body": m.get("正文"),
                      "tags": tags, "images": [str(p.resolve()) for p in imgs]})
    out = proj / "工作台待上传.json"
    out.write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"✓ 已整理 {len(notes)} 篇 → {out}")
    say_next("按 references/upload/workbench.md 调用流量蜂 MCP：查重 → create_draft → add_media → reorder_media → get_draft 回读；进度写 工作台上传记录.json")


def theme(a):
    print("PPT 色卡（P14）：雾霾蓝 浅灰白 奶油杏 薄荷绿 藕荷粉 浅丁香 米白青 暖沙金")
    for d in ("themes", "templates", "layouts"):
        fs = sorted((SKILL / "assets" / d).glob("*.json"))
        names = [json.loads(f.read_text(encoding="utf-8")).get("name") or f.stem for f in fs]
        print(f"assets/{d}/：" + ("、".join(names) or "（空）"))
    sc = SKILL / "assets" / "scenes" / "scenes.json"
    if sc.exists():
        print("场景（P23）：" + "、".join(json.loads(sc.read_text(encoding="utf-8")).keys()))


CMDS = {"setup": setup, "doctor": doctor, "prefs": prefs_cmd, "new": new, "facts": facts, "plan": plan_cmd,
        "build": build, "qa": qa_cmd, "deliver": deliver, "more": more, "upload": upload, "theme": theme, "memory": memory,
        "target": target}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        sys.exit(__doc__)
    CMDS[sys.argv[1]](sys.argv[2:])
