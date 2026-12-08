"""Real-browser test of the app without an account: open Chrome on a phone-sized screen and use it like a person.
Run: pytest -m e2e   (screenshots go to test-screenshots/)"""
import re

import pytest
from playwright.sync_api import expect

from .e2e_helpers import FAKE_VOICE, PHOTO, WIDE, browser, device, errors, no_sideways_scroll, open_chef, site, snap, tab, more  # noqa: F401

pytestmark = pytest.mark.e2e


@pytest.fixture(scope='module')
def page(device, site):
    p = device()
    p.goto(site)
    return p


def test_first_visit_shows_the_welcome_screen(page):
    page.get_by_role('button', name='Continue without an account').click()
    page.get_by_text('Cooks with you today. For you tomorrow.').wait_for()
    snap(page, '01-welcome')


def test_add_ingredients_by_typing_in_hindi_and_english(page):
    page.get_by_role('button', name='Add what I have').click()
    page.get_by_label('Add ingredients').fill('2 tamatar, pyaz, anda, hari mirch, dahi, leftover chawal, mysteryfruit, brocoli')
    page.get_by_role('button', name='Add', exact=True).click()
    page.get_by_text(re.compile("Mysteryfruit is new to Ballava")).wait_for()  # not in the list, but it's still added
    for name in ['Tomato', 'Onion', 'Eggs', 'Green chilli', 'Curd', 'Leftover rice', 'Broccoli']:
        page.locator('.pantry-list .p-name', has_text=name).first.wait_for()
    page.locator('.pantry-list .p-name', has_text='Mysteryfruit').get_by_text('your own').wait_for()
    page.locator('.pantry-list li', has_text='Mysteryfruit').get_by_role('button', name='Remove Mysteryfruit').click()
    page.get_by_role('button', name='+ Masala box').click()
    page.get_by_text(re.compile('Added 8 items from Masala box')).wait_for()
    snap(page, '02-kitchen')


def test_leftover_rice_can_be_adjusted(page):
    row = page.locator('.pantry-list li', has_text='Leftover rice')
    row.get_by_text('1 day left').wait_for()
    row.get_by_role('button', name=re.compile('One day less')).click()
    row.get_by_text('Use today').wait_for()


def test_photo_of_the_fridge_adds_items_in_the_kitchen_and_in_chef(page, monkeypatch):
    from kitchen import ai
    monkeypatch.setattr(ai, 'scan_photo', lambda image, media_type='image/jpeg': ['Tomato', 'Paneer', 'dragon fruit'])
    tab(page, 'Kitchen')
    page.get_by_role('button', name='Add items from a photo').click()
    page.get_by_role('menuitem', name='📸 Take a photo').wait_for()
    page.locator('input[aria-label="Choose a photo of your kitchen"]').set_input_files(PHOTO)
    card = page.locator('.scan-result')
    card.get_by_text(re.compile('Added Paneer, Dragon fruit to your kitchen')).wait_for()
    card.get_by_text(re.compile('Already in your kitchen: Tomato')).wait_for()
    card.get_by_text(re.compile("Dragon fruit is new to Ballava, so recipes don't count it yet")).wait_for()
    page.locator('.pantry-list .p-name', has_text='Paneer').wait_for()
    page.locator('.pantry-list .p-name', has_text='Dragon fruit').wait_for()  # what the AI saw goes in, even if Ballava doesn't know it
    snap(page, '02b-kitchen-photo')
    card.get_by_role('button', name='Undo').click()
    expect(page.locator('.pantry-list .p-name', has_text='Paneer')).to_have_count(0)
    expect(page.locator('.pantry-list .p-name', has_text='Dragon fruit')).to_have_count(0)

    open_chef(page)
    chef = page.get_by_role('dialog', name='Ballava Chef')
    chef.get_by_role('button', name='Add items from a photo').click()
    chef.locator('input[aria-label="Choose a photo of your kitchen"]').set_input_files(PHOTO)
    answer = chef.locator('.bubble.bot', has_text='I added Paneer, Dragon fruit to your kitchen')
    answer.wait_for()
    answer.get_by_role('button', name=re.compile('Undo')).click()
    answer.get_by_role('button', name='↩ Removed again').wait_for()
    tab(page, 'Ballava Chef')
    expect(page.locator('.pantry-list .p-name', has_text='Paneer')).to_have_count(0)


