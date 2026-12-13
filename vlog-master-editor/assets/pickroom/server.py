from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs,unquote,quote
import sys,os,json,threading,uuid,shutil,mimetypes,re,zipfile,time,webbrowser,urllib.request,datetime,hashlib
from media import prepare,hashfile
from delivery import deliver
import focus
here=Path(__file__).resolve().parent
base=Path(os.environ.get('PICKSPACE',str(here))).resolve()
P=base/'projects';B=base/'backups';T=base/'temp'
dirs=['original','preview','thumb','live','live_h264']
for d in (P,B,T):d.mkdir(parents=True,exist_ok=True)
lock=threading.RLock();jobs={}
def uid():return uuid.uuid4().hex[:16]
def check(cond,msg='参数错误'):
 if not cond:raise ValueError(msg)
def safeid(k):
 check(isinstance(k,str) and re.fullmatch('[a-zA-Z0-9_-]{1,64}',k),'无效编号');return k
def getfile(id):return P/safeid(id)/'project.json'
def read(id):return json.loads(getfile(id).read_text('utf8'))
def save(d):
 f=getfile(d['id']);tmp=f.with_suffix('.tmp');tmp.write_text(json.dumps(d,ensure_ascii=False,separators=(',',':')),'utf8');os.replace(tmp,f)
def init():
 r=P/uid()
 for k in dirs:(r/k).mkdir(parents=True,exist_ok=True)
 return r
def title(s):
 check(isinstance(s,str) and 0<len(s.strip())<=90,'请输入 1–90 个字符的项目名');return s.strip()
def allprojects():
 out=[]
 for f in P.glob('*/project.json'):
  d=read(f.parent.name);out.append(dict(id=d['id'],name=d['name'],count=len(d['items'])))
 return sorted(out,key=lambda a:a['name'])
def snapshot(d):
 return {'format':'Pickroom/1','created':datetime.datetime.now().astimezone().isoformat(),'project':d}
def paths(x):
 k=safeid(x['id']);out={x['src']}
 if x.get('thumb'):out.add('thumb/'+k+'.jpg')
 if x.get('preview'):out.add(x['preview'])
 if x.get('live'):out.update(['live/'+k+'.mp4','live_h264/'+k+'.mp4'])
 if x.get('partner'):out.add(x['partner'])
 if x.get('deliveryStill'):
  check(x['deliveryStill']=='preview/'+k+'_masked.jpg' and isinstance(x.get('deliverySha'),str))
  out.add(x['deliveryStill'])
 for p in out:check(isinstance(p,str) and re.fullmatch(r'(original|preview|thumb|live|live_h264)/[a-zA-Z0-9_-]+\.[a-zA-Z0-9]{1,15}',p),'媒体路径无效')
 return out
def validmark(m,x):
 focus.validate(m)
 check(set(m)<=focus.FIELDS|set(['score','status','note','form','action','tags','role','inCut']))
 check(m.get('score',0) in range(6) and m.get('status','') in ('','保留','待定','不保留'))
 check(m.get('form','') in (('','仅静态照片','仅 Live 视频','静态＋Live') if x.get('live') else ('',)))
 check(m.get('action','') in ('','增加使用','减少使用','移除','加入成片'))
 check(m.get('role','') in ('','BGM','播报','音效','环境声','其他音频'))
 check(m.get('inCut','') in ('','已用','未用'))
 check(all(isinstance(m.get(k,''),str) and len(m.get(k,''))<=n for k,n in [('note',4000),('tags',600)]))
def package(d,job):
 try:
  files=sorted(set().union(*(paths(x) for x in d['items'])));folder=P/d['id'];job['total']=len(files)
  name=time.strftime('%Y%m%d-%H%M%S')+'-'+d['id']+'-'+uid()[:6]+'.zip';tmp=B/(name+'.part')
  check(sum((folder/f).stat().st_size for f in files)<shutil.disk_usage(B).free-10485760,'磁盘空间不足')
  with zipfile.ZipFile(tmp,'w',allowZip64=True) as z:
   z.writestr('records.json',json.dumps(snapshot(d),ensure_ascii=False))
   for i,f in enumerate(files):z.write(folder/f,'media/'+f);job['done']=i+1
  os.replace(tmp,B/name);job.update(file=name,status='ok')
 except Exception as e:
  if 'tmp' in locals():tmp.unlink(missing_ok=True)
  job.update(status='error',error=str(e))
