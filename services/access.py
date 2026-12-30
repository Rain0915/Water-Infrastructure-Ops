"""Local identity and audit store, independent of business database restores."""
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from database import db

ADMIN, FIELD, REVIEW = ROLES = ("管理员","巡检员","审核员")


@contextmanager
def store():
    db.ROOT.mkdir(exist_ok=True,parents=True)
    c=sqlite3.connect(db.ROOT/"accounts.sqlite3",timeout=10)
    c.row_factory=sqlite3.Row
    try:
        with c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY,role TEXT,enabled INTEGER,
                scope TEXT,salt BLOB,secret BLOB,version TEXT,failures INTEGER DEFAULT 0,locked REAL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,actor TEXT,action TEXT,detail TEXT,
                created TEXT DEFAULT(datetime('now','localtime')));
            CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY,notice INTEGER,deadline INTEGER,timeout INTEGER);
            INSERT OR IGNORE INTO settings VALUES(1,3,7,60);
            """)
            yield c
    finally:
        c.close()


def log(c,actor,action,detail=""):
    c.execute("INSERT INTO audit(actor,action,detail) VALUES(?,?,?)",(actor,action,str(detail)[:300]))


def audit(actor,action,detail=""):
    with store() as c:
        log(c,actor,action,detail)


def settings():
    with store() as c:
        return dict(c.execute("SELECT * FROM settings WHERE id=1").fetchone())


def configure(actor,notice,deadline,timeout):
    if not (0<=notice<=60 and 1<=deadline<=365 and 5<=timeout<=480):
        raise ValueError("参数超出范围。")
    with store() as c:
        c.execute("UPDATE settings SET notice=?,deadline=?,timeout=? WHERE id=1",(notice,deadline,timeout))
        log(c,actor,"更新参数",f"提醒 {notice} 天，整改 {deadline} 天，会话 {timeout} 分钟")


def password_hash(password,salt):
    return hashlib.pbkdf2_hmac("sha256",password.encode(),salt,600000)


def user(row):
    if row is None:
        return None
    return dict(name=row["name"],role=row["role"],enabled=bool(row["enabled"]),
                scope=json.loads(row["scope"]),version=row["version"])


def users():
    with store() as c:
        return [user(r) for r in c.execute("SELECT * FROM users ORDER BY name")]


def save_user(actor,name,role,scope,password="",enabled=True,*,create=False,first=False):
    name=name.strip()
    if ":" in name or not 2<=len(name)<=40 or role not in ROLES or any(not x.isprintable() for x in name):
        raise ValueError("用户名须为 2–40 个可打印字符。")
    if (create or password) and not 12<=len(password.strip())<=128:
        raise ValueError("密码须为 12–128 个字符。")
    with store() as c:
        c.execute("BEGIN IMMEDIATE")
        if first:
            if not create or role!=ADMIN or not enabled or c.execute("SELECT 1 FROM users").fetchone():
                raise ValueError("管理员初始化已完成。")
        else:
            admin=c.execute("SELECT * FROM users WHERE name=? AND enabled=1",(actor,)).fetchone()
            if not admin or admin["role"]!=ADMIN:
                raise ValueError("需要管理员权限。")
            if actor==name and (not enabled or role!=ADMIN):
                raise ValueError("不能停用自己或撤销自己的管理员权限。")
        old=c.execute("SELECT * FROM users WHERE name=?",(name,)).fetchone()
        if create and old:
            raise ValueError("用户名已存在。")
        if not create and not old:
            raise ValueError("账号不存在。")
        salt=secrets.token_bytes(16) if password else old["salt"]
        secret=password_hash(password,salt) if password else old["secret"]
        c.execute("""INSERT OR REPLACE INTO users(name,role,enabled,scope,salt,secret,version)
            VALUES (?,?,?,?,?,?,?)""",(name,role,enabled,json.dumps([] if role==ADMIN else scope),
                                        salt,secret,secrets.token_hex(16)))
        log(c,actor,"创建账号" if create else "更新账号",f"{name} · {role} · {'启用' if enabled else '停用'} · {scope}")


def authenticate(name,password,source="网页"):
    name=name.strip()
    with store() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT * FROM users WHERE name=?",(name,)).fetchone()
        now=time.time()
        if not row or not row["enabled"] or row["locked"]>now:
            log(c,name[:40],"登录拒绝",source)
            return None
        if len(password)>128 or not hmac.compare_digest(row["secret"],password_hash(password,row["salt"])):
            count=row["failures"]+1
            c.execute("UPDATE users SET failures=?,locked=? WHERE name=?",
                      (count%5,now+300 if count>=5 else 0,name))
            log(c,name,"登录失败",source)
            return None
        c.execute("UPDATE users SET failures=0,locked=0 WHERE name=?",(name,))
        if source!="API":
            log(c,name,"登录成功",source)
        return user(row)


def current(session):
    with store() as c:
        row=c.execute("SELECT * FROM users WHERE enabled=1 AND name=? AND version=?",
                      (session.get("name"),session.get("version"))).fetchone()
        return user(row)


def allowed(account,project):
    return account["role"]==ADMIN or project in account["scope"]


def projects(account):
    return [p for p in db.query("SELECT * FROM projects ORDER BY id DESC") if allowed(account,p["name"])]


def change_password(account,old,new):
    if not 12<=len(new.strip())<=128:
        raise ValueError("新密码须为 12–128 个字符。")
    if not authenticate(account["name"],old,"修改密码"):
        raise ValueError("原密码错误或账号暂时锁定。")
    salt=secrets.token_bytes(16)
    with store() as c:
        c.execute("UPDATE users SET salt=?,secret=?,version=? WHERE name=? AND version=?",
                  (salt,password_hash(new,salt),secrets.token_hex(16),account["name"],account["version"]))
        log(c,account["name"],"修改密码")
