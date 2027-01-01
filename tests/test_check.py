import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check  # noqa: E402


class Example(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.job = Path(self.tmp.name) / "job"
        shutil.copytree(ROOT / "example", self.job)
        self.config = check.load(ROOT / "config.json")

    def tearDown(self):
        self.tmp.cleanup()

    def edit(self, name, old, new):
        p = self.job / name
        s = p.read_text(encoding="utf-8")
        self.assertIn(old, s)
        p.write_text(s.replace(old, new), encoding="utf-8")

    def problems(self):
        return " / ".join(check.check_draft(self.job, self.config)[0])

    def test_example_passes(self):
        bad, _, d = check.check_draft(self.job, self.config)
        self.assertEqual(bad + check.check_review(self.job, d["본문"]), [])

    def test_needs_consent(self):
        self.edit("brief.json", '"consent": true', '"consent": false')
        with self.assertRaises(check.Stop):
            self.problems()

    def test_private_information(self):
        for text, name in (("101동 1203호", "동·호수"), ("010-1234-5678", "전화번호"), ("25만 원", "금액"),
                           ("12가 3456", "차량번호"), ("현관 비번 1234", "출입번호"), ("a@b.com", "전자우편")):
            with self.subTest(text):
                self.assertTrue(any(name in x for x in check.private_marks(text, "010-0000-0000")))

    def test_private_text_in_draft_stops(self):
        self.edit("draft.md", "오늘은", "101동 1203호, 오늘은")
        self.assertIn("동·호수", self.problems())

    def test_unknown_model_and_year(self):
        self.edit("draft.md", "오늘은", "2016년 집, ZZ-9999 제품. 오늘은")
        self.assertIn("기록에 없는 모델명: ZZ-9999", self.problems())
        self.assertIn("근거 없는 연도: 2016년", self.problems())

    def test_known_model_is_fine(self):
        self.edit("draft.md", "오늘은", "SAMPLE-850 제품입니다. 오늘은")
        self.assertEqual(self.problems(), "")

    def test_photo_rules(self):
        self.edit("draft.md", "[사진] 04.jpg", "[사진] 03.jpg")
        self.assertIn("두 번", self.problems())
        self.edit("draft.md", "[대표사진] 05.jpg", "[사진] 99.jpg")
        self.assertIn("기록에 없는 사진: 99.jpg", self.problems())
        self.assertIn("대표사진", self.problems())

    def test_review_must_cover_every_photo(self):
        self.edit("review.md", "- 06.jpg: 물이 차 있음. 누수 확인 장면\n", "")
        self.edit("review.md", "판정: 통과", "판정: 보류 (사진 부족)")
        _, _, d = check.check_draft(self.job, self.config)
        bad = " / ".join(check.check_review(self.job, d["본문"]))
        self.assertIn("06.jpg", bad)
        self.assertIn("판정", bad)


if __name__ == "__main__":
    unittest.main()
