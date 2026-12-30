import streamlit as st
from services.catalog import CATEGORIES, STRUCTURES, LEVELS


def fields(doc=False, row=None):
    row = row or {}

    def choice(col, label, key, options):
        current = row.get(key) or options[0]
        choices = list(dict.fromkeys([current, *options]))
        return col.selectbox(label, choices, format_func=lambda s: s or "未填写")

    a, b, c = st.columns(3)
    values = dict(project=a.text_input("工程名称", row.get("project", "")),
                  structure=choice(b, "工程类型", "structure", ["", *STRUCTURES]),
                  location=c.text_input("工程部位", row.get("location", ""), placeholder="如 3 号闸墩"))
    if not doc:
        a, b, c = st.columns(3)
        values["category"] = choice(a, "病害分类", "category", CATEGORIES)
        custom = b.text_input("自定义分类（填写后优先）")
        if custom.strip():
            values["category"] = custom.strip()
        values["severity"] = choice(c, "病害程度（人工标注）", "severity", LEVELS)
    values["tags"] = st.text_input("特征标签（逗号分隔）", row.get("tags", ""))
    values["notes"] = st.text_area("备注", row.get("notes", ""), height=90)
    return values
