"""公开招采、采购意向与会议日程。所有招采日期按北京时间解释。"""
import datetime as dt
import gzip
import html
import json
import re
import ssl
import time
import urllib.parse
import urllib.request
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

BASE = 'https://www.chnenergybidding.com.cn/bidweb/001/'
ENERGY_CHANNELS = ('001001', '001002', '001003')
ENERGY = BASE + '001002/moreinfo.html'
MOF_RE = r'金属有机[骨框]架|UiO-66|ZIF-8|MIL-53|MIL-101|HKUST-1|(?<![a-z0-9./_-])MOFs?(?![a-z0-9]|\.gov)'
CAP_AGENT = r'全氟己酮|FK-5-1-12|灭火微胶?囊|灭火贴片'
CAP_SCENE = r'储能(?!学校)|锂电|电池包|配电柜'
CAP_FIRE = r'消防|灭火|火灾防控|热失控'
CAP_RE = rf'{CAP_AGENT}|(?:{CAP_SCENE}).{{0,40}}(?:{CAP_FIRE})|(?:{CAP_FIRE}).{{0,40}}(?:{CAP_SCENE})'
GAS_FIRE = re.compile(r'气体(?:自动)?灭火|自动灭火装置|七氟丙烷')
GAS_WORK = re.compile(
    r'(?:气瓶|钢瓶|瓶组|灭火剂).{0,14}(?:检测|检验|充装|充填|年检)|(?:检测|充装).{0,10}(?:气瓶|钢瓶)'
    r'|气体(?:自动)?灭火.{0,30}(?:施工工程|改造工程|管网施工|检测更新)|七氟丙烷.{0,16}(?:检测|检验|充装)'
)
TOPICS = {
    'cap': CAP_RE,
    'mof': MOF_RE + r'|碳捕集|CCUS|二氧化碳捕集|多孔.{0,10}(?:材料|吸附|矿物|框架)|气体吸附|比表面积|微孔分析|吸附分析仪|分子筛',
    'ps': r'聚苯乙烯微球|导电微球|导电金球|各向异性导电膜',
    'silica': r'球形硅微粉|二氧化硅微球|硅胶微球|纳米粒度',
    'beads': r'单分散微球|微球制备|微球制造|色谱填料|纳米粒度',
}

CORE_TITLE_KEEP = re.compile(
    r'微流控|微液滴|器官芯片|微通道|微反应|金属有机[骨框]架|UiO-66|ZIF-8|' + CAP_AGENT +
    r'|球形硅微粉|二氧化硅微球|聚苯乙烯微球|导电微球|单分散微球|纳米粒度|比表面积|气体吸附|吸附分析|碳捕集|CCUS|多孔.{0,8}材料',
    re.I,
)
NOISE_BID_RE = re.compile(
    r'(?:医院|卫生院|妇幼保健|疾控中心|血站|卫生健康|中医院|公共卫生医学中心).{0,28}(?:重症医学科|手术室|检验科|临床检验|放射科|病理科|康复|急诊|超声|医疗设备|诊疗设备|病床|监护仪|耗材|药品|体检)'
    r'|环卫车辆|垃圾清运|森林防灭火|园林绿化|档案馆|物业服务|食堂|校服|储能学校|采摘园|日光温室|特种防护服|消防系列工作服|实训平台|虚实结合|仿真实训|救援支队|消防车|消防服装|路径及项目谋划|政策研究'
)


def is_bid_noise(title, snippet=''):
    """过滤医院通用临床医疗设备、环卫/森林防灭火/实训教学等非工业研发噪声公告。"""
    t = title or ''
    evidence = t + ' ' + (snippet or '')[:4000]
    if GAS_FIRE.search(t) or (not CORE_TITLE_KEEP.search(t) and GAS_FIRE.search(evidence)):
        if GAS_WORK.search(evidence) or not re.search(CAP_RE, evidence, re.I):
            return True
    if CORE_TITLE_KEEP.search(t):
        return False
    return bool(NOISE_BID_RE.search(t + ' ' + (snippet or '')[:240]))


def bid_topics(defaults, title, text):
    # “储能”检索会返回通用测试设备，旧标签也可能来自宽词。消防方向只认本次公告证据。
    topics = [topic for topic in defaults if topic != 'cap']
    evidence = title + ' ' + text
    for topic, pattern in TOPICS.items():
        if topic not in topics and re.search(pattern, evidence, re.I):
            topics.append(topic)
    return topics


