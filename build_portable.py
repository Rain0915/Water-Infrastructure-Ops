"""Build a Windows portable distribution from an explicit application allowlist."""
import sys,shutil,zipfile,hashlib
from pathlib import Path

out=Path("release")
root=out/"Tangshu-0.9.1"
run=root/"runtime"
base=Path(sys.base_prefix)
skip=shutil.ignore_patterns("__pycache__","*.pyc","*.pyo","*.pdb")
if "runtime" in sys.argv:
    run.mkdir(parents=True)
    for f in [base/"python.exe",base/"LICENSE.txt",*base.glob("*.dll")]:
        shutil.copy2(f,run/f.name)
    for folder in ("DLLs","Lib"):
        shutil.copytree(base/folder,run/folder,ignore=lambda d,n: skip(d,n) | ({"site-packages","test","idlelib","tkinter","ensurepip"} if Path(d)==base/"Lib" else set()))
    shutil.copytree(Path(sys.prefix)/"Lib/site-packages",run/"Lib/site-packages",ignore=skip)
    print("runtime ready")
    sys.exit()
for f in ["app.py","theme.css","launcher.py","requirements.txt","README.md",".env.example",
          ".streamlit/config.toml","data/models/bge/tokenizer.json","data/models/bge/model_quantized.onnx",
          "portable.py","samples_demo.py","START.cmd","DEMO.cmd","GUIDE.txt","NOTICES.txt"]:
    (root/f).parent.mkdir(exist_ok=True,parents=True)
    shutil.copy2(f,root/f)
import json
from PIL import Image
samples=json.loads(Path("samples/index.txt").read_text("utf-8-sig"))
for item in samples:
    if item["photo"]:
        with Image.open(Path("samples")/item["photo"]) as img:
            img.load()
chosen={item[key] for item in samples for key in ("doc","photo")}|{"index.txt"}
for folder in ["services","pages","backend","database","samples"]:
    (root/folder).mkdir(exist_ok=True)
    for f in Path(folder).iterdir():
        if folder=="samples" and f.name not in chosen:
            continue
        if f.suffix in {".py",".html",".jpg",".png",".md",".txt"}:
            shutil.copy2(f,root/f)
for folder in ["documents","uploads","images"]:
    (root/"data"/folder).mkdir(exist_ok=True)
if "zip" in sys.argv:
    archive=out/(root.name+"-Windows-x64.zip")
    with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for f in sorted(root.rglob("*")):
            if "__pycache__" in f.parts or f.suffix==".pyc":continue
            assert f.suffix not in (".sqlite3",".db") and f.name!=".env" and "backups" not in f.parts
            z.write(f,f.relative_to(out))
    with archive.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    archive.with_suffix(".sha256").write_text(digest+"  "+archive.name+"\n")
    print(archive,archive.stat().st_size,digest)
