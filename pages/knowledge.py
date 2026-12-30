from services.login import guard
guard()
from services import access
import streamlit as st
from services.forms import fields
from services.retrieval import save

st.title("知识库管理")
st.page_link("pages/intake.py",label="按工程批量建库 · 照片与文档逐项标注",icon=":material/library_add:")
st.caption("同批文件共用以下标注。入库后可在素材检索中查看详情、编辑和导出。")
st.page_link("pages/search.py", label="查看与编辑已有素材", icon=":material/edit:")
doc = st.radio("导入类型", ["知识文档", "病害图片"], horizontal=True) == "知识文档"
with st.form("docs" if doc else "photos"):
    files = st.file_uploader("批量导入 · 每个文件不超过 20 MB",
                             type=["pdf","txt","md"] if doc else ["png","jpg","jpeg"],
                             accept_multiple_files=True)
    values = fields(doc)
    if st.form_submit_button("导入素材", type="primary"):
        if not files:
            st.warning("请先选择文件")
        for file in files:
            try:
                number = save(file.name, file.getvalue(), "documents" if doc else "images", **values)
                access.audit(st.session_state.identity["name"],"导入素材",number)
                st.success(f"已入库 #{number} · {file.name}")
            except ValueError as e:
                st.warning(f"{file.name} · {e}")


