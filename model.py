"""北京开发实习筛选。岗位分类和资格判断均可离线复算。"""
import re, html, unicodedata
from urllib.parse import urlsplit, parse_qs


SITES = {
    '字节跳动': 'https://jobs.bytedance.com/campus/position',
    '腾讯': 'https://careers.tencent.com/jobopportunity.html',
    '美团': 'https://zhaopin.meituan.com/web/campus',
    '百度': 'https://talent.baidu.com/jobs/list?recruitType=INTERN'
}
PORTALS = {
    "BOSS直聘":"https://www.zhipin.com/web/geek/job?city=101010100&query=北京后端实习",
    "智联招聘":"https://www.zhaopin.com/zhaopin/2dfda02060c34dfd944ce984364816a1/",
    "实习僧":"https://www.shixiseng.com/",
    "牛客":"https://www.nowcoder.com/jobs",
    "其他公开渠道":"https://www.liepin.com/"
}
def platform(r):
    h=urlsplit(r['url']).hostname or ''
    for domain,tag in [('zhipin.com','BOSS直聘'),('zhaopin.com','智联招聘'),('shixiseng.com','实习僧'),('nowcoder.com','牛客')]:
        if h==domain or h.endswith('.'+domain): return tag
    
    return r['company'] if r['company'] in SITES and (r.get('level')!='线索' or '官网索引' in r['source']) else '其他公开渠道'

SKILLS = {x: re.escape(x) for x in (
    'Java Python TypeScript JavaScript C++ Rust Scala PHP Kotlin Spring MySQL Redis PostgreSQL '
    'SQL Kafka Flink Spark Docker Linux FastAPI Django Elasticsearch Git JVM RPC '
    'LangChain LangGraph AutoGen CrewAI Eino Dify RAG MCP Prompt PyTorch Transformer '
    'gRPC MongoDB ClickHouse Shell CUDA React Vue HTML CSS Flutter TypeScript Next.js Angular MyBatis STM32 Qt C# Vite Postman JMeter'
).split()}
SKILLS.update({'Go':r'go(?:lang)?','Spring Boot':r'spring[ -]?boot','Kubernetes':r'kubernetes|k8s',
    'LLM':r'llms?|大(?:语言)?模型','工具调用':r'function[ _-]?calling|tool[ _-]?calling|工具调用',
    '向量检索':r'向量(?:检索|数据库)|vector search','消息队列':r'消息队列|mq',
    '分布式':r'分布式','C':r'c(?![+#])','Node.js':r'node\.?js'})
PATTERNS={k:re.compile(r'(?<![a-z0-9])(?:'+v+r')(?![a-z0-9])',re.I) for k,v in SKILLS.items()}

def plain(t):
    t=html.unescape(re.sub('<[^>]*>', ' ', str(t or '')))
    return ' '.join(unicodedata.normalize('NFKC',t).split())

def skills(t):
    return [k for k,v in PATTERNS.items() if v.search(t)]

def directions(title,desc):
    if re.search('产品经理|运营实习|销售实习|游戏策划|设计师|招聘实习|产品实习|软件销售',title):
        return []
    back = re.search(r'后端|后台开发|后台研发|服务端|服务器开发|backend|back.end|Java\s*开发|Golang开发',title,re.I)
    agent = re.search('Agent|智能体',title,re.I)
    dev = re.search('开发|研发|工程|架构|实习生|编程|Runtime|Harness|Infra|全栈',title,re.I)
    if dev and not back:
        back = re.search('(?:负责|参与|建设|搭建|实现).{0,22}(?:后端|后台服务|服务端)(?:研发|工程|服务|开发|系统|模块|架构|接口|功能)',desc)
    if not back and re.search('Java实习',title,re.I) and re.search('Spring|MySQL|服务端',desc,re.I): back=True
    if dev and not agent:
        agent = re.search(r'(?:构建|开发|研发|搭建|实现|设计|参与|优化|集成|落地).{0,18}(?:Agent|智能体)|(?:Agent|智能体).{0,12}(?:开发|落地|编排|设计|研发|建设|构建|基础设施)',desc,re.I)
    tags=(['后端'] if back else [])+(['Agent'] if agent and dev else [])
    for label,pattern in ROLE_PATTERNS.items():
        if re.search(pattern,title,re.I):
            tags.append(label)
    if not tags and re.search(r'软件|工程开发|系统研发|程序员|研发工程|软件工程|开发实习|研发实习|software engineer|Python|C\+\+',title,re.I):
        tags.append('软件研发')
    return tags

ROLE_PATTERNS = {
    '全栈':r'全栈|前后端|full.?stack', '前端':r'前端|front.?end',
    '客户端':r'客户端|移动端|Android|iOS开发|游戏开发|游戏研发|Unity|UE5',
    '嵌入式':r'嵌入式|固件|驱动开发', '测试开发':r'测试开发|测试工具开发|测开|自动化测试|SDET',
    '软件测试':r'^(?!.*(?:测试开发|测开|测试工具开发|自动化测试)).*(?:软件测试|测试实习|测试工程师|质量保障|QA实习)',
    'AI应用':r'AI应用|大模型开发|AI开发|AI研发|AIGC开发',
    '云平台':r'云平台|平台研发|平台开发|基础设施|云原生',
    '数据开发':r'数据开发|数据研发|数据工程|数仓|大数据开发',
    '安全研发':r'安全研发|安全开发|规则开发', '算法研发':r'算法开发|算法研发|算法工程',
    '运维':r'运维开发|DevOps|SRE'
}
VALID_ROLES={'后端','Agent','软件研发',*ROLE_PATTERNS}

