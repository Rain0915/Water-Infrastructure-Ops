from collections import Counter
from datetime import datetime, date


import altair as alt
import streamlit as st

from database import db
from services import access, spatial, site_map
from services.login import guard

account=guard(admin=False)
admin=account["role"]==access.ADMIN
writer=account["role"]!=access.REVIEW
spatial.init()
st.title("工程空间与监测")
st.caption("工程定位　 /　 建筑物与桩号　 /　 病害量测　 /　 处置依据")
projects={p["id"]:p for p in access.projects(account)}
if not projects:
    st.info("请先建立工程档案。" if admin else "暂无授权工程。")
    st.page_link("pages/operations.py",label="巡检与运维")
    st.stop()
if "geo_target" in st.session_state:
    st.session_state.geo_project=st.session_state.pop("geo_target")
pid=st.selectbox("当前工程",list(projects),format_func=lambda n:projects[n]["name"],key="geo_project")
if pid not in projects:
    st.stop()
project=spatial.Project(account,pid)
site=project.site()
units=project.units()
defects=project.defects()
observations=project.readings()
if "geo_notice" in st.session_state:
    st.success(st.session_state.pop("geo_notice"))


def submit(label,fn,*args):
    if st.form_submit_button(label,type="primary"):
        try:
            fn(*args)
        except ValueError as error:
            st.error(str(error))
        else:
            st.session_state.geo_notice=label+"成功"
            st.rerun()


def text(v):
    return "" if v is None else str(v)


def coords(row):
    a,b=st.columns(2)
    return (a.text_input("经度（WGS84）",text(row.get("lon"))),
            b.text_input("纬度（WGS84）",text(row.get("lat"))))


def path(uid):
    return units[uid]["path"] if uid in units else "未关联"


def table(rows):
    if rows:
        st.dataframe(rows,hide_index=True,width="stretch")
    else:
        st.caption("暂无记录")


active=[d for d in defects.values() if d["status"]!="已闭环"]
located=sum(d["lon"] is not None for d in defects.values())
monitored={r["defect"] for r in observations}
for col,label,value in zip(st.columns(4),["建筑物","已定位病害","已量测病害","未闭环病害"],
    [sum(u["depth"]==0 for u in units.values()),f"{located} / {len(defects)}",len(monitored),len(active)]):
    col.metric(label,value)
view=st.radio("工作区",["空间地图","建筑物与桩号","病害定位","量测趋势","规范与案例","健康看板"],
              horizontal=True,key=f"geo_mode{pid}",label_visibility="collapsed")

if view=="空间地图":
    points=site_map.features(project.name,site,units,defects)
    st.caption("● 深蓝 · 工程中心　　● 蓝色 · 建筑物及部位　　● 橙色 · 未闭环病害　　● 绿色 · 已闭环病害")
    options=["工程","建筑物及部位","未闭环","已闭环"]
    layers=st.multiselect("显示图层",options,default=options,key=f"layers{pid}")
    selected=[f for f in points if f["properties"]["类型"] in layers]
    if selected or site.get("bounds"):
        st.iframe(site_map.canvas(selected,site),height=402,alt="工程坐标图")
        st.caption("离线局部经纬网 · 仅供点位浏览。底图范围与坐标需自行核对，不能代替测绘成果。")
        if selected:
            st.download_button("导出可见点位 · GeoJSON",site_map.geojson(selected),
                               f"工程{pid}_空间点位.geojson","application/geo+json")
            with st.expander("点位明细"):
                table([{**f["properties"],"经度":f["geometry"]["coordinates"][0],
                        "纬度":f["geometry"]["coordinates"][1]} for f in selected])
    else:
        st.info("暂无可显示的坐标。请检查图层选择，或先设置工程中心坐标。")
    if admin:
        with st.expander("设置工程中心",expanded=site.get("lon") is None):
            with st.form(f"center{pid}"):
                x,y=coords(site)
                submit("保存中心坐标",project.set_site,x,y)
        with st.expander("设置本地底图"):
            st.caption("使用正北朝上的经纬度正射图，输入覆盖范围的四条边界。上传后以压缩预览图保存，替换当前底图。")
            with st.form(f"map{pid}"):
                img=st.file_uploader("场地图 · JPG 或 PNG",type=["jpg","jpeg","png"])
                bounds=[col.text_input(label) for col,label in zip(st.columns(4),["西界经度","南界纬度","东界经度","北界纬度"])]
                submit("保存底图",project.basemap,img.getvalue() if img else b"",*bounds)

