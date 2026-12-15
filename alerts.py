"""公开招采与会议日程。所有招采日期按北京时间解释。"""
import datetime as dt
import html
import re
from urllib.parse import urljoin

DATE = re.compile(r'(20\d\d)\s*[-年/.]\s*(\d{1,2})\s*[-月/.]\s*(\d{1,2})日?(?:\s*(上午|下午)?\s*(\d{1,2})\s*[:：点时]\s*(\d{1,2})分?)?')
BID = re.compile(r'(?:提交投标文件|投标文件(?:提交|递交)?|响应文件(?:提交|递交)?|递交响应文件|提交响应文件|投标|报价|响应|递交)(?:的)?截止(?:时间|日期)?')
FILES = re.compile(r'(?:(?:获取|领取|申领|购买|下载|发售)(?:招标|采购|询价|磋商|谈判)?文件|(?:招标|采购|磋商)文件(?:获取|领取|申领|购买|下载|发售)|报名)(?:的)?(?:截止时间|截止日期|时间|期限|截止)')
SEP = r'[\s：:，,、为自从起至到（()）]*'

def stamp(m):
    y, month, day, period, hour, minute = m.groups()
    try:
        value = dt.date(int(y), int(month), int(day)).isoformat()
        if hour:
            h = int(hour)
            if period == '下午' and h < 12:
                h += 12
            value += ' ' + dt.time(h, int(minute)).strftime('%H:%M')
        return value
    except ValueError:
        return ''

def bid_dates(text):
    result = {}
    for label, key in ((BID, 'deadline'), (FILES, 'fileEnd')):
        for tag in label.finditer(text):
            tail = text[tag.end():tag.end()+115]
            if key == 'deadline':
                tail = re.sub(r'^(?:（投标截止时间，下同）)?(?:[、，,及和]?开标时间(?:和地点)?)?', '', tail)
            tail = re.sub(r'^'+SEP, '', tail)
            m = DATE.match(tail)
            if not m or not stamp(m):
                continue
            if key == 'fileEnd' and '截止' not in tag[0]:
                end = re.match(r'\s*(?:至|到|—+|~|～|-)\s*', tail[m.end():])
                if not end:
                    continue
                n = DATE.match(tail, m.end()+end.end())
                if not n or not stamp(n) or stamp(n) < stamp(m):
                    continue
                result['fileStart'] = stamp(m)
                m = n
            result[key] = stamp(m)
            break
    return result

BASE = 'https://www.chnenergybidding.com.cn/bidweb/001/001002/'
ENERGY = BASE+'moreinfo.html'
TOPICS = {
    'cap': r'全氟己酮|FK-5-1-12|灭火微[胶囊]|储能.{0,20}(?:消防|灭火|火灾防控)|(?:消防|灭火).{0,15}储能',
    'mof': r'金属有机[骨框]架|\bMOFs?\b|MOF材料|UiO-66|ZIF-8',
    'ps': r'聚苯乙烯微球|导电微球|各向异性导电膜',
    'silica': r'球形硅微粉|二氧化硅微球',
}

def plain(raw):
    s = re.sub(r'<(script|style)\b.*?</\1>', ' ', raw, flags=re.S|re.I)
    return ' '.join(html.unescape(re.sub(r'<[^>]*>', ' ', s)).split())

def energy_links(page):
    links = {}
    for path, body in re.findall(r'<a\b[^>]*href=["\x27](/bidweb/001/001002/\d+/\d{8}/[\w-]+\.html)["\x27][^>]*>(.*?)</a>', page, re.S|re.I):
        title = plain(body)
        if '招标' in title:
            links[urljoin(BASE,path)] = title
    return links

