import os,sys,json,subprocess,secrets,socket,time,urllib.request,urllib.error,base64,concurrent.futures
from pathlib import Path
root=Path(__file__).resolve().parent
data=Path(__import__('tempfile').mkdtemp(prefix='ceramiq-qa-'))
with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
secret=secrets.token_urlsafe(32);password=secrets.token_urlsafe(24)
mode=os.environ.get('QA_AUTH_MODE','basic');cookie='' 
env=os.environ.copy();env.update(PORT=str(port),CERAMIQ_COURSE_ISOLATION='1',VAI_ORIGIN_SECRET=secret,CERAMIQ_COURSE_DATA_DIR=str(data),CERAMIQ_BASIC_AUTH_USER='qa',CERAMIQ_BASIC_AUTH_PASSWORD=password,CERAMIQ_AUTH_MODE=mode,OPENAI_API_KEY='',CERAMIQ_ENABLE_OPENAI_AGENT='0')
def req(path,uid=None,body=None,valid=True,method=None):
 h={'Authorization':'Basic '+base64.b64encode(('qa:'+password).encode()).decode()}
 if cookie:h['Cookie']=cookie
 if uid:h.update({'X-VAI-User-Id':uid,'X-VAI-Origin-Secret':secret if valid else 'invalid'})
 if body is not None:h['Content-Type']='multipart/form-data; boundary=qaBoundary'
 try:
  with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:'+str(port)+path,headers=h,data=body,method=method),timeout=10) as r:return r.status,r.read()
 except urllib.error.HTTPError as e:return e.code,e.read()
log=open(data.parent/'ceramiq-test.log','w')
p=subprocess.Popen([sys.executable,'server.py'],cwd=root,env=env,stdout=log,stderr=log)
try:
 for _ in range(100):
  try:
   if req('/api/healthz')[0]==200:break
  except OSError:pass
  time.sleep(.1)
 else:raise AssertionError('startup failed')
 if mode=='cookie':
  class NoRedirect(urllib.request.HTTPRedirectHandler):
   def redirect_request(self,*args,**kwargs):return None
  headers={'X-VAI-User-Id':'a','X-VAI-Origin-Secret':secret,'Content-Type':'application/json'}
  assert req('/login.html','a')[0]==200
  login=urllib.request.Request('http://127.0.0.1:'+str(port)+'/api/login',data=json.dumps({'username':'qa','password':password}).encode(),headers=headers)
  try:urllib.request.build_opener(NoRedirect).open(login)
  except urllib.error.HTTPError as e:
   assert e.code==303,e.code
   cookie=e.headers['Set-Cookie'].split(';')[0]
  assert cookie
 assert req('/')[0]==403
 assert req('/','a',valid=False)[0]==403
 assert req('/','a')[0]==200
 assert req('/server.py','a')[0]==403
 assert req('/','a',method='HEAD')[0]==405
 def post(uid):
  body=('--qaBoundary\r\nContent-Disposition: form-data; name="case_description"\r\n\r\nSYNTHETIC_'+uid+'\r\n--qaBoundary--\r\n').encode()
  status,b=req('/api/ceramiq/index',uid,body);assert status==200,(status,b[:100]);return json.loads(b)['case_id']
 with concurrent.futures.ThreadPoolExecutor(4) as pool:ids=list(pool.map(post,['a','b','a','b']))
 assert len(set(ids))==4
 for uid in ['a','b']:
  files=list((data/'users'/uid).glob('*/manifest.json'));assert len(files)==2
  for f in files:assert json.loads(f.read_text())['case_description']=='SYNTHETIC_'+uid
 assert req('/users/a/'+ids[0]+'/manifest.json','b')[0]==403
 assert req('/assets/../../server.py','a')[0]==403
 print(mode+' PASS: gateway required, two concurrent students isolated, unique IDs, private files and HEAD blocked; no paid API calls')
finally:p.terminate();p.wait(timeout=10);log.close()
