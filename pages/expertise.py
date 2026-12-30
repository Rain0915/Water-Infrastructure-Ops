from html import escape

import streamlit as st

from services import access, expertise
from services.catalog import CATEGORIES, LEVELS
from services.login import guard

account=guard(admin=False)
expertise.init()
st.title("病害知识与案例")
st.caption("按工程整理病害特征、可能成因、处置记录与规范出处。匹配结果需由专业人员核对。")
projects={p["id"]:p["name"] for p in access.projects(account)}
if not projects:
    st.info("请先建立工程档案或联系管理员授权。")
    st.page_link("pages/operations.py",label="巡检与运维")
    st.stop()
if "kb_target" in st.session_state:
    st.session_state.kb_project=st.session_state.pop("kb_target")
pid=st.selectbox("当前工程",list(projects),format_func=projects.get,key="kb_project")
lib=expertise.Library(account,pid)
admin=lib.admin()
defects=lib.defects()
cards=lib.cards(admin)
clauses=lib.clauses(admin)
categories=list(dict.fromkeys([*CATEGORIES[1:],*(d["category"] for d in defects.values()),
                              *(c["category"] for c in cards+clauses)]))
if st.session_state.pop("kb_saved",False):
    st.success("已保存。只有已发布内容参与匹配。")
for col,label,count in zip(st.columns(4),["已发布词条","已发布条文","闭环案例","病害记录"],
                           [sum(c["published"] for c in cards),sum(c["published"] for c in clauses),
                            sum(d["status"]=="已闭环" for d in defects.values()),len(defects)]):
    col.metric(label,count)
view=st.radio("功能",["关联匹配","病害词典","规范条文","案例检索"],horizontal=True,key=f"kb_view{pid}")


def save(fn,*args):
    try:
        fn(*args)
    except ValueError as exc:
        st.error(str(exc))
    else:
        st.session_state.kb_saved=True
        st.rerun()


def show_card(card):
    for k,label in [("aliases","别名"),("features","病害特征"),("causes","可能成因"),
                    ("measures","处置措施与适用条件"),("source","依据")]:
        st.text(f"{label}　{card[k] or '未填写'}")


def show_clause(row):
    st.text(f"{row['edition']} · {row['article']} · {row['category']}")
    st.caption(f"来源 #{row['asset']} · {row['document']} · 第 {row['page']} 页")
    st.text(row["quote"])
    st.caption("关键词　"+row["keywords"])


def show_case(case):
    with st.expander(f"#{case['id']} · {case['category']} · {case['location']} · {case['severity']}"):
        if case.get("reasons"):
            st.caption("、".join(case["reasons"]))
        for event in case["history"]:
            st.text(f"{event['created']} · {event['action']}　{event['note']}")


if view=="关联匹配":
    if not defects:
        st.info("当前工程尚无病害记录。可先维护词典和条文，再从巡检台账登记病害。")
        st.stop()
    did=st.selectbox("台账病害",list(defects),key=f"kb_did{pid}",
                     format_func=lambda i:f"#{i} · {defects[i]['location']} · {defects[i]['category']}")
    result=lib.match(did)
    st.caption("按分类、别名和现场描述中的关键词推荐条文，最多显示 10 条。案例按同类、部位和程度排序，最多显示 5 条。")
    st.markdown(f'<div class="kb-root">病害 #{did}　{escape(defects[did]["category"])}　·　{escape(defects[did]["location"])}</div>',unsafe_allow_html=True)
    for col,label,key in zip(st.columns(3),["病害知识","候选条文","相似案例"],["cards","clauses","cases"]):
        items=result[key]
        with col.container(border=True):
            st.subheader(f"↓ {label} · {len(items)}")
            if not items:
                st.caption("暂无匹配")
            for r in items:
                if key=="cases":
                    show_case(r)
                elif key=="cards":
                    with st.expander(r["category"],expanded=True):
                        show_card(r)
                else:
                    st.caption("、".join(r["reasons"]))
                    with st.expander(r["article"]+" · "+r["document"]):
                        show_clause(r)
    st.caption("推荐不会自动写入处置记录。经核对后，可在工程空间与监测中关联原件或已闭环案例。")

