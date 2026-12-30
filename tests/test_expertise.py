from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from database import db
from backend.main import app
from services import access,expertise,operations as ops
from services.retrieval import save
from session_helper import credentials


class KnowledgeTest(unittest.TestCase):
    def setUp(self):
        tmp=self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(db,"ROOT",Path(tmp)))
        expertise.init()
        self.user,self.password=credentials()
        self.account=access.users()[0]
        self.pid=ops.project("东湖","水库","东岸","甲")
        self.other=ops.project("西湖","水库","西岸","乙")
        self.lib=expertise.Library(self.account,self.pid)
        self.doc=save("试验.txt","测试段落：现场记录。".encode(),"documents",project="东湖")
        self.vid=ops.visit(ops.task(self.pid,"测试","甲",date.today()),"甲","记录")
        self.did=ops.defect(self.vid,"坝顶","裂纹","一般","甲",date.today(),"表面开裂")

    def publish(self):
        self.lib.card("裂缝","裂纹","测试特征","测试成因","测试措施","测试资料",True)
        self.lib.clause(self.doc,"测试版","1.2",1,"裂缝","开裂","现场记录",True)

    def test_match(self):
        self.lib.card("裂缝","裂纹","测试特征","","","")
        self.lib.clause(self.doc,"测试版","1.2",1,"裂缝","开裂","现场记录")
        self.assertFalse(self.lib.match(self.did)["clauses"])
        self.assertFalse(self.lib.match(self.did)["cards"])
        self.publish()
        other=ops.defect(self.vid,"坝顶","裂缝","一般","乙",date.today(),"描述")
        self.assertFalse(self.lib.match(self.did)["cases"])
        for action in ("开始整改","提交验收","验收通过"):
            ops.advance(other,action,"乙","样本")
        result=self.lib.match(self.did)
        self.assertEqual(len(result["clauses"][0]["reasons"]),2)
        self.assertEqual(result["cases"][0]["id"],other)
        self.assertEqual(len(self.lib.cases("裂缝","一般","坝","样本")),1)
        self.lib.withdraw("条文",result["clauses"][0]["id"])
        self.assertFalse(self.lib.match(self.did)["clauses"])

    def test_source(self):
        with pymupdf.open() as pdf:
            pdf.new_page()
            pdf.new_page().insert_text((30,40),"test passage")
            asset=save("sample.pdf",pdf.tobytes(),"documents",project="东湖")
        for page in (1,3):
            with self.assertRaises(ValueError):
                self.lib.clause(asset,"test","2",page,"裂缝","","test passage",True)
        self.lib.clause(asset,"test","2",2,"裂缝","","test passage",True)
        with self.assertRaises(ValueError):
            self.lib.clause(asset,"test","2",2,"裂缝","","incorrect",True)
        with self.assertRaises(ValueError):
            expertise.Library(self.account,self.other).original(asset,2)

    def test_tools(self):
        self.publish()
        access.save_user(self.user,"staff",access.FIELD,["东湖"],self.password,create=True)
        staff=access.authenticate("staff",self.password)
        with self.assertRaises(ValueError):
            expertise.Library(staff,self.pid).card("裂缝","","test","","","")
        with TestClient(app) as client:
            self.assertEqual(client.get("/tools/projects").status_code,401)
            client.auth=("staff",self.password)
            self.assertEqual(len(client.get("/tools/projects").json()),1)
            self.assertEqual(client.get(f"/tools/{self.other}/knowledge").status_code,403)
            for endpoint in ["knowledge","defects","cases",f"match/{self.did}"]:
                self.assertEqual(client.get(f"/tools/{self.pid}/{endpoint}").status_code,200)
            self.assertEqual(client.get(f"/tools/{self.pid}/match/999").status_code,404)

    def test_ui(self):
        self.publish()
        ui=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=25)
        ui.session_state.identity=dict(self.account,last=time.time())
        ui.run().switch_page("pages/expertise.py").run()
        self.assertFalse(ui.exception)
        for view in ["病害词典","规范条文","案例检索"]:
            ui.radio[0].set_value(view).run()
            self.assertFalse(ui.exception,view)
