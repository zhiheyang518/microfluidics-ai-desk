"""公开项目来源。只解析列表中的公开元数据，正文不镜像。"""
import datetime as dt
import alerts
import email.utils
import gzip
import html
import re
import urllib.parse as url
import xml.etree.ElementTree as ET

CN = dt.timezone(dt.timedelta(hours=8))
TOPIC = re.compile(r'微流控|器官芯片|液滴微流控|微液滴|微全流控|微通道反应|微反应|微球制备|微球材料|光电微球|超低阿尔法微球|球形硅微粉|单分散微球|导电微球|导电金球|各向异性导电膜|间隔物微球|聚苯乙烯微球|二氧化硅微球|微胶囊|相变微囊|碳捕集|多孔材料|气体吸附|比表面积|'
                   + alerts.MOF_RE + '|' + alerts.TOPICS['cap'], re.I)
BID = re.compile(r'采购意向|预采购|公开招标|竞争性磋商|竞争性谈判|招标|采购|磋商|询价|竞价|中标|中选|比选|成交|更正|终止|废标|流标|失败公告|遴选')
APPLICATION = re.compile(r'量产|产业化|投产|生产线|商业化|落地|中试|规模化|供应链|应用于|设备应用|签约|国产化|灭火|热管理|试生产|交付|获批上市|导入客户|国产替代|客户验证|商业供货')
SKIP = re.compile(r'市场规模|趋势报告|市场展望|论坛|展会预告|手帕|文创|活动预告|综述|招商加盟|培训班|报告会')
LISTS = [
    ('华东理工大学 · 采购意向', 'https://czzx.ecust.edu.cn/exposure1/index.chtml', 'bid', r'/exposure1/\d+\.chtml$'),
    ('华东理工大学 · 货物招标', 'https://czzx.ecust.edu.cn/pgoods/index.chtml', 'bid', r'/pgoods/\d+\.chtml$'),
    ('华东理工大学 · 货物结果', 'https://czzx.ecust.edu.cn/rgoods/index.chtml', 'bid', r'/rgoods/\d+\.chtml$'),
    ('华北电力大学 · 中标结果', 'https://zcc.ncepu.edu.cn/zbgg/index.htm', 'bid', r'/zbgg/[0-9a-f]+\.htm$'),
    ('华东理工大学 · 二级单位', 'https://czzx.ecust.edu.cn/ejdwcggg/index.chtml', 'bid', r'/ejdwcggg/\d+\.chtml$'),
    ('山东科技大学', 'https://zcc.sdust.edu.cn/zbxx.htm', 'bid', r'/info/1007/\d+\.htm$'),
    ('上海市病毒研究院', 'https://www.shsmu.edu.cn/shiv/xwdt/zytz.htm', 'bid', r'/shiv/info/1041/\d+\.htm$'),
    ('化工仪器网', 'https://www.chem17.com/offer_tender/t0/list.html', 'bid', r'/offer_tender/detail/\d+\.html$'),
    ('深圳先进院', 'https://siat.cas.cn/siatxww/kyjz/', 'industry', r'/kyjz/\d+/t\d+_\d+\.html$'),
]
NEWS = ['微流控','MOF材料','微胶囊 应用','二氧化硅微球','导电微球','微球 量产']
EXTRA_NEWS = [
    ('industry','各向异性导电膜 国产化'), ('industry','间隔物微球'),
    ('industry','金属有机框架 产业化'), ('industry','微反应器 产业化'),
    ('industry','全氟己酮 微胶囊'), ('industry','相变微胶囊 热管理'),
    ('industry','单分散二氧化硅 电子封装'), ('bid','灭火微囊 储能'),
    ('bid','全氟己酮 招标'), ('bid','储能 消防 招标'),
    ('bid','碳捕集 吸附 招标'), ('bid','微流控 采购意向'),
    ('industry','MOF 连续流 合成'), ('industry','储能 灭火微胶囊'),
    ('industry','球形硅微粉 低阿尔法'), ('patent','全氟己酮 微胶囊 专利'),
    ('funding','微流控 融资'), ('funding','单分散微球 融资'),
    ('funding','微胶囊 融资'), ('funding','微反应器 融资'),
    ('patent','微流控芯片 专利'), ('patent','导电微球 专利'),
    ('patent','二氧化硅微球 专利'), ('patent','微胶囊 专利'),
]
LABELS = {'bid':'采购招标', 'industry':'产业应用', 'funding':'融资', 'patent':'专利'}
FUNDING = re.compile(r'完成.{0,25}融资|获.{0,20}融资|入股|领投')
PATENT = re.compile(r'申请.{0,35}专利|获.{0,35}专利|取得.{0,35}专利|专利授权')
NEWS_BASE = 'https://news.google.com/rss/search?'
def clean(s):
    return ' '.join(html.unescape(re.sub('<[^>]*>', ' ', s)).split())

