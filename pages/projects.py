from services.login import guard
guard()
import streamlit as st
from database import db
from services import operations as ops
from services.exports import download
from services.catalog import thumbnail

ops.init()
st.title("工程详情")
projects={p["id"]:p for p in db.query("SELECT * FROM projects ORDER BY id DESC")}
if not projects:
    st.info("暂无工程档案。建档后可在这里查看进度、影像和报告。")
    st.page_link("pages/operations.py",label="新建工程档案",icon=":material/add:")
    st.stop()
pid=st.selectbox("选择工程",list(projects),format_func=lambda i:projects[i]["name"])
p=projects[pid]
tasks,visits,defects,changes=data=ops.snapshot(pid)
a,b=st.columns([1.6,1])
with a.container(key="panel_info"):
    st.subheader(p["name"])
    st.text(f"{p['kind']}　 /　 {p['site']}　 /　 负责人 {p['manager']}")
    st.text(p["notes"] or "暂无档案备注")
    if st.button("进入本工程巡检与运维",icon=":material/arrow_forward:"):
        st.session_state.project_target=pid
        st.switch_page("pages/operations.py")
    if st.button("查看空间与监测",icon=":material/map:"):
        st.session_state.geo_target=pid
        st.switch_page("pages/spatial.py")
with b.container(key="panel_export"):
    download(p,data)
for col,label,n in zip(st.columns(4),["累计任务","现场记录","未闭环病害","待验收"],
            [len(tasks),len(visits),sum(d["status"]!="已闭环" for d in defects),sum(d["status"]=="待验收" for d in defects)]):
    col.metric(label,n)
with st.container(key="panel_events"):
    st.subheader("最近动态")
    events=[(v["created"],"现场巡检",v["inspector"],v["summary"]) for v in visits]
    events.extend((e["created"],e["action"],e["actor"],e["note"]) for e in changes)
    if events:
        st.dataframe([dict(zip(["时间","事项","经办人","说明"],x)) for x in sorted(events,reverse=True)[:10]],hide_index=True,width="stretch")
    else:
        st.caption("暂无巡检或整改记录")
st.subheader("工程影像")
photos=db.query("SELECT * FROM assets WHERE project=? AND kind!='documents' ORDER BY id DESC LIMIT 8",(p["name"],))
if not photos:
    st.caption("暂无关联影像")
for i,row in enumerate(photos):
    if i%4==0:
        cols=st.columns(4)
    with cols[i%4]:
        if (db.ROOT/row["path"]).is_file():
            st.image(thumbnail(row["path"]),width="stretch")
        st.text(f"#{row['id']} · {row['name']} · {row['category']}")
st.page_link("pages/search.py",label="打开素材检索",icon=":material/search:")


