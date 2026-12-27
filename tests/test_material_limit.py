"""Offline checks only: no renderer, account, template registry write or cloud calls."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".skill/scripts"))
from material import build
from material.limits import check_images, resolved
import qa


def note(n):
    return {"标题": "小学数学练习册期末整理",
            "正文": "复习数学时，用这本练习册先练后测，查看错题并整理知识点。家里有空时也可以试着动手做小实验。",
            "标签": "".join("#练习%d" % i for i in range(10)),
            "images": [{"type": "page", "ref": f"D01:{i+1}"} for i in range(n)]}


def comments(n=6, doc="D01:1"):
    return {"type": "free", "category": "评语",
            "elements": [dict(kind="img", ref=doc, card=i+1, trim=False, fit="contain",
                              crop=[0, i/n, 1, (i+1)/n]) for i in range(n)]}


class MaterialLimits(unittest.TestCase):
    def test_count_is_shared_by_renderer_and_qa(self):
        with TemporaryDirectory() as d:
            for size in [0, 1, 2, 5, 6, 12, 18]:
                item = note(size)
                old = deepcopy(item)
                blocked = size == 0 or size > 5
                self.assertEqual(bool(build.check_note(1, item, {})), blocked)
                report = qa.Report()
                qa.qa_material(Path(d), {"notes": [item]}, report)
                self.assertEqual(any("S04" in e for e in report.block), blocked)
                self.assertEqual(item, old)

    def test_bad_legacy_minimum_never_forces_more_pictures(self):
        for minimum in (0, 4, 12, "5"):
            self.assertTrue(check_images(dict(note(3), min_images=minimum)))
        self.assertFalse(check_images(dict(note(3), min_images=3)))

    def test_expanded_template_matches_render(self):
        data = dict(type="free", template="标题截图大字",
                    vars=dict(shot="shots/s.png", shot_h=730, title="单元学习", big="练习"))
        loaded = resolved(data)
        self.assertEqual(loaded["elements"][1]["src"], "shots/s.png")
        self.assertEqual(loaded["elements"][1]["h"], 730)
        self.assertEqual(loaded, build.load_template(data))
        self.assertNotIn("elements", data)

    def test_cover_visibility(self):
        cover = dict(kind="img", ref="D01:1", x=90, y=60, w=300, h=420,
                     rot=5, fit="contain", trim=False)
        def check(**changes):
            return check_images({"images": [dict(type="free", cover_ref="D01:1",
                                                 elements=[dict(cover, **changes)])]})
        self.assertFalse(check())
        for change in ({"x": 0}, {"fit": "cover"}, {"ref": "D01:2"}, {"trim": True},
                       {"crop": [0, 0.3, 1, 1]}, {"cut": [[0, 0.4]]}, {"opacity": 0}):
            self.assertTrue(check(**change))

    def test_cards_share_page_but_not_card_or_clip(self):
        self.assertFalse(check_images({"images": [comments(), comments(8, "D01:2")]}))
        for invalid in (1, 5, 7, 9):
            self.assertTrue(check_images({"images": [comments(invalid)]}))
        for key in ("card", "crop"):
            image = comments()
            image["elements"][0][key] = image["elements"][1][key]
            self.assertTrue(check_images({"images": [image]}))
        self.assertTrue(check_images({"images": [comments(), comments(8, "D02:2")]}))
        image = comments()
        image["elements"][-1]["ref"] = "D02:1"
        self.assertTrue(check_images({"images": [image]}))
        self.assertTrue(check_images({"images": [comments(), comments()]}))

    def test_card_page_cannot_be_used_as_a_second_book_cover(self):
        image = comments()
        image["elements"].append({"kind": "img", "ref": "D02:1"})
        self.assertTrue(check_images({"images": [image]}))

    def test_windows_d_drive_is_not_a_pdf_reference(self):
        path = Path("D:/samples/cover.png")
        expected = path if path.is_absolute() else Path("project") / path
        self.assertEqual(build.page_png(Path("project"), path.as_posix(), {"docs": []}), expected)

    def test_scene_ppt_cap_is_a_maximum(self):
        with TemporaryDirectory() as d:
            folder = Path(d) / "笔记01"
            folder.mkdir()
            for count in (3, 18, 19):
                for k in range(count):
                    (folder / f"{k+1:02d}.png").touch()
                report = qa.Report()
                qa.qa_ppt(Path(d), {"notes": [{"display": "scene"}]}, report)
                self.assertFalse(any("P25" in e for e in report.warn))
                self.assertEqual(any("G06" in e for e in report.block), count > 18)

    def test_example_fits(self):
        path = ROOT / ".skill/references/material/batch-example.json"
        batch = json.loads(path.read_text(encoding="utf-8"))
        for i, item in enumerate(batch["notes"], 1):
            self.assertEqual(build.check_note(i, item, {}), [])
