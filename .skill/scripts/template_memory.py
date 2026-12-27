"""Read before planning, check again before rendering, then publish a whole batch."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from cloud_index import Cloud
import paths
import content_memory as content
from source_identity import identify
from template_layouts import catalog, keys
from visual_codes import check_colors, details, link, VISUAL

LAST = paths.USER_DIR / "last-source.json"
RECEIPT = ".layout-receipt.json"


def _json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def remember(project, info):
    # Only a local convenience pointer. Never send this object to Cloud.
    LAST.parent.mkdir(parents=True, exist_ok=True)
    data = dict(sources=info["sources"], route=info["route"], project=str(Path(project).resolve()) if project else "")
    if info.get("each"):
        data["each"] = True
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=LAST.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f.name, LAST)


def last():
    if not LAST.is_file():
        raise SystemExit("这台设备还没有最近素材，请指定一次素材文件或文件夹。")
    return _json(LAST)


def source(info):
    try:
        key = identify(info["route"], info["sources"], info.get("identity_main") or info.get("main"))
    except (ValueError, OSError, KeyError) as exc:
        raise SystemExit(f"无法核对素材内容，请指定可读取的原文件。{exc}")
    if info.get("content_id") and key != info["content_id"]:
        raise SystemExit("原素材内容已变化，请用 new 重新入库，避免把旧图记到新素材。")
    return key


def project_source(root, route):
    p = Path(root) / "project.json"
    if not p.exists():
        raise SystemExit("缺少 project.json，请用 run.py new 指定原素材入库，不能按项目名判断。")
    info = _json(p)
    if info.get("route") != route:
        raise SystemExit("项目路线不匹配。")
    return source(info)


def describe(route, key, records, count=0):
    lib = catalog(route)
    used = records.get(key, set())
    content.describe(used)
    used = {v for v in used if not v.startswith(content.META)}
    if route == "ppt":
        from ppt_visual import label
        layouts = sorted(k for k in used if k.startswith(("p","g")))
        print("已用：" + ("、".join(lib.get(k,label(k)) for k in layouts) or "无"))
        for code in layouts:
            for v in sorted(used):
                if v[2:8] != link(code):
                    continue
                if VISUAL.fullmatch(v):
                    print("生图前避开",lib.get(code,label(code)),details(v))
                elif v.startswith("y1"):
                    print("背景取色" if v[8]=="b" else "装饰取色",
                          " ".join("#"+v[i:i+6].upper() for i in range(9,len(v),6)))
        print("构图参考（按实测尺寸判断，不按名称轮用）："+"、".join(lib.values()))
        print("先做专属方案，用 plan <项目> --check 预检后再生图。")
        return layouts
    available = [k for k in lib if k not in used]
    def labels(items):
        return "、".join(f"{lib.get(k,'自定义')}[{k}]" for k in items) or "无"
    print("已用：" + labels(sorted(used)))
    print(f"未用候选（{len(available)}，按实际素材筛选）：" + labels(available))
    if len(available) < max(1, count):
        print("候选不足，请增加新结构，不循环复用。")
    return available


def _fingerprint(note):
    raw = json.dumps(note, sort_keys=True, ensure_ascii=False, separators=(",",":"))
    return hashlib.sha256(raw.encode()).hexdigest()


class Batch:
    def __init__(self, root, route, batch, selected=None, partial=None, cloud=None, draft=False):
        root = Path(root).resolve()
        self.out = (root / batch.get("out_root", ".")).resolve() if route == "ppt" else root
        self.source = project_source(root, route)
        self.cloud = cloud or Cloud()
        self.partial = partial
        self.draft = draft
        self.content, self.plans = {}, {}
        self.route = route
        self.batch = batch
        self.root = root
        self.todo, self.additions, seen = {}, set(), {}
        used = self.cloud.read().get(self.source, set())
        lib = catalog(route)
        if route == "ppt":
            import ppt_visual
            from ppt.sequence import plan_images
            slides, ratio = ppt_visual.load_slides(root, batch)
        if draft:
            describe(route, self.source, {self.source:used})
        for i, note in enumerate(batch["notes"],1):
            if selected is not None and i not in selected:
                continue
            if route == "ppt":
                try:
                    images = plan_images(root, batch, dict(note, _doc_offset=i-1), len(slides))
                    from ppt.preflight import outline
                    agreed = batch.get("approved_pages",{}).get(str(i))
                    if agreed is not None and agreed!=outline(images):
                        raise ValueError("配套或 PPT 图序与已核对的规划不一致，请先复核并更新规划。")
                    self.plans[i] = images
                    ids = ppt_visual.design(root, batch, dict(note, images=images), slides, ratio, draft)
                    primary = next((v[2:8] for v in ids if VISUAL.fullmatch(v)),None)
                    primary = next((v for v in sorted(ids) if link(v)==primary),sorted(ids)[0])
                except (KeyError, ValueError, IndexError, OSError) as e:
                    raise SystemExit(f"笔记{i:02d} 排版或装饰不完整：{e}")
                for k in ids:
                    if k.startswith("g"):
                        lib[k] = ppt_visual.label(k)
                    elif k.startswith("a1"):
                        lib[k] = "同一张背景或装饰图"
                    elif VISUAL.fullmatch(k):
                        lib[k] = "相同视觉方案"
                    elif k.startswith("y1"):
                        lib[k] = "相同的素材取色"
            else:
                from material.limits import check_images
                from template_layouts import template
                issues = check_images(note)
                if issues:
                    raise SystemExit(f"笔记{i:02d}："+"；".join(issues))
                images = note["images"]
                ids = keys(route, note)
                primary = template(route,images[0])
                shape = content.book_shape(images[0])
                if shape:
                    ids.add(shape)
                    lib[shape] = "相同图幅的书封与内页结构"
            for k in sorted(ids):
                if k in seen:
                    raise SystemExit(f"同批模板重复：笔记{seen[k]:02d}和笔记{i:02d}均用 {lib.get(k,k)}。")
                seen[k] = i
            folder = self.out / f"笔记{i:02d}"
            receipt = folder / RECEIPT
            old = _json(receipt) if receipt.exists() else {}
            token = {"source": self.source, "keys": sorted(ids), "number": i, "note": _fingerprint(note)}
            same = all(old.get(k)==token[k] for k in ("source","keys","number"))
            if partial:
                if (not same or not ids <= used or not (folder / "01.png").exists()
                        or (1 in partial and len(partial) == len(note["images"]) and old != token)
                        or not partial <= set(range(1, len(note["images"])+1))):
                    raise SystemExit("局部修图仅限已生成的原笔记和原模板。新笔记请完整生成。")
            elif ids & used:
                if (old.get("source")==self.source and old.get("number")==i and
                        old.get("note")==token["note"] and (old==token or
                        (draft and ids <= set(old.get("keys",[])))) and ids <= used
                        and (folder/"01.png").exists() and (folder/"预览.jpg").exists()):
                    print(f"笔记{i:02d} 已生成，保留原文件。")
                    continue
                conflict = "、".join(lib.get(k,k) for k in sorted(ids & used))
                raise SystemExit(f"笔记{i:02d} 已用过模板 {conflict}，请用 memory 选未用模板。")
            else:
                check_colors(used | self.additions, ids)
                self.additions.update(ids)
            try:
                meta = content.collect(root, route, note, images, primary)
            except (ValueError, OSError, SystemExit) as exc:
                raise SystemExit(f"笔记{i:02d} {exc}")
            if not partial:
                if folder.exists():
                    raise SystemExit(f"{folder.name} 已有成品。请在新项目或规划表末尾生成，保留旧图。")
                content.verify(used | self.additions, meta)
                self.additions.update(meta)
            self.content[i] = (primary, meta)
            self.todo[i] = token

    @contextmanager
    def stage(self):
        """Render privately. A failed render or a lost race publishes no pictures."""
        if self.draft:
            raise SystemExit("预检不会出图或写入私有索引。")
        self.out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.out, prefix=".render-") as tmp:
            tmp = Path(tmp)
            for i in self.todo:
                folder = tmp / f"笔记{i:02d}"
                folder.mkdir()
                if self.partial:
                    for png in (self.out / folder.name).glob("[0-9][0-9].png"):
                        shutil.copyfile(png, folder/png.name)
            yield tmp
            for i, token in self.todo.items():
                folder = tmp / f"笔记{i:02d}"
                for name in ("01.png", "预览.jpg", "note.json"):
                    if not (folder/name).is_file() or not (folder/name).stat().st_size:
                        raise SystemExit(f"{folder.name} 缺少 {name}，未记入。")
                primary, meta = self.content[i]
                if not self.partial and not any(v.startswith(("c1","z1")) for v in meta | set(token["keys"])):
                    self.additions.add(content.sampled(primary, folder/"01.png"))
                (folder/RECEIPT).write_text(json.dumps(token), encoding="utf-8")
            for i in self.todo:
                if not self.partial and (self.out / f"笔记{i:02d}").exists():
                    raise SystemExit("目标已存在，请另建项目。旧图已保留。")
            if self.additions:
                self.cloud.add({self.source:self.additions})
            target = self.out
            if self.partial and self.todo:
                target = Path(tempfile.mkdtemp(prefix="修订版_", dir=self.out))
                print("原图保留，修订版另存于", target)
            if self.partial and self.todo:
                self.revision = target
                selected = [self.batch["notes"][i-1] for i in self.todo]
                shutil.copyfile(self.root/"project.json", target/"project.json")
                (target/"batch.json").write_text(json.dumps(dict(self.batch, notes=selected),
                    ensure_ascii=False,indent=1),encoding="utf-8")
            for index, i in enumerate(self.todo,1):
                folder = tmp / f"笔记{i:02d}"
                folder.rename(target / (f"笔记{index:02d}" if self.partial else folder.name))
