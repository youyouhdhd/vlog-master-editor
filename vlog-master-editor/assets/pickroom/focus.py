"""Shared editorial accounting for Pickroom v1.4. Never change source ratings."""
import re
from collections import Counter
from delivery import decision, removed

FIELDS = {'intent','group','plan','outcome','representative','reason','reviewer','must','settlement','resolution','removedIn'}
OUTCOMES = ('主画面已辨认','辅助画面已辨认','声音已满足','同组代表','经审阅舍弃','受限')
def validate(m):
    for key in FIELDS:
        value=m.get(key,'')
        if not isinstance(value,str) or len(value)>(1000 if key=='reason' else 180):
            raise ValueError('请检查审阅字段 '+key)
    if (m.get('settlement','') not in ('','复核完成','已按新指示调整') or m.get('outcome','') not in ('',*OUTCOMES) or
        m.get('intent','') not in ('','画面','声音','声画') or
        m.get('must','') not in ('','必用')):
        raise ValueError('无效的审阅选择')

def high(m):
    return m.get('score',0)>=4 and decision(m)=='保留' and not removed(m)

def baseline(d):
    if d.get('pendingReview'):return '部分区间待补'
    if d.get('reviewSource',{}).get('verified') is True:return '整片已对照'
    if any(x['use'] for x in d['items']) or d.get('reviewSource'):return '旧版记录待核'
    return '尚未对照成片'

def channel(role,kind):
    if re.search('仅载入|预载|未绘制|仅加载|preload',role,re.I):return '载入'
    if kind=='音频' or re.search('仅声|仅音|音轨|声轨|现场声|现场音|原声|同期声|人声|旁白|对白|录音|音频|音效|环境声|音乐|配乐|音响|播报|audio|bgm|sound',role,re.I):return '声音'
    if re.search('辅助|装饰|背景|叠影|叠加|两侧|角落|纹理|贴图|遮罩|蒙版',role):return '辅助'
    if re.search('输入|素材依赖|待核|未知',role):return '待核'
    if re.search('主画面|主体|中央|照片|静态|图片|视频|录像|画面|实况|衍生|分屏|live|photo|image|video',role,re.I):return '画面'
    return '待核'

def seconds(spans):
    total=end=0
    for a,b,*_ in sorted(spans):
        total+=max(0,b-max(end,a))
        end=max(end,b)
    return round(total,5)

def evidence(x):
    groups={}
    for a,b,role in x['use']:
        groups.setdefault(channel(role,x['kind']),[]).append([a,b])
    return groups

