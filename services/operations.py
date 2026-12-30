"""Local project, inspection and rectification records."""
from contextlib import contextmanager
from datetime import date
from database import db

STEPS = {"待整改": {"开始整改": "整改中"}, "整改中": {"提交验收": "待验收"},
         "待验收": {"退回整改": "整改中", "验收通过": "已闭环"}, "已闭环": {}}


def init():
    with db.connection() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS projects(
            id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,kind TEXT,site TEXT,manager TEXT,notes TEXT);
        CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY,project INTEGER REFERENCES projects,title TEXT,owner TEXT,
            due TEXT,status TEXT DEFAULT '待巡检',instructions TEXT);
        CREATE TABLE IF NOT EXISTS visits(
            id INTEGER PRIMARY KEY,task INTEGER REFERENCES tasks,inspector TEXT,summary TEXT,
            photo INTEGER REFERENCES assets,created TEXT DEFAULT(datetime('now','localtime')));
        CREATE TABLE IF NOT EXISTS defects(
            id INTEGER PRIMARY KEY,visit INTEGER REFERENCES visits,location TEXT,category TEXT,
            severity TEXT,owner TEXT,due TEXT,status TEXT DEFAULT '待整改');
        CREATE TABLE IF NOT EXISTS changes(
            id INTEGER PRIMARY KEY,defect INTEGER REFERENCES defects,action TEXT,actor TEXT,
            note TEXT,photo INTEGER REFERENCES assets,created TEXT DEFAULT(datetime('now','localtime')));
        """)


@contextmanager
def write():
    with db.connection() as c:
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("BEGIN IMMEDIATE")
        yield c


def require(*values):
    if any(not v.strip() for v in values):
        raise ValueError("请填写所有必填项。")


def project(name, kind, site, manager, notes="", pid=None):
    require(name, kind, site, manager)
    with write() as c:
        if pid:
            c.execute("UPDATE projects SET kind=?,site=?,manager=?,notes=? WHERE id=?",
                      (kind, site.strip(), manager.strip(), notes, pid))
            return pid
        if c.execute("SELECT 1 FROM projects WHERE name=?", (name.strip(),)).fetchone():
            raise ValueError("已有同名工程，请选择已有档案。")
        return c.execute("INSERT INTO projects(name,kind,site,manager,notes) VALUES (?,?,?,?,?)",
                         (name.strip(), kind, site.strip(), manager.strip(), notes)).lastrowid


def task(pid, title, owner, due, instructions=""):
    require(title, owner)
    with write() as c:
        return c.execute("INSERT INTO tasks(project,title,owner,due,instructions) VALUES (?,?,?,?,?)",
                         (pid,title.strip(),owner.strip(),due.isoformat(),instructions)).lastrowid


def check_photo(c, pid, photo):
    if photo is None:
        return
    if not c.execute("""SELECT 1 FROM assets a JOIN projects p ON p.id=?
            WHERE a.id=? AND a.kind='uploads' AND a.project IN ('',p.name)""", (pid,photo)).fetchone():
        raise ValueError("请选择本工程的巡检照片。")
    c.execute("""UPDATE assets SET project=(SELECT name FROM projects WHERE id=?)
                 WHERE id=? AND project=''""", (pid,photo))


def visit(tid, inspector, summary, photo=None, finish=True):
    require(inspector, summary)
    with write() as c:
        t = c.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        if not t or t["status"] == "已完成":
            raise ValueError("任务不存在或已完成，请刷新。")
        check_photo(c, t["project"], photo)
        c.execute("UPDATE tasks SET status=? WHERE id=?", ("已完成" if finish else "巡检中",tid))
        return c.execute("INSERT INTO visits(task,inspector,summary,photo) VALUES (?,?,?,?)",
                         (tid,inspector.strip(),summary.strip(),photo)).lastrowid


def defect(vid, location, category, severity, owner, due, note):
    require(location, category, severity, owner, note)
    with write() as c:
        v = c.execute("SELECT * FROM visits WHERE id=?", (vid,)).fetchone()
        if not v:
            raise ValueError("找不到巡检记录。")
        did = c.execute("""INSERT INTO defects(visit,location,category,severity,owner,due)
                           VALUES (?,?,?,?,?,?)""",
                        (vid,location,category,severity,owner,due.isoformat())).lastrowid
        c.execute("INSERT INTO changes(defect,action,actor,note,photo) VALUES (?,?,?,?,?)",
                  (did,"登记病害",v["inspector"],note,v["photo"]))
        return did


def advance(did, action, actor, note, photo=None, expected=None):
    require(actor,note)
    with write() as c:
        row = c.execute("""SELECT d.status,t.project,(SELECT max(id) FROM changes WHERE defect=d.id) version
            FROM defects d JOIN visits v ON v.id=d.visit JOIN tasks t ON t.id=v.task WHERE d.id=?""",
                        (did,)).fetchone()
        if not row or action not in STEPS[row["status"]] or (expected and expected != row["version"]):
            raise ValueError("病害状态已变更，请刷新后重试。")
        check_photo(c, row["project"], photo)
        c.execute("UPDATE defects SET status=? WHERE id=?", (STEPS[row["status"]][action],did))
        c.execute("INSERT INTO changes(defect,action,actor,note,photo) VALUES (?,?,?,?,?)",
                  (did,action,actor.strip(),note.strip(),photo))


def snapshot(pid=None):
    condition = " WHERE t.project=?" if pid else ""
    args = (pid,) if pid else ()
    def read(sql):
        return db.query(sql+condition+" ORDER BY 1 DESC", args)
    tasks = read("SELECT t.* FROM tasks t")
    visits = read("SELECT v.* FROM visits v JOIN tasks t ON t.id=v.task")
    joins = " JOIN visits v ON v.id=d.visit JOIN tasks t ON t.id=v.task"
    defects = read("SELECT d.* FROM defects d"+joins)
    changes = read("SELECT h.* FROM changes h JOIN defects d ON d.id=h.defect"+joins)
    for row in tasks + defects:
        row["late"] = row["due"] < date.today().isoformat() and row["status"] not in ("已完成","已闭环")
    return tasks, visits, defects, changes
