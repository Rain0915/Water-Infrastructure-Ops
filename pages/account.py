from services.login import guard
guard(admin=False)
from datetime import date,timedelta
import streamlit as st
from services import access, operations as ops

account=access.current(st.session_state.identity)
if not account:
    st.stop()
st.title("到期提醒与密码")
days=access.settings()["notice"]
st.caption(f"按授权工程显示逾期、今天及未来 {days} 天到期的事项，打开页面时更新。")
rows=[]
today=date.today()
for p in access.projects(account):
    tasks,_,defects,_=ops.snapshot(p["id"])
    for r in tasks+defects:
        left=(date.fromisoformat(r["due"])-today).days
        if left<=days and r["status"] not in ["已闭环","已完成"]:
            rows.append({"期限":r["due"],"提醒":f"逾期 {-left} 天" if left<0 else "今日到期" if not left else f"剩余 {left} 天",
                         "工程":p["name"],"事项":r.get("title") or r.get("category"),"负责人":r["owner"],"进度":r["status"]})
if rows:
    st.dataframe(sorted(rows,key=lambda r:r["期限"]),width="stretch",hide_index=True)
else:
    st.success("暂无需提醒的事项。")
st.subheader("修改个人密码")
with st.form("password",clear_on_submit=True):
    old=st.text_input("当前密码",type="password")
    password=st.text_input("新密码（12–128 个字符）",type="password")
    again=st.text_input("确认新密码",type="password")
    if st.form_submit_button("保存并重新登录"):
        try:
            if password!=again:
                raise ValueError("两次输入的密码不同。")
            access.change_password(account,old,password)
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.session_state.clear()
            st.rerun()

