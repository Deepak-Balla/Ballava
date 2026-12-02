"""Which dish a question asks for: 'give recipe of chicken biryani' -> 'chicken biryani'.

Chef and Recipe Studio use this to answer about exactly the dish someone named, never a recipe-book dish that only shares a
word with it: chicken biryani is not chicken curry, masala dosa is not plain dosa, and chole bhature is not just chole.
"""
import difflib
import re

from . import engine

# Words that name a kind of dish. Right next to a recipe-book name, they make it a different dish ('masala' dosa,
# chole 'bhature'), and a short message with one of them is a dish ('butter chicken', 'egg curry').
DISH_WORDS = set('''biryani biriyani briyani pulao pulav pilaf curry masala tikka korma kurma kofta kadai kadhai karahi handi makhani makhni
dopiaza pyaza tandoori kebab kabab kebabs fry fried roast manchurian chilli chili bhuna keema kheema bharta bhurji sabzi sabji subzi
tadka tarka rasam sambar sambhar kootu poriyal thoran avial kuzhambu pappu charu dosa dosai idli vada vadai uttapam paratha parotta
porotta roti chapati phulka naan kulcha puri poori bhature bhatura pakora pakoda bajji bhajji bonda samosa kachori dhokla khichdi khichri
pongal upma poha halwa kheer payasam ladoo laddu barfi jamun jalebi rasgulla rasmalai chai tea coffee lassi milkshake shake smoothie soup
shorba salad sandwich noodles pasta pizza burger cake cookies omelette omelet omlet bhaji pav chaat cutlet cutlets tikki roll rolls wrap
frankie raita chutney pickle achar thokku gravy stew bath bhath dum haleem nihari paya rogan vindaloo xacuti sukka chukka'''.split()) | {'65'}
# After a recipe-book name, these go with it as a side ('dal tadka rice'); every other dish word makes it a different dish.
SIDES = {'rice', 'roti', 'chapati', 'phulka', 'naan', 'raita', 'salad', 'papad', 'chai', 'tea', 'coffee', 'lassi', 'curd', 'pickle', 'achar'}
REGIONS = set('''hyderabadi lucknowi kolkata calcutta ambur dindigul malabar thalassery chettinad kerala andhra goan mangalorean kolhapuri
rajasthani gujarati bengali udupi mysore mumbai delhi amritsari kashmiri mughlai awadhi sindhi parsi tamil telugu madras nellore guntur
karnataka maharashtrian marathi nagpuri afghani irani'''.split())
# What a dish is often named after, last: 'butter chicken', 'chilli paneer', 'jeera rice'.
MAINS = set('chicken mutton fish prawn prawns paneer egg eggs gobi aloo dal rice mushroom keema lamb crab soya chana rajma bhindi baingan palak methi matar'.split())
# Words in ingredient names that don't make a dish different: 'leftover' dal tadka is still dal tadka.
PLAIN_WORDS = set('''all over left leftover leftovers cooked boiled plain instant fresh raw dry dried whole yesterday yesterdays purpose split
refined meal maker flattened grated beaten chunks cubes slices florets made homemade home style and with'''.split())

