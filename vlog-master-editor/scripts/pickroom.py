"""Pickroom bridge. Project data stays in the user's workspace."""
import argparse
import collections
import csv
import datetime
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

SKILL = Path(__file__).resolve().parent.parent
BUNDLE = SKILL / 'assets' / 'pickroom'
FILES = ('focus.py','delivery.py', 'server.py', 'media.py', 'index.html', '打开素材选片室.cmd', '使用指南.md')
sys.dont_write_bytecode = True
sys.path.insert(0, str(BUNDLE))
from delivery import decision, digest, removed
import focus

def check(value, why):
    if not value:
        raise ValueError(why)

def outside(path):
    path = Path(path).expanduser().resolve()
    check(SKILL != path and SKILL not in path.parents, '请把项目数据放在技能目录之外')
    return path

def read(path):
    return json.loads(Path(path).read_text('utf-8-sig'))

def initialize(target):
    dst = outside(target)
    check(not dst.exists() or dst.is_dir(), '目标必须是目录')
    if dst.exists() and any(dst.iterdir()):
        check(all((dst/f).is_file() and digest(dst/f)==digest(BUNDLE/f) for f in FILES),
              '目录已有其他文件或工具版本不同。请沿用原工具，或指定新的空目录。')
        state = '沿用'
    else:
        dst.mkdir(parents=True, exist_ok=True)
        for f in FILES:
            with (BUNDLE/f).open('rb') as src, (dst/f).open('xb') as dest:
                shutil.copyfileobj(src, dest)
        state = '新建'
    return {'版本':'1.4','状态':state,'工具目录':str(dst),'Windows 启动':str(dst/'打开素材选片室.cmd'),
            '项目列表':[q.parent.name for q in sorted((dst/'projects').glob('*/project.json'))],
            '环境':{n:bool(shutil.which(n, path=str(dst/'bin')+os.pathsep+os.getenv('PATH',''))) for n in ('ffmpeg','ffprobe')}}

def project(path):
    raw = read(path)
    d = raw['project'] if raw.get('format')=='Pickroom/1' else raw
    check(all(k in d for k in ('id','name','items','marks','rev')), '需提供 project.json 或整库 JSON。媒体交接清单请用 verify。')
    index = {x['id']:x for x in d['items']}
    check(len(index)==len(d['items']) and set(d['marks'])<=set(index), '发现重复编号或失联记录')
    return d, index

def used(x,m):
    return m.get('inCut')=='已用' if m.get('inCut') else bool(x['use'])

