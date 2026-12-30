import streamlit as st

from database import db
from services import access, intake
from services.catalog import CATEGORIES, LEVELS
from services.login import guard

account=guard()
st.title("工程资料建库向导")
st.caption("选择工程 → 检查文件 → 逐项标注 → 保存至本机。此流程不会调用大模型。")
projects={p["id"]:p for p in access.projects(account)}
if not projects:
    st.info("先建立第一份工程档案。建档后回到本页，可将照片和技术资料一次归入该工程。")
    st.page_link("pages/operations.py",label="前往新建工程",icon=":material/add:")
    st.stop()
pid=st.selectbox("归属工程",list(projects),format_func=lambda i:projects[i]["name"])
p=projects[pid]
counts=db.query("""SELECT count(*) AS n, sum(kind='documents') AS docs,sum(kind='images') AS pics,
    sum(kind='images' AND category='未分类') AS pending FROM assets WHERE project=?""",(p["name"],))[0]
for col,key,label in zip(st.columns(3),["docs","pics","pending"],["知识文档","病害图片","图片待分类"]):
    col.metric(label,counts[key] or 0)
if "intake_result" in st.session_state:
    saved,failures=st.session_state.pop("intake_result")
    if saved:
        st.success(f"已入库 {len(saved)} 项。编号 "+ "、".join(map(str,saved)))
    for msg in failures:
        st.warning(msg)
st.page_link("pages/search.py",label="检索或修改已有素材",icon=":material/search:")
st.caption("仅导入获准使用的资料。支持 JPG、PNG、PDF、TXT 和 Markdown。每项不超过 20 MB，单批最多 30 项、合计 100 MB。")
uploads=st.file_uploader("选择照片和文档",type=["png","jpg","jpeg","pdf","txt","md"],
                         accept_multiple_files=True,key=f"intake_files_{pid}")
if not uploads:
    st.stop()
if len(uploads)>30 or sum(f.size for f in uploads)>100*1024*1024:
    st.warning("本批文件过多或过大，请分批选择。")
    st.stop()
items=intake.prepare((f.name,f.getvalue()) for f in uploads)
valid=[r for r in items if not r["error"]]
st.subheader(f"可导入 {len(valid)} 项 · 跳过 {len(items)-len(valid)} 项")
for item in items:
    if item["error"]:
        st.text(f"{item['number']}. {item['name']}　·　{item['error']}")
if not valid:
    st.stop()
st.caption("文件名中的类别词仅作提示，分类由你确认。未选分类的图片以「未分类」入库。")
with st.form(f"intake_{pid}"):
    source=st.text_input("本批资料来源（选填）",placeholder="例如现场巡检批次、资料提供单位或授权说明")
    selected=[]
    for item in valid:
        i=item["number"]
        key=f"{pid}_{i}_{item['digest']}"
        with st.container(border=True):
            a,b=st.columns([1,2])
            include=a.checkbox(f"导入第 {i} 项",True,key="pick"+key)
            b.text(item["name"])
            values={}
            if item["kind"]=="images":
                a.image(item["preview"],width="stretch")
                a.caption(item["size"])
                if item["hints"]:
                    b.caption("文件名提示　"+"、".join(item["hints"]))
                values["category"]=b.selectbox("人工分类",CATEGORIES,accept_new_options=True,key="cat"+key)
                values["severity"]=b.selectbox("人工程度",LEVELS,key="level"+key)
                values["location"]=b.text_input("工程部位",key="site"+key)
            else:
                a.caption(f"提取文字 {item['chars']} 字符")
                if item["chars"]:
                    b.text(item["excerpt"])
                else:
                    a.warning("未提取到文字。原件可保存，暂不能用于文字检索。")
            values["tags"]=b.text_input("标签",key="tags"+key)
            note=b.text_input("备注或单项来源",key="note"+key)
            values["notes"]="\n".join(filter(None,["来源："+source.strip() if source.strip() else "",note.strip()]))
            if include:
                selected.append((item,values))
    if st.form_submit_button("确认导入勾选项",type="primary"):
        if not selected:
            st.warning("请至少勾选一项。")
        else:
            saved,failures=[],[]
            for item,values in selected:
                try:
                    asset=intake.store(pid,item,uploads[item["number"]-1].getvalue(),**values)
                    saved.append(asset)
                    access.audit(account["name"],"工程资料入库",f"{p['name']} · #{asset}")
                except (ValueError,OSError) as exc:
                    failures.append(f"{item['name']} · {exc}")
            st.session_state.intake_result=(saved,failures)
            st.rerun()