# Not the name of one dish ('dinner', 'something', 'high protein').
GENERIC = set('''dinner lunch breakfast snack snacks food foods dish dishes meal meals tiffin lunchbox something anything everything dessert
desserts sweet sweets curry sabzi sabji gravy starter starters side sides healthy light lighter quick protein high low calorie calories carb
carbs fibre fiber rich veg nonveg vegetarian vegan jain ideas idea menu plan plans week weekly today todays tonight tomorrow tomorrows it this
that these those one ones option options suggestion suggestions list shopping kitchen pantry diary goal goals kids kid children family
guests party festival festive fast fasting vrat vratham vratam vrata nomulu nombu upvas upvaas upavas ekadashi navratri navaratri shivratri
shivaratri karwa chauth sawan shravan sravana diwali deepavali holi sankranti ugadi onam eid ramzan ramadan christmas puja pooja prasad
prasadam naivedyam bhog s new different another other more'''.split())
# A cooking problem ('how to make rice less sticky'): that's for Bachao, not a dish.
PROBLEMS = set('''too salty sticky burnt burned burn bitter sour watery runny thick thicker thin thinner soggy mushy hard chewy lumpy lumps
curdled oily greasy bland soft softer crispy crispier crisp fluffy fluffier tastier healthier better faster quicker less fix save
rescue spoiled overcooked undercooked not stick sticks sticking smell smells break breaks breaking taste tastes'''.split())
# Words around a dish name that are not part of it.
FILLERS = set('''the a an me us my our your some recipe recipes recipie receipe recepie reciepe resipe please pls plz full complete detailed
proper easy quick quickly simple tasty best good nice perfect authentic traditional homemade home style made now step steps by procedure method
details kaise banaye banate banana banane hai ka ki ke tarika of to for want make cook prepare give tell show send share teach'''.split())
QUESTION_WORDS = set('what which why when where who how is are was were can could should would will do does did have has got need buy add list i we'.split())

_RECIPE = r'(?:recipe|recipes|recipie|receipe|recepie|reciepe|resipe)'
# (pattern, strong): a strong one is about a dish whatever the words are; a weak one ('give me ...') only when they look like food.
ASKS = [
    (re.compile(rf'\b{_RECIPE}\s+(?:of|for|to\s+make)\s+(?P<d>.+)'), True),
    (re.compile(r'\bhow\s+(?:(?:do|can|should|would|could)\s+(?:i|we|you)\s+|to\s+|i\s+)?(?:make|cook|prepare)\s+(?P<d>.+)'), True),
    (re.compile(r'\b(?:calories|calorie|kcal|nutrition)\s+(?:in|of|for)\s+(?:a\s+|an\s+|one\s+|the\s+)?(?P<d>.+)'), True),
    (re.compile(rf'^(?P<d>.+?)\s+(?:{_RECIPE}|calories|kcal|kaise\s+banaye|kaise\s+banate|banane\s+ka\s+tarika)\b'), True),
    (re.compile(r'^(?:please\s+|pls\s+)?(?:make|cook|prepare)\s+(?P<d>.+)'), False),
    (re.compile(r'^(?:please\s+|pls\s+|can\s+you\s+|could\s+you\s+)?(?:give|send|share|tell|show|teach)\s+(?:me\s+|us\s+)?(?P<d>.+)'), False),
    (re.compile(r'\bi\s+(?:want|wanna|would\s+like)\s+(?:to\s+(?:make|cook|eat|try)\s+)?(?P<d>.+)'), False),
]
_CUT = re.compile(r'\b(?:for|with|without|using|in|at|on|from|under|so|that|which|because|but|like|within|tonight|today|tomorrow)\b')


def words(text):
    return re.findall(r'[a-z0-9ऀ-ൿ]+', str(text or '').lower())


_ingredient_words = {'for': None, 'words': frozenset()}


def ingredient_words():
    """Every word in an ingredient's names (aloo, paneer, chicken...), for the ingredients as they are now."""
    if _ingredient_words['for'] is not engine.ALIASES:
        _ingredient_words.update({'for': engine.ALIASES, 'words': frozenset(w for a, _ in engine.ALIASES for w in a.split() if len(w) >= 3)})
    return _ingredient_words['words']


def _looks_like_food(ws):
    food = DISH_WORDS | MAINS | ingredient_words()
    return any(w in food for w in ws)


def _phrase(text):
    """The dish part of what came after 'recipe of' (and the like): no 'for 4 people', no 'please', no 'easy'."""
    ws = [w for w in words(_CUT.split(text)[0]) if w not in FILLERS]
    if not ws or len(ws) > 6 or ws[0] in GENERIC and len(ws) == 1:
        return None
    if all(w in GENERIC for w in ws) or any(w in PROBLEMS for w in ws) or ws[0] in QUESTION_WORDS | {'something', 'anything', 'some', 'any'}:
        return None
    return ws


