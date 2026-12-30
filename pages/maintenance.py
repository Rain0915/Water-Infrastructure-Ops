from services.login import guard
guard()
import sqlite3
import streamlit as st
from database import db
from services import backup, access
actor=st.session_state.identity['name']

st.title("备份与恢复")
st.caption("仅限本机使用。操作前请暂停其他窗口与 API 的写入。")
if "recovered" in st.session_state:
    st.success("恢复完成。恢复前数据已保存为 "+st.session_state.pop("recovered"))
with st.container(key="panel_snapshot"):
    st.subheader("创建本地备份")
    st.text(str(backup.directory()))
    st.caption("保存全部业务表、问答历史、向量索引及数据库引用的文档和图片。账号、权限、参数、日志、密钥、模型和程序不包含在内。")
    if st.button("立即备份",type="primary",icon=":material/backup:"):
        try:
            with st.spinner("正在复制和校验文件…"):
                name=backup.snapshot()
            access.audit(actor,"创建备份",name)
            st.success(f"备份完成 · {name}")
        except (OSError,ValueError,sqlite3.Error) as error:
            st.error(str(error))
names=backup.available()
with st.container(key="panel_restore"):
    st.subheader("恢复历史版本")
    if not names:
        st.info("尚未建立本地备份。建议定期把备份目录复制到其他磁盘。")
    else:
        selected=st.selectbox("本机备份（日期-时间-编号）",names)
        st.warning("恢复将替换当前数据库。系统会先备份当前状态，保留已有原件。请仅使用自己创建的可信备份。")
        confirm=st.text_input("输入所选备份编号的最后 8 位以确认",key=selected)
        if st.button("恢复所选版本",disabled=confirm!=selected[-8:]):
            try:
                with st.spinner("正在校验和恢复…"):
                    previous=backup.restore(selected)
                access.audit(actor,"恢复备份",selected)
                identity=st.session_state.identity
                st.session_state.clear()
                st.session_state.identity=identity
                st.session_state.recovered=previous
                st.rerun()
            except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as error:
                st.error(str(error))

