import os, sqlite3, urllib.parse, json, base64, ctypes, ctypes.wintypes

def open_ro(path):
    uri = 'file:' + urllib.parse.quote(path.replace('\\', '/')) + '?mode=ro&immutable=1'
    return sqlite3.connect(uri, uri=True)

for prof in [r'%LOCALAPPDATA%\Microsoft\Edge\User Data\Default',
             r'%LOCALAPPDATA%\Microsoft\Edge\User Data\Profile 1',
             r'%LOCALAPPDATA%\Google\Chrome\User Data\Default']:
    base = os.path.expandvars(prof)
    db = os.path.join(base, 'Network', 'Cookies')
    if not os.path.exists(db):
        continue
    try:
        con = open_ro(db)
        rows = con.execute("select host_key, name, length(value), length(encrypted_value) from cookies where host_key like '%github%'").fetchall()
        print(base, '->', rows[:10])
        con.close()
    except Exception as e:
        print('ERR', base, e)