def restore(file):
 z=zipfile.ZipFile(file) if zipfile.is_zipfile(file) else None
 try:
  if z:check(z.getinfo('records.json').file_size<200000000);a=json.loads(z.read('records.json'))
  else:check(file.stat().st_size<200000000);a=json.loads(file.read_text('utf-8-sig'))
  check(a.get('format')=='Pickroom/1','请使用本工具的项目记录 JSON 或完整 ZIP')
  d=a['project'];old=safeid(d['id']);items=d['items'];lookup={safeid(x['id']):x for x in items}
  check(len(lookup)==len(items));names=set()
  for x in items:
   check(x['kind'] in ('音频','图片','视频','其他') and isinstance(x.get('name'),str))
   check(isinstance(x.get('links',[]),list) and isinstance(x.get('meta',{}),dict))
   check(all(isinstance(x.get(q),str) for q in ['name','scene','path','date','time','cat','ext','sha']))
   check(isinstance(x.get('use'),list) and all(len(y)==3 and isinstance(y[0],(int,float)) and isinstance(y[1],(int,float)) and isinstance(y[2],str) and len(y[2])<=100 and not re.search(r'[<>&]',y[2]) for y in x['use']))
   check(all(isinstance(x.get(key,''),str) for key in ['scene','name','path','date','time','cat','orient','ext']) and isinstance(x.get('wave',[]),list) and all(type(v) in (int,float) and 0<=v<=100 for v in x.get('wave',[])))
   check(all(type(x.get(key,0)) in (int,float) for key in ['size','w','h']))
   check(type(x.get('live',0)) in (int,float) and type(x.get('duration',0)) in (int,float))
   names.update(paths(x))
  for k,m in d['marks'].items():validmark(m,lookup[k])
  focus.report(d)
  if not z:
   check(getfile(old).exists(),'此 JSON 只有记录。原项目不在本机，请使用完整 ZIP。')
   existing={x['id']:x for x in read(old)['items']}
   check(all(k in existing and existing[k]['sha']==x['sha'] and paths(x)<=paths(existing[k]) for k,x in lookup.items()),'本机原件和记录不匹配')
  else:check(sum(z.getinfo('media/'+f).file_size for f in names)<shutil.disk_usage(P).free-10485760,'磁盘空间不足')
  r=init()
  for f in names:
   if z:
    with z.open('media/'+f) as inp,(r/f).open('wb') as dest:shutil.copyfileobj(inp,dest,2**20)
   else:
    try:os.link(P/old/f,r/f)
    except OSError:shutil.copy2(P/old/f,r/f)
  if z:
   for x in items:
    check(hashfile(r/x['src'])==x['sha'],'原件校验失败')
    if x.get('deliveryStill'):check(hashfile(r/x['deliveryStill'])==x['deliverySha'],'交付副本校验失败')
    if x.get('partnerSha'):check(hashfile(r/'live'/(x['id']+'.mp4'))==x['partnerSha'],'配对原件校验失败')
  d.update(id=r.name,name=title(d['name'])[:82]+' · 恢复副本',rev=0);save(d);return d['id']
 except Exception:
  if 'r' in locals() and r.parent==P and not (r/'project.json').exists():shutil.rmtree(r,ignore_errors=True)
  raise
 finally:
  if z:z.close()
