"""Export materialized, self-contained editorial selections. No absolute paths in manifests."""
from pathlib import Path
import csv,hashlib,json,os,re,shutil,time,uuid,datetime
FORMS=('仅静态照片','仅 Live 视频','静态＋Live')
def clean(s):
 s=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',s).strip(' .') or 'file'
 if s.split('.')[0].upper() in ['CON','PRN','AUX','NUL']+['COM'+str(i) for i in range(10)]+['LPT'+str(i) for i in range(10)]:s='_'+s
 return s
def decision(m):
 score=m.get('score',0)
 return m.get('status') or ('保留' if score>=3 else '待定' if score else '不保留')
def removed(m):
 return m.get('action')=='移除' or (bool(m.get('removedIn')) and not m.get('action') and
    not (m.get('settlement')=='已按新指示调整' and m.get('resolution','').strip() and m.get('reviewer','').strip()))
def choose(d,mode,ids):
 if mode not in ('final','cut','add','selected','visible'):raise ValueError('请选择导出范围')
 members=set(ids);out=[]
 for x in d['items']:
  k=x['id'];m=d['marks'].get(k,{})
  action=m.get('action','');used=m.get('inCut')=='已用' if m.get('inCut') else bool(x['use'])
  if mode in ('selected','visible'):take=k in members
  elif mode=='add':take=action=='加入成片'
  elif mode=='cut':take=(used or action=='加入成片') and not removed(m)
  else:take=not removed(m) and (decision(m)=='保留' or action in ['加入成片','增加使用','减少使用'])
  if take:out.append((x,m))
 if not out:raise ValueError('没有可导出的素材')
 if mode in ('selected','visible') and len(members)!=len(out):raise ValueError('选片已变化，请重新选择')
 return out
def digest(f):
 h=hashlib.sha256()
 with f.open('rb') as fp:
  for b in iter(lambda:fp.read(2**20),b''):h.update(b)
 return h.hexdigest()
def still(src,dst,raw):
 # Remove an exact appended MP4, preserving the original still bitstream.
 n=src.stat().st_size-raw.stat().st_size
 if n<=0:raise ValueError('未找到嵌入动态边界')
 with src.open('rb') as f,raw.open('rb') as a:
  f.seek(n)
  for b in iter(lambda:a.read(2**20),b''):
   if f.read(len(b))!=b:raise ValueError('内嵌视频边界校验失败')
  f.seek(0);data=f.read(n)
 if dst.suffix.lower() in ('.jpg','.jpeg'):
  end=data.rfind(b'\xff\xd9')
  if end<0:raise ValueError('照片不完整')
  data=data[:end+2]
 data=re.sub(rb'((?:GCamera|Camera):(?:MotionPhoto|MicroVideo)=")1"',rb'\g<1>0"',data)
 dst.write_bytes(data)
def cell(v):
 if isinstance(v,str) and re.match(r'^[\s]*[-+=@]',v):return "'"+v
 return v
