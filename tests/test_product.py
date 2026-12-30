from session_helper import credentials, logged_in
import unittest
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pymupdf
from docx import Document
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

import launcher
from database import db
from services import backup, exports, operations as ops
from services.retrieval import save


class ProductTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(db,"ROOT",Path(self.enterContext(TemporaryDirectory()))))
        ops.init()
        self.pid=ops.project("东湖","水库","东岸","测试员","=1+1")
        self.project=db.query("SELECT * FROM projects")[0]
        self.task=ops.task(self.pid,"大坝巡查","测试员",date.today())
        self.asset=save("试验.txt","中文".encode(),"documents")
        self.file=db.ROOT/db.query("SELECT path FROM assets")[0]["path"]

    def test_backup(self):
        initial=backup.snapshot()
        ops.project("西湖","水库","西岸","测试员")
        other=backup.restore(initial)
        self.assertEqual(len(db.query("SELECT * FROM projects")),1)
        backup.restore(other)
        self.assertEqual(len(db.query("SELECT * FROM projects")),2)
        import shutil
        fresh=Path(self.enterContext(TemporaryDirectory()))
        shutil.copytree(backup.directory(),fresh/"backups")
        with patch.object(db,"ROOT",fresh):
            backup.restore(initial)
            self.assertEqual((fresh/"documents"/self.file.name).read_text("utf8"),"中文")
        (backup.directory()/initial/"library.sqlite3").write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            backup.restore(initial)
        self.assertEqual(db.query("SELECT name FROM projects")[0]["name"],"东湖")

    def test_exports(self):
        ops.visit(self.task,"测试员","测量记录"*800)
        data=ops.snapshot()
        with pymupdf.open(stream=exports.pdf(self.project,data),filetype="pdf") as doc:
            self.assertGreater(len(doc),1)
            self.assertIn("东湖",doc[0].get_text())
        word=Document(BytesIO(exports.word(self.project,data)))
        self.assertIn("东湖",word.tables[0].cell(0,0).text)
        book=load_workbook(BytesIO(exports.excel(self.project,data)))
        self.assertEqual(len(book.sheetnames),5)
        self.assertEqual(book["工程档案"]["E2"].data_type,"s")

    def test_pages(self):
        ui=logged_in(AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30))
        self.assertFalse(ui.exception)
        for page in ["projects","maintenance"]:
            ui.switch_page("pages/"+page+".py").run()
            self.assertFalse(ui.exception)
        ui.button[0].click().run()
        self.assertTrue(backup.available())
        ui.text_input[0].set_value(backup.available()[0][-8:]).run()
        next(b for b in ui.button if b.label=="恢复所选版本").click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(len(backup.available()),2)

    def test_launcher(self):
        with patch.object(launcher,"ready",return_value=True),patch("webbrowser.open") as open_page,patch("subprocess.Popen") as start:
            self.assertEqual(launcher.main(),0)
            start.assert_not_called()
            open_page.assert_called_once_with(launcher.URL)