def energy(get, decode, today, excluded, previous=()):
    links, hits, errors = {}, [], 0
    for u in [ENERGY]+[BASE+str(i)+'.html' for i in range(2,6)]:
        try:
            page = energy_links(decode(get(u,timeout=10)))
            if not page:
                raise ValueError()
            links.update(page)
        except Exception:
            errors += 1
            if not links:
                break
    candidates = [(u,t) for u,t in links.items()
                  if any(re.search(p,t,re.I) for p in TOPICS.values()) or re.search('储能电站|电化学储能|储能系统',t)]
    candidates.sort(key=lambda x:not any(re.search(p,x[1],re.I) for p in TOPICS.values()))
    # 列表翻页后仍需复查近期项目，避免领标期限内失去跟踪。
    watch = {it['url']:it['title'] for it in previous
             if re.fullmatch(re.escape(BASE)+r'\d+/\d{8}/[\w-]+\.html',it.get('url') or '')
             and (it.get('project') or {}).get('checked')
             and ((it['project'].get('deadline') or '9999')[:10] >= today.isoformat())}
    for u,t in dict(candidates[:10]+list(watch.items())[:12]).items():
        day = dt.datetime.strptime(u.split('/')[-2],'%Y%m%d').date()
        if not 0 <= (today-day).days <= 35 or excluded.search(t):
            continue
        try:
            text = plain(decode(get(u,timeout=10)))
            if excluded.search(text):
                continue
            if '招标范围' not in text:
                errors += 1
                continue
            scope = re.split(r'投标人资格|资格要求|业绩要求',text.split('招标范围',1)[1])[0][:4000]
            topics = [k for k,p in TOPICS.items() if re.search(p,t+' '+scope,re.I)]
            if not topics:
                continue
            meta = bid_dates(text)
            start = re.search(r'购买时间[：:\s]*(20\d\d-\d\d-\d\d \d\d:\d\d)', text)
            if start:
                meta['fileStart'] = start[1]
            if meta.get('deadline','9999')[:10] < today.isoformat():
                continue
            num = re.search(r'招标编号[：:为\s]+([A-Za-z0-9_-]{6,})',text)
            if num:
                meta['number'] = num[1]
            if re.search(r'变更公告\s*(?!\s*暂无)[^\s]|终止公告\s*[\d【]',text[:340]):
                meta['reviewChange'] = True
            meta.update(topics=topics,primary=u,checked=today.isoformat())
            hits.append(((day.isoformat(),t,'国能 e 招',u,'bid','央企公开招标'),meta))
        except Exception:
            errors += 1
    return hits,dict(source='项目追踪 · 国能 e 招',url=ENERGY,scanned=len(links),
                     count=len(hits),status='error' if errors else 'ok',failed=errors)

# 仅从系列会议自己的固定入口识别下一届，避免将同页新闻或往届日期当作新场次。
SERIES = {
    'ev_esie': ('储能国际峰会暨展览会','首都国际会展中心','ESIE 储能国际峰会暨展览会'),
    'ev_ctouch_film': ('薄膜与胶带展','深圳国际会展中心','深圳国际薄膜与胶带展'),
    'ev_ipb': ('粉体','上海世博展览馆','IPB 国际粉体、散料、流体加工展览会'),
    'ev_cibf': ('电池技术交流会','深圳国际会展中心','CIBF 国际电池技术交流会暨展览会'),
}
RANGE = re.compile(r'(20\d\d)年(\d{1,2})月(\d{1,2})日?(?:至|[-—~])(\d{1,2})日')
def discover(events, get, decode, today):
    logs = []
    for key,(name,venue,label) in SERIES.items():
        series = [e for e in events if e['id'].startswith(key+'_')]
        if not series:
            continue
        last = max(series,key=lambda e:e['start_date'])
        log = dict(source='会议 · '+label,url=last['url'],count=0,status='ok')
        logs.append(log)
        try:
            text = re.sub(r'\s+','',plain(decode(get(last['url'],timeout=10))))
            if name not in text or venue not in text:
                raise ValueError()
            matches = set()
            for m in RANGE.finditer(text):
                if venue not in text[max(0,m.start()-70):m.end()+70]:
                    continue
                y,mo,d,end = map(int,m.groups())
                start,finish = dt.date(y,mo,d),dt.date(y,mo,end)
                if 0 <= (start-today).days <= 550 and 0 <= (finish-start).days <= 9:
                    matches.add((start.isoformat(),finish.isoformat()))
            log['scanned'] = len(matches)
            if len(matches)!=1:
                log['status']='warn'
                continue
            begin,finish = matches.pop()
            if begin[:4] == last['start_date'][:4]:
                last['dateConflict'] = (begin,finish)!=(last['start_date'],last['end_date'])
                if not last['dateConflict']:
                    last['checked']=today.isoformat()
            elif begin > last['end_date']:
                events.append(dict(id=key+'_'+begin[:4],name=begin[:4]+' 年 '+label,
                    start_date=begin,end_date=finish,city=venue,topics=last['topics'],
                    kind=last['kind'],priority=last['priority'],focus='查看主办方议程及参展商名单，提前预约交流。',
                    url=last['url'],source='主办方公开日程',checked=today.isoformat()))
                log['count']=1
        except Exception:
            log['status']='error'
    for e in events:
        e['archived'] = e.get('end_date',e['start_date']) < today.isoformat()
    return logs