def deliver(d,body,job,folder,root,validate):
 tmp=None
 try:
  auto=body.get('automatic','静态＋Live');mode=body['mode']
  if auto not in FORMS:raise ValueError('无效的默认形式')
  chosen=choose(d,mode,body.get('ids',[]))
  import focus
  audit=focus.report(d)
  if any(m.get('status')=='不保留' or removed(m) for x,m in chosen):
   raise ValueError('包含手动排除或本轮移除的素材，请核对选取范围')
  if any(x.get('deliveryStill') and x.get('live') and (m.get('form') or auto)!='仅静态照片' for x,m in chosen):
   raise ValueError('有遮挡副本，动态原件未遮挡，请核对授权和指定形式')
  label={'final':'最终入选','cut':'成片加复选','add':'复选新增','selected':'勾选','visible':'筛选'}[mode]
  root.mkdir(exist_ok=True);u=uuid.uuid4().hex
  target=root/(clean(d['name'])[:45]+'_'+label+'_'+time.strftime('%Y%m%d_%H%M%S')+'_'+u[:5])
  tmp=root/('.writing-'+u);tmp.mkdir()
  plan=[];rows=[];taken=set();total=0
  for x,m in chosen:
   validate(x)
   k=x['id'];form=(m.get('form') or auto) if x['live'] else ''
   if form and form not in FORMS:raise ValueError('无效的 Live 形式')
   pieces=[]
   if form!='仅 Live 视频':
    group={'图片':'01_照片','视频':'02_视频','音频':'04_音频','其他':'05_其他'}[x['kind']]
    if x['kind']=='音频':group+='/'+clean(m.get('role') or x['cat'])
    protected=x.get('deliveryStill')
    if protected and (protected!='preview/'+k+'_masked.jpg' or x['kind']!='图片' or not x.get('deliverySha')):raise ValueError('交付副本无效')
    source=folder/(protected or x['src'])
    pieces.append((group,source,clean(x['name']),bool(x['live'] and not protected and not x.get('partnerName')),x.get('deliverySha') if protected else x.get('sha')))
   if form and form!='仅静态照片':
    pieces.append(('03_Live视频',folder/'live'/(k+'.mp4'),clean(x.get('partnerName') or Path(x['name']).stem+'.mp4'),False,x.get('partnerSha')))
   rel=[]
   for group,source,name,strip,expected in pieces:
    if not source.is_file():raise ValueError('缺少原件 '+k)
    sub=Path(group)/name
    if sub.as_posix().casefold() in taken:sub=Path(group)/k/name
    taken.add(sub.as_posix().casefold());rel.append(sub.as_posix());total+=source.stat().st_size
    plan.append((source,sub,strip,expected,k))
   review=audit['rows'][k]
   rows.append({'编号':k,'意图':review['goal'],'引用':review['kind'],'审阅去向':review['result'],'计划':m.get('plan',''),'同组代表':m.get('representative',''),'取舍依据':m.get('reason',''),'原始文件名':x['name'],'类型':x['kind'],'分类':m.get('role') or x['cat'],'评分':m.get('score') or '','备注':m.get('note',''),'生效去留':decision(m),'复选要求':m.get('action',''),'标签':m.get('tags',''),'指定形式':(m.get('form') or '自动判断') if x['live'] else '','导出形式':form or x['kind'],'文件1':rel[0],'文件2':rel[1] if len(rel)>1 else '','交付处理':('使用已遮挡的静态副本' if x.get('deliveryStill') and form!='仅 Live 视频' else ''),'拍摄日期':x['date'],'拍摄时间':x['time']})
  if total+2**24>shutil.disk_usage(root).free:raise ValueError('磁盘空间不足')
  job.update(total=len(plan),count=len(rows));checks={}
  for i,(source,sub,strip,expected,k) in enumerate(plan):
   dest=tmp/sub;dest.parent.mkdir(exist_ok=True,parents=True)
   if strip:still(source,dest,folder/'live'/(k+'.mp4'))
   else:shutil.copyfile(source,dest)
   actual=digest(dest)
   if expected and not strip and actual!=expected:raise ValueError(k+' 复制校验失败')
   checks[sub.as_posix()]=actual;job['done']=i+1
  with (tmp/'选片清单.csv').open('w',encoding='utf-8-sig',newline='') as f:
   a=csv.writer(f);a.writerow(rows[0].keys());a.writerows([[cell(v) for v in row.values()] for row in rows])
  stamp=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')+'（UTC+08:00，Asia/Shanghai）'
  info={'版本':'v1.0','初版时间':stamp,'最后更新时间':stamp,'版本修改记录':'v1.0　按当前选片决定生成独立交接目录','项目':d['name'],'项目修订':d['rev'],'范围':label,'未指定时':auto,'素材数':len(rows),'文件数':len(plan),'选片':rows,'SHA256':checks}
  info.update({'工具版本':'1.4','参照状态':audit['status'],'参照版':d.get('reviewSource',{}).get('version'),'未包含有效高分数':len(focus.scope_gap(d,chosen))})
  (tmp/'选片清单.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),'utf8')
  (tmp/'选片清单_版本说明.txt').write_text('选片交接清单\n'+'\n'.join(f'{k}　{v}' for k,v in list(info.items())[:10])+'\n清单每行对应一项素材，文件路径相对于本目录。\n','utf-8-sig')
  tmp.rename(target);job.update(path=str(target),status='ok')
 except Exception as e:
  if tmp and tmp.parent==root and tmp.name.startswith('.writing-'):shutil.rmtree(tmp,ignore_errors=True)
  job.update(status='error',error=str(e)[:320])
