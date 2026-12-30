from session_helper import credentials, logged_in
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from streamlit.testing.v1 import AppTest

from backend.main import app
from database import db
from services import image_ai, inspection
from services.retrieval import save, search


def png(color):
    out = BytesIO()
    Image.new("RGB", (80, 60), color).save(out, format="PNG")
    return out.getvalue()


class InspectionTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db, "ROOT", Path(tmp)))
        self.enterContext(patch.object(image_ai, "settings", return_value=("", "", "")))
        self.raw = png("black")
        self.asset = save("坝面.png", self.raw, "uploads", project="东湖")
        save("相同照片.png", self.raw, "images")
        save("远.png", png("white"), "images")
        save("近.png", png("#101010"), "images")

    def test_local(self):
        with patch("httpx.post") as post, TestClient(app) as client:
            client.auth=credentials()
            result = client.get(f"/uploads/{self.asset}/analysis").json()
            self.assertEqual([c["name"] for c in result["cases"]], ["近.png","远.png"])
            self.assertIn("偏暗", result["quality"]["提示"])
            self.assertEqual(client.get("/uploads/999/analysis").status_code, 404)
            with self.assertRaises(ValueError):
                image_ai.analyze(image_ai.prepare(self.raw)[1])
            post.assert_not_called()
        with self.assertRaises(ValueError):
            image_ai.prepare(b"invalid")

    def test_response_validation(self):
        _, img = image_ai.prepare(self.raw)
        with patch.object(image_ai, "settings", return_value=("https://example.invalid/v1","test","")), patch("httpx.post") as post:
            message = {"content":"{}"}
            post.return_value.json.return_value = {"choices":[{"message":message}]}
            with self.assertRaises(ValueError):
                image_ai.analyze(img)
            import json
            message["content"] = json.dumps(dict.fromkeys(image_ai.LABELS, "测试字段"))
            self.assertEqual(image_ai.analyze(img)["model"], "test")

    def test_report(self):
        img, data = inspection.inspect(self.asset)
        with self.assertRaises(ValueError):
            inspection.review(data, None, "", "未分类", "未评估", "")
        for label in ("渗漏","无法判断"):
            inspection.review(data, None, "测试", label, "未评估", "<script>test</script>")
        latest, old = inspection.records(self.asset)
        self.assertEqual(old["category"], "渗漏")
        self.assertEqual(search(kind="uploads")[0]["category"], "无法判断")
        text = inspection.report(latest, img).decode()
        self.assertIn("未采用 AI", text)
        self.assertIn("data:image/jpeg;base64,", text)
        self.assertNotIn("<script>", text)

    def test_review_ui(self):
        ui = logged_in(AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"), default_timeout=30))
        ui.switch_page("pages/detection.py").run()
        self.assertFalse(ui.exception)
        ui.text_input[0].set_value("复核测试")
        ui.text_area[0].set_value("待补拍")
        next(b for b in ui.button if b.label.startswith("保存复核")).click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(inspection.records(self.asset)[0]["opinion"], "待补拍")
        self.assertTrue(ui.get("download_button"))

    def test_upload_ui(self):
        ui = logged_in(AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"), default_timeout=30))
        ui.switch_page("pages/detection.py").run()
        ui.file_uploader[0].upload("新图.png", png("blue"), "image/png").run()
        self.assertFalse(ui.exception)
        next(b for b in ui.button if b.label.startswith("保存并")).click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(ui.selectbox(key="selected_inspection").value, search(kind="uploads")[0]["id"])
        self.assertEqual(len(search(kind="uploads")), 2)