def summary(d):
    stats = collections.Counter()
    rows = []
    audit=focus.report(d)
    stats['高分未用']=0
    for x in d['items']:
        k = x['id']
        m = d['marks'].get(k,{})
        dec, act, cut = decision(m), m.get('action',''), used(x,m)
        form = m.get('form','')
        stats[dec]+=1
        stats['已用']+=cut
        stats['保留未用']+=dec=='保留' and not removed(m) and not cut
        r=audit['rows'][k]
        stats['高分未用且要求加入']+=r['high'] and not cut and act=='加入成片'
        stats['高分未用']+=r['high'] and not cut and audit['status'] in ('整片已对照','旧版记录待核')
        stats['有效高分']+=r['high']
        stats['高分未决']+=r['high'] and bool(r['problem'])
        stats['重点未决']+=r['target'] and bool(r['problem'])
        stats['上轮复选待核']+=bool(r.get('pendingAction'))
        stats['已有形式指定']+=bool(form)
        stats['未评分']+=not m.get('score')
        flags = []
        if m.get('status')=='不保留' and (cut or act in ('加入成片','增加使用','减少使用')):
            flags.append('手动排除与用片冲突')
        if (act=='加入成片' and cut) or (act in ('增加使用','减少使用','移除') and not cut):
            flags.append('复选要求与参照版冲突')
        if form and x.get('use'):
            roles=[u[2] for u in x['use']]
            if (form=='仅静态照片' and any(q.lower().startswith('live') for q in roles)) or (form=='仅 Live 视频' and any(q.startswith(('照片','静态','图片')) for q in roles)):
                flags.append('实际区间与 Live 指定不一致')
        if form and not x.get('live'):
            flags.append('找不到 Live 配对')
        if m.get('inCut') and cut!=bool(x['use']):
            flags.append('手动成片状态与区间记录不一致')
        if x.get('deliveryStill'):
            flags.append('有交付副本，核对隐私和最新指示')
        if cut and dec!='保留' and m.get('status')!='不保留' and not act:
            flags.append('已用但未自动保留，核对沿用范围')
        if r['problem']:flags.append(r['problem'])
        if r.get('pendingAction'):flags.append('上轮复选待核')
        flags.extend(t for t in r['tags'] if t.endswith('冲突') or t in ('低分例外','上版有画面本版无'))
        stats['需核对']+=bool(flags)
        stats['最终入选范围']+=not removed(m) and (dec=='保留' or act in ('加入成片','增加使用','减少使用'))
        stats['成片加复选范围']+=not removed(m) and (cut or act=='加入成片')
        if dec!='保留' and not (r['tags'] or act or form or cut or m.get('note') or flags):
            continue
        rows.append({'编号':k,'文件':x['name'],'类型':x['kind'],'分类':m.get('role') or x['cat'],
                     '评分':m.get('score') or None,'手动去留':m.get('status',''),'生效去留':dec,
                     '备注':m.get('note',''),'标签':m.get('tags',''),'成片已用':cut,'片中区间':x['use'],
                     '复选要求':act,'指定形式':form or ('自动判断' if x.get('live') else ''),
                     '库内原件':x['src'],'动态原件':('live/'+k+'.mp4') if x.get('live') else '',
                     '已有交付副本':x.get('deliveryStill',''),'需核对':flags,'审阅':r,'安排与依据':{f:m[f] for f in sorted(focus.FIELDS) if m.get(f)},
                     '待补区间':d.get('pendingReview',{}).get('usage',{}).get(k,[])})
    counts={'项目':d['name'],'项目编号':d['id'],'项目修订':d['rev'],'总数':len(d['items']),
            '分区':dict(collections.Counter(x['kind'] for x in d['items'])),
            '统计':dict(stats),'复选要求':dict(collections.Counter(m['action'] for m in d['marks'].values() if m.get('action')))}
    counts.update({'选片室版本':'1.4','参照状态':audit['status'],'参照版':d.get('reviewSource',{}).get('version'),
                   '待补版':d.get('pendingReview',{}).get('version'),'高分去向':audit['counts'],'审阅标签':audit['tags'],
                   '高分未用口径':{'整片已对照':'按整片及手动状态','旧版记录待核':'旧版登记数，待核完整性'}.get(audit['status'],'未统计')})
    if counts['高分未用口径']=='未统计':
        for key in ('高分未用','保留未用','高分未用且要求加入'):counts['统计'][key]=None
    from delivery import choose
    gaps={}
    for key in ('final','cut','add'):
        try:chosen=choose(d,key,[])
        except ValueError:chosen=[]
        gaps[key]={'素材':len(chosen),'未包含高分':len(focus.scope_gap(d,chosen))}
    counts['范围预检']=gaps
    counts['重点审阅状态']='待核对' if (audit['status']!='整片已对照' or stats['重点未决'] or stats['上轮复选待核'] or any(t.endswith('冲突') for t in audit['tags'])) else '重点去向已核对'
    return counts, rows