def test_hands_free_cooking_by_voice(device, site):
    p = device()
    p.add_init_script(FAKE_VOICE)
    p.goto(site)
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    p.goto(site + '#/recipe/dal_tadka')
    p.get_by_role('button', name='Start cooking').click()
    p.get_by_label(re.compile('Hands-free')).check()
    p.locator('.voice-status.listening').wait_for()
    p.wait_for_timeout(1400)  # let "Hands-free is on" finish
    chef = lambda text: p.locator('.voice-talk .said.chef', has_text=text).last.wait_for()  # noqa: E731  (what Chef said, on screen)
    assert 'Shall I listen for the whistles?' in p.evaluate('window.__spoken'), 'a cooker step: Chef offers to count the whistles'

    say = lambda text: p.evaluate('t => window.__say(t)', text)  # noqa: E731
    say('next')
    p.get_by_text('Step 2 of').wait_for()
    assert any(s.startswith('Step 2.') for s in p.evaluate('window.__spoken')), 'the new step is read aloud: hands-free is eyes-free'
    say('and then you can add it back into the pan')  # a long sentence (or our own voice) is not a command
    p.wait_for_timeout(200)
    expect(p.get_by_text('Step 2 of')).to_be_visible()
    say('go back')
    p.get_by_text('Step 1 of').wait_for()
    p.wait_for_timeout(1400)
    say('timer 2 minutes')
    p.locator('.timer', has_text='2 min').wait_for()
    say('whistle')
    chef('Whistle 1 of 4.')
    say('done')
    chef('There are 5 more steps to go.')
    p.locator('.voice-talk .said.you', has_text='“done”').wait_for()  # the conversation, on screen

    # Steps by number, any length of timer, and questions answered from the recipe (no AI here).
    spoken = lambda: p.evaluate('window.__spoken')  # noqa: E731
    p.wait_for_timeout(1400)
    say('go to step 4')
    p.get_by_text('Step 4 of').wait_for()
    p.wait_for_timeout(1400)
    say('timer one and a half minutes')
    p.locator('.timer', has_text='1 min 30 s').wait_for()
    p.wait_for_timeout(1400)
    say('how much time is left')
    chef('seconds left.')
    assert re.fullmatch(r'2 min, 1 minute \d+ seconds\. 1 min 30 s, 1 minute \d+ seconds left\.', spoken()[-1]), spoken()[-1]
    p.wait_for_timeout(1400)
    say('stop the timers')
    expect(p.locator('.timer')).to_have_count(0)
    p.wait_for_timeout(1400)
    say('how much dal')
    chef('Use 3/4 cup toor dal')
    assert spoken()[-1] == 'Use 3/4 cup toor dal or moong dal or masoor dal.'
    p.wait_for_timeout(1400)
    say('chef what comes next')
    chef('Next is step 5')
    expect(p.get_by_text('Step 4 of')).to_be_visible()  # a question about the next step doesn't move you there
    p.wait_for_timeout(1400)
    say('is it done')
    chef('needs the AI')
    assert 'needs the AI' in spoken()[-1], 'no AI here, so it says so'

    # Chef offers what a step needs, and a plain yes or no answers it.
    p.wait_for_timeout(1400)
    say('go to step 5')
    p.get_by_text('Step 5 of').wait_for()
    assert spoken()[-1] == 'Shall I start a timer for 5 minutes?', spoken()[-2:]
    p.wait_for_timeout(1400)
    say('no')
    chef('Okay.')
    expect(p.locator('.timer')).to_have_count(0)
    p.wait_for_timeout(1400)
    say('read it again')  # the step again, and the offer again
    p.wait_for_function("() => window.__spoken.at(-1) === 'Shall I start a timer for 5 minutes?'")
    p.wait_for_timeout(1400)
    say('haan')
    p.locator('.timer', has_text='Step 5').wait_for()
    assert spoken()[-1] == 'Timer started for 5 minutes.'
    snap(p, '07b-hands-free')
    p.context.close()


