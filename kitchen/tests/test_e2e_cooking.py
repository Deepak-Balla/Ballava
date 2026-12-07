"""Real-browser test of Cook mode with the AI on: "is it done?" from the camera, and hands-free in your own words.
Chrome gets a pretend camera, and the AI is a stand-in.   Run: pytest -m e2e"""
import os
import re

import pytest
from playwright.sync_api import expect

from kitchen import ai
from .e2e_helpers import FAKE_VOICE, PHOTO, device, errors, no_sideways_scroll, site, snap  # noqa: F401

pytestmark = pytest.mark.e2e
NOT_YET = {'verdict': 'not_yet', 'say': 'Light golden at the edges. Keep frying on medium and stir.', 'minutes': 2, 'heat': 'lower'}
READY = {'verdict': 'ready', 'say': 'Deep golden and soft. Add the tomatoes now.', 'minutes': None, 'heat': None}


@pytest.fixture(scope='module')
def browser():
    """Chrome with a pretend camera (a moving test picture) that it may use without asking."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel=os.environ.get('PW_CHANNEL') or None,
                               args=['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'])
        yield b
        b.close()


@pytest.fixture
def ai_on(monkeypatch):
    """The AI is 'on', and answers what each test says. Returns what it was asked."""
    asked = {'checks': [], 'voice': []}
    answers = {'check': NOT_YET, 'voice': None}
    monkeypatch.setattr(ai, 'ai_key', lambda: 'test-key')

    def check(image, media_type, context, language=None):
        asked['checks'].append(context)
        return answers['check']

    def voice(said, context, language=None):
        asked['voice'].append(said)
        return answers['voice']
    monkeypatch.setattr(ai, 'check_doneness', check)
    monkeypatch.setattr(ai, 'cook_voice', voice)
    return asked, answers


def start_cooking(p, site, step=0):
    p.goto(site)
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    p.goto(site + '#/recipe/dal_tadka')
    p.get_by_role('button', name='Start cooking').click()
    for _ in range(step):
        p.get_by_role('button', name='Next ›').click()


def test_the_camera_says_whether_it_is_done(device, site, ai_on, errors):
    asked, answers = ai_on
    p = device()
    start_cooking(p, site, step=3)  # "Add onion and cook until golden..."
    p.get_by_role('button', name='📷 Is it done? Check with the camera').click()
    p.get_by_label('Camera view of your pan').wait_for()
    check = p.get_by_role('button', name='🔍 Check now')
    expect(check).to_be_enabled()
    check.click()
    verdict = p.locator('.cam-verdict')
    verdict.get_by_text('Not yet').wait_for()
    verdict.get_by_text('Keep frying on medium').wait_for()
    verdict.get_by_text('Lower the heat').wait_for()
    assert 'They are on step 4: "Add onion' in asked['checks'][0], 'the AI is told which step'
    no_sideways_scroll(p, 'camera check')
    snap(p, '08-cook-camera')
    verdict.get_by_role('button', name='⏱ Timer for 2 min').click()
    p.locator('.timer', has_text='Camera check').wait_for()

    # Keep checking: it looks straight away, then every 30 s, and stops once it's ready.
    answers['check'] = READY
    keep = p.get_by_label('Keep checking every 30 s')
    keep.check()
    verdict.get_by_text('Ready').wait_for()
    expect(keep).not_to_be_checked()
    p.get_by_role('button', name='Next ›').click()
    expect(p.locator('.cam-verdict')).to_have_count(0)  # a new step is a new question
    assert not errors, errors
    p.context.close()


def test_without_a_live_camera_a_photo_works(device, site, ai_on):
    p = device()
    p.add_init_script('navigator.mediaDevices.getUserMedia = () => Promise.reject(new Error("no camera"))')
    start_cooking(p, site, step=3)
    p.get_by_role('button', name='📷 Is it done? Check with the camera').click()
    p.get_by_role('button', name='📸 Take a photo').wait_for()
    p.get_by_label('Photo of your pan').set_input_files(PHOTO)
    p.locator('.cam-verdict').get_by_text('Not yet').wait_for()
    p.context.close()


def test_hands_free_understands_your_own_words(device, site, ai_on):
    asked, answers = ai_on
    p = device()
    p.add_init_script(FAKE_VOICE)
    start_cooking(p, site)
    p.get_by_label(re.compile('Hands-free')).check()
    p.locator('.voice-status.listening').wait_for()
    p.wait_for_timeout(1400)
    say = lambda text: p.evaluate('t => window.__say(t)', text)  # noqa: E731

    answers['voice'] = {'say': 'Yes, ghee works. Going to step 3 for the tadka.', 'action': {'type': 'goto', 'step': 3}}
    say('can i use ghee instead of oil for the tadka')
    p.get_by_text('Step 3 of').wait_for()
    p.locator('.voice-answer', has_text='Yes, ghee works').wait_for()
    assert asked['voice'] == ['can i use ghee instead of oil for the tadka']

    p.wait_for_timeout(1400)
    answers['voice'] = {'ignore': True}
    say('chef did you hear what she said')
    p.locator('.voice-heard', has_text='(not for me)').wait_for()

    p.wait_for_timeout(1400)
    answers['check'] = READY
    say('are the onions golden')  # said aloud: the camera opens and looks
    p.locator('.cam-verdict').get_by_text('Ready').wait_for()
    assert p.evaluate('window.__spoken')[-1] == 'Ready. Deep golden and soft. Add the tomatoes now.'
    p.context.close()
