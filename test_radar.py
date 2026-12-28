import unittest,tempfile,json
from pathlib import Path
from datetime import datetime
from model import eligibility,skills,prepare,attendance,key
from radar import connect,record,render,snapshot,HOME,TZ
from portals import extract,FEEDS
from sources import unpack

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.db=connect(self.root)
        self.r=dict(company='百度',title='后端开发实习生',city='北京',type='实习',level='官网列表',
                    url='https://talent.baidu.com/jobs/detail/INTERN/1',desc='负责后端服务开发和调试，构建稳定的数据服务',req='本科在读 Python Redis')
        self.q={**self.r,'url':self.r['url']+'2','title':'Agent开发实习生'}
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def write(self,d,*rows,full=True):
        record(self.db,dict(company='百度',rows=rows,complete=full),f'2026-12-{d:02} 08:30')
    def get(self):
        return snapshot(self.db,datetime(2026,12,26,tzinfo=TZ))
    def test_filter(self):
        self.assertFalse(prepare(dict(self.r,city='上海')))
        self.assertFalse(prepare(dict(self.r,title='Agent产品经理实习生')))
        self.assertFalse(prepare(dict(self.r,type='正式',title='后端工程师')))
        self.assertEqual(prepare(self.q)['roles'],['后端','Agent'])
    def test_stack(self):
        self.assertEqual(set(skills('Python python Golang C++ JavaScript Kafka')) ,{'Python','Go','C++','JavaScript','Kafka'})
        self.assertEqual(attendance('为期3个月，实际每周至少四天，实习4个月及以上'),(4,4))
    def test_fit(self):
        for s in ('2027届本科','2026/2027届本科','大三大四本科','本科及以上'):
            self.assertEqual(eligibility(s)[0],'接受本科')
        self.assertEqual(eligibility('仅限硕士')[0],'条件不符')
        self.assertEqual(eligibility('学历不限')[0],'学历不限')
        self.assertEqual(eligibility('27届优先')[0],'待核实')
        for role in ('前端','全栈','测试开发','嵌入式','客户端','软件测试'):
            self.assertIn(role,prepare(dict(self.r,title=role+'实习生',desc=''))['roles'])
    def test_state(self):
        self.write(20,self.r,self.q)
        self.write(21,self.r,self.q)
        self.write(22,self.r,full=False)
        self.write(22)
        self.assertTrue(all(not j['missing'] for j in self.get()['jobs']))
        self.write(23,self.r);self.write(23,self.r)
        self.assertEqual(len(self.get()['events']),2)
        self.write(24,self.r)
        self.assertEqual(self.get()['events'][0]['action'],'疑似下线')
        self.write(25,self.q,self.r)
        self.assertEqual(self.get()['events'][0]['action'],'重新出现')
        self.write(26,{**self.r,'req':'Go'},self.q)
        self.assertEqual(self.get()['events'][0]['diff'][0][-1],'Go')
    def test_merge(self):
        a=dict(self.r,level='线索',url='https://www.zhipin.com/job_detail/a.html')
        b=dict(a,url='https://www.zhaopin.com/jobdetail/2.htm')
        self.write(22,a);self.write(23,b);self.write(24,a)
        self.assertEqual(len(self.get()['jobs']),1)
        self.assertIn(b['url'],self.get()['jobs'][0]['links'])
        self.assertEqual(key('百度',a['url']),key('百度',a['url']+'?utm=6'))
        self.assertNotEqual(key('腾讯','https://careers.tencent.com/jobdesc.html?postId=1'),key('腾讯','https://careers.tencent.com/jobdesc.html?postId=2'))
    def test_aging(self):
        self.write(24,dict(self.r,deadline='2026-12-25'))
        self.assertEqual(self.get()['jobs'][0]['state'],'已过期')
        self.write(26,dict(self.r,closed=True))
        self.assertEqual(self.get()['jobs'][0]['state'],'已下线')
    def test_public_html(self):
        for source,path,companypath in [('BOSS直聘','job_detail','gongsi'),('智联招聘','jobdetail','company')]:
            page=f'<a href="/{path}/1.html">Java后端实习生</a>200-300元/天 北京海淀区 本科 Python <a href="/{companypath}/x.html">测试公司</a>'
            self.assertEqual(list(extract(page,source,FEEDS[source][0]))[0]['company'],'测试公司')
            self.assertFalse(list(extract('登录验证',source,FEEDS[source][0])))
    def test_sources(self):
        for co,fields in [('百度',dict(workPlace='北京',postId=1,name='Java后端实习生')),
            ('腾讯',dict(LocationName='北京',RecruitPostName='Java后端实习生',PostId='123')),
            ('字节跳动',dict(city_list=[dict(code='CT_11')],id='345',title='Java后端实习生')),
            ('美团',dict(cityList=[dict(name='北京')],name='Java后端实习生',jobUnionId=456))]:
            self.assertTrue(prepare(unpack(co,fields)))
    def test_initial(self):
        rows=json.loads((HOME/'initial.json').read_text())
        for _ in range(2):
            for batch in rows: record(self.db,batch,'2026-12-26 09:30')
        d=render(self.db,datetime(2026,12,26,tzinfo=TZ),self.root)
        self.assertEqual(len(d['jobs']),len(d['events']))
        self.assertEqual(len(d['jobs']),62)
        self.assertEqual(len({j['company'] for j in d['jobs']}),44)
        self.assertTrue(all(j['url'].startswith('https://') and '北京' in j['city'] for j in d['jobs']))
        self.assertTrue((self.root/'reports/2026-W52.md').is_file())
        self.assertNotIn('__PAYLOAD__',(self.root/'实习雷达.html').read_text())
if __name__=='__main__': unittest.main()