HANDS_FREE_IN = {  # language: (its button, next, back, a 5-minute timer, go to step 4, how much dal, what's next, stop the timer, help)
    'te': ('తెలుగు', 'తరువాత', 'వెనక్కి', 'ఐదు నిమిషాల టైమర్ పెట్టు', 'దశ 4', 'పప్పు ఎంత వేయాలి', 'తరువాత ఏమిటి', 'టైమర్ ఆపు', 'సహాయం'),
    'hi': ('हिन्दी', 'अगला', 'पीछे', '5 मिनट का टाइमर लगाओ', 'स्टेप 4 पर जाओ', 'दाल कितनी डालूं', 'आगे क्या है', 'टाइमर बंद करो', 'मदद'),
    'ta': ('தமிழ்', 'அடுத்து', 'பின்னால்', 'ஐந்து நிமிட டைமர் வை', 'படி 4', 'பருப்பு எவ்வளவு போடணும்', 'அடுத்து என்ன', 'டைமர் நிறுத்து', 'உதவி'),
}


def test_hands_free_in_telugu_hindi_and_tamil(device, site):
    """With the app in Telugu, Hindi or Tamil, hands-free listens in that language and understands its words, not only English ones."""
    from kitchen import i18n
    from .test_i18n import HELP
    p = device()
    p.add_init_script(FAKE_VOICE)
    p.goto(site)
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    say = lambda text: (p.wait_for_timeout(1400), p.evaluate('t => window.__say(t)', text))  # noqa: E731  (after we stop talking)
    spoken = lambda: p.evaluate('window.__spoken')  # noqa: E731
    for lang, (button, nxt, back, timer, step4, dal, whats_next, stop, help_) in HANDS_FREE_IN.items():
        w = i18n.words(lang)
        at_step = lambda n: p.locator('.step-num', has_text=w['Step {n} of {of}'].format(n=n, of=6)).wait_for()  # noqa: E731
        p.goto(site + '#/more')
        p.get_by_role('button', name=button).click()
        p.goto(site + '#/recipe/dal_tadka')
        p.get_by_role('button', name=w['Start cooking']).click()
        p.get_by_label(w['🎤 Hands-free: just talk to Chef while you cook']).check()
        p.locator('.voice-status.listening').wait_for()
        assert p.evaluate('window.__rec.lang') == f'{lang}-IN', 'it listens in the app language'
        assert w['Hands-free is on. Just talk to me while you cook.'] in spoken()

        say(nxt)
        at_step(2)
        say(back)
        at_step(1)
        say(timer)
        p.locator('.timer', has_text=w['{n} min'].format(n=5)).wait_for()
        say(step4)
        at_step(4)
        say(dal)  # a question: answered from the recipe, in the app language
        p.locator('.said.chef', has_text=w['i:toor_dal']).last.wait_for()
        say(whats_next)
        p.locator('.said.chef', has_text=w['Next is step {n}: {text}'].split('{text}')[0].format(n=5)).last.wait_for()
        at_step(4)
        say(stop)
        expect(p.locator('.timer')).to_have_count(0)
        say(help_)
        p.wait_for_function('t => window.__spoken.at(-1) === t', arg=w[HELP])
    snap(p, '07c-hands-free-tamil')
    p.context.close()


def test_home_suggests_dishes_and_flags_leftovers(page):
    tab(page, 'Cook')
    page.locator('.soon-banner').first.wait_for()
    expect(page.locator('.dish-title', has_text='Curd Rice').first).to_be_visible()
    expect(page.locator('.dish-title', has_text='Masala Omelette').first).to_be_visible()
    snap(page, '03-home')
    card = page.locator('.dish-card').first
    card.evaluate("c => c.scrollIntoView({ block: 'center' })")
    expect(card.locator('.dish-photo img')).to_have_js_property('complete', True)
    assert card.locator('.dish-photo img').evaluate('i => i.naturalWidth') == 480, 'a real photo on the card'
    snap(page, '03b-home-dishes')


def test_veg_filter_hides_egg_dishes(page):
    page.get_by_role('button', name='Veg only').click()
    expect(page.locator('.dish-title', has_text=re.compile('Omelette|Egg'))).to_have_count(0)
    expect(page.locator('.dish-title').first).to_be_visible()
    page.get_by_role('button', name='Veg only').click()
    expect(page.locator('.dish-title', has_text='Masala Omelette').first).to_be_visible()


