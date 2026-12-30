import secrets
import time
from services import access

def credentials():
    password=secrets.token_urlsafe(18)
    access.save_user("测试管理员","测试管理员",access.ADMIN,[],password,first=True,create=True)
    return ("测试管理员",password)

def logged_in(ui):
    credentials()
    ui.session_state.identity=dict(access.users()[0],last=time.time())
    return ui.run()
