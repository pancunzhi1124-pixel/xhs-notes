"""工作区与项目路径（所有脚本都从这里取路径）。

工作区结构：
  <工作区>/
    .skill/      本 skill（SKILL.md、scripts、references、assets、shortcuts）
    输入资料/     用户放的资料包、PPT、对标图 / 版式图
    输出项目/     每份资料一个项目：<YYYY-MM-DD>_<名称>/

工作区按这个顺序找（找到就用）：
  1. 环境变量 XHS_NOTES_HOME
  2. skill 的上一级目录里有 输出项目/ 或 输入资料/（解压即用、软链接安装都走这条）
  3. 用户偏好里记下的 workspace（run.py setup 写入：~/.xhs-notes/偏好.json）
  4. 当前目录
skill 被平台「复制」安装到别处时，靠 3、4 找回工作区，产出不会写进 skill 安装目录。

老项目：偏好里的 extra_project_roots 可以列出旧工作区的 输出项目/、旧 PPT 笔记的 输出/，按名字也能找到。
"""
import json
import os
from datetime import date
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
USER_DIR = Path.home() / ".xhs-notes"
USER_PREFS = USER_DIR / "偏好.json"


def user_prefs():
    try:
        return json.loads(USER_PREFS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _has_ws(p):
    return p and ((p / "输出项目").is_dir() or (p / "输入资料").is_dir())


def workspace():
    env = os.environ.get("XHS_NOTES_HOME")
    if env:
        return Path(env).expanduser().resolve()
    if _has_ws(SKILL.parent):
        return SKILL.parent
    w = user_prefs().get("workspace")
    if w and Path(w).expanduser().is_dir():
        return Path(w).expanduser()
    return Path.cwd()


ROOT = workspace()
INPUT = ROOT / "输入资料"
OUTPUT = ROOT / "输出项目"


def project_roots():
    roots = [OUTPUT]
    for r in user_prefs().get("extra_project_roots", []):
        p = Path(r).expanduser()
        if p.is_dir() and p not in roots:
            roots.append(p)
    return roots


def project(p):
    """项目目录：给路径就用路径；只给名字时到 输出项目/（及偏好里登记的老项目目录）下找，可以不带日期前缀。"""
    q = Path(str(p)).expanduser()
    if q.is_file():
        q = q.parent
    if q.exists():
        return q.resolve()
    for base in project_roots():
        if (base / str(p)).exists():
            return base / str(p)
    for base in project_roots():
        hits = sorted(base.glob(f"*_{p}")) or sorted(x for x in base.glob("*") if x.is_dir() and str(p) in x.name)
        if hits:
            return hits[-1]
    raise SystemExit(f"❌ 找不到项目「{p}」：既不是路径，{OUTPUT} 下也没有同名项目")


def new_project(name):
    """新项目目录：输出项目/<今天>_<名称>。"""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    return OUTPUT / f"{date.today():%Y-%m-%d}_{name}"


def source(p):
    """资料路径：给路径就用路径；只给名字时到 输入资料/ 下找。"""
    q = Path(p).expanduser()
    if q.exists() or not (INPUT / p).exists():
        return q
    return INPUT / p


def route_of(proj):
    """项目走哪条路线：project.json 里记的；老项目按特征认（slides/ = PPT，其余 = 资料）。"""
    proj = Path(proj)
    try:
        return json.loads((proj / "project.json").read_text(encoding="utf-8"))["route"]
    except Exception:
        pass
    if (proj / "slides").is_dir():
        return "ppt"
    return "material"
