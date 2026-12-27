"""首次配置飞书多维表格上传目标：用已有的表（给链接），或新建一张带好四个字段的表，然后写 config.local.json。

  run.py target feishu --url <多维表格链接>        用已有的表：解析链接 → 核对四个字段 → 写配置
  run.py target feishu --create [--name 名称]     新建多维表格（标题 / 正文 / 标签 / 图片）→ 写配置

只读写「标题、正文、标签、图片」四个字段（G10）；配置文件里只有表格地址和字段 ID，不含任何密钥。
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from paths import ROOT  # noqa: E402

LARK = shutil.which("lark-cli") or "lark-cli"   # Windows 上 npm 装的是 lark-cli.cmd
EXPECTED = {"标题": "text", "正文": "text", "标签": "text", "图片": "attachment"}
FIELDS_SCHEMA = [{"name": k, "type": t} for k, t in EXPECTED.items()]


def lark(*args):
    if not shutil.which("lark-cli"):
        sys.exit("❌ 没找到飞书 CLI：先装 Node.js，再运行 npm install -g @larksuite/cli，然后 lark-cli auth login（见 references/setup.md 第 3.1 节）")
    r = subprocess.run([LARK, *args, "--as", "user"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        d = json.loads(r.stdout)
    except json.JSONDecodeError:
        sys.exit(f"❌ lark-cli 输出无法解析：\n{r.stdout[-800:]}\n{r.stderr[-800:]}")
    if not d.get("ok", True):
        msg = json.dumps(d, ensure_ascii=False)
        hint = "需要登录或补权限：按 references/upload/feishu.md 第 2 节授权（报错里会写缺哪个权限）后重跑" \
            if re.search(r"scope|auth|login|token|unauthor", msg, re.I) else "看上面的报错处理后重跑"
        sys.exit(f"❌ 飞书返回错误：{msg[:800]}\n   → {hint}")
    return d


def find(obj, pred):
    """在嵌套 JSON 里找第一个满足 pred(key, value) 的值。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if pred(k, v):
                return v
            got = find(v, pred)
            if got is not None:
                return got
    elif isinstance(obj, list):
        for v in obj:
            got = find(v, pred)
            if got is not None:
                return got
    return None


def parse_url(url):
    u = urlparse(url.strip())
    if not u.scheme or not u.netloc:
        sys.exit("❌ 这不是一个完整的飞书链接（应以 https:// 开头）")
    q = parse_qs(u.query)
    out = {"domain": f"{u.scheme}://{u.netloc}", "table_id": (q.get("table") or [""])[0], "view_id": (q.get("view") or [""])[0]}
    m = re.search(r"/base/([A-Za-z0-9]+)", u.path)
    if m:
        out["base_token"] = m.group(1)
    elif "/wiki/" in u.path:   # 放在知识库里的多维表格：先查出表格本身的 token
        node = lark("wiki", "+node-get", "--node-token", url.strip())
        tok = find(node, lambda k, v: k == "obj_token" and isinstance(v, str))
        typ = find(node, lambda k, v: k == "obj_type" and isinstance(v, str)) or ""
        if not tok or "bitable" not in typ:
            sys.exit(f"❌ 这个知识库页面不是多维表格（类型：{typ or '未知'}），请给多维表格的链接")
        out["base_token"] = tok
    else:
        sys.exit("❌ 没认出多维表格：链接里应有 /base/ 或 /wiki/。请在多维表格里点「分享」复制链接")
    return out


def table_id_of(base_token):
    d = lark("base", "+table-list", "--base-token", base_token)
    tid = find(d, lambda k, v: k in ("table_id", "id") and isinstance(v, str) and v.startswith("tbl"))
    if not tid:
        sys.exit("❌ 这个多维表格里没找到数据表")
    return tid


def field_ids(base_token, table_id):
    d = lark("base", "+field-list", "--base-token", base_token, "--table-id", table_id)
    fields = find(d, lambda k, v: k in ("fields", "items") and isinstance(v, list)) or []
    got = {(f.get("field_name") or f.get("name")): f for f in fields if isinstance(f, dict)}
    missing = [k for k in EXPECTED if k not in got]
    wrong = [f"{k}（现在是 {got[k].get('type')}，应为 {t}）" for k, t in EXPECTED.items() if k in got and got[k].get("type") != t]
    if missing or wrong:
        sys.exit("❌ 表里的字段不对：" + "；".join([f"缺少 {'、'.join(missing)}"] * bool(missing) + wrong) +
                 "\n   → 表里要有 标题、正文、标签（文本）和 图片（附件）四个字段，名字一字不差；"
                 "也可以改用 run.py target feishu --create 新建一张")
    return {k: got[k].get("field_id") or got[k].get("id") for k in EXPECTED}


def write_config(cfg):
    path = ROOT / "config.local.json"
    if path.exists():
        bak = path.with_name("config.local.bak.json")
        shutil.copy(path, bak)
        print(f"   原配置已备份：{bak}")
    data = {"feishu": {"说明": "上传目标：飞书多维表格（run.py target feishu 生成）。只写 标题 / 正文 / 标签 / 图片 四个字段。", **cfg}}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def setup(a):
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else d
    if "--url" in a:
        cfg = parse_url(opt("--url", ""))
        cfg["table_id"] = cfg["table_id"] or table_id_of(cfg["base_token"])
    elif "--create" in a:
        name = opt("--name", "小红书笔记")
        d = lark("base", "+base-create", "--name", name, "--table-name", "笔记",
                 "--fields", json.dumps(FIELDS_SCHEMA, ensure_ascii=False), "--time-zone", "Asia/Shanghai")
        tok = find(d, lambda k, v: k in ("base_token", "app_token") and isinstance(v, str))
        url = find(d, lambda k, v: k == "url" and isinstance(v, str) and "/base/" in v) or ""
        if not tok and url:
            tok = parse_url(url)["base_token"]
        if not tok:
            sys.exit("❌ 新建成功但没拿到表格 token，请到飞书里打开这张表，复制链接后运行：run.py target feishu --url <链接>\n"
                     + json.dumps(d, ensure_ascii=False)[:600])
        cfg = {"domain": f"{urlparse(url).scheme}://{urlparse(url).netloc}" if url else "https://feishu.cn",
               "base_token": tok, "view_id": "",
               "table_id": find(d, lambda k, v: k == "table_id" and isinstance(v, str)) or table_id_of(tok)}
        print(f"✓ 已新建多维表格「{name}」" + (f"：{url}" if url else ""))
    else:
        sys.exit("用法：run.py target feishu --url <多维表格链接>  或  run.py target feishu --create [--name 名称]")
    cfg["fields"] = field_ids(cfg["base_token"], cfg["table_id"])
    path = write_config(cfg)
    print(f"✓ 飞书上传目标已配置：{path}")
    print(f"   表格：{cfg['domain']}/base/{cfg['base_token']}?table={cfg['table_id']}")
    return cfg
