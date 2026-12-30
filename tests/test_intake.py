from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image
from streamlit.testing.v1 import AppTest
from database import db
from services import intake,operations
from services.retrieval import search
from session_helper import logged_in


class IntakeTests(TestCase):
    def setUp(self):
        temp=self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db,"ROOT",Path(temp)))
        operations.init()
        self.pid=operations.project("南湖","水库","南岸","甲")
        buf=BytesIO()
        Image.new("RGB",(40,30),"green").save(buf,"PNG")
        self.raw=buf.getvalue()

    def test_preflight(self):
        files=[("裂缝.png",self.raw),("重复.png",self.raw),("坏图.jpg",b"x"),("记录.txt","原文".encode())]
        items=intake.prepare(files)
        self.assertEqual(items[0]["hints"],["裂缝"])
        self.assertTrue(items[1]["error"] and items[2]["error"])
        self.assertFalse(search())
        for i in [0,3]:
            intake.store(self.pid,items[i],files[i][1])
        self.assertEqual(len(search(project="南湖",structure="水库")),2)
        self.assertEqual(search(kind="images")[0]["category"],"未分类")
        self.assertTrue(intake.prepare(files)[0]["error"])

    def test_intake_ui(self):
        ui=logged_in(AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30))
        ui.switch_page("pages/intake.py").run()
        ui.file_uploader[0].upload("现场.png",self.raw,"image/png").upload("规范.txt",b"doc","text/plain").run()
        self.assertFalse(ui.exception)
        next(w for w in ui.selectbox if w.label=="人工分类").set_value("渗漏")
        next(w for w in ui.button if w.label=="确认导入勾选项").click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(len(search(project="南湖")),2)
        self.assertEqual(search(kind="images")[0]["category"],"渗漏")
