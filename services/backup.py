"""Versioned local snapshots of SQLite and immutable, UUID-named originals."""
import hashlib
import json
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from uuid import uuid4

from database import db

DATABASE="library.sqlite3"


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def directory():
    return db.ROOT / "backups"


def available():
    if not directory().exists():
        return []
    return sorted([p.name for p in directory().iterdir() if
                   re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}",p.name) and
                   (p/"manifest.json").is_file()],reverse=True)


def original(root, name):
    if not re.fullmatch(r"(documents|uploads|images)/[a-f0-9]{32}\.(txt|md|pdf|jpg|jpeg|png)",name):
        raise ValueError("原件路径异常，请核查数据目录。")
    file=root/name
    if file.resolve()!=root.resolve()/name:
        raise ValueError("不支持链接到其他位置的文件。")
    return file


def snapshot(allow_missing=False):
    name=datetime.now().strftime("%Y%m%d-%H%M%S-")+uuid4().hex[:8]
    folder=directory()/name
    folder.mkdir(parents=True)
    with db.connection() as source, closing(sqlite3.connect(folder/DATABASE)) as dest:
        source.backup(dest)
        rows=dest.execute("SELECT path,digest FROM assets").fetchall()
    files={}
    missing=[]
    for path,digest in rows:
        src=original(db.ROOT,path)
        if not src.is_file() and allow_missing:
            missing.append(path)
            continue
        target=original(folder,path)
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(src,target)
        files[path]=checksum(target)
        if digest and files[path]!=digest:
            raise ValueError("素材内容与入库时不一致，请先核查原件。")
    meta={"database":checksum(folder/DATABASE),"files":files,"missing":missing}
    (folder/"manifest.json").write_text(json.dumps(meta),encoding="utf8")
    return name


def restore(name):
    if name not in available():
        raise ValueError("未找到本地备份。")
    folder=directory()/name
    if folder.resolve()!=directory().resolve()/name:
        raise ValueError("备份路径异常。")
    meta=json.loads((folder/"manifest.json").read_text("utf8"))
    if checksum(folder/DATABASE)!=meta["database"]:
        raise ValueError("数据库校验失败，已取消恢复。")
    with closing(sqlite3.connect((folder/DATABASE).as_uri()+"?mode=ro",uri=True)) as source:
        if source.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise ValueError("数据库完整性检查失败。")
        rows=dict(source.execute("SELECT path,digest FROM assets"))
        if set(rows)!=set(meta["files"])|set(meta["missing"]):
            raise ValueError("备份清单不完整。")
        for path,digest in rows.items():
            dest=original(db.ROOT,path)
            if path in meta["missing"]:
                if not dest.is_file() or checksum(dest)!=digest:
                    raise ValueError("历史原件缺失，无法恢复此版本。")
                continue
            expected=meta["files"][path]
            if checksum(original(folder,path))!=expected or (digest and digest!=expected):
                raise ValueError("原件校验失败。")
            if dest.exists() and checksum(dest)!=expected:
                raise ValueError("当前原件存在内容冲突，未覆盖文件。")
        previous=snapshot(allow_missing=True)
        for path in meta["files"]:
            dest=original(db.ROOT,path)
            if not dest.exists():
                dest.parent.mkdir(exist_ok=True)
                with (folder/path).open("rb") as src,dest.open("xb") as out:
                    shutil.copyfileobj(src,out)
        with closing(sqlite3.connect(db.ROOT/DATABASE,timeout=10)) as target:
            source.backup(target)
    return previous
