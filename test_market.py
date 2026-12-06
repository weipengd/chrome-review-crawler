import unittest
from datetime import date,timedelta
from main import count_value,detail_link,extract_meta,policy_allows
from report import analyze,render
class Tests(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(count_value("114.8K"),114800);self.assertEqual(count_value("5M"),5000000)
        self.assertEqual(count_value("1,234"),1234);self.assertIsNone(count_value("unknown"))
    def test_source(self):
        self.assertIsNone(detail_link("https://example.com/detail/"+ "a"*32))
        self.assertIsNone(detail_link("https://chromewebstore.google.com/detail/"+ "a"*32+"/reviews"))
        self.assertFalse(policy_allows("User-agent: *\nDisallow: /search","https://chromewebstore.google.com/search"))
    def test_missing_release(self):
        row=extract_meta("Fixture","4.9\n114.8K ratings\n5M users\nUpdated\nDecember 1, 2026\nVersion\n1.2","https://chromewebstore.google.com/detail/"+ "a"*32)
        self.assertEqual(row["users"],5000000);self.assertEqual(row["ratings_count"],114800)
        self.assertEqual(row["updated"],"December 1, 2026");self.assertIsNone(row["published_date"])
    def test_history(self):
        end=date(2026,12,6);start=end-timedelta(days=7)
        def row(key,users):return {"id":key,"name":key,"users":users,"ratings_count":users//10,"category":"Tools","published_date":None}
        a=analyze({start:[row("a",100)],end:[row("a",200),row("b",100000)]})
        self.assertEqual(a["growth"][7]["matched"],1);self.assertEqual(a["growth"][7]["by_delta"][0]["pct"],100)
        self.assertEqual(a["growth"][30]["matched"],0);self.assertEqual(a["verified_launch_count"],0)
        self.assertEqual(a["series"],[[start.isoformat(),100],[end.isoformat(),200]])
        self.assertEqual(a["windows"][7]["discovery"],{"Tools":1})
        self.assertIn("暂无可验证数据",render(a))
    def test_explicit_launch(self):
        day=date(2026,12,6)
        r={"id":"a","name":"a","users":5,"published_date":"2026-12-05","published_source":"official_explicit_field","category":"Tools"}
        a=analyze({day:[r]})
        self.assertEqual(a["windows"][7]["launch"],{"Tools":1});self.assertEqual(a["windows"][7]["discovery"],{})
if __name__=="__main__":unittest.main()
