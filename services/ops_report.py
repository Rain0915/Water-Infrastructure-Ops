from base64 import b64encode
from datetime import datetime
from html import escape

from database import db
from services.catalog import thumbnail
from services.image_utils import jpeg


def photo_path(asset):
    rows = db.query("SELECT path FROM assets WHERE kind='uploads' AND id=?", (asset,))
    return rows[0]["path"] if rows else None


def picture(asset):
    path = photo_path(asset)
    if path:
        try:
            return thumbnail(path)
        except (OSError, ValueError):
            pass
    return None


def report(project, data):
    tasks, visits, defects, changes = data
    html = ["""<!doctype html><html lang="zh"><meta charset="utf-8"><title>综合巡检报告</title>
    <style>body{max-width:980px;margin:3% auto;color:#153952;font:15px/1.7 'Microsoft YaHei',sans-serif}
    h2{border-bottom:2px solid teal}table{border-collapse:collapse;width:100%;table-layout:fixed}
    td,th{border:1px solid #bcd5da;padding:6px;overflow-wrap:anywhere;white-space:pre-wrap}
    tr,figure{break-inside:avoid}th{background:#e6f3f8}figure{display:inline-block;margin:6px}
    img{width:260px}</style><h1>水利工程综合巡检报告</h1>"""]

    def table(title, rows, labels, keys):
        html.append(f"<h2>{title}</h2>")
        if not rows:
            html.append("<p>暂无记录</p>")
            return
        html.append("<table><thead><tr>"+"".join(f"<th>{k}</th>" for k in labels.split())+"</tr></thead>")
        for row in rows:
            html.append("<tr>"+"".join("<td>"+escape(str(row[k] or "—"))+"</td>" for k in keys.split())+"</tr>")
        html.append("</table>")

    closed = sum(d["status"]=="已闭环" for d in defects)
    html.append(f"<p>生成时间 {datetime.now():%Y-%m-%d %H:%M} · 全部历史记录</p>")
    html.append(f"<p>巡检 {len(visits)} 次 · 病害 {len(defects)} 项 · 已闭环 {closed} 项 · "
                f"逾期未闭环 {sum(d['late'] for d in defects)} 项</p>")
    table("工程档案",[project],"工程 类型 地址 负责人 备注","name kind site manager notes")
    table("巡检任务",tasks,"编号 任务 巡检人 截止日 状态 要求","id title owner due status instructions")
    table("现场记录",visits,"编号 任务号 时间 记录人 现场情况 照片号","id task created inspector summary photo")
    table("病害台账",defects,"编号 记录号 部位 分类 程度 整改人 期限 状态",
          "id visit location category severity owner due status")
    table("整改与验收",reversed(changes) if changes else [],"病害号 时间 操作 经办人 意见 照片号",
          "defect created action actor note photo")
    html.append("<h2>巡检与整改影像</h2>")
    for asset in dict.fromkeys(r["photo"] for r in visits+changes if r["photo"]):
        image = picture(asset)
        tag = "原件不可用"
        if image:
            tag = '<img src="data:image/jpeg;base64,'+b64encode(jpeg(image)).decode("ascii")+'">'
        html.append(f"<figure>{tag}<figcaption>照片 #{asset}</figcaption></figure>")
    html.append("</html>")
    return "".join(html).encode("utf-8")
