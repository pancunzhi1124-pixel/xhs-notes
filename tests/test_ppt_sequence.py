"""Offline only. All originals are created inside a temporary directory."""
from copy import deepcopy
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SKILL = Path(__file__).resolve().parents[1] / ".skill"
sys.path[:0] = [str(SKILL / "scripts"), str(SKILL / ".deps")]
from PIL import Image, ImageChops, ImageDraw
from ppt import build_batch, compose
from ppt.sequence import page_numbers, plan_images, plan_documents


def pp(images):
    return [n for im in images for n in page_numbers(im)]


class Planning(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for name, count in [("讲稿", 12), ("测试", 3), ("教案", 1)]:
            d = self.root / "materials" / name
            d.mkdir(parents=True)
            for i in range(1, count + 1):
                page = Image.new("RGB", (96, 144), (i*10, 50, 160))
                ImageDraw.Draw(page).rectangle((0, 0, 95, 143), width=4, outline="lime")
                page.save(d / f"p-{i}.png")
        self.batch = {"materials": {"讲稿": "materials/讲稿"}}
        self.note = {"cover": {"layout": "pair", "pages": [1, 2]}, "display": "pair"}

    def test_word_reserved_first_in_both_preflight_and_output(self):
        batch = deepcopy(self.batch)
        note = deepcopy(self.note)
        images = plan_images(self.root, batch, note, 90)
        self.assertEqual(len(images), 18)
        self.assertEqual([im["layout"] for im in images], ["pair"]*16 + ["doc", "doc"])
        self.assertEqual([im["doc_pages"] for im in images[-2:]], [[1], [2]])
        self.assertEqual([im["doc_style"] for im in images[-2:]], ["frame", "rail"])
        self.assertEqual(pp(images), sorted(set(pp(images))))
        self.assertEqual(pp(images)[-1], 90)
        self.assertEqual((batch, note), (self.batch, self.note))
        with patch.dict(build_batch.BATCH, dict(batch, _project_root=self.root), clear=True):
            self.assertEqual(images, build_batch.expand(note, 90))

    def test_first_last_cover_then_short_tail(self):
        self.note["cover"]["pages"] = [1, 10]
        self.note["display_pages"] = list(range(1, 12))
        images = plan_images(self.root, self.batch, self.note, 11)
        self.assertEqual(pp(images[1:]), list(range(2, 10)) + [11])
        self.assertEqual(images[-3]["pages"], [11])
        self.assertEqual(len(images), 8)
        select = dict(self.note, display_pages=[2, 4, 7])
        self.assertEqual(pp(plan_images(self.root, {}, select, 90)), [1, 10, 2, 4, 7])

    def test_render_batch_uses_validated_plan_without_remote(self):
        slides = self.root / "slides"
        slides.mkdir()
        for i in range(5):
            Image.new("RGB", (160, 90), (42, 72, i*20)).save(slides / f"{i+1}.png")
        project = {"route":"ppt", "main":str(slides), "sources":[str(slides)]}
        (self.root / "project.json").write_text(json.dumps(project), encoding="utf-8")
        item = dict(self.note, title="语文复习课件里的课堂提问与练习安排示例",
                    body="\n\n".join(["这是本地的教学样张，课堂练习只使用合成素材。"] * 3),
                    tags=[f"示例{i}" for i in range(10)],
                    word_plan={"讲稿":[{"pages":[1,3], "doc_style":"stacked"}]})
        batch = dict(self.batch, notes=[item])
        path = self.root / "batch.json"
        path.write_text(json.dumps(batch), encoding="utf-8")
        mock_index = Mock()
        mock_index.read.return_value = {}
        with patch("template_memory.Cloud", return_value=mock_index), \
                patch.object(sys, "argv", ["build_batch.py", str(path)]), \
                patch.dict(build_batch.BATCH, {}, clear=True), redirect_stdout(io.StringIO()):
            build_batch.main()
        mock_index.add.assert_called_once()
        folder = self.root / "笔记01"
        self.assertEqual(len(list(folder.glob("*.png"))), 4)
        self.assertTrue((folder / "预览.jpg").is_file())
        with Image.open(folder / "04.png") as last:
            self.assertEqual(last.getpixel((600,410)), (10,50,160))
            self.assertEqual(last.getpixel((600,1250)), (30,50,160))

    def test_strip_uses_disjoint_thumbnails_and_no_wrap(self):
        note = dict(cover=dict(layout="strip", pages=[1, 2, 3]), display="strip")
        for count in (3, 4, 14, 23, 27, 62):
            images = plan_images(self.root, {}, note, count)
            self.assertEqual(pp(images), list(range(1, count + 1)))
            for im in images:
                with patch.object(compose, "paste_card") as paste:
                    compose.render(im, {"style": {"texture": "plain"}}, list(range(1, count+1)), 16/9)
                self.assertEqual([call.args[1] for call in paste.call_args_list], page_numbers(im))

    def test_manual_template_and_inline_slots(self):
        note = {"images": [
            {"layout": "free", "template": "标题在上两图", "pages": [1, 5]},
            {"layout": "free", "elements": [{"type":"slide", "page":2, "box":[30, 60, 940]},
                                           {"type":"slide", "slot":1, "box":[30, 800, 940]}],
             "pages": [4]},
        ]}
        images = plan_images(self.root, self.batch, note, 52)
        self.assertEqual(len(images), 4)
        self.assertEqual(pp(images), [1, 5, 2, 4])
        self.assertEqual(page_numbers(images[-1]), [])
        note["images"][1]["pages"] = [5]
        with self.assertRaisesRegex(ValueError, "重复"):
            plan_images(self.root, self.batch, note, 52)

    def test_default_counts_per_document_and_explicit_choice(self):
        batch = {"materials": {k: "materials/"+k for k in ("讲稿","教案","测试")}}
        docs = plan_documents(self.root, batch, self.note)
        self.assertEqual([d["material"] for d in docs], ["讲稿","讲稿","教案","测试","测试"])
        self.assertEqual(len(set(d["doc_style"] for d in docs)), 4)
        choices = {"讲稿": [{"pages":[2,10], "doc_style":"side_by_side"}, 12],
                   "测试": [{"pages":[1,3], "doc_style":"stacked"}], "教案":[]}
        note = dict(self.note, word_plan=choices)
        images = plan_images(self.root, batch, note, 100)
        self.assertEqual(len(images), 18)
        self.assertEqual([im["doc_pages"] for im in images[-3:]], [[2,10],[12],[1,3]])
        self.assertEqual([Path(p).name for p in images[-3]["files"]], ["p-2.png","p-10.png"])
        self.assertTrue(all(Path(p).is_absolute() for d in images[-3:] for p in d["files"]))
        explicit = {"images":[{"layout":"doc", "file":"materials/讲稿/p-5.png"}, self.note["cover"]]}
        images = plan_images(self.root, self.batch, explicit, 5)
        self.assertEqual([im["layout"] for im in images], ["pair","doc"])
        self.assertEqual(images[-1]["doc_pages"], [5])

    def test_word_styles_no_crop_or_artwork(self):
        # Green original edges must be visible continuously, including all four corners.
        for variant in ("frame","rail","corners","bands","side_by_side","stacked"):
            with self.subTest(variant=variant):
                nums = [1, 2] if variant in ("side_by_side", "stacked") else [1]
                plan = {"讲稿":[{"pages":nums, "doc_style":variant}]}
                cover = dict(self.note["cover"], style={"palette":"薄荷绿", "texture":"plain",
                                                        "art_bg":"art/absent.png"})
                im = plan_images(self.root, self.batch, dict(cover=cover, word_plan=plan), 7)[-1]
                rendered = compose.render(im, {"style":{"art_bg":"art/absent.png"}}, [], 16/9)
                self.assertEqual(rendered.getpixel((0,0)), (243,249,245))
                green = rendered.getchannel("G").point(lambda n: 255 if n == 255 else 0)
                mask = ImageChops.multiply(green, rendered.getchannel("R").point(lambda n: 255 if n == 0 else 0))
                w, h = rendered.size
                boxes = [(0,0,w,h)]
                if variant == "side_by_side":
                    boxes = [(0,0,w//2,h),(w//2,0,w,h)]
                if variant == "stacked":
                    boxes = [(0,0,w,h//2),(0,h//2,w,h)]
                for box in boxes:
                    cell = mask.crop(box)
                    x, y, r, b = cell.getbbox()
                    self.assertAlmostEqual((r-x)/(b-y), 2/3, places=2)
                    for px in (x+1, r-2):
                        for py in (y+1, b-2):
                            self.assertEqual(cell.getpixel((px,py)), 255)

    def test_single_cover_and_sample_modes(self):
        for mode in ("scene", "pair", "trio", "strip"):
            for count in (1, 5, 17, 38, 333):
                note = dict(cover=dict(layout="sandwich", pages=[1]), display=mode, scenes=["a","b"])
                images = plan_images(self.root, self.batch, note, count)
                self.assertLessEqual(len(images), 18)
                self.assertEqual(pp(images), sorted(set(pp(images))))
                self.assertEqual(pp(images)[-1], count)
                self.assertTrue(all(im["layout"] == "doc" for im in images[-2:]))

    def test_invalid_pages_and_impossible_budget(self):
        for bad in [[1,1], [0], [13], [{"pages":[1,2],"doc_style":"rail"}],
                    [{"pages":[3],"doc_style":"stacked"}]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plan_documents(self.root, self.batch, {"word_plan":{"讲稿":bad}})
        for note in [dict(self.note, display_pages=[8,3]),
                     {"cover":{"layout":"strip", "pages":[1,2], "thumbs":[2,3]}},
                     {"images":[{"layout":"pair", "pages":[i]} for i in range(1,18)]}]:
            with self.subTest(note=note), self.assertRaises(ValueError):
                plan_images(self.root, self.batch, note, 20)


if __name__ == "__main__":
    unittest.main()