def eligibility(t):
    if re.search(r'不(?:接受|招收?|接收)本科|仅限?(?:硕士|博士|研究生)',t):
        return '条件不符','明确不接收本科'
    grade=re.search(r'(?:20)?\d{2}(?:[/、](?:20)?\d{2})?届(?:及以后|优先)?|大[一二三四](?:及以上)?|全体在校生|年级不限',t)
    why=grade[0] if grade else '年级未注明'
    if '本科' in t: return '接受本科',why
    if re.search('学历不限|不限学历',t): return '学历不限',why
    if re.search(r'列表要求(?:硕士|博士|研究生)|(?:硕士|博士|研究生)(?:在读|及以上|以上|学历|学位|实习生)',t):
        return '条件不符','要求研究生学历'
    return '待核实',why

def attendance(t):
    t=re.sub(r'\s','',t).translate(str.maketrans('一二三四五六七八九','123456789'))
    days=re.findall(r'(?:每周|1周|周均|周出勤)[^，。；,;、\d]{0,10}(\d)(?:[-~至到]\d)?天',t)
    days+=re.findall(r'(\d)天[/每]周',t)
    months=re.findall(r'(?:实习|持续|连续|至少|保证|为期|到岗|出勤|时长|周期)[^，。；,;、\d]{0,9}(\d{1,2})(?:[-~至到]\d{1,2})?个?月',t)
    return max([int(x) for x in days if 0<int(x)<8],default=0),max([int(x) for x in months if 0<int(x)<=24],default=0)

def key(company,url):
    u=urlsplit(url)
    if u.scheme!='https' or not u.hostname or u.username or re.search(r'[\s\\]',url):
        raise ValueError('需要有效的 HTTPS 来源')
    q=parse_qs(u.query)
    host=u.hostname
    if host in ('jobs.bytedance.com','careers.larksuite.com','bytedance.jobs.feishu.cn') and '/position/' in u.path:
        code=u.path.split('/position/')[-1].split('/')[0]
    elif host=='talent.baidu.com' and '/detail/' in u.path: code=u.path.rstrip('/').split('/')[-1]
    elif host=='zhaopin.meituan.com' and q.get('jobUnionId'): code=q['jobUnionId'][0]
    elif host=='careers.tencent.com' and q.get('postId'): code=q['postId'][0]
    else: code=host+u.path.rstrip('/')+''.join(':'+q[n][0] for n in ('id','jobId','jobIds','positionId','job_id') if n in q)
    if host.endswith('.nowcoder.com'):
        nid=re.search(r'/jobs/detail/(\d+)',u.path)
        if nid or q.get('jobId'): code='nowcoder:'+(nid[1] if nid else q['jobId'][0])
    if not code: raise ValueError('缺少职位编号')
    return company+':'+code

def prepare(row):
    r={k:plain(row.get(k)) for k in ['company','title','city','desc','req','date','source','url','ref','type']}
    if not r['company']: raise ValueError('缺少公司')
    if not r['title'] or not r['city']: raise ValueError('缺少岗位名或地点')
    if not re.search('北京|Beijing',r['city'],re.I): return
    if '实习' not in r['type']+r['title'] and 'intern' not in (r['type']+r['title']).lower(): return
    if '非实习' in r['type']+r['title']: return
    r['id']=key(r['company'], r['url'])
    r['links']=row.get('links',{})
    for link in r['links']: key(r['company'],link)
    if r['ref']: key(r['company'],r['ref'])
    r['roles']=directions(r['title'],r['desc'])
    for field in ('role','edu','grade','tech','check','datetype'):
        r[field]=plain(row.get(field))
    if r['role'] in VALID_ROLES:
        r['roles']=list(dict.fromkeys([r['role'],*r['roles']]))
    if not r['roles']: return
    full=' '.join([r['title'],r['desc'],r['req']])
    r['skills']=skills(full+' '+r['tech'])
    r['fit'],r['reason']=eligibility(r['edu']+' '+r['type']+' '+full)
    if r['grade'] and r['fit']!='条件不符': r['reason']=r['grade']
    r['days'],r['months']=attendance(full)
    for keyname,limit in [('days',7),('months',36)]:
        n=int(row.get(keyname) or 0)
        if 0<n<=limit: r[keyname]=n
    r['pay']=plain(row.get('pay'))
    r['deadline']=plain(row.get('deadline'))
    if r['deadline']:
        from datetime import date
        r['deadline']=date.fromisoformat(r['deadline']).isoformat()
    r['level']=row.get('level','线索')
    r['channel']=platform(r)
    if r['level'] not in ('线索','官网详情','官网列表'): raise ValueError('未知来源级别')
    r['closed']=row.get('closed') is True
    return r


def same_listing(a,b):
    if a['company']!=b['company']: return False
    if a['id']==b['id'] or a['url'] in b.get('links',{}) or b['url'] in a.get('links',{}): return True
    if a['channel']==b['channel']: return False
    def clean(s): return re.sub(r'[\W_]', '',s.lower())
    def code(r): return set(re.findall(r'(?<![A-Za-z])(?:MJ|J|A)\d{5,}',r['title'],re.I))
    if code(a) and code(b): return bool(code(a)&code(b))
    if clean(a['title'])!=clean(b['title']): return False
    from difflib import SequenceMatcher
    x,y=[clean(r['desc']+r['req'])[:1500] for r in (a,b)]
    return min(len(x),len(y))>=16 and SequenceMatcher(None,x,y,autojunk=False).ratio()>=.88
