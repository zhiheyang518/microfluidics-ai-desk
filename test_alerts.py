"""离线回归。测试日期为合成数据。"""
import datetime as dt
import gzip
import json
import re
import shutil
import subprocess
import threading
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import alerts
import fetcher


class AlertsTest(unittest.TestCase):
    def test_deadlines(self):
        cases = [
            ('获取招标文件时间：2026年12月10日至2026年12月17日', {'fileStart':'2026-12-10','fileEnd':'2026-12-17'}),
            ('投标截止时间：2026年12月25日9时30分', {'deadline':'2026-12-25 09:30'}),
            ('提交投标文件截止时间：2026年12月25日 09:30', {'deadline':'2026-12-25 09:30'}),
            ('投标文件递交的截止时间（投标截止时间，下同）及开标时间为2026-12-28 10:00:00', {'deadline':'2026-12-28 10:00'}),
            ('招标文件购买截止时间2026-12-14 16:00:00', {'fileEnd':'2026-12-14 16:00'}),
            ('四、响应文件提交 截止时间： 2026年12月22日 14时30分00秒 （北京时间）', {'deadline':'2026-12-22 14:30'}),
            ('获取招标文件，并于 2026 年 12 月 28 日 9 点 00 分（北京时间）前递交投标文件。', {'deadline':'2026-12-28 09:00'}),
            ('开标时间为2026-12-25 09:00', {}),
            ('获取文件时间：2026-12-01', {}),
            ('报价截止时间：2026-02-30', {}),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(alerts.bid_dates(text),expected)

    def test_energy(self):
        path='/bidweb/001/001002/001002001/20261215/aa.html'
        listing='<a href="{0}">编号</a><a href="{0}">储能电站公开招标</a>'.format(path)
        def run(scope):
            def get(url,timeout):
                if url.endswith(path):
                    return ('变更公告 暂无 招标范围 '+scope+' 投标人资格 储能消防 招标文件开始购买时间2026-12-15 10:00:00 '
                            '招标文件购买截止时间2026-12-19 16:00:00 投标截止时间2026-12-28 10:00:00')
                return listing
            return alerts.energy(get,str,dt.date(2026,12,15),re.compile('排除样例'))[0]
        self.assertFalse(run('道路修整'))
        hits=run('储能消防设备')
        self.assertEqual(len(hits),1)
        self.assertEqual(hits[0][1]['fileStart'],'2026-12-15 10:00')
        self.assertNotIn('reviewChange',hits[0][1])

    def test_energy_partial_failure_is_visible(self):
        path = '/bidweb/001/001002/001002001/20261215/notice.html'
        def get(url, timeout):
            if url.endswith('/001001/moreinfo.html'):
                raise TimeoutError()
            if url.endswith(path):
                return '招标范围 储能消防设备 投标人资格 投标截止时间2026-12-28 10:00'
            return f'<a href="{path}">储能电站消防设备公开招标</a>' if url == alerts.ENERGY else ''
        hits, log = alerts.energy(get, str, dt.date(2026, 12, 16), re.compile('排除样例'))
        self.assertEqual((len(hits), log['failed'], log['status']), (1, 1, 'warn'))
        self.assertTrue(log['error'])

    def test_rollover(self):
        source=dict(id='ev_esie_2026',start_date='2026-03-16',end_date='2026-03-19',
                    url='https://example.org',kind='展会',topics=['cap'],priority='高')
        events=[source]
        def run(day):
            alerts.discover(events,lambda *a,**kw:'储能国际峰会暨展览会 首都国际会展中心 2027年3月16-19日',str,day)
        run(dt.date(2026,3,19))
        self.assertFalse(source['archived'])
        run(dt.date(2026,3,20))
        self.assertTrue(source['archived'])
        self.assertEqual(len(events),2)
        self.assertEqual(events[-1]['start_date'],'2027-03-16')
        alerts.discover(events,lambda *a,**kw:'',str,dt.date(2026,3,21))
        self.assertEqual(len(events),2)
        cies=[dict(id='ev_cies_2027',start_date='2027-03-31',end_date='2027-04-01',
                   url='https://example.org',kind='展会',topics=['cap'],priority='高')]
        logs=alerts.discover(cies,lambda *a,**kw:'储能大会 2027年3月31日~4月1日 杭州洲际酒店',str,dt.date(2026,12,16))
        self.assertEqual(logs[0]['status'],'ok')
        self.assertFalse(cies[0]['dateConflict'])

    def test_bid_noise_and_mof_regex(self):
        self.assertTrue(alerts.is_bid_noise('哈尔滨医科大学附属第六医院重症医学科医疗设备竞争性谈判公告'))
        self.assertTrue(alerts.is_bid_noise('西安市红会医院检验科、手术室购置设备一批项目竞争性磋商公告'))
        self.assertTrue(alerts.is_bid_noise('宁波市海曙区储能学校2026年政府采购意向'))
        self.assertTrue(alerts.is_bid_noise('四川省凉山州消防救援支队灭火救援装备采购项目'))
        self.assertFalse(alerts.is_bid_noise('北京大学光电微流控系统采购项目公开招标公告'))
        self.assertFalse(alerts.is_bid_noise('西安建筑科技大学多孔矿物材料智能制备与性能评价系统招标公告'))
        self.assertTrue(alerts.is_bid_noise('浙江大学医学院附属儿童医院2026年12月气体灭火装置检测更新政府采购意向'))
        self.assertIsNone(re.search(alerts.MOF_RE, '请登录财政部官网 www.mof.gov.cn 查看政策', re.I))
        self.assertIsNotNone(re.search(alerts.MOF_RE, '金属有机框架 MOFs 材料连续合成装置', re.I))

    def test_discover_invalid_then_cross_year_gb18030(self):
        events = [dict(id='ev_cies_2025', start_date='2025-03-01', end_date='2025-03-03',
                       url='https://example.org', kind='展会', topics=['cap'], priority='高')]
        page = '储能大会 杭州洲际酒店 2026年2月30日至3月1日 2026年12月30日至1月2日'
        raw = gzip.compress(page.encode('gb18030'))
        logs = alerts.discover(events, lambda *a, **kw: raw, bytes.decode, dt.date(2026, 1, 1))
        self.assertEqual(logs[0]['status'], 'ok')
        self.assertEqual((events[-1]['start_date'], events[-1]['end_date']), ('2026-12-30', '2027-01-02'))

    def test_gas_fire_context(self):
        for title in ('银行气体灭火改造工程成交公告', '办公区气体灭火管网施工工程采购',
                      '图书馆气体灭火系统气瓶检测充装', '气体灭火设备采购公告'):
            with self.subTest(title=title):
                self.assertTrue(alerts.is_bid_noise(title))
                self.assertIsNone(re.search(alerts.TOPICS['cap'], title, re.I))
        for scene in ('全氟己酮', 'FK-5-1-12', '灭火微囊', '灭火贴片', '储能', '锂电', '电池包', '配电柜'):
            title = scene + '气体灭火设备采购公告'
            with self.subTest(title=title):
                self.assertFalse(alerts.is_bid_noise(title))
                self.assertRegex(title, alerts.TOPICS['cap'])

    def test_storage_search_and_watch_require_fire_evidence(self):
        title = '大功率储能模块充放电测试设备公开招标公告'
        self.assertEqual(alerts.bid_topics(['cap'], title, '谐波测试系统'), [])
        self.assertEqual(alerts.bid_topics(['equip', 'cap'], title, '充放电测试系统'), ['equip'])
        self.assertEqual(alerts.bid_topics([], title, '电池包气体灭火装置'), ['cap'])
        self.assertEqual(alerts.bid_topics(['cap'], '储能电站消防系统维护', ''), ['cap'])

    def test_amounts(self):
        cases = [
            ('预算金额（万元）：人民币 52.5', '预算52.5万元'),
            ('预算金额：人民币 3,920,000.00 元', '预算3920000.00元'),
            ('最高限价：人民币22万元', '最高限价22万元'),
            ('预算总金额（元）：5680000 预算金额（元）：1860000', '预算5680000元'),
            ('总中标金额 ￥363.000000 万元（人民币） 代理费按中标金额100万元以下计取', '中标363.000000万元'),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                amount = alerts.bid_amount(text, is_result='中标' in text)
                self.assertEqual(amount.replace(' ', '').replace(',', ''), expected)

    def test_overseas_circuit_breakers(self):
        today, excluded = dt.date(2026, 12, 16), re.compile('排除样例')
        for site in ('ccgp', 'zcy'):
            with self.subTest(site=site):
                calls, waits = [], []
                def blocked(url, *args, **kwargs):
                    calls.append(url)
                    if len(calls) == 1:
                        return '<html>blocked</html>' if site == 'ccgp' else {}
                    raise TimeoutError()
                if site == 'ccgp':
                    hits, log = alerts.ccgp(blocked, str, today, excluded, sleep_fn=waits.append)
                else:
                    hits, log = alerts.zcy_intentions(today, excluded, http_fn=blocked, sleep_fn=waits.append)
                self.assertEqual(hits, [])
                self.assertEqual(len(calls), 2)
                self.assertEqual(len(waits), 1)
                self.assertEqual(log['status'], 'warn')
                self.assertIn('海外IP', log['error'])
                self.assertIn('熔断', log['error'])

    def test_ccgp_watch_open_only(self):
        def prior(i, title='微流控设备采购公告', deadline='2026-12-17'):
            url = f'https://www.ccgp.gov.cn/cggg/dfgg/gkzb/202611/t20261115_{12345678+i}.htm'
            return dict(url=url, title=title, date='2026-11-15',
                        project=dict(kind='bid', primary=url, topics=['equip'], checked='2026-12-10', deadline=deadline))
        skipped = [prior(20, deadline='2026-12-15'), prior(21, '微流控设备中标公告'), prior(22, '微流控设备更正公告')]
        active = [prior(i) for i in range(8)]
        visited = []
        def get(url, **kwargs):
            if url.startswith(alerts.CCGP_SEARCH):
                return '<div class="vT-srch-result-list">共找到0条记录</div>'
            visited.append(url)
            return ('微流控设备采购公告 采购单位：示例大学 预算金额（万元）：人民币52 '
                    '投标截止时间：2026年12月24日 10:00 ' + '微流控设备参数 ' * 12)
        hits, log = alerts.ccgp(get, str, dt.date(2026, 12, 16), re.compile('排除样例'),
                                previous=skipped + active, sleep_fn=lambda _: None)
        self.assertEqual(log['status'], 'ok')
        self.assertTrue(0 < len(visited) <= 6)
        self.assertTrue(set(visited) <= {row['url'] for row in active})
        self.assertEqual(len(hits), len(visited))
        self.assertEqual(hits[0][1]['deadline'], '2026-12-24 10:00')
        self.assertEqual(hits[0][1]['amount'].replace(' ', ''), '预算52万元')

    def test_ccgp_requires_context_in_detail(self):
        titles = ['气体灭火系统采购公告', '气体灭火设备采购公告', '办公区气体灭火管网施工工程采购公告']
        base = 'https://www.ccgp.gov.cn/cggg/dfgg/gkzb/202612/t20261214_'
        details = ['采购单位：示例银行 采购内容：办公楼常规设备', '采购内容：电池包消防 预算金额：人民币 3 万元']
        def get(url, **kwargs):
            if url.startswith(alerts.CCGP_SEARCH):
                return ''.join(f'<li><a href="{base}{i}.htm">{title}</a></li>' for i, title in enumerate(titles))
            return '项目编号：SAMPLE-01 ' + details[int(url[-5])]
        hits, log = alerts.ccgp(get, str, dt.date(2026, 12, 16), re.compile('排除样例'), sleep_fn=lambda _: None)
        self.assertEqual(log['status'], 'ok')
        self.assertEqual([hit[0][1] for hit in hits], [titles[1]])
        self.assertEqual(hits[0][1]['topics'], ['cap'])
        self.assertEqual(hits[0][1]['amount'], '预算 3 万元')

    def test_circuit_resets_on_valid_empty_page(self):
        responses = iter([{}, {'result': {'data': {'data': []}}}, {}, {}])
        calls = []
        def call(*args):
            calls.append(1)
            return next(responses)
        _, log = alerts.zcy_intentions(dt.date(2026, 12, 16), re.compile('排除样例'),
                                       http_fn=call, sleep_fn=lambda _: None)
        self.assertEqual(len(calls), 4)
        self.assertEqual(log['failed'], 3)
        self.assertEqual(log['status'], 'warn')

    def test_zcy_intentions(self):
        ts_recent = int(dt.datetime(2026, 12, 5, 10, 0, tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp() * 1000)
        def fake_http(url, payload=None, timeout=12):
            if '/portal/category' in url:
                if payload.get('keyword') == '微流控':
                    return {'result': {'data': {'data': [
                        {'articleId': 'a1', 'title': '某大学微流控芯片合成系统采购意向', 'publishDate': ts_recent},
                        {'articleId': 'a2', 'title': '某大学过期微流控设备采购意向', 'publishDate': ts_recent},
                    ]}}}
                return {'result': {'data': {'data': []}}}
            if 'articleId=a1' in url:
                return {'result': {'data': {
                    'author': '示例大学',
                    'content': '<p>采购单位 示例大学 预算金额（元） 850000.00 预计采购时间 2027年01月 采购需求概况 微流控合成仪 1套</p><p>预算金额（万元） 20</p>',
                }}}
            return {'result': {'data': {
                'author': '示例大学',
                'content': '<p>采购单位 示例大学 预算金额（元） 300000.00 预计采购时间 2026年10月 采购需求概况 旧意向</p>',
            }}}
        hits, log = alerts.zcy_intentions(dt.date(2027, 1, 1), re.compile('排除样例'),
                                          http_fn=fake_http, sleep_fn=lambda _: None)
        self.assertEqual(log['status'], 'ok')
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][1]['buyer'], '示例大学')
        self.assertIn('2027-01', hits[0][1]['credit'])
        self.assertEqual(hits[0][1]['planMonth'], '2027-01')
        self.assertEqual(hits[0][1]['amount'].replace(' ', ''), '预算850000.00元')

    def test_review_only_later_notices_for_active_original(self):
        now = dt.datetime(2026, 12, 16, 12)
        def bid(title, day='2026-12-10', **fields):
            return dict(title=title, date=day, project=dict(kind='bid', number='A-001', **fields))

        for suffix in ('中标公告', '成交公告', '结果公告', '结果公示', '废标', '流标公告',
                       '结果更正公告', '终止公告', '合同公告', '更正公告', '澄清公告', '延期公告'):
            with self.subTest(suffix=suffix):
                original = bid('设备公开招标公告', deadline='2026-12-22')
                notice = bid('设备' + suffix, '2026-12-12', reviewChange=True)
                others = [bid('设备第二次招标公告', '2026-12-14', reviewChange=True),
                          bid('设备采购意向', reviewChange=True),
                          bid('设备询价公告', deadline='2026-12-16 11:30', reviewChange=True)]
                unrelated = bid('其他采购公告')
                unrelated['project']['number'] = 'B-002'
                fetcher.update_bid_reviews([original, notice, unrelated, *others], now)
                self.assertTrue(original['project']['reviewChange'])
                for row in [notice, unrelated, *others]:
                    self.assertNotIn('reviewChange', row['project'])
                self.assertEqual(bool(original['project'].get('closedByNotice')),
                                 suffix not in ('更正公告', '澄清公告', '延期公告'))

    @unittest.skipUnless(shutil.which('node'), '需要 Node 校验前端状态')
    def test_bid_status_china_month_boundary(self):
        html = (fetcher.ROOT / 'index.html').read_text(encoding='utf-8')
        js = html[html.index('const cnDay='):html.index('function inBidWindow(')]
        js += """
const assert = require('node:assert/strict');
const zhTitle = it => it.title;
const row = {title:'采购意向',date:'2026-12-01',project:{planMonth:'2027-01'}};
const status = ts => bidStatus(row,Date.parse(ts))[0];
assert.equal(status('2026-12-31T15:59Z'),'plan');
assert.equal(status('2026-12-31T16:00Z'),'plan');
assert.equal(status('2027-01-31T15:59Z'),'plan');
assert.equal(status('2027-01-31T16:00Z'),'closed');
row.project.reviewChange=true;
assert.equal(status('2027-01-01T00:00Z'),'plan');
row.date='2027-01-29';
assert.equal(status('2027-01-31T16:00Z'),'closed');
row.project={};
assert.equal(status('2027-01-31T16:00Z'),'plan');
assert.equal(status('2027-03-01T16:00Z'),'closed');
row.title='设备采购结果公示';
assert.equal(status('2027-01-31T16:00Z'),'result');
row.title='采购澄清公告';
row.project.deadline='2027-01-31 14:00';
assert.equal(status('2027-01-31T16:00Z'),'closed');
"""
        subprocess.run(['node', '-'], input=js.encode(), check=True)

    def test_rss_signal_filter(self):
        feeds = json.loads(fetcher.CONFIG_PATH.read_text(encoding='utf-8'))['sources']['rss_feeds']
        for keyword, titles, wanted in [
            ('zif-8', ['thermoforming 采购', '访问 mof.gov.cn 采购', 'MOF-801 采购',
                       'MOFs 采购', 'MOF材料采购', 'MOF材料研究'], [2, 3, 4]),
            ('全氟己酮', ['气体灭火系统采购', '配电柜气体灭火采购', '灭火贴片采购'], [1, 2]),
        ]:
            feed = next(f for f in feeds if keyword in f.get('signal_any', []) and '采购招标' in f['tags'])
            xml = '<rss><channel>' + ''.join(f'<item><title>{t}</title></item>' for t in titles) + '</channel></rss>'
            with patch.object(fetcher, 'http_get', return_value=xml.encode()):
                rows, log = fetcher.fetch_single_rss(dict(feed, fetch_fulltext=False))
            self.assertEqual(log['status'], 'ok')
            self.assertEqual([x['title'] for x in rows], [titles[i] for i in wanted])

    def test_watch_updates_public_summary_without_losing_user_fields(self):
        def row(text, **fields):
            return dict(id='1', title='设备采购公告', url='https://example.org', full_text=text,
                        sum=text, ai=dict(model='公开来源摘要', abstract_zh=text, card_summary=text),
                        project=dict(kind='bid', origin='中国政府采购网', checked='2026-12-16', **fields))
        old = dict(row('原文', amount='预算 5 万元', deadline='2026-12-20'), notes='批注', star=True)
        new = row('新正文', deadline='2026-12-28')
        rows, added = fetcher.merge_items([old], [new])
        self.assertEqual(added, 0)
        updated = rows[0]
        self.assertEqual(updated['full_text'], '新正文')
        self.assertTrue(updated['star'])
        self.assertEqual(updated['notes'], '批注')
        self.assertIn('预算 5 万元', updated['sum'])
        self.assertIn('2026-12-28', updated['sum'])
        self.assertEqual(updated['sum'], updated['ai']['card_summary'])

    def test_public_writes_check_before_persisting(self):
        with patch.object(fetcher.EXCLUDED_ITEM_RE, 'search', return_value=True), \
                patch.object(fetcher.Path, 'write_text') as write, \
                patch.object(fetcher.Path, 'exists', return_value=False), \
                patch.object(fetcher.Path, 'mkdir'):
            for fn, args in ((fetcher.save_local_config, ({},)), (fetcher.save_companies, ([],)),
                             (fetcher.save_opml, ({},)), (fetcher.save_all_data, ([], {}, {}))):
                with self.subTest(function=fn.__name__), self.assertRaises(ValueError):
                    fn(*args)
            write.assert_not_called()

    def test_refresh_reconciles_concurrent_edits(self):
        lock = threading.Lock()
        old = [dict(id='one', title='原条目', notes='', star=False), dict(id='two', title='待删除')]
        latest = [dict(old[0], star=True, notes='新批注'), dict(id='three', title='手工新增')]
        def source(*args):
            self.assertFalse(lock.locked())
            return [], []
        def enrich(items, max_items):
            self.assertFalse(lock.locked())
            items[0]['full_text'] = '新正文'
        def save(items, meta, cfg, **kw):
            self.assertTrue(lock.locked())
            by_id = {x['id']: x for x in items}
            self.assertEqual(set(by_id), {'one', 'three'})
            self.assertEqual(by_id['one']['notes'], '新批注')
            self.assertTrue(by_id['one']['star'])
            self.assertEqual(by_id['one']['full_text'], '新正文')
            self.assertEqual(meta['last_sync'], 'sync')
            self.assertEqual(meta['total_items'], 2)

        with ExitStack() as stack:
            def stub(name, **kwargs):
                return stack.enter_context(patch.object(fetcher, name, **kwargs))
            for name in ('fetch_openalex_queries', 'fetch_openalex_scholars', 'fetch_openalex_journals',
                         'fetch_pubmed', 'fetch_clinical_trials', 'fetch_huggingface_papers',
                         'fetch_github_repos', 'fetch_all_rss'):
                stub(name, side_effect=source)
            stack.enter_context(patch.object(fetcher.project_sources, 'collect', side_effect=source))
            stub('load_items', side_effect=[old, latest])
            stub('load_events', return_value=[])
            stub('load_meta', return_value={'last_sync': 'sync'})
            stub('load_config', return_value={'app': {}})
            stub('enrich_project_items', side_effect=enrich)
            stub('_build_local_zh_summary', return_value={})
            write = stub('save_all_data', side_effect=save)
            fetcher.run_fetch_pipeline(do_ai=False, data_lock=lock)
            write.assert_called_once()
        self.assertFalse(lock.locked())


if __name__ == '__main__':
    unittest.main()