def _ask(question):
    """(the dish, True when they clearly asked how to make it or for its recipe), or (None, False)."""
    q = ' '.join(words(question))
    for pattern, strong in ASKS:
        m = pattern.search(q)
        if m:
            ws = _phrase(m.group('d'))
            if ws and (strong or _looks_like_food(ws)):
                return ' '.join(ws), strong
    # Just the dish's name: 'chicken biryani', 'egg curry?', 'butter chicken'.
    ws = [w for w in words(question) if w not in FILLERS]
    if 1 <= len(ws) <= 5 and not set(ws) & (QUESTION_WORDS | PROBLEMS) and not set(ws) <= GENERIC:
        if any(w in DISH_WORDS for w in ws) or (2 <= len(ws) <= 3 and ws[-1] in MAINS and 'and' not in ws):
            return ' '.join(ws), False
    return None, False


def asked_dish(question):
    """The dish a question asks for by name, or None. 'Recipe of chicken biryani', 'how do I make masala dosa?', 'butter chicken',
    'calories in egg curry' name one. 'What can I make with paneer?', 'tiffin ideas' and 'rice is too sticky' don't."""
    return _ask(question)[0]


def asked_recipe_of(question):
    """Like asked_dish, but only when they clearly asked for a recipe or how to make it: 'how to cook rice' (not just 'rice')."""
    dish, strong = _ask(question)
    return dish if strong else None


def only_ingredients(phrase):
    """'paneer' or 'rice': ingredients, not a dish."""
    parsed = engine.parse_ingredients(phrase)
    return bool(parsed['found']) and not parsed['unknown']


def is_dish(phrase):
    """A dish, not just an ingredient: 'chicken biryani', 'butter chicken' and 'chicken 65' are; 'paneer' and 'noodles' alone aren't."""
    ws = words(phrase)
    if not ws:
        return False
    if only_ingredients(phrase):
        return len(ws) >= 2 and 'and' not in ws and (ws[-1] in MAINS or any(w in DISH_WORDS for w in ws))
    return True


def more_specific(text, start, end):
    """Do the words right next to text[start:end] (a recipe-book name) make it a different dish? 'masala' dosa, 'aloo' paratha,
    'andhra' chicken curry and chole 'bhature' do; 'leftover' dal tadka, 'spicy' egg curry and dal tadka 'rice' don't."""
    before, after = words(text[:start])[-1:], words(text[end:])[:1]
    if before and before[0] in (DISH_WORDS | REGIONS | ingredient_words()) - PLAIN_WORDS:
        return True
    return bool(after) and after[0] in DISH_WORDS - SIDES


def names_exactly(text, name):
    """Does the text name this dish ('how do I make dal tadka'), and not a longer one around it ('masala dosa' for 'dosa')?"""
    return any(not more_specific(text, m.start(), m.end())
               for m in re.finditer(rf'(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])', text))


def _same_word(a, b):
    return a == b or a.rstrip('s') == b.rstrip('s') or (len(a) > 3 and difflib.SequenceMatcher(None, a, b).ratio() >= .8)


def dish_matches(wanted, name, alt=''):
    """Is a recipe called `name` the dish they asked for? Every word they used is in its name (spelling slips forgiven):
    'Hyderabadi Chicken Dum Biryani' is a chicken biryani; 'Chicken Curry' is not."""
    want = [w for w in words(wanted) if w not in FILLERS]
    have = words(f'{name} {alt or ""}')
    return bool(want) and all(any(_same_word(w, h) for h in have) for w in want)


def simpler_dishes(wanted, recipes, names_of):
    """Recipe-book dishes that are a plainer form of the one asked for: Dosa for 'masala dosa', Punjabi Chole for 'chole bhature'."""
    want = set(words(wanted))
    out = []
    for r in recipes:
        for n in names_of(r):
            ws = set(words(n))
            if ws and ws < want:
                out.append(r)
                break
    return out
