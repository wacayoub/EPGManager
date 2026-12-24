"""Remove characters that XML 1.0 forbids.

ElementTree writes them without a warning and then refuses to read its own
file. One such character in one STARZPLAY title stopped the publication of
the whole source from 6 to 24 December 2026.
"""
import re

_FORBIDDEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")
_FORBIDDEN_BYTES = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]|\xef\xbf[\xbe\xbf]")


def clean_text(value):
    return _FORBIDDEN.sub("", value) if value else value


def clean_xml_bytes(data):
    """For UTF-8 XML only: other encodings use these bytes in normal text."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data
    return _FORBIDDEN_BYTES.sub(b"", data)


def clean_tree(root):
    for node in root.iter():
        node.text = clean_text(node.text)
        node.tail = clean_text(node.tail)
        for key, value in node.attrib.items():
            node.set(key, clean_text(value))
    return root
