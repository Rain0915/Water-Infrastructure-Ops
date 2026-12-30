from session_helper import credentials, logged_in
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image
from streamlit.testing.v1 import AppTest

from backend.main import app
from database import db
from services.rag import excerpts
from services.retrieval import save, search


class BaseTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(db, "ROOT", Path(tmp.name)))
        buf = BytesIO()
        Image.new("RGB", (10, 10)).save(buf, "PNG")
        self.png = buf.getvalue()

    def test_text(self):
        save("巡检.txt", "坝体裂缝记录".encode(), "documents")
        self.assertEqual(excerpts("如何检查裂缝")[0][1], "巡检.txt")
        self.assertEqual(len(search("坝体")), 1)

    def test_pdf(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((50,50), "水库", fontname="china-s")
            save("水库.pdf", pdf.tobytes(), "documents")
        self.assertTrue(excerpts("水库"))

    def test_api(self):
        with TestClient(app) as client:
            client.auth=credentials()
            self.assertEqual(client.get("/health").status_code, 200)
            for data, status in [(b"invalid",422),(self.png,201)]:
                response = client.post("/uploads", files={"file":("坝.png",data,"image/png")})
                self.assertEqual(response.status_code, status)
            db.update_labels(response.json()["id"], "裂缝", "水平")
            self.assertEqual(len(client.get("/assets",params={"q":"水平"}).json()),1)

    def test_pages(self):
        save("坝.png", self.png, "images", "渗漏")
        ui = logged_in(AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30))
        self.assertFalse(ui.exception)
        for page in ["qa","detection","search","knowledge"]:
            ui.switch_page(f"pages/{page}.py").run()
            self.assertFalse(ui.exception, page)


    def test_catalog(self):
        from services.catalog import export_csv
        from services.retrieval import edit
        n = save("坝.png", self.png, "images", project="水库")
        with self.assertRaisesRegex(ValueError, "重复"):
            save("其他名.png", self.png, "images")
        save("坝.png", self.png, "uploads")
        edit(n, project="南湖", structure="水闸", location="闸墩", severity="一般", notes="=1+2")
        rows = search("闸墩", project="南湖", structure="水闸", severity="一般")
        self.assertEqual(len(rows), 1)
        self.assertIn("'=1+2", export_csv(rows).decode("utf-8-sig"))

    def test_legacy(self):
        import sqlite3
        (db.ROOT / "old.txt").write_bytes(b"old")
        conn = sqlite3.connect(db.ROOT / "library.sqlite3")
        conn.execute("CREATE TABLE assets(id INTEGER PRIMARY KEY, path TEXT, kind TEXT)")
        conn.execute("INSERT INTO assets VALUES (1,'old.txt','documents')")
        conn.commit()
        conn.close()
        with self.assertRaisesRegex(ValueError, "重复"):
            save("新名.txt", b"old", "documents")
        self.assertEqual(db.query("SELECT project FROM assets"), [{"project":""}])

    def test_editor(self):
        save("闸.png", self.png, "images")
        ui = logged_in(AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30))
        ui.switch_page("pages/search.py").run()
        ui.button[0].click().run()
        self.assertFalse(ui.exception)
        next(w for w in ui.text_input if w.label == "工程名称").set_value("东湖")
        next(w for w in ui.button if w.label == "保存修改").click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(len(search(project="东湖")), 1)
