"""四家公开职位列表。接口变化、分页不完整、详情缺失都会降级，禁止据此下架。"""
import json, time, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta
from model import SITES, plain, directions

TZ=timezone(timedelta(hours=8))
BYTE,TX,MT,BD=SITES
def query(company,path,body,mode='json'):
    origin='https://'+urllib.parse.urlsplit(SITES[company]).netloc
    url=origin+path
    headers={'Accept':'application/json','Origin':origin,'Referer':SITES[company],
             'User-Agent':'InternRadar/1.0 (personal internship search)'}
    if company==BYTE: headers.update({'website-path':'campus','portal-channel':'campus'})
    if company==MT: headers['X-Requested-With']='XMLHttpRequest'
    if mode=='json':
        headers['Content-Type']='application/json'
        payload=json.dumps(body).encode()
    else:
        payload=urllib.parse.urlencode(body).encode()
        if mode=='get':
            url+='?'+payload.decode()
            payload=None
    request=urllib.request.Request(url,payload,headers)
    with urllib.request.urlopen(request,timeout=15) as res:
        obj=json.loads(res.read(10_000_000))
    status,ok,data={BYTE:('code',0,'data'),BD:('status','ok','data'),
                    MT:('status',1,'data'),TX:('Code',200,'Data')}[company]
    if obj.get(status)!=ok or not isinstance(obj.get(data),dict):
        raise ValueError('列表不可用，返回状态 '+str(obj.get(status)))
    return obj[data]

def page(c,n):
    if c==BYTE:
        d=query(c,'/api/v1/search/job/posts',dict(keyword='',limit=50,offset=(n-1)*50,
            job_category_id_list=[],city_code_list=['CT_11'],recruitment_id_list=['202'],portal_type=3,recruit_type=1))
        return d['job_post_list'],int(d.get('count',d.get('total')))
    if c==BD:
        d=query(c,'/httservice/getPostListNew',dict(recruitType='INTERN',pageSize=10,keyWord='',curPage=n,
                projectType='',workPlace='1100',postType=''),'form')
        return d['list'],int(d['total'])
    if c==TX:
        d=query(c,'/tencentcareer/api/post/Query',dict(countryId='',cityId='1',bgIds='',productId='',
              categoryId='',parentCategoryId='',attrId='3',keyword='',pageIndex=n,pageSize=50,language='zh-cn',area='cn'),'get')
        return d['Posts'],int(d['Count'])
    d=query(c,'/api/official/job/getJobList',dict(page=dict(pageNo=n,pageSize=30),jobShareType='1',
             keywords='',cityList=['001001'],department=[],jfJgList=[],jobType=[dict(code='2',subCode=[])],
             typeCode=[],specialCode=[]))
    return d['list'],int(d['page']['totalCount'])

def date_text(d):
    if str(d).isdigit() and len(str(d)) in (10,13):
        return datetime.fromtimestamp(int(d)/(1000 if len(str(d))==13 else 1),TZ).date().isoformat()
    return str(d or '')[:10].replace('/','-')

def unpack(c,r):
    g=r.get
    if c==BYTE:
        cities=g('city_list') or g('city_info_list') or [g('city_info') or {}]
        city='、'.join(x.get('cn_name') or x.get('name') or ('北京' if x.get('code')=='CT_11' else '') for x in cities)
        title,desc,req,dt=r['title'],g('description'),g('requirement'),g('publish_time')
        url=SITES[c]+'/'+str(r['id'])+'/detail'
        kind=(g('recruit_type') or {}).get('name') or '实习'
        if '正式' in kind or '社招' in kind: raise ValueError('渠道不符')
    elif c==TX:
        city=g('LocationName') or ('北京' if str(g('LocationId'))=='1' else '')
        title,desc,req,dt=r['RecruitPostName'],g('Responsibility'),g('Requirement'),g('LastUpdateTime')
        url='https://careers.tencent.com/jobdesc.html?postId='+str(r['PostId'])
        if str(g('PostAttrId') or g('AttrId') or '3')!='3': raise ValueError('渠道不符')
        kind='实习'
    elif c==MT:
        city='、'.join(x.get('name','') for x in r['cityList'])
        title,desc,req,dt=r['name'],g('jobDuty'),g('jobRequirement'),g('refreshTime')
        url='https://zhaopin.meituan.com/web/position/detail?jobUnionId='+str(r['jobUnionId'])+'&jobType=2'
        if str(g('jobType',2))!='2': raise ValueError('渠道不符')
        kind='实习'
    else:
        city=r['workPlace']
        title,desc,req,dt=r['name'],g('workContent'),g('serviceCondition'),g('updateDate') or g('publishDate')
        url='https://talent.baidu.com/jobs/detail/INTERN/'+str(r['postId'])
        if g('recruitType','INTERN')!='INTERN': raise ValueError('渠道不符')
        kind=g('projectName') or '实习'
    if not plain(city) or not plain(title): raise ValueError('位置或标题缺失')
    return dict(company=c,title=title,city=city,desc=desc,req=req,url=url,date=date_text(dt),
                type=kind if '实习' in kind else '实习',level='官网列表',source='官方招聘')

def collect(c):
    rows=[];seen=set();total=None;warnings=set()
    try:
        for n in range(1,101):
            if n>1: time.sleep(1.2)
            batch,count=page(c,n)
            if not isinstance(batch,list) or not batch: raise ValueError('列表为空，保留历史')
            if total is None: total=count
            if count!=total: warnings.add('翻页时总数变化')
            before=len(seen)
            for raw in batch:
                row=unpack(c,raw)
                if row['url'] in seen:
                    warnings.add('分页重复')
                    continue
                seen.add(row['url'])
                if not ('北京' in str(row['city']) or 'beijing' in str(row['city']).lower()):
                    warnings.add('城市筛选异常')
                    continue
                if not directions(plain(row['title']),plain(row['desc'])): continue
                if c in (TX,MT) and (not row['req'] or not row['desc']):
                    time.sleep(1.1)
                    try:
                        if c==TX:
                            extra=query(c,'/tencentcareer/api/post/ByPostId',dict(postId=raw['PostId'],language='zh-cn'),'get')
                        else:
                            extra=query(c,'/api/official/job/getJobDetail',dict(jobUnionId=raw['jobUnionId'],jobShareType='1'))
                        row=unpack(c,{**raw,**extra})
                    except Exception:
                        warnings.add('部分详情未取到')
                if not row['req']: warnings.add('部分任职条件缺失')
                rows.append(row)
            if len(seen)>=total or len(seen)==before: break
        if len(seen)!=total or not rows: warnings.add('样本不完整')
    except Exception as exc:
        warnings.add(str(exc)[:125])
    return dict(company=c,rows=rows,complete=not warnings,scanned=len(seen),note='，'.join(sorted(warnings)) or '官网分页完成')