def active_date(iso, today, days=365):
    try:
        return 0 <= (today - dt.date.fromisoformat(iso)).days <= days
    except (TypeError,ValueError):
        return False

def unpack(raw):
    if raw.startswith(b'\x1f\x8b'):
        raw=gzip.decompress(raw)
    return raw.decode('utf-8-sig')

def listing(raw, source, today):
    name, home, kind, path_pattern = source
    count, hits = 0, []
    for li in re.findall(r'<(?:li|dd)\b[^>]*>(.*?)</(?:li|dd)>', unpack(raw), re.S|re.I):
        match = re.search(r'<a\b([^>]+)>(.*?)</a>',li,re.S|re.I)
        if not match:
            continue
        attrs=dict(re.findall(r'\b(href|title)=["\x27]([^"\x27]*)',match[1],re.I))
        link=url.urljoin(home,html.unescape(attrs.get('href','')))
        u=url.urlsplit(link)
        if u.scheme!='https' or u.netloc!=url.urlsplit(home).netloc or not re.search(path_pattern,u.path):
            continue
        if kind=='industry':
            title_match=re.search(r'<h4[^>]*>(.*?)</h4>',li,re.S|re.I)
            day=re.search(r'/t(\d{4})(\d{2})(\d{2})_',u.path)
            if not title_match or not day:
                continue
            title=clean(title_match[1])
            iso='-'.join(day.groups())
        else:
            title=clean(attrs.get('title') or match[2])
            day=re.search(r'(20\d{2})[-.年](\d\d)[-.月](\d\d)',clean(li))
            if not day:
                continue
            iso='-'.join(day.groups())
        count+=1
        if not active_date(iso,today) or not TOPIC.search(title):
            continue
        if '/exposure1/' in u.path:
            title='采购意向 · '+title
        if kind=='bid' and not BID.search(title):
            continue
        if kind=='industry' and not APPLICATION.search(title):
            continue
        hits.append((iso,title,name,link,kind,'发布方目录' if name!='化工仪器网' else '行业转载'))
    if not count:
        raise ValueError('未识别到有日期的公告列表')
    return count,hits

def news(raw,today,kind="industry"):
    root=ET.fromstring(unpack(raw))
    if root.find('channel') is None:
        raise ValueError('返回内容不是新闻订阅')
    rows=root.findall('./channel/item')
    hits=[]
    for row in rows:
        name=clean(row.findtext('source') or '新闻聚合')
        title=clean(row.findtext('title') or '').removesuffix(' - '+name)
        link=row.findtext('link') or ''
        if not link.startswith('https://news.google.com/') or not TOPIC.search(title):
            continue
        category = 'bid' if BID.search(title) else 'funding' if FUNDING.search(title) else 'patent' if PATENT.search(title) else 'industry' if APPLICATION.search(title) else None
        if SKIP.search(title) or category != kind:
            continue
        try:
            iso=email.utils.parsedate_to_datetime(row.findtext('pubDate')).astimezone(CN).date().isoformat()
        except (ValueError,TypeError,AttributeError,OverflowError):
            continue
        if active_date(iso,today):
            hits.append((iso,title,name,link,kind,'媒体线索'))
    return len(rows),sorted(hits,reverse=True)[:5]

