import json, time
TRACKS = {'alphabet': 'Alphabet A–Z', 'phonics': 'Short & Long Vowels', 'cvc': 'CVC Lab', 'stories': 'Mini Stories', 'vegetables': 'Vegetables', 'fruits': 'Fruits', 'wild': 'Wild Animals', 'farm': 'Farm Animals', 'verbs': 'Action Verbs', 'nouns': 'Everyday Nouns', 'colors': 'Colors', 'family': 'Family', 'bodyparts': 'Body Parts', 'transport': 'Transport', 'food': 'Food & Drinks', 'weather': 'Weather'}
def init(d):
    d.execute("CREATE TABLE IF NOT EXISTS student_learning(uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, route TEXT NOT NULL, visited INTEGER NOT NULL DEFAULT 0, favorite INTEGER NOT NULL DEFAULT 0, completed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(uid,route))")
def state(d,u):
    return [dict(r) for r in d.execute('SELECT route,visited,favorite,completed FROM student_learning WHERE uid=? ORDER BY visited DESC',(u['id'],))]
def send(a,d,u,csrf):
    if not u or u['role']!='student':return a.error('Student account required.',403)
    return a.send(200,json.dumps({'csrf':csrf,'items':state(d,u)}),'application/json; charset=utf-8')
def change(a,d,u,csrf,f):
    if u['role']!='student':return a.error('Student account required.',403)
    route=f.get('route'); action=f.get('action'); value=f.get('value')
    if route not in TRACKS or action not in ('visit','favorite','completed') or (action!='visit' and value not in ('0','1')):return a.error('Invalid learning action.',400)
    d.execute('INSERT OR IGNORE INTO student_learning(uid,route) VALUES(?,?)',(u['id'],route))
    if action=='visit':d.execute('UPDATE student_learning SET visited=? WHERE uid=? AND route=?',(int(time.time()*1000),u['id'],route))
    else:d.execute('UPDATE student_learning SET '+action+'=? WHERE uid=? AND route=?',(int(value),u['id'],route))
    d.commit();return send(a,d,u,csrf)
def report(d,u):
    rows=state(d,u); done=sum(r['completed'] for r in rows if r['route'] in TRACKS); fav=sum(r['favorite'] for r in rows if r['route'] in TRACKS)
    latest=next((r for r in rows if r['visited'] and r['route'] in TRACKS),None)
    resume=f'<a class="button" href="/classroom.html#lesson/{latest["route"]}">Continue: {TRACKS[latest["route"]]}</a>' if latest else '<a class="button" href="/classroom.html#lesson/alphabet">Start learning</a>'
    return f'<section class="card" dir="rtl"><h2>مساحة الطالب · التأسيس</h2><p>{done} / {len(TRACKS)} أقسام مكتملة بتأكيد الطالب · {fav} في المفضلة</p><progress max="{len(TRACKS)}" value="{done}"></progress><p>{resume} <a class="button" href="/classroom.html?student=1">فتح مساحة الطالب والمفضلة</a></p><p>الإكمال ذاتي وليس درجة امتحان.</p></section>'
