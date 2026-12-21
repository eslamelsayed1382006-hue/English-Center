"""Local administration, central curriculum structure and authenticated documents."""
import html, os, re, secrets, time, hmac, json, sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, urlencode
from contextlib import closing
GRADES={'foundation':'التأسيس','prep1':'الأول الإعدادي','prep2':'الثاني الإعدادي','prep3':'الثالث الإعدادي','sec1':'الأول الثانوي','sec2':'الثاني الثانوي'}
STAFF={'owner','admin','teacher'}; ADMINS={'owner','admin'}
TYPES={'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp'}
LIMIT=500*1024*1024

def e(x):return html.escape(str(x),quote=True)
def init(d):
    d.executescript('''CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,title TEXT NOT NULL,grade TEXT NOT NULL,term TEXT NOT NULL,unit TEXT NOT NULL,description TEXT NOT NULL,filename TEXT NOT NULL,mime TEXT NOT NULL,size INTEGER NOT NULL,published INTEGER NOT NULL DEFAULT 0,paid INTEGER NOT NULL DEFAULT 0,download INTEGER NOT NULL DEFAULT 0,created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS document_access(docid TEXT REFERENCES documents(id) ON DELETE CASCADE,uid INTEGER REFERENCES users(id) ON DELETE CASCADE,PRIMARY KEY(docid,uid));
CREATE TABLE IF NOT EXISTS parent_links(parent_id INTEGER REFERENCES users(id) ON DELETE CASCADE,student_id INTEGER REFERENCES users(id) ON DELETE CASCADE,PRIMARY KEY(parent_id,student_id));
CREATE TABLE IF NOT EXISTS units(id INTEGER PRIMARY KEY,grade TEXT NOT NULL,term TEXT NOT NULL,title TEXT NOT NULL,description TEXT NOT NULL,published INTEGER NOT NULL DEFAULT 0,UNIQUE(grade,term,title));
CREATE TABLE IF NOT EXISTS admin_events(id INTEGER PRIMARY KEY,actor INTEGER REFERENCES users(id),action TEXT NOT NULL,created INTEGER NOT NULL);''')
    # Legacy first teacher account becomes owner; other teachers remain teachers.
    if not d.execute("SELECT 1 FROM users WHERE role='owner'").fetchone():
        d.execute("UPDATE users SET role='owner' WHERE id=(SELECT id FROM users WHERE role='teacher' ORDER BY id LIMIT 1)")

def log(d,u,action):d.execute('INSERT INTO admin_events(actor,action,created) VALUES(?,?,?)',(u['id'],action[:250],int(time.time())))
def storage(db):
    p=Path(os.environ.get('ENGLISHOT_DOCUMENT_DIR',str(Path(db).resolve().parent/'document_media')));p.mkdir(parents=True,exist_ok=True);return p

def form(action,content,csrf,label='Save'):
    return f'<form method="post" action="{e(action)}"><input type="hidden" name="csrf" value="{e(csrf)}">{content}<button type="submit">{e(label)}</button></form>'
def inp(name,label,value='',typ='text',extra=''):
    return f'<label>{e(label)}<input name="{e(name)}" type="{typ}" value="{e(value)}" required {extra}></label>'
def select(name,label,opts,value=''):
    return f'<label>{e(label)}<select name="{e(name)}">'+''.join(f'<option value="{e(k)}"'+(' selected' if str(k)==str(value) else '')+f'>{e(v)}</option>' for k,v in opts)+'</select></label>'
def check(name,label,on=False):return f'<label class="choice"><input type="checkbox" name="{name}" value="1"'+(' checked' if on else '')+f'> {e(label)}</label>'
def hidden(name,val):return f'<input type="hidden" name="{e(name)}" value="{e(val)}">'
def card(title,body):return f'<section class="card"><h2>{e(title)}</h2>{body}</section>'
def role(u):return u['role'] if u else ''
def staff(u):return role(u) in STAFF
def admin(u):return role(u) in ADMINS
def grade_fields(r=None):
    r=dict(r) if r else {};return select('grade','الصف',GRADES.items(),r.get('grade','foundation'))+select('term','الترم',[('1','الأول'),('2','الثاني')],r.get('term','1'))