def is_bid_result(title, url=''):
    return bool(re.search(r'中标|中选|成交|结果(?:更正)?(?:公告|公示)|合同公告|终止|流标|废标|撤销|失败公告|取消', title or '')
                or re.search(r'/(?:zbgg|cjgg|fbgg|htgg)/', url or ''))


def is_bid_change(title, url=''):
    return bool(re.search(r'更正|延期|变更|澄清|补充公告|暂停', title or '') or '/gzgg/' in (url or ''))


def decode_page(raw, decode):
    if isinstance(raw, str):
        return raw
    if raw.startswith(b'\x1f\x8b'):
        raw = gzip.decompress(raw)
    try:
        return decode(raw)
    except UnicodeDecodeError:
        return raw.decode('gb18030', errors='replace')


def plain(raw):
    s = re.sub(r'<(script|style)\b.*?</\1>', ' ', raw, flags=re.S|re.I)
    return ' '.join(html.unescape(re.sub(r'<[^>]*>', ' ', s)).split())

def energy_links(page, ch='001002'):
    links = {}
    pat = r'<a\b[^>]*href=["\x27](/bidweb/001/' + re.escape(ch) + r'/\d+/\d{8}/[\w-]+\.html)["\x27][^>]*>(.*?)</a>'
    for path, body in re.findall(pat, page, re.S|re.I):
        title = plain(body)
        if len(title) >= 8 and re.search(r'招标|采购|预审|询价|竞价', title):
            links[urljoin('https://www.chnenergybidding.com.cn', path)] = title
    return links

def energy(get, decode, today, excluded, previous=()):
    links, hits, errors = {}, [], 0
    for ch in ENERGY_CHANNELS:
        ch_base = BASE + ch + '/'
        pages = [ch_base + 'moreinfo.html'] + [ch_base + str(i) + '.html' for i in range(2, 6 if ch == '001002' else 4)]
        ch_got = 0
        for u in pages:
            try:
                page = energy_links(decode_page(get(u, timeout=10), decode), ch)
                if not page:
                    if ch_got == 0 and ch == '001002':
                        raise ValueError()
                    break
                links.update(page)
                ch_got += len(page)
            except Exception:
                errors += 1
                if ch_got == 0:
                    break
    broad_re = r'储能电站|电化学储能|储能系统|碳捕集|CCUS|全氟己酮|吸附|分子筛'
    candidates = [(u, t) for u, t in links.items()
                  if not is_bid_noise(t) and (any(re.search(p, t, re.I) for p in TOPICS.values()) or re.search(broad_re, t, re.I))]
    candidates.sort(key=lambda x: not any(re.search(p, x[1], re.I) for p in TOPICS.values()))
    # 列表翻页后仍需复查近期项目，避免领标期限内失去跟踪。
    watch = {it['url']: it['title'] for it in previous
             if re.fullmatch(re.escape(BASE) + r'00100[123]/\d+/\d{8}/[\w-]+\.html', it.get('url') or '')
             and (it.get('project') or {}).get('checked')
             and ((it['project'].get('deadline') or '9999')[:10] >= today.isoformat())}
    for u, t in dict(candidates[:12] + list(watch.items())[:12]).items():
        try:
            day = dt.datetime.strptime(u.split('/')[-2], '%Y%m%d').date()
        except ValueError:
            continue
        if not 0 <= (today - day).days <= 35 or excluded.search(t) or is_bid_noise(t):
            continue
        try:
            text = plain(decode_page(get(u, timeout=10), decode))
            if excluded.search(text):
                continue
            if '招标范围' not in text and '采购范围' not in text:
                errors += 1
                continue
            anchor = '招标范围' if '招标范围' in text else '采购范围'
            scope = re.split(r'投标人资格|资格要求|业绩要求', text.split(anchor, 1)[1])[0][:4000]
            topics = [k for k, p in TOPICS.items() if re.search(p, t + ' ' + scope, re.I)]
            if not topics or is_bid_noise(t, scope):
                continue
            meta = bid_dates(text)
            start = re.search(r'购买时间[：:\s]*(20\d\d-\d\d-\d\d \d\d:\d\d)', text)
            if start:
                meta['fileStart'] = start[1]
            if meta.get('deadline', '9999')[:10] < today.isoformat():
                continue
            num = re.search(r'(?:招标|采购)编号[：:为\s]+([A-Za-z0-9_-]{6,})', text)
            if num:
                meta['number'] = num[1]
            if re.search(r'变更公告\s*(?!\s*暂无)[^\s]|终止公告\s*[\d【]', text[:340]):
                meta['inlineChange'] = meta['reviewChange'] = True
            is_pre = '/001001/' in u or '资格预审' in t
            origin = '央企资格预审/预告' if is_pre else '央企公开招标'
            meta.update(topics=topics, primary=u, checked=today.isoformat())
            hits.append(((day.isoformat(), t, '国能 e 招', u, 'bid', origin), meta))
        except Exception:
            errors += 1
    log = dict(source='项目追踪 · 国能 e 招', url=ENERGY, scanned=len(links),
               count=len(hits), status='ok', failed=errors)
    if errors:
        log['status'] = 'warn' if links else 'error'
        log['error'] = f'{errors} 次列表或详情获取失败，已保留有效结果' if links else '未能获取有效公告列表'
    return hits, log


