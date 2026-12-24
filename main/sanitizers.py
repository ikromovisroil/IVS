import base64
import binascii
import re

import bleach
from bleach.css_sanitizer import CSSSanitizer

# Hujjat matnida o'zbekcha apostroflar yagona: o‘ va g‘ (U+2018), tutuq belgisi ’ (U+2019).
_APOS = "'ʻʼ‘’`´"
_TAG_OR_TEXT = re.compile(r"(<[^>]*>)|([^<]+)")
_OG = re.compile(rf"(?<=[oOgG])[{_APOS}](?=[A-Za-z])")
_TUTUQ = re.compile(rf"(?<=[aeiuAEIU])[{_APOS}](?=[A-Za-z])")


def normalize_uz_apostrophes(html):
    """Faqat matn qismida (teg va atributlarga tegmasdan): o'/g' -> o‘/g‘, a'/e'/i'/u' -> a’."""
    def fix(m):
        if m.group(1):
            return m.group(1)
        text = _OG.sub("‘", m.group(2))
        return _TUTUQ.sub("’", text)
    return _TAG_OR_TEXT.sub(fix, html or "")



ALLOWED_DEED_TAGS = [
    "div", "span", "b", "u", "i", "strong", "em", "br", "p",
    "table", "colgroup", "col", "tbody", "thead", "tr", "td", "th",
    "s", "strike", "del",
    "sup", "sub",
    "code", "pre",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote",
    "ul", "ol", "li",
    "a",
    "img",
    "hr",
]

ALLOWED_DEED_ATTRS = {
    "*": ["style", "id", "class", "colspan", "rowspan"],
    "col": ["style"],
    "table": ["style", "border"],
    "a": ["href", "target", "rel"],
    "img": ["src", "alt", "width", "height"],
}

ALLOWED_DEED_STYLES = [
    "text-align", "font-size", "width", "border", "border-collapse", "margin-top",
    "background-color", "color", "font-weight", "font-style",
    "page-break-after", "page-break-before", "page-break-inside",
    "break-after", "break-before", "break-inside",
    "line-height", "font-family",
    "text-indent", "margin-left", "margin-right",
]

def sanitize_deed_body(raw_html):
    cleaner = bleach.sanitizer.Cleaner(
        tags=ALLOWED_DEED_TAGS,
        attributes=ALLOWED_DEED_ATTRS,
        css_sanitizer=CSSSanitizer(
            allowed_css_properties=ALLOWED_DEED_STYLES
        ),
        strip=True,
        protocols=["http", "https", "mailto"],
    )
    return normalize_uz_apostrophes(cleaner.clean(raw_html))


def decode_deed_body(encoded) -> str:
    """Base64 bilan kelgan (WAF HTML'ni to'smasligi uchun) hujjat matni: ochiladi va tozalanadi. Bo'sh/xato — ""."""
    try:
        body = base64.b64decode((encoded or "").strip()).decode("utf-8").strip()
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return ""
    return sanitize_deed_body(body) if body else ""