def docs_fields(r=None):
    r=dict(r) if r else {};return inp('title','عنوان الملف',r.get('title',''),extra='maxlength="160"')+grade_fields(r)+f'<label>الوحدة (اختياري)<input name="unit" maxlength="120" value="{e(r.get("unit",""))}"></label><label>الوصف<textarea name="description" maxlength="3000">{e(r.get("description",""))}</textarea></label>'+check('published','منشور للطلاب',r.get('published',False))+check('paid','مقيد — يتطلب منح الوصول يدويًا',r.get('paid',False))+check('download','إظهار خيار تحميل الملف',r.get('download',False))
def allowed(d,u,r):
    return staff(u) or (role(u)=='student' and r['published'] and (not r['paid'] or d.execute('SELECT 1 FROM document_access WHERE docid=? AND uid=?',(r['id'],u['id'])).fetchone()))
def page(a,wrap,title,body,u,csrf):return a.send(200,wrap(title,body,u,csrf))
def home(a,d,u,csrf,wrap):
    if not staff(u):return a.error('Staff access required.',403)
    stats=[('Students',d.execute("SELECT count(*) FROM users WHERE role='student'").fetchone()[0]),('Videos',d.execute('SELECT count(*) FROM videos').fetchone()[0]),('Documents',d.execute('SELECT count(*) FROM documents').fetchone()[0]),('Units',d.execute('SELECT count(*) FROM units').fetchone()[0])]
    metrics='<div class="stats pro-stats">'+''.join(f'<div><b>{n}</b>{e(l)}</div>' for l,n in stats)+'</div>'
    items=[('▤','الصفوف والوحدات','/units','إنشاء وتعديل ونشر الوحدات'),('▶','الفيديوهات','/classroom.html?videos=1','رفع ونشر الفيديو'),('▧','مكتبة الملفات','/documents','PDF والصور والمذكرات'),('✓','الواجبات والامتحانات','/teacher','إدارة الكورسات والتقييمات'),('✎','السبورة','/classroom.html#board','شرح تفاعلي'),('↗','واجهة التعليم','/classroom.html','التأسيس والصفوف')]
    if admin(u):items.insert(0,('🛡','مركز الحماية','/security','صلاحيات الفيديوهات وإيقاف الحسابات'))
    if admin(u):items.insert(0,('♙','الحسابات والصلاحيات','/accounts','إنشاء الحسابات وربط ولي الأمر'))
    body=f'<div class="dash-title"><span class="eyebrow">ENGLISHOT · ADMIN STUDIO</span><h1>لوحة الإدارة المركزية</h1><p>{e(u["name"])} · {e(role(u).title())}</p></div>'+metrics+'<div class="admin-grid">'+''.join(f'<a class="admin-tile" href="{link}"><span class="admin-icon">{icon}</span><h2>{e(t)}</h2><p>{e(desc)}</p><b>فتح القسم ←</b></a>' for icon,t,link,desc in items)+'</div>'
    if admin(u):
        rows=d.execute('SELECT a.action,a.created,u.name FROM admin_events a LEFT JOIN users u ON a.actor=u.id ORDER BY a.id DESC LIMIT 15').fetchall()
        body+=card('آخر العمليات',''.join(f'<p>{e(r["name"] or "—")} · {e(r["action"])} · {time.strftime("%Y-%m-%d %H:%M",time.localtime(r["created"]))}</p>' for r in rows) or '<p>لا توجد عمليات مسجلة بعد.</p>')
    return page(a,wrap,'Admin Studio',body,u,csrf)
