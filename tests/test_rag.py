from session_helper import credentials, logged_in
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
import pymupdf
from streamlit.testing.v1 import AppTest

from database import db
from services import indexing, rag
from services.retrieval import save


class RagTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db, "ROOT", Path(tmp)))

    def test_pages_history(self):
        with pymupdf.open() as doc:
            doc.new_page()
            doc.new_page().insert_text((50, 60), "闸门巡查记录", fontname="china-s")
            save("记录.pdf", doc.tobytes(), "documents")
        with patch.object(indexing, "encode", side_effect=RuntimeError):
            result = rag.ask("a", "闸门")
            self.assertEqual(result["hits"][0]["page"], 2)
            self.assertIn("仅按关键词", result["warning"])
            self.assertTrue(rag.ask("a", "那它呢？")["hits"])
        self.assertEqual(len(rag.history("a")), 2)
        self.assertFalse(rag.history("b"))
        self.assertEqual(len(db.query("SELECT * FROM chunks")), 1)

    def test_generation(self):
        save("测试.txt", "水库巡检记录".encode(), "documents")
        with patch.object(rag, "config", return_value=("http://localhost:9999/v1","test","")), \
                patch.object(httpx, "post") as post:
            for ref in ("[1]", "[8]", ""):
                post.return_value.json.return_value = {"choices":[{"message":{"content":"测试"+ref}}]}
                result = rag.ask("x", "水库", True)
                self.assertEqual(bool(result["answer"]), ref == "[1]")
            post.side_effect = httpx.ConnectError("offline")
            self.assertFalse(rag.ask("x", "水库", True)["answer"])
            self.assertFalse(rag.ask("x", "zzzzzz", False)["answer"])

    def test_chat(self):
        save("测试.md", "大坝渗漏记录".encode(), "documents")
        ui = logged_in(AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"), default_timeout=60))
        ui.switch_page("pages/qa.py").run()
        ui.chat_input[0].set_value("渗漏").run()
        self.assertFalse(ui.exception)
        self.assertTrue(ui.expander)
        next(b for b in ui.button if b.label == "新对话").click().run()
        self.assertFalse(ui.exception)
        self.assertFalse(ui.expander)

    @unittest.skipUnless((indexing.MODEL/"model_quantized.onnx").exists(), "本地模型未安装")
    def test_semantic(self):
        save("记录.txt", "堤坝出现漏水现象。".encode(), "documents")
        save('其他.txt', '天气晴朗'.encode(), 'documents')
        hits, mode, warning = rag.retrieve('渗漏')
        self.assertIn("BGE", mode, warning)
        self.assertEqual([h["name"] for h in hits], ["记录.txt"])
        self.assertTrue(db.query("SELECT vector FROM chunks")[0]["vector"])

