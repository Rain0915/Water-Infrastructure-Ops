"""Read-only preflight for project material imports."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from database import db
from services.catalog import CATEGORIES
from services.retrieval import LIMIT, parse, save


def prepare(files):
    known={(r["kind"],r["digest"]):r["id"] for r in
           db.query("SELECT kind,digest,id FROM assets WHERE kind IN ('images','documents')")}
    seen={}
    results=[]
    for i,(name,raw) in enumerate(files,1):
        ext=Path(name).suffix.lower()
        kind="images" if ext in (".png",".jpg",".jpeg") else "documents"
        key=(kind,sha256(raw).hexdigest())
        item=dict(name=name,kind=kind,digest=key[1],number=i,error="")
        results.append(item)
        if not raw or len(raw)>LIMIT:
            item["error"]="文件为空或超过 20 MB"
        elif key in known:
            item["error"]=f"已入库 #{known[key]}"
        elif key in seen:
            item["error"]=f"与本批第 {seen[key]} 项内容相同"
        else:
            try:
                body=parse(raw,ext,kind)
                if kind=="images":
                    with Image.open(BytesIO(raw)) as image:
                        item["size"]=f"{image.width} × {image.height}"
                        image.thumbnail((360,240))
                        item["preview"]=ImageOps.exif_transpose(image).convert("RGB")
                    item["hints"]=[c for c in CATEGORIES[1:-1] if c in Path(name).stem]
                else:
                    item["chars"]=len(body.strip())
                    item["excerpt"]=body.strip()[:180]
                seen[key]=i
            except Exception:
                item["error"]="无法解析，请检查文件内容、格式或加密状态"
    return results


def store(project_id,item,raw,**values):
    rows=db.query("SELECT name,kind FROM projects WHERE id=?",(project_id,))
    if not rows or item["error"] or sha256(raw).hexdigest()!=item["digest"]:
        raise ValueError("工程或文件状态已变化，请刷新后重试。")
    return save(item["name"],raw,item["kind"],project=rows[0]["name"],structure=rows[0]["kind"],**values)