def accounts(a,d,u,csrf,wrap):
    if not admin(u):return a.error('Owner or admin required.',403)
    roles=[('student','Student'),('teacher','Teacher'),('parent','Parent')]+([('admin','Admin')] if role(u)=='owner' else [])
    body=card('إنشاء حساب',form('/manage/account',inp('name','الاسم',extra='maxlength="100"')+inp('login','اسم المستخدم',extra='maxlength="60"')+inp('password','كلمة المرور','', 'password','minlength="10" maxlength="256"')+select('role','الصلاحية',roles),csrf,'إنشاء الحساب'))
    users=d.execute('SELECT users.id,name,login,role,student_email.email,student_email.verified_at FROM users LEFT JOIN student_email ON users.id=student_email.uid ORDER BY users.id').fetchall();rows=[]
    for r in users:
        controls=''
        if r['id']!=u['id'] and r['role']!='owner' and (role(u)=='owner' or r['role']!='admin'):
            # Only reset credentials; do not change identities with existing grade records.
            controls=form('/manage/reset',hidden('uid',r['id'])+inp('password','كلمة مرور جديدة','','password','minlength="10" maxlength="256"'),csrf,'تغيير وإلغاء الجلسات')
        status=("مؤكد" if r["verified_at"] else "بانتظار التأكيد") if r["email"] else "حساب قديم / إداري بدون تأكيد بريد"
        email_info=f'<p>{e(r["email"] or "—")} · {e(status)}</p>' if r["role"]=="student" else ""
        rows.append(f'<div class="tile"><b>{e(r["name"])} · {e(r["role"].title())}</b><p>{e(r["login"])}</p>{email_info}{controls}</div>')
    parents=[(r['id'],r['name']+' · '+r['login']) for r in users if r['role']=='parent'];students=[(r['id'],r['name']+' · '+r['login']) for r in users if r['role']=='student']
    body+=card('ربط ولي الأمر بطالب',form('/manage/parent',select('parent','ولي الأمر',parents)+select('student','الطالب',students),csrf,'ربط') if parents and students else '<p>أنشئ حساب ولي أمر وحساب طالب أولًا.</p>')
    links=d.execute('SELECT p.id AS pid,s.id AS sid,p.name AS pn,s.name AS sn FROM parent_links l JOIN users p ON p.id=l.parent_id JOIN users s ON s.id=l.student_id').fetchall()
    body+=card('روابط أولياء الأمور',''.join(f'<p>{e(r["pn"])} → {e(r["sn"])}</p>'+form('/manage/unlink',hidden('parent',r['pid'])+hidden('student',r['sid']),csrf,'إلغاء الربط') for r in links) or '<p>لا توجد روابط.</p>')
    return page(a,wrap,'Accounts',body+card('الحسابات','<div class="grid">'+''.join(rows)+'</div>'),u,csrf)
def parent(a,d,u,csrf,wrap):
    if role(u)!='parent':return a.error('Parent access required.',403)
    students=d.execute("SELECT s.id,s.name FROM parent_links l JOIN users s ON s.id=l.student_id WHERE l.parent_id=? AND s.role='student'",(u['id'],)).fetchall();body='<div class="dash-title"><h1>Parent Dashboard</h1><p>نتائج الطلاب المرتبطين بحسابك فقط.</p></div>'
    for s in students:
        rows=d.execute('SELECT a.title,a.kind,t.score,t.maximum,t.feedback FROM submissions t JOIN activities a ON a.id=t.aid WHERE t.uid=? ORDER BY t.id DESC',(s['id'],)).fetchall()
        body+=card(s['name'],''.join(f'<div class="tile"><b>{e(r["title"])}</b><p>{e(r["kind"])} · {e(r["score"] if r["score"] is not None else "Pending")} / {r["maximum"]}</p><p>{e(r["feedback"] or "")}</p></div>' for r in rows) or '<p>لا توجد نتائج بعد.</p>')
    if not students:body+=card('Students','<p>اطلب من الإدارة ربط حساب الطالب.</p>')
    return page(a,wrap,'Parent Dashboard',body,u,csrf)
