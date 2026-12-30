"""AI profiles and local contract checks. Stage 10.1 has no live transport."""
import json
import math
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

from services import access

TASKS = {"RAG":"知识问答", "VISION":"图片分类"}
PROVIDERS = {"DeepSeek":"https://api.deepseek.com", "OpenAI 格式兼容服务":"",
             "本机服务":"http://127.0.0.1:11434/v1"}
PERSONAL = "个人密钥"
PLATFORM = "平台密钥"
LOCAL = "本机免密"
MODES = [PERSONAL, PLATFORM, LOCAL]


def init():
    with access.store() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS model_profiles(
            owner TEXT, task TEXT, provider TEXT, base TEXT, model TEXT, enabled INTEGER,
            mode TEXT, input_rate REAL, output_rate REAL, PRIMARY KEY(owner,task));
        CREATE TABLE IF NOT EXISTS model_events(
            id INTEGER PRIMARY KEY, actor TEXT, task TEXT, provider TEXT, model TEXT,
            mode TEXT, event TEXT, status TEXT, created TEXT DEFAULT(datetime('now','localtime')));
        """)


def validate(user,task,platform=False):
    current=access.current(user)
    if task not in TASKS or not current or (platform and current["role"]!=access.ADMIN):
        raise ValueError("当前账号无权执行此操作。")
    return current


def env_config(task):
    env=dotenv_values(Path(__file__).resolve().parents[1]/".env",encoding="utf-8-sig",interpolate=False)
    return tuple((os.getenv(task+"_"+suffix,env.get(task+"_"+suffix)) or "").strip()
                 for suffix in ("BASE_URL","MODEL","API_KEY"))


def profile(user,task,platform=False):
    account=validate(user,task,platform)
    owner="" if platform else account["name"]
    init()
    with access.store() as conn:
        row=conn.execute("SELECT * FROM model_profiles WHERE owner=? AND task=?",(owner,task)).fetchone()
    if row:
        return dict(row)
    base,model,_=env_config(task) if platform else ("","","")
    provider="DeepSeek"
    if base:
        try:
            if urlsplit(base).hostname in ("localhost","127.0.0.1","::1"):
                provider="本机服务"
            elif base.rstrip("/")!=PROVIDERS["DeepSeek"]:
                provider="OpenAI 格式兼容服务"
            check_url(provider,base)
        except ValueError:
            base=""
            model=""
    if model.startswith("sk-"):
        model=""
    return dict(owner=owner,task=task,provider=provider,base=base or PROVIDERS[provider],
                model=model or ("deepseek-flash" if provider=="DeepSeek" else ""),
                enabled=False,mode=PLATFORM if platform else PERSONAL,input_rate=0.,output_rate=0.)


def check_url(provider,base):
    if provider not in PROVIDERS or not base or any(x.isspace() for x in base):
        raise ValueError("请选择服务商并填写有效地址。")
    try:
        url=urlsplit(base)
        host=url.hostname
        port=url.port
    except ValueError:
        raise ValueError("地址格式无效。") from None
    if (not host or url.username is not None or url.query or url.fragment or port==0
            or "\\" in base or url.path.rstrip("/").endswith("/chat/completions")):
        raise ValueError("只填基础地址，不含凭据、查询参数或 /chat/completions。")
    if provider=="DeepSeek" and base.rstrip("/")!=PROVIDERS[provider]:
        raise ValueError("DeepSeek 使用固定官方地址。")
    if provider=="本机服务":
        if host not in ("localhost","127.0.0.1","::1") or url.scheme not in ("http","https"):
            raise ValueError("本机服务只能使用回环地址。")
    elif url.scheme!="https":
        raise ValueError("远程服务只允许 HTTPS 地址。")


def save(user,task,platform,provider,base,model,enabled,mode,input_rate=0.,output_rate=0.):
    account=validate(user,task,platform)
    owner="" if platform else account["name"]
    base,model=base.strip().rstrip("/"),model.strip()
    if mode not in MODES or (platform and mode!=PLATFORM):
        raise ValueError("密钥方式无效。")
    if mode==PLATFORM and not platform:
        provider,base,model,input_rate,output_rate="平台配置","","",0.,0.
    else:
        check_url(provider,base)
        if not re.fullmatch(r"[\w./:@+-]{1,120}",model) or model.startswith("sk-"):
            raise ValueError("请填写有效的模型标识，不要在此处输入密钥。")
        if mode==LOCAL and provider!="本机服务":
            raise ValueError("仅本机服务允许免密。")
    if any(not math.isfinite(v) or v<0 for v in (input_rate,output_rate)):
        raise ValueError("单价必须是非负数。")
    init()
    with access.store() as conn:
        conn.execute("INSERT OR REPLACE INTO model_profiles VALUES (?,?,?,?,?,?,?,?,?)",
                     (owner,task,provider,base,model,int(enabled),mode,input_rate,output_rate))
        access.log(conn,account["name"],"更新模型配置",f"{'平台' if platform else '个人'} · {TASKS[task]} · {mode} · {'开启' if enabled else '关闭'}")


def binding(p):
    return (p["owner"],p["task"],p["provider"],p["base"],p["model"],p["mode"])


def summary(user,task,vault):
    p=profile(user,task)
    if not p["enabled"]:
        return "已关闭"
    if p["mode"]==PLATFORM:
        return "平台调用未开放"
    if p["mode"]==PERSONAL and not vault.get(binding(p)):
        return "待填个人密钥"
    return "已配置 · 仅离线"


def estimate(p,inputs,outputs):
    if inputs<0 or outputs<0:
        raise ValueError("Token 数不能为负数。")
    return (inputs*p["input_rate"]+outputs*p["output_rate"])/1_000_000


def simulate(user,task,platform=False):
    p=profile(user,task,platform)
    if not p["base"]:
        raise ValueError("请先保存独立配置，平台模式由管理员检查。")
    check_url(p["provider"],p["base"])
    # No credentials, project data, uploaded images or network connections.
    content="offline check" if task=="RAG" else [
        {"type":"text","text":"offline check"},
        {"type":"image_url","image_url":{"url":"data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="}}]

    def handler(request):
        body=json.loads(request.content)
        valid=(request.method=="POST" and request.url.path.endswith("/chat/completions")
               and body["model"]==p["model"] and body["messages"][0]["content"]==content
               and "authorization" not in request.headers)
        return httpx.Response(200 if valid else 400,json={"choices":[{"message":{"content":"offline-ok"}}]})

    status="失败"
    try:
        with httpx.Client(transport=httpx.MockTransport(handler),trust_env=False) as client:
            r=client.post(p["base"]+"/chat/completions",
                          json={"model":p["model"],"messages":[{"role":"user","content":content}]})
            if r.is_success and r.json()["choices"][0]["message"]["content"]=="offline-ok":
                status="通过"
    except (httpx.HTTPError,httpx.InvalidURL,ValueError,KeyError,IndexError):
        pass
    with access.store() as conn:
        conn.execute("""INSERT INTO model_events(actor,task,provider,model,mode,event,status)
                        VALUES (?,?,?,?,?,'离线模拟',?)""",
                     (user["name"],task,p["provider"],p["model"],p["mode"],status))
    return status


def events(user):
    account=validate(user,"RAG")
    init()
    with access.store() as conn:
        return [dict(r) for r in conn.execute("""SELECT created AS 时间,actor AS 账号,
            task AS 用途,provider AS 服务商,model AS 模型,mode AS 模式,event AS 类型,status AS 结果
            FROM model_events WHERE actor=? OR ? ORDER BY id DESC LIMIT 100""",
            (account["name"],account["role"]==access.ADMIN))]

