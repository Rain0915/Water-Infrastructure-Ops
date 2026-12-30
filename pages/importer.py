from services.login import guard
guard()
import streamlit as st
from services import access,batch
from services.catalog import STRUCTURES

account=access.current(st.session_state.identity)
if not account or account["role"]!=access.ADMIN:
    st.stop()
st.title("批量导入与检查")
st.download_button("下载 Excel 双表模板",batch.template(),"工程和任务导入模板.xlsx")
st.caption("保留两张表及原表头。前四列必填，日期格式 YYYY-MM-DD。已有工程只填任务表。")
st.caption("工程类型可选 "+ "、".join(STRUCTURES))
file=st.file_uploader("选择 Excel 文件",type=["xlsx"])
if file:
    try:
        rows,errors=batch.process(file.getvalue())
        for title,values in rows.items():
            if values:
                st.subheader(f"{title} · {len(values)} 条")
                st.dataframe([dict(zip(batch.HEADERS[title],v)) for _,v in values],hide_index=True)
        if not errors and st.button("确认整批导入",type="primary"):
            rows,errors=batch.process(file.getvalue(),True)
            if not errors:
                access.audit(account["name"],"批量导入",str({k:len(v) for k,v in rows.items()}))
                st.success("已导入工程和任务，可在巡检与运维中查看。")
        if errors:
            st.error("校验未通过，未导入任何记录。")
            st.text("\n".join(errors))
    except ValueError as exc:
        st.error(str(exc))
st.subheader("数据质量检查")
if st.button("检查素材与台账"):
    issues=batch.issues()
    if issues:
        st.dataframe(issues,hide_index=True,width="stretch")
    else:
        st.success("当前检查项未发现异常。")