def units(a,d,u,csrf,wrap,q):
    if role(u) not in STAFF|{'student'}:return a.error('Access denied.',403)
    grade=q.get('grade',[''])[0];term=q.get('term',[''])[0];where=[];args=[]
    if grade in GRADES:where.append('grade=?');args.append(grade)
    if term in ('1','2'):where.append('term=?');args.append(term)
    if not staff(u):where.append('published=1')
    rows=d.execute('SELECT * FROM units'+(' WHERE '+' AND '.join(where) if where else '')+' ORDER BY grade,term,id',args).fetchall()
    body='<div class="dash-title"><h1>الصفوف والوحدات</h1><p>هيكل مركزي مشترك بين الحسابات، بدون محتوى منهجي افتراضي.</p></div><form method="get" action="/units" class="card">'+select('grade','الصف',[('','الكل')]+list(GRADES.items()),grade)+select('term','الترم',[('','الكل'),('1','الأول'),('2','الثاني')],term)+'<button>تصفية</button></form>'
    def fields(r=None):
        r=dict(r) if r else {};return grade_fields(r)+inp('title','اسم الوحدة',r.get('title',''),extra='maxlength="120"')+f'<label>الوصف (اختياري)<textarea name="description" maxlength="3000">{e(r.get("description",""))}</textarea></label>'+check('published','منشورة',r.get('published',False))
    if staff(u):body+=card('إضافة وحدة',form('/manage/unit',fields(),csrf,'حفظ الوحدة'))
    for r in rows:
        t=f'<p>{e(GRADES[r["grade"]])} · Term {r["term"]} · {"Published" if r["published"] else "Draft"}</p><p>{e(r["description"])}</p><a class="button" href="/documents?{urlencode({"grade":r["grade"],"term":r["term"],"unit":r["title"]})}">ملفات الوحدة</a>'
        if staff(u):t+='<details><summary>تعديل الوحدة</summary>'+form('/manage/unit',hidden('id',r['id'])+fields(r),csrf,'حفظ')+form('/manage/unit-delete',hidden('id',r['id']),csrf,'حذف الوحدة فقط')+'</details>'
        body+=card(r['title'],t)
    if not rows:body+=card('لا توجد وحدات','<p>في انتظار إضافة المحتوى.</p>')
    return page(a,wrap,'Units',body,u,csrf)
def documents(a,d,u,csrf,wrap,q):
    if role(u) not in STAFF|{'student'}:return a.error('Access denied.',403)
    grade=q.get('grade',[''])[0];term=q.get('term',[''])[0];unit=q.get('unit',[''])[0];where=[];args=[]
    for k,v in [('grade',grade),('term',term),('unit',unit)]:
        if v:where.append(k+'=?');args.append(v)
    rows=d.execute('SELECT * FROM documents'+(' WHERE '+' AND '.join(where) if where else '')+' ORDER BY created DESC',args).fetchall()
    body='<div class="dash-title"><span class="eyebrow">ENGLISHOT · DOCUMENT STUDIO</span><h1>مكتبة الملفات والمذكرات</h1><p>PDF · PNG · JPEG · WebP</p></div><form method="get" class="card">'+select('grade','الصف',[('','الكل')]+list(GRADES.items()),grade)+select('term','الترم',[('','الكل'),('1','الأول'),('2','الثاني')],term)+f'<label>الوحدة<input name="unit" value="{e(unit)}"></label><button>تصفية</button></form>'
    if staff(u):body+=card('رفع ملف جديد',f'<form id="docUpload" data-csrf="{e(csrf)}">'+docs_fields({'grade':grade or 'foundation','term':term or '1','unit':unit})+'<label>PDF أو صورة (حتى 500 MiB)<input type="file" name="file" accept=".pdf,.png,.jpg,.jpeg,.webp" required></label><progress id="docProgress" max="100" value="0" hidden></progress><button>رفع الملف</button><p id="docStatus" role="status"></p></form><script src="/document.js" defer></script>')
    students=d.execute("SELECT id,name,login FROM users WHERE role='student' ORDER BY name").fetchall() if staff(u) else []
    visible=0
    for r in rows:
        if not allowed(d,u,r):continue
        visible+=1;ident=r['id'];t=f'<p>{e(GRADES[r["grade"]])} · Term {e(r["term"])} · {e(r["unit"])} · {r["size"]/1024/1024:.2f} MiB</p><p>{e(r["description"])}</p><p>{"Published" if r["published"] else "Draft"} · {"Restricted" if r["paid"] else "Free"}</p><a class="button" href="/document?id={ident}">فتح وعرض الملف</a>'
        if staff(u) or r['download']:t+=f' <a class="button" href="/media/document/{ident}?download=1">تحميل</a>'
        if staff(u):
            t+='<details><summary>إدارة الملف</summary>'+form('/manage/doc-edit',hidden('id',ident)+docs_fields(r),csrf,'حفظ التعديل')+form('/manage/doc-delete',hidden('id',ident),csrf,'حذف الملف')
            if students:t+=form('/manage/doc-grant',hidden('id',ident)+select('uid','الطالب',[(x['id'],x['name']+' · '+x['login']) for x in students])+select('action','الوصول',[('grant','منح'),('revoke','إلغاء')]),csrf,'تطبيق الصلاحية')
            t+='</details>'
        body+=card(r['title'],t)
    if not visible:body+=card('المكتبة فارغة','<p>لا توجد ملفات متاحة حاليًا.</p>')
    return page(a,wrap,'Documents',body,u,csrf)

