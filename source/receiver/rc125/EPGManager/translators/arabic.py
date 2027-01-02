# -*- coding: utf-8 -*-
"""
translators/arabic.py

Small, generic Arabic/French text-normalization helpers shared by the
translation system. Extracted from the text-cleanup logic scattered across
the original 2M/Chada, SNRT, and Arryadia scripts.
"""

import re


def contains_arabic(text):
    return bool(re.search(r"[\u0600-\u06FF]", text or ""))

