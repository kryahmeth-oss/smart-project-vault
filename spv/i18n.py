"""Interface language: English (default) or Turkish.

Texts in the source code are Turkish; ``en.json`` maps them to English. Only texts written by the program are
translated: project names, notes and memory records are shown exactly as they were entered.

- ``tr`` / ``trf``: texts written directly in interface code.
- ``msg``: messages produced elsewhere (backup engine, stored activity history); translated only when displayed,
  so the stored data and the backup engine stay unchanged.
"""
import functools
import json
import os
import re
import string
from pathlib import Path

from . import paths

LANGUAGES = {'en': 'English', 'tr': 'Türkçe'}
FILE = paths.STATE / 'language.txt'


def saved():
    value = os.environ.get('SPV_LANG', '')
    if not value:
        try:
            value = FILE.read_text(encoding='utf-8').strip()
        except OSError:
            value = ''
    return value if value in LANGUAGES else 'en'


def save(code):
    """Takes effect the next time a program part is started."""
    if code not in LANGUAGES:
        raise ValueError(code)
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(code, encoding='utf-8')


LANG = saved()
EN = json.loads((Path(__file__).with_name('en.json')).read_text(encoding='utf-8'))
_FMT = string.Formatter()


def _fill(template, values):
    out, auto = [], 0
    for literal, field, _spec, _conv in _FMT.parse(template):
        out.append(literal)
        if field is None:
            continue
        index = int(field) if field else auto
        auto += 1
        out.append(values[index])
    return ''.join(out)


def tr(text):
    return text if LANG == 'tr' else EN.get(text, text)


def trf(template, *args):
    values = []
    fields = [(spec, conv) for _, field, spec, conv in _FMT.parse(template) if field is not None]
    for (spec, conv), value in zip(fields, args):
        if conv:
            value = {'r': repr, 's': str, 'a': ascii}[conv](value)
        values.append(format(value, spec or ''))
    return _fill(tr(template), values)


def pct(value, spec='.0f'):
    number = value if isinstance(value, str) else format(value, spec)
    return f'%{number}' if LANG == 'tr' else f'{number}%'


def _compile():
    patterns, prefixes = [], []
    for source, target in EN.items():
        parts = list(_FMT.parse(source))
        literal = ''.join(p[0] for p in parts)
        if any(p[1] is not None for p in parts):
            if sum(c.isalpha() for c in literal) < 5:
                continue  # too generic: could match a user's own text
            regex = ''.join(re.escape(p[0]) + ('(.*?)' if p[1] is not None else '') for p in parts)
            patterns.append((len(literal), re.compile(regex, re.S), target))
        elif source.endswith((': ', ' — ')) and len(source) >= 8:
            prefixes.append((source, target))
    patterns.sort(key=lambda p: -p[0])
    prefixes.sort(key=lambda p: -len(p[0]))
    return patterns, prefixes


_PATTERNS, _PREFIXES = _compile()


def _part(value):
    """A value captured from a message is translated only if it is itself a longer program message."""
    return msg(value) if len(value) >= 12 and ' ' in value else value


@functools.lru_cache(maxsize=8192)
def _cached(text):
    return _translate(text)


def msg(text):
    return _cached(text) if isinstance(text, str) else text


def _translate(text):
    if LANG == 'tr' or not isinstance(text, str) or not text:
        return text
    if text in EN:
        return EN[text]
    for _, regex, target in _PATTERNS:
        match = regex.fullmatch(text)
        if match:
            return _fill(target, [_part(g) for g in match.groups()])
    for head, target in _PREFIXES:
        if text.startswith(head):
            return target + _part(text[len(head):])
    for separator in ('\n', ' | ', ' • ', '; '):
        if separator in text:
            return separator.join(msg(piece) for piece in text.split(separator))
    return text


def patch_dialogs():
    """Message boxes show program messages (often raised by the engine); translate them on the way to the screen."""
    if LANG == 'tr':
        return
    from tkinter import messagebox
    if getattr(messagebox, '_spv_i18n', False):
        return
    for name in ('showinfo', 'showwarning', 'showerror', 'askyesno', 'askokcancel'):
        original = getattr(messagebox, name)

        def show(title=None, message=None, _original=original, **options):
            return _original(msg(title), msg(message), **options)
        setattr(messagebox, name, show)
    messagebox._spv_i18n = True