def intervals(path, index):
    usage = collections.defaultdict(list)
    with Path(path).open(encoding='utf-8-sig', newline='') as inp:
        reader=csv.DictReader(inp)
        headers=set(reader.fieldnames or ())
        simple={'编号','片中入秒','片中出秒','使用形式'}<=headers
        check(simple or {'编号','用片区间（秒）'}<=headers, '缺少实际用片表头，不能用选片清单推测成片用片')
        for i,r in enumerate(reader,2):
            k=(r['编号'] or '').strip()
            check(k in index, f'第 {i} 行的原件编号不存在。请核对项目和编号。')
            if r.get('原始文件名'):
                check(r['原始文件名']==index[k]['name'],f'{k} 原始文件名不匹配')
            if simple:
                parts=[(r['片中入秒'],r['片中出秒'],r['使用形式'])]
            else:
                parts=[]
                for piece in (r['用片区间（秒）'] or '').split('/'):
                    hit=re.fullmatch(r'\s*([\d.]+)\s*[-–—]\s*([\d.]+)\s+(.+?)\s*',piece)
                    check(hit,f'{k} 区间须带具体使用形式')
                    parts.append(hit.groups())
            for a,b,role in parts:
                check(a is not None and b is not None and role is not None,f'{k} 缺少入点、出点或形式')
                a,b=float(a),float(b)
                role=(role or '').strip()
                check(math.isfinite(b) and 0<=a<b and 0<len(role)<=100 and not re.search(r'[<>&]',role), f'{k} 区间或使用形式无效')
                if role.lower().startswith('live'):role='Live'+role[4:]
                check(not role.lower().startswith('live') or index[k].get('live'),f'{k} 没有 Live 动态原件')
                check([a,b,role] not in usage[k],f'{k} 区间重复，请核对重叠图层')
                usage[k].append([a,b,role])
    check(usage,'空表不能作为整片用片记录')
    return usage

def review(d,index,source,version,manifest=None,timeline=None):
    usage=intervals(source,index)
    version=version.strip()
    check(0<len(version)<=42,'请输入 1–42 字版本名')
    check(bool(manifest)==bool(timeline),'完整对照需同时提供参照清单和时间线')
    meta=dict(project=d['id'],revision=d['rev'],version=version,usageSha256=digest(Path(source)))
    if manifest:
        doc=read(manifest)
        check(isinstance(doc,dict) and isinstance(doc.get('clips'),list),'参照清单需为含 clips 的对象')
        check(doc['project']==d['id'] and doc['revision']==d['rev'] and doc['version']==version,'参照项目、修订或版本不符')
        check(doc['timelineSha256']==digest(Path(timeline)),'时间线散列不符')
        length=doc['duration']
        check(type(length) in (int,float) and math.isfinite(length) and length>0,'整片时长无效')
        check(doc['scope']=='full' and doc.get('unresolved')==[],'需要完整时间线并解析所有嵌套场景')
        expected=collections.defaultdict(list)
        for item in doc['clips']:
            check(isinstance(item,dict),'参照片段须为对象')
            k=item['id'];a=item['start'];b=item['end'];role=item['role']
            check(k in index and type(a) in (float,int) and type(b) in (float,int)
                  and 0<=a<b<=length and isinstance(role,str),'参照编号或片中区间越界')
            if 'sha' in item:check(item['sha']==index[k]['sha'],'原件散列不符 '+k)
            if 'sourceIn' in item or 'sourceOut' in item:
                lo,hi=item['sourceIn'],item['sourceOut']
                check(type(lo) in (int,float) and type(hi) in (int,float) and math.isfinite(hi) and 0<=lo<hi,'源区间无效')
                limit=index[k].get('live') or index[k].get('duration')
                check(not limit or hi<=limit+.001,'源区间越界 '+k)
            expected[k].append([a,b,role])
        check(set(expected)==set(usage) and all(sorted(usage[k])==sorted(expected[k]) for k in expected),
              '实际用片和参照不一致，请检查缺行、重叠图层、角色、区间及嵌套场景')
        meta.update(verified=True,timelineSha256=doc['timelineSha256'],duration=length,
                    manifestSha256=digest(Path(manifest)),clips=doc['clips'])
        import focus
        changes,actions=focus.compare(d,usage)
        previous=d.get('reviewSource') or {}
        had_reference=bool(previous or any(x['use'] for x in d['items']))
        history=d.setdefault('reviewHistory',[])
        history.append(dict(source=previous,project=d['id'],revision=d['rev'],actions=actions,
                            target=version,marks={k:m.copy() for k,m in d['marks'].items() if m.get('action') or m.get('inCut') or m.get('outcome') or m.get('settlement')}))
        d['changes']=changes if had_reference else {}
        for k,x in index.items():x['use']=sorted(usage.get(k,[]))
        for m in d['marks'].values():
            if m.get('action')=='移除':m['removedIn']=version
            elif not removed(m):m.pop('removedIn',None)
            for key in ('inCut','action','outcome','representative','reason','reviewer','settlement','resolution'):
                m.pop(key,None)
        d.pop('pendingReview',None)
        d['reviewSource']=meta
    else:
        # A valid CSV may be an excerpt. Never let it silently replace a complete baseline.
        d['pendingReview']=dict(**meta,usage=dict(usage))
    d['name']=d['name'][:78-len(version)]+' · '+version
    return {'format':'Pickroom/1','created':datetime.datetime.now().astimezone().isoformat(),'project':d}

