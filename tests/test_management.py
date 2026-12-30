from datetime import date
from io import BytesIO
from pathlib import Path
import secrets
import time
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from backend.main import app
from database import db
from services import access, batch, operations as ops
from session_helper import credentials

class Management(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(db,"ROOT",Path(self.enterContext(TemporaryDirectory()))))
        ops.init()
        self.a=ops.project("甲工程","水库","东","甲")
        self.b=ops.project("乙工程","水库","西","乙")
        self.password=secrets.token_urlsafe(16)

    def ui(self):
        return AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30)

    def test_login(self):
        ui=self.ui().run()
        self.assertFalse(ui.exception)
        for w,v in zip(ui.text_input,["本地管理",self.password,self.password]):
            w.set_value(v)
        ui.button[0].click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(ui.session_state.identity["role"],access.ADMIN)
        next(b for b in ui.button if b.label=="退出登录").click().run()
        self.assertFalse(ui.exception)
        self.assertFalse("identity" in ui.session_state)
        self.assertTrue(any(b.label=="登录" for b in ui.button))

        ui=self.ui()
        ui.session_state.identity=dict(access.users()[0],last=time.time())
        ui.run()
        for path in ["admin","importer","account"]:
            ui.switch_page(f"pages/{path}.py").run()
            self.assertFalse(ui.exception)
    def test_api(self):
        name,_=credentials()
        access.save_user(name,"staff",access.FIELD,["甲工程"],self.password,create=True)
        with TestClient(app) as client:
            self.assertEqual(client.get("/assets").status_code,401)
            client.auth=("staff",self.password)
            self.assertEqual(client.post("/uploads",files={"file":("x.jpg",b"abc")},data={"project":"乙工程"}).status_code,403)
            self.assertEqual(client.get("/uploads/1/analysis").status_code,403)
            with db.connection() as c:
                for p in ["甲工程","乙工程"]:
                    c.execute("INSERT INTO assets(name,path,project,kind,category,tags,body) VALUES(?,?,?,'uploads','x','','')",(p,p,p))
            self.assertEqual([x["name"] for x in client.get("/assets").json()],["甲工程"])
            account=access.authenticate("staff",self.password)
            access.save_user(name,"staff",access.FIELD,[],enabled=False)
            self.assertIsNone(access.current(account))
            self.assertEqual(client.get("/assets").status_code,401)

    def test_roles(self):
        name,_=credentials()
        tid=ops.task(self.a,"巡坝","巡检甲",date.today())
        did=ops.defect(ops.visit(tid,"巡检甲","检查"),"坝面","裂缝","一般","巡检甲",date.today(),"描述")
        for action in ["开始整改","提交验收"]:
            ops.advance(did,action,"巡检甲","记录")
        for role in [access.FIELD,access.REVIEW]:
            access.save_user(name,role,role,["甲工程"],self.password,create=True)
            ui=self.ui()
            ui.session_state.identity=dict(access.authenticate(role,self.password),last=time.time())
            ui.run()
            self.assertFalse(ui.exception)
            self.assertEqual(ui.selectbox[0].options,["甲工程"])
            ui.radio[0].set_value("整改验收").run()
            self.assertFalse(ui.exception)
            self.assertEqual(any(b.label=="提交处理记录" for b in ui.button),role==access.REVIEW)

    def test_import(self):
        book=load_workbook(BytesIO(batch.template()))
        book["工程档案"].append(["新工程","水库","南岸","甲",""])
        book["巡检任务"].append(["新工程","检查","乙","日期错误",""])
        def content():
            f=BytesIO()
            book.save(f)
            return f.getvalue()
        self.assertTrue(batch.process(content(),True)[1])
        self.assertEqual(len(db.query("SELECT * FROM projects")),2)
        book["巡检任务"]["D2"]=date.today()
        self.assertFalse(batch.process(content(),True)[1])
        self.assertTrue(batch.process(content(),True)[1])
        self.assertEqual(len(ops.snapshot()[0]),1)


    def test_restricted_pages_and_timeout(self):
        name,_=credentials()
        access.save_user(name,"巡检人员",access.FIELD,["甲工程"],self.password,create=True)
        account=access.authenticate("巡检人员",self.password)
        ui=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"pages"/"home.py"),default_timeout=15)
        ui.session_state.identity=dict(account,last=time.time())
        ui.run()
        self.assertTrue(ui.error)
        self.assertFalse(ui.metric)
        ui.session_state.identity=dict(account,last=0)
        ui.run()
        self.assertFalse("identity" in ui.session_state)
        self.assertTrue(ui.text_input)
        self.assertFalse(ui.metric)