def get_doc(d,u,ident):
    r=d.execute('SELECT * FROM documents WHERE id=?',(ident,)).fetchone()
    return r if r and allowed(d,u,r) else None

def pdf_info(p):
    import fitz
    with fitz.open(p) as f:
        if f.needs_pass:raise ValueError('Password-protected PDF not supported.')
        return len(f)
def viewer(a,d,u,csrf,wrap,q,db):
    r=get_doc(d,u,q.get('id',[''])[0])
    if not r:return a.error('Document unavailable.',404)
    ident=r['id'];p=storage(db)/r['filename'];is_pdf=r['mime']=='application/pdf'
    if not p.is_file():return a.error('File missing.',404)
    try:pages=pdf_info(p) if is_pdf else 1
    except ImportError:return page(a,wrap,r['title'],card('PDF viewer','<p>Install PyMuPDF: python -m pip install -r requirements.txt</p>'+ (f'<a href="/media/document/{ident}?download=1">Download</a>' if staff(u) or r['download'] else '')),u,csrf)
    except Exception:return a.error('Could not open this PDF.',400)
    body=f'<div class="dash-title"><h1>{e(r["title"])}</h1><a class="button" href="/documents">رجوع للمكتبة</a></div><section class="card" id="docViewer" data-id="{ident}" data-pages="{pages}" data-staff="{int(staff(u))}"><div class="doc-tools"><button id="docPrev">←</button><span id="docPage">1 / {pages}</span><button id="docNext">→</button>'
    if staff(u):body+='<button id="docPen" aria-pressed="false">✎ قلم</button><label>اللون<input type="color" id="docColor" value="#153b78"></label><label>الحجم<input id="docWidth" type="range" min="1" max="20" value="4"></label><button id="docUndo">تراجع</button><button id="docClear">مسح الحبر</button><button id="docExport">حفظ الصفحة PNG</button>'
    body+='<button id="docZoomOut">−</button><button id="docZoomIn">+</button></div><p id="docViewStatus" role="status"></p><div id="docScroll"><div id="docSheet"><img id="docImage" alt="Document page" draggable="false"><canvas id="docInk"></canvas></div></div><p>الحبر مؤقت في جلسة العرض؛ يمكن حفظ الصفحة المشروحة كصورة.</p></section><script src="/document.js" defer></script>'
    return page(a,wrap,r['title'],body,u,csrf)