def plan_month(text):
    m = re.search(r'预计采购时间(?:[（(]填写到月[)）])?[：:\s]*(20\d\d)\s*[年/.-]\s*(\d{1,2})(?!\d)', text)
    return f'{m[1]}-{int(m[2]):02d}' if m and 1 <= int(m[2]) <= 12 else ''


# 同一次匹配限定表头单位、金额和行内单位，避免从其他采购行借用单位。
AMOUNT_RE = re.compile(
    r'(?P<label>预算总?金额|总预算金额|最高(?:投标)?限价|报价总额不得超过|总?(?:中标(?:[（(]成交[）)])?|成交)总?金额)'
    r'(?:\s*[（(]如有[）)])?[：:\s为]*'
    r'(?:[（(]?\s*(?:人民币\s*)?(?P<head>万元|元)\s*[）)]?)?'
    r'[：:\s｜|]*(?P<currency>[（(]?人民币[）)]?|[￥¥])?[：:\s￥¥]*'
    r'(?P<value>\d+(?:[,，]\d{3})*(?:\.\d+)?)(?![\d.]|[,，]\d)'
    r'(?:\s*[（(]?\s*(?P<tail>万\s*元|万人民币|元)\s*[）)]?)?'
)


def bid_amount(text, is_result=False):
    """优先取结果总额或正文预算，避免误用代理费阶梯、分项金额和更正前的预算。"""
    choices = []
    body_start = text.find('一、项目基本情况')
    for m in AMOUNT_RE.finditer(text):
        label = m['label']
        award = '中标' in label or '成交' in label
        if award != is_result:
            continue
        if re.match(r'\s*(?:[（(]含[)）])?\s*(?:以下|以上|以内|部分|[%％]|[-~～至]\s*\d)', text[m.end():]):
            continue
        unit = '万元' if (m['tail'] or '').startswith('万') else m['tail']
        if unit and m['head'] and unit != m['head']:
            continue
        unit = unit or m['head'] or ('元' if m['currency'] else '')
        if not unit:
            continue
        if award:
            prefix, rank = '中标', 0 if '总' in label else 1
        elif '预算' in label:
            prefix = '预算'
            rank = 0 if '总' in label else (1 if m.start() >= body_start else 2)
        else:
            prefix, rank = '最高限价', 3
        choices.append((rank, f"{prefix} {m['value']} {unit}"))
    return min(choices, key=lambda pair: pair[0])[1] if choices else ''


def bid_number(text):
    m = re.search(r'(?:项目(?:代理)?|招标)编号[：:\s]+'
                  r'([A-Za-z0-9\[\]/_-]{5,}(?:[（(](?:第\d+次|[A-Za-z0-9/_-]+)[）)])?|[\u4e00-\u9fff]{1,8}第\d+号)', text)
    return m[1] if m else ''


