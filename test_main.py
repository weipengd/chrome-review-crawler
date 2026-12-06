import asyncio
import tempfile
import unittest
from pathlib import Path
from main import EXTENSION_ID, ORIGIN, policy_allows, normalize, merge_save, validate_id, Blocked, read_cards, browser_check, select_ordered_low_reviews

POLICY = "User-agent: *\nDisallow: /detail/*/reviews\nDisallow: /detail/*/support\n"
class ReviewTests(unittest.TestCase):
    def test_policy(self):
        self.assertTrue(policy_allows(POLICY, f"{ORIGIN}/detail/{EXTENSION_ID}?hl=en"))
        self.assertFalse(policy_allows(POLICY, f"{ORIGIN}/detail/eye-dropper/{EXTENSION_ID}/reviews?hl=en"))
        self.assertFalse(policy_allows(POLICY, "https://example.org/"))
        with self.assertRaises(Blocked):
            policy_allows("User-agent: Other\nDisallow: /", ORIGIN)
    def test_blocked_before_browser_navigation(self):
        with self.assertRaises(Blocked):
            asyncio.run(browser_check(EXTENSION_ID, POLICY, True))
    def test_preserve_text_and_filter(self):
        text="Original. 原文\nSecond line."
        rows=normalize([{"rating":1,"content":text,"published_date":"Dec 1, 2026"},{"rating":5,"content":"fixture","published_date":"Dec 1, 2026"}],EXTENSION_ID)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["content"],text)
        self.assertEqual(rows[0]["date_iso"],"2026-12-01")
    def test_merge_and_empty_protection(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"reviews_result.json"
            rows=normalize([{"rating":2,"content":"fixture","published_date":"2026-12-01"}],EXTENSION_ID)
            self.assertEqual(merge_save(p,EXTENSION_ID,rows,"fixture"),1)
            self.assertEqual(merge_save(p,EXTENSION_ID,rows,"fixture"),1)
            before=p.read_bytes()
            with self.assertRaises(ValueError):
                merge_save(p,EXTENSION_ID,[],"fixture")
            self.assertEqual(p.read_bytes(),before)
    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            validate_id("bad")
        with self.assertRaises(ValueError):
            normalize([{"rating":1,"content":"fixture","published_date":"unknown"}],EXTENSION_ID)
    def test_top_100_preserve_order_and_dedup(self):
        rows = normalize([{"review_id":str(i), "rating":1 if i < 60 else 2 if i < 110 else 5, "content":f"Fixture {i}. 原文", "published_date":"2026-12-01"} for i in range(120)], EXTENSION_ID, (1,2,3,4,5))
        top = select_ordered_low_reviews(rows[:80]+rows[70:], 100, "lowest_rating")
        self.assertEqual(len(top), 100)
        self.assertEqual([r["review_id"] for r in top], [str(i) for i in range(100)])
        self.assertEqual(top[-1]["content"], "Fixture 99. 原文")
        self.assertEqual(len(select_ordered_low_reviews(rows[:20],100)),20)
    def test_invalid_order_or_conflict(self):
        rows = normalize([{"review_id":"x", "rating":2,"content":"Fixture","published_date":"2026-12-01"},{"review_id":"y","rating":1,"content":"Fixture","published_date":"2026-12-02"}],EXTENSION_ID)
        with self.assertRaises(ValueError):
            select_ordered_low_reviews(rows,100,"lowest_rating")
        with self.assertRaises(ValueError):
            select_ordered_low_reviews(rows,100,"newest")
        with self.assertRaises(ValueError):
            select_ordered_low_reviews([rows[0],dict(rows[0],content="changed")])
        with self.assertRaises(ValueError):
            select_ordered_low_reviews([],101)
class BrowserTest(unittest.IsolatedAsyncioTestCase):
    async def test_browser_fixture(self):
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True)
            try:
                page=await browser.new_page()
                await page.set_content('<article data-review-id="fixture"><span aria-label="1 out of 5 stars"></span><time datetime="2026-12-01"></time><p data-review-text>Fixture. 原文</p></article>')
                rows=normalize(await read_cards(page),EXTENSION_ID)
                self.assertEqual(rows[0]["content"],"Fixture. 原文")
                self.assertEqual(rows[0]["rating"],1)
            finally:
                await browser.close()
if __name__=="__main__":
    unittest.main()