def media(a,d,u,path,q,db):
    m=re.fullmatch(r'/media/document/([0-9a-f]{32})(?:/page/(\d+))?',path)
    if not m:return a.error('Not found.',404)
    r=get_doc(d,u,m[1]);
    if not r:return a.error('File unavailable.',404)
    p=storage(db)/r['filename']
    if not p.is_file():return a.error('File missing.',404)
    if m[2]:
        try:
            if r['mime']=='application/pdf':
                import fitz
                with fitz.open(p) as f:
                    n=int(m[2])-1
                    if not 0<=n<len(f):return a.error('Page unavailable.',404)
                    pg=f[n]
                    if not staff(u) and (r['paid'] or not r['download']):
                        for x,y in ((.08,.18),(.25,.50),(.08,.82)):
                            pg.insert_text((pg.rect.width*x,pg.rect.height*y),f'Englishot | Student #{int(u["id"])}',fontsize=min(16,pg.rect.width/30),color=(.2,.3,.5),fill_opacity=.30,overlay=True)
                    scale=min(2.0,1800/max(pg.rect.width,pg.rect.height));data=pg.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False).tobytes('png')
                return a.send(200,data,'image/png')
            if m[2]!='1':return a.error('Page unavailable.',404)
        except (ImportError,ValueError,RuntimeError):return a.error('Unable to render this page.',400)
    elif not (staff(u) or r['download']):return a.error('Download not enabled.',403)
    a.send_response(200);a.send_header('Content-Type',r['mime']);a.send_header('Content-Length',str(p.stat().st_size));a.send_header('X-Content-Type-Options','nosniff');a.send_header('Cache-Control','private, no-store');a.send_header('Content-Disposition','attachment' if not m[2] else 'inline');a.end_headers()
    try:
        with p.open('rb') as f:
            while chunk:=f.read(256*1024):a.wfile.write(chunk)
    except (BrokenPipeError,ConnectionResetError):pass

def details(f):
    title=str(f.get('title','')).strip();grade=f.get('grade');term=f.get('term');unit=str(f.get('unit','')).strip();desc=str(f.get('description','')).strip()
    if not title or len(title)>160 or grade not in GRADES or term not in ('1','2') or len(unit)>120 or len(desc)>3000:raise ValueError('Invalid details.')
    return title,grade,term,unit,desc,int(f.get('published')=='1'),int(f.get('paid')=='1'),int(f.get('download')=='1')
def upload(a,d,u,csrf,db):
    def send(code,data):return a.send(code,json.dumps(data),'application/json; charset=utf-8')
    if not staff(u) or not hmac.compare_digest(csrf,a.headers.get('X-CSRF-Token','')):return send(403,{'error':'Staff access required.'})
    p=None
    try:
        f={k:v[0] for k,v in parse_qs(urlsplit(a.path).query,keep_blank_values=True).items()};title,grade,term,unit,desc,pub,paid,dl=details(f);ext=Path(f.get('filename','')).suffix.lower();n=int(a.headers.get('Content-Length','0'))
        if ext not in TYPES or not 0<n<=LIMIT:raise ValueError('PDF or image, up to 500 MiB.')
        first=a.rfile.read(min(n,32));ok=(ext=='.pdf' and first.startswith(b'%PDF-')) or (ext=='.png' and first.startswith(b'\x89PNG\r\n\x1a\n')) or (ext in ('.jpg','.jpeg') and first.startswith(b'\xff\xd8\xff')) or (ext=='.webp' and first[:4]==b'RIFF' and first[8:12]==b'WEBP')
        if not ok:raise ValueError('Unsupported file signature.')
        ident=secrets.token_hex(16);name=ident+ext;p=storage(db)/name
        with p.open('xb') as out:
            out.write(first);left=n-len(first)
            while left:
                chunk=a.rfile.read(min(left,1024*1024))
                if not chunk:raise ValueError('Upload interrupted.')
                out.write(chunk);left-=len(chunk)
        d.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(ident,title,grade,term,unit,desc,name,TYPES[ext],n,pub,paid,dl,int(time.time())));log(d,u,'Uploaded document '+title);d.commit();p=None
        return send(201,{'id':ident})
    except (ValueError,TypeError):return send(400,{'error':'Invalid file or details. Check file type and size.'})
    except Exception as ex:print('Document upload',ex);return send(500,{'error':'Upload failed.'})
    finally:
        if p:p.unlink(missing_ok=True)

