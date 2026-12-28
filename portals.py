"""无需登录的公开列表。只识别带职位独立链接和公司链接的可见结果。"""
from collections import defaultdict
from html.parser import HTMLParser
import re, time
from urllib.parse import urljoin,urlsplit
from urllib.request import urlopen, Request
from model import plain, prepare

FEEDS={
    'BOSS直聘':[
        'https://www.zhipin.com/zhaopin/1e70bf2d4e04f3cc1Hxy2tu8GA~~/',
        'https://www.zhipin.com/zhaopin/25b8b9f45d77bc5a0nB72Ny8Ew~~/',
        'https://www.zhipin.com/zhaopin/6c3f2d888cab02d303J83NS8GQ~~/',
        'https://www.zhipin.com/zhaopin/6d319a0c550edbc00nB72dS7FA~~/',
        'https://www.zhipin.com/zhaopin/92ca5adbbe2d022c03x-2d67EQ~~/',
        'https://www.zhipin.com/zhaopin/9e00dd25c3fa70fd03F53N-0EA~~/',
        'https://www.zhipin.com/zhaopin/ac4cca6a1922f3b803Bz2Nu1Ew~~/',
        'https://www.zhipin.com/zhaopin/d162c9a8513006cf03192N-5GA~~/',
        'https://www.zhipin.com/zhaopin/e824d415ede5f7951XNy09S1EQ~~/',

        'https://www.zhipin.com/zhaopin/9b96a549e0d2fdc70nZ53dm8Fw~~/',
        'https://www.zhipin.com/zhaopin/032c95faa9cc5a080nB739m5Fw~~/',
        'https://www.zhipin.com/zhaopin/fc5a259579e2c45003J83dS7/'],
    '智联招聘':['https://www.zhaopin.com/zhaopin/2dfda02060c34dfd944ce984364816a1/']
}

class Cards(HTMLParser):
    def __init__(self,url):
        super().__init__()
        self.url=url
        self.skip=0
        self.href=''
        self.items=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript'): self.skip+=1
        if tag=='a': self.href=urljoin(self.url,dict(attrs).get('href') or '')
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript'): self.skip=max(0,self.skip-1)
        if tag=='a': self.href=''
    def handle_data(self,data):
        if self.skip or not plain(data): return
        if self.href and self.items and self.items[-1][0]==self.href:
            self.items[-1][1]+=' '+plain(data)
        else: self.items.append([self.href,plain(data)])

JOB=r'/(?:job_detail|jobdetail)/'
def extract(page,source,url):
    parser=Cards(url);parser.feed(page)
    items=parser.items
    starts=[i for i,(href,_) in enumerate(items) if re.search(JOB,href)]
    for i,end in zip(starts,starts[1:]+[len(items)]):
        href,name=items[i]
        if urlsplit(href).hostname!=urlsplit(url).hostname or not href.startswith('https://'): continue
        if '实习' not in name or len(name)>95: continue
        box=items[i+1:min(end,i+40)]
        co=next(((n,x) for n,(u,x) in enumerate(box) if re.search(r'/gongsi/|/company/|/comp(?:any)?detail/|company\.zhaopin\.com/',u)),None)
        if not co: continue
        text=' '.join(x for _,x in box[:co[0]])
        place=re.search(r'北京(?:\s*[\u4e00-\u9fa5]{2,5}区)?',text)
        if not place or re.search('已下线|已结束|已关闭|停止招聘',text): continue
        wage=re.search(r'\d+(?:\.\d+)?\s*[-~至]\s*\d+(?:\.\d+)?\s*(?:元/天|[kK]|元/月)',name+' '+text)
        title=re.split(r'\s*\d+(?:\.\d+)?\s*[-~至]\s*\d+',name)[0]
        edu=re.search(r'本科|硕士|博士|大专|学历不限',text)
        name_map={'百度在线':'百度','迅雷网络':'迅雷','SenseTime':'商汤科技'}
        row=dict(company=name_map.get(co[1],co[1]),title=title,url=href.split('?')[0],ref=url,source=source+' · 列表摘要',
                 city=place[0],pay=wage[0] if wage else '',type='实习',desc=text[:650],
                 req='列表要求'+edu[0] if edu else '')
        if prepare(row): yield row

def gather(source):
    jobs=defaultdict(list);issues=[]
    for i,url in enumerate(FEEDS[source]):
        if i: time.sleep(1.5)
        try:
            with urlopen(Request(url,headers={'User-Agent':'InternRadar/1.0'}),timeout=12) as resp:
                if urlsplit(resp.url).path!=urlsplit(url).path: raise ValueError('页面重定向')
                page=resp.read(4_000_000).decode('utf-8','replace')
            rows=list(extract(page,source,url))
            if not rows: raise ValueError('无可解析的公开职位')
            for row in rows: jobs[row['company']].append(row)
        except Exception as e:
            issues.append(str(e)[:90])
            break
    note=source+' · '+('；'.join(issues) if issues else '公开列表抽样')
    return [dict(company=c,rows=r,note=note) for c,r in jobs.items()] or [dict(company=source+'（平台）',rows=[],note=note)]