def verify(root):
    root=Path(root).resolve()
    doc=read(root/'选片清单.json')
    rows=doc['选片']
    check(rows,'空交付清单')
    check(len(rows)==doc['素材数']==len({x['编号'] for x in rows}),'编号或素材数不一致')
    files=[]
    for row in rows:
        names=[row['文件1']]+([row['文件2']] if row['文件2'] else [])
        form=row['导出形式']
        check(len(names)==(2 if form=='静态＋Live' else 1),row['编号']+' 导出文件数不符')
        check(not row.get('指定形式') or row['指定形式']=='自动判断' or row['指定形式']==form, row['编号']+' 指定形式不符')
        if form in ('仅静态照片','仅 Live 视频','静态＋Live'):
            groups=[Path(n).parts[0] for n in names]
            check(groups=={'仅静态照片':['01_照片'],'仅 Live 视频':['03_Live视频'],'静态＋Live':['01_照片','03_Live视频']}[form],row['编号']+' 目录与指定形式不符')
        files.extend(names)
    check(len(files)==doc['文件数']==len(set(files)) and set(files)==set(doc['SHA256']),'文件数、相对路径或校验表不符')
    for rel in files:
        path=(root/rel).resolve()
        check(not Path(rel).is_absolute() and '..' not in Path(rel).parts and root in path.parents and path.is_file() and digest(path)==doc['SHA256'][rel],'缺失、越界或内容不匹配 '+rel)
    with (root/'选片清单.csv').open(encoding='utf-8-sig',newline='') as f:
        csv_rows=list(csv.DictReader(f))
    from delivery import cell
    check(len(csv_rows)==len(rows) and all({key:str(cell(value)) for key,value in row.items()}==sheet for row,sheet in zip(rows,csv_rows)), 'CSV 记录与 JSON 不一致')
    extras=[str(p.relative_to(root)) for p in root.rglob('*') if p.is_file() and p.relative_to(root).as_posix() not in doc['SHA256'] and p.relative_to(root).as_posix() not in ('选片清单.csv','选片清单.json','选片清单_版本说明.txt')]
    check(not extras,'目录还有清单外文件，交付前请检查 '+str(len(extras))+' 项')
    return {'项目':doc['项目'],'范围':doc['范围'],'已核对素材数':len(rows),'已校验文件数':len(files)}

def save_json(path,doc):
    path=outside(path)
    check(path.suffix.lower()=='.json','请使用 .json 后缀')
    path.parent.mkdir(parents=True,exist_ok=True)
    text=json.dumps(doc,ensure_ascii=False,indent=2,allow_nan=False)
    with path.open('x',encoding='utf8') as f:
        f.write(text)

