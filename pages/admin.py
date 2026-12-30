from services.login import guard
guard()
import streamlit as st
from services import access
from database import db

actor=access.current(st.session_state.identity)
if not actor or actor["role"]!=access.ADMIN:
    st.stop()
name=actor["name"]
st.title("账号与参数")
if st.session_state.pop("saved_admin",False):
    st.success("已保存。账号权限变更后，相关用户需重新登录。")
tab=st.radio("管理内容",["账号与授权","系统参数","操作日志"],horizontal=True)
if tab=="账号与授权":
    people={u["name"]:u for u in access.users()}
    st.dataframe([{"账号":k,"角色":v["role"],"状态":"启用" if v["enabled"] else "停用",
                   "工程":"全部" if v["role"]==access.ADMIN else "、".join(v["scope"])} for k,v in people.items()],
                 hide_index=True,width="stretch")
    choice=st.selectbox("新增或维护账号",[None,*people],format_func=lambda x:x or "＋ 新建账号")
    old=people.get(choice,{})
    projects=[r["name"] for r in db.query("SELECT name FROM projects")]
    with st.form("user_"+str(choice),clear_on_submit=True):
        username=choice or st.text_input("用户名（2–40 个字符）")
        role=st.selectbox("角色",access.ROLES,index=access.ROLES.index(old.get("role",access.FIELD)))
        scope=st.multiselect("授权工程（管理员默认全部）",projects,default=[p for p in old.get("scope",[]) if p in projects])
        enabled=st.checkbox("启用账号",value=old.get("enabled",True))
        password=st.text_input("初始密码或重置密码（修改时留空保留原密码）",type="password",max_chars=128)
        if st.form_submit_button("保存账号",type="primary"):
            try:
                access.save_user(name,username,role,scope,password,enabled,create=choice is None)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state.saved_admin=True
                st.rerun()
    st.caption("巡检员可记录现场情况、登记病害和提交整改。审核员可验收或退回。两者仅能查看授权工程及其报告。")
elif tab=="系统参数":
    config=access.settings()
    with st.form("settings"):
        notice=st.number_input("提前提醒天数（0 表示仅提醒今天和逾期）",0,60,config["notice"])
        deadline=st.number_input("新建病害默认整改天数",1,365,config["deadline"])
        timeout=st.number_input("会话空闲时限（分钟）",5,480,config["timeout"])
        if st.form_submit_button("保存参数"):
            access.configure(name,notice,deadline,timeout)
            st.success("参数已保存，已登记期限保持不变。")
else:
    key=st.text_input("按账号、操作或详情搜索")
    with access.store() as c:
        rows=c.execute("""SELECT created AS 时间,actor AS 账号,action AS 操作,detail AS 详情
                          FROM audit WHERE instr(actor||action||detail,?)>0 ORDER BY id DESC LIMIT 500""",(key,))
        st.dataframe([dict(r) for r in rows],hide_index=True,width="stretch")
    st.caption("显示最近 500 条匹配记录。")

