import os, requests
from dotenv import load_dotenv
load_dotenv()
u = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
m = os.getenv("LLM_MODEL", "").strip()
k = os.getenv("LLM_API_KEY", "").strip()
print("url:", repr(u)); print("model:", repr(m)); print("key length:", len(k))
r = requests.post(f"{u}/chat/completions",
    headers={"Authorization": f"Bearer {k}", "Content-Type": "application/json"},
    json={"model": m, "messages": [{"role": "user", "content": "Say hi"}]}, timeout=45)
print(r.status_code); print(r.text[:600])