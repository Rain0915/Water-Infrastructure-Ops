"""Project-specific, source-backed references for the UI and read-only tools."""
import re

import pymupdf

from database import db
from services import access, operations, spatial


def init():
    spatial.init()
    with db.connection() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS kb_cards(
            id INTEGER PRIMARY KEY, project INTEGER NOT NULL REFERENCES projects,
            category TEXT NOT NULL, aliases TEXT, features TEXT, causes TEXT, measures TEXT,
            source TEXT, published INTEGER NOT NULL, editor TEXT, updated TEXT,
            UNIQUE(project,category));
        CREATE TABLE IF NOT EXISTS kb_clauses(
            id INTEGER PRIMARY KEY, project INTEGER NOT NULL REFERENCES projects,
            asset INTEGER NOT NULL REFERENCES assets, edition TEXT NOT NULL,
            article TEXT NOT NULL, page INTEGER NOT NULL, category TEXT NOT NULL,
            keywords TEXT, quote TEXT NOT NULL, published INTEGER NOT NULL,
            editor TEXT, updated TEXT, UNIQUE(project,asset,article,page,category));
        """)


def terms(value):
    return {s.casefold() for s in re.split(r"[,，、;；\s]+",value.strip()) if s}


def compact(text):
    return re.sub(r"\s+","",text)


class Library(spatial.Project):
    def admin(self):
        self.check()
        return access.current(self.account)["role"]==access.ADMIN

    def cards(self, drafts=False):
        show=self.admin() and drafts
        return db.query("""SELECT * FROM kb_cards WHERE project=? AND (published=1 OR ?)
                        ORDER BY category""",(self.pid,show))

    def card(self,category,aliases,features,causes,measures,source,published=False):
        self.check(admin=True)
        category=category.strip()
        operations.require(category,features)
        if published:
            operations.require(causes,measures,source)
        with operations.write() as c:
            c.execute("""INSERT INTO kb_cards(project,category,aliases,features,causes,measures,
                source,published,editor,updated) VALUES(?,?,?,?,?,?,?,?,?,datetime('now','localtime'))
                ON CONFLICT(project,category) DO UPDATE SET aliases=excluded.aliases,
                features=excluded.features,causes=excluded.causes,measures=excluded.measures,
                source=excluded.source,published=excluded.published,editor=excluded.editor,
                updated=excluded.updated""",(self.pid,category,aliases,features,causes,measures,
                                             source,published,self.actor))
        self.log("发布病害词条" if published else "保存词条草稿",category)

    def docs(self):
        self.check(admin=True)
        return {r["id"]:r for r in db.query("""SELECT id,name,path FROM assets
                WHERE kind='documents' AND project=? ORDER BY id DESC""",(self.name,))}

    def original(self,asset,page):
        record=self.docs().get(asset)
        if not record or page<1:
            raise ValueError("文档或页码无效。")
        if record["path"].lower().endswith(".pdf"):
            try:
                with pymupdf.open(db.ROOT/record["path"]) as pdf:
                    if page>len(pdf):
                        raise ValueError(f"页码超出范围，文档共 {len(pdf)} 页。")
                    return pdf[page-1].get_text()
            except (OSError,RuntimeError) as exc:
                raise ValueError("无法读取 PDF 原件。") from exc
        if page!=1:
            raise ValueError("纯文本文档统一使用第 1 页。")
        return db.query("SELECT body FROM assets WHERE id=?",(asset,))[0]["body"]

    def clauses(self,drafts=False):
        show=self.admin() and drafts
        return db.query("""SELECT k.*,a.name AS document FROM kb_clauses k
            JOIN assets a ON k.asset=a.id JOIN projects p ON k.project=p.id
            WHERE k.project=? AND a.project=p.name AND a.kind='documents'
            AND (k.published=1 OR ?) ORDER BY k.id DESC""",(self.pid,show))

    def clause(self,asset,edition,article,page,category,keywords,quote,published=False):
        self.check(admin=True)
        operations.require(edition,article,category,quote)
        if compact(quote) not in compact(self.original(asset,page)):
            raise ValueError("摘录与所选页的原文不一致，请直接复制连续原文。")
        with operations.write() as c:
            c.execute("""INSERT INTO kb_clauses(project,asset,edition,article,page,category,
                keywords,quote,published,editor,updated) VALUES(?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'))
                ON CONFLICT(project,asset,article,page,category) DO UPDATE SET edition=excluded.edition,
                keywords=excluded.keywords,quote=excluded.quote,published=excluded.published,
                editor=excluded.editor,updated=excluded.updated""",
                (self.pid,asset,edition.strip(),article.strip(),page,category.strip(),keywords,
                 quote.strip(),published,self.actor))
        self.log("发布规范摘录" if published else "保存条文草稿",f"文档 #{asset} · {article}")

    def withdraw(self,kind,item):
        self.check(admin=True)
        table={"词条":"kb_cards","条文":"kb_clauses"}[kind]
        with operations.write() as c:
            if not c.execute(f"""UPDATE {table} SET published=0,editor=?,updated=datetime('now','localtime')
                                  WHERE project=? AND id=?""",(self.actor,self.pid,item)).rowcount:
                raise ValueError("当前工程没有此记录。")
        self.log("撤回"+kind,item)

    def cases(self,category="",severity="",location="",keyword="",exclude=None):
        self.check()
        rows=db.query("""SELECT d.id,d.location,d.category,d.severity,h.action,h.note,h.created
                FROM changes h JOIN defects d ON h.defect=d.id JOIN visits v ON d.visit=v.id
                JOIN tasks t ON v.task=t.id WHERE t.project=? AND d.status='已闭环'
                ORDER BY d.id DESC,h.id""",(self.pid,))
        cases={}
        for r in rows:
            if r["id"]==exclude or (category and r["category"]!=category) or (severity and r["severity"]!=severity):
                continue
            if location.strip().casefold() not in r["location"].casefold():
                continue
            case=cases.setdefault(r["id"],{k:r[k] for k in ("id","location","category","severity")})
            case.setdefault("history",[]).append({k:r[k] for k in ("action","note","created")})
        return [c for c in cases.values() if keyword.strip().casefold() in
                " ".join(e["note"] for e in c["history"]).casefold()]

    def match(self,did):
        defect=self.defects().get(did)
        if not defect:
            raise LookupError("找不到本工程病害。")
        category=defect["category"]
        notes=db.query("SELECT note FROM changes WHERE defect=? AND action='登记病害'",(did,))
        context=" ".join([category,defect["location"],*(r["note"] for r in notes)]).casefold()
        exact={category.casefold()}-{"未分类","其他","无法判断",""}
        cards=[]
        categories=set(exact)
        for card in self.cards():
            names=terms(card["aliases"])|{card["category"].casefold()}
            if exact & names:
                cards.append(card)
                categories.update(names)
        matches=[]
        for clause in self.clauses():
            same=clause["category"].casefold() in categories
            hits=sorted(k for k in terms(clause["keywords"]) if len(k)>=2 and k in context)
            if same or hits:
                reasons=(["分类或别名一致"] if same else [])+["关键词 "+k for k in hits]
                matches.append(dict(clause,reasons=reasons,category_match=same))
        matches.sort(key=lambda x:(x["category_match"],len(x["reasons"])),reverse=True)
        related=[]
        for case in self.cases(exclude=did):
            if case["category"].casefold() not in categories:
                continue
            reasons=["同类病害"]
            if case["location"]==defect["location"]:
                reasons.append("同部位")
            if case["severity"]==defect["severity"] and defect["severity"]!="未评估":
                reasons.append("同程度")
            related.append(dict(case,reasons=reasons))
        related.sort(key=lambda x:len(x["reasons"]),reverse=True)
        return dict(defect_id=did,category=category,cards=cards,clauses=matches[:10],cases=related[:5])