def build(room, name, inputs, pair, role):
    # Only new local projects. Never append to or overwrite an existing project's marks.
    room=outside(room)
    check(isinstance(name,str) and 0<len(name.strip())<=90,'项目名应为 1–90 个字符')
    check(all((room/n).is_file() and digest(room/n)==digest(BUNDLE/n) for n in FILES),
          '请先对独立的空目录运行 init。已有不同版本请用它自己的界面。')
    def safe_file(path):
        return path.is_file() and not path.is_symlink() and path.name not in ('.DS_Store','Thumbs.db','desktop.ini')
    selected={}
    for arg in inputs:
        source=Path(arg).expanduser().resolve(strict=True)
        check(source!=room and room not in source.parents and source not in room.parents and
              source!=SKILL and SKILL not in source.parents and source not in SKILL.parents,
              '请将媒体源、技能和工具分开，避免递归导入或误收工具文件')
        if source.is_file():
            selected[source]=source.name
        else:
            check(source.is_dir(),'输入须为文件或目录')
            for folder,dirs,files in os.walk(source,followlinks=False,onerror=raise_error):
                dirs[:]=[n for n in dirs if not (Path(folder)/n).is_symlink() and (Path(folder)/n).resolve()==Path(folder)/n]
                for fn in files:
                    f=Path(folder)/fn
                    if safe_file(f) and source in f.resolve().parents:
                        selected[f]=f.relative_to(source.parent).as_posix()
    check(selected,'没有可导入的文件')
    matches={}
    if pair:
        groups=collections.defaultdict(list)
        for f in selected:groups[(f.parent,f.stem.casefold())].append(f)
        for group in groups.values():
            pics=[f for f in group if f.suffix.lower() in ('.jpg','.jpeg','.heic','.heif','.png','.avif')]
            movies=[f for f in group if f.suffix.lower() in ('.mov','.mp4')]
            if len(pics)==len(movies)==1:matches[pics[0]]=movies[0]
    skip=set(matches.values())
    jobs=[(f,matches.get(f)) for f in sorted(selected) if f not in skip]
    check(sum(f.stat().st_size for f in selected)+2**24<shutil.disk_usage(room).free,'项目存储空间不足')
    projects=room/'projects'
    projects.mkdir(exist_ok=True)
    check(not any(read(f)['name']==name.strip() for f in projects.glob('*/project.json')),
          '有同名项目，请沿用它或指定另一个名称')
    with tempfile.TemporaryDirectory(prefix='.ingest-',dir=room) as stage:
        os.environ['PICKSPACE']=stage
        os.environ['PATH']=str(room/'bin')+os.pathsep+os.getenv('PATH','')
        import server
        check(server.base==Path(stage).resolve(),'暂存区不匹配')
        r=server.init()
        server.save(dict(id=r.name,name=server.title(name),rev=0,items=[],marks={}))
        def work(job):
            f,partner=job
            token=server.uid()
            other=server.uid() if partner else None
            shutil.copyfile(f,server.T/token)
            if partner:shutil.copyfile(partner,server.T/other)
            res=server.ingest(r.name,dict(file=token,name=selected[f],pair=other,
                partnerName=partner.name if partner else None,role=role,
                modified=datetime.datetime.fromtimestamp(f.stat().st_mtime).astimezone().isoformat()))
            return res
        with ThreadPoolExecutor(max_workers=3) as pool:
            results=list(pool.map(work,jobs))
        d=server.read(r.name)
        d['items'].sort(key=lambda x:(x['date'],x['time'],x['path']))
        server.save(d)
        target=projects/r.name
        check(not target.exists(),'项目编号重复')
        r.rename(target)
    return {'项目记录':str(target/'project.json'),'输入文件':len(selected),'素材':len(d['items']),
            '跳过重复':sum(bool(a.get('duplicate')) for a in results),
            'Live':sum(bool(x.get('live')) for x in d['items']),
            '预览警告':[x['id'] for x in d['items'] if x.get('warning')]}

def raise_error(error):
    raise error

