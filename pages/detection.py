from services.login import guard
guard()
from services import access
import streamlit as st

from database import db
from services import image_ai, inspection
from services.catalog import CATEGORIES, LEVELS, thumbnail
from services.forms import fields
from services.retrieval import save

st.title("AI 病害识图")
st.caption("巡检照片  /  图片检查  /  案例对照  /  人工复核与报告")
photos = db.query("SELECT id,name,project FROM assets WHERE kind='uploads' ORDER BY id DESC")
with st.expander("新增巡检照片 · JPG / PNG · 20 MB 以内", expanded=not photos):
    photo = st.file_uploader("选择巡检图片", type=["jpg", "jpeg", "png"])
    if photo:
        raw = photo.getvalue()
        try:
            size, preview = image_ai.prepare(raw)
        except ValueError as error:
            st.error(str(error))
        else:
            left,right = st.columns(2)
            left.image(preview, width="stretch")
            right.text(image_ai.quality(size, preview)["提示"])
            with st.form("inspection_" + photo.file_id):
                values = fields()
                if st.form_submit_button("保存并开始分析", type="primary"):
                    try:
                        st.session_state.selected_inspection = save(photo.name, raw, "uploads", **values)
                        access.audit(st.session_state.identity["name"],"保存巡检照片",st.session_state.selected_inspection)
                        st.rerun()
                    except ValueError as error:
                        st.warning(str(error))

if not photos:
    st.info("保存第一张巡检照片后，可检查照片质量、对照病害图库并生成复核报告。")
    st.stop()

labels = {p["id"]: f"#{p['id']}  {p['name']}  ·  {p['project'] or '未关联工程'}" for p in photos}
asset = st.selectbox("选择巡检记录", list(labels), key="selected_inspection", format_func=labels.get)
try:
    image, data = inspection.inspect(asset)
except (OSError, ValueError, LookupError):
    st.error("无法读取巡检原件，请检查数据目录。")
    st.stop()
row = data["photo"]
left, right = st.columns([3,2])
left.image(image, width="stretch")
with right:
    st.subheader("照片检查")
    st.text(" / ".join(filter(None, [row["project"],row["structure"],row["location"]])) or "未填写工程信息")
    for key,value in data["quality"].items():
        st.text(f"{key} · {value}")
    st.caption("亮度和对比度按 0–255 灰度计算，仅反映成像情况。")
    st.text(f"当前人工标注 · {row['category']} / {row['severity'] or '未评估'}")
    if row["notes"]:
        st.text(row["notes"])

from services import model_center
st.subheader("病害图片分类")
status=model_center.summary(st.session_state.identity,"VISION",st.session_state.get("model_keys",{}))
st.info(f"图片模型 · {status}。尚未开放真实识别，可继续对照案例和人工复核。")
st.page_link("pages/models.py",label="管理问答和图片模型",icon=":material/tune:")
ai=None

st.subheader("外观相近案例")
st.caption("按颜色与明暗结构距离从小到大展示最多 3 张病害图片。外观相似不能确认病害类别。")
if data["skipped"]:
    st.warning(f"跳过 {data['skipped']} 张无法读取的图片。")
if not data["cases"]:
    st.info("暂无可对照的不同图片，请在知识库管理中导入病害图片。")
    st.page_link("pages/knowledge.py", label="管理病害图库")
else:
    for col,case in zip(st.columns(3), data["cases"]):
        with col.container(border=True):
            st.image(thumbnail(case["path"]), width="stretch")
            st.text(f"#{case['id']} · {case['name']}")
            st.text("人工分类 · " + case["category"])
            st.caption(f"{case['project']}  {case['tags']}  ·  距离 {case['distance']}")

st.subheader("人工复核")
history = inspection.records(asset)
with st.form(f"review_{asset}_{len(history)}"):
    a,b,c = st.columns(3)
    reviewer = a.text_input("复核人")
    categories = list(dict.fromkeys([row["category"], "无法判断", "未见明显异常", *CATEGORIES]))
    category = b.selectbox("复核分类", categories, accept_new_options=True)
    severity = c.selectbox("复核程度", list(dict.fromkeys([row["severity"] or "未评估",*LEVELS])))
    opinion = st.text_area("复核意见与后续安排")
    st.caption("提交后更新巡检素材的分类与程度，保留每次复核快照。")
    if st.form_submit_button("保存复核并生成报告", type="primary"):
        try:
            inspection.review(data, ai, reviewer, category, severity, opinion)
            access.audit(st.session_state.identity["name"],"复核照片",asset)
            st.rerun()
        except ValueError as error:
            st.error(str(error))

if history:
    st.subheader("复核记录与报告")
    by_id = {r["id"]:r for r in history}
    selected = st.selectbox("报告版本", list(by_id), key=f"version_{asset}_{len(history)}",
                            format_func=lambda n:f"#{n} · {by_id[n]['created']} · {by_id[n]['reviewer']}")
    record = by_id[selected]
    st.text(f"{record['category']} / {record['severity']} · {record['opinion']}")
    st.download_button("下载图文报告 · HTML", inspection.report(record, image),
                       f"巡检复核_{asset}_{selected}.html", "text/html")
    st.caption("下载后可离线查看，使用浏览器打印功能可另存为 PDF。")