def ingest(id,body):
 folder=P/id;cid=safeid(body['file']);src=T/cid;partner=T/safeid(body['pair']) if body.get('pair') else None
 try:
  path=body['name'].replace('\\','/')[:2000];name=path.split('/')[-1];ext=Path(name).suffix.lower()
  if not re.fullmatch(r'\.[a-z0-9]{1,15}',ext):ext='.bin'
  sha=hashfile(src);role=body.get('role','BGM');check(role in ['BGM','播报','音效','环境声','其他音频'])
  with lock:
   d=read(id)
   prior=next((x for x in d['items'] if x.get('sha')==sha),None)
   if prior and (not partner or prior.get('live')):
    if partner:check(hashfile(partner)==prior.get('partnerSha',None) or hashfile(folder/'live'/(prior['id']+'.mp4'))==hashfile(partner),'照片已存在但动态视频不同，请单独导入视频')
    return dict(duplicate=True,id=prior['id'])
  k='M'+uid()[:10];f=folder/'original'/(k+ext);src.replace(f)
  x=prepare(folder,k,name,path,body.get('modified',''),role,ext,partner);x['sha']=sha
  if x.get('live'):
   raw=folder/'live'/(k+'.mp4')
   x['partnerSha']=hashfile(raw);x['partnerSize']=raw.stat().st_size
  if partner:
   check(x.get('live'),'同名视频无法配对，请取消配对后分别导入')
   x['partnerName']=body['partnerName']
  with lock:
   d=read(id);old=next((j for j in d['items'] if j.get('sha')==sha),None)
   if old:
    if partner and not old.get('live'):
     for n in ['live','live_h264']:(folder/n/(k+'.mp4')).replace(folder/n/(old['id']+'.mp4'))
     for a in ['live','partnerName','partnerSha','partnerSize','meta']:old[a]=x[a]
     for p in [f,folder/'thumb'/(k+'.jpg')]:p.unlink(missing_ok=True)
     d['rev']+=1;save(d);return dict(id=old['id'],paired=True)
    if partner:check(x['partnerSha']==hashfile(folder/'live'/(old['id']+'.mp4')),'照片已存在但动态视频不同，请单独导入视频')
    for p in paths(x):(folder/p).unlink(missing_ok=True)
    return dict(duplicate=True,id=old['id'])
   d['items'].append(x);d['rev']+=1;save(d)
  return dict(id=k,warning=x['warning'],live=bool(x['live']))
 except Exception:
  if 'k' in locals():
   for sub,exts in [('original',[ext]),('preview',['.mp4','.mp3']),('thumb',['.jpg']),('live',['.mp4']),('live_h264',['.mp4'])]:
    for suffix in exts:(folder/sub/(k+suffix)).unlink(missing_ok=True)
  raise
 finally:
  src.unlink(missing_ok=True)
  if partner:partner.unlink(missing_ok=True)
