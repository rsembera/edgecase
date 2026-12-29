"""Letters that Helvetica doesn't have.

The PDFs use Helvetica, which covers Western European text only. A name like
Wałęsa, Đặng or 林美玲 printed as black boxes, on signed consents among other
things. with_fonts() finds such letters and names a font that has them:

  1. DejaVu Sans, in pdf/fonts: Central and Eastern European, Vietnamese,
     Greek, Cyrillic and more;
  2. a large font from this computer, for Chinese, Japanese and Korean;
  3. failing that, the PDF standard's own East Asian fonts, which are not
     embedded: the program showing the PDF supplies the letters.

A PDF that prints anything a person typed must use the Paragraph here (or
esc() in pdf/generator.py), not ReportLab's own.

Arabic and Hebrew letters are there, but are not joined or laid out right to
left.
"""
import re
from functools import lru_cache
from itertools import groupby
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph as _Paragraph

BUNDLED = Path(__file__).resolve().parent / 'fonts' / 'DejaVuSans.ttf'
SYSTEM = [
    '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
    '/Library/Fonts/Arial Unicode.ttf',
    '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf',
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
    '/usr/share/fonts/truetype/unifont/unifont.ttf',
]


def _family(name):
    """No bold or italic: ReportLab drops both at a <font> tag anyway."""
    pdfmetrics.registerFontFamily(name, normal=name, bold=name, italic=name, boldItalic=name)


@lru_cache(maxsize=None)
def _load(path):
    """(font name, the characters it has), or None if it can't be used."""
    try:
        name = 'Fallback-' + Path(path).stem.replace(' ', '')
        font = TTFont(name, str(path))
        pdfmetrics.registerFont(font)
        _family(name)
        return name, frozenset(font.face.charToGlyph)
    except Exception:
        return None


@lru_cache(maxsize=None)
def _standard(name):
    pdfmetrics.registerFont(UnicodeCIDFont(name))
    _family(name)
    return name


@lru_cache(maxsize=4096)
def font_for(char):
    """The font to use for one character; None for the document's own."""
    try:
        char.encode('cp1252')
        return None
    except UnicodeEncodeError:
        pass
    code = ord(char)
    for path in (BUNDLED, *SYSTEM):
        found = _load(path)
        if found and code in found[1]:
            return found[0]
    if 0xAC00 <= code <= 0xD7A3:
        return _standard('HYSMyeongJo-Medium')
    if 0x3040 <= code <= 0x30FF:
        return _standard('HeiseiMin-W3')
    if 0x3400 <= code <= 0x9FFF:
        return _standard('STSong-Light')
    return None


def needs_font(text):
    return any(font_for(c) for c in text)


def _fonts_in(word):
    """(font, text) runs for one word: a single font for all of it if one has
    every letter, so a name isn't set half in one and half in another."""
    fonts = {font_for(c) for c in word} - {None}
    for path in (BUNDLED, *SYSTEM) if fonts else ():
        found = _load(path)
        if found and all(ord(c) in found[1] for c in word):
            return [(found[0], word)]
    return [(font, ''.join(run)) for font, run in groupby(word, key=font_for)]


def with_fonts(text, escape):
    """Paragraph markup for text: escaped, with a font named where needed."""
    if not needs_font(text):
        return escape(text)
    return ''.join(
        f'<font name="{font}">{escape(run)}</font>' if font else escape(run)
        for word in re.split(r'(\s+)', text) for font, run in _fonts_in(word))


class Paragraph(_Paragraph):
    """ReportLab's Paragraph, with a font named for the letters Helvetica
    doesn't have. It takes finished markup, so nothing printed through it can
    be missed: names, notes with formatting, edit history."""

    def __init__(self, text='', *args, **kwargs):
        if isinstance(text, str) and needs_font(text):
            text = ''.join(part if part.startswith('<') else with_fonts(part, str)
                           for part in re.split(r'(<[^>]*>)', text))
        super().__init__(text, *args, **kwargs)
