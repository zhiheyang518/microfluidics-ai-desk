"""公开招采与会议日程。所有招采日期按北京时间解释。"""
import datetime as dt
import html
import re
import time
import urllib.parse
from urllib.parse import urljoin

DATE = re.compile(r'(20\d\d)\s*[-年/.]\s*(\d{1,2})\s*[-月/.]\s*(\d{1,2})\s*日?(?:\s*(上午|下午)?\s*(\d{1,2})\s*[:：点时]\s*(\d{1,2})\s*分?(?:\s*\d{1,2}\s*秒)?)?')
BID = re.compile(r'(?:提交投标文件|投标文件(?:提交|递交)?|响应文件(?:提交|递交)?|递交响应文件|提交响应文件|投标|报价|响应|递交)(?:的)?\s*截止(?:时间|日期)?')
BID_CLAUSE = re.compile(r'并于\s*' + DATE.pattern + r'\s*(?:[（(]北京时间[）)])?\s*前\s*(?:提交|递交)(?:投标|响应)文件')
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
    if 'deadline' not in result:
        mc = BID_CLAUSE.search(text)
        if mc and stamp(mc):
            result['deadline'] = stamp(mc)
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


CCGP_SEARCH = 'http://search.ccgp.gov.cn/bxsearch'
CCGP_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9',
}
CCGP_KEYWORDS = [
    ('微流控', 2, ['equip'], r'微流控|微液滴|器官芯片|数字\s*PCR'),
    ('全氟己酮', 1, ['cap'], r'全氟己酮|FK-5-1-12|灭火微[胶囊]|储能.{0,18}(?:消防|灭火)'),
    ('金属有机框架', 1, ['mof'], r'金属有机[骨框]架|\bMOFs?\b|UiO-66|ZIF-8'),
    ('纳米粒度仪', 1, ['silica', 'beads'], r'纳米粒度|微球|二氧化硅|Zeta'),
]

def _ccgp_get(get, decode, url, timeout=18):
    try:
        raw = get(url, timeout=timeout, headers=CCGP_HEADERS)
    except TypeError:
        raw = get(url, timeout=timeout)
    if isinstance(raw, str):
        return raw
    try:
        return decode(raw)
    except UnicodeDecodeError:
        return raw.decode('gb18030', errors='replace')

def ccgp(get, decode, today, excluded, previous=()):
    """按关键词检索中国政府采购网近 16 天公开招标/磋商/谈判及近期结果，自动解析领标与投标截止时间。"""
    start_s = (today - dt.timedelta(days=16)).strftime('%Y:%m:%d')
    end_s = today.strftime('%Y:%m:%d')
    candidates = {}
    scanned = 0
    errors = 0
    req_idx = 0
    for kw, max_pg, def_topics, must_pat in CCGP_KEYWORDS:
        for pg in range(1, max_pg + 1):
            if req_idx > 0:
                time.sleep(4.5)
            req_idx += 1
            q_url = (
                f"{CCGP_SEARCH}?searchtype=2&page_index={pg}&bidSort=0&buyerName=&projectId="
                f"&pinMu=0&bidType=0&dbselect=bidx&kw={urllib.parse.quote(kw)}"
                f"&start_time={urllib.parse.quote(start_s)}&end_time={urllib.parse.quote(end_s)}&timeType=2"
            )
            try:
                html_s = _ccgp_get(get, decode, q_url, timeout=18)
                blocks = re.findall(
                    r'<li>\s*<a[^>]+href=["\x27](https?://[^"\x27]*ccgp\.gov\.cn/cggg/[^"\x27]+)["\x27][^>]*>(.*?)</a>(.*?)</li>',
                    html_s,
                    re.S | re.I,
                )
                scanned += len(blocks)
                for lk, tt, rest in blocks[:12]:
                    title = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', plain(tt))
                    snippet = plain(rest)
                    if excluded.search(title + ' ' + snippet):
                        continue
                    if not re.search(must_pat, title + ' ' + snippet, re.I):
                        continue
                    is_res = bool(re.search(r'/zbgg/|/cjgg/|/fbgg/|/htgg/|中标|成交|结果|废标|终止', lk + ' ' + title))
                    candidates.setdefault(lk, (title, def_topics, is_res))
            except Exception:
                errors += 1

    # 优先处理在招/磋商/谈判公告，其次处理最新中标结果
    ordered = sorted(candidates.items(), key=lambda kv: kv[1][2])[:10]
    hits = []
    for i, (lk, (title, def_topics, is_res)) in enumerate(ordered):
        if i > 0:
            time.sleep(1.8)
        m_day = re.search(r'/t(20\d\d)(\d\d)(\d\d)_', lk)
        day_iso = f"{m_day[1]}-{m_day[2]}-{m_day[3]}" if m_day else today.isoformat()
        try:
            text = plain(_ccgp_get(get, decode, lk, timeout=18))
            if excluded.search(text) or len(text) < 120:
                continue
            meta = bid_dates(text) if not is_res else {}
            m_num = re.search(r'项目编号[：:\s]+([A-Za-z0-9\[\]（）()\-_]{5,42})', text)
            m_buy = re.search(r'(?:采购人(?:信息)?|采购单位)(?:[：:\s]*名称)?[：:\s]+([^\s；;，,。]{3,32})', text)
            m_amt = re.search(r'(?:预算金额|中标（成交）金额|中标金额|成交金额)[：:\s]*([0-9,.]+\s*(?:万元|元))', text)
            m_sup = re.search(r'供应商名称[：:\s]+([^\s；;，,。]{3,36})', text) if is_res else None
            if m_num:
                meta['number'] = m_num[1].strip()
            if m_buy:
                meta['buyer'] = m_buy[1].strip()
            if m_amt:
                prefix = '中标 ' if is_res else '预算 '
                meta['amount'] = prefix + m_amt[1].strip()
            if m_sup:
                meta['supplier'] = m_sup[1].strip()
            topics = list(def_topics)
            for tk, pat in TOPICS.items():
                if tk not in topics and re.search(pat, title + ' ' + text[:3500], re.I):
                    topics.append(tk)
            meta.update(topics=topics, primary=lk, checked=today.isoformat())
            # 构造简明摘要用于卡片直接展示
            summary_parts = []
            if meta.get('buyer'):
                summary_parts.append('采购单位：' + meta['buyer'])
            if meta.get('amount'):
                summary_parts.append(meta['amount'])
            if meta.get('fileEnd'):
                summary_parts.append('领标截止：' + meta['fileEnd'])
            if meta.get('deadline'):
                summary_parts.append('投标/响应截止：' + meta['deadline'])
            if meta.get('supplier'):
                summary_parts.append('成交供应商：' + meta['supplier'])
            if summary_parts:
                meta['summary'] = ' ｜ '.join(summary_parts) + '。'
            meta['_body'] = text[:4800]
            hits.append(((day_iso, title, '中国政府采购网', lk, 'bid', '中国政府采购网'), meta))
        except Exception:
            errors += 1

    status = 'ok' if (hits or errors == 0) else 'error'
    return hits, dict(source='项目追踪 · 中国政府采购网检索', url='https://www.ccgp.gov.cn/', scanned=scanned, count=len(hits), status=status, failed=errors)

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