def report(d):
    status=baseline(d)
    rows={}; marks=d['marks']
    for x in d['items']:
        k=x['id'];m=marks.get(k,{})
        g=evidence(x)
        visual=bool(g.keys() & {'画面','辅助'})
        kind=('画面引用' if '画面' in g else '仅辅助画面' if '辅助' in g else '用途待核' if '待核' in g
              else '仅声音' if '声音' in g else '仅载入' if g else '未引用' if status=='整片已对照' else '未登记')
        goal=m.get('intent') or ('声音' if x['kind']=='音频' else '画面')
        tags=[]
        targeted=high(m) or bool(m.get('must')) or m.get('action')=='加入成片'
        if m.get('removedIn') and removed(m):
            tags.append('沿用移除')
            if g:tags.append('移除冲突')
        if m.get('score',0)>=4 and not high(m):tags.append('高分排除或待定')
        if m.get('inCut') and (m['inCut']=='已用')!=bool(g):tags.append('手动状态冲突')
        used=m.get('inCut')=='已用' if m.get('inCut') else bool(g)
        if (m.get('action')=='加入成片' and used) or (m.get('action') in ('增加使用','减少使用','移除') and not used):
            tags.append('指令与状态冲突')
        if decision(m)=='不保留' and (m.get('status') or m.get('score')) and (targeted or used or m.get('action') in ('增加使用','减少使用')):
            tags.append('排除冲突')
        if m.get('form')=='仅静态照片' and any(re.search('live|实况',r,re.I) for _,_,r in x['use']):tags.append('形式冲突')
        if m.get('form')=='仅 Live 视频' and any(re.search('照片|静态|图片',r) and not re.search('live|实况',r,re.I) for _,_,r in x['use']):tags.append('形式冲突')
        if visual and seconds(g.get('画面',[])+g.get('辅助',[]))<.4:tags.append('短暂画面')
        if 0<m.get('score',0)<=2 and g:tags.append('低分例外')
        if kind in ('仅声音','仅辅助画面','仅载入','用途待核'):tags.append(kind)
        if not g and high(m) and status=='整片已对照':tags.append('高分未引用')
        if high(m) and not m.get('plan','').strip() and not m.get('outcome'):tags.append('高分待安排')
        delta=d.get('changes',{}).get(k,[])
        tags.extend(delta)
        outcome=m.get('outcome',''); problem=''
        if outcome:
            if status!='整片已对照':problem='先核实整片参照'
            elif not m.get('reviewer','').strip() or not m.get('reason','').strip():problem='补充依据和复核人'
            elif any('冲突' in t for t in tags):problem='先解决冲突'
            elif removed(m) or m.get('status') in ('待定','不保留'):problem='本轮未准用'
            elif outcome in OUTCOMES[:3]:
                if goal in ('声音','声画') and '声音' not in g:problem='缺少声音区间'
                elif outcome=='声音已满足' and goal!='声音':problem='声音不能代替画面'
                elif outcome!='声音已满足' and (not visual or goal=='声音'):problem='画面与意图不符'
                elif outcome=='主画面已辨认' and '画面' not in g:problem='没有主画面依据'
            elif m.get('must') or m.get('action')=='加入成片':problem='指定内容尚未兑现'
            elif outcome=='经审阅舍弃' and visual:problem='仍有画面引用'
        if not outcome and targeted:problem='待复核'
        if m.get('action')=='加入成片':problem='等待下一版核验加入'
        if m.get('must') and removed(m):problem='必用与移除冲突'
        rows[k]=dict(high=high(m),target=targeted,goal=goal,kind=kind,tags=tags,
                     result=outcome,problem=problem,seconds={t:seconds(v) for t,v in g.items()})
    history=d.get('reviewHistory',[])
    for k,r in rows.items():
        m=marks.get(k,{})
        action=history[-1].get('actions',{}).get(k) if history else None
        if action:
            r['prior']=action
            done=bool(m.get('settlement') and m.get('resolution','').strip() and m.get('reviewer','').strip())
            if status!='整片已对照':done=False
            if m.get('settlement')=='复核完成' and action['check'].startswith('未兑现'):done=False
            if done and m.get('settlement')=='复核完成' and action['action']=='加入成片':
                done=r['result'] in OUTCOMES[:3] and not r['problem']
            if any(t.endswith('冲突') for t in r['tags']):done=False
            if not done:
                if action['action']=='加入成片':r['target']=True;r['problem']=r['problem'] or '加入要求待复核'
                r['pendingAction']=True
                r['tags'].append('上轮复选待核')
        if r['result']=='同组代表' and not r['problem']:
            rep=m.get('representative',''); other=rows.get(rep,{})
            if not (rep!=k and m.get('group','').strip() and m['group']==marks.get(rep,{}).get('group')
                    and other.get('result') in OUTCOMES[:3] and not other.get('problem')
                    and other.get('goal') in (r['goal'],'声画') and decision(marks.get(rep,{}))=='保留'):
                r['problem']='请指定已核实、同组且意图相符的代表'
        if r['problem']:r['result']='待处理'
        if r['target'] and r['problem']:r['tags'].append('重点画面待核对' if r['goal']!='声音' else '重点声音待核对')
    groups={}
    for x in d['items']:
        k=x['id'];m=marks.get(k,{})
        group=m.get('group','').strip() or x.get('scene','').strip()
        if group and rows[k]['high'] and rows[k]['goal']!='声音':groups.setdefault(group,[]).append(k)
    for keys in groups.values():
        if status in ('旧版记录待核','整片已对照') and not any(rows[k]['kind'] in ('画面引用','仅辅助画面') for k in keys):
            for k in keys:rows[k]['tags'].append('整组无画面记录')
    return dict(status=status,rows=rows,counts=dict(Counter(r['result'] for r in rows.values() if r['high'])),
                tags=dict(Counter(t for r in rows.values() for t in r['tags'])))

def scope_gap(d,chosen):
    members={x['id'] for x,m in chosen}
    return [x['id'] for x in d['items'] if high(d['marks'].get(x['id'],{})) and x['id'] not in members]

def compare(d,usage):
    changes={}; actions={}; previous=report(d)['rows']
    for x in d['items']:
        k=x['id']; m=d['marks'].get(k,{})
        old=x['use']; new=usage.get(k,[])
        def visual(rows):
            return [u for u in rows if channel(u[2],x['kind']) in ('画面','辅助')]
        a,b=visual(old),visual(new)
        tags=[]
        if a and not b:tags.append('上版有画面本版无')
        elif not a and b:tags.append('新增画面')
        elif seconds(a)>seconds(b):tags.append('画面减少')
        if tags:changes[k]=tags
        pending=previous[k].get('prior') if previous[k].get('pendingAction') else None
        act=m.get('action') or (pending or {}).get('action')
        if act:
            goal=m.get('intent') or ('声音' if x['kind']=='音频' else '画面')
            def relevant(rows):
                if goal=='声音':return [u for u in rows if channel(u[2],x['kind'])=='声音']
                return visual(rows)
            left,right=seconds(relevant(old)),seconds(relevant(new))
            carry=pending if not m.get('action') else None
            if carry:left=carry['before']
            ok={'加入成片':right>0,'移除':not new,'增加使用':right>left,'减少使用':0<right<left}[act]
            if goal=='声画' and act!='移除' and not any(channel(u[2],x['kind'])=='声音' for u in new):ok=False
            actions[k]=dict(action=act,before=left,after=right,check='区间符合，待复看' if ok else '未兑现或需解释',
                            note=(carry or m).get('note',''),form=(carry or m).get('form',''),override=(carry or {}).get('override',m.get('inCut','')),
                            origin=(carry or {}).get('origin',d['name']),carried=bool(carry))
    return changes,actions

