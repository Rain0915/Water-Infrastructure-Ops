from services.login import guard
guard(admin=False)
from collections import Counter
from datetime import date, timedelta

import streamlit as st
from database import db
from services import operations as ops
from services.catalog import CATEGORIES, LEVELS, STRUCTURES
from services.ops_report import picture
from services.exports import download

from services import access
from services.retrieval import save

account=access.current(st.session_state.identity)
if not account:
    st.stop()
admin=account["role"]==access.ADMIN
field=account["role"]==access.FIELD
config=access.settings()
ops.init()
st.title("巡检与运维")
if "ops_notice" in st.session_state:
    st.success(st.session_state.pop("ops_notice"))


def submit(label, fn, *args):
    if st.form_submit_button(label, type="primary"):
        try:
            if not access.current(account):
                raise ValueError("登录已失效。")
            number = fn(*args)
            access.audit(account["name"],args[1] if fn==ops.advance else label,f"工程 {args[0]} · 记录 {number}" if fn==ops.project else f"{p['name']} · #{number or args[0]}")
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.session_state.ops_notice = label + "成功" + (f" · #{number}" if number else "")
            st.rerun()


def grid(rows, fields, labels):
    if rows:
        st.dataframe([{label:r[k] for k,label in zip(fields.split(),labels.split())} for r in rows],
                     hide_index=True, width="stretch")
    else:
        st.caption("暂无记录")


projects = access.projects(account)
if admin:
    with st.expander("新建工程档案", expanded=not projects):
        with st.form("new_project", clear_on_submit=True):
            a,b = st.columns(2)
            name = a.text_input("工程名称")
            kind = b.selectbox("工程类型", STRUCTURES)
            site = a.text_input("工程地址")
            manager = b.text_input("工程负责人")
            notes = st.text_input("档案备注（选填）")
            submit("新建工程", ops.project, name, kind, site, manager, notes)
if not projects:
    st.info("先建立工程档案，再分配巡检任务。" if admin else "尚无授权工程，请联系管理员。")
    st.stop()

by_id = {r["id"]:r for r in projects}
if "project_target" in st.session_state:
    st.session_state.current_project = st.session_state.pop("project_target")
pid = st.selectbox("当前工程", list(by_id), format_func=lambda i: by_id[i]["name"], key="current_project")
if pid not in by_id:
    st.stop()
p = by_id[pid]
st.caption(f"{p['kind']}  /  {p['site']}  /  负责人 {p['manager']}")
tasks, visits, defects, changes = data = ops.snapshot(pid)
pending = [t for t in tasks if t["status"]!="已完成"]
opened = [d for d in defects if d["status"]!="已闭环"]
for col,label,n in zip(st.columns(4), ["未完成任务","巡检记录","未闭环病害","逾期未闭环"],
                       [len(pending),len(visits),len(opened),sum(d["late"] for d in opened)]):
    col.metric(label,n)

soon=[r for r in pending+opened if r["due"]<=str(date.today()+timedelta(days=config["notice"]))]
if soon:
    st.warning(f"本工程有 {len(soon)} 项待办已逾期或将在 {config['notice']} 天内到期，请查看运维看板。")
tabs=["运维看板","巡检任务","现场记录","病害台账","整改验收"]
if admin:
    tabs.append("工程档案")
page = st.radio("工作区", tabs,
                horizontal=True, label_visibility="collapsed")
photos = {r["id"]:r for r in db.query("""SELECT id,name,project,category,location,severity FROM assets
           WHERE kind='uploads' AND (project=? OR (? AND project='')) ORDER BY id DESC""",(p["name"],admin))}

def upload_link():
    if admin:
        st.page_link("pages/detection.py",label="上传巡检照片或查看复核报告",icon=":material/photo_camera:")
        return
    with st.expander("上传本工程巡检照片"):
        file=st.file_uploader("选择图片",type=["jpg","jpeg","png"],key=f"pic{pid}")
        if st.button("保存照片") and file:
            try:
                number=save(file.name,file.getvalue(),"uploads",project=p["name"],structure=p["kind"])
            except ValueError:
                st.error("图片不合规或内容重复。")
            else:
                access.audit(account["name"],"上传巡检照片",number)
                st.session_state.ops_notice=f"照片 #{number} 已保存"
                st.rerun()



def select_photo():
    return st.selectbox("关联巡检照片（选填，未归属照片将绑定当前工程）", [None,*photos],
                        format_func=lambda i: f"#{i} · {photos[i]['name']} · {photos[i]['category']}" if i else "不关联")


if page == "工程档案":
    with st.form(f"project{pid}"):
        kind = st.selectbox("类型", STRUCTURES, index=STRUCTURES.index(p["kind"]))
        site = st.text_input("地址",p["site"])
        manager = st.text_input("负责人",p["manager"])
        notes = st.text_area("备注",p["notes"])
        submit("更新档案",ops.project,p["name"],kind,site,manager,notes,pid)
    grid(projects,"name kind site manager","工程 类型 地址 负责人")

