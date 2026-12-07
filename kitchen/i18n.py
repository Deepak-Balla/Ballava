"""The server's words in Hindi, Telugu and Tamil.

The words live in kitchen/locales/<lang>.json, shared with the phone app (which loads the same files). Each request says
which language the screen is in (the X-Ballava-Lang header, set by src/lib.js); api.endpoint sets it for that request, and
t('English words', name=value) gives them in that language. Words without a translation stay in English.
"""
import contextvars
import functools
import json
import re
from pathlib import Path

LANGS = ('hi', 'te', 'ta')
FOLDER = Path(__file__).resolve().parent / 'locales'
_lang = contextvars.ContextVar('lang', default='en')


@functools.cache
def words(lang):
    path = FOLDER / f'{lang}.json'
    return json.loads(path.read_text(encoding='utf-8')) if lang in LANGS and path.exists() else {}


def use(lang):
    """The language for this request: 'hi', 'te', 'ta', or English for anything else. Give what it returns to `done`
    when the request ends, so the next request on this thread (an admin page, say) starts in English."""
    return _lang.set(lang if lang in LANGS else 'en')


def done(token):
    _lang.reset(token)


def current():
    return _lang.get()


def ingredient(id_, english):
    """An ingredient's name in this request's language ('i:<id>' in the words), or as given."""
    lang = _lang.get()
    return words(lang).get(f'i:{id_}', english) if lang != 'en' else english


def dish(id_, english):
    """A recipe-book dish's name in this request's language ('r:<id>'), or as given."""
    lang = _lang.get()
    return words(lang).get(f'r:{id_}', english) if lang != 'en' and id_ else english


def text(english):
    """Recipe and Bachao text (a step, a note, an amount), keyed by its English text, so an edited step shows in English
    rather than with an old translation."""
    lang = _lang.get()
    return words(lang).get(english, english) if lang != 'en' and english else english


NAMES = {'hi': 'Hindi', 'te': 'Telugu', 'ta': 'Tamil'}

# The languages Cook mode can read a recipe aloud in (the phone's own voice speaks them). The app's words exist only for LANGS;
# in the others, the steps and spoken answers come from the AI (kitchen/ai.py translate_steps). Keep in step with src/i18n.js.
VOICE_LANGS = {'en': 'English', **NAMES, 'kn': 'Kannada', 'ml': 'Malayalam', 'mr': 'Marathi', 'bn': 'Bengali', 'gu': 'Gujarati',
               'pa': 'Punjabi', 'or': 'Odia', 'ur': 'Urdu'}


def spoken_language():
    """For the AI: which language to answer in when the answer is read aloud. '' in English."""
    return NAMES.get(_lang.get(), '')


def t(text, /, **params):
    lang = _lang.get()
    out = words(lang).get(text, text) if lang != 'en' else text
    return re.sub(r'\{(\w+)\}', lambda m: str(params[m.group(1)]) if m.group(1) in params else m.group(0), out) if params else out
