import unittest

from novel_translator.terms import CHAPTER_FILE_RE, GlossaryIndex, clean_title


class SelectionTest(unittest.TestCase):
    def setUp(self):
        self.idx = GlossaryIndex(
            [
                {"original": k, "rus": k, "note": "note", "first_seen": 5}
                for k in (
                    "李周巍",
                    "周巍",
                    "宋",
                    "《上宵问貉经》",
                    "沈溪",
                    "青池",
                    "池水",
                )
            ]
        )

    def keys(self, *args, **kwargs):
        return [r["original"] for r in self.idx.select(*args, **kwargs)[0]]

    def test_nested(self):
        self.assertEqual(self.keys("李周巍宋"), ["李周巍"])
        self.assertEqual(self.keys("李周巍，周巍"), ["李周巍", "周巍"])
        self.assertEqual(self.keys("李周巍", compact=False), ["李周巍", "周巍"])
        self.assertEqual(self.keys("宋", skip_single_char=False), ["宋"])

    def test_title(self):
        self.assertEqual(
            self.keys("李周巍", "周巍（沈溪大佬加更1/2）"), ["周巍", "李周巍"]
        )
        self.assertEqual(clean_title("第二十四 归宗", 24), "第24章 归宗")
        self.assertTrue(CHAPTER_FILE_RE.search("Text/0001_初入.xhtml"))
        self.assertFalse(CHAPTER_FILE_RE.search("OEBPS/extra001.xhtml"))

    def test_metadata(self):
        self.assertEqual(self.idx.select("周巍", chapter=1)[0][0]["note"], "")
        self.assertEqual(self.idx.select("周巍", chapter=5)[0][0]["note"], "note")
        self.assertEqual(self.keys("上宵问貉经"), ["《上宵问貉经》"])
        self.assertEqual(set(self.keys("青池水")), {"青池", "池水"})


if __name__ == "__main__":
    unittest.main()
