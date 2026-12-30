import hashlib
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pymupdf
from PIL import Image

from database import db

LIMIT = 20 * 1024 * 1024
KINDS = {"documents": "知识文档", "images": "病害图片", "uploads": "巡检图片"}


def parse(raw, suffix, kind):
    if kind == "documents":
        if suffix in (".txt", ".md"):
            try:
                return raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                return raw.decode("gb18030")
        if suffix == ".pdf" and raw.startswith(b"%PDF"):
            with pymupdf.open(stream=raw, filetype="pdf") as pdf:
                return "\n".join(page.get_text() for page in pdf)
    else:
        formats = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}
        with Image.open(BytesIO(raw)) as im:
            if formats.get(suffix) == im.format and im.width * im.height <= 25000000:
                im.load()
                return ""
    raise ValueError


def save(name, raw, kind, category="", tags="", *, project="", structure="", location="", severity="", notes=""):
    if kind not in KINDS or not raw or len(raw) > LIMIT:
        raise ValueError("请选择有效文件，单个文件上限 20 MB。")
    name = Path(name).name
    suffix = Path(name).suffix.lower()
    try:
        body = parse(raw, suffix, kind)
    except Exception as exc:
        raise ValueError("文件无法解析，请检查格式、编码、加密状态或图片尺寸（上限 2500 万像素）。") from exc
    relative = f"{kind}/{uuid4().hex}{suffix}"
    target = db.ROOT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(raw).hexdigest()
    with db.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT id FROM assets WHERE kind=? AND digest=?",
                                (kind, digest)).fetchone()
        if existing:
            raise ValueError(f"文件内容重复，已跳过。已有记录 #{existing[0]}")
        cursor = conn.execute("""INSERT INTO assets
            (name,kind,path,category,tags,body,project,structure,location,severity,notes,digest)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (name, kind, relative, category.strip() or "未分类", tags.strip(), body,
             project.strip(), structure.strip(), location.strip(), severity.strip(), notes.strip(), digest))
        with target.open("xb") as f:
            f.write(raw)
        return cursor.lastrowid


def edit(asset_id, *, category="", tags="", project="", structure="", location="", severity="", notes=""):
    with db.connection() as conn:
        conn.execute("""UPDATE assets SET category=?, tags=?, project=?, structure=?,
            location=?, severity=?, notes=? WHERE id=?""",
            (category.strip() or "未分类", tags.strip(), project.strip(), structure.strip(),
             location.strip(), severity.strip(), notes.strip(), asset_id))


def search(keyword="", kind="", category="", project="", structure="", severity=""):
    sql = """SELECT id,name,kind,path,category,tags,created,length(body) AS chars,
        project,structure,location,severity,notes FROM assets WHERE
        instr(lower(name||' '||tags||' '||category||' '||project||' '||structure||
        ' '||location||' '||severity||' '||notes||' '||body),lower(?))>0"""
    args = [keyword.strip()]
    for field, value in (("kind", kind), ("category", category), ("project", project),
                         ("structure", structure), ("severity", severity)):
        if value:
            sql += f" AND {field}=?"
            args.append(value)
    return db.query(sql + " ORDER BY id DESC", args)

