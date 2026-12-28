"""python3 radar.py [sync | ingest FILE | render | list]"""
import argparse, json, sqlite3, sys, os
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from model import SITES, PORTALS, prepare, same_listing, key
from sources import collect,TZ
from portals import gather, FEEDS

HOME=Path(__file__).resolve().parent
FIELDS={'title':'名称','city':'地点','type':'类型','desc':'工作内容','req':'任职要求','date':'页面日期','pay':'薪资','deadline':'截止日期'}
def dump(obj): return json.dumps(obj,ensure_ascii=False,separators=(',',':'))

def connect(root=HOME):
    db=sqlite3.connect(root/'radar.sqlite3',timeout=20)
    db.row_factory=sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, company TEXT, payload TEXT, first TEXT,
       last TEXT, state TEXT, missing TEXT, official INTEGER);
    CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, id TEXT, at TEXT, action TEXT,
       before TEXT, after TEXT, fields TEXT);
    CREATE TABLE IF NOT EXISTS logs(company TEXT, at TEXT, ok INTEGER, num INTEGER, scanned INTEGER, note TEXT);
    CREATE INDEX IF NOT EXISTS e_time ON events(at);
    """)
    return db

def record(db,batch,at):
    c=batch['company']
    if not c.strip(): raise ValueError('公司名为空')
    curated={}
    for raw in batch['rows']:
        if raw.get('company',c)!=c: raise ValueError('公司不匹配')
        row=prepare({**raw,'company':c})
        if row:
            match=next((x for x in curated.values() if same_listing(x,row)),None)
            if match and match['id']!=row['id']:
                match['links'][row['url']]=row['source']
            else: curated[row['id']]=row
    count=len(curated)
    full=bool(c in SITES and batch.get('complete') and count and all(r['level']=='官网列表' for r in curated.values()))
    note=batch.get('note','公开网页补查')
    if 'nodename nor servname' in note or 'Name or service not known' in note:
        note='终端无法解析域名，保留原数据'
    old=db.execute("SELECT * FROM jobs WHERE company=?",(c,)).fetchall()
    previous={j['id']:j for j in old}
    if full and count < .5*sum(j['official'] and j['state']=='跟踪中' for j in old):
        full=False
        note+='，样本骤降，暂停缺失判断'
    def event(k,action,prior,new,fields=()):
        db.execute('INSERT INTO events(id,at,action,before,after,fields) VALUES(?,?,?,?,?,?)',
                   (k,at,action,dump(prior),dump(new),dump(list(fields))))
    observed=set()
    for k,r in curated.items():
        prev=previous.get(k)
        if not prev:
            prev=next((j for j in old if same_listing(json.loads(j['payload']),r)),None)
            if prev:
                k=prev['id']
                r['id']=k
        observed.add(k)
        p=json.loads(prev['payload']) if prev else {}
        official=r['level']=='官网列表'
        if prev:
            r['links']={**p.get('links',{}),**r['links']}
            if p['url']!=r['url'] and not official and p['id']!=key(c,r['url']) and not (r['level']=='官网详情' and p['level']=='线索'):
                p.setdefault('links',{})[r['url']]=r['source']
                if not prev['official'] and not r['closed'] and prev['state']=='跟踪中':
                    db.execute('UPDATE jobs SET payload=?,last=? WHERE id=?',(dump(p),at,k))
                else:
                    db.execute('UPDATE jobs SET payload=? WHERE id=?',(dump(p),k))
                continue
            if p['url']!=r['url']: r['links'][p['url']]=p['source']
        if prev and not official and not r['closed']:
            if (prev['official'] and r['level']=='线索') or (p['level']=='官网详情' and r['level']=='线索') or (prev['state']=='已下线' and r['level']=='线索'):
                continue
        if prev and not r['closed'] and prev['state']=='跟踪中' and '列表摘要' in r['source'] and '列表摘要' not in p['source']:
            db.execute("UPDATE jobs SET last=? WHERE id=?",(at,k))
            continue
        if prev and not r['closed']:
            for field in ('req','desc','date','ref','pay','deadline','role','tech','grade','edu','datetype','check','days','months'):
                if p.get(field) and not r[field]: r[field]=p[field]
            r=prepare(r)
            r['id']=k
        state='已下线' if r['closed'] else '跟踪中'
        if not prev: event(k,'首次收录' if not r['closed'] else '已下线',{},r)
        elif state!=prev['state']:
            event(k,'重新出现' if not r['closed'] else '已下线',p,r)
        else:
            changes=[f for f in FIELDS if p.get(f)!=r[f]]
            if changes:
                event(k,'补全详情' if p['level']!=r['level'] else '信息变更',p,r,changes)
        db.execute('REPLACE INTO jobs VALUES(?,?,?,?,?,?,?,?)',
            (k,c,dump(r),prev['first'] if prev else at,at,state,None,int(official or bool(prev and prev['official']))))
    if full:
        for k,j in previous.items():
            if k in observed or j['state']!='跟踪中' or not j['official'] or j['last'][:10]==at[:10]: continue
            if not j['missing']:
                db.execute('UPDATE jobs SET missing=? WHERE id=?',(at[:10],k))
            elif j['missing']<at[:10]:
                p=json.loads(j['payload'])
                event(k,'疑似下线',p,p)
                db.execute("UPDATE jobs SET state='疑似下线' WHERE id=?",(k,))
    db.execute('INSERT INTO logs VALUES(?,?,?,?,?,?)',(c,at,full,count,batch.get('scanned',len(batch['rows'])),note))
    return dict(company=c,matched=count,complete=full,note=note)

def snapshot(db,now):
    jobs=[]; events=[]
    for row in db.execute('SELECT * FROM jobs ORDER BY first DESC'):
        j=prepare(json.loads(row['payload']))
        if not j: continue
        j['id']=row['id']
        j.update({k:row[k] for k in ('first','last','state','missing')})
        j['age']=(now.date()-datetime.fromisoformat(j['last']).date()).days
        if j['deadline'] and j['deadline']<now.date().isoformat() and j['state']=='跟踪中':
            j['state']='已过期'
        jobs.append(j)
    for row in db.execute('SELECT * FROM events WHERE at>=? ORDER BY seq DESC',((now.date()-timedelta(days=89)).isoformat(),)):
        p,r=json.loads(row['before']),json.loads(row['after'])
        events.append(dict(id=row['id'],at=row['at'],action=row['action'],company=r['company'],title=r['title'],
                     diff=[[FIELDS[f],p.get(f),r.get(f)] for f in json.loads(row['fields'])]))
    logs=[dict(x) for x in db.execute('SELECT * FROM logs ORDER BY rowid DESC LIMIT 100')]
    return dict(jobs=jobs,events=events,logs=logs,sites={**PORTALS,**SITES},at=now.strftime('%Y-%m-%d %H:%M'),
                start=(now.date()-timedelta(days=6)).isoformat())

def db_history_available(d):
    return any(e['at'][:10]<d['start'] for e in d['events'])

def report(d):
    start,day=d['start'],d['at'][:10]
    recent=[j for j in d['jobs'] if j['last'][:10]>=start and j['state']=='跟踪中']
    ev=[e for e in d['events'] if e['at'][:10]>=start]
    total=len(recent)
    counts=Counter(e['action'] for e in ev)
    top=Counter(s for j in recent for s in j['skills']).most_common(15)
    lines=['# 北京开发实习周报',f'{start} 至 {day} · 北京时间 · 本科各年级',
           '## 本周动态',f'近七天检索到且仍在跟踪的岗位 {total} 个。首次收录 {counts["首次收录"]} 个，信息变更 {counts["信息变更"]} 次，补全详情 {counts["补全详情"]} 次，重新出现 {counts["重新出现"]} 次，疑似下线 {counts["疑似下线"]} 个，确认下线 {counts["已下线"]} 个。',
           '首次收录按本地首次发现计算，可能包含旧岗位。官网列表、页面索引和第三方线索的时效不同，投递状态以招聘方为准。']
    lines+=['## 公司与方向']
    companies=Counter(j['company'] for j in recent)
    lines.append(f'共 {len(companies)} 家单位。按主要方向统计如下。')
    lines.append(' · '.join(f'{c} {n} 个' for c,n in Counter(j['roles'][0] for j in recent).most_common()))
    if not db_history_available(d):
        lines.append('缺少完整的上周对照样本，暂不判断趋势。')
    lines.append(' · '.join(f'{c} {n} 个' for c,n in companies.most_common(12)))
    by=Counter(j['channel'] if j['channel'] in PORTALS else '公司官网及索引' for j in recent)
    lines.append('来源分布　'+' · '.join(f'{c} {n} 个' for c,n in by.most_common()))
    if not any(l['ok'] and l['at'][:10]>=start for l in d['logs']):
        lines.append('本期为公开页面抽样，未完成官网全量同步。')
    soon=sorted((j for j in recent if j['deadline'] and 0<=(datetime.fromisoformat(j['deadline']).date()-datetime.fromisoformat(day).date()).days<=7),key=lambda j:j['deadline'])
    if soon: lines+=['## 七天内截止']+[f'- {j["deadline"]} · [{j["company"]} · {j["title"]}]({j["url"]})' for j in soon]
    lines+=['对照每个岗位的年级和出勤要求。','## 技术栈频率','按本周样本去重计数，含职责、要求和加分项。网页摘要可能漏词。']
    lines+=[f'- {name} · {n}/{total}（{n/total:.0%}）' for name,n in top] or ['样本不足。']
    lines+=['## 本科学历与出勤']
    available=[j for j in recent if j['fit'] in ('接受本科','学历不限')]
    n3=sum(0<j['days']<=3 for j in available)
    unknown=sum(not j['days'] for j in available)
    lines.append(f'接受本科或学历不限的岗位 {len(available)} 个，其中标注每周 3 天或更少的有 {n3} 个，出勤天数未知的有 {unknown} 个。优先核实课表和实习时长。')
    for fit in ['接受本科','学历不限','待核实','条件不符']:
        a=[j for j in recent if j['fit']==fit]
        lines.append(f'### {fit} · {len(a)}')
        for j in a:
            days=str(j['days'])+' 天/周' if j['days'] else '周出勤待核实'
            months=str(j['months'])+' 个月' if j['months'] else '时长待核实'
            lines.append(f'- [{j["company"]} · {j["title"]}]({j["url"]}) · {days} · {months} · {j["reason"]} · {j["source"]}')
    lines+=['## 变更明细']+[f'- {e["at"][:10]} {e["action"]} · {e["company"]} · {e["title"]} '+ '、'.join(f[0] for f in e['diff']) for e in ev if e['action']!='首次收录']
    if lines[-1].startswith('##'): lines.append('本周暂无可比较的变动。')
    return '\n\n'.join(lines)+'\n'

def write(path,content):
    tmp=path.with_suffix('.'+str(os.getpid())+'.tmp')
    tmp.write_text(content,encoding='utf8')
    tmp.replace(path)

def render(db,now,root=HOME):
    d=snapshot(db,now)
    daily=root/'reports'/f'{now.date().isoformat()}.json'
    day_rows=json.loads(daily.read_text()) if daily.exists() else []
    d['daily']=[x['url'] for x in day_rows]
    d['expanded']=[x['url'] for x in day_rows if x.get('batch')=='本轮扩充']
    d['report']=report(d)
    folder=root/'reports';folder.mkdir(exist_ok=True)
    write(folder/now.strftime('%G-W%V.md'),d['report'])
    if now.weekday()==0:
        write(folder/now.strftime('%Y-%m-%d-周一简报.md'),d['report'])
    template=(HOME/'dashboard.html').read_text(encoding='utf8')
    write(root/'实习雷达.html',template.replace('__PAYLOAD__',dump(d).replace('<',r'\u003c')))
    return d

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('action',choices=['sync','ingest','render','list'])
    cli.add_argument('file',nargs='?',default='-')
    args=cli.parse_args()
    db=connect()
    if args.action=='list':
        for row in db.execute('SELECT * FROM jobs'):
            obj=json.loads(row['payload'])
            print(row['state'],row['last'][:10],row['company'],obj['title'],obj['url'])
        return
    batches=[]
    if args.action=='sync':
        with ThreadPoolExecutor(4) as pool:
            batches=list(pool.map(collect,SITES))
            for group in pool.map(gather, FEEDS): batches.extend(group)
    elif args.action=='ingest':
        src=json.load(sys.stdin) if args.file=='-' else json.loads(Path(args.file).read_text(encoding='utf8'))
        for item in src:
            item['complete']=False
            for row in item['rows']:
                if row.get('level')=='官网列表': raise ValueError('网页补查请用 官网详情 或 线索')
            batches.append(item)
    now=datetime.now(TZ)
    with db:
        for batch in batches: print(dump(record(db,batch,now.strftime('%Y-%m-%d %H:%M'))))
        d=render(db,now)
    print('累计岗位',len(d['jobs']),'·',HOME/'实习雷达.html')
    if args.action=='sync' and not any(b['rows'] for b in batches): sys.exit(2)
if __name__=='__main__': main()
