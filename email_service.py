"""Email verification for self-registered students. SMTP credentials stay on server."""
import hashlib, secrets, time, re, json, os, ssl, smtplib, hmac
from pathlib import Path
from email.message import EmailMessage
from urllib.parse import urlsplit, urlencode
from html import escape
import portal_service as portal
TTL=600
MAX_TRIES=5
MAX_SENDS=10
COOLDOWN=60

def init(d):
    d.execute("CREATE TABLE IF NOT EXISTS student_email(uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,email TEXT NOT NULL COLLATE NOCASE UNIQUE,verified_at INTEGER,token_hash TEXT UNIQUE,expires INTEGER NOT NULL DEFAULT 0,last_sent INTEGER NOT NULL DEFAULT 0)")

    cols={r[1] for r in d.execute('PRAGMA table_info(student_email)')}
    for name in ('attempts','send_count','window_start'):
        if name not in cols:d.execute(f'ALTER TABLE student_email ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0')
    d.execute('CREATE TABLE IF NOT EXISTS email_pending(ticket TEXT PRIMARY KEY,uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,expires INTEGER NOT NULL)')
    d.execute("UPDATE student_email SET token_hash=NULL,expires=0,last_sent=0 WHERE verified_at IS NULL AND token_hash IS NOT NULL AND token_hash NOT LIKE 'otp:%'")

def normalize(v):
    v=v.strip().lower()
    if len(v)>254 or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+",v) or len(v.split('@')[0])>64 or '..' in v:raise ValueError('أدخل بريدًا إلكترونيًا صحيحًا.')
    return v

def config():
    path=Path(os.environ.get('ENGLISHOT_MAIL_CONFIG',str(Path(__file__).with_name('mail_config.local.json'))))
    try:c=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    except (OSError,ValueError):return None
    for k in ('host','port','username','password','sender','base_url','security'):
        if os.environ.get('ENGLISHOT_SMTP_'+k.upper()):c[k]=os.environ['ENGLISHOT_SMTP_'+k.upper()]
    try:
        if not all(c.get(k) for k in ('host','port','sender','security')):return None
        b=urlsplit(c.get('base_url') or 'http://127.0.0.1:8000'); c['port']=int(c['port'])
        if b.scheme!='https' and not (b.scheme=='http' and b.hostname in ('localhost','127.0.0.1')):return None
        if not b.hostname or b.path not in ('','/') or b.query or b.fragment or b.username or b.password:return None
        if c['security'] not in ('ssl','starttls'):return None
        if not c.get('username') or not c.get('password'):return None
        normalize(c['sender']);return c
    except (ValueError,TypeError,KeyError):return None

def digest(token):return hashlib.sha256(token.encode()).hexdigest()

def send(c,to,token):
    msg=EmailMessage();msg['Subject']='Englishot | كود تفعيل حسابك';msg['From']='Englishot <'+c['sender']+'>';msg['To']=to
    msg.set_content(f'مرحبًا بك في Englishot!\nكود تفعيل حساب الطالب: {token}\nأدخل الكود في صفحة التسجيل. صالح لمدة 10 دقائق. لا تشاركه مع أحد.\nإذا لم تطلب التسجيل فتجاهل الرسالة.\nMr. Mohamed Mousa')
    msg.add_alternative(f'''<html lang="ar" dir="rtl"><body style="font-family:Arial;background:#edf7ff;padding:20px"><div style="max-width:550px;margin:auto;background:#fff;border-radius:18px;padding:28px;color:#123352"><h1 style="color:#115b96">Englishot</h1><p>Mr. Mohamed Mousa</p><h2>كود تفعيل حسابك</h2><p>اكتب الكود التالي في صفحة تأكيد البريد على المنصة:</p><p dir="ltr" style="text-align:center;letter-spacing:8px;font-size:36px;font-weight:bold;background:#d7efff;padding:20px;border-radius:12px">{token}</p><p>صالح لمدة 10 دقائق. لا تشارك الكود مع أي شخص. إذا لم تطلب التسجيل فتجاهل الرسالة.</p></div></body></html>''',subtype='html')
    ctx=ssl.create_default_context()
    if c['security']=='ssl':client=smtplib.SMTP_SSL(c['host'],c['port'],timeout=15,context=ctx)
    else:client=smtplib.SMTP(c['host'],c['port'],timeout=15)
    with client as s:
        if c['security']=='starttls':s.ehlo();s.starttls(context=ctx);s.ehlo()
        s.login(c['username'],c['password']);s.send_message(msg)

def issue(d,uid,c):
    now=int(time.time());token=f'{secrets.randbelow(1000000):06d}';salt=secrets.token_hex(16)
    stored='otp:'+salt+':'+digest(salt+token)
    d.execute('BEGIN IMMEDIATE')
    row=d.execute('SELECT * FROM student_email WHERE uid=? AND verified_at IS NULL',(uid,)).fetchone()
    if not row:d.rollback();return False,'الحساب غير متاح للتفعيل.'
    if now-row['last_sent']<COOLDOWN:d.rollback();return False,'انتظر دقيقة قبل طلب كود جديد.'
    count=row['send_count'] if now-row['window_start']<86400 else 0
    window=row['window_start'] if count else now
    if count>=MAX_SENDS:d.rollback();return False,'تم بلوغ الحد اليومي لإرسال الأكواد. حاول لاحقًا.'
    d.execute('UPDATE student_email SET token_hash=?,expires=?,last_sent=?,attempts=0,send_count=?,window_start=? WHERE uid=?',(stored,now+TTL,now,count+1,window,uid));d.commit()
    try:send(c,row['email'],token)
    except (OSError,smtplib.SMTPException,ValueError):return False,'تعذر إرسال الكود الآن. حاول مرة أخرى بعد دقيقة.'
    return True,'تم إرسال كود التفعيل إلى بريدك. تحقق من صندوق الوارد والرسائل غير المرغوب فيها.'

