"""离线回归。测试日期为合成数据。"""
import datetime as dt
import re
import unittest
import alerts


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


if __name__ == '__main__':
    unittest.main()
