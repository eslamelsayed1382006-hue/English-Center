import getpass, json, os, ssl, smtplib, tempfile
from pathlib import Path
from email.message import EmailMessage
import email_service as mail

ROOT=Path(__file__).resolve().parent
DEST=ROOT/'mail_config.local.json'

def setup():
    print('Englishot | Gmail SMTP setup')
    print('Enable 2-Step Verification: https://myaccount.google.com/security')
    print('Create an app password: https://myaccount.google.com/apppasswords')
    username=mail.normalize(input('Sender Gmail address: '))
    password=''.join(getpass.getpass('Google app password (not your normal password): ').split())
    if not password: raise ValueError('App password is required.')
    url='http://127.0.0.1:8000'  # OTP requires no public verification link
    settings={'host':'smtp.gmail.com','port':587,'security':'starttls','username':username,'password':password,'sender':username,'base_url':url}
    for k,v in settings.items(): os.environ['ENGLISHOT_SMTP_'+k.upper()]=str(v)
    c=mail.config()
    if not c: raise ValueError('Invalid platform URL or configuration. Use an HTTPS origin or localhost.')
    to=mail.normalize(input('Send test message to [Enter for sender address]: ').strip() or username)
    msg=EmailMessage(); msg['From']='Englishot <'+username+'>'; msg['To']=to; msg['Subject']='Englishot | SMTP connection test'
    msg.set_content('Englishot email connection test. If you received this message, SMTP is working. This is a connection test, not an activation code.')
    with smtplib.SMTP(c['host'],c['port'],timeout=20) as s:
        s.ehlo(); s.starttls(context=ssl.create_default_context()); s.ehlo(); s.login(c['username'],c['password']); s.send_message(msg)
    fd,tmp=tempfile.mkstemp(prefix='.mail-',dir=ROOT)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f: json.dump(settings,f,indent=2)
        os.replace(tmp,DEST)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    print('SMTP accepted the test message. Configuration saved. Check inbox/spam for delivery.')
    print('OTP codes are entered inside the platform; no verification link is required.')
    print('Restart Englishot and register a test student. Never share mail_config.local.json.')

if __name__=='__main__':
    try: setup()
    except (OSError,ValueError,smtplib.SMTPException) as exc:
        print('Setup failed:',type(exc).__name__,'Check your app password, address, URL and connection. Existing settings unchanged.')
        raise SystemExit(1)
