import unittest
from unicodedata import normalize

from email_topics import english_email_topic, english_title_input


class EmailTopicTests(unittest.TestCase):
    def test_exact_business_topics_keep_their_meaning(self):
        for title in ("선적미팅", "선적  미팅", "선적　미팅", "선적 회의", normalize("NFD", "선적 미팅")):
            with self.subTest(title=title):
                self.assertEqual(english_email_topic(title), "Shipping meeting")
        for title in ("선적일정", "선적 일정 미팅"):
            with self.subTest(title=title):
                self.assertEqual(english_email_topic(title), "Shipping schedule")

    def test_english_product_names_preserve_case(self):
        self.assertEqual(english_email_topic("QBR for Café AX-10"),
                         "QBR for Café AX-10")
        self.assertEqual(english_title_input("  QBR for Café AX-10 "), "QBR for Café AX-10")
        self.assertIsNone(english_title_input("선적 미팅"))

    def test_unrecognized_text_requires_an_english_title(self):
        for title in ("선적 미팅 연기", "AX-10 선적 일정 검토", "次回の会議", ""):
            with self.subTest(title=title):
                self.assertIsNone(english_email_topic(title))

    def test_controls_are_not_part_of_email_subjects(self):
        for title in ("선적\n미팅", "QBR\r\nBcc: Example", "QBR\u2028next", "QBR\u202e2027"):
            with self.subTest(title=title):
                self.assertIsNone(english_email_topic(title))
