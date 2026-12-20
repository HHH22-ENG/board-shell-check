import os, json, urllib.request

# 读取 Edge CDP 页面标题与地址，确认用户当前登录状态（不读取密码）
with urllib.request.urlopen('http://127.0.0.1:9222/json/list', timeout=5) as r:
    targets = json.load(r)
for t in targets:
    if t.get('type') == 'page':
        print(t.get('title'), '|', t.get('url'))
