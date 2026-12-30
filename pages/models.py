import streamlit as st

from services import access, model_center as center
from services.login import guard

user=guard(admin=False)
admin=user["role"]==access.ADMIN
vault=st.session_state.setdefault("model_keys",{})
st.title("AI 模型管理中心")
st.info("10.1 离线配置阶段 · 真实调用已锁定。模拟检查不会发送密钥、照片或工程资料，也不会产生 API 费用。")
for col,task in zip(st.columns(2),center.TASKS):
    with col.container(border=True):
        st.caption("个人配置 / "+center.TASKS[task])
        st.subheader(center.summary(user,task,vault))
if "model_notice" in st.session_state:
    st.success(st.session_state.pop("model_notice"))
sections=["个人配置"]+(["平台配置"] if admin else [])+["检查记录与用量"]
section=st.radio("管理范围",sections,horizontal=True,label_visibility="collapsed")
if section=="检查记录与用量":
    rows=center.events(user)
    st.caption("管理员查看全部账号，其他用户仅查看本人。下方显示最近 100 条检查记录。")
    for col,label,value in zip(st.columns(3),["离线检查（当前列表）","检查通过","检查失败"],
                               [len(rows),sum(r["结果"]=="通过" for r in rows),sum(r["结果"]=="失败" for r in rows)]):
        col.metric(label,value)
    st.caption("真实请求已锁定，本阶段无真实 Token 消耗与 API 账单。费用试算仅供参考。")
    if rows:
        st.dataframe(rows,width="stretch",hide_index=True)
    else:
        st.info("尚无检查记录。")
    st.stop()

platform=section=="平台配置"
task=st.selectbox("模型用途",list(center.TASKS),format_func=center.TASKS.get)
p=center.profile(user,task,platform)
prefix=f"model_{platform}_{task}"
if platform:
    st.caption("平台配置仅管理员可维护。开启仅保存配置意向，平台费用授权和额度控制留待 10.2。")
    mode=center.PLATFORM
else:
    mode=st.radio("调用方式",center.MODES,index=center.MODES.index(p["mode"]),horizontal=True,key=prefix+"_mode")
enabled=st.toggle("启用此配置（仅离线）",bool(p["enabled"]),key=prefix+"_enabled")
inherit=not platform and mode==center.PLATFORM
if inherit:
    st.warning("平台服务尚未开放。选择此项不会消耗管理员余额，也不会自动切换到个人密钥。")
    provider,base,model,pr,cr="","","",0.,0.
else:
    providers=["本机服务"] if mode==center.LOCAL else list(center.PROVIDERS)
    provider=st.selectbox("服务商",providers,index=providers.index(p["provider"]) if p["provider"] in providers else 0,
                          key=prefix+"_provider_"+mode)
    same=provider==p["provider"]
    key=prefix+mode+provider
    base=st.text_input("API 基础地址",p["base"] if same else center.PROVIDERS[provider],
                       disabled=provider=="DeepSeek",key=key+"_url",help="不含密钥和 /chat/completions。")
    if provider=="DeepSeek":
        models=["deepseek-flash"]+(["deepseek-v4-pro"] if task=="RAG" else [])
        if same and p["model"] not in models:
            models.append(p["model"])
        model=st.selectbox("模型标识",models,index=models.index(p["model"]) if same else 0,
                           accept_new_options=True,key=key+"_model")
    else:
        model=st.text_input("模型标识",p["model"] if same else "",key=key+"_model")
    if task=="VISION":
        st.caption("用途仅为病害类型初筛，需选择支持图片输入的模型。离线检查无法验证模型能力。")
    with st.expander("费用试算 · 手动填写单价"):
        st.caption("单位为人民币元 / 百万 Token。未自动获取供应商价格，不含折扣、缓存和额外计费项目。")
        a,b=st.columns(2)
        pr=a.number_input("输入单价",min_value=0.,value=p["input_rate"] if same else 0.,format="%.4f",key=key+"in")
        cr=b.number_input("输出单价",min_value=0.,value=p["output_rate"] if same else 0.,format="%.4f",key=key+"out")
        i=a.number_input("预计输入 Token",0,100000000,5000)
        o=b.number_input("预计输出 Token",0,100000000,1000)
        if pr or cr:
            cost=center.estimate(dict(input_rate=pr,output_rate=cr),i,o)
            st.metric("单次预估",f"¥ {cost:.6f}")
        else:
            st.caption("请按服务商账单填写单价再试算。")
if st.button("保存配置",type="primary",key=prefix+"_save"):
    try:
        center.save(user,task,platform,provider,base,model,enabled,mode,pr,cr)
    except ValueError as error:
        st.error(str(error))
    else:
        updated=center.profile(user,task,platform)
        if not enabled or center.binding(updated)!=center.binding(p):
            vault.pop(center.binding(p),None)
        st.session_state.model_notice="配置已保存，真实请求仍关闭。"
        st.rerun()

st.divider()
st.subheader("已保存配置与离线检查")
st.text(f"{center.TASKS[task]} · {p['mode']} · {p['model'] or '由平台提供'} · {'已开启' if p['enabled'] else '已关闭'}")
if p["base"]:
    st.text(p["base"])
if platform:
    env_base,_,secret=center.env_config(task)
    configured=bool(secret and env_base.rstrip("/")==p["base"])
    st.caption(f"服务端 {task}_API_KEY · "+("已配置且地址一致" if configured else "未配置或地址不匹配"))
    st.caption("平台密钥仅从服务器环境变量或 .env 读取。现阶段无需配置。")
elif p["mode"]==center.PERSONAL and p["enabled"]:
    binding=center.binding(p)
    st.caption("个人密钥仅暂存在当前会话。退出、刷新或更换配置后需重填。本阶段无需提供真实密钥。")
    if binding in vault:
        st.success("当前会话已暂存个人密钥。")
        if st.button("清除个人密钥"):
            vault.pop(binding,None)
            st.rerun()
    else:
        with st.form(prefix+"_secret",clear_on_submit=True):
            value=st.text_input("个人 API Key（可留空）",type="password",max_chars=512)
            if st.form_submit_button("仅在本次会话暂存"):
                if not value.strip() or not value.isascii() or any(c.isspace() for c in value):
                    st.warning("请输入不含空格的密钥。")
                else:
                    vault[binding]=value
                    st.rerun()
if p["base"]:
    st.caption("模拟检查只验证已保存的请求地址、消息结构与响应解析，不验证真实连通性、余额或密钥。")
    if st.button("运行离线模拟检查",key=prefix+"_check"):
        if center.simulate(user,task,platform)=="通过":
            st.success("离线检查通过。未连接真实模型。")
        else:
            st.error("模拟检查未通过，请核对配置。")
