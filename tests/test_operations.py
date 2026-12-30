from session_helper import credentials, logged_in
import unittest
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from streamlit.testing.v1 import AppTest
from database import db
from services import operations as ops
from services.ops_report import report
from services.retrieval import save


class OperationsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(db, "ROOT", Path(self.enterContext(TemporaryDirectory()))))
        ops.init()
        self.pid = ops.project("东湖", "水库", "东岸", "甲")
        self.yesterday = date.today()-timedelta(days=1)
        self.tid = ops.task(self.pid, "巡坝", "乙", self.yesterday)
        buf = BytesIO()
        Image.new("RGB", (12,12)).save(buf, "PNG")
        self.photo = save("现场.png", buf.getvalue(), "uploads")

    def register(self):
        vid = ops.visit(self.tid, "乙", "坝体巡查", self.photo)
        return ops.defect(vid, "坝顶", "裂缝", "一般", "丙", self.yesterday, "<script>x</script>")

    def test_project_isolation(self):
        self.register()
        with self.assertRaises(ValueError):
            ops.project("东湖", "泵站", "南岸", "乙")
        pid = ops.project("西湖","堤防","西岸","乙")
        other = ops.task(pid, "检查","乙",date.today())
        with self.assertRaises(ValueError):
            ops.visit(other,"甲","记录",self.photo)
        self.assertEqual(ops.snapshot(pid)[1:], ([],[],[]))
        self.assertEqual(ops.snapshot(pid)[0][0]["status"],"待巡检")

    def test_lifecycle(self):
        self.assertTrue(ops.snapshot(self.pid)[0][0]["late"])
        ops.visit(self.tid,"乙","第一段",finish=False)
        did = self.register()
        with self.assertRaises(ValueError):
            ops.visit(self.tid,"乙","重复提交")
        self.assertTrue(ops.snapshot(self.pid)[2][0]["late"])
        with self.assertRaises(ValueError):
            ops.advance(did,"验收通过","丁","跳过整改")
        for action in ("开始整改","提交验收","退回整改","提交验收","验收通过"):
            ops.advance(did,action,"丁","处理记录",self.photo)
        with self.assertRaises(ValueError):
            ops.advance(did,"验收通过","丁","重复验收")
        data = ops.snapshot(self.pid)
        self.assertFalse(data[2][0]["late"])
        self.assertEqual(len(data[3]),6)
        html = report(db.query("SELECT * FROM projects")[0],data).decode()
        self.assertIn("已闭环 1",html)
        self.assertIn("data:image/jpeg",html)
        self.assertNotIn("<script>",html)

    def test_pages(self):
        self.register()
        ops.task(self.pid, "巡视", "丙", date.today())
        ui = logged_in(AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30))
        ui.switch_page("pages/operations.py").run()
        self.assertFalse(ui.exception)
        for name in ["巡检任务","现场记录","病害台账","工程档案","整改验收"]:
            ui.radio[0].set_value(name).run()
            self.assertFalse(ui.exception,name)
        next(w for w in ui.text_input if w.label=="经办人").set_value("丙")
        ui.text_area[0].set_value("测试")
        next(b for b in ui.button if b.label=="提交处理记录").click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(ops.snapshot(self.pid)[2][0]["status"],"整改中")
