from services.login import guard
guard()
from services import access
import streamlit as st
from database import db
from services.catalog import export_csv
from PIL import Image, ImageOps
from services.forms import fields
from services.retrieval import KINDS, edit, search

st.title("素材检索")
if st.session_state.pop("edited", False):
    st.success("素材已更新。当前筛选条件可能会隐藏修改后的记录。")


@st.dialog("素材详情与编辑", width="large")
def detail(row):
    guard()
    path = db.ROOT / row["path"]
    doc = row["kind"] == "documents"
    st.text(f"#{row['id']} · {row['name']} · {row['created']}")
    if not path.is_file():
        st.warning("找不到原件，请检查本地数据目录。")
    else:
        if not doc:
            st.image(str(path), width=480)
        st.download_button("下载原件", path.read_bytes(), row["name"])
    if doc:
        preview = db.query("SELECT substr(body,1,1200) AS text FROM assets WHERE id=?", (row["id"],))
        st.text(preview[0]["text"] or "暂无可提取文字，扫描件尚未接入 OCR。")
    with st.form(f"edit{row['id']}"):
        values = fields(doc, row)
        if st.form_submit_button("保存修改", type="primary"):
            edit(row["id"], **values)
            access.audit(st.session_state.identity["name"],"编辑素材",row["id"])
            st.session_state.edited = True
            st.rerun()


a, b = st.columns([3, 1])
keyword = a.text_input("关键词", placeholder="工程名称、部位、标签、文件名或正文")
kind = b.selectbox("素材类型", ["", *KINDS], format_func=lambda k: KINDS.get(k, "全部类型"))
filters = {}
for col, key, label in zip(st.columns(4), ["project","structure","category","severity"],
                           ["工程名称","工程类型","病害分类","病害程度"]):
    options = [r[key] for r in db.query(f"SELECT DISTINCT {key} FROM assets WHERE {key}!='' ORDER BY {key}")]
    filters[key] = col.selectbox(label, ["", *options], format_func=lambda v: v or "全部")
rows = search(keyword, kind, **filters)
a, b, c = st.columns([2,1,1])
a.subheader(f"检索结果 · {len(rows)} 条")
if not rows:
    st.info("暂无匹配素材，可调整筛选条件或前往知识库管理导入文件。")
    st.stop()
page = b.selectbox("页码", range(1, (len(rows)+8)//9+1), label_visibility="collapsed",
                   format_func=lambda n: f"第 {n} 页")
c.download_button("导出全部匹配记录", export_csv(rows), "素材台账.csv", "text/csv")
cols = st.columns(3)
for i, row in enumerate(rows[(page-1)*9:page*9]):
    with cols[i%3].container(key=f"panel_card{row['id']}"):
        st.caption(f"#{row['id']}  ·  {KINDS[row['kind']]}  ·  {row['created'][:10]}")
        if row["kind"] != "documents":
            if (db.ROOT / row["path"]).is_file():
                with Image.open(db.ROOT / row["path"]) as source:
                    source.thumbnail((640,960))
                    st.image(ImageOps.exif_transpose(source), width="stretch")
            st.text(f"{row['category']}  ·  {row['severity'] or '未评估'}")
        else:
            st.caption(f"已提取 {row['chars']} 字符")
        st.text(row["name"])
        st.caption(" / ".join(filter(None, [row["project"], row["structure"], row["location"]])) or "暂未关联工程")
        if row["tags"]:
            st.text(row["tags"])
        if st.button("详情与编辑", key=f"open{row['id']}"):
            detail(row)




