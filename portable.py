"""Portable launcher with isolated demo and production stores."""
from pathlib import Path
import os
import sys
import subprocess
import time
import webbrowser
import http.client

ROOT=Path(__file__).resolve().parent


def ready(port):
    con=http.client.HTTPConnection("127.0.0.1",port,timeout=1)
    try:
        con.request("GET","/_stcore/health")
        return con.getresponse().read().strip()==b"ok"
    except (OSError,http.client.HTTPException):
        return False
    finally:
        con.close()


def main():
    os.chdir(ROOT)
    demo="--demo" in sys.argv
    port=8512 if demo else 8511
    os.environ["TANGSHU_DATA"]=str(ROOT/("demo_data" if demo else "data"))
    url=f"http://127.0.0.1:{port}"
    if not ready(port):
        if demo:
            from samples_demo import load
            load()
        proc=subprocess.Popen([sys.executable,"-E","-s","-B","-X","utf8","-m","streamlit","run","app.py",
            "--server.address=127.0.0.1",f"--server.port={port}","--server.headless=true",
            "--server.fileWatcherType=none","--browser.gatherUsageStats=false"])
        for i in range(90):
            if proc.poll() is not None:
                return proc.returncode or 1
            if ready(port):
                break
            time.sleep(.4)
        else:
            proc.terminate()
            return 1
    else:
        proc=None
    print("演示库" if demo else "正式库",url,"请保留此窗口，按 Ctrl+C 停止。",flush=True)
    if "--check" not in sys.argv:
        webbrowser.open(url)
    if proc:
        try:
            if "--check" in sys.argv:
                proc.terminate()
            return proc.wait() if "--check" not in sys.argv else 0
        except KeyboardInterrupt:
            proc.terminate()
    return 0


if __name__=="__main__":
    sys.exit(main())
