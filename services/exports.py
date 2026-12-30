from datetime import date
from io import BytesIO
from textwrap import wrap

from services.ops_report import picture, report
from services.image_utils import jpeg

FORMATS = {"PDF 图文报告":"pdf","Word 可编辑报告":"docx","Excel 台账":"xlsx","HTML 离线报告":"html"}


def sections(project, data):
    tasks, visits, defects, changes = data
    for title, labels, fields, rows in [
        ("工程档案","工程 类型 地址 负责人 备注","name kind site manager notes",[project]),
        ("巡检任务","编号 任务 巡检人 截止日 状态 要求","id title owner due status instructions",tasks),
        ("现场记录","编号 任务号 时间 记录人 现场情况 照片号","id task created inspector summary photo",visits),
        ("病害台账","编号 记录号 部位 分类 程度 整改人 期限 状态","id visit location category severity owner due status",defects),
        ("整改与验收","病害号 时间 操作 经办人 意见 照片号","defect created action actor note photo",list(reversed(changes)))]:
        yield title,labels.split(),[[row[k] if row[k] not in (None,"") else "—" for k in fields.split()] for row in rows]


def photos(data):
    for asset in dict.fromkeys(r["photo"] for r in data[1]+data[3] if r["photo"]):
        img = picture(asset)
        yield asset,jpeg(img) if img else None


def excel(project, data):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment,Font,PatternFill
    from openpyxl.utils import get_column_letter
    book=Workbook()
    book.remove(book.active)
    for title,labels,rows in sections(project,data):
        ws=book.create_sheet(title)
        ws.append(labels)
        for row in rows:
            ws.append(row)
        for row in ws:
            for cell in row:
                if isinstance(cell.value,str):
                    cell.data_type="s"
                cell.alignment=Alignment(vertical="center",wrap_text=True)
                if cell.row==1:
                    cell.font=Font(bold=True,color="FFFFFF")
                    cell.fill=PatternFill("solid",fgColor="086C77")
        for i,label in enumerate(labels,1):
            ws.column_dimensions[get_column_letter(i)].width=38 if label in ("要求","备注","现场情况","意见") else 22
        ws.freeze_panes="A2"
        ws.auto_filter.ref=ws.dimensions
    out=BytesIO()
    book.save(out)
    return out.getvalue()


def word(project,data):
    from docx import Document
    from docx.shared import Cm, Pt
    from docx.oxml.ns import qn
    doc=Document()
    style=doc.styles["Normal"]
    style.font.name="Microsoft YaHei"
    style.font.size=Pt(10)
    style.element.rPr.rFonts.set(qn("w:eastAsia"),"微软雅黑")
    doc.add_heading("水利工程综合巡检报告",0)
    doc.add_paragraph(f"{project['name']}   /   {date.today()}   /   巡检 {len(data[1])} 次   病害 {len(data[2])} 项")
    for title,labels,rows in sections(project,data):
        doc.add_heading(title,1)
        if not rows:
            doc.add_paragraph("暂无记录")
            continue
        table=doc.add_table(rows=0,cols=2)
        table.style="Light Shading Accent 1"
        for row in rows:
            left,right=table.add_row().cells
            left.text=f"{labels[0]}　{row[0]}"
            right.text="\n".join(f"{k}　{v}" for k,v in zip(labels[1:],row[1:]))
    for asset,img in photos(data):
        doc.add_heading(f"巡检照片 #{asset}",2)
        if img:
            doc.add_picture(BytesIO(img),width=Cm(12))
        else:
            doc.add_paragraph("原件不可用")
    out=BytesIO()
    doc.save(out)
    return out.getvalue()


def pdf(project,data):
    import pymupdf
    ink=(.06,.2,.32)
    teal=(0,.43,.46)
    doc=pymupdf.open()
    page=None
    y=900

    def space(height):
        nonlocal page,y
        if y+height<=790:
            return
        page=doc.new_page(width=595,height=842)
        page.draw_rect((0,0,595,64),color=None,fill=ink)
        page.insert_text((36,40),"水利工程综合巡检报告",fontsize=18,fontname="china-s",color=(1,1,1))
        page.insert_text((38,816),f"{date.today()}    /    {len(doc)}",color=teal)
        y=92

    def line(value,heading=False):
        nonlocal y
        for part in str(value).splitlines():
            for s in wrap(part,34 if heading else 46):
                space(40 if heading else 19)
                page.insert_text((38,y),s,fontsize=14 if heading else 11,fontname="china-s",
                                 color=teal if heading else ink)
                y+=24 if heading else 18
    line(f"巡检 {len(data[1])} 次    病害 {len(data[2])} 项    已闭环 {sum(d['status']=='已闭环' for d in data[2])} 项")
    for title,labels,rows in sections(project,data):
        y+=12
        line(title,True)
        if not rows:
            line("暂无记录")
        for row in rows:
            line("    ".join(f"{k}：{v}" for k,v in zip(labels,row)))
            y+=7
    for asset,img in photos(data):
        space(250)
        line(f"巡检照片 #{asset}",True)
        if img:
            page.insert_image((38,y,362,y+204),stream=img)
            y+=222
        else:
            line("原件不可用")
    raw=doc.tobytes(deflate=True)
    doc.close()
    return raw


def download(project,data):
    import streamlit as st
    fmt=FORMATS[st.selectbox("报告格式",list(FORMATS),key=f"fmt_{project['id']}")]
    make={"pdf":pdf,"docx":word,"xlsx":excel,"html":report}[fmt]
    st.download_button("下载综合巡检报告",lambda:make(project,data),
                       f"工程{project['id']}_综合巡检_{date.today()}.{fmt}",icon=":material/download:")