def bid_supplier(text):
    # 先取明示字段，再识别已知的中标表表头，不能将下一列“供应商地址”当成公司名。
    names = re.findall(r'供应商名称\s*[：:]\s*(?!(?:中标|成交)?供应商地址)([^\s；;，,。]{3,64})', text)
    if not names:
        names = re.findall(
            r'供应商名称\s+供应商地址\s+(?:统一社会信用代码\s+企业办公电话\s+)?'
            r'中标(?:（成交）)?金额(?:\(万元\))?\s+(?:(?:评审总?得分|评审报价)\s+)?(?:\d+\s+)?'
            r'([^\s；;，,。]{2,60}公司)(?=\s)', text)
    return '、'.join(dict.fromkeys(names))


def bid_summary(meta):
    fields = [('buyer', '采购单位：'), ('amount', ''), ('fileEnd', '领标截止：'),
              ('deadline', '投标/响应截止：'), ('supplier', '成交供应商：')]
    parts = [label + meta[key] for key, label in fields if meta.get(key)]
    return ' ｜ '.join(parts) + '。' if parts else ''


CCGP_SEARCH = 'http://search.ccgp.gov.cn/bxsearch'
CCGP_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9',
}
# (keyword, searchtype: 1=标题 2=全文, max_pg, default_topics, must_pat)
# 按应用调研两级优先级排序：灭火微胶囊/储能消防 & MOF/多孔吸附/碳捕集优先，兼顾微流控与微球
CCGP_KEYWORDS = [
    ('全氟己酮', 2, 1, ['cap'], CAP_RE),
    ('气体灭火', 1, 1, ['cap'], CAP_RE),
    ('储能', 1, 1, ['cap'], r'(?:储能|电化学储能|锂电池).{0,22}(?:消防|灭火|安全|模块|测试|电站|热失控|电池)'),
    ('金属有机框架', 2, 1, ['mof'], MOF_RE),
    ('多孔', 1, 1, ['mof'], r'多孔.{0,12}(?:材料|吸附|矿物|框架|碳|分离|制备)'),
    ('吸附', 1, 1, ['mof'], r'气体吸附|吸附分析|吸附材料|吸附仪|比表面积|碳捕集|微孔'),
    ('比表面积', 2, 1, ['mof'], r'比表面积|孔隙度|微孔分析|气体吸附|\bBET\b|' + MOF_RE),
    ('碳捕集', 2, 1, ['mof'], r'碳捕集|CCUS|二氧化碳捕集|吸附.{0,10}二氧化碳'),
    ('微流控', 1, 1, ['equip'], r'微流控|微液滴|器官芯片|微通道|微反应'),
    ('微球', 1, 1, ['beads', 'silica', 'ps'], r'微球|单分散|微胶囊|球形硅|导电粒子|色谱填料'),
    ('纳米粒度仪', 1, 1, ['silica', 'beads'], r'纳米粒度|微球|二氧化硅|Zeta|粒径'),
]

class _SourceRun:
    """区分有效空列表和无效响应。列表与详情共用本轮的连续失败次数。"""
    def __init__(self, source, url):
        self.source = source
        self.url = url
        self.scanned = self.failed = self.streak = 0

    def success(self, rows=0):
        self.scanned += rows
        self.streak = 0

    def failure(self):
        self.failed += 1
        self.streak += 1
        return self.streak >= 2

    def finish(self, hits):
        log = dict(source=self.source, url=self.url, scanned=self.scanned,
                   count=len(hits), failed=self.failed, status='ok')
        if self.failed:
            log['status'] = 'warn'
            log['error'] = ('连续 2 次无有效响应，本轮已熔断（可能为海外IP限制、限流或网络异常）'
                            if self.streak >= 2 else '部分检索或详情未能获取，稍后可重试')
        return hits, log


def _search_candidate(title, snippet, must_pat):
    # 无场景的气体灭火标题仅作为待核候选，入库前必须用详情确认场景。
    if must_pat == CAP_RE and GAS_FIRE.search(title):
        return not GAS_WORK.search(title + ' ' + snippet)
    return not is_bid_noise(title, snippet) and re.search(must_pat, title + ' ' + snippet, re.I)


CCGP_LINK = re.compile(r'https?://(?:[a-z0-9-]+\.)*ccgp\.gov\.cn/cggg/[\w./-]+', re.I)


