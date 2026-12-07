import json, urllib.request, time, sys
p = open(sys.argv[1]).read()
body = {"model": "nemotron-bolt", "max_tokens": int(sys.argv[2]), "temperature": 0.4, "stream": True,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [{"role": "system", "content": "You are Marcus, a Salesforce CTA. Generate work_breakdown_structure. Output ONLY valid JSON."},
                     {"role": "user", "content": p}]}
req = urllib.request.Request("http://127.0.0.1:18084/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
out = []; t = time.time(); fin = None
with urllib.request.urlopen(req, timeout=2400) as r:
    for line in r:
        line = line.decode().strip()
        if line.startswith("data: ") and line != "data: [DONE]":
            c = json.loads(line[6:])["choices"][0]
            d = c.get("delta") or {}
            out.append(d.get("content") or d.get("reasoning_content") or d.get("reasoning") or "")
            fin = c.get("finish_reason") or fin
print("".join(out)); print(f"\n[{time.time()-t:.0f}s finish={fin}]")