def make_item(record,stable_id,now,extra=None):
    day,title,src,link,kind,origin=record
    meta={'kind':kind,'origin':origin,**(extra or {})}
    body=meta.pop('_body','')
    note=meta.pop('summary','') or ('按公告标题收录。预算、投标截止时间和后续变更请核对原发布页。'
                                  if kind=='bid' else '应用线索，点击原文核对实际产品、应用对象及量产阶段。')
    if origin=='媒体线索' and kind in ('funding','patent') and not extra:
        note = ('融资报道，轮次和资金用途请查公司披露。' if kind=='funding' else '专利报道，申请、公开与授权请查专利原文。')
    stamp=int(now.timestamp()*1000)
    return dict(id=stable_id(link),date=day,fetched_date=now.date().isoformat(),col=kind if kind in ('patent','funding') else 'company',
                title=title,sum=note,full_text=body,nature='线索',verify='warn',src=src,url=link,
                pdf_url='',code_url='',rel=origin,tags=['项目追踪',LABELS[kind]],
                star=False,read=False,done=False,notes='',paper={},source_type='project',
                ai={'title_zh':title,'card_summary':note,'abstract_zh':body or note,'model':'公开来源摘要'},
                project=meta,created=stamp,updated=stamp)

def collect(get,stable_id,excluded,previous=()):
    now=dt.datetime.now(CN)
    today=now.date()
    items,logs=[],[]
    seen=set()
    def collect_one(name,link,parser):
        log={'source':'项目追踪 · '+name,'url':link,'status':'ok','count':0}
        try:
            scanned,rows=parser(get(link,timeout=14))
            log['scanned']=scanned
            for record in rows:
                key=re.sub(r'\W+','',record[1]).lower()
                if key in seen or excluded.search(' '.join(record[1:3])):
                    continue
                if record[4] == 'bid' and alerts.is_bid_noise(record[1]):
                    continue
                seen.add(key)
                items.append(make_item(record,stable_id,now))
                log['count']+=1
        except Exception as exc:
            log['status']='error'
            log['error']='请求失败，稍后再试' if isinstance(exc,OSError) else '列表格式或日期异常'
            if getattr(exc,'code',None):
                log['error']='高校地域限制（483，国内网络可同步）' if exc.code==483 else ('请求未成功（%s）'%exc.code)
        logs.append(log)
    hits, log = alerts.energy(get, unpack, today, excluded, previous)
    logs.append(log)
    for record, meta in hits:
        items.append(make_item(record, stable_id, now, meta))
        seen.add(re.sub(r'\W+', '', record[1]).lower())
    ccgp_hits, ccgp_log = alerts.ccgp(get, unpack, today, excluded, previous)
    logs.append(ccgp_log)
    for record, meta in ccgp_hits:
        key = re.sub(r'\W+', '', record[1]).lower()
        if key not in seen:
            items.append(make_item(record, stable_id, now, meta))
            seen.add(key)
    zcy_hits, zcy_log = alerts.zcy_intentions(today, excluded, previous)
    logs.append(zcy_log)
    for record, meta in zcy_hits:
        key = re.sub(r'\W+', '', record[1]).lower()
        if key not in seen:
            items.append(make_item(record, stable_id, now, meta))
            seen.add(key)
    for source in LISTS:
        collect_one(source[0],source[1],lambda raw:listing(raw,source,today))
    for kind,q in [('industry',term) for term in NEWS]+EXTRA_NEWS:
        link=NEWS_BASE+url.urlencode({'q':q,'hl':'zh-CN','gl':'CN','ceid':'CN:zh-Hans'})
        collect_one(LABELS[kind]+' · '+q,link,lambda raw:news(raw,today,kind))
    return items,logs
