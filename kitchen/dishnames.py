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
prasadam naivedyam bhog s new different another other more cooking baking cook bake'''.split())
# A cooking problem ('how to make rice less sticky'): that's for Bachao, not a dish.
PROBLEMS = set('''too salty sticky burnt burned burn bitter sour watery runny thick thicker thin thinner soggy mushy hard chewy lumpy lumps
curdled oily greasy bland soft softer crispy crispier crisp fluffy fluffier tastier healthier better faster quicker less fix save
rescue spoiled overcooked undercooked not stick sticks sticking smell smells break breaks breaking taste tastes'''.split())
# Words around a dish name that are not part of it.
FILLERS = set('''the a an me us my our your some recipe recipes recipie receipe recepie reciepe resipe please pls plz full complete detailed
proper easy quick quickly simple tasty best good nice perfect authentic traditional homemade home style made now step steps by procedure method
details kaise banaye banate banane hai ka ki ke tarika of to for want make cook prepare bake give tell show send share teach learn learning'''.split())
QUESTION_WORDS = set('what which why when where who how is are was were can could should would will do does did have has got need buy add list i we'.split())
# The same in Hindi, Telugu and Tamil: their words around a dish name, and words that aren't one dish ('खाना' is food).
FILLERS |= set('''मुझे मुझको हमें मेरे मेरी मेरा लिए कृपया प्लीज़ प्लीज एक आप ज़रा जरा की का के रेसिपी रेसिपि विधि तरीका बताओ बताइए बताएं बताये
सिखाओ सिखाइए నాకు మాకు దయచేసి ఒక రెసిపీ రెసిపి విధానం చెప్పండి చెప్పు నేర్పించండి కొంచెం எனக்கு எங்களுக்கு தயவுசெய்து ஒரு ரெசிபி
ரெசிப்பி செய்முறை முறை சொல்லுங்கள் சொல்லு சொல்லுங்க கொஞ்சம் mujhe muje hume meri mera'''.split())
QUESTION_WORDS |= set('क्या कौन कौनसा कौनसी कैसे कब कहाँ ఏమి ఏం ఏది ఎలా ఎప్పుడు ఏ என்ன எது எப்படி எப்போது எந்த'.split())
GENERIC |= set('''खाना खाने भोजन नाश्ता कुछ आज कल रात डिनर लंच सब्जी వంట భోజనం టిఫిన్ ఏదైనా ఈరోజు ఇవాళ రేపు కూర సమయం சமையல் சாப்பாடு
டிபன் ஏதாவது இன்று நாளை இன்னைக்கு'''.split())

_RECIPE = r'(?:recipe|recipes|recipie|receipe|recepie|reciepe|resipe)'
# (pattern, strong): a strong one is about a dish whatever the words are; a weak one ('give me ...') only when they look like food.
ASKS = [
    (re.compile(rf'\b{_RECIPE}\s+(?:of|for|to\s+make)\s+(?P<d>.+)'), True),
    (re.compile(r'\bhow\s+(?:(?:do|can|should|would|could)\s+(?:i|we|you)\s+|to\s+|i\s+)?(?:make|cook|prepare)\s+(?P<d>.+)'), True),
    (re.compile(r'\b(?:calories|calorie|kcal|nutrition)\s+(?:in|of|for)\s+(?:a\s+|an\s+|one\s+|the\s+)?(?P<d>.+)'), True),
    (re.compile(rf'^(?P<d>.+?)\s+(?:{_RECIPE}|calories|kcal|kaise\s+(?:banaye|banayen|banaen|banate|banta|banti|banau|banaun|banana|banaiye)|'
                r'banane\s+ka\s+tarika|ela\s+(?:cheyali|cheyyali|chestaru|vandali|chesukovali)|tayari\s+vidhanam|'
                r'eppadi\s+(?:seivadhu|seivathu|seyvathu|seiyalam|samaipathu|panrathu)|seimurai|seymurai)\b'), True),
    # 'can you help me (to) make bhel puri', 'guide me in making it', 'teach me to cook rasam', 'show me how to make poha'
    (re.compile(r'\b(?:help|helping|guide|assist|walk|teach|show)\s+(?:me\s+|us\s+)?(?:how\s+)?(?:to\s+|in\s+|with\s+|through\s+)?'
                r'(?:make|making|cook|cooking|prepare|preparing)\s+(?P<d>.+)'), True),
    (re.compile(r'\bwalk\s+(?:me\s+|us\s+)?through\s+(?:making\s+|cooking\s+|the\s+)?(?P<d>.+)'), True),
    (re.compile(r'\b(?:can|could|will|would)\s+you\s+(?:please\s+|pls\s+)?(?:make|cook|prepare)\s+(?P<d>.+)'), True),
    (re.compile(r'\b(?:let\s+s|lets|let\s+us|let\s+me)\s+(?:make|cook|prepare|try\s+making)\s+(?P<d>.+)'), True),
    (re.compile(r'\b(?:want|wanna|need|like|love|planning|plan)\s+to\s+(?:make|cook|prepare|bake|learn\s+(?:to\s+make\s+|how\s+to\s+make\s+)?)\s*(?P<d>.+)'), True),
    (re.compile(r'\b(?:steps|procedure|method|process|ingredients|things)\s+(?:needed\s+|required\s+)?(?:to\s+make|to\s+cook|for\s+making|of\s+making|for|of)\s+(?P<d>.+)'), True),
    # Hindi, Telugu and Tamil put the dish first: 'भेल पूरी कैसे बनाएं', 'పెసరట్టు ఎలా చేయాలి', 'பொங்கல் எப்படி செய்வது'.
    (re.compile(r'^(?P<d>.+?)\s+(?:कैसे|केसे)\s+(?:बनाएं|बनाएँ|बनाए|बनाये|बनायें|बनाते|बनती|बनता|बनाऊं|बनाऊँ|बनाऊ|बनाना|बनेगा|बनेगी|बनाओ|'
                r'बनाइए|बनाएंगे|पकाएं|पकाते|पकाना)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:(?:बनाने|पकाने)\s+)?(?:की|का)\s+(?:रेसिपी|रेसिपि|विधि|तरीका)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:रेसिपी|रेसिपि|बनाने\s+की\s+विधि)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:बनाना|बनाने)\s+(?:है|हैं|सिखाओ|सिखाइए|सिखाएं|में\s+मदद|के\s+लिए\s+मदद|का\s+तरीका)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:ఎలా|ఎట్లా)\s+(?:చేయాలి|చెయ్యాలి|చేస్తారు|చేయడం|చేసుకోవాలి|వండాలి|వండుతారు|చేయాలో|తయారు\s+చేయాలి|తయారుచేయాలి)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:చేయడం|చెయ్యడం|వండడం|తయారీ|తయారు\s+చేయడం|చేసే)\s+(?:ఎలా|విధానం)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:రెసిపీ|రెసిపి|తయారీ\s+విధానం|తయారీ)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:చేయడానికి|చెయ్యడానికి|వండడానికి|చేయడంలో)\s+(?:సహాయం|సాయం|హెల్ప్)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:எப்படி|எப்டி)\s+(?:செய்வது|செய்யலாம்|செய்வீர்கள்|செய்ய|செய்யணும்|சமைப்பது|சமைக்கலாம்|பண்றது|பண்ணுவது|தயாரிப்பது)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:செய்வது|சமைப்பது|செய்யும்|தயாரிக்கும்)\s+(?:எப்படி|முறை)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:செய்முறை|ரெசிபி|ரெசிப்பி|தயாரிப்பு\s+முறை)(?=\s|$)'), True),
    (re.compile(r'^(?P<d>.+?)\s+(?:செய்ய|சமைக்க)\s+(?:உதவி|உதவுங்கள்|உதவுங்க|உதவு|ஹெல்ப்)(?=\s|$)'), True),
    (re.compile(r'^(?:please\s+|pls\s+)?(?:make|cook|prepare)\s+(?P<d>.+)'), False),
    (re.compile(r'^(?:please\s+|pls\s+|can\s+you\s+|could\s+you\s+)?(?:give|send|share|tell|show|teach)\s+(?:me\s+|us\s+)?(?P<d>.+)'), False),
    (re.compile(r'\bi\s+(?:want|wanna|would\s+like)\s+(?:to\s+(?:make|cook|bake|eat|try)\s+)?(?P<d>.+)'), False),
]
_CUT = re.compile(r'\b(?:for|with|without|using|in|at|on|from|under|so|that|which|because|but|like|within|tonight|today|tomorrow)\b')

# Asked in any other words ("i'd love to try making bhel puri for the kids", "बच्चों के लिए भेल पूरी बनाना सिखाओ", "నాకు బేల్ పూరి చేయడం
# నేర్పించండి"): the dish is the run of other words right next to a word about making food.
MAKING = set('make making cook cooking prepare preparing bake baking recipe recipes recipie receipe recepie reciepe resipe banaye banayen '
             'banaen banate banau banaun banaiye banaao banao pakana pakane'.split())
MAKING_STARTS = ('बना', 'पका', 'रेसिपी', 'रेसिपि', 'विधि', 'చేయ', 'చెయ్య', 'చేసే', 'చేసు', 'వండ', 'తయార', 'రెసిపీ', 'రెసిపి', 'செய்',
                 'சமை', 'ரெசிப', 'தயாரி', 'cheya', 'cheyy', 'chesu', 'vanda', 'seiv', 'seiy', 'samai')
# ...but not what someone already made: 'मैंने कल दाल बनाई', 'నిన్న పప్పు వండాను', 'நேற்று சாம்பார் செய்தேன்'.
MADE = set('बनाया बनाई बनायी बनाए बनाये पकाया पकाई చేశాను చేసాను చేశాము వండాను వండాము செய்தேன் செய்தோம் சமைத்தேன் சமைத்தோம்'.split())
ASKING = FILLERS | QUESTION_WORDS | set('''can could would will shall you u kindly help helping guide assist walk through teach show tell let lets s d ll ve re m t
i im we how do does want wanna need like love try trying learn some any way ways also again just really please chef ballava yaar ji batao
bata sikhao sikha sakte sakti sakta kya naaku naku enakku nerpinchandi cheppandi sollunga amazing delicious yummy awesome great lovely
yesterday today tonight tomorrow आप मुझे मुझको हमें मैं मैंने हम हमने तुम मुझसे कृपया जरा बताओ बताइए सिखाओ सिखाइए सिखा मदद करो करें
करिए सकते सकती सकता हैं है ना क्या आज कल रात చెప్పండి చెప్పు నేర్పించండి నేర్పు సహాయం చేయండి నాకు మాకు నేను మేము నా మా దయచేసి
మీరు ఎలా ఈరోజు ఇవాళ రేపు నిన్న எனக்கு எங்களுக்கு நான் நாங்க நாங்கள் என் தயவுசெய்து நீங்க நீங்கள் சொல்லுங்க சொல்லுங்கள்
கத்துக்கொடுங்க உதவி எப்படி இன்று நாளை நேற்று இன்னைக்கு'''.split())
JOINING = {'ki', 'ka', 'ke', 'की', 'का', 'के'}  # 'dal ki khichdi', 'aloo ka paratha': part of the name
# 'के लिए', 'కోసం', '-க்காக' (for): the words before them are who it's for, not the dish.
FOR_WHOM = set('लिए liye mein में se से ko को par पर saath साथ kosam కోసం తో లో உடன் ஓட'.split())
FOR_WHOM_ENDS = ('కోసం', 'కి', 'కు', 'க்காக', 'க்கு')
# Between a making word and the dish: 'cook me some poha', 'teach me making of thepla', 'make an amazing gongura pachadi'.
SOFT = set('''the a an of some me us my our one easy quick simple tasty best good nice perfect authentic traditional homemade proper full
complete detailed amazing delicious yummy awesome great lovely एक ఒక ஒரு'''.split())
# Asking for ideas or about amounts and times, not for a dish: 'what should I make', 'how long to cook rice', 'आज क्या बनाऊं'.
NOT_A_DISH = set('''what whats which why when where long much many kitna kitni kitne kab kyun kaun konsa कितना कितनी कितने कब क्यों कौन
कौनसा ఏం ఏమి ఏంటి ఏది ఎంత ఎన్ని ఎప్పుడు ఎందుకు என்ன எது எவ்வளவு எத்தனை எப்போது ஏன்'''.split())
# Made, but not food: 'make me happy', 'make sure', 'make a video'.
NOT_FOOD = set('''happy sad proud sure time sense money mistake mistakes mess video videos note notes call calls order orders bed change changes
plan plans list lists friends fun laugh smile noise progress decision effort space room difference reservation booking appointment payment
account profile password cooking baking cook bake better faster easier life work job'''.split())


def for_whom(w):
    return w in FOR_WHOM or (len(w) > 4 and w.endswith(FOR_WHOM_ENDS) and not w.startswith(MAKING_STARTS))


def _in_any_words(question):
    """The dish in a request for help making it, whatever the words around it. None when there's no clear dish."""
    ws = words(question)
    n = len(ws)

    def making(k):
        w = ws[k]
        if w in ('banana', 'banane'):  # Hindi 'to make' ('bhel puri banana sikhao'), not the fruit ('banana bread')
            return k + 1 == n or ws[k + 1] in ASKING
        return w not in MADE and (w in MAKING or w.startswith(MAKING_STARTS))

    makes = [making(k) for k in range(n)]
    if not any(makes) or any(w in NOT_A_DISH for w in ws) or 'kya' in ws[1:] or 'क्या' in ws[1:]:  # 'क्या' first: a yes/no question
        return None

    def next_to_making(k, step):
        k += step
        while 0 <= k < n and ws[k] in SOFT:
            k += step
        return 0 <= k < n and makes[k]

    k = 0
    while k < n:
        if makes[k] or ws[k] in ASKING or for_whom(ws[k]) or _CUT.fullmatch(ws[k]):
            k += 1
            continue
        start = k
        while k < n and not (makes[k] or for_whom(ws[k]) or _CUT.fullmatch(ws[k])) and (
                ws[k] not in ASKING or ws[k] in JOINING and k + 1 < n and not makes[k + 1] and ws[k + 1] not in ASKING and not for_whom(ws[k + 1])):
            k += 1
        run = ws[start:k]
        if (k == n or not for_whom(ws[k])) and (next_to_making(start, -1) or next_to_making(k - 1, 1)):
            phrase = _phrase(' '.join(run))
            return phrase if phrase and not set(phrase) & NOT_FOOD else None
    return None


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
    parts, part = [], []
    for w in words(_CUT.split(text)[0]):
        if for_whom(w):
            parts, part = parts + [part], []
        elif w in ('i', 'im', 'we', 'he', 'she', 'they') and part:
            break  # 'bhel puri i m hosting'
        else:
            part.append(w)
    ws = [w for w in ([p for p in parts + [part] if p] or [[]])[-1] if w not in FILLERS]
    if not ws or len(ws) > 6 or ws[0] in GENERIC and len(ws) == 1:
        return None
    if all(w in GENERIC for w in ws) or any(w in PROBLEMS for w in ws) or ws[0] in QUESTION_WORDS | {'something', 'anything', 'some', 'any'}:
        return None
    if ws[0] in {'it', 'this', 'that', 'these', 'those', 'them', 'one', 'dinner', 'lunch', 'breakfast'}:
        return None  # 'can you make it spicier', 'help me make dinner quickly': not a dish
    return ws


def _ask(question):
    """(the dish, True when they clearly asked how to make it or for its recipe), or (None, False)."""
    parts = [p for p in re.split(r'[,;!?।\n]+|\.(?!\d)', str(question or '')) if words(p)]
    for part in parts:
        q = ' '.join(words(part))
        for pattern, strong in ASKS:
            m = pattern.search(q)
            if m:
                ws = _phrase(m.group('d'))
                if ws and (strong or _looks_like_food(ws)):
                    return ' '.join(ws), strong
    for part in parts:
        ws = _in_any_words(part)
        if ws:
            return ' '.join(ws), True
    # Just the dish's name: 'chicken biryani', 'egg curry?', 'butter chicken'.
    ws = [w for w in words(question) if w not in FILLERS]
    if 1 <= len(ws) <= 5 and not set(ws) & (QUESTION_WORDS | PROBLEMS) and not set(ws) <= GENERIC:
        if any(w in DISH_WORDS for w in ws) or (2 <= len(ws) <= 3 and ws[-1] in MAINS and 'and' not in ws):
            return ' '.join(ws), False
    return None, False


def one_dish(name):
    """Is this the name of one dish ('bhel puri'), not 'dinner', 'something quick' or 'how long'?"""
    return bool(_phrase(str(name or ''))) and is_dish(name)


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
               for m in re.finditer(rf'(?<![a-z0-9{engine.INDIC}]){re.escape(name)}(?![a-z0-9{engine.INDIC}])', text))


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
