"""python manage.py translate_app kn: the whole app in another Indian language, written by the AI (your AI key, your cost).

Languages: kn Kannada, ml Malayalam, mr Marathi, bn Bengali, gu Gujarati (kitchen/i18n.py WRITTEN). It translates every word the
app shows, every built-in recipe (names, steps, amounts and notes) and every ingredient name, from the Hindi file's list of
words, in batches. Each answer is checked: the {placeholders} and <b>bold</b> must stay, and the words must be in the language's
own script. Progress is saved after every batch in kitchen/locales/<lang>.json.partial, so it carries on where it stopped if it's
run again. When everything is done it writes kitchen/locales/<lang>.json, and the language shows up in the app after the next
build (npm run build) and deploy.

Have someone who speaks the language read through the app before you announce it: the AI's words are good, not perfect.
After adding words to the app later (new screens), run it again with --missing to translate only what's new.
"""
import json
import re

from django.core.management.base import BaseCommand, CommandError

from kitchen import ai, engine, i18n
from kitchen.security import ApiError

PLACEHOLDER = re.compile(r'\{(\w+)\}')
BATCH = 60

SYSTEM = """You translate the words of Ballava, a cooking app for Indian families, into {language}, written in {language} script.
The readers are home cooks. Use the everyday words they use in their kitchen, warm and simple, not formal or literary ones.
Rules:
- Keep every {{placeholder}} exactly as it is (same name, in curly brackets), and keep <b> and </b> around the same words.
- Keep emoji, numbers, units (g, kg, ml, °C), ₹ amounts and punctuation like … as they are.
- Dish names: the name people use for that dish in {language}, in {language} script. Ingredient names: the everyday kitchen name.
- English words that people use as they are in {language} (timer, mixer, cooker, app) may be written in {language} script.
- Brand and app names stay as they are: Ballava, Ballava Chef, WhatsApp.
- Recipe steps keep their exact amounts, times and heat ("medium flame", "3 whistles").
You get JSON: {{"1": "English text", "2": "..."}}. Reply with ONLY JSON with the same numbers: {{"1": "translation", ...}}."""


def english_of(key):
    """The English for a words-file key: dish and ingredient names by their id, everything else is its own English."""
    if key.startswith('r:'):
        r = engine.RECIPE_BY_ID.get(key[2:])
        return r['name'] if r else None
    if key.startswith('i:'):
        ing = engine.BY_ID.get(key[2:])
        return ing['name'] if ing else None
    return key


def problem(english, out, lang):
    """Why a translation can't be used, or None."""
    if not isinstance(out, str) or not out.strip():
        return 'empty'
    if sorted(PLACEHOLDER.findall(out)) != sorted(PLACEHOLDER.findall(english)):
        return 'placeholders changed'
    if out.count('<b>') != english.count('<b>') or out.count('</b>') != english.count('</b>'):
        return 'bold changed'
    lo, hi = i18n.WRITTEN[lang][2]
    if not any(lo <= ord(c) <= hi for c in out) and out != english:
        return 'not in its script'
    others = [w[2] for code, w in i18n.WRITTEN.items() if w[2] != (lo, hi)]
    if any(a <= ord(c) <= b for c in out for a, b in others):
        return 'has letters of another script'
    return None


class Command(BaseCommand):
    help = "Translates the whole app into another Indian language with the AI (kn, ml, mr, bn or gu)."

    def add_arguments(self, parser):
        parser.add_argument('lang', help='kn, ml, mr, bn or gu')
        parser.add_argument('--yes', action='store_true', help="Start without asking (it uses your AI key).")
        parser.add_argument('--missing', action='store_true', help='Only the words its file does not have yet.')
        parser.add_argument('--batch', type=int, default=BATCH, help='Words per AI request.')

    def handle(self, *args, lang, yes, missing, batch, **options):
        if lang not in i18n.WRITTEN or lang in ('hi', 'te', 'ta'):
            raise CommandError(f'Choose one of: {", ".join(c for c in i18n.WRITTEN if c not in ("hi", "te", "ta"))}.')
        if not ai.ai_key():
            raise CommandError('Set up the AI first (AI_PROVIDER and its key in .env): see README.md.')
        language = i18n.WRITTEN[lang][0]
        done_file, partial = i18n.FOLDER / f'{lang}.json', i18n.FOLDER / f'{lang}.json.partial'
        source = json.loads((i18n.FOLDER / 'hi.json').read_text(encoding='utf-8'))
        have = {}
        if missing and done_file.exists():
            have = json.loads(done_file.read_text(encoding='utf-8'))
        if partial.exists():
            have.update(json.loads(partial.read_text(encoding='utf-8')))
        todo = {k: english_of(k) for k in source if k not in have}
        unknown = [k for k, v in todo.items() if not v]
        todo = {k: v for k, v in todo.items() if v}
        if not todo:
            self._finish(have, source, done_file, partial, language)
            return
        batches = (len(todo) + batch - 1) // batch
        self.stdout.write(f'{language}: {len(todo)} of {len(source)} texts to translate, in {batches} AI requests.')
        if not yes and input('This uses your AI key and costs money. Go ahead? [y/N] ').strip().lower() not in ('y', 'yes'):
            self.stdout.write('Nothing was done.')
            return
        keys, failed = list(todo), {}
        for n in range(0, len(keys), batch):
            part = keys[n:n + batch]
            ask = {str(i + 1): todo[k] for i, k in enumerate(part)}
            try:
                answer = ai.extract_json(ai.call_ai(SYSTEM.format(language=language), json.dumps(ask, ensure_ascii=False), max_tokens=16000))
            except ApiError as err:
                self.stderr.write(f'  Batch {n // batch + 1}: {err.message}. Run the command again to carry on.')
                break
            for i, k in enumerate(part):
                out = answer.get(str(i + 1)) if isinstance(answer, dict) else None
                why = problem(todo[k], out, lang)
                if why:
                    failed[k] = why
                else:
                    have[k] = out.strip()
            partial.write_text(json.dumps(have, ensure_ascii=False, indent=0, sort_keys=True) + '\n', encoding='utf-8')
            self.stdout.write(f'  {min(n + batch, len(keys))} of {len(keys)} done')
        for k, why in list(failed.items())[:10]:
            self.stderr.write(f'  Not used ({why}): {k[:70]}')
        if unknown:
            self.stderr.write(f'  {len(unknown)} names belong to dishes or ingredients no longer in Ballava, so they were left out.')
        self._finish(have, source, done_file, partial, language)

    def _finish(self, have, source, done_file, partial, language):
        left = [k for k in source if k not in have and english_of(k)]
        if left:
            self.stdout.write(self.style.WARNING(f'{len(left)} texts still to do: run the same command again to carry on.'))
            return
        words = {k: v for k, v in have.items() if k in source}
        done_file.write_text(json.dumps(words, ensure_ascii=False, indent=0, sort_keys=True) + '\n', encoding='utf-8')
        partial.unlink(missing_ok=True)
        self.stdout.write(self.style.SUCCESS(
            f'{language} is ready: {done_file}. Run the tests (pytest kitchen/tests/test_i18n.py), then npm run build and deploy. '
            'Ask someone who speaks it to read through the app first.'))
