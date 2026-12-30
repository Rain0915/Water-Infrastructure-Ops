"""Project-scoped locations, chainage, observations and engineering references."""
import json
import math
import re
from datetime import datetime
from decimal import Decimal
from database import db
from services import access, operations
from services.image_utils import prepare, jpeg

METRICS = {"裂缝宽度":"mm", "裂缝长度":"m", "裂缝深度":"mm", "渗流量":"L/s",
           "渗水面积":"m²", "剥落面积":"m²", "沉降量":"mm", "水平位移":"mm",
           "冲刷深度":"m", "锈蚀面积":"m²", "开度":"mm"}
LEVELS = ["建筑物","分区","部位","构件"]


def init():
    operations.init()
    with db.connection() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS geo_sites(
            project INTEGER PRIMARY KEY REFERENCES projects, lon REAL, lat REAL,
            background BLOB, bounds TEXT);
        CREATE TABLE IF NOT EXISTS geo_units(
            id INTEGER PRIMARY KEY, project INTEGER REFERENCES projects, parent INTEGER REFERENCES geo_units,
            name TEXT NOT NULL, kind TEXT, depth INTEGER, start_mm INTEGER, end_mm INTEGER, lon REAL, lat REAL);
        CREATE TABLE IF NOT EXISTS geo_positions(
            defect INTEGER PRIMARY KEY REFERENCES defects, unit INTEGER REFERENCES geo_units,
            station INTEGER, lon REAL, lat REAL, elevation REAL, note TEXT, actor TEXT);
        CREATE TABLE IF NOT EXISTS geo_readings(
            id INTEGER PRIMARY KEY, defect INTEGER REFERENCES defects, point TEXT NOT NULL, metric TEXT,
            measured TEXT, value REAL, actor TEXT, note TEXT, UNIQUE(defect,point,metric,measured));
        CREATE TABLE IF NOT EXISTS geo_links(
            id INTEGER PRIMARY KEY, defect INTEGER REFERENCES defects, kind TEXT, target INTEGER,
            note TEXT, actor TEXT, UNIQUE(defect,kind,target));
        """)


def number(v):
    if v is None or str(v).strip()=="":
        return None
    try:
        n=float(v)
        if math.isfinite(n):
            return n
    except (ValueError,TypeError):
        pass
    raise ValueError("请输入有限数值。")


def coordinates(x,y):
    x,y=number(x),number(y)
    if x is None and y is None:
        return None,None
    if x is None or y is None or not (-180<=x<=180 and -90<=y<=90):
        raise ValueError("经纬度须成对填写，经度 ±180° 以内、纬度 ±90° 以内。")
    return x,y


def chainage(text):
    text=text.strip().upper()
    if not text:
        return None
    match=re.fullmatch(r"K?([0-9]{1,6})\+([0-9]{1,3}(?:\.[0-9]{1,3})?)",text)
    if not match:
        raise ValueError("桩号示例 K1+025.500，米数小于 1000，最多三位小数。")
    return int(match[1])*1000000+int(Decimal(match[2])*1000)


def station(mm):
    if mm is None:
        return ""
    km,part=divmod(mm,1000000)
    return f"K{km}+{part//1000:03d}.{part%1000:03d}".rstrip("0").rstrip(".")


class Project:
    def __init__(self,account,pid):
        self.account=account
        self.pid=pid
        self.check()

    def check(self,write=False,admin=False):
        user=access.current(self.account)
        rows=db.query("SELECT name FROM projects WHERE id=?",(self.pid,))
        if (not user or not rows or not access.allowed(user,rows[0]["name"])
            or (admin and user["role"]!=access.ADMIN) or (write and user["role"]==access.REVIEW)):
            raise ValueError("没有此工程或操作的权限。")
        self.name=rows[0]["name"]
        self.actor=user["name"]

    def log(self,action,detail):
        access.audit(self.actor,action,f"{self.name} · {detail}")

    def site(self):
        self.check()
        rows=db.query("SELECT * FROM geo_sites WHERE project=?",(self.pid,))
        return rows[0] if rows else {}

    def set_site(self,x,y):
        self.check(admin=True)
        lon,lat=coordinates(x,y)
        if lon is None:
            raise ValueError("请填写工程中心坐标。")
        with operations.write() as c:
            c.execute("""INSERT INTO geo_sites(project,lon,lat) VALUES(?,?,?)
                ON CONFLICT(project) DO UPDATE SET lon=excluded.lon,lat=excluded.lat""",(self.pid,lon,lat))
        self.log("更新工程坐标",self.pid)

    def basemap(self,raw,west,south,east,north):
        self.check(admin=True)
        w,s=coordinates(west,south)
        e,n=coordinates(east,north)
        if w is None or e is None or w>=e or s>=n:
            raise ValueError("底图需满足西界小于东界、南界小于北界。")
        _,img=prepare(raw)
        with operations.write() as c:
            c.execute("""INSERT INTO geo_sites(project,background,bounds) VALUES(?,?,?)
                ON CONFLICT(project) DO UPDATE SET background=excluded.background,bounds=excluded.bounds""",
                      (self.pid,jpeg(img),json.dumps([w,s,e,n])))
        self.log("更新工程底图",self.pid)

    def units(self):
        self.check()
        units={}
        for r in db.query("SELECT * FROM geo_units WHERE project=? ORDER BY depth,id",(self.pid,)):
            parent=units.get(r["parent"])
            r["path"]=(parent["path"]+" / " if parent else "")+r["name"]
            units[r["id"]]=r
        return units

    def add_unit(self,parent,name,kind,start="",end="",x="",y=""):
        self.check(admin=True)
        units=self.units()
        if parent is not None and parent not in units:
            raise ValueError("上级不属于当前工程。")
        p=units.get(parent,{})
        depth=p.get("depth",-1)+1
        name=name.strip()
        if depth>=len(LEVELS) or not name or any(r["name"]==name and r["parent"]==parent for r in units.values()):
            raise ValueError("名称为空、同级重名或超过四级。")
        a,b=chainage(start),chainage(end)
        if a is None and b is None:
            a,b=p.get("start_mm"),p.get("end_mm")
        elif a is None or b is None or a>b:
            raise ValueError("起止桩号应成对填写，起点不能大于终点。")
        if p.get("start_mm") is not None and not p["start_mm"]<=a<=b<=p["end_mm"]:
            raise ValueError("桩号区间超出上级范围。")
        lon,lat=coordinates(x,y)
        with operations.write() as c:
            uid=c.execute("""INSERT INTO geo_units(project,parent,name,kind,depth,start_mm,end_mm,lon,lat)
                             VALUES(?,?,?,?,?,?,?,?,?)""",(self.pid,parent,name,kind,depth,a,b,lon,lat)).lastrowid
        self.log("新增工程层级",uid)
        return uid

    def defects(self):
        self.check()
        return {r["id"]:r for r in db.query("""SELECT d.*,g.unit,g.station,g.lon,g.lat,g.elevation,g.note
            FROM defects d JOIN visits v ON d.visit=v.id JOIN tasks t ON v.task=t.id
            LEFT JOIN geo_positions g ON g.defect=d.id WHERE t.project=? ORDER BY d.id DESC""",(self.pid,))}

    def validate(self,did):
        self.check(write=True)
        if did not in self.defects():
            raise ValueError("病害不属于当前工程。")

    def locate(self,did,uid,stake,x,y,elevation,note):
        self.validate(did)
        unit=self.units().get(uid)
        if not unit:
            raise ValueError("请先选择本工程下的建筑物或部位。")
        pos=chainage(stake)
        if pos is not None and unit["start_mm"] is not None and not unit["start_mm"]<=pos<=unit["end_mm"]:
            raise ValueError("病害桩号超出所选部位范围。")
        lon,lat=coordinates(x,y)
        with operations.write() as c:
            c.execute("INSERT OR REPLACE INTO geo_positions VALUES(?,?,?,?,?,?,?,?)",
                      (did,uid,pos,lon,lat,number(elevation),note,self.actor))
        self.log("病害定位",did)

    def measure(self,did,point,metric,measured,value,note):
        self.validate(did)
        v=number(value)
        if metric not in METRICS or v is None or not point.strip():
            raise ValueError("请填写测点、指标和实测值。")
        if v<0 and metric not in ("沉降量","水平位移"):
            raise ValueError("此指标不能为负值。")
        if measured>datetime.now():
            raise ValueError("量测时间不能晚于当前时间。")
        stamp=measured.isoformat(" ",timespec="minutes")
        with operations.write() as c:
            added=c.execute("""INSERT OR IGNORE INTO geo_readings(defect,point,metric,measured,value,actor,note)
                VALUES(?,?,?,?,?,?,?)""",(did,point.strip(),metric,stamp,v,self.actor,note)).rowcount
            if not added:
                raise ValueError("该测点同一分钟已有此指标的量测记录。")
        self.log("录入量测",f"#{did} {metric}")

    def readings(self):
        self.check()
        return db.query("""SELECT r.* FROM geo_readings r JOIN defects d ON r.defect=d.id
             JOIN visits v ON d.visit=v.id JOIN tasks t ON t.id=v.task WHERE t.project=? ORDER BY measured""",(self.pid,))

    def candidates(self,did):
        ds=self.defects()
        if did not in ds:
            raise ValueError("病害不属于当前工程。")
        targets={("处置案例",i):f"#{i} · {d['location']} · {d['category']}" for i,d in ds.items()
                 if i!=did and d["status"]=="已闭环"}
        for row in db.query("SELECT id,name,kind FROM assets WHERE project=? AND kind IN ('documents','images')",(self.name,)):
            targets[("技术资料" if row["kind"]=="documents" else "案例图片",row["id"])]=row["name"]
        return targets

    def link(self,did,kind,target,note):
        self.validate(did)
        if (kind,target) not in self.candidates(did):
            raise ValueError("只能关联本工程资料或已闭环的其他病害。")
        with operations.write() as c:
            if not c.execute("""INSERT OR IGNORE INTO geo_links(defect,kind,target,note,actor)
                                VALUES(?,?,?,?,?)""",(did,kind,target,note,self.actor)).rowcount:
                raise ValueError("此项已关联。")
        self.log("关联技术资料或案例",did)

    def links(self,did):
        targets=self.candidates(did)
        return [dict(r,title=targets[(r["kind"],r["target"])]) for r in
                db.query("SELECT * FROM geo_links WHERE defect=?",(did,)) if (r["kind"],r["target"]) in targets]



def workbook(project):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font
    from openpyxl.utils import get_column_letter

    units=project.units()
    defects=project.defects()
    book=Workbook()
    book.remove(book.active)

    def sheet(name,labels,rows):
        ws=book.create_sheet(name)
        ws.append(labels.split())
        for row in rows:
            ws.append(row)
        for row in ws:
            for cell in row:
                if isinstance(cell.value,str):
                    cell.data_type="s"
                if cell.row==1:
                    cell.fill=PatternFill("solid",fgColor="007B80")
                    cell.font=Font(bold=True,color="FFFFFF")
                    ws.column_dimensions[get_column_letter(cell.column)].width=24
        ws.freeze_panes="A2"
        ws.auto_filter.ref=ws.dimensions

    sheet("建筑物与部位","工程 层级 路径 类型 起桩 止桩 经度 纬度",[
        [project.name,LEVELS[u["depth"]],u["path"],u["kind"],station(u["start_mm"]),station(u["end_mm"]),
         u["lon"],u["lat"]] for u in units.values()])
    sheet("病害定位","工程 病害编号 分类 状态 原始部位 关联路径 桩号 经度 纬度 高程(m) 定位备注",[
        [project.name,i,d["category"],d["status"],d["location"],units.get(d["unit"],{}).get("path"),
         station(d["station"]),d["lon"],d["lat"],d["elevation"],d["note"]] for i,d in defects.items()])
    sheet("量测明细","工程 病害编号 测点 指标 单位 本地时间 实测值 记录人 说明",[
        [project.name,r["defect"],r["point"],r["metric"],METRICS[r["metric"]],r["measured"],r["value"],
         r["actor"],r["note"]] for r in project.readings()])
    out=BytesIO()
    book.save(out)
    return out.getvalue()