def test_recipe_page_shows_have_and_missing(page):
    page.locator('.dish-card', has_text='Curd Rice').first.click()
    page.get_by_role('heading', name=re.compile('Curd Rice')).wait_for()
    page.get_by_text(re.compile('Food safety')).wait_for()
    assert page.locator('.ing-list li.have').count() >= 2
    expect(page.locator('.photo-credit')).to_contain_text('Wikimedia Commons')  # who took the photo, and its licence
    snap(page, '04-recipe')


def test_missing_items_go_to_the_shopping_list(page, site):
    page.goto(site + '#/recipe/palak_paneer')
    page.get_by_role('button', name=re.compile('missing to shopping list')).click()
    page.get_by_text(re.compile('to your shopping list')).wait_for()
    tab(page, 'List')
    page.get_by_role('heading', name='Shopping list').wait_for()
    page.locator('.shop-list li', has_text='Spinach').wait_for()
    wa = page.get_by_role('link', name='Share list on WhatsApp').get_attribute('href')
    assert wa.startswith('https://wa.me/?text=Ballava%20shopping%20list')
    # Order online: each item opens the family's grocery app already searched (in English, whatever the app's language)
    expect(page.get_by_role('link', name=re.compile('Find Spinach on'))).to_have_count(0)
    page.get_by_role('group', name='Order from').get_by_role('button', name='Blinkit').click()
    find = page.get_by_role('link', name='Find Spinach on Blinkit')
    assert find.get_attribute('href') == 'https://blinkit.com/s/?q=Spinach' and find.get_attribute('target') == '_blank'
    page.get_by_role('group', name='Order from').get_by_role('button', name='Zepto').click()
    assert page.get_by_role('link', name='Find Spinach on Zepto').get_attribute('href') == 'https://www.zepto.com/search?query=Spinach'
    page.get_by_role('group', name='Order from').get_by_role('button', name='BigBasket').click()
    assert page.get_by_role('link', name='Find Spinach on BigBasket').get_attribute('href') == 'https://www.bigbasket.com/ps/?q=Spinach'
    page.reload()
    page.get_by_role('link', name='Find Spinach on BigBasket').wait_for()  # the choice is remembered
    page.locator('.shop-list li', has_text='Spinach').get_by_role('checkbox').check()
    page.get_by_role('button', name=re.compile('I bought the ticked items')).click()
    page.get_by_text(re.compile('Moved 1 item')).wait_for()
    snap(page, '05-shopping')


def test_cook_mode_steps_timer_whistles_bachao_finish(page, site):
    page.goto(site + '#/recipe/dal_tadka')
    page.get_by_role('button', name='Start cooking').click()
    page.get_by_text('Step 1 of 6').wait_for()
    for _ in range(4):
        page.get_by_role('button', name='I heard a whistle (+1)').click()
    alarm = page.get_by_role('alertdialog', name='Whistles done')
    expect(alarm).to_contain_text('4 whistles! Turn off the stove.')
    snap(page, '06-cook-whistle')
    alarm.get_by_role('button', name='✓ Stove is off').click()  # it rings until someone says so
    expect(alarm).to_have_count(0)
    page.get_by_role('button', name='Next ›').click()
    page.get_by_role('button', name='Next ›').click()
    page.get_by_text('Step 3 of 6').wait_for()
    page.get_by_role('button', name=re.compile('Start 1-minute timer')).click()
    page.locator('.timer').get_by_text(re.compile(r'0:5\d|1:00')).wait_for()
    page.get_by_role('button', name=re.compile('Bachao!')).click()
    page.get_by_placeholder(re.compile('Search')).fill('salty')
    page.get_by_role('button', name='Too much salt').click()
    page.get_by_text(re.compile('Myth check')).wait_for()
    snap(page, '08-bachao')
    page.get_by_role('button', name='Close').click()
    for _ in range(3):
        page.get_by_role('button', name='Next ›').click()
    page.get_by_role('button', name='Done cooking ✓').click()
    page.get_by_role('radio', name='5 stars').click()
    page.get_by_role('button', name='Save and finish').click()
    page.locator('.stats').get_by_text('meals cooked').wait_for()
    assert page.locator('.stats b').first.inner_text() == '1'


