"""Offline PPT composition checks, using only synthetic images in a temporary project."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / ".skill"
sys.path[:0] = [str(SKILL / "scripts" / "ppt"), str(SKILL / ".deps")]
from PIL import Image, ImageChops
import compose


class GeneratedArtTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name).resolve() / "项目"
        self.art = self.project / "art"
        self.art.mkdir(parents=True)
        self.slide = self.project / "slides" / "1.png"
        self.slide.parent.mkdir()
        Image.new("RGB", (32, 16), "lime").save(self.slide)
        bg = Image.new("RGB", (48, 16), "yellow")
        bg.paste("blue", (12, 0, 36, 16))
        bg.save(self.art / "底.png")
        mark = Image.new("RGBA", (20, 10), (255, 0, 0, 128))
        mark.paste((0, 0, 0, 0), (0, 0, 5, 10))
        mark.save(self.art / "mark.png")
        self.style = {"art_bg": "art/底.png", "decorations": [
            {"src": "art/mark.png", "box": [0, 0, 200, 200]}]}

    def draw(self, image, style=None):
        batch = {"_project_root": self.project, "style": self.style if style is None else style}
        return compose.render(image, batch, [str(self.slide)], 2)

    def test_cover_contain_alpha_and_foreground(self):
        image = self.draw({"layout": "free", "style": {"radius": 0, "shadow": False},
                           "elements": [{"type": "slide", "page": 1, "box": [150, 100, 100]},
                                        {"type": "text", "xy": [114, 120], "text": "X",
                                         "size": 32, "color": "#ffffff"}]})
        self.assertEqual(image.mode, "RGB")
        self.assertEqual(image.size, (1242, 1660))
        for point in [(0, 0), (1241, 1659), (100, 25), (100, 175), (20, 75)]:
            self.assertEqual(image.getpixel(point), (0, 0, 255))
        self.assertEqual(image.getpixel((100, 75)), (128, 0, 127))
        self.assertEqual(image.getpixel((155, 105)), (0, 255, 0))
        self.assertEqual(image.getpixel((249, 149)), (0, 255, 0))
        self.assertEqual(image.getpixel((199, 150)), (0, 0, 255))
        self.assertGreater(image.crop((90, 90, 140, 145)).getchannel("G").getextrema()[1], 100)

    def test_local_paths_only(self):
        self.assertEqual(compose.art_path(self.project, "art/底.png"), self.art / "底.png")
        for bad in ("https://example.invalid/p.png", "file:///foo.png", "//server/share/a.png",
                    "slides/1.png", "art/../slides/1.png", "art\\..\\slides\\1.png",
                    "art/none.png", "art/C:/x.png", str(self.art / "底.png"), None):
            with self.subTest(src=bad), self.assertRaises(ValueError):
                compose.art_path(self.project, bad)

    def test_no_links(self):
        try:
            (self.art / "escape.png").symlink_to(self.slide)
        except OSError:
            # Windows often denies link creation to non-administrators.
            with patch.object(Path, "is_symlink", return_value=True), self.assertRaises(ValueError):
                compose.art_path(self.project, "art/mark.png")
            return
        with self.assertRaises(ValueError):
            compose.art_path(self.project, "art/escape.png")

    def test_invalid_decorations(self):
        for opacity in (0, 255):
            Image.new("RGBA", (16, 16), (0, 0, 0, opacity)).save(self.art / f"{opacity}.png")
        for src, box in [("底", [0, 0, 1, 1]), ("0", [0, 0, 1, 1]), ("255", [0, 0, 1, 1]),
                         ("mark", [0, 0, 1]), ("mark", [1241, 1659, 2, 2]), ("mark", [0, 0, 0, 4])]:
            style = {"texture": "plain", "decorations": [{"src": f"art/{src}.png", "box": box}]}
            with self.subTest(src=src, box=box), self.assertRaises(ValueError):
                self.draw({"layout": "pair", "pages": [1]}, style)

    def test_doc_scene_and_per_image_overrides(self):
        for spec in [{"layout": "doc", "file": str(self.slide)},
                     {"layout": "scene", "scene": str(self.slide), "pages": [1],
                      "quad": [[6, 3], [26, 3], [26, 13], [6, 13]]}]:
            self.assertIsNone(ImageChops.difference(self.draw(spec), self.draw(spec, {})).getbbox())
        override = {"layout": "pair", "pages": [1],
                    "style": {"art_bg": None, "decorations": [], "texture": "plain", "bg": "#ffffff"}}
        self.assertEqual(self.draw(override).getpixel((100, 75)), (255, 255, 255))
        self.assertEqual(self.draw({"layout": "pair", "pages": [1]}).getpixel((100, 75)), (128, 0, 127))

    def test_standalone_cli_resolves_art_against_spec(self):
        spec = self.project / "spec.json"
        spec.write_text(json.dumps({"slides_dir": str(self.slide.parent), "_project_root": "ignored",
                                    "out_dir": str(self.project / "out"), "style": self.style,
                                    "images": [{"layout": "pair", "pages": [1]}]}), encoding="utf-8")
        subprocess.run([sys.executable, "-B", "-I", compose.__file__, str(spec)],
                       cwd=self.project.parent, capture_output=True, check=True, timeout=30)
        with Image.open(self.project / "out" / "01.png") as image:
            self.assertEqual(image.getpixel((100, 75)), (128, 0, 127))

    def test_measurement_matches_actual_slots(self):
        examples = [
            {"layout": "hero", "title": "Title\nMore", "sub": "Subtitle", "pages": [1, 2, 3, 4, 5]},
            {"layout": "free", "template": "title-top-2", "title": "Demo", "pages": [1, 2]},
            {"layout": "strip", "pages": [1, 2, 3]},
        ]
        for image in examples:
            with self.subTest(layout=image["layout"]):
                style = {"texture": "plain", "shadow": False}
                with patch.object(compose, "paste_card", wraps=compose.paste_card) as paste:
                    compose.render(image, {"style": style}, [str(self.slide)] * 9, 2)
                expected = [tuple(round(n) for n in call.args[2]) for call in paste.call_args_list]
                self.assertTrue(expected)
                prior = compose.ST.copy()
                style = dict(style, art_bg="art/absent.png", palette="浅丁香")
                with patch.object(compose.Image, "open", side_effect=AssertionError("image read")):
                    boxes = compose.measure_slots(image, {"style": style}, [None] * 9, 2)
                self.assertEqual(boxes, expected)
                self.assertEqual(compose.ST, prior)

    def test_measurement_state_restored_after_error(self):
        prior = compose.ST.copy()
        for layout in ("doc", "scene"):
            self.assertEqual(compose.measure_slots({"layout": layout}, {}, [], 2), [])
        with self.assertRaises(IndexError):
            compose.measure_slots({"layout": "pair", "pages": [1, 2]}, {"style": self.style}, [None], 2)
        self.assertEqual(compose.ST, prior)
        self.assertEqual(self.draw({"layout": "pair", "pages": [1]}).getpixel((600, 800)), (0, 255, 0))

    def test_hero_custom_widths(self):
        image = {"layout": "hero", "pages": [1, 2, 3, 4, 5], "title": "Title"}
        slides = [None] * 5
        default = compose.measure_slots(image, {}, slides, 2)
        self.assertEqual([item[0] for item in default[:3]], [32, 32, 632])
        custom = dict(image, main_width=980, small_width=500)
        boxes = compose.measure_slots(custom, {}, slides, 2)
        self.assertEqual([x for x, _, _, _ in boxes], [131, 110, 632, 110, 632])
        self.assertEqual([b[2:] for b in boxes], [(980, 490)] + [(500, 250)] * 4)
        for first, following in [(boxes[0], boxes[1]), (boxes[1], boxes[3])]:
            self.assertEqual(first[1] + first[3] + 22, following[1])
        self.assertEqual(compose.measure_slots(image, {}, slides, 2), default)
        for key, value in [("main_width", True), ("main_width", 1179), ("main_width", -1),
                           ("small_width", 0), ("small_width", 579), ("small_width", 118.2)]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                compose.measure_slots({**image, key: value}, {}, slides, 2)
        with self.assertRaises(ValueError):  # Valid horizontally, too tall for the title and both rows.
            compose.measure_slots(custom, {}, slides, 1)


if __name__ == "__main__":
    unittest.main()
