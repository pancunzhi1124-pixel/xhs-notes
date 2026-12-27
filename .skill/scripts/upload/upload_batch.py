#!/usr/bin/env python3
"""「/上传飞书」：把一个项目（资料笔记或 PPT 笔记）的全部笔记逐篇上传到飞书多维表格（目标见 feishu_config.py 的查找顺序）。

用法:
  python3 upload_batch.py <项目>            # 上传该目录下所有 笔记XX/
  python3 upload_batch.py <项目> --dry-run  # 只预检 + 列出计划，不上传

流程（任何一步失败都立即停下）:
  1. 预检：表里 标题/正文/标签（文本）、图片（附件）四个字段存在且类型正确。
  2. 按 笔记01 → 笔记N 顺序逐篇调用 upload_note.py：建记录 → 按顺序传图。
  3. 每篇传完用 +record-get 回读，核对标题、标签、图片张数。
  4. 结果写进 <项目>/上传记录.json：
     - 已成功（uploaded）的篇重跑时跳过；
     - 记录已建但图片没传完（partial）的篇，重跑时只补传图片，绝不重建记录。
  5. 改图后重传：python3 upload_batch.py <目录> --replace 1,4,13
     对已上传的篇原地替换：保留原记录（不删记录、不重复建），先移除旧图，再按顺序传新图，同时更新标题 / 正文 / 标签，最后回读核对。
  6. 只改了文案：python3 upload_batch.py <目录> --update-text 1,3,5
     只更新标题 / 正文 / 标签（读各篇 note.json），不动图片，回读核对正文。
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import feishu_config  # noqa: E402

for _st in (sys.stdout, sys.stderr):   # Windows 控制台 / 管道默认 GBK：统一输出 UTF-8，打印 ✅ ❌ 不报错
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
CFG = feishu_config.load()
EXPECTED = {"标题": "text", "正文": "text", "标签": "text", "图片": "attachment"}
UPLOAD_NOTE = os.path.join(HERE, "upload_note.py")

LARK = shutil.which("lark-cli") or "lark-cli"   # Windows 上 npm 装的是 lark-cli.cmd，要先解析出完整路径


def lark(*args):
    r = subprocess.run([LARK, "base", *args, "--base-token", CFG["base_token"],
                        "--table-id", CFG["table_id"], "--as", "user"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        sys.exit(f"lark-cli 输出无法解析:\n{r.stdout}\n{r.stderr}")


def preflight():
    d = lark("+field-list")
    if not d.get("ok"):
        sys.exit("预检失败（可能需要重新授权，见 references/upload/feishu.md 第 2 节）: " + json.dumps(d, ensure_ascii=False))
    fields = {f.get("field_name") or f.get("name"): f.get("type") for f in d["data"]["fields"]}
    bad = {k: fields.get(k) for k, t in EXPECTED.items() if fields.get(k) != t}
    if bad:
        sys.exit(f"表结构和预期不一致，停止上传: {bad}")


def readback(record_id, note, n_images):
    text = json.dumps(lark("+record-get", "--record-id", record_id, "--format", "json"), ensure_ascii=False)
    problems = []
    if note["标题"] not in text:
        problems.append("标题不一致")
    if note["标签"][:20] not in text:
        problems.append("标签不一致")
    got = text.count('"file_token"')
    if got != n_images:
        problems.append(f"图片 {got}/{n_images}")
    return problems


def replace_note(nd, rid):
    """已上传的篇原地替换图片和文案：移除旧附件 → 更新文本字段 → 按顺序传新图。"""
    note = json.load(open(os.path.join(nd, "note.json"), encoding="utf-8"))
    imgs = sorted(glob.glob(os.path.join(nd, "[0-9][0-9].png")))
    text = json.dumps(lark("+record-get", "--record-id", rid, "--format", "json"), ensure_ascii=False)
    tokens = re.findall(r'"file_token":\s*"([^"]+)"', text)
    for i in range(0, len(tokens), 50):
        args = ["+record-remove-attachment", "--record-id", rid, "--field-id", CFG["fields"]["图片"], "--yes"]
        for t in tokens[i:i + 50]:
            args += ["--file-token", t]
        d = lark(*args)
        if not d.get("ok"):
            sys.exit(f"移除旧图失败: {json.dumps(d, ensure_ascii=False)[:500]}")
    upd = {"update_records": {rid: {k: note[k] for k in ("标题", "正文", "标签")}}}
    d = lark("+record-batch-update", "--json", json.dumps(upd, ensure_ascii=False))
    if not d.get("ok"):
        sys.exit(f"更新文案失败: {json.dumps(d, ensure_ascii=False)[:500]}")
    env = dict(os.environ, RECORD_ID=rid)
    r = subprocess.run([sys.executable, UPLOAD_NOTE, os.path.join(nd, "note.json"), *imgs],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if r.returncode != 0:
        sys.exit(f"{os.path.basename(nd)} 传新图失败（旧图已移除，重跑 --replace 会接着传）:\n{r.stderr[-500:]}")
    return note, len(imgs), len(tokens), readback(rid, note, len(imgs))


def main():
    from paths import project
    root = str(project(sys.argv[1]))
    dry = "--dry-run" in sys.argv
    link = f"{CFG['domain']}/base/{CFG['base_token']}?table={CFG['table_id']}&view={CFG.get('view_id', '')}"
    log_path = os.path.join(root, "上传记录.json")
    log = json.load(open(log_path, encoding="utf-8")) if os.path.exists(log_path) else {}
    notes = sorted(glob.glob(os.path.join(root, "笔记[0-9][0-9]")))
    if not notes:
        sys.exit(f"{root} 下没有 笔记XX/ 目录，先完成第一步做笔记（/资料笔记 或 /PPT笔记）")
    preflight()
    if "--update-text" in sys.argv:
        which = [f"笔记{int(x):02d}" for x in sys.argv[sys.argv.index("--update-text") + 1].split(",") if x]
        upd = {}
        for name in which:
            rid = log.get(name, {}).get("record_id")
            if not rid:
                sys.exit(f"{name} 没有上传记录，不能更新文案")
            note = json.load(open(os.path.join(root, name, "note.json"), encoding="utf-8"))
            upd[rid] = {k: note[k] for k in ("标题", "正文", "标签")}
        if dry:
            print(f"将更新 {len(upd)} 篇文案: {', '.join(which)}")
            return
        d = lark("+record-batch-update", "--json", json.dumps({"update_records": upd}, ensure_ascii=False))
        if not d.get("ok"):
            sys.exit(f"更新文案失败: {json.dumps(d, ensure_ascii=False)[:500]}")
        for name in which:
            rid = log[name]["record_id"]
            text = json.dumps(lark("+record-get", "--record-id", rid, "--format", "json"), ensure_ascii=False)
            ok = json.dumps(upd[rid]["正文"], ensure_ascii=False)[1:-1] in text
            print(f"{name}: {rid} · 文案{'已更新，回读通过' if ok else '回读不一致'}")
            if not ok:
                sys.exit("回读核对不通过，已停止")
        print(f"文案更新完成: {link}")
        return
    if "--replace" in sys.argv:
        which = [f"笔记{int(x):02d}" for x in sys.argv[sys.argv.index("--replace") + 1].split(",") if x]
        for name in which:
            rid = log.get(name, {}).get("record_id")
            if not rid:
                sys.exit(f"{name} 没有上传记录，不能替换；去掉 --replace 正常上传")
            if dry:
                print(f"{name}: 将替换记录 {rid}")
                continue
            note, n, old_n, problems = replace_note(os.path.join(root, name), rid)
            log[name] = {"status": "uploaded" if not problems else "partial", "record_id": rid,
                         "title": note["标题"], "images": n, "check": problems or "ok", "replaced": True}
            json.dump(log, open(log_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print(f"{name}: {rid} · 移除旧图 {old_n} 张 · 传新图 {n} 张 · 回读{'通过' if not problems else '异常 ' + str(problems)}")
            if problems:
                sys.exit("回读核对不通过，已停止")
        print(f"替换完成: {link}")
        return
    print(f"预检通过，待上传 {len(notes)} 篇，顺序: {' → '.join(os.path.basename(n) for n in notes)}")
    for nd in notes:
        name = os.path.basename(nd)
        prev = log.get(name, {})
        if prev.get("status") == "uploaded":
            print(f"{name}: 已上传过（{prev['record_id']}），跳过")
            continue
        note = json.load(open(os.path.join(nd, "note.json"), encoding="utf-8"))
        imgs = sorted(glob.glob(os.path.join(nd, "[0-9][0-9].png")))
        if dry:
            print(f"{name}: {len(imgs)} 张图 · {note['标题']}")
            continue
        env = dict(os.environ)
        if prev.get("status") == "partial" and prev.get("record_id"):
            env["RECORD_ID"] = prev["record_id"]   # 记录已建：只补传图片
            print(f"{name}: 记录 {prev['record_id']} 已存在，只补传图片")
        r = subprocess.run([sys.executable, UPLOAD_NOTE, os.path.join(nd, "note.json"), *imgs],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        m = re.search(r"已创建记录: (\S+)", r.stdout)
        rid = m.group(1) if m else env.get("RECORD_ID")
        if r.returncode != 0 or not rid:
            log[name] = {"status": "partial" if rid else "failed", "record_id": rid, "error": (r.stderr or r.stdout)[-500:]}
            json.dump(log, open(log_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            sys.exit(f"{name} 上传失败，已停止。记录: {rid or '未建'}（重跑本脚本会自动续传，不会重复建记录）\n{r.stderr[-500:]}")
        problems = readback(rid, note, len(imgs))
        log[name] = {"status": "uploaded" if not problems else "partial", "record_id": rid,
                     "title": note["标题"], "images": len(imgs), "check": problems or "ok"}
        json.dump(log, open(log_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"{name}: {rid} · {len(imgs)} 张 · 回读{'通过' if not problems else '异常 ' + str(problems)}")
        if problems:
            sys.exit("回读核对不通过，已停止，请检查该记录")
    print(f"演练结束，未上传任何内容。目标表: {link}" if dry else f"完成: {link}")


if __name__ == "__main__":
    main()