def _ccgp_watch(previous, today, excluded):
    watch = {}
    for it in sorted(previous, key=lambda x: (x.get('project') or {}).get('checked') or ''):
        p = it.get('project') or {}
        title, link = it.get('title') or '', it.get('url') or ''
        if (p.get('kind', 'bid') != 'bid' or p.get('closedByNotice') or not title or not CCGP_LINK.fullmatch(link)
                or is_bid_result(title, link) or is_bid_change(title, link)
                or '采购意向' in title or excluded.search(title)):
            continue
        try:
            if dt.date.fromisoformat(p.get('deadline', '')[:10]) < today:
                continue
        except (TypeError, ValueError):
            continue
        watch[link] = (title, p.get('topics') or [], False, it.get('date') or today.isoformat())
        if len(watch) >= 6:
            break
    return watch


def _ccgp_get(get, decode, url, timeout=18):
    try:
        raw = get(url, timeout=timeout, headers=CCGP_HEADERS)
    except TypeError as exc:
        if 'headers' not in str(exc):
            raise
        raw = get(url, timeout=timeout)
    return decode_page(raw, decode)


def ccgp(get, decode, today, excluded, previous=(), sleep_fn=time.sleep):
    """按关键词检索中国政府采购网近 25 天公开招标/磋商/谈判及近期结果，过滤临床医疗噪声，自动解析领标与投标截止时间。"""
    start_s = (today - dt.timedelta(days=25)).strftime('%Y:%m:%d')
    end_s = today.strftime('%Y:%m:%d')
    candidates = {}
    hits = []
    run = _SourceRun('项目追踪 · 中国政府采购网检索', 'https://www.ccgp.gov.cn/')
    req_idx = 0
    for kw, stype, max_pg, def_topics, must_pat in CCGP_KEYWORDS:
        taken = 0
        for pg in range(1, max_pg + 1):
            if req_idx > 0:
                sleep_fn(2.6)
            req_idx += 1
            q_url = (
                f"{CCGP_SEARCH}?searchtype={stype}&page_index={pg}&bidSort=0&buyerName=&projectId="
                f"&pinMu=0&bidType=0&dbselect=bidx&kw={urllib.parse.quote(kw)}"
                f"&start_time={urllib.parse.quote(start_s)}&end_time={urllib.parse.quote(end_s)}&timeType=2"
            )
            try:
                html_s = _ccgp_get(get, decode, q_url, timeout=18)
                blocks = re.findall(
                    r'<li\b[^>]*>\s*<a[^>]+href=["\x27]([^"\x27]+)["\x27][^>]*>(.*?)</a>(.*?)</li>',
                    html_s,
                    re.S | re.I,
                )
                blocks = [b for b in blocks if CCGP_LINK.fullmatch(b[0])]
                if not blocks and '共找到' not in html_s and 'vT-srch-result-list' not in html_s:
                    raise ValueError('未识别到检索结果')
                run.success(len(blocks))
                # 优先挑选非结果类（在招/磋商/更正）条目，避免单关键词吃光配额
                parsed = []
                for lk, tt, rest in blocks[:15]:
                    title = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', plain(tt))
                    snippet = plain(rest)
                    if excluded.search(title + ' ' + snippet) or not _search_candidate(title, snippet, must_pat):
                        continue
                    is_res = is_bid_result(title, lk)
                    parsed.append((is_res, lk, title))
                parsed.sort(key=lambda x: x[0])
                for is_res, lk, title in parsed:
                    if taken >= 4:
                        break
                    if lk not in candidates:
                        candidates[lk] = (title, def_topics, is_res, None)
                        taken += 1
            except Exception:
                if run.failure():
                    return run.finish(hits)

    # 未截标旧公告单独保留复查配额，同一链接只取一次。
    ordered = _ccgp_watch(previous, today, excluded)
    for link, candidate in sorted(candidates.items(), key=lambda kv: kv[1][2])[:18]:
        ordered.setdefault(link, candidate)
    for i, (lk, (title, def_topics, is_res, original_day)) in enumerate(ordered.items()):
        if i > 0:
            sleep_fn(1.5)
        m_day = re.search(r'/t(20\d\d)(\d\d)(\d\d)_', lk)
        day_iso = f"{m_day[1]}-{m_day[2]}-{m_day[3]}" if m_day else original_day or today.isoformat()
        try:
            text = plain(_ccgp_get(get, decode, lk, timeout=18))
            if not re.search(r'项目编号|采购单位|投标|采购公告|采购人|预算金额|最高限价|中标|成交|响应文件|截止时间', text):
                raise ValueError('未识别到公告详情')
            meta = bid_dates(text) if not is_res else {}
            if original_day and not meta.get('deadline'):
                # 复查遇到残缺页时沿用旧记录，不得刷新核验日期或抹去原截止时间。
                raise ValueError('复查未取得截止时间')
            run.success()
            if excluded.search(text) or is_bid_noise(title, text):
                continue
            m_buy = re.search(r'(?:采购人(?:信息)?|采购单位)(?:[：:\s]*名称)?[：:\s]+([^\s；;，,。]{3,32})', text)
            fields = dict(number=bid_number(text), amount=bid_amount(text, is_res),
                          buyer=m_buy[1] if m_buy else '', supplier=bid_supplier(text) if is_res else '')
            meta.update({k: v for k, v in fields.items() if v})
            topics = bid_topics(def_topics, title, text[:3500])
            meta.update(topics=topics, primary=lk, checked=today.isoformat())
            meta['summary'] = bid_summary(meta)
            meta['_body'] = text[:4800]
            hits.append(((day_iso, title, '中国政府采购网', lk, 'bid', '中国政府采购网'), meta))
        except Exception:
            if run.failure():
                break
    return run.finish(hits)


