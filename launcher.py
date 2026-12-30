"""Run locally, or open the running platform on subsequent double-clicks."""
import http.client
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

URL="http://127.0.0.1:8501"


def ready():
    conn=http.client.HTTPConnection("127.0.0.1",8501,timeout=1)
    try:
        conn.request("GET","/_stcore/health")
        response=conn.getresponse()
        return response.status==200 and response.read().strip()==b"ok"
    except (OSError,http.client.HTTPException):
        return False
    finally:
        conn.close()


def main():
    if ready():
        webbrowser.open(URL)
        return 0
    process=subprocess.Popen([sys.executable,"-m","streamlit","run","app.py",
        "--server.address=127.0.0.1","--server.port=8501","--server.headless=true"],
        cwd=Path(__file__).resolve().parent)
    try:
        for _ in range(80):
            if process.poll() is not None:
                return process.returncode
            if ready():
                print("平台已启动，使用期间请保持此窗口打开。",URL)
                webbrowser.open(URL)
                break
            time.sleep(.25)
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        return 0


if __name__=="__main__":
    sys.exit(main())
