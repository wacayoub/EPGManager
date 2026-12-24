# -*- coding: utf-8 -*-
"""Descriptions come from the same programme on the same channel, or not at all."""
import unittest
import xml.etree.ElementTree as ET

from tools.programme_authenticity import clean_programme
from tools.real_descriptions import complete


def feed(name, titles, descs=None, shift=0, stop=0, cid="x"):
    root = ET.Element("tv")
    c = ET.SubElement(root, "channel", {"id": cid})
    ET.SubElement(c, "display-name").text = name
    for i, title in enumerate(titles):
        p = ET.SubElement(root, "programme", {
            "channel": cid, "start": "20261224%02d%02d00 +0000" % (i, shift),
            "stop": "20261224%02d%02d00 +0000" % (i + 1, stop)})
        ET.SubElement(p, "title").text = title
        ET.SubElement(p, "category").text = "c"
        if descs:
            ET.SubElement(p, "desc", {"lang": "ar"}).text = descs[i]
    return root


TITLES = ["Alpha %s" % w for w in "one two three four five six seven eight nine ten".split()]
DESCS = ["وصف حقيقي وطويل للبرنامج رقم %d" % i for i in range(10)]


def added(mine, donor):
    return sum(sum(x.values()) for x in complete(mine, [("d", donor)]).values())


class RealDescriptions(unittest.TestCase):
    def test_same_channel_same_programme(self):
        mine = feed("Rotana Drama HD", TITLES)
        self.assertEqual(added(mine, feed("Rotana Drama", TITLES, DESCS, cid="y")), 10)
        first = mine.find("programme")
        self.assertEqual([x.tag for x in first], ["title", "desc", "category"])
        self.assertEqual(first.find("desc").attrib, {"lang": "ar"})

    def test_other_name_or_other_times_give_nothing(self):
        self.assertEqual(added(feed("Rotana Drama", TITLES), feed("Rotana Cinema", TITLES, DESCS, cid="y")), 0)
        self.assertEqual(added(feed("Rotana Drama", TITLES), feed("Rotana Drama", TITLES, DESCS, shift=30, stop=30)), 0)

    def test_another_programme_at_the_same_time_keeps_no_description(self):
        other = ["Beta show"] + TITLES[1:]
        self.assertEqual(added(feed("A", TITLES), feed("A", other, DESCS)), 9)

    def test_two_alphabets_need_the_same_end(self):
        arabic = ["برنامج رقم"] * 10
        self.assertEqual(added(feed("A", TITLES), feed("A", arabic, DESCS)), 10)
        self.assertEqual(added(feed("A", TITLES), feed("A", arabic, DESCS, stop=5)), 0)

    def test_existing_description_and_filler_are_left_alone(self):
        self.assertEqual(added(feed("A", TITLES, DESCS), feed("A", TITLES, DESCS)), 0)
        self.assertEqual(added(feed("A", TITLES), feed("A", TITLES, ["برنامج يُعرض ضمن باقة beIN."] * 10)), 0)

    def test_channel_filler_is_removed(self):
        for filler in ("برنامج يُعرض ضمن باقة beIN.", "برنامج يُعرض ضمن باقة beIN باللغة العربية.",
                       "برنامج رياضي يُعرض على قنوات beIN SPORTS.", "فيلم يُعرض على قنوات beIN Movies.",
                       "برنامج ترفيهي للأطفال يُعرض على قنوات beIN.", "مسلسل أو برنامج درامي يُعرض على قنوات beIN.",
                       "برنامج طبخ وترفيه يُعرض على قناة beIN Gourmet."):
            self.assertIsNone(clean_programme(feed("A", ["T"], [filler]).find("programme")).find("desc"), filler)
        real = "مباراة بين فرنسا وإيطاليا ضمن دوري الأمم الأوروبية."
        self.assertIsNotNone(clean_programme(feed("A", ["T"], [real]).find("programme")).find("desc"))


if __name__ == "__main__":
    unittest.main()