def test_jain_vegetarian_member_changes_suggestions(page):
    more(page, 'Family')
    page.get_by_placeholder('e.g. Amma', exact=True).fill('Amma')
    page.locator('select').first.select_option('veg')
    page.get_by_label('Jain').check()
    page.get_by_role('button', name='Add member').click()
    page.get_by_text(re.compile('Added Amma')).wait_for()
    tab(page, 'Cook')
    page.get_by_text(re.compile('suit everyone in your family')).wait_for()
    expect(page.locator('.dish-title', has_text=re.compile('Egg|Omelette|Chicken'))).to_have_count(0)
    expect(page.locator('.dish-title').first).to_be_visible()


def test_ai_chef_explains_it_is_switched_off(page):
    page.get_by_role('button', name='✨ Recipe Studio').click()
    page.get_by_text('Recipe Studio needs AI').wait_for()
    page.get_by_text(re.compile('AI_PROVIDER')).wait_for()


def test_ai_is_in_the_navigation_on_every_tab(page):
    for name in ['Cook', 'Plan', 'Kitchen', 'List', 'Dashboard', 'More']:
        tab(page, name)
        open_chef(page)
        page.get_by_text('AI is off · quick answers').wait_for()
        tab(page, 'Ballava Chef')  # the same button closes it again
        expect(page.get_by_role('dialog', name='Ballava Chef')).to_have_count(0)
    tab(page, 'Cook')
    open_chef(page)
    page.get_by_role('button', name='New chat').click()
    page.get_by_label('Your question').fill('How many calories in dal tadka?')
    page.get_by_role('button', name='Send').click()
    page.locator('.bubble.bot', has_text='kcal per serving').wait_for()
    page.get_by_label('Your question').fill('How do I make chole?')
    page.get_by_role('button', name='Send').click()
    card = page.locator('.chat-dish', has_text='Punjabi Chole')
    card.get_by_text(re.compile('Missing \\d+:')).wait_for()
    snap(page, '09-ai-window')
    card.get_by_role('button', name='🛒 Add missing').click()
    card.get_by_role('button', name='✓ On your list').wait_for()


def test_a_dish_not_in_the_book_shows_a_real_photo_of_it(device, site, monkeypatch, settings):
    """Chef's AI recipe for bhel puri (not in the recipe book) shows a real, credited photo of bhel puri, never a drawing.
    The AI and the photo sites are stand-ins."""
    from kitchen import ai, webphotos
    from .test_chef_accuracy import BHEL_PURI
    from .test_photos import jpeg
    from .test_webphotos import BHEL_PURI_ON_COMMONS, FakeWeb
    settings.DISH_PHOTO_SEARCH = True
    web = FakeWeb(commons=BHEL_PURI_ON_COMMONS, photos={'https://img.test/bhel.jpg': jpeg()})
    monkeypatch.setattr(webphotos, '_get', web)
    monkeypatch.setattr(ai, 'ai_key', lambda: 'test-key')
    monkeypatch.setattr(ai, 'chat', lambda question, context, history=(): {
        'reply': "Here's Bhel Puri, the kids will love it.", 'asked': 'Bhel Puri', 'recipe': BHEL_PURI, 'dishes': []})
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    open_chef(p)
    p.get_by_label('Your question').fill('my kids are begging for bhel puri tonight')
    p.get_by_role('button', name='Send').click()
    card = p.locator('.chat-dish', has_text='Bhel Puri')
    expect(card.locator('.dish-photo img')).to_have_attribute('src', re.compile(r'^photos/web/[0-9a-f]{20}-small\.webp\?v=\d+$'))
    p.wait_for_function("() => document.querySelector('.chat-dish .dish-photo img')?.naturalWidth === 480")  # it really loads
    snap(p, '45-chef-new-dish-photo')
    card.get_by_role('button', name='Open recipe').click()
    expect(p.locator('.dish-photo.hero img')).to_have_attribute('src', re.compile(r'^photos/web/[0-9a-f]{20}-large\.webp\?v=\d+$'))
    expect(p.locator('.photo-credit')).to_contain_text('Photo: Asha · CC BY-SA 4.0 · Wikimedia Commons')
    assert web.downloads == ['https://img.test/bhel.jpg'], 'found once, then served by Ballava itself'


