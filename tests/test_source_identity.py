"""Synthetic fixtures only. Run with python -B -I tests/test_source_identity.py."""
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

SKILL = Path(__file__).resolve().parents[1] / ".skill"
sys.path[:0] = [str(SKILL / "scripts"), str(SKILL / ".deps")]
from PIL import Image, PngImagePlugin
from source_identity import identify, identify_file


def image(color, author=""):
    out = io.BytesIO()
    props = PngImagePlugin.PngInfo()
    props.add_text("Author", author)
    Image.new("RGB", (16, 16), color).save(out, "PNG", pnginfo=props)
    return out.getvalue()


def package(path, entries, repack=False):
    with ZipFile(path, "w", ZIP_DEFLATED if repack else ZIP_STORED) as z:
        for key in reversed(entries) if repack else entries:
            z.writestr(key, entries[key])
    return path


class SourceIdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_same_deck_repacked_and_renamed_with_other_companions(self):
        entries = {"docProps/core.xml": "<author>A</author>",
                   "ppt/slides/slide1.xml": '<p xmlns="urn:1"><t>你好</t></p>'}
        a = package(self.folder / "一.pptx", entries)
        first = identify("ppt", [a])
        self.assertRegex(first, "^[a-f0-9]{32}$")
        other = self.folder / "别的文件夹"
        other.mkdir()
        entries.update({"docProps/core.xml": "<author>B</author>",
                        "ppt/slides/slide1.xml": '<p id="77"><t>你</t><t>好</t></p>'})
        deck = package(other / "重命名.PPTX", entries, repack=True)
        package(other / "教案.docx", {"word/document.xml": "<p><t>新</t></p>"})
        (other / "~$副本.pptx").write_bytes(b"")
        self.assertEqual(first, identify("ppt", [other]))
        self.assertEqual(first, identify("ppt", [self.folder], main=str(deck)))
        entries["ppt/slides/slide1.xml"] = "<p><t>别的正文</t></p>"
        self.assertNotEqual(first, identify_file(package(deck, entries)))
        with self.assertRaises(ValueError):
            identify("ppt", [self.folder])

    def test_picture_only_decks_and_media_renumbering(self):
        def deck(color, number):
            entries = {
                "ppt/slides/slide1.xml": f'<blip embed="r{number}"/>',
                "ppt/slides/_rels/slide1.xml.rels":
                    f'<R><Rel Id="r{number}" Target="../media/im{number}.png"/></R>',
                f"ppt/media/im{number}.png": image(color, str(number)),
            }
            return identify_file(package(self.folder / "图片.pptx", entries))
        self.assertEqual(deck("blue", 1), deck("blue", 19))
        self.assertNotEqual(deck("blue", 1), deck("red", 1))

    def test_export_folder_excludes_companions(self):
        one = self.folder / "1.png"
        one.write_bytes(image("green"))
        (self.folder / "讲稿.pdf").write_bytes(b"unrelated")
        (self.folder / "素材").mkdir()
        (self.folder / "素材" / "9.png").write_bytes(image("yellow"))
        self.assertEqual(identify_file(one), identify("ppt", [], main=self.folder))

    def test_material_collection(self):
        a, b = self.folder / "学案.docx", self.folder / "打印.png"
        package(a, {"word/document.xml": "<p><t>讲义</t></p>"})
        b.write_bytes(image("red"))
        sample = identify("material", [a, b])
        (self.folder / "副本.png").write_bytes(image("red", "someone else"))
        for ignored in [".DS_Store", "~$abc.docx", ".log.pdf", "log.txt"]:
            (self.folder / ignored).write_bytes(b"")
        sub = self.folder / "下册"
        sub.mkdir()
        c = sub / "备课.docx"
        a.rename(c)
        package(c, {"word/document.xml": "<p><t>讲义</t></p>", "docProps/app.xml": "<X/>"}, True)
        self.assertEqual(sample, identify("material", [b, c]))
        self.assertEqual(sample, identify("material", [self.folder]))
        package(c, {"word/document.xml": "<p><t>互动</t></p>"})
        self.assertNotEqual(sample, identify("material", [self.folder]))

    def test_pdf_metadata(self):
        def make(color, author):
            path = self.folder / "课件.pdf"
            Image.new("RGB", (120, 80), color).save(path, "PDF", author=author)
            return identify_file(path)
        self.assertEqual(make("red", "A"), make("red", "B"))
        self.assertNotEqual(make("red", "A"), make("blue", "A"))

    def test_missing_empty_corrupt_rejected(self):
        with self.assertRaises(ValueError):
            identify("material", [self.folder])
        path = self.folder / "bad.pptx"
        for content in (b"", b"NOT A DECK"):
            path.write_bytes(content)
            with self.assertRaises(ValueError):
                identify("ppt", [path])
        for xml in ("<p><t> </t></p>", "<p>", "<!DOCTYPE slide><p><t>x</t></p>"):
            package(path, {"ppt/slides/slide1.xml": xml})
            with self.assertRaises(ValueError):
                identify_file(path)


if __name__ == "__main__":
    unittest.main()