elif page == "运维看板":
    a,b = st.columns(2)
    a.subheader("整改进度")
    a.progress((len(defects)-len(opened))/len(defects) if defects else 0,
               text=f"已闭环 {len(defects)-len(opened)} / {len(defects)} 项")
    a.caption(f"待验收 {sum(d['status']=='待验收' for d in defects)} 项 · 逾期任务 {sum(t['late'] for t in tasks)} 项")
    with a:
        download(p,data)
    a.caption("Excel 按业务分表，其他格式包含关联缩略图。")
    b.subheader("病害分布")
    if defects:
        b.bar_chart([{"病害":k,"数量":v} for k,v in Counter(d["category"] for d in defects).items()], x="病害",y="数量",color="#008a98",height=200)
    else:
        b.caption("登记病害后显示分类统计")
    st.subheader("待办事项")
    todo = [dict(r, item=r["title"] if "title" in r else r["location"]+" · "+r["category"],
                 flag="已逾期" if r["late"] else ("即将到期" if r["due"]<=str(date.today()+timedelta(days=config["notice"])) else "期限内")) for r in pending+opened]
    grid(sorted(todo,key=lambda r:r["due"]),"item owner due status flag","事项 负责人 截止日 状态 时限")

elif page == "巡检任务":
    if admin:
        with st.form(f"task{pid}",clear_on_submit=True):
            title = st.text_input("任务名称")
            a,b = st.columns(2)
            owner = a.text_input("指派巡检人")
            due = b.date_input("巡检截止日",date.today())
            instructions = st.text_area("巡检要求（选填）")
            submit("分配任务",ops.task,pid,title,owner,due,instructions)
    grid(tasks,"id title owner due instructions status","编号 任务 巡检人 截止日 要求 状态")

elif page == "现场记录":
    upload_link()
    if pending and (field or admin):
        choices = {t["id"]:t for t in pending}
        tid = st.selectbox("待执行任务", list(choices),format_func=lambda i:f"#{i} · {choices[i]['title']}")
        st.text(choices[tid]["instructions"] or "未填写巡检要求")
        with st.form(f"visit{tid}_{len(visits)}"):
            inspector = st.text_input("现场巡检人",choices[tid]["owner"]) if admin else account["name"]
            summary = st.text_area("现场情况")
            photo = select_photo()
            finish = st.checkbox("本次记录后完成该巡检任务")
            submit("保存巡检记录",ops.visit,tid,inspector,summary,photo,finish)
    elif not pending:
        st.info("暂无待执行任务。请先在「巡检任务」分配任务。")
    grid(visits,"id task created inspector summary photo","编号 任务号 记录时间 巡检人 现场情况 照片号")

elif page == "病害台账":
    if visits and (admin or field):
        with st.expander("从现场记录登记病害",expanded=not defects):
            source = {v["id"]:v for v in visits}
            vid = st.selectbox("巡检记录",list(source),format_func=lambda i:f"#{i} · {source[i]['summary'][:60]}")
            meta = photos.get(source[vid]["photo"],{})
            with st.form(f"defect{vid}_{len(defects)}"):
                a,b,c = st.columns(3)
                location = a.text_input("病害部位",meta.get("location",""))
                category = b.selectbox("病害分类",list(dict.fromkeys([meta.get("category") or "未分类",*CATEGORIES])),accept_new_options=True)
                level = c.selectbox("程度",list(dict.fromkeys([meta.get("severity") or "未评估",*LEVELS])))
                owner = a.text_input("整改责任人")
                due = b.date_input("整改期限",date.today()+timedelta(days=config["deadline"]))
                note = st.text_area("病害描述与整改要求")
                submit("登记病害",ops.defect,vid,location,category,level,owner,due,note)
    elif not visits:
        st.info("请先填写现场记录。")
    if st.button("工程空间与监测",icon=":material/map:"):
        st.session_state.geo_target=pid
        st.switch_page("pages/spatial.py")
    if st.button("匹配条文与案例",icon=":material/hub:"):
        st.session_state.kb_target=pid
        st.switch_page("pages/expertise.py")
    state = st.selectbox("处理状态",["全部",*ops.STEPS])
    grid([d for d in defects if state in ("全部",d["status"])],
         "id visit location category severity owner due status","编号 记录号 部位 病害 程度 责任人 期限 状态")

elif not defects:
    st.info("请先在病害台账登记病害。")
else:
    items = {d["id"]:d for d in defects}
    did = st.selectbox("选择病害",list(items),format_func=lambda i:
        f"#{i} · {items[i]['location']} / {items[i]['category']} · {items[i]['status']}")
    d = items[did]
    events = [e for e in changes if e["defect"]==did]
    st.caption(f"整改责任人 {d['owner']} · 截止 {d['due']} · {d['severity']}")
    grid(events,"created action actor note photo","时间 处理环节 经办人 意见与措施 照片号")
    if ops.STEPS[d["status"]] and (admin or (field and d["status"]!="待验收") or (not field and d["status"]=="待验收")):
        upload_link()
        with st.form(f"progress{did}_{events[0]['id']}"):
            action = st.radio("本次操作",list(ops.STEPS[d["status"]]),horizontal=True)
            actor = st.text_input("经办人") if admin else account["name"]
            note = st.text_area("整改措施或验收意见")
            photo = select_photo()
            submit("提交处理记录",ops.advance,did,action,actor,note,photo,events[0]["id"])
    images = {e["id"]:e for e in reversed(events) if e["photo"]}
    if images:
        st.subheader("历史影像对照")
        for index,col in enumerate(st.columns(2)):
            key = col.selectbox(["较早记录","较新记录"][index],list(images),index=0 if not index else len(images)-1,
                                format_func=lambda i:f"#{i} · {images[i]['action']} · {images[i]['created']}")
            img = picture(images[key]["photo"])
            if img:
                col.image(img,width="stretch")
            else:
                col.warning("照片原件不可用")