def manage(a,d,u,csrf,path,f,db,new_user,pw_hash):
    if not staff(u):return a.error('Staff access required.',403)
    uid=u['id'];dest='/accounts'
    try:
        if path in ('/manage/account','/manage/reset','/manage/parent','/manage/unlink'):
            if not admin(u):return a.error('Admin access required.',403)
            if path=='/manage/account':
                name=f['name'].strip();login=f['login'].strip().lower();password=f['password'];r=f['role'];roles={'student','teacher','parent'}|({'admin'} if role(u)=='owner' else set())
                if r not in roles or not 1<=len(name)<=100 or not 1<=len(login)<=60 or not 10<=len(password)<=256:raise ValueError('Invalid account details.')
                new_user(d,name,login,password,r);log(d,u,'Created '+r+' '+login)
            elif path=='/manage/reset':
                target=d.execute('SELECT * FROM users WHERE id=?',(int(f['uid']),)).fetchone();password=f['password']
                if not target or target['id']==uid or target['role']=='owner' or (target['role']=='admin' and role(u)!='owner'):return a.error('Account protected.',403)
                if not 10<=len(password)<=256:raise ValueError('Password length: 10–256.')
                salt=secrets.token_hex(16);d.execute('UPDATE users SET salt=?,hash=? WHERE id=?',(salt,pw_hash(password,salt),target['id']));d.execute('DELETE FROM sessions WHERE uid=?',(target['id'],));log(d,u,'Reset password for '+target['login'])
            else:
                p=int(f['parent']);s=int(f['student']);pr=d.execute('SELECT role FROM users WHERE id=?',(p,)).fetchone();sr=d.execute('SELECT role FROM users WHERE id=?',(s,)).fetchone()
                if not pr or pr['role']!='parent' or not sr or sr['role']!='student':raise ValueError('Invalid parent or student.')
                if path.endswith('/unlink'):d.execute('DELETE FROM parent_links WHERE parent_id=? AND student_id=?',(p,s))
                else:d.execute('INSERT OR IGNORE INTO parent_links VALUES(?,?)',(p,s))
                log(d,u,'Updated parent link')
        elif path in ('/manage/unit','/manage/unit-delete'):
            dest='/units'
            if path.endswith('-delete'):d.execute('DELETE FROM units WHERE id=?',(int(f['id']),));log(d,u,'Deleted unit metadata')
            else:
                title,grade,term,_,desc,pub,_,_=details(f)
                if len(title)>120:raise ValueError('Unit title too long.')
                if f.get('id'):d.execute('UPDATE units SET grade=?,term=?,title=?,description=?,published=? WHERE id=?',(grade,term,title,desc,pub,int(f['id'])))
                else:d.execute('INSERT INTO units(grade,term,title,description,published) VALUES(?,?,?,?,?)',(grade,term,title,desc,pub))
                log(d,u,'Saved unit '+title)
        elif path in ('/manage/doc-edit','/manage/doc-delete','/manage/doc-grant'):
            dest='/documents';r=d.execute('SELECT * FROM documents WHERE id=?',(f['id'],)).fetchone()
            if not r:return a.error('File missing.',404)
            if path.endswith('-delete'):
                d.execute('DELETE FROM documents WHERE id=?',(r['id'],));log(d,u,'Deleted document '+r['title']);d.commit();(storage(db)/r['filename']).unlink(missing_ok=True);return a.redirect(dest)
            elif path.endswith('-edit'):
                vals=details(f);d.execute('UPDATE documents SET title=?,grade=?,term=?,unit=?,description=?,published=?,paid=?,download=? WHERE id=?',(*vals,r['id']));log(d,u,'Edited document '+r['title'])
            else:
                target=d.execute("SELECT id FROM users WHERE id=? AND role='student'",(int(f['uid']),)).fetchone()
                if not target:raise ValueError('Choose a student.')
                if f['action']=='grant':d.execute('INSERT OR IGNORE INTO document_access VALUES(?,?)',(r['id'],target['id']))
                elif f['action']=='revoke':d.execute('DELETE FROM document_access WHERE docid=? AND uid=?',(r['id'],target['id']))
                else:raise ValueError('Invalid action.')
                log(d,u,'Updated access to '+r['title'])
        else:return a.error('Unknown action.',404)
        d.commit();return a.redirect(dest)
    except (ValueError,KeyError,sqlite3.IntegrityError):return a.error('Invalid or duplicate entry. Check your details.',400)
