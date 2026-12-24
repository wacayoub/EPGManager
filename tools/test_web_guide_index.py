import gzip
import unittest

try:
    from tools import web_guide_index as index
except ImportError:
    import web_guide_index as index

NOW = index.stamp("20261224120000 +0000")


def guide(*rows):
    body = "".join('<programme channel="%s" start="%s"><title>%s</title></programme>' % row for row in rows)
    return gzip.compress(("<tv>%s</tv>" % body).encode("utf-8"))


class WebGuideIndex(unittest.TestCase):
    LATE, LATER = "20261224180000 +0000", "20261225180000 +0000"

    def test_filler_grids_are_left_out(self):
        rows = [(cid, start, title) for cid in ("Aden.TV.ae", "KTO.ae", "Watan.ae") for start, title in ((self.LATE, "Shooting"), (self.LATER, "Fahd"))]
        rows += [(cid, start, title) for cid in ("MBC.1.ae", "en:.MBC.1.HD.ae") for start, title in ((self.LATE, "News"), (self.LATER, "Film"))]
        rows += [("Loop.ae", self.LATE, "Loop"), ("Loop.ae", self.LATER, "Loop")]
        rows += [("Old.ae", "20261220180000 +0000", "A"), ("Old.ae", "20261221180000 +0000", "B")]
        self.assertEqual(index.real(index.schedules(gzip.decompress(guide(*rows))), NOW), ["MBC.1.ae", "en:.MBC.1.HD.ae"])

    def test_a_file_that_does_not_answer_keeps_its_channels(self):
        def get(url, limit=0):
            if url.endswith("ALL_SOURCES1.txt"):
                return b"202612241136\n\n-- epg_ripper_AE1 --\nx.ae\n-- epg_ripper_LU1 --\ny.lu\n-- epg_ripper_US_LOCALS1 --\nz.us\n"
            if "AE1" in url:
                raise OSError("no answer")
            return guide(("RTL.lu", self.LATE, "A"), ("RTL.lu", self.LATER, "B"))
        found = index.build({"AE1": ["MBC.1.ae"]}, NOW, get, log=lambda *_a: None)
        self.assertEqual(found, {"AE1": ["MBC.1.ae"], "LU1": ["RTL.lu"]})
        self.assertEqual(index.sections(index.write(found, NOW)), found)

    def test_time_zones(self):
        self.assertEqual(index.stamp("20261224130000 +0100"), NOW)
        self.assertEqual(index.stamp(None), 0)


if __name__ == "__main__":
    unittest.main()
