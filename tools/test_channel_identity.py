# -*- coding: utf-8 -*-
"""A channel is known by its logo or its name, never by an old slot number."""
from pathlib import Path
import importlib.util
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import bein_live_catalogue as bein
import stctv_source


def page(*logos):
    return "".join(f"<div id='ruler_channels_{n}'></div><div class='row' id=channels_{n}><a href='x'>"
                   f"<img class=logo src='https://assets.bein.com/mena/{logo}'></a></div>"
                   for n, logo in enumerate(logos, 1))


class BeinLogos(unittest.TestCase):
    def who(self, category, logo):
        return (bein.identify(category, "https://assets.bein.com/x/" + logo) or ("",))[0]

    def test_partner_channels(self):
        for logo, cid in (("Star_Movies_2024-200x200-1.png", "StarMoviesMiddleEast.ae@SD"),
                          ("MOVIES2_ACTION_DIGITAL_Mono.png", "beINMovies2Action.qa@SD"),
                          ("Bloomberg-1.png", "BloombergTV.us@MiddleEast"), ("HGTV.png", "HGTVArabia.us@SD"),
                          ("food-network-logo-2018-1.png", "FoodNetworkEMEA.us@SD"),
                          ("Nat_geo_hd.png", "NationalGeographicMiddleEast.uk@SD"),
                          ("UPDATEz-NGW_Full_Logo_20182.png", "NationalGeographicWildMiddleEast.uk@SD"),
                          ("DC-Blue-new.png", "DisneyChannelEMEA.uk@MENA"), ("DJ.png", "DisneyJuniorMENA.uk@SD"),
                          ("Aljazeera-HD-1.png", "AlJazeera.qa@Arabic"), ("Aljazeera-en-2.png", "AlJazeera.qa@English"),
                          ("Aljazeera-Documentary-1.png", "AlJazeeraDocumentary.qa@SD"),
                          ("0001_AWG_CN_Brand_Logo_1color_Black_4C.png", "CartoonNetworkMENA.uk@SD"),
                          ("Cartoon-Network-Arabic-1.png", "CartoonNetworkArabic.ae@SD"),
                          ("BoxOffice2_DIGITAL_Mono.png.png", "beINBoxOffice2.qa@SD"), ("New-Channel.png", "")):
            self.assertEqual(self.who("entertainment", logo), cid, logo)

    def test_sports(self):
        for logo, cid in (("beIN_SPORTS66_DIGITAL_Mono-01.png", "beINSports6.qa@MENA"),
                          ("logos-_beINSPORTS8.png", "beINSports8.qa@MENA"),
                          ("beIN_SPORTS1_ENGLISH_Digital_Mono.png", "beINMENA.beinsportsen1"),
                          ("beIN_SPORTS2_FRENCH_Digital_Mono.png", "beINMENA.beinsportsfr2"),
                          ("beIN_SPORTS_XTRA_Digital_09_Bein.com_.png", "beINMENA.beinsportsxtra9"),
                          ("beIN_SPORTS_XTRA_04_bein.com_.png", "beINMENA.beinsportsxtra4"),
                          ("NEW_beIN-SPORTS-MAX-05.png", "beINSportsMax5.qa@MENA"),
                          ("bein_SPORTS_FTA_DIGITAL_Mono.png", "beINSports.qa@MENA"),
                          ("NEWS_DIGITAL_Mono.png", "beINSportsNews.qa@SD"), ("4k_DIGITAL_Mono.png", "beIN4K.qa@SD"),
                          ("2023_Alkass_2.png", "AlkassTwo.qa@SD"), ("beIN_SPORTS_AFC1.png", "")):
            self.assertEqual(self.who("sports", logo), cid, logo)

    def test_slot_moves_with_the_logo(self):
        before, _ = bein.read_page("entertainment", "ar", page("HGTV.png", "Bloomberg-1.png"))
        after, unknown = bein.read_page("entertainment", "ar", page("HGTV.png", "Mystery.png", "Bloomberg-1.png"))
        self.assertEqual(before["BloombergTV.us@MiddleEast"][0], "entertainment#2")
        self.assertEqual(after["BloombergTV.us@MiddleEast"][0], "entertainment#3")
        self.assertEqual(unknown, ["entertainment#2 ar mystery"])

    def test_broken_page_is_refused(self):
        with self.assertRaises(ValueError):
            bein.catalogues({("entertainment", "ar"): page("HGTV.png")})


class OsnNames(unittest.TestCase):
    def setUp(self):
        self.old = os.getcwd()
        self.dir = tempfile.TemporaryDirectory()
        os.chdir(self.dir.name)
        site = Path("vendor/iptv-org-epg/sites/osn.com")
        site.mkdir(parents=True)
        (site / "osn.com_en.channels.xml").write_text(
            '<channels><channel site_id="5661" xmltv_id="HistoryMiddleEast.us@SD">History HD</channel>'
            '<channel site_id="5664" xmltv_id="MCMTop.fr@SD">MCM TOP</channel>'
            '<channel site_id="9699" xmltv_id="MBCPlusDrama.sa@SD">MBC+ Drama</channel>'
            '<channel site_id="9976" xmltv_id="MBCDrama.ae@SD">MBC Drama</channel>'
            '<channel site_id="204" xmltv_id="">OSNtv One</channel></channels>', encoding="utf-8")
        spec = importlib.util.spec_from_file_location("osn_catalogue_test", TOOLS / "osn_complete_catalogue.py")
        self.osn = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.osn)

    def tearDown(self):
        os.chdir(self.old)
        self.dir.cleanup()

    def cid(self, sid, name):
        node = ET.Element("channel", site_id=sid)
        node.text = name
        return self.osn.canonicalize(node, "en").get("xmltv_id")

    def test_name_before_number(self):
        self.assertEqual(self.cid("5661", "History HD"), "HistoryMiddleEast.us@SD")
        self.assertEqual(self.cid("5661", "History"), "HistoryMiddleEast.us@SD")
        self.assertEqual(self.cid("5661", "MCM TOP"), "MCMTop.fr@SD")
        self.assertEqual(self.cid("5661", "Brand New Channel"), "osn.5661")
        self.assertEqual(self.cid("204", "OSNtv One"), "OSNOne.ae@SD")
        self.assertEqual(self.cid("9699", "MBC+ Drama"), "MBCPlusDrama.sa@SD")


class StcKeepsItsIds(unittest.TestCase):
    def test_own_index_first(self):
        with tempfile.TemporaryDirectory() as folder:
            own, mena = Path(folder) / "own.txt", Path(folder) / "mena.txt"
            own.write_text("starzplay.1|Star World\nOSNKids.ae@SD|TCM\n", encoding="utf-8")
            mena.write_text("StarWorldMiddleEast.ae@SD|Star World\nTCMMiddleEast.us@SD|TCM\n", encoding="utf-8")
            index = stctv_source.read_index(str(mena), str(own))
        self.assertEqual(index["star world"], "starzplay.1")
        self.assertEqual(index["tcm"], "TCMMiddleEast.us@SD")


if __name__ == "__main__":
    unittest.main()
