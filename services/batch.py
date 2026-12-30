from datetime import date,datetime
from io import BytesIO
from zipfile import ZipFile
from openpyxl import Workbook,load_workbook
from database import db
from services import operations as ops
from services.catalog import STRUCTURES

HEADERS={"工程档案":["工程名称","工程类型","工程地址","工程负责人","备注"],
         "巡检任务":["工程名称","任务名称","巡检人","截止日期","巡检要求"]}


def template():
    book=Workbook()
    book.remove(book.active)
    for title,labels in HEADERS.items():
        sheet=book.create_sheet(title)
        sheet.append(labels)
        sheet.freeze_panes="A2"
        for col in "ABCDE":
            sheet.column_dimensions[col].width=24
    buf=BytesIO()
    book.save(buf)
    return buf.getvalue()


def parse(raw):
    try:
        if len(raw)>5_000_000:
            raise ValueError
        with ZipFile(BytesIO(raw)) as archive:
            if sum(i.file_size for i in archive.infolist())>25_000_000:
                raise ValueError
        book=load_workbook(BytesIO(raw),read_only=True,keep_links=False)
        result={}
        for title,labels in HEADERS.items():
            sheet=book[title]
            if (sheet.max_row or 0)>1001 or (sheet.max_column or 0)>5:
                raise ValueError
            rows=sheet.iter_rows(max_col=5,max_row=1002)
            if [c.value for c in next(rows)]!=labels:
                raise ValueError
            result[title]=[]
            for n,row in enumerate(rows,2):
                if n>1001 or any(c.data_type in ("f","e") for c in row):
                    raise ValueError
                values=[str(c.value.date() if isinstance(c.value,datetime) else c.value if c.value is not None else "").strip() for c in row]
                if any(values):
                    result[title].append((n,values))
        book.close()
        return result
    except Exception as exc:
        raise ValueError("请使用原始两表模板，不含公式或错误值。每表最多 1000 行，文件不超过 5 MB。") from exc


def process(raw,commit=False):
    rows=parse(raw)
    errors=[]
    with ops.write() as c:
        names={r["name"]:r["id"] for r in c.execute("SELECT id,name FROM projects")}
        keys=set(tuple(r) for r in c.execute("""SELECT p.name,t.title,t.owner,t.due FROM tasks t
                                                JOIN projects p ON t.project=p.id"""))
        for n,v in rows["工程档案"]:
            if not all(v[:4]) or v[1] not in STRUCTURES or v[0] in names:
                errors.append(f"工程档案第 {n} 行：缺少必填项、类型无效或工程重名。")
            names[v[0]]=None
        for n,v in rows["巡检任务"]:
            try:
                v[3]=date.fromisoformat(v[3]).isoformat()
            except ValueError:
                errors.append(f"巡检任务第 {n} 行：截止日期请使用 YYYY-MM-DD。")
            if not all(v[:4]) or v[0] not in names or tuple(v[:4]) in keys:
                errors.append(f"巡检任务第 {n} 行：必填项缺失、工程不存在或任务重复。")
            keys.add(tuple(v[:4]))
        if not any(rows.values()):
            errors.append("没有可导入的记录。")
        if commit and not errors:
            for _,v in rows["工程档案"]:
                names[v[0]]=c.execute("INSERT INTO projects(name,kind,site,manager,notes) VALUES(?,?,?,?,?)",v).lastrowid
            for _,v in rows["巡检任务"]:
                c.execute("INSERT INTO tasks(project,title,owner,due,instructions) VALUES(?,?,?,?,?)",[names[v[0]],*v[1:]])
    return rows,errors


def issues():
    results=[]
    for r in db.query("""SELECT id,path,name,kind,project,category FROM assets"""):
        reasons=[]
        if not (db.ROOT/r["path"]).is_file():
            reasons.append("原件缺失")
        if r["kind"]!="documents" and r["category"]=="未分类":
            reasons.append("未分类")
        if not r["project"]:
            reasons.append("未关联工程")
        if reasons:
            results.append({"类型":"素材","编号":r["id"],"名称":r["name"],"提示":"、".join(reasons)})
    for r in db.query("""SELECT id,name FROM assets WHERE project!='' AND project NOT IN (SELECT name FROM projects)"""):
        results.append({"类型":"素材","编号":r["id"],"名称":r["name"],"提示":"工程名称与档案不匹配"})
    for r in db.query("SELECT id,location FROM defects WHERE severity='未评估' OR category='未分类'"):
        results.append({"类型":"病害","编号":r["id"],"名称":r["location"],"提示":"分类或程度待补充"})
    return results
