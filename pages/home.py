from services.login import guard
guard()
from collections import Counter
from datetime import date, timedelta
import streamlit as st
from database.db import query
from services import operations as ops

ops.init()
tasks, visits, defects, changes = ops.snapshot()
pending = [r for r in tasks+defects if r["status"] not in ("已闭环","已完成")]
late = sum(r["late"] for r in pending)
today = date.today()
st.markdown(f"""<section class="hero">
<svg viewBox="0 0 490 180" xmlns="http://www.w3.org/2000/svg">
<path fill="#73d2ca" opacity=".3" d="M0 115L109 40 141 68 192 20 290 94 390 14 500 64V180H0Z"/>
<path fill="#116576" d="M0 124L106 86 167 106 239 57 300 89 427 47 500 83V180H0Z"/>
<path fill="#39adba" d="M0 119H500V180H0Z"/>
<path fill="#c4e3e4" d="M112 65H380L419 150H64Z"/>
<path fill="#6393a4" d="M112 65L64 150H103L146 65M380 65L419 150H393L349 65"/>
<path fill="#144b65" d="M104 59H387V68H104Z"/>
<path stroke="#18647e" stroke-width="27" d="M180 76L160 150M224 76L218 150M268 76L274 150M312 76L332 150"/>
<path stroke="#82e5e9" stroke-width="23" d="M177 86L151 164M223 86L216 164M269 86L277 164M315 86L342 164"/>
<path fill="#79cfd7" d="M0 155Q100 146 170 157T325 154T500 153V180H0Z"/>
<path stroke="white" fill="none" opacity=".75" stroke-width="2" d="M93 155Q140 145 204 155T353 155M138 166H259M315 166H389M26 139H65M407 129H474"/>
</svg>
<div><small>运维驾驶舱　 /　 {today:%Y 年 %m 月 %d 日}</small>
<h1>水利工程智能运维与病害检测平台</h1>
待办 {len(pending)} 项　 ·　 已逾期 {late} 项　 ·　 待验收 {sum(r['status']=='待验收' for r in defects)} 项</div></section>""",unsafe_allow_html=True)
projects = {r["id"]:r["name"] for r in query("SELECT id,name FROM projects")}
for col,label,n in zip(st.columns(4),["在册工程","未完成巡检","累计巡检记录","未闭环病害"],
        [len(projects),sum(t["status"]!="已完成" for t in tasks),len(visits),sum(d["status"]!="已闭环" for d in defects)]):
    col.metric(label,n)
for col,page,label,icon in zip(st.columns(4),["operations","detection","intake","qa"],
        ["巡检与运维","上传巡检照片","工程资料建库","知识库问答"],["assignment","photo_camera","upload_file","forum"]):
    col.page_link(f"pages/{page}.py",label=label,icon=f":material/{icon}:")
a,b=st.columns([1.55,1])
with a.container(key="panel_priority"):
    st.subheader("待办优先级")
    if pending:
        by_task={t["id"]:projects[t["project"]] for t in tasks}
        by_visit={v["id"]:by_task[v["task"]] for v in visits}
        rows=[{"工程":by_task[r["id"]] if "title" in r else by_visit[r["visit"]],
               "事项":r.get("title") or r.get("category"),"负责人":r["owner"],
               "截止日期":r["due"],"进度":("逾期 · " if r["late"] else "")+r["status"]}
              for r in sorted(pending,key=lambda r:r["due"])[:6]]
        st.dataframe(rows,hide_index=True,width="stretch")
    else:
        st.info("暂无待办。进入巡检与运维建立工程档案、分配任务。" if not projects else "当前没有未完成的任务或病害。")
    st.caption("按截止日期展示最早的 6 项任务与整改事项")
with b.container(key="panel_library"):
    st.subheader("资料概览")
    counts={r["kind"]:r["n"] for r in query("SELECT kind,count(*) n FROM assets GROUP BY kind")}
    for key,label in [("documents","知识文档"),("images","病害图片"),("uploads","巡检照片")]:
        n=counts.get(key,0)
        st.progress(n/max(1,sum(counts.values())),text=f"{label}　 {n}")
    st.page_link("pages/search.py",label="浏览全部素材",icon=":material/collections:")
a,b=st.columns(2)
with a.container(key="panel_activity"):
    st.subheader("近 14 天巡检与闭环趋势")
    days=[str(today-timedelta(days=i)) for i in reversed(range(14))]
    vc=Counter(v["created"][:10] for v in visits)
    cc=Counter(e["created"][:10] for e in changes if e["action"]=="验收通过")
    import altair as alt
    points=[{"日期":day,"类型":label,"次数":counts[day]} for day in days for label,counts in [("巡检",vc),("验收通过",cc)]]
    chart=alt.Chart(alt.Data(values=points)).mark_line(point=True).encode(
        x=alt.X("日期:T",axis=alt.Axis(format="%m/%d",tickCount=5),title=None),
        y=alt.Y("次数:Q",scale=alt.Scale(domainMin=0,domainMax=max(1,max(r["次数"] for r in points))),
                axis=alt.Axis(tickMinStep=1),title=None),
        color=alt.Color("类型:N",scale=alt.Scale(range=["#007e87","#d78b2e"]),legend=alt.Legend(orient="bottom",title=None)),
        tooltip=["日期:T","类型:N","次数:Q"]).properties(height=166)
    st.altair_chart(chart,width="stretch")
with b.container(key="panel_types"):
    st.subheader("病害分类分布")
    mode=st.radio("统计范围",["病害台账","图片标注"],horizontal=True,label_visibility="collapsed")
    counts=Counter(d["category"] for d in defects) if mode=="病害台账" else Counter(
        r["category"] for r in query("SELECT category FROM assets WHERE kind!='documents'"))
    if counts:
        st.bar_chart([{"分类":k,"数量":v} for k,v in counts.most_common(10)],x="分类",y="数量",color="#04888c",height=185)
    else:
        st.caption("当前范围没有分类记录。")




