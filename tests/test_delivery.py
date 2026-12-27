"""Exercise file delivery entirely under temporary directories. Run with python -B -I."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".skill" / "scripts"))
import deliver


def write_json(file, data):
    file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class Delivery(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name).resolve()
        self.out = self.top / "输出"
        self.src = self.top / "教材"
        self.src.mkdir()

    def project(self, name, relative, n=1, *, out_root=".", order=None, roots=True):
        p = self.top / name
        p.mkdir()
        s = self.src / relative
        s.parent.mkdir(parents=True, exist_ok=True)
        s.write_bytes(b"local fixture")
        ppt = s.suffix == ".pptx"
        meta = {"route": "ppt" if ppt else "material", "sources": [str(s)]}
        if ppt:
            meta.update(main=str(s.with_suffix(".pdf")), identity_main=str(s))
        if roots:
            meta.update(source_roots=[str(self.src)])
        if order:
            meta.update(source_order=[str(self.src / rel) for rel in order])
        write_json(p / "project.json", meta)
        notes = []
        for i in range(1, n + 1):
            nd = p / out_root / f"笔记{i:02}"
            nd.mkdir(parents=True)
            spec = {"layout": "hero", "pages": [1, 2, 3, 4, 5]} if ppt else {"type": "poster"}
            notes.append({"images": [spec, spec]})
            for num in ("02", "01"):
                (nd / f"{num}.png").write_bytes(f"{name}-{i}-{num}".encode())
            for extra in ("预览.jpg", "00.png", "01-preview.png", "note.json", "文案.md",
                          "过程.png", "图源.zip", ".layout-receipt.json"):
                (nd / extra).write_bytes(b"never deliver")
        write_json(p / "batch.json", {"notes": notes, "out_root": out_root})
        return p

    def test_nested_original_folders_order_and_templates(self):
        math = self.project("数学", "三年级/第10课.pdf", 2)
        chinese = self.project("语文", "三年级/第2课.pptx", out_root="成品")
        science = self.project("科学", "五年级/实验.pdf")
        out, projects = deliver.main([str(math), str(chinese), str(science), "--root", str(self.out)])
        self.assertEqual(projects, [math, chinese, science])
        base = out / "01_教材"
        groups = [base / "01_三年级" / "01_第2课",
                  base / "01_三年级" / "02_第10课" / "01_大字报·方格",
                  base / "01_三年级" / "02_第10课" / "02_大字报·方格",
                  base / "02_五年级" / "01_实验"]
        self.assertEqual({p for p in out.rglob("*") if p.is_file()},
                         {folder / f"{n:02}.png" for folder in groups for n in (1, 2)})
        self.assertEqual((groups[2] / "02.png").read_bytes(), "数学-2-02".encode())
        self.assertEqual((groups[0] / "01.png").read_bytes(), "语文-1-01".encode())

    def test_command_line_explicit_order_subset_and_legacy_metadata(self):
        a = self.project("A", "小猫.pdf", 2, roots=False)
        b = self.project("B", "小狗.pdf", 3, roots=False)
        with patch.object(deliver, "default_root", return_value=self.out):
            out, _ = deliver.main([str(a), str(b), "--only", "2", "--source", str(self.src / "小狗.pdf"),
                                   "--source", str(self.src / "小猫.pdf")])
        self.assertEqual((out / "01_小狗" / "01.png").read_bytes(), b"B-2-01")
        self.assertEqual((out / "02_小猫" / "01.png").read_bytes(), b"A-2-01")
        self.assertEqual(len(list(out.rglob("*.*"))), 4)

    def test_per_project_subset_and_metadata_order(self):
        order = ["b.pdf", "a.pdf"]
        a = self.project("A", "a.pdf", 3, order=order)
        b = self.project("B", "b.pdf", 2, order=order)
        out = deliver.export([a, b, a], only={a: [3, 1], b: 2}, root=self.out)
        first = sorted(out.rglob("01.png"))
        self.assertEqual([f.read_bytes() for f in first], [b"B-2-01", b"A-1-01", b"A-3-01"])
        self.assertEqual(len(list(out.rglob("*.png"))), 6)

    def test_each_call_gets_an_exclusive_directory_even_concurrently(self):
        p = self.project("P", "课件.pptx")
        existing = self.out / "同名"
        existing.mkdir(parents=True)
        marker = existing / "请保留"
        marker.write_bytes(b"keep")
        with ThreadPoolExecutor(max_workers=4) as pool:
            outs = list(pool.map(lambda _: deliver.export([p], root=self.out, name="同名"), range(4)))
        self.assertEqual(len(set(outs)), 4)
        self.assertNotIn(existing, outs)
        for folder in outs:
            self.assertEqual(len(list(folder.rglob("*.png"))), 2)
        self.assertEqual(list(existing.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"keep")
        self.assertEqual(list(self.out.rglob("*.zip")), [])

    def test_multiple_projects_for_same_source_are_grouped(self):
        a = self.project("首次", "同源.pdf")
        b = self.project("追加", "同源.pdf")
        out = deliver.export([a, b], root=self.out)
        first = sorted(out.rglob("01.png"))
        self.assertEqual(len(first), 2)
        self.assertEqual(first[0].parent.parent, first[1].parent.parent)
        self.assertEqual([f.read_bytes() for f in first], ["首次-1-01".encode(), "追加-1-01".encode()])

    def test_missing_and_stale_files_do_not_leak(self):
        a = self.project("A", "a.pdf", 2)
        (a / "笔记02" / "02.png").unlink()
        (a / "笔记03").mkdir()
        (a / "笔记03" / "01.png").write_bytes(b"old")
        for only in (None, "2", "3", "0", "", "x"):
            with self.subTest(only=only), self.assertRaises(SystemExit):
                deliver.export([a], only=only, root=self.out)
        self.assertFalse(self.out.exists())
        single = deliver.export(a, only="1", root=self.out)
        self.assertEqual(len(list(single.rglob("*.png"))), 2)

    def test_reject_project_escape_and_neutralize_path_labels(self):
        p = self.project("P", "语文.pptx", 2)
        bad = {"template": "../../evil\\secret", "layout": "free"}
        batch = {"notes": [{"images": [bad, bad]}] * 2, "out_root": "../"}
        write_json(p / "batch.json", batch)
        with self.assertRaises(SystemExit):
            deliver.export(p, root=self.out)
        batch["out_root"] = "."
        write_json(p / "batch.json", batch)
        out = deliver.export(p, root=self.out, name="../../evil")
        self.assertEqual(out.parent, self.out)
        self.assertEqual(len(list(out.rglob("*.png"))), 4)
        self.assertFalse((self.top / "evil").exists())

    def test_refuse_linked_images(self):
        p = self.project("P", "语文.pptx")
        image = p / "笔记01" / "01.png"
        image.unlink()
        try:
            image.symlink_to(self.src / "语文.pptx")
        except OSError as exc:
            if not isinstance(exc, PermissionError) and getattr(exc, "winerror", None) != 1314:
                raise
            # Windows may not grant SeCreateSymbolicLinkPrivilege. Exercise
            # the same refusal path by substituting just the link predicate.
            image.write_bytes(b"link target")
            is_link = Path.is_symlink
            mock_link = patch.object(Path, "is_symlink", lambda p: p == image or is_link(p))
            mock_link.start()
            self.addCleanup(mock_link.stop)
        with self.assertRaises(SystemExit):
            deliver.export(p, root=self.out)
        self.assertFalse(self.out.exists())

    def test_keep_existing_prefixes_and_distinct_files_of_same_stem(self):
        a = self.project("A", "01 一年级/01_练习.pdf")
        b = self.project("B", "01 一年级/01_练习.pptx")
        root = deliver.export([a, b], root=self.out, sources=self.src)
        children = sorted((root / "01_教材" / "01 一年级").iterdir())
        self.assertEqual([x.name for x in children], ["01_练习", "02_01_练习"])
        self.assertEqual([(x / "01.png").read_bytes() for x in children], [b"A-1-01", b"B-1-01"])


if __name__ == "__main__":
    unittest.main()
