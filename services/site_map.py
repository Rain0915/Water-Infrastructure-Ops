import base64
import json
from pathlib import Path
from services.spatial import station


def features(name,site,units,defects):
    points=[]
    def add(r,kind,label,status=""):
        if r.get("lon") is not None:
            points.append({"type":"Feature","geometry":{"type":"Point","coordinates":[r["lon"],r["lat"]]},
                           "properties":{"工程":name,"类型":kind,"名称":label,"状态":status,
                                         "桩号":station(r.get("station"))}})
    add(site,"工程",name)
    for unit in units.values():
        add(unit,"建筑物及部位",unit["path"])
    for did,d in defects.items():
        add(d,"已闭环" if d["status"]=="已闭环" else "未闭环",f"#{did} · {d['category']} · {d['location']}",d["status"])
    return points


def geojson(points):
    return json.dumps({"type":"FeatureCollection","features":points},ensure_ascii=False).encode("utf8")


def canvas(points,site):
    payload={"points":points,"bounds":json.loads(site["bounds"]) if site.get("bounds") else None,
             "image":base64.b64encode(site["background"]).decode() if site.get("background") else ""}
    encoded=base64.b64encode(json.dumps(payload,ensure_ascii=False).encode()).decode()
    return Path(__file__).with_name("map.html").read_text("utf-8-sig").replace("__DATA__",encoded)