elif view=="建筑物与桩号":
    st.caption("建筑物 → 分区 → 部位 → 构件。桩号从小到大填写，子级留空时继承上级范围。")
    table([{"层级":spatial.LEVELS[u["depth"]],"完整路径":u["path"],"类型":u["kind"],
            "起桩":spatial.station(u["start_mm"]),"止桩":spatial.station(u["end_mm"]),
            "经度":u["lon"],"纬度":u["lat"]} for u in units.values()])
    if admin:
        parent=st.selectbox("上级节点",[None,*[i for i,u in units.items() if u["depth"]<3]],
                            format_func=lambda i:path(i) if i else "工程根节点",key=f"parent{pid}")
        level=spatial.LEVELS[units[parent]["depth"]+1 if parent else 0]
        with st.form(f"unit{pid}_{parent}",clear_on_submit=True):
            a,b=st.columns(2)
            name=a.text_input(level+"名称")
            kind=b.text_input("类型或结构形式（选填）")
            start=a.text_input("起桩（选填）",placeholder="K0+000")
            end=b.text_input("止桩（选填）",placeholder="K1+250.500")
            st.caption("坐标可同时留空。")
            x,y=coords({})
            submit("添加"+level,project.add_unit,parent,name,kind,start,end,x,y)

elif view=="健康看板":
    st.download_button("导出工程监测台账 · Excel",lambda:spatial.workbook(project),f"工程{pid}_监测台账.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.caption("依据台账状态和人工标注统计。未计算安全等级或健康评分。")
    closed=len(defects)-len(active)
    late=sum(d["due"]<str(date.today()) for d in active)
    a,b,c=st.columns(3)
    a.metric("闭环率",f"{closed/len(defects):.1%}" if defects else "暂无数据")
    b.metric("逾期未闭环",late)
    c.metric("未闭环且无量测",sum(d["id"] not in monitored for d in active))
    if defects:
        a,b=st.columns(2)
        for col,label,field in [(a,"病害程度","severity"),(b,"处置状态","status")]:
            col.subheader(label)
            counts=Counter(d[field] for d in defects.values())
            col.bar_chart([{"标签":k,"数量":n} for k,n in counts.items()],x="标签",y="数量",height=200,color="#007f84")
        st.subheader("部位与重点跟进事项")
        table([{"病害":d["id"],"部位":path(d["unit"]),"桩号":spatial.station(d["station"]),"分类":d["category"],
                "程度":d["severity"],"期限":d["due"],"状态":d["status"],"量测":"已有" if d["id"] in monitored else "待补充"}
               for d in sorted(active,key=lambda d:d["due"])])
    else:
        st.info("工程暂无病害记录。")

else:
    if not defects:
        st.info("请先从巡检与运维的现场记录登记病害。")
        st.page_link("pages/operations.py",label="进入巡检与运维")
        st.stop()
    did=st.selectbox("选择病害",list(defects),key=f"geo_defect{pid}",
        format_func=lambda i:f"#{i} · {defects[i]['location']} · {defects[i]['category']} · {defects[i]['status']}")
    d=defects[did]
    st.text(f"{path(d['unit'])}　{spatial.station(d['station'])}　/　{d['severity']}　/　整改人 {d['owner']}")
    if view=="病害定位":
        if not units:
            st.info("请先由管理员在「建筑物与桩号」建立节点。")
        elif writer:
            with st.form(f"location{did}"):
                opts=list(units)
                uid=st.selectbox("关联部位",opts,index=opts.index(d["unit"]) if d["unit"] in units else 0,format_func=path)
                a,b=st.columns(2)
                stake=a.text_input("桩号（选填）",spatial.station(d["station"]))
                height=b.text_input("高程（m，选填）",text(d["elevation"]))
                st.caption("缺少实测坐标时请同时留空。高程基准可在备注注明。")
                x,y=coords(d)
                note=st.text_input("定位备注",d["note"] or "")
                submit("保存病害位置",project.locate,did,uid,stake,x,y,height,note)
        table([{"编号":i,"工程部位":path(v["unit"]),"桩号":spatial.station(v["station"]),"经度":v["lon"],
                "纬度":v["lat"],"高程 m":v["elevation"],"备注":v["note"]} for i,v in defects.items()])
    elif view=="量测趋势":
        rows=[r for r in observations if r["defect"]==did]
        if writer:
            with st.expander("新增量测",expanded=not rows):
                with st.form(f"reading{did}_{len(rows)}"):
                    a,b=st.columns(2)
                    point=a.text_input("测点编号",placeholder="例如 CJ-01")
                    metric=b.selectbox("量测指标",list(spatial.METRICS),format_func=lambda m:f"{m}（{spatial.METRICS[m]}）")
                    day=a.date_input("量测日期",date.today(),max_value=date.today())
                    clock=b.time_input("量测时间",datetime.now().time().replace(second=0,microsecond=0),step=60)
                    value=a.text_input("实测值（单位见指标）")
                    note=b.text_input("量测说明（仪器、基准、方向等）")
                    submit("保存量测",project.measure,did,point,metric,datetime.combine(day,clock),value,note)
        if rows:
            series=list(dict.fromkeys((r["point"],r["metric"]) for r in rows))
            point,metric=st.selectbox("选择测点与指标",series,format_func=lambda s:" · ".join(s),key=f"series{did}")
            unit=spatial.METRICS[metric]
            entries=[r for r in rows if (r["point"],r["metric"])==(point,metric)]
            first,last=entries[0]["value"],entries[-1]["value"]
            a,b,c=st.columns(3)
            a.metric("最新实测值",f"{last:g} {unit}")
            b.metric("较首次变化",f"{last-first:+.6g} {unit}" if len(entries)>1 else "待复测")
            c.metric("量测次数",len(entries))
            if len(entries)>1:
                points=[{"时间":r["measured"].replace(" ","T"),"数值":r["value"]} for r in entries]
                chart=alt.Chart(alt.Data(values=points)).mark_line(point=True,color="#007f84").encode(
                    x=alt.X("时间:T",axis=alt.Axis(format="%m-%d %H:%M")),
                    y=alt.Y("数值:Q",title=f"{metric} ({unit})",scale=alt.Scale(zero=False)),
                    tooltip=[alt.Tooltip("时间:T",format="%Y-%m-%d %H:%M"),"数值:Q"]).properties(height=250)
                st.altair_chart(chart,width="stretch")
            table([{"时间":r["measured"],"实测值":r["value"],"单位":unit,"记录人":r["actor"],"说明":r["note"]} for r in reversed(entries)])
        else:
            st.caption("暂无实测数据。同一测点同一指标至少需要两次记录才能绘制趋势。")
    else:
        candidates=project.candidates(did)
        if writer and candidates:
            with st.form(f"reference{did}"):
                kind,target=st.selectbox("关联资料或案例",list(candidates),format_func=lambda k:k[0]+" · "+candidates[k])
                note=st.text_area("条款号、页码或案例适用说明")
                submit("添加关联",project.link,did,kind,target,note)
        if not candidates:
            st.info("可关联本工程文档、病害图片或已闭环的其他病害。资料的工程名称须与工程档案一致。")
        for item in project.links(did):
            with st.container(border=True):
                st.text(item["kind"]+" · "+item["title"])
                st.text(item["note"] or "未填写说明")
                if item["kind"]=="处置案例":
                    table([{"时间":r["created"],"环节":r["action"],"措施或验收意见":r["note"]} for r in
                           db.query("SELECT * FROM changes WHERE defect=? ORDER BY id",(item["target"],))])
                else:
                    file=db.query("SELECT name,path FROM assets WHERE id=? AND project=?",(item["target"],project.name))
                    if file and (db.ROOT/file[0]["path"]).is_file():
                        st.download_button("下载关联原件",(db.ROOT/file[0]["path"]).read_bytes(),file[0]["name"],key=f"ref{item['id']}")
                    else:
                        st.warning("关联原件不可用。")

