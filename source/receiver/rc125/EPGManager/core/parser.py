# -*- coding: utf-8 -*-
"""
core/parser.py

Shared "primary selector -> fallback selector -> alternative parser ->
validation" helpers (spec section 21). Every source module already had its
own version of this pattern (e.g. Medi1TV's `soup.select(...) or
soup.find_all(...)` chain, 2M/Chada's `tree.xpath(a) or tree.xpath(b)`);
this module gives them one shared, testable implementation instead of
subtly-different copies.

A SOURCE_WARNING is raised (as a plain exception the source module catches)
rather than silently returning an empty list, so the difference between
"the site is fine but had genuinely nothing to show" and "our selectors
broke" is visible in the logs/status screen instead of being swallowed.
"""

from . import dependencies
from .logger import get_logger

log = get_logger(__name__)


class SourceWarning(Exception):
    """Raised by a source when no programmes could be extracted, so the
    manager can surface a WARNING status instead of a silent empty file."""
    pass


def get_soup(html_text):
    """Build a BeautifulSoup document using the best available backend,
    with an automatic html.parser fallback if lxml isn't installed."""
    if not dependencies.check_module("bs4"):
        return None
    from bs4 import BeautifulSoup
    parser_name = dependencies.get_html_parser_name()
    try:
        return BeautifulSoup(html_text, parser_name)
    except Exception:
        return BeautifulSoup(html_text, "html.parser")

