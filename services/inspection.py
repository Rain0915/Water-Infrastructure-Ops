import base64
import json
from html import escape

from database import db
from services.image_ai import LABELS, quality, similar
from services.image_utils import jpeg, prepare


def records(asset):
    with db.connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS inspections (
            id INTEGER PRIMARY KEY, asset INTEGER NOT NULL, details TEXT NOT NULL,
            created TEXT DEFAULT(datetime('now','localtime')))""")
    return [dict(id=r["id"], created=r["created"], **json.loads(r["details"]))
            for r in db.query("SELECT * FROM inspections WHERE asset=? ORDER BY id DESC", (asset,))]


def inspect(asset):
    rows = db.query("""SELECT id,name,path,project,structure,location,tags,notes,category,severity,digest
                       FROM assets WHERE id=? AND kind='uploads'""", (asset,))
    if not rows:
        raise LookupError("找不到巡检记录")
    row = rows[0]
    size, image = prepare((db.ROOT / row["path"]).read_bytes())
    cases, skipped = similar(image, row["digest"])
    return image, dict(photo=row, quality=quality(size,image), cases=cases, skipped=skipped)


def review(data, ai, reviewer, category, severity, opinion):
    if not reviewer.strip() or not opinion.strip() or not category.strip():
        raise ValueError("请填写复核人、分类和复核意见。")
    asset = data["photo"]["id"]
    records(asset)
    result = dict(data, ai=ai, reviewer=reviewer.strip(), category=category.strip(),
                  severity=severity, opinion=opinion.strip())
    with db.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        changed = conn.execute("""UPDATE assets SET category=?,severity=?
                                  WHERE id=? AND kind='uploads' AND digest=?""",
                               (category.strip(), severity, asset, data["photo"]["digest"]))
        if not changed.rowcount:
            raise ValueError("记录已变化，请刷新。")
        return conn.execute("INSERT INTO inspections(asset,details) VALUES (?,?)",
                            (asset, json.dumps(result, ensure_ascii=False))).lastrowid


def report(record, image):
    photo = record["photo"]
    encoded = base64.b64encode(jpeg(image)).decode("ascii")
    html = ["""<!doctype html><html lang="zh"><meta charset="utf-8">
    <title>水利工程巡检复核报告</title><style>
    body{margin:4% auto;max-width:780px;font:16px/1.6 'Microsoft YaHei',sans-serif;color:#143452}
    h1,h2{border-bottom:2px solid #128b93}section{display:flex;padding:6px;border-bottom:1px solid #ddd}
    b{min-width:145px}span{white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:100%;max-height:360px}
    section,img{break-inside:avoid}</style><h1>水利工程巡检复核报告</h1>"""]

    def line(label, value):
        html.append(f"<section><b>{escape(label)}</b><span>{escape(str(value if value != '' else '—'))}</span></section>")

    line("复核编号", record["id"])
    line("复核时间", record["created"])
    for key,label in zip(("id","name","project","structure","location","tags","notes"),
                         ("巡检编号","照片","工程","工程类型","部位","标签","现场备注")):
        line(label, photo[key])
    html.append(f'<img alt="巡检照片" src="data:image/jpeg;base64,{encoded}"><h2>本地图片检查</h2>')
    for k,v in record["quality"].items():
        line(k, v)
    html.append("<h2>外观相近案例（仅供对照）</h2>")
    if not record["cases"]:
        line("检索结果","无可对照案例")
    for case in record["cases"]:
        line(f"素材 #{case['id']}", case["name"]+" · 人工分类 "+case["category"])
    html.append("<h2>模型初筛</h2>")
    if record["ai"]:
        line("模型", record["ai"]["model"])
        for k,label in LABELS.items():
            line(label, record["ai"][k])
    else:
        line("状态","本次未采用 AI 识别结果")
    html.append("<h2>人工复核</h2>")
    for k,label in zip(("reviewer","category","severity","opinion"),("复核人","人工分类","人工程度","复核意见")):
        line(label,record[k])
    html.append("<p>仅供巡检记录使用，工程安全结论需由专业人员现场核实。</p></html>")
    return "".join(html).encode("utf-8")

