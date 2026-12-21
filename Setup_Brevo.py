"""Configure Brevo SMTP on the machine that runs Englishot. No credentials in source."""
import getpass, json, os, ssl, smtplib, tempfile, webbrowser
from pathlib import Path
from email.message import EmailMessage
import email_service as mail
ROOT=Path(__file__).resolve().parent
DEST=ROOT/'mail_config.local.json'
SENDER='englishot.acadmy999@gmail.com'

def save(settings):
    fd,tmp=tempfile.mkstemp(prefix='.mail-',dir=ROOT)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(settings,f,indent=2)
        os.replace(tmp,DEST)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def setup():
    print('Englishot | Brevo email setup')
    print('Create and activate your account: https://www.brevo.com/')
    print('In Brevo verify your sender, then open Settings > SMTP & API > SMTP.')
    print('Generate an SMTP key (not an API key).')
    if input('Open Brevo in your browser now? [Y/n]: ').strip().lower()!='n':webbrowser.open('https://app.brevo.com/')
    sender=mail.normalize(input(f'Verified sender email [{SENDER}]: ').strip() or SENDER)
    username=input('SMTP Login (copy from Brevo): ').strip()
    if not username or username=='smtp-relay.brevo.com':raise ValueError('Use the Login value, not the SMTP server.')
    password=getpass.getpass('Brevo SMTP key (hidden): ').strip()
    if not password:raise ValueError('SMTP key is required.')
    to=mail.normalize(input('Send test message to [Enter = sender]: ').strip() or sender)
    settings={'host':'smtp-relay.brevo.com','port':587,'security':'starttls','username':username,'password':password,'sender':sender,'base_url':'http://127.0.0.1:8000'}
    msg=EmailMessage();msg['From']='Englishot <'+sender+'>';msg['To']=to;msg['Subject']='Englishot | Brevo connection test'
    msg.set_content('Englishot email connection test. This is not an activation code. If this message arrived, your mail transport is working.')
    with smtplib.SMTP(settings['host'],settings['port'],timeout=20) as client:
        client.ehlo();client.starttls(context=ssl.create_default_context());client.ehlo();client.login(username,password)
        rejected=client.send_message(msg)
        if rejected:raise smtplib.SMTPRecipientsRefused(rejected)
    save(settings)
    print('Brevo accepted the test email. Settings saved. Check inbox, spam and Brevo logs for delivery.')
    print('Restart Englishot, then register a test student. Do not share mail_config.local.json or the SMTP key.')

if __name__=='__main__':
    try:setup()
    except (OSError,ValueError,smtplib.SMTPException) as exc:
        print('Setup failed:',type(exc).__name__,'Existing saved settings unchanged. Check sender verification, SMTP credentials and connection.')
        raise SystemExit(1)
