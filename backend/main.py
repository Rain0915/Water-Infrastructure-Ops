import base64
from fastapi import FastAPI, Form, HTTPException, UploadFile, Depends, Request
from database.db import query
from services import access, operations
from services.retrieval import LIMIT, save, search

app = FastAPI(title="水利工程巡检服务")


def identity(request:Request):
    scheme,_,token=request.headers.get("authorization","").partition(" ")
    account=None
    if scheme.lower()=="basic":
        try:
            name,password=base64.b64decode(token,validate=True).decode("utf8").split(":",1)
        except ValueError:
            pass
        else:
            account=access.authenticate(name,password,"API")
    if not account:
        raise HTTPException(401,"请使用平台账号登录",headers={"WWW-Authenticate":'Basic realm="local", charset="UTF-8"'})
    return account


@app.get("/health")
def health():
    query("SELECT 1")
    return {"status": "ok"}


@app.post("/uploads", status_code=201)
def upload(file: UploadFile, category: str = Form("未分类"), tags: str = Form(""),
           project: str = Form(""), structure: str = Form(""), location: str = Form(""),
           severity: str = Form(""), notes: str = Form(""),account=Depends(identity)):
    operations.init()
    if account["role"]!=access.ADMIN and project.strip() not in [p["name"] for p in access.projects(account)]:
        raise HTTPException(403,"工程未授权")
    try:
        asset_id = save(file.filename or "", file.file.read(LIMIT + 1), "uploads", category, tags,
                        project=project, structure=structure, location=location, severity=severity, notes=notes)
    except ValueError as exc:
        raise HTTPException(422, str(exc) if account["role"]==access.ADMIN else "图片不合规或内容重复") from exc
    access.audit(account["name"],"API 上传巡检照片",asset_id)
    return {"id": asset_id, "message": "巡检图片已保存，未执行 AI 识别"}


@app.get("/assets")
def assets(q: str = "", category: str = "", project: str = "", structure: str = "",
           severity: str = "", kind: str = "",account=Depends(identity)):
    rows=search(q, kind, category, project, structure, severity)
    if account["role"]==access.ADMIN:
        return rows
    operations.init()
    scope={p["name"] for p in access.projects(account)}
    return [r for r in rows if r["kind"]=="uploads" and r["project"] in scope]


@app.get("/uploads/{asset_id}/analysis")
def local_analysis(asset_id: int,account=Depends(identity)):
    """含全图库案例和历史复核，仅管理员可用。"""
    if account["role"]!=access.ADMIN:
        raise HTTPException(403,"需要管理员权限")
    from services.inspection import inspect, records
    try:
        _, data = inspect(asset_id)
    except LookupError as exc:
        raise HTTPException(404, "巡检记录不存在") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(422, "无法读取巡检图片") from exc
    return {**data, "reviews": records(asset_id)}

def project_library(project_id: int, account=Depends(identity)):
    from services import expertise
    expertise.init()
    if project_id not in [p["id"] for p in access.projects(account)]:
        raise HTTPException(403,"工程未授权")
    return expertise.Library(account,project_id)


@app.get("/tools/projects",operation_id="list_projects")
def list_projects(account=Depends(identity)):
    operations.init()
    return [{"id":p["id"],"name":p["name"]} for p in access.projects(account)]


@app.get("/tools/{project_id}/defects",operation_id="list_defects")
def list_defects(lib=Depends(project_library)):
    return [{k:r[k] for k in ("id","location","category","severity","status")} for r in lib.defects().values()]


@app.get("/tools/{project_id}/match/{defect_id}",operation_id="match_references")
def match_references(defect_id:int,lib=Depends(project_library)):
    """返回候选依据、命中原因和同类已闭环案例，供人工核对。"""
    try:
        result=lib.match(defect_id)
    except LookupError as exc:
        raise HTTPException(404,"本工程无此病害") from exc
    lib.log("工具匹配条文与案例",defect_id)
    return result


@app.get("/tools/{project_id}/cases",operation_id="search_cases")
def search_cases(category:str="",severity:str="",location:str="",keyword:str="",lib=Depends(project_library)):
    return lib.cases(category,severity,location,keyword)


@app.get("/tools/{project_id}/knowledge",operation_id="search_knowledge")
def search_knowledge(q:str="",lib=Depends(project_library)):
    text=q.strip().casefold()
    return {key:[r for r in rows if any(text in v.casefold() for v in r.values() if isinstance(v,str))]
            for key,rows in (("cards",lib.cards()),("clauses",lib.clauses()))}
