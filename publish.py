"""Publish public listings only. Daily files are dated by verification in Beijing."""
from radar import *
import re
from collections import defaultdict
from urllib.parse import urlsplit

now=datetime.now(TZ)
today=now.date().isoformat()
db=connect()
def safe(row):
    if re.search(r'@|(?<!\d)1[3-9]\d{9}(?!\d)|微信号|手机号|电话[:：]|/Users/|token=|signature=',dump(row),re.I):
        return False
    try:
        u=urlsplit(row['url'])
        j=prepare(row)
        return u.scheme=='https' and not u.password and j and j['fit']!='条件不符'
    except (ValueError,KeyError,TypeError):
        return False

def save(batch,at):
    batch['rows']=[r for r in batch['rows'] if safe(dict(r,company=batch['company']))]
    batch['complete']=False
    batch['note']='公开列表 · '+str(len(batch['rows']))+' 条可用记录' if batch['rows'] else '未获取可用记录，保留历史'
    record(db,batch,at)

with db:
    db.execute('CREATE TABLE IF NOT EXISTS imported(file TEXT PRIMARY KEY)')
    for f in sorted(HOME.glob('20??-??-??*.json')):
        if f.name[:10]>today or db.execute('SELECT 1 FROM imported WHERE file=?',(f.name,)).fetchone(): continue
        groups=defaultdict(list)
        for r in json.loads(f.read_text()):
            if safe(r): groups[r['company']].append(r)
        for c,rows in groups.items():
            save(dict(company=c,rows=rows),f.name[:10]+' 00:00')
        db.execute('INSERT INTO imported VALUES (?)',(f.name,))
    if '--sync' in sys.argv:
        with ThreadPoolExecutor(5) as pool:
            tasks=[pool.submit(collect,c) for c in SITES]+[pool.submit(gather,c) for c in FEEDS]
            count=0
            for task in tasks:
                try: result=task.result()
                except Exception: continue
                for b in result if isinstance(result,list) else [result]:
                    save(b,now.strftime('%Y-%m-%d %H:%M'))
                    count+=len(b['rows'])
            print('Usable source records:',count)
            if not count: print('::warning::No sources returned usable jobs. Historical data retained.')
    rows=[j for j in snapshot(db,now)['jobs'] if j['age']==0 and j['state']=='跟踪中']
    (HOME/'reports').mkdir(exist_ok=True)
    (HOME/'reports'/f'{today}.json').write_text(dump(rows))
    d=render(db,now)
    if not d['jobs']: raise RuntimeError('Refuse empty deployment')
    print('Tracked:',len(d['jobs']),'Today:',len(rows))
    (HOME/'site').mkdir(exist_ok=True)
    (HOME/'site/index.html').write_bytes((HOME/'实习雷达.html').read_bytes())
