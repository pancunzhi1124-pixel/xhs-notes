#!/usr/bin/env python3
"""上传一篇笔记到飞书多维表格，只写 标题 / 正文 / 标签 / 图片 四个字段。upload_note.py 的跨平台版，行为一样。

用法: python3 upload_note.py <note.json> <图片1> [图片2 ...]
  note.json: {"标题": "...", "正文": "...", "标签": "#a#b"}
  环境变量 RECORD_ID 有值时：不建记录，只把图片补传到这条记录（续传用）
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import feishu_config  # noqa: E402

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

LARK = shutil.which("lark-cli") or "lark-cli"   # Windows 上 npm 装的是 lark-cli.cmd，要先解析出完整路径


def main(a):
    if len(a) < 2:
        sys.exit("用法: upload_note.py <note.json> <图片1> [图片2 ...]")
    cfg = feishu_config.load()
    note_json, imgs = a[0], a[1:]
    for f in imgs:
        if not os.path.isfile(f):
            sys.exit(f"图片不存在: {f}")
    base = ["--base-token", cfg["base_token"], "--table-id", cfg["table_id"]]
    rid = os.environ.get("RECORD_ID")
    # 1. 新建记录（标题 / 正文 / 标签）
    if rid:
        print(f"补传图片到已有记录: {rid}")
    else:
        note = json.load(open(note_json, encoding="utf-8"))
        rec = {k: note[k] for k in ("标题", "正文", "标签") if note.get(k)}
        r = subprocess.run([LARK, "base", "+record-batch-create", *base,
                            "--json", json.dumps({"create_records": [rec]}, ensure_ascii=False), "--as", "user"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        try:
            d = json.loads(r.stdout)
        except json.JSONDecodeError:
            sys.exit(f"创建记录失败: {r.stdout}{r.stderr}")
        if not d.get("ok"):
            sys.exit("创建记录失败: " + json.dumps(d, ensure_ascii=False))
        data = d["data"]
        ids = data.get("record_id_list") or [x.get("record_id") for x in data.get("records", [])]
        rid = ids[0]
        print(f"已创建记录: {rid}", flush=True)
    # 2. 按传入顺序上传图片。lark-cli 只读当前目录下的文件：切到图片所在目录，用相对路径传
    absd = [os.path.abspath(f) for f in imgs]
    base_dir = os.path.commonpath([os.path.dirname(f) for f in absd])
    files = []
    for f in absd:
        files += ["--file", os.path.relpath(f, base_dir)]
    r = subprocess.run([LARK, "base", "+record-upload-attachment", *base, "--record-id", rid,
                        "--field-id", cfg["fields"]["图片"], *files, "--as", "user"],
                       cwd=base_dir, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit(f"上传图片失败: {r.stderr[-500:] or r.stdout[-500:]}")
    print(f"已上传 {len(imgs)} 张图片")
    print(f"完成: {cfg['domain']}/base/{cfg['base_token']}?table={cfg['table_id']}")


if __name__ == "__main__":
    main(sys.argv[1:])
