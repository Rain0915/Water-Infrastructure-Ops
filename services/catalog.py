import csv
from io import StringIO
from PIL import Image, ImageOps
from database import db
from services.retrieval import KINDS

STRUCTURES = ["水库", "大坝", "堤防", "水闸", "泵站", "渠道", "渡槽", "涵洞", "隧洞", "溢洪道", "其他"]
CATEGORIES = ["未分类", "裂缝", "渗漏", "管涌", "剥落", "露筋", "腐蚀", "冲刷", "沉降",
              "变形", "滑坡", "坍塌", "淤积", "堵塞", "空蚀", "止水损坏", "设备异常", "其他"]
LEVELS = ["未评估", "轻微", "一般", "严重", "危急"]


def thumbnail(path):
    with Image.open(db.ROOT / path) as image:
        image.thumbnail((720, 480))
        return ImageOps.pad(ImageOps.exif_transpose(image).convert("RGB"), (540, 340), color="#e8f1f5")


def export_csv(rows):
    fields = ["id", "name", "kind", "project", "structure", "location", "category",
              "severity", "tags", "notes", "created"]
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow("编号 文件名 素材类型 工程名称 工程类型 部位 病害分类 病害程度 特征标签 备注 入库时间".split())
    for row in rows:
        values = []
        for field in fields:
            value = KINDS[row[field]] if field == "kind" else str(row[field])
            if value.lstrip().startswith(("=", "+", "-", "@")):
                value = "'" + value
            values.append(value)
        writer.writerow(values)
    return out.getvalue().encode("utf-8-sig")
