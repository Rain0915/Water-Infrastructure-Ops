from pathlib import Path
import streamlit as st
from services import access, operations
from services.login import gate, logout_control

TITLE = "水利工程智能运维与病害检测平台"
st.set_page_config(page_title=TITLE, page_icon="🌊", layout="wide")
st.markdown("<style>"+Path(__file__).with_name("theme.css").read_text("utf-8-sig")+"</style>", unsafe_allow_html=True)


def page(name, title, icon):
    return st.Page(f"pages/{name}.py", title=title, icon=f":material/{icon}:")


if not st.session_state.get("identity"):
    st.navigation([st.Page(gate,title="登录")],position="hidden")
    gate()
    st.stop()
account=gate()
operations.init()
st.sidebar.markdown('<div class="brand"><b>川</b> 水利工程运维</div>',unsafe_allow_html=True)
links={"工程管理":[page("operations","巡检与运维","assignment")]}
if account["role"]==access.ADMIN:
    links={
        "工程管理":[page("home","运维驾驶舱","space_dashboard"),page("projects","工程详情","domain"),
                  page("operations","巡检与运维","assignment")],
        "智能辅助":[page("detection","AI 病害识图","image_search"),page("qa","智能问答","forum")],
        "资料中心":[page("intake","工程资料建库向导","library_add"),page("search","素材检索","collections"),page("knowledge","知识库管理","folder_open"),
                 page("maintenance","备份与恢复","backup")],
        "系统管理":[page("admin","账号与参数","manage_accounts"),page("importer","批量导入与检查","fact_check")]}
links["工程管理"].append(page("spatial","工程空间与监测","map"))
links.setdefault("智能辅助",[]).append(page("expertise","病害知识与案例","hub"))
links["智能辅助"].append(page("models","AI 模型管理中心","tune"))
links["个人中心"]=[page("account","到期提醒与密码","notifications")]
nav=st.navigation(links)
logout_control(account)
nav.run()