class App(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def valid(self):return self.headers.get('Host')==host
 def send(self,d,code=200):
  b=json.dumps(d,ensure_ascii=False).encode();self.send_response(code);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def do_POST(self):
  if not self.valid() or self.headers.get('Origin')!=url:return self.send_error(403)
  try:
   n=int(self.headers.get('Content-Length',0));op=self.path
   if op in ['/upload','/restore']:
    check(n>=0 and n<shutil.disk_usage(T).free-1048576,'磁盘空间不足')
    f=T/uid()
    try:
     with f.open('wb') as dest:
      while n:
       part=self.rfile.read(min(2**20,n));check(part,'上传中断');dest.write(part);n-=len(part)
     if op=='/restore':return self.send(dict(id=restore(f)))
     return self.send(dict(file=f.name))
    finally:
     if op=='/restore' or n:f.unlink(missing_ok=True)
   check(0<n<=20000000);b=json.loads(self.rfile.read(n))
   if op=='/create':
    name=title(b['name']);d=dict(id=init().name,name=name,rev=0,items=[],marks={});save(d);return self.send(dict(id=d['id']))
   id=safeid(b['id']);check(getfile(id).exists(),'项目不存在')
   if op=='/import':return self.send(ingest(id,b))
   if op=='/deliver':
    with lock:d=read(id)
    check(b['rev']==d['rev'],'选片已更新，请刷新后重新导出')
    token=uid();job=jobs[token]=dict(status='running',total=0,done=0)
    threading.Thread(target=deliver,args=(d,b,job,P/id,base/'交付导出',paths),daemon=True).start()
    return self.send(dict(token=token))
   if op=='/reveal':
    job=jobs[safeid(b['token'])];folder=Path(job['path'])
    check(job['status']=='ok' and folder.parent==base/'交付导出' and folder.is_dir())
    os.startfile(str(folder));return self.send({'ok':True})
   if op=='/archive':
    token=uid();job=jobs[token]=dict(status='running',total=0,done=0)
    threading.Thread(target=package,args=(read(id),job),daemon=True).start();return self.send(dict(token=token))
   with lock:
    d=read(id)
    if b['rev']!=d['rev']:return self.send({'error':'另一个窗口已更新项目，请先导出当前记录，再刷新'},409)
    if op=='/rename':d['name']=title(b['name'])
    elif op=='/save':
     lookup={x['id']:x for x in d['items']}
     for k,patch in b['changes'].items():
      m=d['marks'].setdefault(k,{});m.update(patch);validmark(m,lookup[k])
     if d['rev']%25==0 or len(b['changes'])>=10:
      bak=P/id/'history';bak.mkdir(exist_ok=True)
      shutil.copy2(getfile(id),bak/('%08d.json'%d['rev']))
      for z in sorted(bak.glob('*.json'))[:-20]:z.unlink()
    else:return self.send_error(404)
    d['rev']+=1;report=focus.report(d);save(d);return self.send(dict(rev=d['rev'],audit=report))
  except Exception as e:self.send(dict(error=str(e)[:320]),400)
 def do_HEAD(self):self.do_GET(True)
 def do_GET(self,head=False):
  if not self.valid():return self.send_error(403)
  p=unquote(urlsplit(self.path).path);download=None
  try:
   if p=='/favicon.ico':self.send_response(204);self.end_headers();return
   if p=='/identity':return self.send(dict(root=str(base),delivery=True,version='1.4'))
   if p=='/projects':return self.send(allprojects())
   if p.startswith('/state/'):
    d=read(p.split('/')[-1]);return self.send(dict(d,_audit=focus.report(d)))
   if p.startswith('/job/'):return self.send(jobs[p.split('/')[-1]])
   if p=='/':f=here/'index.html'
   elif p.startswith('/backup/'):
    j=jobs[p.split('/')[-1]];f=B/j['file'];download=j['file']
   else:
    _,pre,i,sub,fn=p.split('/');check(pre=='media' and sub in dirs and re.fullmatch(r'[A-Za-z0-9_-]+\.[a-zA-Z0-9]+',fn))
    f=P/safeid(i)/sub/fn
    if 'download' in parse_qs(urlsplit(self.path).query):download=fn
   if not f.is_file():return self.send_error(404)
  except Exception:return self.send_error(404)
  size=f.stat().st_size;lo,hi=0,size-1;rg=self.headers.get('Range','')
  if rg:
   try:
    left,right=rg.split('=')[1].split('-')
    if left:lo=int(left);hi=min(hi,int(right or hi))
    else:lo=max(0,size-int(right))
    if not 0<=lo<=hi<size:raise ValueError()
   except (ValueError,IndexError):return self.send_error(416)
  self.send_response(206 if rg else 200)
  mime=mimetypes.guess_type(f.name)[0] or 'application/octet-stream'
  if p!='/' and (not mime.startswith(('image/','audio/','video/')) or mime=='image/svg+xml'):mime='application/octet-stream';self.send_header('Content-Security-Policy',"sandbox");self.send_header('Content-Disposition','attachment') if not download else None
  if download:self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(download))
  self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Type',mime);self.send_header('Accept-Ranges','bytes');self.send_header('Cache-Control','no-cache');self.send_header('Content-Length',str(hi-lo+1))
  if rg:self.send_header('Content-Range','bytes %d-%d/%d'%(lo,hi,size))
  self.end_headers()
  if head:return
  try:
   with f.open('rb') as fp:
    fp.seek(lo);n=hi-lo+1
    while n:
     b=fp.read(min(n,512*1024))
     if not b:break
     self.wfile.write(b);n-=len(b)
  except (ConnectionError,OSError):pass
if __name__=='__main__':
 ThreadingHTTPServer.allow_reuse_address=False
 start=int(os.environ.get('PICKPORT',18670))
 portfile=base/'.port'
 try:last=int(portfile.read_text('ascii'))
 except (OSError,ValueError):last=start
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 for port in dict.fromkeys([last,*range(start,min(65536,start+20)),0]):
  if not 0<=port<65536:continue
  try:
   server=ThreadingHTTPServer(('127.0.0.1',port),App)
   break
  except OSError as e:
   if not port:raise
   if getattr(e,'winerror',0)==10013:continue
   url='http://127.0.0.1:'+str(port)
   try:
    with opener.open(url+'/identity',timeout=.4) as response:ident=json.loads(response.read(8192))
    if ident.get('root')==str(base):
     if '--test' not in sys.argv:webbrowser.open(url)
     print(url,flush=True);sys.exit()
   except Exception:pass
 port=server.server_port;portfile.write_text(str(port),'ascii')
 host='127.0.0.1:'+str(port);url='http://'+host
 print(url,flush=True)
 if '--test' not in sys.argv:webbrowser.open(url)
 server.serve_forever()
