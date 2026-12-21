"""Authenticated video library, local storage, streaming and publishing."""
import security_service as security
import json, os, re, secrets, time, hmac
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from contextlib import closing
MAX=1024*1024*1024
GRADES={'foundation','prep1','prep2','prep3','sec1','sec2'}
TYPES={'.mp4':'video/mp4','.webm':'video/webm','.ogg':'video/ogg','.ogv':'video/ogg','.mov':'video/quicktime','.m4v':'video/mp4'}
def init(d):
    d.execute('''CREATE TABLE IF NOT EXISTS videos(id TEXT PRIMARY KEY,title TEXT NOT NULL,grade TEXT NOT NULL,term TEXT NOT NULL,unit TEXT NOT NULL,description TEXT NOT NULL,filename TEXT NOT NULL,mime TEXT NOT NULL,size INTEGER NOT NULL,published INTEGER NOT NULL DEFAULT 0,created INTEGER NOT NULL)''')
def root(db):
    p=Path(os.environ.get('ENGLISHOT_MEDIA_DIR',str(Path(db).resolve().parent/'video_media')));p.mkdir(parents=True,exist_ok=True);return p
def send(a,code,data):return a.send(code,json.dumps(data,ensure_ascii=False),'application/json; charset=utf-8')
def fail(a,code,msg):return send(a,code,{'error':msg})
def fields(q):
    title=str(q.get('title','')).strip();grade=q.get('grade');term=str(q.get('term','1'));unit=str(q.get('unit','')).strip();desc=str(q.get('description','')).strip()
    if not title or len(title)>160 or grade not in GRADES or term not in ('1','2') or len(unit)>120 or len(desc)>3000:raise ValueError('Invalid video details.')
    return title,grade,term,unit,desc,1 if str(q.get('published','0'))=='1' else 0
def get(a,d,u,csrf,path,db):
    if not u or u['role']=='parent':return fail(a,403,'Learning account required.')
    teacher=u['role'] in ('owner','admin','teacher')
    if path=='/api/videos':
        rows=d.execute('SELECT id,title,grade,term,unit,description,mime,size,published,created FROM videos '+('' if teacher else 'WHERE published=1 ' )+'ORDER BY created DESC').fetchall()
        return send(a,200,{'teacher':teacher,'csrf':csrf if teacher else '', 'videos':[dict(r) for r in rows if security.video_allowed(d,u,r)]})
    m=re.fullmatch(r'/media/video/([0-9a-f]{32})',path)
    if not m:return fail(a,404,'Not found.')
    r=d.execute('SELECT * FROM videos WHERE id=?',(m[1],)).fetchone()
    if not r or not security.video_allowed(d,u,r):return fail(a,404,'Video unavailable.')
    p=root(db)/r['filename'];
    if not p.is_file():return fail(a,404,'Video file missing.')
    total=p.stat().st_size;start=0;end=total-1;status=200
    rg=a.headers.get('Range')
    if rg:
        match=re.fullmatch(r'bytes=(\d*)-(\d*)',rg.strip())
        if match and (match[1] or match[2]):
            if match[1]:start=int(match[1]);end=min(end,int(match[2])) if match[2] else end
            else:start=max(0,total-int(match[2]))
        if not match or not (match[1] or match[2]) or start>end or start>=total:
            a.send_response(416);a.send_header('Content-Range',f'bytes */{total}');a.send_header('Content-Length','0');a.end_headers();return
        status=206
    a.send_response(status);a.send_header('Content-Type',r['mime']);a.send_header('Accept-Ranges','bytes');a.send_header('Content-Length',str(end-start+1));a.send_header('Cache-Control','private, no-store');a.send_header('X-Content-Type-Options','nosniff');a.send_header('Content-Disposition','inline')
    if status==206:a.send_header('Content-Range',f'bytes {start}-{end}/{total}')
    a.end_headers()
    try:
        with p.open('rb') as f:
            f.seek(start);left=end-start+1
            while left:
                chunk=f.read(min(left,256*1024))
                if not chunk:break
                a.wfile.write(chunk);left-=len(chunk)
    except (BrokenPipeError,ConnectionResetError):pass

def post(a,d,u,csrf,path,db):
    if not u or u['role'] not in ('owner','admin','teacher') or not hmac.compare_digest(csrf,a.headers.get('X-CSRF-Token','')):return fail(a,403,'Teacher access required.')
    p=None
    try:
        n=int(a.headers.get('Content-Length','0'))
        if path=='/api/videos/upload':
            q={k:v[0] for k,v in parse_qs(urlsplit(a.path).query,keep_blank_values=True).items()};title,grade,term,unit,desc,pub=fields(q)
            ext=Path(q.get('filename','')).suffix.lower()
            if ext not in TYPES or not 0<n<=MAX:return fail(a,400,'Choose MP4, WebM, MOV or Ogg (maximum 1 GB).')
            ident=secrets.token_hex(16);name=ident+ext;p=root(db)/name
            # Basic container signature validation, not transcoding or malware scanning.
            first=a.rfile.read(min(n,64));ok=(ext in ('.mp4','.mov','.m4v') and len(first)>=12 and first[4:8] in (b'ftyp',b'moov',b'mdat',b'wide',b'free')) or (ext=='.webm' and first[:4]==b'\x1a\x45\xdf\xa3') or (ext in ('.ogg','.ogv') and first[:4]==b'OggS')
            if not ok:return fail(a,400,'The file is not a supported video container.')
            with p.open('xb') as f:
                f.write(first);left=n-len(first)
                while left:
                    chunk=a.rfile.read(min(left,1024*1024))
                    if not chunk:raise ValueError('Upload interrupted.')
                    f.write(chunk);left-=len(chunk)
            d.execute('INSERT INTO videos VALUES(?,?,?,?,?,?,?,?,?,?,?)',(ident,title,grade,term,unit,desc,name,TYPES[ext],n,pub,int(time.time())));d.commit();p=None
            return send(a,201,{'id':ident})
        if n<=0 or n>16000:return fail(a,400,'Invalid request.')
        q=json.loads(a.rfile.read(n));ident=q.get('id','');r=d.execute('SELECT * FROM videos WHERE id=?',(ident,)).fetchone()
        if not r:return fail(a,404,'Video not found.')
        if path=='/api/videos/edit':
            title,grade,term,unit,desc,pub=fields(q);d.execute('UPDATE videos SET title=?,grade=?,term=?,unit=?,description=?,published=? WHERE id=?',(title,grade,term,unit,desc,pub,ident));d.commit()
        elif path=='/api/videos/delete':
            d.execute('DELETE FROM videos WHERE id=?',(ident,));d.commit();(root(db)/r['filename']).unlink(missing_ok=True)
        else:return fail(a,404,'Unknown action.')
        return send(a,200,{'ok':True})
    except (ValueError,TypeError,KeyError,json.JSONDecodeError) as e:return fail(a,400,str(e) or 'Invalid data.')
    except (OSError,Exception) as e:
        print('Video error:',type(e).__name__,str(e));return fail(a,500,'Could not save video. Check available storage.')
    finally:
        if p is not None:p.unlink(missing_ok=True)
