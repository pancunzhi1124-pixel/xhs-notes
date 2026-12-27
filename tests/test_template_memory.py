"""Exercise the installed command in two isolated workspaces against a local Git remote."""
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / ".skill"
sys.path[:0]=[str(ROOT/"scripts"), str(ROOT/".deps")]
from PIL import Image
from cloud_index import encode, Cloud
import template_layouts as layouts
from template_memory import Batch


def write_json(p, data):
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def slide(path, text):
    with ZipFile(path, "w") as z:
        z.writestr("ppt/slides/slide1.xml",f"<p><t>{text}</t></p>")
        z.writestr("docProps/core.xml", path.name)


def note(kind, n, title):
    return {"title":title.ljust(18,"好"), "body": "\n\n".join(["认真听讲，遇到问题举手提问。"*2]*3),
            "tags":[f"测试{i}" for i in range(10)],
            "cover":{"layout":kind,"pages":list(range(1,n+1)),"title":"语文课件"}}


class Memory(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.remote=self.base/"remote.git"
        self.remote.mkdir()
        def git(*args):
            subprocess.run(["git",*args],cwd=self.remote, check=True,capture_output=True)
        git("init","-b","main")
        (self.remote/"used.v1").write_bytes(encode({}))
        git("-c","core.autocrlf=false","add","used.v1")
        git("-c","user.name=example","-c","user.email=example@example.org","-c","commit.gpgsign=false","commit","-m","init")
        git("config","receive.denyCurrentBranch","updateInstead")
        self.cloud=Cloud(self.remote.as_uri())
        self.skill=self.base/".skill"
        shutil.copytree(ROOT/"scripts", self.skill/"scripts",ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT/"assets"/"layouts",self.skill/"assets"/"layouts")
        config=self.skill/"scripts"/"cloud_index.py"
        s=config.read_text(encoding="utf-8")
        self.assertIn('REMOTE = "https://',s)
        config.write_text(s[:s.index('REMOTE = ')]+'REMOTE = '+repr(self.remote.as_uri())+s[s.index('\nINDEX = '):], encoding="utf8")

    def project(self, name, filename="一.pptx", text="同一篇课文"):
        root=self.base/name
        (root/"slides").mkdir(parents=True)
        src=root/filename
        slide(src,text)
        write_json(root/"project.json", {"route":"ppt","main":str(src),"sources":[str(src)]})
        for i in range(1,7):
            Image.new("RGB",(320,180),(i*20,120,180)).save(root/"slides"/f"{i}.png")
        return root

    def command(self, root, *args, ok=True):
        env=dict(os.environ,HOME=str(root),USERPROFILE=str(root),XHS_NOTES_HOME=str(root),
                 GIT_ALLOW_PROTOCOL="file",GIT_TERMINAL_PROMPT="0")
        cp=subprocess.run([sys.executable,"-I","-B",str(self.skill/"scripts"/"run.py"),*map(str,args)],
            cwd=root, env=env, capture_output=True,encoding="utf8",timeout=90)
        self.assertEqual(cp.returncode==0,ok,cp.stdout+cp.stderr)
        return cp.stdout+cp.stderr

    def test_new_last_and_plan(self):
        root = self.base / "工作区"
        slides = root / "原图"
        slides.mkdir(parents=True)
        for i in range(4):
            Image.new("RGB",(320,180),(i*24,120,180)).save(slides/f"{i}.png")
        self.command(root,"new",slides,"--route","ppt")
        project = next((root/"输出项目").iterdir())
        self.command(root,"new","--last")
        self.assertEqual(len(list((root/"输出项目").iterdir())),2)
        self.assertIn("已用：无",self.command(root,"memory"))
        (project/"规划表.csv").write_text("首图布局,首图页码,标题\npair,1-2,一\npair,3-4,二\n",encoding="utf-8")
        self.assertIn("同批模板重复",self.command(root,"plan",project,ok=False))
        self.assertFalse((project/"batch.json").exists())
        (project/"规划表.csv").write_text("首图布局,首图页码,标题\npair,1-2,一\n",encoding="utf-8")
        self.command(root,"plan",project)
        self.assertEqual(self.cloud.read(),{})

    def test_real_batch(self):
        a=self.project("设备甲")
        notes=[note("hero",5,"第一种"), note("pair",2,"第二种")]
        notes[1]["style"]={"palette":"薄荷绿"}
        write_json(a/"batch.json",{"notes":notes})
        self.command(a,"build",a)
        records=next(iter(self.cloud.read().values()))
        self.assertEqual(sum(k.startswith("g") for k in records),2)
        self.assertEqual(sum(k.startswith("z1") for k in records),2)
        self.assertTrue((a/"笔记02"/"01.png").is_file())
        b=self.project("设备乙","另存.pptx")
        self.assertIn("上一下四",self.command(b,"memory",b).split("未用")[0])
        alias=note("hero",5,"同模板变色")
        alias["style"]={"palette":"藕荷粉"}
        alias["cover"].update(title="换标题")
        write_json(b/"batch.json",{"notes":[alias]})
        self.assertIn("已用过",self.command(b,"build",b,ok=False))
        self.assertFalse((b/"笔记01").exists())
        write_json(b/"batch.json",{"notes":[note("hero",3,"第三种")]})
        self.assertIn("配色",self.command(b,"build",b,ok=False))
        alias["cover"].update(main_width=980,small_width=500)
        write_json(b/"batch.json",{"notes":[alias]})
        self.command(b,"build",b)
        records=next(iter(self.cloud.read().values()))
        self.assertEqual(sum(k.startswith(("g","z1")) for k in records),6)
        self.assertEqual(sum(k.startswith("u1") for k in records),3)
        self.assertTrue(any(k.startswith("r1") for k in records))
        query=self.command(b,"memory",b)
        self.assertIn("980×",query)
        self.assertIn("#5E2A37",query)
        mtime=(a/"笔记01"/"01.png").stat().st_mtime_ns
        self.command(a,"build",a)
        self.assertEqual(mtime,(a/"笔记01"/"01.png").stat().st_mtime_ns)
        c=self.project("设备丙",text="内容不同")
        self.assertIn("已用：无",self.command(c,"memory",c))

    def test_design_preflight_and_render(self):
        a=self.project("预检")
        source={"layout":"hero","pages":[1,2,3,4,5],"title":"专属封面","main_width":980,"small_width":500}
        art={"art_bg":"art/board.png","illustration":"水彩","motif":"动物","font":"kai",
             "bg":"#f3f6fb","bg2":"#c0d7e9","text":"#183659","accent":"#fba042"}
        spec={**note("hero",5,"专属封面"),"cover":source,"style":art}
        def plan(root):
            with (root/"规划表.csv").open("w", encoding="utf8",newline="") as f:
                writer=csv.writer(f)
                writer.writerow(["高级"])
                writer.writerow([json.dumps(spec,ensure_ascii=False)])
        plan(a)
        self.assertIn("预检通过", self.command(a,"plan",a,"--check"))
        self.assertFalse((a/"batch.json").exists())
        self.assertEqual(self.cloud.read(),{})
        self.command(a,"plan",a,ok=False)
        self.assertEqual(self.cloud.read(),{})
        (a/"art").mkdir()
        Image.new("RGB",(264,352),(127,165,181)).save(a/"art"/"board.png")
        self.command(a,"plan",a)
        self.command(a,"build",a)
        self.assertIn("#7FA5B5",self.command(a,"memory",a))
        b=self.project("跨机预检","重命名.pptx")
        query=self.command(b,"memory",b)
        for word in ("动物","水彩","kai","980×","500×","#FBA042","#C0D7E9"):
            self.assertIn(word,query)
        art.update(art_bg="art/different.png",accent="#005030")
        source["title"]="换了文字"
        plan(b)
        self.assertIn("已用过",self.command(b,"plan",b,"--check",ok=False))
        source.update(main_width=880, small_width=520)
        art["accent"]="#fba043"
        plan(b)
        self.assertIn("配色",self.command(b,"plan",b,"--check",ok=False))
        art.update(bg="#7fa5b5",bg2="#7fa5b5")
        plan(b)
        self.assertIn("实际背景配色",self.command(b,"plan",b,"--check",ok=False))
        art.update(bg="#f7efdd",bg2="#ffcab9",text="#bb4115",accent="#005030")
        plan(b)
        self.assertIn("预检通过",self.command(b,"plan",b,"--check"))
        self.assertFalse((b/"art").exists())
        (b/"art").mkdir()
        Image.new("RGB",(300,400),(127,166,182)).save(b/"art"/"different.png")
        self.assertIn("背景配色",self.command(b,"plan",b,ok=False))
        records=next(iter(self.cloud.read().values()))
        self.assertEqual(sum(k.startswith(("g","z1","a1","y1")) for k in records),4)
        self.assertTrue(any(k.startswith("u1") for k in records))

    def test_same_batch_and_rollback(self):
        a=self.project("first")
        write_json(a/"batch.json",{"notes":[note("hero",5,"第1款"),note("hero",5,"第2款")]})
        self.assertIn("同批模板重复",self.command(a,"build",a,ok=False))
        broken=note("sandwich",2,"错误模板")
        del broken["cover"]["title"]
        write_json(a/"batch.json",{"notes":[note("pair",2,"会成功的一款"),broken]})
        self.command(a,"build",a,ok=False)
        self.assertEqual(self.cloud.read(),{})
        self.assertFalse((a/"笔记01").exists())

    def test_new_templates_and_aliases(self):
        a=self.project("测试")
        spec={"name":"示例","elements":[{"type":"slide","box":[10,320,480],"slot":1}]}
        template=self.skill/"assets"/"layouts"/"custom.json"
        self.assertNotIn("示例",self.command(a,"memory",a))
        write_json(template,spec)
        self.assertIn("示例",self.command(a,"memory",a))
        new=note("free",1,"新款")
        new["cover"]["template"]="custom"
        write_json(a/"batch.json",{"notes":[new]})
        self.command(a,"build",a)
        spec["name"]="改了名"
        spec["elements"][0]["radius"]=99
        write_json(template,spec)
        self.assertIn("改了名",self.command(a,"memory",a))
        fresh=self.project("新机")
        write_json(fresh/"batch.json",{"notes":[new]})
        self.assertIn("已用过",self.command(fresh,"build",fresh,ok=False))
        self.assertEqual(layouts.template("ppt",{"layout":"free","template":"标题在上两图"}),"p2")
        self.assertEqual(layouts.template("material",{"type":"collage","pages":list(range(6))}),"mc3x2")
        self.assertEqual(layouts.template("material",{"type":"poster","bg":"mint"}),
                         layouts.template("material",{"type":"poster","bg":"ivory"}))

    def test_selective(self):
        a=self.project("本批")
        b={"notes":[{"images":[{"type":"poster"}]},{"images":[{"type":"firstpage"}]}]}
        batch=Batch(a,"ppt",{"notes":[note("pair",3,"一")]},cloud=self.cloud)
        with self.assertRaises(RuntimeError):
            with batch.stage():
                raise RuntimeError("cancel")
        self.assertEqual(self.cloud.read(),{})
        write_json(a/"project.json",{"route":"material","sources":[str(a/"一.pptx")]})
        batch=Batch(a,"material",b,{2},cloud=self.cloud)
        self.assertEqual(batch.additions,{"mf"})
        with self.assertRaises(SystemExit):
            Batch(a,"material",b,{1},{1},cloud=self.cloud)


if __name__=="__main__":
    unittest.main()