elif view=="病害词典":
    if admin:
        with st.expander("新建或维护病害词条",expanded=not cards):
            cat=st.selectbox("病害分类（可输入新类别）",categories,accept_new_options=True,key=f"cat{pid}")
            old=next((c for c in cards if c["category"]==cat),{})
            with st.form(f"card{pid}_{cat}"):
                alias=st.text_input("别名（逗号分隔）",old.get("aliases",""))
                features=st.text_area("病害特征",old.get("features",""))
                causes=st.text_area("可能成因",old.get("causes",""))
                measures=st.text_area("处置措施与适用条件",old.get("measures",""))
                source=st.text_input("依据或出处",old.get("source",""))
                published=st.checkbox("已核对并发布给本工程授权人员",bool(old.get("published")))
                if st.form_submit_button("保存词条",type="primary"):
                    save(lib.card,cat,alias,features,causes,measures,source,published)
    key=st.text_input("搜索病害分类、别名、特征或措施").strip().casefold()
    for card in cards:
        if key in " ".join(card[k] for k in ["category","aliases","features","causes","measures"]).casefold():
            with st.expander(card["category"]+(" · 已发布" if card["published"] else " · 草稿")):
                show_card(card)
                st.caption(f"{card['updated']}　{card['editor']}")
    if not cards:
        st.caption("当前暂无可见词条。")

elif view=="规范条文":
    if admin:
        docs=lib.docs()
        if not docs:
            st.info("请先在知识库管理导入文档，并将工程名称填写为当前档案名称。")
            st.page_link("pages/knowledge.py",label="导入规范文档")
        else:
            with st.expander("摘录与维护条文",expanded=not clauses):
                choices={c["id"]:c for c in clauses}
                cid=st.selectbox("编辑对象",[None,*choices],format_func=lambda i:
                    f"#{i} · {choices[i]['article']} · {choices[i]['category']}" if i else "新建条文")
                old=choices.get(cid,{})
                asset=st.selectbox("来源文档",list(docs),index=list(docs).index(old["asset"]) if old else 0,
                                   format_func=lambda i:f"#{i} · {docs[i]['name']}",disabled=bool(old),key=f"doc{pid}_{cid}")
                page=st.number_input("PDF 物理页码（纯文本填 1）",min_value=1,value=old.get("page",1),
                                     disabled=bool(old),key=f"page{asset}_{cid}")
                try:
                    original=lib.original(asset,page)
                except ValueError as exc:
                    original=""
                    st.error(str(exc))
                if original:
                    st.text_area("从下方复制连续原文",original,height=170,disabled=True,key=f"src{asset}_{page}")
                    with st.form(f"clause{pid}_{asset}_{page}_{cid}"):
                        edition=st.text_input("规范名称、编号和版本",old.get("edition",""))
                        article=st.text_input("条款号",old.get("article",""),disabled=bool(old))
                        category=st.selectbox("对应病害",categories,index=categories.index(old["category"]) if old else 0,disabled=bool(old))
                        keywords=st.text_input("匹配关键词（逗号分隔）",old.get("keywords",""))
                        quote=st.text_area("条文摘录",old.get("quote",""))
                        published=st.checkbox("已核实版本及适用范围，发布给本工程授权人员",bool(old.get("published")))
                        st.caption("同一文档、页码、条款号和分类对应一条记录。再次保存会更新内容。")
                        if st.form_submit_button("保存条文",type="primary"):
                            save(lib.clause,asset,edition,article,page,category,keywords,quote,published)
                else:
                    st.caption("未获得可摘录文字，请核对页码或检查原件。")
    term=st.text_input("搜索条款号、分类或原文").strip().casefold()
    for c in clauses:
        if term in " ".join(c[k] for k in ["article","edition","category","quote","keywords"]).casefold():
            with st.expander(f"#{c['id']} · {c['article']} · {c['category']} · "+("已发布" if c["published"] else "草稿")):
                show_clause(c)
                if admin and c["published"] and st.button("撤回为草稿",key=f"withdraw{c['id']}"):
                    save(lib.withdraw,"条文",c["id"])
    if not clauses:
        st.caption("当前暂无可见条文。")

else:
    a,b=st.columns(2)
    cat=a.selectbox("病害分类",["",*categories],format_func=lambda v:v or "全部")
    level=b.selectbox("病害程度",["",*LEVELS],format_func=lambda v:v or "全部")
    location=a.text_input("工程部位")
    keyword=b.text_input("整改、验收或现场记录关键词")
    cases=lib.cases(cat,level,location,keyword)
    st.caption(f"命中 {len(cases)} 条已闭环案例")
    for case in cases:
        show_case(case)