ZCY_BASE = 'https://zfcg.czt.zj.gov.cn'
ZCY_KEYWORDS = [
    ('全氟己酮', ['cap'], CAP_RE),
    ('气体灭火', ['cap'], CAP_RE),
    ('储能', ['cap'], r'(?:储能|电化学储能|锂电池).{0,22}(?:消防|灭火|安全|测试|电站|热失控|模块)'),
    ('金属有机框架', ['mof'], MOF_RE),
    ('吸附', ['mof'], r'气体吸附|吸附分析|吸附材料|吸附仪|比表面积|碳捕集|微孔'),
    ('比表面积', ['mof'], r'比表面积|孔隙度|微孔分析|气体吸附|\bBET\b'),
    ('微流控', ['equip'], r'微流控|微液滴|器官芯片|微通道|微反应'),
    ('微球', ['beads', 'silica', 'ps'], r'微球|单分散|微胶囊|球形硅|导电粒子|色谱填料'),
]


def _zcy_http(url, payload=None, timeout=12):
    headers = {
        'User-Agent': CCGP_HEADERS['User-Agent'],
        'Accept': 'application/json, text/plain, */*',
        'Accept-Language': 'zh-CN,zh;q=0.9',
    }
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json;charset=UTF-8'
    req = urllib.request.Request(url, data=data, headers=headers)
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return json.loads(resp.read().decode('utf-8', errors='replace'))


