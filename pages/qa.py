from services.login import guard
guard()
from uuid import uuid4

import streamlit as st
from database import db
from services import indexing, rag

st.title("智能问答")
errors = indexing.sync()
stats = db.query("""SELECT (SELECT count(*) FROM rag_docs WHERE total>0) docs,
    (SELECT count(*) FROM rag_docs WHERE total=0) empty,
    count(*) chunks, count(vector) vectors FROM chunks""")[0]
st.caption(f"可检索文档 {stats['docs']}  ·  原文片段 {stats['chunks']}  ·  已向量化 {stats['vectors']}")
if errors:
    st.warning("无法读取原件：" + "、".join(errors))
if stats["empty"]:
    st.warning(f"{stats['empty']} 份文档没有可提取文字，扫描件需先做 OCR。")
if not stats["chunks"]:
    st.info("请先在知识库管理导入带文字的 PDF、TXT 或 Markdown 文档。")
    st.page_link("pages/knowledge.py", label="前往导入文档", icon=":material/upload_file:")
elif stats["vectors"] < stats["chunks"]:
    st.caption("首次提问时自动构建本地向量索引，也可以现在构建。")
    if st.button("构建向量索引"):
        try:
            with st.spinner("正在本机处理文档…"):
                indexing.vectorize()
            st.rerun()
        except Exception as exc:
            st.warning(f"无法构建索引（{type(exc).__name__}），仍可使用关键词检索。")
from services import model_center
status=model_center.summary(st.session_state.identity,"RAG",st.session_state.get("model_keys",{}))
st.caption(f"问答模型 · {status}。当前仅检索本机资料，模型请求已锁定。")
st.page_link("pages/models.py",label="管理问答和图片模型",icon=":material/tune:")
enabled=False

threads = db.query("""SELECT thread,question FROM turns WHERE id IN
    (SELECT min(id) FROM turns GROUP BY thread) ORDER BY id DESC""")
titles = {r["thread"]:r["question"][:30] for r in threads}
if "active_chat" not in st.session_state:
    st.session_state.active_chat = uuid4().hex
a,b = st.columns([4,1])
if b.button("新对话"):
    st.session_state.active_chat = uuid4().hex
active = st.session_state.active_chat
titles.setdefault(active, "新对话")
thread = a.selectbox("本机对话历史", list(titles), index=list(titles).index(active),
                     format_func=lambda x: titles[x]+" · "+x[:4], label_visibility="collapsed")
if active != thread:
    st.session_state.active_chat = thread
    st.rerun()
st.caption("对话与引用原文保存在本机 SQLite 中。工程决策请核对原文并由专业人员复核。")
for turn in rag.history(thread):
    with st.chat_message("user"):
        st.text(turn["question"])
    with st.chat_message("assistant"):
        st.caption(turn["mode"] + (" · 模型回答" if turn["answer"] else " · 原文检索"))
        if turn["warning"]:
            st.warning(turn["warning"])
        if turn["answer"]:
            st.text(turn["answer"])
        for n, hit in enumerate(turn["hits"], 1):
            page = f"第 {hit['page']} 页 · " if hit["page"] else ""
            with st.expander(f"[{n}] {hit['name']} · {page}片段 {hit['seq']}",
                             expanded=not turn["answer"] and n == 1):
                st.text(hit["content"])
                st.caption(f"素材编号 #{hit['asset']}")
question = st.chat_input("输入问题，例如：坝体裂缝巡查应记录哪些信息？", max_chars=300,
                         disabled=not stats["chunks"])
if question and question.strip():
    with st.spinner("正在检索资料…" if not enabled else "正在检索并生成回答…"):
        rag.ask(thread, question.strip(), enabled)
    st.rerun()