def page(a,title,message,code=200,extra='',cookie=None):
    body=f'<div class="auth" style="display:block;max-width:600px"><section class="glass"><span class="eyebrow">ENGLISHOT / EMAIL SECURITY</span><h1>{escape(title)}</h1><p>{escape(message)}</p>{extra}<p class="authfoot"><a href="/login">تسجيل الدخول</a> · <a href="/resend-verification">إعادة إرسال التأكيد</a></p></section></div>'
    return a.send(code,portal.wrap(title,body),cookie=cookie)

def pending(d,csrf):
    if not csrf or len(csrf)>128:return None
    return d.execute('SELECT e.uid,e.email FROM email_pending p JOIN student_email e ON e.uid=p.uid WHERE p.ticket=? AND p.expires>? AND e.verified_at IS NULL',(digest(csrf),int(time.time()))).fetchone()

def begin(a,d,uid,message,code=200):
    csrf=secrets.token_urlsafe(32)
    d.execute('DELETE FROM email_pending WHERE expires<=?',(int(time.time()),))
    d.execute('INSERT INTO email_pending VALUES(?,?,?)',(digest(csrf),uid,int(time.time())+1800));d.commit()
    return otp_page(a,d,csrf,message,code)

def otp_page(a,d,csrf,message='أدخل الكود المكون من 6 أرقام المرسل إلى بريدك.',code=200):
    r=pending(d,csrf)
    if not r:return page(a,'انتهت جلسة التأكيد','سجّل الدخول ببياناتك لاستكمال التفعيل.',403)
    hidden=f'<input type="hidden" name="csrf" value="{escape(csrf,quote=True)}">'
    extra=f'''<p style="direction:ltr;text-align:center;font-weight:bold;overflow-wrap:anywhere">{escape(r['email'])}</p><form method="post" action="/verify-email">{hidden}<label>كود التفعيل<input name="code" type="text" dir="ltr" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{{6}}" maxlength="6" required placeholder="000000" style="text-align:center;letter-spacing:.4em;font-size:28px"></label><button class="primary">تأكيد الكود وتفعيل الحساب</button></form><p>الكود صالح لمدة 10 دقائق. لديك 5 محاولات لكل كود.</p><form method="post" action="/resend-code">{hidden}<button>إعادة إرسال الكود (بعد دقيقة)</button></form>'''
    return page(a,'أدخل كود التفعيل',message,code,extra,cookie=f'eo_anon={csrf}; Path=/; HttpOnly; SameSite=Strict; Max-Age=1800')

def verify_get(a,d,csrf):
    return otp_page(a,d,csrf)

def verify_post(a,d,csrf,code):
    r=pending(d,csrf)
    if not r:return page(a,'انتهت جلسة التأكيد','سجّل الدخول لاستكمال التفعيل.',403)
    code=code.strip().translate(str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹','01234567890123456789'))
    d.execute('BEGIN IMMEDIATE')
    row=d.execute('SELECT * FROM student_email WHERE uid=?',(r['uid'],)).fetchone()
    now=int(time.time())
    if not row or row['verified_at'] or not row['token_hash'] or row['expires']<=now or row['attempts']>=MAX_TRIES:
        d.rollback();return otp_page(a,d,csrf,'الكود منتهي أو استُنفدت المحاولات. اطلب كودًا جديدًا.',400)
    parts=row['token_hash'].split(':')
    valid=len(parts)==3 and parts[0]=='otp' and re.fullmatch(r'[0-9]{6}',code) and hmac.compare_digest(parts[2],digest(parts[1]+code))
    if not valid:
        tries=row['attempts']+1
        d.execute('UPDATE student_email SET attempts=? WHERE uid=?',(tries,r['uid']));d.commit()
        return otp_page(a,d,csrf,f'الكود غير صحيح. المحاولات المتبقية: {MAX_TRIES-tries}.',400)
    d.execute('UPDATE student_email SET verified_at=?,token_hash=NULL,expires=0 WHERE uid=?',(now,r['uid']))
    d.execute('DELETE FROM email_pending WHERE uid=?',(r['uid'],));d.commit()
    return page(a,'تم تأكيد بريدك بنجاح','حسابك الآن مُفعّل. سجّل الدخول وابدأ التعلم.',extra='<a class="btn primary" href="/login">دخول المنصة ←</a>')

def resend_code(a,d,csrf):
    r=pending(d,csrf)
    if not r:return page(a,'انتهت جلسة التأكيد','سجّل الدخول لاستكمال التفعيل.',403)
    cfg=config()
    if not cfg:return otp_page(a,d,csrf,'خدمة البريد غير جاهزة.',503)
    ok,msg=issue(d,r['uid'],cfg);return otp_page(a,d,csrf,msg,200 if ok else 429)

def resend_page(a,csrf):
    extra=f'<form method="post" action="/resend-verification"><input type="hidden" name="csrf" value="{escape(csrf,quote=True)}"><label>اسم المستخدم<input name="login" required maxlength="60" autocomplete="username"></label><label>كلمة المرور<input type="password" name="password" required maxlength="256" autocomplete="current-password"></label><button class="primary">إعادة إرسال كود التفعيل</button></form>'
    return page(a,'إعادة إرسال كود التفعيل','أدخل بيانات حسابك لإرسال كود جديد.',extra=extra,cookie=f'eo_anon={csrf}; Path=/; HttpOnly; SameSite=Strict; Max-Age=900')
