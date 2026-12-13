"""Run with python -B scripts/check_pickroom.py. Uses only disposable fixtures."""
import sys
sys.dont_write_bytecode=True
import csv
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import pickroom as api
import focus
from delivery import choose,digest

def sample():
    items=[dict(id=k,name=k+'.jpg',kind='图片',scene='街景',cat='照片',src='original/'+k+'.jpg',use=[]) for k in 'ABCDEFGH']
    return dict(id='demo',rev=7,name='示例',items=items,marks={k:{'score':score} for k,score in zip('ABCDEFGH',[5,4,4,4,4,3,2,5])})

class Checks(unittest.TestCase):
    def setUp(self):
        td=TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.d=sample()
        self.d['marks']['H']['status']='不保留'
        self.usage=[['A',0,1,'照片'],['B',1,2,'仅现场声音'],['C',1,1.1,'装饰背景'],['D',2,3,'仅载入']]
    def apply(self,d,rows,version='测试',full=True,patch=None):
        current=copy.deepcopy(d)
        table=self.root/'use.csv'
        with table.open('w',newline='',encoding='utf8') as f:
            w=csv.writer(f);w.writerow(['编号','片中入秒','片中出秒','使用形式']);w.writerows(rows)
        target=self.root/'time.json'
        target.write_text(json.dumps(rows),'utf8')
        info=dict(project=d['id'],revision=d['rev'],version=version,timelineSha256=digest(target),duration=8,
                  scope='full',unresolved=[],clips=[dict(id=k,start=a,end=b,role=role) for k,a,b,role in rows])
        info.update(patch or {})
        manifest=self.root/'check.json';manifest.write_text(json.dumps(info),'utf8')
        return api.review(current,{x['id']:x for x in current['items']},table,version,
                          manifest if full else None,target if full else None)['project']

    def test_setup(self):
        room=self.root/'tool';started=api.initialize(room)
        self.assertEqual(Path(started['Windows 启动']).suffix,'.cmd')
        self.assertEqual(api.initialize(room)['状态'],'沿用')
        self.assertTrue((room/'focus.py').exists())

    def test_no_reference_or_partial(self):
        d=self.d; d['marks']['B']['action']='加入成片'
        self.assertIsNone(api.summary(d)[0]['统计']['高分未用'])
        self.assertEqual(api.summary(d)[0]['统计']['有效高分'],5)
        d['items'][0]['use']=[[0,1,'照片']]
        old=self.apply(d,self.usage[1:2],full=False)
        self.assertEqual(old['items'],d['items'])
        self.assertEqual(old['marks'],d['marks'])
        self.assertEqual(focus.baseline(old),'部分区间待补')
        self.assertIsNone(api.summary(old)[0]['统计']['高分未用'])

    def test_reference_checks(self):
        for patch in [dict(clips=[]),dict(unresolved=['scene']),dict(duration=2),dict(scope='partial'),
                      dict(timelineSha256='x'),dict(revision=9),dict(project='other'),dict(version='wrong')]:
            with self.subTest(patch=patch),self.assertRaises(ValueError):self.apply(self.d,self.usage,patch=patch)
        for rows in [self.usage*2,[['A',1,2,'Live']], [['Z',0,2,'照片']], [['A',0,0,'照片']]]:
            with self.assertRaises(ValueError):self.apply(self.d,rows)

    def test_roles(self):
        d=self.apply(self.d,self.usage)
        for m in d['marks'].values():m.update(outcome='主画面已辨认',reviewer='甲',reason='正常速度对照')
        r=focus.report(d)['rows']
        self.assertEqual([r[k]['kind'] for k in 'ABCDE'],['画面引用','仅声音','仅辅助画面','仅载入','未引用'])
        self.assertEqual([k for k in 'ABCDE' if not r[k]['problem']],['A'])
        self.assertIn('短暂画面',r['C']['tags'])
        d['marks']['B']['outcome']='声音已满足'
        self.assertTrue(focus.report(d)['rows']['B']['problem'])
        d['marks']['B']['intent']='声音'
        self.assertFalse(focus.report(d)['rows']['B']['problem'])
        d['marks']['E'].update(group='桥',outcome='同组代表',representative='A')
        self.assertTrue(focus.report(d)['rows']['E']['problem'])
        d['marks']['A']['group']='桥'
        self.assertFalse(focus.report(d)['rows']['E']['problem'])
        d['marks']['E']['must']='必用'
        self.assertTrue(focus.report(d)['rows']['E']['problem'])
        self.assertEqual(focus.seconds([[1,3],[2,4],[5,6]]),4)

    def test_three_rounds(self):
        d=self.apply(self.d,[['A',0,1,'照片'],['F',1,2,'照片']],'A')
        d['marks']['A']['action']='增加使用'
        d['marks']['B']['action']='加入成片'
        d['marks']['F']['action']='移除'
        rows=[['A',0,2,'照片'],['B',2,3,'照片']]
        b=self.apply(d,rows,'B')
        c=self.apply(b,rows,'C')
        for x in [b,c]:
            self.assertEqual(api.summary(x)[0]['统计']['上轮复选待核'],3)
            self.assertNotIn('F',[i['id'] for i,m in choose(x,'final',[])])
            self.assertEqual(x['marks']['F']['score'],3)
            self.assertEqual(focus.report(x)['rows']['A']['prior']['before'],1)
        c['marks']['B'].update(outcome='主画面已辨认',reason='可辨')
        for k in 'ABF':c['marks'][k].update(reviewer='甲',settlement='复核完成',resolution='逐条确认')
        self.assertEqual(api.summary(c)[0]['统计']['上轮复选待核'],0)
        nxt=self.apply(c,[['A',0,1,'仅声音'],['B',1,2,'照片']],'D')
        self.assertIn('上版有画面本版无',focus.report(nxt)['rows']['A']['tags'])
        self.assertEqual(api.summary(nxt)[0]['统计']['上轮复选待核'],0)
        self.assertNotIn('F',[i['id'] for i,m in choose(nxt,'final',[])])
        nxt['marks']['F']['action']='加入成片'
        self.assertIn('F',[i['id'] for i,m in choose(nxt,'final',[])])

    def test_scope(self):
        self.d['items'][0]['use']=[[0,1,'照片']]
        self.d['marks']['B']['action']='加入成片'
        stats,rows=api.summary(self.d)
        self.assertEqual(stats['范围预检']['cut']['未包含高分'],3)
        self.assertEqual(stats['统计']['高分未用且要求加入'],1)
        self.assertEqual(stats['统计']['高分未用'],4)
        self.assertTrue(all(x['需核对'] for x in rows if x['编号'] in 'BCDE'))
        self.assertNotIn('H',[x['id'] for x,m in choose(self.d,'final',[])])

if __name__=='__main__':unittest.main(verbosity=2)

