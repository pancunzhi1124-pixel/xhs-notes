"""Round-trip a synthetic workbook and isolate all formal-write tests from real repositories."""
import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

HERE=Path(__file__).resolve().parents[1]/".skill"
sys.path.insert(0,str(HERE/"scripts"))
from PIL import Image
import cloud_index
import content_memory as mem
import run
from template_memory import Batch
from ppt import sequence, preflight


def book():
    def slot(n,x,w):
        return dict(kind="img", ref=f"D01:{n}", x=x,y=130,w=w,h=round(w*1.4),trim=False,fit="contain")
    return dict(topic="复习计划·不外传",focus_page="D01:3",colors=["#1A385F","#FF7940"],
                images=[dict(type="free",cover_ref="D01:1",elements=[slot(1,35,520),slot(3,640,480)]),
                        dict(type="page",ref="D01:4")])


class Content(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.source=self.root/"A-private.png"
        Image.new("RGB",(10,8),"red").save(self.source)
        (self.root/"project.json").write_text(json.dumps(dict(route="material",sources=[str(self.source)])),encoding="utf8")
        self.cloud=Mock()
        self.cloud.read.return_value={}

    def info(self,n,k="shape"):
        return mem.collect(self.root,"material",n,n["images"],k)

    def test_privacy_roundtrip(self):
        n=book()
        n["images"][1]=dict(type="collage",pages=[f"D01:{i}" for i in range(5,260,2)])
        records={"1"*32:self.info(n)}
        encoded=cloud_index.encode(records)
        self.assertEqual(cloud_index.decode(encoded),records)
        self.assertNotIn("不外传".encode(),encoded)
        self.assertNotIn(self.source.name.encode(),encoded)
        report=io.StringIO()
        with contextlib.redirect_stdout(report):
            mem.describe(records["1"*32])
        for expected in ("原封面 D01:1","重点 D01:3","#1A385F","计划","259"):
            self.assertIn(expected,report.getvalue())

    def test_original_is_reusable_but_topic_palette_and_geometry_checked(self):
        first=book()
        second=book()
        im=second["images"][0]
        im["elements"][0]["x"]+=30
        self.assertEqual(mem.book_shape(im),mem.book_shape(first["images"][0]))
        im["elements"][0]["w"]-=90
        self.assertNotEqual(mem.book_shape(im),mem.book_shape(first["images"][0]))
        first_records=self.info(first)
        with self.assertRaisesRegex(SystemExit,"主题"):
            mem.verify(first_records,self.info(dict(second,colors=["#A13338"]),"new"))
        second["topic"]="应用题示范"
        with self.assertRaisesRegex(SystemExit,"配色"):
            mem.verify(first_records,self.info(second,"new"))
        second.update(colors=["#EEFFFF"],focus_page="D01:5")
        im["elements"][1]["ref"]="D01:5"
        mem.verify(first_records,self.info(second,"new"))

    def test_repeat_and_focus(self):
        n=book()
        n["images"][1]["ref"]="D1:03"
        with self.assertRaisesRegex(SystemExit,"重复"):
            self.info(n)
        n=book()
        n["focus_page"]="D01:1"
        with self.assertRaisesRegex(SystemExit,"主推页"):
            self.info(n)
        n=book()
        n["images"][1]=dict(type="product",bg=["D01:7","pages/D01/p-003.png"])
        with self.assertRaisesRegex(SystemExit,"重复"):
            self.info(n)

    def test_cards(self):
        cards=[dict(kind="img",ref="D01:4",card=i) for i in range(1,7)]
        n=dict(images=[dict(type="free",elements=cards)])
        self.assertTrue(any(v.endswith("k1-4_1-6") for v in self.info(n)))
        cards.append(dict(cards[0]))
        with self.assertRaisesRegex(SystemExit,"重复"):
            self.info(n)

    def test_output_and_preview(self):
        a=book()
        batch=dict(notes=[a])
        draft=Batch(self.root,"material",batch,cloud=self.cloud,draft=True)
        with self.assertRaises(SystemExit):
            with draft.stage():
                pass
        self.cloud.add.assert_not_called()
        b=Batch(self.root,"material",batch,cloud=self.cloud)
        with b.stage() as out:
            d=out/"笔记01"
            for name in ("01.png","02.png","预览.jpg"):
                Image.new("RGB",(12,16),"white").save(d/name)
            (d/"note.json").write_text("{}")
        self.cloud.add.assert_called_once()
        self.cloud.read.return_value=self.cloud.add.call_args.args[0]
        self.assertFalse(Batch(self.root,"material",batch,cloud=self.cloud).todo)
        with Batch(self.root,"material",batch,cloud=self.cloud,partial={2}).stage() as out:
            d=out/"笔记01"
            (d/"02.png").write_bytes(b"new")
            (d/"note.json").write_text("{}")
            (d/"预览.jpg").write_bytes(b"preview")
        self.assertNotEqual((self.root/"笔记01"/"02.png").read_bytes(),b"new")
        self.assertTrue(list(self.root.glob("修订版_*/笔记01/02.png")))
        self.cloud.add.assert_called_once()

    def test_multiple_word_files_and_different_sizes(self):
        for f in ("主.pptx","讲稿2.docx","讲稿10.docx","附表.docx","讲稿10.pdf"):
            (self.root/f).touch()
        main, files, _=run.ppt_sources([self.root])
        self.assertEqual(main.name,"主.pptx")
        self.assertEqual([f.name for f in files.values()],["讲稿2.docx","讲稿10.pdf","附表.docx"])
        for i,name in enumerate(files,1):
            folder=self.root/name
            folder.mkdir()
            for p in range(i*2):
                Image.new("RGB",(16,22),(i*28,p*30,121)).save(folder/f"{p+1}.png")
        batch=dict(materials={name:name for name in files})
        n=dict(cover=dict(layout="pair",pages=[1]),display="pair",
               word_plan={"01_讲稿":[1],"02_讲稿":[dict(pages=[2,4],doc_style="side_by_side")],
                          "03_配套":[dict(pages=[3,5],doc_style="stacked")]})
        batch["notes"]=[n]
        ims=sequence.plan_images(self.root,batch,n,80)
        self.assertEqual(len(ims),18)
        summary=preflight.report(self.root,batch,{1:ims})
        self.assertIn("第 16 张",summary)
        self.assertIn("第 2、4 页",summary)
        self.assertIn("共 6 页，选排 1 张",summary)
        self.assertIn("双页上下排列",summary)
        codes=mem.collect(self.root,"ppt",n,ims,"g1")
        self.assertEqual(sum(c.startswith("v1") for c in codes),5)
        self.assertTrue(any(v.endswith("w3_3_5") for v in codes))
        self.assertEqual(preflight.outline(ims)[-1],["03_配套",[3,5],"stacked"])


if __name__=="__main__":
    unittest.main()
