import getpass,json,os
from pathlib import Path
import email_service as mail
print('Englishot email setup — use SMTP credentials from your email provider.')
security=input('Security (starttls / ssl) [starttls]: ').strip() or 'starttls'
if security not in ('starttls','ssl'):raise SystemExit('Invalid security setting.')
c={'security':security,'host':input('SMTP host: ').strip(),'port':int(input('SMTP port [587 for STARTTLS, 465 for SSL]: ').strip() or ('465' if security=='ssl' else '587')),'username':input('SMTP username: ').strip(),'password':getpass.getpass('SMTP password / app password: '),'sender':input('Verified sender email: ').strip(),'base_url':input('Platform URL (https://your-domain or http://127.0.0.1:8000 for local testing): ').strip()}
p=Path(__file__).with_name('mail_config.local.json')
# Validate before writing; keep credentials outside public routes and ZIP distributions.
mail.normalize(c['sender'])
for k,v in c.items():os.environ['ENGLISHOT_SMTP_'+k.upper()]=str(v)
if not mail.config():raise SystemExit('Invalid or incomplete settings.')
fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(c,f,indent=2)
print('Saved local SMTP configuration. Do not share mail_config.local.json.')
