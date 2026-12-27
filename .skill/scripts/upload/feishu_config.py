"""飞书上传目标配置在哪：按顺序找第一个存在、且填了 base_token 的。skill 本体里只放 config.example.json（空白模板）。

  1. 环境变量 XHS_FEISHU_CONFIG 指向的文件
  2. <工作区>/config.local.json
  3. ~/.xhs-notes/config.json
  4. <skill>/config.local.json
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from paths import ROOT, SKILL, USER_DIR  # noqa: E402


def candidates():
    env = os.environ.get("XHS_FEISHU_CONFIG")
    out = [Path(env).expanduser()] if env else []
    return out + [ROOT / "config.local.json", USER_DIR / "config.json", SKILL / "config.local.json"]


def load(required=True):
    for p in candidates():
        try:
            cfg = json.loads(p.read_text(encoding="utf-8"))["feishu"]
        except Exception:
            continue
        if cfg.get("base_token"):
            cfg["_path"] = str(p)
            return cfg
    if required:
        sys.exit("❌ 还没配置飞书上传目标：运行 run.py target feishu --url <多维表格链接>（没有表就用 --create 新建），"
                 "见 references/setup.md 第 3.1 节")
    return None