def zcy_intentions(today, excluded, previous=(), http_fn=None, sleep_fn=time.sleep):
    """检索浙江政府采购网公开 API 近 75 天采购意向公示（提前 1–4 周备标），提取预计采购时间与预算。"""
    call = http_fn or _zcy_http
    cn_tz = dt.timezone(dt.timedelta(hours=8))
    cur_ym = today.strftime('%Y-%m')
    candidates = {}
    hits = []
    run = _SourceRun('项目追踪 · 政采云采购意向公示', ZCY_BASE)
    for idx, (kw, def_topics, must_pat) in enumerate(ZCY_KEYWORDS):
        if idx:
            sleep_fn(1.3)
        try:
            res = call(
                ZCY_BASE + '/portal/category',
                {'pageNo': 1, 'pageSize': 8, 'keyword': kw, 'categoryCode': '110-600268', 'isGov': True},
                12,
            )
            rows = res['result']['data']['data']
            if not isinstance(rows, list):
                raise ValueError('未识别到意向列表')
            run.success(len(rows))
            for row in rows:
                if not isinstance(row, dict):
                    continue
                aid = str(row.get('articleId') or '').strip()
                title = plain(str(row.get('title') or ''))
                if not aid or not title or excluded.search(title) or not _search_candidate(title, '', must_pat):
                    continue
                ts = row.get('publishDate')
                if not isinstance(ts, (int, float)):
                    continue
                try:
                    day = dt.datetime.fromtimestamp(ts / 1000.0, cn_tz).date()
                except (ValueError, OverflowError, OSError):
                    continue
                if not 0 <= (today - day).days <= 75:
                    continue
                if '采购意向' not in title:
                    title = '采购意向 · ' + title
                candidates.setdefault(aid, (day.isoformat(), title, def_topics))
        except Exception:
            if run.failure():
                return run.finish(hits)

    for i, (aid, (day_iso, title, def_topics)) in enumerate(list(candidates.items())[:10]):
        if i:
            sleep_fn(1.1)
        try:
            det = call(ZCY_BASE + '/portal/detail?articleId=' + urllib.parse.quote(aid), None, 12)
            dd = (det.get('result') or {}).get('data') or {}
            text = plain(dd.get('content') or '')
            if not re.search(r'采购单位|采购需求|预算金额|预计采购时间|采购意向', text):
                raise ValueError('未识别到采购意向详情')
            run.success()
            if excluded.search(text) or is_bid_noise(title, text):
                continue
            # 解析预计采购时间（如 2027年01月 / 2026年12月），已过期的往月意向不再当作待公告预警
            plan_ym = plan_month(text)
            if plan_ym and plan_ym < cur_ym:
                continue
            if not plan_ym and (today - dt.date.fromisoformat(day_iso)).days > 35:
                continue
            buyer = (dd.get('author') or '').strip()
            if not buyer:
                m_b = re.search(r'采购单位[：:\s]+([^\s；;，,。]{3,32})', text)
                buyer = m_b[1].strip() if m_b else ''
            amount = bid_amount(text)
            topics = bid_topics(def_topics, title, text[:2500])
            web_url = f"{ZCY_BASE}/site/detail?parentId=600007&articleId={urllib.parse.quote(aid)}"
            meta = dict(topics=topics, primary=web_url, checked=today.isoformat())
            if buyer:
                meta['buyer'] = buyer
            if amount:
                meta['amount'] = amount
            if plan_ym:
                meta['planMonth'] = plan_ym
                meta['credit'] = f"预计采购时间 {plan_ym}（提前备标意向）"
            parts = []
            if buyer:
                parts.append('采购单位：' + buyer)
            if amount:
                parts.append(amount)
            if plan_ym:
                parts.append('预计采购时间：' + plan_ym)
            if parts:
                meta['summary'] = ' ｜ '.join(parts) + '（采购意向公示，通常提前 1–4 周发布）。'
            meta['_body'] = text[:4500]
            hits.append(((day_iso, title, '浙江政采云 · 采购意向', web_url, 'bid', '政府采购意向公示'), meta))
        except Exception:
            if run.failure():
                break
    return run.finish(hits)


# 仅从系列会议自己的固定入口识别下一届，避免将同页新闻或往届日期当作新场次。
SERIES = {
    'ev_esie': ('储能国际峰会暨展览会','首都国际会展中心','ESIE 储能国际峰会暨展览会'),
    'ev_cies': ('储能大会','杭州洲际酒店','CIES 中国国际储能大会暨展览会'),
    'ev_bj_fire': ('消防技术与设备展览会','首钢国际会展中心','中国（北京）国际消防技术与设备展览会'),
    'ev_ctouch_film': ('薄膜与胶带展','深圳国际会展中心','深圳国际薄膜与胶带展'),
    'ev_ipb': ('粉体','上海世博展览馆','IPB 国际粉体、散料、流体加工展览会'),
    'ev_cibf': ('电池技术交流会','深圳国际会展中心','CIBF 国际电池技术交流会暨展览会'),
}
RANGE = re.compile(r'(20\d\d)年(\d{1,2})月(\d{1,2})日?(?:至|到|[-—~～])(?:(20\d\d)年)?(?:(\d{1,2})月)?(\d{1,2})日')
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
            decoded = decode_page(get(last['url'], timeout=10), decode)
            text = re.sub(r'\s+', '', plain(decoded))
            if name not in text or venue not in text:
                raise ValueError()
            matches = set()
            for m in RANGE.finditer(text):
                if venue not in text[max(0,m.start()-70):m.end()+70]:
                    continue
                y, mo, d = map(int, m.groups()[:3])
                end_mo = int(m[5] or mo)
                end_y = int(m[4]) if m[4] else y + (end_mo < mo)
                try:
                    start, finish = dt.date(y, mo, d), dt.date(end_y, end_mo, int(m[6]))
                except ValueError:
                    continue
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
