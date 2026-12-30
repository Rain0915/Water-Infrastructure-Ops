from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
from database import db
from services import access,model_center as mc
from session_helper import credentials


class ModelTest(TestCase):
    def setUp(self):
        self.enterContext(patch.object(db,"ROOT",Path(self.enterContext(TemporaryDirectory()))))
        name,password=credentials()
        access.save_user(name,"巡检员甲",access.FIELD,[],password,create=True)
        self.admin,self.staff=sorted(access.users(),key=lambda u:u["role"]!=access.ADMIN)

    def test_scope(self):
        with self.assertRaises(ValueError):
            mc.profile(self.staff,"RAG",True)
        with self.assertRaises(ValueError):
            mc.save(self.staff,"RAG",True,"DeepSeek",mc.PROVIDERS["DeepSeek"],"test",True,mc.PLATFORM)
        mc.save(self.staff,"RAG",False,"DeepSeek",mc.PROVIDERS["DeepSeek"],"test",True,mc.PERSONAL,2.,8.)
        p=mc.profile(self.staff,"RAG")
        self.assertAlmostEqual(mc.estimate(p,5000,1000),.018)
        self.assertFalse(mc.profile(self.admin,"RAG")["enabled"])
        self.assertFalse(mc.profile(self.staff,"VISION")["enabled"])
        self.assertIn("待填",mc.summary(self.staff,"RAG",{}))
        mc.save(self.staff,"RAG",False,"","","",True,mc.PLATFORM)
        self.assertIn("未开放",mc.summary(self.staff,"RAG",{}))

    def test_offline(self):
        with patch("socket.socket.connect",side_effect=AssertionError("network")),patch("httpx.post") as post:
            for task in mc.TASKS:
                self.assertEqual(mc.simulate(self.admin,task),"通过")
            post.assert_not_called()
        self.assertFalse(mc.events(self.staff))
        self.assertEqual(len(mc.events(self.admin)),2)
        for url in ["https://foo:bar@example.org","http://example.org","https://example.org?token=x"]:
            with self.assertRaises(ValueError):
                mc.check_url("OpenAI 格式兼容服务",url)

    def test_page(self):
        ui=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=25)
        ui.session_state.identity=dict(self.admin,last=time.time())
        ui.run().switch_page("pages/models.py").run()
        self.assertFalse(ui.exception)
        ui.toggle[0].set_value(True)
        next(b for b in ui.button if b.label=="保存配置").click().run()
        self.assertFalse(ui.exception)
        next(w for w in ui.text_input if "Key" in w.label).set_value("test-only-placeholder")
        next(b for b in ui.button if b.label=="仅在本次会话暂存").click().run()
        self.assertTrue(ui.session_state.model_keys)
        next(b for b in ui.button if b.label=="运行离线模拟检查").click().run()
        self.assertNotIn(b"test-only-placeholder",(db.ROOT/"accounts.sqlite3").read_bytes())
        next(b for b in ui.button if b.label=="清除个人密钥").click().run()
        self.assertFalse(ui.session_state.model_keys)
        ui.radio[0].set_value("平台配置").run()
        self.assertFalse(ui.exception)
        ui.radio[0].set_value("检查记录与用量").run()
        self.assertFalse(ui.exception)
        self.assertTrue(ui.dataframe)