def export_folder(path,scope,automatic,revision):
    path=outside(path)
    check(path.name=='project.json' and path.parent.parent.name=='projects','只接受含原件的本地项目文件')
    room=outside(path.parents[2])
    os.environ['PICKSPACE']=str(room)
    import server
    d,index=project(path)
    check(server.getfile(d['id']).resolve()==path and d['rev']==revision,'项目或修订号不符，请重新核对')
    check(scope in ('final','cut','add'),'不支持的导出范围')
    from delivery import choose,deliver
    chosen=choose(d,scope,[])
    conflicts=[x['id'] for x,m in chosen if m.get('status')=='不保留']
    check(not conflicts,'存在明确排除项，需先核对 '+','.join(conflicts))
    mismatch=[x['id'] for x,m in chosen if (m.get('action')=='加入成片' and used(x,m))
              or (m.get('action') in ('增加使用','减少使用') and not used(x,m))]
    check(not mismatch,'复选要求与参照版不符，请核对 '+','.join(mismatch))
    gap=focus.scope_gap(d,chosen)
    if gap: print('导出前提示　本范围未包含高分 '+str(len(gap))+' 项。完整重剪优先使用 final。',file=sys.stderr)
    job={}
    deliver(d,dict(mode=scope,automatic=automatic),job,path.parent,room/'交付导出',server.paths)
    check(job.get('status')=='ok',job.get('error','交付失败'))
    result=verify(job['path'])
    result.update({'未包含有效高分':focus.scope_gap(d,chosen),'目录':job['path'],'项目修订':revision,'导出时项目有更新':read(path)['rev']!=revision})
    return result

def main():
    cli=argparse.ArgumentParser(description='在项目内部署选片室、提取选片决定、准备复选副本或核对导出')
    cli.add_argument('--version',action='version',version='素材选片室 v1.4')
    commands=cli.add_subparsers(dest='command',required=True)
    commands.add_parser('init',help='复制纯工具到空目录或沿用同版').add_argument('destination')
    new=commands.add_parser('build',help='把指定文件或文件夹批量导入独立新项目')
    new.add_argument('room');new.add_argument('--name',required=True)
    new.add_argument('--pair',action='store_true',help='合并同目录唯一同名的照片和视频')
    new.add_argument('--role',choices=('BGM','播报','音效','环境声','其他音频'),default='其他音频')
    new.add_argument('inputs',nargs='+')
    ship=commands.add_parser('export',help='按已核对修订号导出媒体并复核')
    ship.add_argument('project');ship.add_argument('--scope',choices=('final','cut','add'),required=True)
    ship.add_argument('--rev',type=int,required=True)
    ship.add_argument('--auto',choices=('静态＋Live','仅静态照片','仅 Live 视频'),default='静态＋Live')
    view=commands.add_parser('summary',help='只读汇总，按需输出内部工作表')
    view.add_argument('project');view.add_argument('--out')
    rev=commands.add_parser('review',help='基于整片实际用片表生成下一轮复选用的 JSON 副本')
    rev.add_argument('--manifest',help='由目标时间线独立生成的实际片段 JSON')
    rev.add_argument('--timeline',help='与参照清单对应的时间线文件')
    rev.add_argument('project');rev.add_argument('--usage',required=True);rev.add_argument('--version',required=True);rev.add_argument('--out',required=True)
    commands.add_parser('verify',help='核对独立交付目录的清单、形式与文件散列').add_argument('folder')
    args=cli.parse_args()
    if args.command=='init':result=initialize(args.destination)
    elif args.command=='build':result=build(args.room,args.name,args.inputs,args.pair,args.role)
    elif args.command=='export':result=export_folder(args.project,args.scope,args.auto,args.rev)
    elif args.command=='verify':result=verify(args.folder)
    else:
        d,index=project(args.project)
        if args.command=='review':
            doc=review(d,index,args.usage,args.version,args.manifest,args.timeline)
            save_json(args.out,doc)
            result={'复选副本':args.out,'目标版':args.version,'参照状态':focus.baseline(d),'已登记参照项':sum(bool(x['use']) for x in d['items']),'下一步':'在同库 v1.4 选片室恢复副本' if args.manifest else '仅暂存，不替换原参照。核对整片后用原项目加 --manifest 和 --timeline 重做'}
        else:
            result,rows=summary(d)
            if args.out:
                stamp=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')+'（UTC+08:00，Asia/Shanghai）'
                save_json(args.out,{'格式':'选片核对表/2','选片室版本':'1.4','版本':'v1.0','初版时间':stamp,'最后更新时间':stamp,'版本修改记录':'v1.0　记录原件、复选要求、重点去向与跨版差异','摘要':result,'需查看的记录':rows})
                result['内部核对表']=args.out
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,TypeError,IndexError) as e:
        raise SystemExit('未完成 — '+str(e))
