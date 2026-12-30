from pathlib import Path
import json
from database import db
from services import operations as ops
from services.retrieval import save


def load():
    root=Path(__file__).resolve().parent
    if db.ROOT.resolve()!=(root/"demo_data").resolve():
        raise RuntimeError("只允许写入独立演示库")
    ops.init()
    if db.query("SELECT name FROM sqlite_master WHERE name='demo_loaded'"):
        return
    folder=root/"samples"
    for item in json.loads((folder/"index.txt").read_text("utf-8-sig")):
        project="【公开示例】"+item["title"]
        if not db.query("SELECT id FROM projects WHERE name=?",(project,)):
            ops.project(project,item["kind"],item["site"],"演示库",item["url"])
        for file in [item["doc"],item.get("photo")]:
            if not file:
                continue
            path=folder/file
            kind="documents" if file==item["doc"] else "images"
            name=item["title"]+path.suffix
            if not db.query("SELECT id FROM assets WHERE name=? AND project=?",(name,project)):
                save(name,path.read_bytes(),kind,category=item["category"] if kind=="images" else "",
                     tags="公开资料,演示",project=project,structure=item["kind"],notes=item["url"])
    with db.connection() as c:
        c.execute("CREATE TABLE demo_loaded(id INTEGER PRIMARY KEY)")
