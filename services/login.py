import time
import streamlit as st
from services import access


def gate():
    session=st.session_state.get("identity",{})
    account=access.current(session)
    if session and (not account or time.time()-session["last"]>access.settings()["timeout"]*60):
        st.session_state.clear()
        st.warning("会话已失效，请重新登录。")
        account=None
    if account:
        session["last"]=time.time()
        return account
    first=not access.users()
    with st.container(key="panel_signin",width=510):
        st.title("水利工程运维")
        st.subheader("首次使用 · 创建管理员" if first else "账号登录")
        if first:
            st.caption("本机尚无账号，请设置管理员用户名和 12–128 位密码。")
        with st.form("signin",clear_on_submit=True):
            name=st.text_input("用户名",max_chars=40)
            password=st.text_input("密码",type="password",max_chars=128)
            confirm=st.text_input("确认密码",type="password") if first else None
            if st.form_submit_button("创建管理员并登录" if first else "登录",type="primary"):
                try:
                    if first:
                        if password!=confirm:
                            raise ValueError("两次输入的密码不同。")
                        access.save_user(name.strip(),name,access.ADMIN,[],password,create=True,first=True)
                    account=access.authenticate(name,password)
                    if not account:
                        raise ValueError("登录失败，请核对账号状态及密码。连续五次错误将锁定五分钟。")
                    st.session_state.identity=dict(account,last=time.time())
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
    st.stop()


def logout_control(account):
    st.sidebar.caption(f"{account['name']} · {account['role']} · V0.9 · 10.1")
    def end():
        access.audit(account["name"],"退出登录")
        st.session_state.clear()
    st.sidebar.button("退出登录",key="logout_action",icon=":material/logout:",on_click=end)

def guard(admin=True):
    """Validate identity even when a page is executed directly."""
    account=gate()
    if admin and account["role"]!=access.ADMIN:
        st.error("当前账号没有此页面的访问权限。")
        st.stop()
    return account


