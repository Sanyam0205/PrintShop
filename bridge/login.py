"""One-time Bambu login (handles the emailed verification code). Saves token to STATE_DIR."""
import getpass
import os

import requests

BASE = {"global": "https://api.bambulab.com", "china": "https://api.bambulab.cn"}
region = os.environ.get("BAMBU_REGION", "global")
state = os.environ.get("STATE_DIR", "/data")

email = input("Bambu email: ").strip()
password = getpass.getpass("Bambu password: ")
r = requests.post(f"{BASE[region]}/v1/user-service/user/login",
                  json={"account": email, "password": password}, timeout=30)
print("login status:", r.status_code, r.text[:500])
r.raise_for_status()
d = r.json()
if d.get("loginType") == "verifyCode":
    requests.post(f"{BASE[region]}/v1/user-service/user/sendemail/code",
                  json={"email": email, "type": "codeLogin"}, timeout=30)
    print("send code status:", _.status_code, _.text[:300])
    code = input("Code emailed to you: ").strip()
    r = requests.post(f"{BASE[region]}/v1/user-service/user/login",
                      json={"account": email, "code": code}, timeout=30)
    r.raise_for_status()
    d = r.json()
token = d.get("accessToken")
if not token:
    raise SystemExit(f"No token in response: keys={list(d)}")
with open(os.path.join(state, "bambu_token"), "w") as f:
    f.write(token)
os.chmod(os.path.join(state, "bambu_token"), 0o600)
print("Saved token.")
