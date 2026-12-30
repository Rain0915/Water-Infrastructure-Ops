from datetime import date,datetime,timedelta
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image
from streamlit.testing.v1 import AppTest

from database import db
from services import access,operations as ops,spatial,site_map
from services.retrieval import save
from session_helper import credentials


class Spatial(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(db,"ROOT",Path(self.enterContext(TemporaryDirectory()))))
        spatial.init()
        self.name,self.pw=credentials()
        self.pid=ops.project("东水库","水库","东岸","甲")
        self.other=ops.project("西水库","水库","西岸","乙")
        self.account=access.users()[0]
        self.project=spatial.Project(self.account,self.pid)
        self.uid=self.project.add_unit(None,"主坝","混凝土","K0+000","K2+000",120,30)
        self.vid=ops.visit(ops.task(self.pid,"巡坝","甲",date.today()),"甲","测试")
        self.did=ops.defect(self.vid,"坝面","裂缝","一般","甲",date.today(),"现场")
        self.project.set_site(120.001,30.001)

    def test_position(self):
        self.assertEqual(spatial.station(spatial.chainage("K1+000.010")),"K1+000.01")
        for text in ["K1+1000","K1+000.0001","0.5"]:
            with self.assertRaises(ValueError):
                spatial.chainage(text)
        for coords in [("","1"),(181,0),(0,-91),("nan",2)]:
            with self.assertRaises(ValueError):
                spatial.coordinates(*coords)
        with self.assertRaises(ValueError):
            self.project.add_unit(self.uid,"坝段","分区","K0+100","K2+010")
        child=self.project.add_unit(self.uid,"坝段","分区","K1+000","K1+050")
        with self.assertRaises(ValueError):
            self.project.locate(self.did,child,"K1+051","","","","")
        self.project.locate(self.did,child,"K1+050",0,0,-4.5,"测试")
        img=BytesIO()
        Image.new("RGB",(100,60),"blue").save(img,"PNG")
        self.project.basemap(img.getvalue(),119,29,121,31)
        features=site_map.features("东水库",self.project.site(),self.project.units(),self.project.defects())
        self.assertEqual(json.loads(site_map.geojson(features))["features"][-1]["geometry"]["coordinates"],[0,0])
        self.assertNotIn("__DATA__",site_map.canvas(features,self.project.site()))

    def test_scope(self):
        access.save_user(self.name,"巡检甲",access.FIELD,["东水库"],self.pw,create=True)
        access.save_user(self.name,"审核乙",access.REVIEW,["东水库"],self.pw,create=True)
        field=access.authenticate("巡检甲",self.pw)
        reviewer=spatial.Project(access.authenticate("审核乙",self.pw),self.pid)
        with self.assertRaises(ValueError):
            spatial.Project(field,self.other)
        with self.assertRaises(ValueError):
            reviewer.measure(self.did,"P1","裂缝宽度",datetime.now(),1,"")
        with self.assertRaises(ValueError):
            spatial.Project(field,self.pid).add_unit(None,"未授权","")
        other=spatial.Project(self.account,self.other)
        with self.assertRaises(ValueError):
            other.locate(self.did,self.uid,"","","","","")
        asset=save("规范.txt",b"doc","documents",project="西水库")
        with self.assertRaises(ValueError):
            self.project.link(self.did,"技术资料",asset,"")
        self.assertEqual(self.project.links(self.did),[])

    def test_measure_and_case(self):
        stamp=datetime.now()-timedelta(days=1)
        self.project.measure(self.did,"A","裂缝宽度",stamp,0,"")
        with self.assertRaises(ValueError):
            self.project.measure(self.did,"A","裂缝宽度",stamp,1,"")
        with self.assertRaises(ValueError):
            self.project.measure(self.did,"B","裂缝宽度",stamp,-1,"")
        self.project.measure(self.did,"A","沉降量",stamp,-1,"")
        self.assertEqual(len(self.project.readings()),2)
        from openpyxl import load_workbook
        book=load_workbook(BytesIO(spatial.workbook(self.project)))
        self.assertEqual(book["量测明细"].max_row,3)
        self.assertEqual(book["病害定位"]["A2"].value,"东水库")
        other=ops.defect(self.vid,"坝肩","渗漏","一般","乙",date.today(),"处置")
        with self.assertRaises(ValueError):
            self.project.link(self.did,"处置案例",other,"")
        for action in ["开始整改","提交验收","验收通过"]:
            ops.advance(other,action,"乙","记录")
        self.project.link(self.did,"处置案例",other,"参考")
        self.assertEqual(self.project.links(self.did)[0]["target"],other)

    def test_page(self):
        import time
        self.project.locate(self.did,self.uid,"K0+010",120,30,1,"")
        for n in [1,2]:
            self.project.measure(self.did,"A","裂缝宽度",datetime.now()-timedelta(days=n),n,"")
        doc=save("规范.txt",b"test","documents",project="东水库")
        self.project.link(self.did,"技术资料",doc,"第一条")
        ui=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=25)
        ui.session_state.identity=dict(self.account,last=time.time())
        ui.run().switch_page("pages/spatial.py").run()
        self.assertFalse(ui.exception)
        for name in ["建筑物与桩号","病害定位","量测趋势","规范与案例","健康看板"]:
            ui.radio[0].set_value(name).run()
            self.assertFalse(ui.exception,name)

