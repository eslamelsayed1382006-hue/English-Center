"""Local security controls. Production deployment still requires HTTPS and review."""
import time, sqlite3, threading, hashlib, html
from collections import deque, OrderedDict
LOCK=threading.Lock(); ATTEMPTS=OrderedDict()
def init(d):
    d.executescript('''CREATE TABLE IF NOT EXISTS suspended_users(uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS restricted_videos(vid TEXT PRIMARY KEY REFERENCES videos(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS video_access(vid TEXT REFERENCES videos(id) ON DELETE CASCADE,uid INTEGER REFERENCES users(id) ON DELETE CASCADE,PRIMARY KEY(vid,uid));''')
def suspended(d,uid):return bool(d.execute('SELECT 1 FROM suspended_users WHERE uid=?',(uid,)).fetchone())
def allow_attempt(ip,login,path):
    now=time.monotonic(); window=300; limit=30 if path=='/login' else 15
    with LOCK:
        # Bound memory; reject new buckets when full rather than evict active limits.
        while ATTEMPTS and next(iter(ATTEMPTS.values()))[-1]<=now-window:ATTEMPTS.popitem(last=False)
        keys=[(path,'ip',ip),(path,'account',hashlib.sha256(login.encode()).hexdigest())] if path in ('/login','/resend-verification') else [(path,'ip',ip)]
        for k in keys:
            q=ATTEMPTS.get(k,deque())
            while q and q[0]<=now-window:q.popleft()
            if len(q)>=(8 if k[1]=='account' else limit):return False
        if len(ATTEMPTS)+sum(k not in ATTEMPTS for k in keys)>20000:return False
        for k in keys:
            ATTEMPTS.setdefault(k,deque()).append(now);ATTEMPTS.move_to_end(k)
        return True
def video_allowed(d,u,r):
    if not u:return False
    if u['role'] in ('owner','admin','teacher'):return True
    return u['role']=='student' and bool(r['published']) and (not d.execute('SELECT 1 FROM restricted_videos WHERE vid=?',(r['id'],)).fetchone() or bool(d.execute('SELECT 1 FROM video_access WHERE vid=? AND uid=?',(r['id'],u['id'])).fetchone()))
def page(a,d,u,csrf,wrap):
    import admin_service as ad
    if not ad.admin(u):return a.error('Administrator access required.',403)
    students=d.execute("SELECT id,name,login FROM users WHERE role='student' ORDER BY name").fetchall()
    opts=[(s['id'],s['name']+' · '+s['login']) for s in students]
    body='<div class="dash-title"><span class="eyebrow">ENGLISHOT · SECURITY CENTER</span><h1>مركز الحماية</h1><p>إدارة الوصول للفيديوهات وحسابات الطلاب</p></div>'
    body+=ad.card('حماية الحسابات','<p>تقييد محاولات الدخول · إلغاء الجلسات · منع الحساب الموقوف من الوصول للمحتوى.</p>'+(''.join('<div class="tile"><b>'+ad.e(s['name'])+'</b> · '+('موقوف' if suspended(d,s['id']) else 'نشط')+ad.form('/security/account',ad.hidden('uid',s['id'])+ad.select('action','الإجراء',[('revoke','إنهاء الجلسات'),('suspend','إيقاف الحساب'),('restore','إعادة التفعيل')]),csrf,'تطبيق')+'</div>' for s in students) or '<p>لا توجد حسابات طلاب.</p>'))
    vids=d.execute('SELECT * FROM videos ORDER BY created DESC').fetchall()
    body+=ad.card('صلاحيات الفيديوهات',''.join('<div class="tile"><b>'+ad.e(v['title'])+'</b><p>'+('مقيد' if d.execute('SELECT 1 FROM restricted_videos WHERE vid=?',(v['id'],)).fetchone() else 'متاح لجميع الطلاب عند النشر')+'</p>'+ad.form('/security/video',ad.hidden('vid',v['id'])+ad.select('action','نوع الوصول',[('restrict','مقيد بصلاحية'),('free','متاح عند النشر')]),csrf,'حفظ')+(ad.form('/security/video',ad.hidden('vid',v['id'])+ad.select('uid','الطالب',opts)+ad.select('action','الصلاحية',[('grant','منح الوصول'),('revoke','إلغاء الوصول')]),csrf,'تطبيق') if opts else '')+'</div>' for v in vids) or '<p>لا توجد فيديوهات بعد.</p>')
    body+=ad.card('حدود الحماية','<p>علامة مائية على صفحات PDF المقيدة أو غير القابلة للتحميل. علامة مرئية على مشغل الفيديو. لا يمكن ضمان منع تصوير الشاشة أو تنزيل البث عبر أدوات خارجية. النسخة المحلية ليست جاهزة للنشر العام.</p>')
    return a.send(200,wrap('Security Center',body,u,csrf))
def change(a,d,u,csrf,path,f):
    import admin_service as ad
    if not ad.admin(u):return a.error('Administrator access required.',403)
    action=f.get('action','')
    if path=='/security/account':
        uid=f.get('uid','');r=d.execute("SELECT id FROM users WHERE id=? AND role='student'",(uid,)).fetchone()
        if not r or action not in ('suspend','restore','revoke'):return a.error('Invalid student or action.',400)
        if action=='suspend':d.execute('INSERT OR IGNORE INTO suspended_users VALUES(?)',(uid,))
        if action=='restore':d.execute('DELETE FROM suspended_users WHERE uid=?',(uid,))
        if action in ('suspend','revoke'):d.execute('DELETE FROM sessions WHERE uid=?',(uid,))
        ad.log(d,u,'Security: '+action+' student '+str(uid))
    elif path=='/security/video':
        vid=f.get('vid','');uid=f.get('uid','')
        if not d.execute('SELECT 1 FROM videos WHERE id=?',(vid,)).fetchone():return a.error('Video not found.',404)
        if action=='restrict':d.execute('INSERT OR IGNORE INTO restricted_videos VALUES(?)',(vid,))
        elif action=='free':
            d.execute('DELETE FROM restricted_videos WHERE vid=?',(vid,));d.execute('DELETE FROM video_access WHERE vid=?',(vid,))
        elif action in ('grant','revoke'):
            if not d.execute("SELECT 1 FROM users WHERE id=? AND role='student'",(uid,)).fetchone():return a.error('Invalid student.',400)
            if action=='grant':d.execute('INSERT OR IGNORE INTO video_access VALUES(?,?)',(vid,uid))
            else:d.execute('DELETE FROM video_access WHERE vid=? AND uid=?',(vid,uid))
        else:return a.error('Invalid action.',400)
        ad.log(d,u,'Security: '+action+' video '+vid)
    else:return a.error('Unknown action.',404)
    d.commit();return a.redirect('/security')