def test_every_chat_is_kept(page):
    page.get_by_role('button', name=re.compile('Your chats')).click()
    page.locator('.chat-list-item', has_text='How many calories in dal tadka?').wait_for()
    page.get_by_role('button', name='New chat').click()
    page.get_by_text("I'm Ballava Chef").wait_for()
    page.locator('.recent-chat', has_text='How many calories').wait_for()  # recent chats, right there in a new chat
    page.get_by_role('button', name=re.compile('Your chats')).click()
    page.locator('.chat-list-open', has_text='How many calories').click()
    page.locator('.bubble.me', has_text='How do I make chole?').wait_for()
    page.locator('.chat-dish', has_text='Dal Tadka').get_by_role('button', name='Open recipe').click()
    page.get_by_role('heading', name=re.compile('Dal Tadka')).wait_for()
    expect(page.get_by_role('dialog', name='Ballava Chef')).to_have_count(0), 'opening a dish closes the chat'


def test_recipe_shows_calories_and_can_be_saved(page):
    page.locator('.nutrition .nutri-kcal').wait_for()
    expect(page.locator('.ing-list .line-kcal').first).to_be_visible()
    page.get_by_role('button', name='Save Dal Tadka').click()
    page.get_by_text(re.compile('Saved Dal Tadka')).wait_for()
    snap(page, '10-recipe-nutrition')
    page.goto(page.url.split('#')[0] + '#/recipe/kanda_poha')
    page.get_by_role('button', name='Save Kanda Poha').click()
    tab(page, 'Cook')
    page.locator('.saved-tile', has_text='Kanda Poha').wait_for()
    expect(page.locator('.saved-tile', has_text='Dal Tadka')).to_have_count(0), 'cooked today, so not suggested again yet'
    more(page, 'Saved dishes')
    page.locator('.dish-title', has_text='Dal Tadka').wait_for()
    page.get_by_text('Made today').wait_for()
    snap(page, '11-saved')
    page.get_by_role('button', name='Remove Dal Tadka from saved dishes').click()
    page.get_by_role('button', name='Remove Kanda Poha from saved dishes').click()
    page.get_by_text('Nothing saved yet').wait_for()


def test_dashboard_greets_you_by_name(page):
    tab(page, 'Dashboard')
    page.get_by_role('heading', name=re.compile('^Good (morning|afternoon|evening)|^Hello')).wait_for()
    page.get_by_role('button', name='What should I call you?').click()
    page.get_by_label('Your name').fill('Deepak')
    page.get_by_role('button', name='Save', exact=True).click()
    page.get_by_role('heading', name=re.compile(', Deepak')).wait_for()
    page.locator('.quick-card').get_by_role('button', name=re.compile('What can I cook')).wait_for()
    open_chef(page)
    page.get_by_role('button', name='New chat').click()
    page.get_by_text("Hi Deepak! I'm Ballava Chef").wait_for()
    tab(page, 'Ballava Chef')


def test_the_app_opens_on_the_dashboard(page):
    page.goto(page.url.split('#')[0])
    page.get_by_role('heading', name=re.compile(', Deepak')).wait_for()
    expect(page.get_by_role('navigation', name='Main').get_by_role('button', name='Dashboard', exact=True)).to_have_class(re.compile('active'))


def test_chef_plans_my_day_into_the_plan(page):
    tab(page, 'Dashboard')
    open_chef(page)
    chef = page.get_by_role('dialog', name='Ballava Chef')
    chef.get_by_role('button', name='New chat').click()
    chef.get_by_role('button', name='Plan my day', exact=True).click()
    card = chef.locator('.chat-plan')
    card.wait_for()
    dishes = card.locator('.chat-plan-row span:nth-child(2)').all_inner_texts()
    assert len(dishes) == 3, dishes
    card.get_by_role('button', name='📅 Add to my plan').click()
    card.get_by_role('button', name='✓ In your plan').wait_for()
    snap(page, '13-chef-plan')
    card.get_by_role('button', name='Open Plan').click()
    today = page.locator('.plan-day').first
    for name in dishes:
        today.locator('.plan-dish', has_text=name).wait_for()


