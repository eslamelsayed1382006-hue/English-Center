"""Englishot local academy MVP. Python 3.10+, standard library only."""
import security_service as security
import video_service
import student_service
import portal_service
import email_service as mail
import admin_service as admin
import mimetypes, re, os, sqlite3, secrets, hashlib, hmac, html, json, time, argparse, getpass
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs, urlencode
from http.cookies import SimpleCookie
from contextlib import closing
ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get('ENGLISHOT_DB',str(ROOT/'academy.sqlite3')))
TEACHER='teacher'
def esc(v):return html.escape(str(v),quote=True)
def conn():
    d=sqlite3.connect(DB,timeout=10);d.row_factory=sqlite3.Row;d.execute('PRAGMA foreign_keys=ON');return d

def pw_hash(p,s):return hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(s),600000).hex()
def new_user(d,name,login,p,role):
    s=secrets.token_hex(16);d.execute('INSERT INTO users(name,login,salt,hash,role) VALUES(?,?,?,?,?)',(name,login,s,pw_hash(p,s),role))
def init():
    with closing(conn()) as d:
        d.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,name TEXT NOT NULL,login TEXT UNIQUE NOT NULL,salt TEXT NOT NULL,hash TEXT NOT NULL,role TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid INTEGER REFERENCES users(id) ON DELETE CASCADE,csrf TEXT NOT NULL,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS courses(id INTEGER PRIMARY KEY,title TEXT NOT NULL,description TEXT NOT NULL,route TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS enrollment(uid INTEGER REFERENCES users(id),cid INTEGER REFERENCES courses(id),PRIMARY KEY(uid,cid));
CREATE TABLE IF NOT EXISTS activities(id INTEGER PRIMARY KEY,cid INTEGER REFERENCES courses(id),kind TEXT NOT NULL,title TEXT NOT NULL,prompt TEXT NOT NULL,questions TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS submissions(id INTEGER PRIMARY KEY,aid INTEGER REFERENCES activities(id),uid INTEGER REFERENCES users(id),answer TEXT NOT NULL,score INTEGER,maximum INTEGER NOT NULL,feedback TEXT DEFAULT '',created INTEGER NOT NULL,UNIQUE(aid,uid));''')
        video_service.init(d)
        if not d.execute("SELECT 1 FROM users WHERE role IN ('teacher','owner')").fetchone():
            p=os.environ.get('ENGLISHOT_TEACHER_PASSWORD') or getpass.getpass('Create teacher password (at least 10 characters): ')
            if len(p)<10:raise SystemExit('Teacher password must contain at least 10 characters.')
            new_user(d,'Mr. Mohamed Mousa','teacher',p,'owner')
        admin.init(d)
        student_service.init(d)
        portal_service.init(d)
        mail.init(d)
        security.init(d)
        if not d.execute('SELECT 1 FROM courses').fetchone():
            d.executemany('INSERT INTO courses(title,description,route) VALUES(?,?,?)',[('Alphabet A–Z','Letter names and sounds.','alphabet'),('Phonics & CVC','Read and blend short-vowel words.','cvc'),('Vocabulary','Learn everyday English words.','vegetables'),('Mini Stories','Read and listen to short stories.','stories')])
        d.commit()

def form(action,body,csrf='',label='Save'):
    return f'<form method="post" action="{esc(action)}"><input type="hidden" name="csrf" value="{esc(csrf)}">{body}<button class="primary" type="submit">{esc(label)}</button></form>'
def field(name,label,typ='text',extra=''):
    return f'<label>{esc(label)}<input name="{esc(name)}" type="{esc(typ)}" required {extra}></label>'
def area(name,label,extra=''):
    return f'<label>{esc(label)}<textarea name="{esc(name)}" rows="4" required {extra}></textarea></label>'
def card(title,body):return f'<section class="card" id="{re.sub(r"[^a-z0-9]+","-",title.lower()).strip("-")}"><h2>{esc(title)}</h2>{body}</section>'
def metric(value,label):return f'<div><b>{esc(value)}</b>{esc(label)}</div>'
def shortcuts(items):return '<div class="dash-shortcuts">'+''.join(f'<a href="{esc(link)}">{esc(label)} <span>→</span></a>' for label,link in items)+'</div>'
def percent(a,b):return round(100*a/b) if b else 0
def wrap(title,body,user=None,csrf='',msg=''):
    nav='<a href="/">Home</a>'
    if user:
        nav+='<a class="button" href="/dashboard">'+('لوحة التحكم الرئيسية' if admin.staff(user) else 'My dashboard')+'</a>'
        if user['role']=='student':nav+='<a href="/classroom.html">التأسيس</a><a href="/units">الوحدات</a><a href="/documents">المذكرات</a><a href="/student-videos">الفيديوهات</a>'
        elif user['role']!='parent':nav+='<a href="/classroom.html">Lessons</a><a href="/units">Units</a><a href="/documents">Documents</a><a href="/classroom.html?videos=1">Videos</a>'
        nav+=form('/logout','',csrf,'Sign out')
    else:nav+='<a class="button" href="/login">لوحة التحكم الرئيسية · تسجيل الدخول</a><a href="/register">Student registration</a>'
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} | Englishot</title><link rel="icon" href="/logo.webp"><link rel="stylesheet" href="/style.css"><header><a class="brand" href="/"><img src="/logo.webp" alt="Englishot logo"><span><b>Englishot</b><small>Mr. Mohamed Mousa</small></span></a><nav>{nav}<button type="button" id="themeToggle">☾ Night</button></nav></header><main>{'<p class="notice">'+esc(msg)+'</p>' if msg else ''}{body}</main><footer>Englishot · Learn. Speak. Grow.</footer><script src="/theme.js" defer></script></html>'''
class App(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):
        # Never log verification URL tokens.
        if urlsplit(self.path).path=="/verify-email":return
        super().log_message(fmt,*args)
    def end_headers(self):
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Permissions-Policy","camera=(self), microphone=(self), geolocation=()")
        self.send_header("Content-Security-Policy","frame-ancestors 'none'; object-src 'none'; base-uri 'self'")
        super().end_headers()
    def send_header(self,keyword,value):
        if keyword.lower()=="set-cookie" and os.environ.get("ENGLISHOT_SECURE_COOKIES")=="1" and "; secure" not in value.lower():value+="; Secure"
        super().send_header(keyword,value)
    def send(self,code,body,ctype='text/html; charset=utf-8',cookie=None):
        if isinstance(body,str):body=body.encode()
        self.send_response(code);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('Cache-Control','no-store')
        if cookie:self.send_header('Set-Cookie',cookie)
        self.end_headers();self.wfile.write(body)
    def redirect(self,path,cookie=None):
        self.send_response(303);self.send_header('Location',path);self.send_header('Cache-Control','no-store');self.send_header('Content-Length','0');
        if cookie:self.send_header('Set-Cookie',cookie)
        self.end_headers()
    def user(self,d):
        try:c=SimpleCookie(self.headers.get('Cookie',''));token=c['eo_session'].value
        except (KeyError,ValueError):return None,'',''
        u=d.execute('SELECT users.*,sessions.csrf FROM sessions JOIN users ON users.id=sessions.uid WHERE token=? AND expires>?',(token,int(time.time()))).fetchone()
        if u and security.suspended(d,u['id']):return None,'',''
        if u and d.execute('SELECT 1 FROM student_email WHERE uid=? AND verified_at IS NULL',(u['id'],)).fetchone():return None,'',''
        return (u,u['csrf'],token) if u else (None,'','')
    def error(self,message,code=400):self.send(code,wrap('Notice',card('Notice','<p>'+esc(message)+'</p><a class="button" href="/dashboard">Return</a>')))
    def do_GET(self):
        path=urlsplit(self.path).path; q=parse_qs(urlsplit(self.path).query)
        with closing(conn()) as d:
            u,csrf,_=self.user(d)
            if path.startswith('/media/document/'):
                return admin.media(self,d,u,path,q,DB)
            if path=='/api/videos' or path.startswith('/media/video/'):
                return video_service.get(self,d,u,csrf,path,DB)
            if path in ['/logo.webp','/style.css','/theme.js','/document.js']:
                f=ROOT/path[1:];return self.send(200,f.read_bytes(),'image/webp' if path.endswith('webp') else 'application/javascript; charset=utf-8' if path.endswith('.js') else 'text/css; charset=utf-8')
            if re.fullmatch(r'/audio/(?:sounds/[a-z]+|words/[a-z]+/[a-z]+)\.mp3|/images/(?:pig|dog|puppy)\.jpg',path):
                if not u:return self.error('Sign in required.',403)
                f=ROOT/path[1:]
                if f.is_file() and f.resolve().is_relative_to(ROOT):return self.send(200,f.read_bytes(),mimetypes.guess_type(str(f))[0] or 'application/octet-stream')
                return self.error('Media not installed.',404)
            if path=='/classroom.html':
                if not u:return self.redirect('/login')
                if u['role']=='parent':return self.error('Parent account: use dashboard.',403)
                if u['role']=='student':
                    if 'videos' in q:return self.redirect('/student-videos')
                    if 'student' in q:return self.redirect('/dashboard')
                    return self.send(200,(ROOT/'student_lesson.html').read_text(encoding='utf-8').replace('data-learner-id="preview"',f'data-learner-id="{int(u["id"])}"',1))
                return self.send(200,(ROOT/'classroom.html').read_text(encoding='utf-8').replace('<html lang="en">', f'<html lang="en" data-eo-server-role="{esc(u["role"])}">',1))
            if path=='/':
                body='<section class="hero"><div><span class="eyebrow">ENGLISH LEARNING ACADEMY</span><h1>English starts with <em>Englishot.</em></h1><p>Learn with Mr. Mohamed Mousa. Interactive phonics, vocabulary, stories, homework and assessments.</p><p dir="rtl">اتعلم الإنجليزي خطوة بخطوة مع مستر محمد موسى.</p><a class="button" href="'+('/dashboard' if u else '/register')+'">'+('لوحة التحكم الرئيسية' if u and admin.staff(u) else 'Open dashboard' if u else 'Create student account')+'</a> <a class="button outline" href="/login">لوحة التحكم · تسجيل الدخول</a></div><img src="/logo.webp" alt="Englishot official logo"></section><div class="grid">'+''.join(card(t,'<p>'+esc(x)+'</p>') for t,x in [('Interactive courses','Letters, phonics, vocabulary and stories.'),('Teacher studio','Manage courses, tasks and assessments.'),('Student progress','Submit homework and view exam results.')])+'</div>'
                return self.send(200,wrap('Home',body,u,csrf))
            if path=='/verify-email':
                a=SimpleCookie(self.headers.get('Cookie','')).get('eo_anon');return mail.verify_get(self,d,a.value if a else '')
            if path=='/resend-verification':return mail.resend_page(self,secrets.token_urlsafe(32))
            if path in ['/login','/register']:
                if u:return self.redirect('/dashboard')
                anon=secrets.token_urlsafe(32)
                return self.send(200,portal_service.auth_page(path,anon),cookie=f'eo_anon={anon}; Path=/; HttpOnly; SameSite=Strict; Max-Age=900')
            if not u:return self.redirect('/login')
            if path=='/api/student-learning':return student_service.send(self,d,u,csrf)
            if path=='/student-videos':
                if u['role']!='student':return self.error('Student account required.',403)
                return self.send(200,portal_service.videos(d,u,csrf))
            if path=='/dashboard':
                if u['role']=='student':return self.send(200,portal_service.dashboard(d,u,csrf))
                if admin.staff(u):return admin.home(self,d,u,csrf,wrap)
                if u['role']=='parent':return admin.parent(self,d,u,csrf,wrap)
            if path=='/security':return security.page(self,d,u,csrf,wrap)
            if path=='/accounts':return admin.accounts(self,d,u,csrf,wrap)
            if path=='/units':return admin.units(self,d,u,csrf,wrap,q)
            if path=='/documents':return admin.documents(self,d,u,csrf,wrap,q)
            if path=='/document':return admin.viewer(self,d,u,csrf,wrap,q,DB)
            if path=='/teacher' and not admin.staff(u):return self.error('Staff access required.',403)
            if path in ('/dashboard','/teacher'):
                return self.send(200,wrap('Dashboard',self.dashboard(d,u,csrf),u,csrf,q.get('msg',[''])[0]))
            if path=='/activity':
                a=d.execute('SELECT a.* FROM activities a JOIN enrollment e ON e.cid=a.cid WHERE a.id=? AND e.uid=?',(q.get('id',[''])[0],u['id'])).fetchone()
                if not a or u['role']!='student':return self.error('Activity unavailable.',404)
                if d.execute('SELECT 1 FROM submissions WHERE aid=? AND uid=?',(a['id'],u['id'])).fetchone():return self.redirect('/dashboard')
                f=f'<input type="hidden" name="aid" value="{a["id"]}"><p>{esc(a["prompt"])}</p>'
                if a['kind']=='exam':
                    for i,v in enumerate(json.loads(a['questions'])):
                        f+=f'<fieldset><legend>{i+1}. {esc(v[0])}</legend>'+''.join(f'<label class="choice"><input type="radio" name="q{i}" value="{j}" required>{esc(x)}</label>' for j,x in enumerate(v[1:5],1))+'</fieldset>'
                else:f+=area('answer','Your answer','maxlength="20000"')
                return self.send(200,wrap(a['title'],card(a['title'],form('/submit',f,csrf,'Submit answers')),u,csrf))
            return self.error('Page not found.',404)
    def dashboard(self,d,u,csrf):
        head=f'<div class="dash-title"><span class="eyebrow">{"TEACHER STUDIO" if admin.staff(u) else "STUDENT SPACE"}</span><h1>Welcome, {esc(u["name"])}</h1><p>Manage your English learning journey.</p></div>'
        courses=d.execute('SELECT * FROM courses ORDER BY id').fetchall()
        if admin.staff(u):
            opts=''.join(f'<option value="{c["id"]}">{esc(c["title"])}</option>' for c in courses)
            selector=f'<label>Course<select name="cid" required>{opts}</select></label>'
            count=d.execute("SELECT count(*) FROM users WHERE role='student'").fetchone()[0]
            sub=d.execute('SELECT s.*,u.name,a.title,a.kind FROM submissions s JOIN users u ON u.id=s.uid JOIN activities a ON a.id=s.aid ORDER BY s.id DESC').fetchall()
            pending=sum(r['score'] is None for r in sub)
            published=d.execute('SELECT count(*) FROM activities').fetchone()[0]
            head+='<div class="stats pro-stats">'+''.join(metric(v,l) for v,l in [(count,'Students'),(len(courses),'Courses'),(published,'Published activities'),(pending,'Awaiting grades')])+'</div>'
            head+=shortcuts([('Open classroom','/classroom.html'),('Manage videos','/classroom.html?videos=1'),('Whiteboard','/classroom.html#board'),('Create course','#create-course'),('Publish homework','#create-homework'),('Publish exam','#create-exam'),('Student roster','#student-roster'),('Review submissions','#results-submissions')])
            roster=d.execute("SELECT u.name,u.login,(SELECT count(*) FROM enrollment e WHERE e.uid=u.id) AS courses,(SELECT count(*) FROM submissions s WHERE s.uid=u.id) AS submitted FROM users u WHERE u.role='student' ORDER BY u.name").fetchall()
            table='<div class="table-scroll"><table><thead><tr><th>Student</th><th>Username</th><th>Courses</th><th>Submissions</th></tr></thead><tbody>'+''.join(f'<tr><td>{esc(r["name"])}</td><td>{esc(r["login"])}</td><td>{r["courses"]}</td><td>{r["submitted"]}</td></tr>' for r in roster)+'</tbody></table></div>' if roster else '<p>No registered students yet.</p>'
            head+=card('Student roster',table)
            head+='<div class="grid">'+card('Create course',form('/course',field('title','Course title')+area('description','Description')+'<label>Interactive lesson<select name="route"><option value="alphabet">Alphabet</option><option value="phonics">Short &amp; Long Vowels</option><option value="cvc">CVC</option><option value="vegetables">Vocabulary</option><option value="stories">Stories</option></select></label>',csrf,'Add course'))+card('Create homework',form('/task',selector+field('title','Homework title')+area('prompt','Instructions'),csrf,'Publish homework'))+card('Create exam',form('/exam',selector+field('title','Exam title')+area('questions','One question per line: question | A | B | C | D | correct number (1–4)'),csrf,'Publish exam'))+'</div>'
            head+=card('Courses','<div class="grid">'+''.join(f'<div class="tile"><b>{esc(c["title"])}</b><p>{esc(c["description"])}</p><a href="/classroom.html#lesson/{esc(c["route"])}">Open lesson →</a></div>' for c in courses)+'</div>')
            head+=card('Whiteboard','<a class="button" href="/classroom.html#board">Open teaching board</a>')
            rows=''
            for r in sub:
                ans=esc(r['answer']) if r['kind']=='homework' else 'MCQ answers: '+esc(r['answer'])
                rows+=f'<div class="tile"><b>{esc(r["name"])} · {esc(r["title"])}</b><p class="answer">{ans}</p><p>Score: {r["score"] if r["score"] is not None else "Pending"} / {r["maximum"]}</p>'
                if r['kind']=='homework':rows+=form('/grade',f'<input type="hidden" name="sid" value="{r["id"]}">'+field('score','Mark out of 100','number','min="0" max="100"')+'<label>Feedback<textarea name="feedback" rows="2">'+esc(r['feedback'])+'</textarea></label>',csrf,'Save grade')
                rows+='</div>'
            return head+card('Results & submissions',rows or '<p>No submissions yet.</p>')
        head+=student_service.report(d,u)
        enrolled={r['cid'] for r in d.execute('SELECT cid FROM enrollment WHERE uid=?',(u['id'],))}
        summary=d.execute('SELECT count(a.id) AS assigned,count(s.id) AS submitted,count(s.score) AS graded,COALESCE(sum(CASE WHEN s.score IS NOT NULL THEN s.score ELSE 0 END),0) AS points,COALESCE(sum(CASE WHEN s.score IS NOT NULL THEN s.maximum ELSE 0 END),0) AS possible FROM activities a JOIN enrollment e ON e.cid=a.cid AND e.uid=? LEFT JOIN submissions s ON s.aid=a.id AND s.uid=e.uid',(u['id'],)).fetchone()
        assigned,submitted=summary['assigned'],summary['submitted']
        pct=percent(submitted,assigned)
        grade=f'{percent(summary["points"],summary["possible"])}%' if summary['graded'] else '—'
        head+='<div class="stats pro-stats">'+''.join(metric(v,l) for v,l in [(len(enrolled),'Joined courses'),(assigned-submitted,'Pending activities'),(submitted,'Submitted'),(grade,'Graded points %')])+'</div>'
        head+=card('Activity progress',f'<p>{submitted} of {assigned} assigned activities submitted</p><progress max="100" value="{pct}">{pct}%</progress> <b>{pct}%</b>')
        head+=shortcuts([('Explore interactive lessons','/classroom.html'),('Watch videos','/classroom.html?videos=1'),('My courses','#courses'),('Homework and exams','#homework-exams-results')])
        tiles=''
        for c in courses:
            tiles+=f'<div class="tile"><b>{esc(c["title"])}</b><p>{esc(c["description"])}</p>'+(f'<a class="button" href="/classroom.html#lesson/{esc(c["route"])}">Open lesson</a>' if c['id'] in enrolled else form('/enroll',f'<input type="hidden" name="cid" value="{c["id"]}">',csrf,'Join course'))+'</div>'
        head+=card('Courses','<div class="grid">'+tiles+'</div>')
        activities=d.execute('SELECT a.*,s.score,s.maximum,s.feedback,s.id AS submitted FROM activities a JOIN enrollment e ON e.cid=a.cid AND e.uid=? LEFT JOIN submissions s ON s.aid=a.id AND s.uid=e.uid ORDER BY a.id DESC',(u['id'],)).fetchall()
        rows=''
        for a in activities:
            status=(f'Score: {a["score"] if a["score"] is not None else "Pending"} / {a["maximum"]}<p>{esc(a["feedback"] or "")}</p>' if a['submitted'] else f'<a class="button" href="/activity?id={a["id"]}">Start {esc(a["kind"])}</a>')
            rows+=f'<div class="tile"><b>{esc(a["title"])}</b><p>{esc(a["kind"]).title()}</p>{status}</div>'
        return head+card('Homework, exams & results',rows or '<p>No published activities for your courses yet.</p>')
    def do_POST(self):
        path=urlsplit(self.path).path
        if path=='/api/documents/upload':
            with closing(conn()) as d:
                u,csrf,_=self.user(d)
                return admin.upload(self,d,u,csrf,DB)
        if path.startswith('/api/videos/'):
            with closing(conn()) as d:
                u,csrf,_=self.user(d)
                return video_service.post(self,d,u,csrf,path,DB)
        try:
            n=int(self.headers.get('Content-Length',0))
            if n<0 or n>1000000:return self.error('Request too large.',413)
            raw=parse_qs(self.rfile.read(n).decode(),keep_blank_values=True);f={k:v[0] for k,v in raw.items()}
            with closing(conn()) as d:
                u,csrf,token=self.user(d)
                if path in ['/login','/register','/verify-email','/resend-verification','/resend-code']:
                    cookie=SimpleCookie(self.headers.get('Cookie',''));a=cookie.get('eo_anon')
                    if not a or not hmac.compare_digest(a.value,f.get('csrf','')):return self.error('Form expired. Reopen sign in.',403)
                    if path=='/verify-email':return mail.verify_post(self,d,a.value,f.get('code',''))
                    if path=='/resend-code':return mail.resend_code(self,d,a.value)
                    login=f.get('login','').strip().lower();p=f.get('password','')
                    if not security.allow_attempt(self.client_address[0],login,path):return self.error('Too many attempts. Try again in 5 minutes.',429)
                    if not login or len(login)>60 or len(p)>256:return self.error('Invalid username or password.')
                    if path=='/register':
                        name=f.get('name','').strip()
                        if not name or len(name)>100 or len(p)<10:return self.error('Enter a name and a password of at least 10 characters.')
                        grade=f.get('grade','foundation')
                        if grade not in admin.GRADES:return self.error('Invalid grade.')
                        email=mail.normalize(f.get('email',''));cfg=mail.config()
                        if not cfg:return mail.page(self,'البريد غير جاهز','لم يضبط مالك المنصة خدمة إرسال البريد بعد. لم يتم إنشاء الحساب.',503)
                        new_user(d,name,login,p,'student')
                        uid=d.execute('SELECT id FROM users WHERE login=?',(login,)).fetchone()['id']
                        d.execute('INSERT INTO student_profiles(uid,grade) VALUES(?,?)',(uid,grade))
                        d.execute('INSERT INTO student_email(uid,email) VALUES(?,?)',(uid,email));d.commit()
                        ok,msg=mail.issue(d,uid,cfg);return mail.begin(self,d,uid,msg,200 if ok else 503)
                    v=d.execute('SELECT * FROM users WHERE login=?',(login,)).fetchone()
                    if not v:
                        pw_hash(p,'00'*16)
                        return self.error('Incorrect username or password.',401)
                    if not hmac.compare_digest(v['hash'],pw_hash(p,v['salt'])) or security.suspended(d,v['id']):return self.error('Incorrect username or password.',401)
                    pending=d.execute('SELECT verified_at FROM student_email WHERE uid=?',(v['id'],)).fetchone()
                    if path=='/resend-verification':
                        if not pending or pending['verified_at']:return mail.page(self,'الحساب جاهز','يمكنك تسجيل الدخول مباشرة.')
                        cfg=mail.config()
                        if not cfg:return mail.page(self,'البريد غير جاهز','راجع إدارة المنصة.',503)
                        ok,msg=mail.issue(d,v['id'],cfg);return mail.begin(self,d,v['id'],msg,200 if ok else 429)
                    if pending and not pending['verified_at']:return mail.begin(self,d,v['id'],'أدخل الكود الذي وصلك بالبريد أو اطلب كودًا جديدًا.')
                    token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32);d.execute('DELETE FROM sessions WHERE expires<?',(int(time.time()),));d.execute('INSERT INTO sessions VALUES(?,?,?,?)',(token,v['id'],csrf,int(time.time())+86400));d.commit()
                    return self.redirect('/dashboard',f'eo_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400')
                if not u or not hmac.compare_digest(csrf,f.get('csrf','')):return self.error('Session expired or invalid form.',403)
                if path=='/logout':d.execute('DELETE FROM sessions WHERE token=?',(token,));d.commit();return self.redirect('/','eo_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')
                role=u['role'];uid=u['id']
                if path=='/api/student-learning':return student_service.change(self,d,u,csrf,f)
                if path.startswith('/security/'):return security.change(self,d,u,csrf,path,f)
                if path.startswith('/manage/'):return admin.manage(self,d,u,csrf,path,f,DB,new_user,pw_hash)
                if role in admin.STAFF and path=='/course':
                    if f['route'] not in ['alphabet','phonics','cvc','vegetables','stories']:raise ValueError('Invalid route.')
                    d.execute('INSERT INTO courses(title,description,route) VALUES(?,?,?)',(f['title'][:150],f['description'][:4000],f['route']))
                elif role in admin.STAFF and path in ['/task','/exam']:
                    cid=int(f['cid']);questions=[];kind='homework' if path=='/task' else 'exam';prompt=f.get('prompt','Answer all questions.')
                    if kind=='exam':
                        for line in f['questions'].splitlines():
                            if not line.strip():continue
                            a=[x.strip() for x in line.split('|')]
                            if len(a)!=6 or not all(a) or a[-1] not in ['1','2','3','4']:raise ValueError('Each exam line must contain question, four options and correct number 1–4, separated by |.')
                            questions.append(a)
                        if not 1<=len(questions)<=100:raise ValueError('Add between 1 and 100 questions.')
                    d.execute('INSERT INTO activities(cid,kind,title,prompt,questions) VALUES(?,?,?,?,?)',(cid,kind,f['title'][:150],prompt[:20000],json.dumps(questions)))
                elif role in admin.STAFF and path=='/grade':
                    score=int(f['score']);sid=int(f['sid'])
                    if not 0<=score<=100:raise ValueError('Grade must be between 0 and 100.')
                    d.execute("UPDATE submissions SET score=?,feedback=? WHERE id=? AND aid IN (SELECT id FROM activities WHERE kind='homework')",(score,f.get('feedback','')[:10000],sid))
                elif role=='student' and path=='/enroll':d.execute('INSERT OR IGNORE INTO enrollment VALUES(?,?)',(uid,int(f['cid'])))
                elif role=='student' and path=='/submit':
                    aid=int(f['aid']);a=d.execute('SELECT a.* FROM activities a JOIN enrollment e ON e.cid=a.cid WHERE a.id=? AND e.uid=?',(aid,uid)).fetchone()
                    if not a:return self.error('Not enrolled.',403)
                    score=None;maximum=100;answer=f.get('answer','')[:20000]
                    if a['kind']=='exam':
                        qs=json.loads(a['questions']);answers=[f.get('q'+str(i),'') for i in range(len(qs))]
                        if any(x not in ['1','2','3','4'] for x in answers):raise ValueError('Please answer every question.')
                        score=sum(v[-1]==answers[i] for i,v in enumerate(qs));maximum=len(qs);answer=json.dumps(answers)
                    elif not answer.strip():raise ValueError('Please enter your answer.')
                    d.execute('INSERT INTO submissions(aid,uid,answer,score,maximum,created) VALUES(?,?,?,?,?,?)',(aid,uid,answer,score,maximum,int(time.time())))
                else:return self.error('This action is not allowed for your account.',403)
                d.commit();return self.redirect(('/teacher' if admin.staff(u) else '/dashboard')+'?'+urlencode({'msg':'Saved successfully.'}))
        except sqlite3.IntegrityError:return self.error('اسم المستخدم أو البريد الإلكتروني مستخدم بالفعل، أو البيانات غير صالحة.')
        except (ValueError,KeyError) as e:return self.error(str(e) or 'Invalid form.')
        except Exception as e:print(type(e).__name__,e);return self.error('Unexpected server error.',500)
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8000);args=parser.parse_args();init();print(f'Englishot running at http://{args.host}:{args.port}',flush=True);ThreadingHTTPServer((args.host,args.port),App).serve_forever()