def test_settings_change_the_look_and_stay(page):
    more(page, 'Settings')
    page.get_by_role('button', name='🌙 Dark').click()
    assert page.evaluate('document.documentElement.dataset.theme') == 'dark'
    assert page.evaluate('getComputedStyle(document.body).backgroundColor') == 'rgb(22, 18, 15)'
    page.get_by_role('button', name='Curry leaf').click()
    page.get_by_role('button', name='Large', exact=True).click()
    assert page.evaluate('getComputedStyle(document.documentElement).fontSize') == '17.92px'
    page.get_by_label('Show calories').uncheck()
    snap(page, '14-settings-dark')
    tab(page, 'Cook')
    page.locator('.dish-card').first.wait_for()
    expect(page.locator('.dish-card .kcal').first).to_be_hidden()
    snap(page, '15-cook-dark-green')
    page.reload()
    page.locator('.dish-card, .dash-hello').first.wait_for()
    assert page.evaluate('[document.documentElement.dataset.theme, document.documentElement.dataset.accent]') == ['dark', 'leaf'], 'kept'
    more(page, 'Settings')
    page.get_by_role('button', name='Reset settings').click()
    assert page.evaluate('document.documentElement.dataset.theme') == 'system'
    expect(page.get_by_label('Show calories')).to_be_checked()


def test_dashboard_shows_calories_and_meals(page):
    tab(page, 'Dashboard')
    page.locator('.goal-ring').wait_for()
    page.locator('.meal-table tr', has_text='Dal Tadka').first.wait_for()
    page.get_by_role('button', name=re.compile('Daily goal')).click()
    page.get_by_label('Daily calorie goal per person').fill('1500')
    page.get_by_role('button', name='Save', exact=True).click()
    page.get_by_text('of 1,500 kcal').wait_for()
    page.get_by_role('button', name='30 days').click()
    expect(page.locator('.kcal-col')).to_have_count(30)
    snap(page, '12-dashboard')


def test_calories_and_the_light_filter(page):
    tab(page, 'Cook')
    page.get_by_role('button', name='Light (≤400 kcal)').click()
    expect(page.locator('.dish-card .kcal').first).to_be_visible()
    for text in page.locator('.dish-card .kcal').all_inner_texts():
        assert int(text.split()[0]) <= 400, text
    page.get_by_role('button', name='Light (≤400 kcal)').click()


def test_computer_screens_use_the_width(device, site):
    p = device(WIDE)
    p.goto(site)
    p.locator('.login-perks').wait_for()  # sign-in: the story on the left, the forms on the right
    snap(p, '40-desktop-login')
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    p.get_by_text('Cook now').wait_for()
    nav = p.get_by_role('navigation', name='Main').bounding_box()
    assert nav['x'] == 0 and nav['height'] > 800 and nav['width'] < 300, f'a sidebar on the left: {nav}'
    p.locator('.dish-card').nth(3).wait_for()
    columns = p.evaluate("getComputedStyle(document.querySelector('.dish-list')).gridTemplateColumns.split(' ').length")
    assert columns >= 2, columns
    snap(p, '41-desktop-cook')
    tab(p, 'Dashboard')
    p.locator('.hub-grid .quick-card').wait_for()
    snap(p, '42-desktop-dashboard')
    no_sideways_scroll(p, 'desktop dashboard')
    p.goto(site + '#/recipe/dal_tadka')
    left, right = p.locator('.recipe-left').bounding_box(), p.locator('.recipe-right').bounding_box()
    assert right['x'] > left['x'] + left['width'] - 1, 'ingredients and steps sit beside the details'
    tab(p, 'Ballava Chef')
    p.get_by_role('dialog', name='Ballava Chef').wait_for()
    panel = p.locator('.sheet-inner.assistant').bounding_box()
    assert panel['x'] + panel['width'] >= 1439 and panel['height'] >= 890, f'Chef is docked on the right: {panel}'
    main = p.locator('main').bounding_box()
    assert main['x'] + main['width'] <= panel['x'] + 1, 'the page makes room for Chef instead of hiding under it'
    snap(p, '43-desktop-recipe-chef')
    no_sideways_scroll(p, 'desktop recipe with Chef')
    p.context.close()


def test_data_survives_a_reload(page):
    page.reload()
    tab(page, 'Kitchen')
    page.locator('.pantry-list .p-name', has_text='Tomato').wait_for()


def test_no_javascript_errors(errors):
    assert errors == []
