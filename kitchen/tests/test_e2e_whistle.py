"""Real-browser test of listening for pressure-cooker whistles. Chrome hears a sound file instead of a microphone:
made-up whistles (which must be counted, and ring the alarm), or kitchen noise (which must not).   Run: pytest -m e2e"""
import math
import os
import random
import re
import struct
import wave

import pytest
from playwright.sync_api import expect

from .e2e_helpers import FAKE_VOICE, device, errors, no_sideways_scroll, site, snap  # noqa: F401

pytestmark = pytest.mark.e2e
RATE = 16000


def write_wav(path, seconds, sound):
    """sound(t) -> sample between -1 and 1, for every moment t of the file."""
    with wave.open(str(path), 'wb') as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(b''.join(struct.pack('<h', int(max(-1, min(1, sound(n / RATE))) * 32000)) for n in range(int(seconds * RATE))))
    return path


def kitchen(t, rng=random.Random(1)):
    """A quiet kitchen: a little hiss and a fridge hum."""
    return rng.gauss(0, 0.01) + 0.01 * math.sin(2 * math.pi * 120 * t)


def whistles(t, rng=random.Random(2)):
    """Two cooker whistles (at 2 s and 11 s, 1.6 s long): a loud high note that wavers a little, with some steam."""
    for start in (2.0, 11.0):
        if start <= t < start + 1.6:
            env = min(1, (t - start) / 0.05, (start + 1.6 - t) / 0.05)
            f = 2800 + 40 * math.sin(2 * math.pi * 6 * t)
            phase = 2 * math.pi * (2800 * t - 40 / (2 * math.pi * 6) * math.cos(2 * math.pi * 6 * t))
            return kitchen(t) + env * (0.5 * math.sin(phase) + 0.1 * math.sin(2 * phase) + rng.gauss(0, 0.05)) * (f > 0)
    return kitchen(t)


def noise(t, rng=random.Random(3)):
    """Loud sounds that are not whistles: a running tap (hiss), someone talking (a low voice), a mixer (a motor)."""
    if 2 <= t < 5:
        return rng.gauss(0, 0.3)
    if 7 <= t < 10:
        voice = sum(math.sin(2 * math.pi * 180 * h * t) / h for h in range(1, 14))
        return kitchen(t) + 0.15 * voice * (0.6 + 0.4 * math.sin(2 * math.pi * 4 * t))
    if 12 <= t < 15:
        return 0.3 * sum(math.sin(2 * math.pi * 100 * h * t) / h for h in range(1, 6)) + rng.gauss(0, 0.1)
    return kitchen(t)


def launch(sound_file):
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    b = pw.chromium.launch(channel=os.environ.get('PW_CHANNEL') or None, args=[
        '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', f'--use-file-for-fake-audio-capture={sound_file}'])
    return pw, b


@pytest.fixture(scope='module')
def sounds(tmp_path_factory):
    folder = tmp_path_factory.mktemp('sounds')
    return {'whistles': write_wav(folder / 'whistles.wav', 20, whistles), 'noise': write_wav(folder / 'noise.wav', 17, noise)}


def cook_with_the_cooker(site, sound_file):
    pw, b = launch(sound_file)
    p = b.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True).new_page()
    p.add_init_script(FAKE_VOICE)
    p.goto(site)
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    p.goto(site + '#/recipe/dal_tadka')
    p.get_by_role('button', name='Start cooking').click()
    p.get_by_text('0 / 4 whistles').wait_for()  # step 1 pressure-cooks the dal: 4 whistles
    return pw, b, p


def test_whistles_are_heard_and_the_alarm_rings(site, sounds):
    pw, b, p = cook_with_the_cooker(site, sounds['whistles'])
    try:
        for _ in range(2):
            p.get_by_role('button', name='Stop at one whistle fewer').click()
        p.get_by_text('0 / 2 whistles').wait_for()
        p.get_by_label("🎧 Listen, and tell me when it's done").check()
        p.locator('.whistle-meter').wait_for()
        p.get_by_role('button', name='Next ›').click()  # get on with the next step while the cooker whistles
        expect(p.locator('.whistle')).to_have_count(0)  # "let the pressure drop" is not a whistle step
        banner = p.locator('.whistle-banner')
        expect(banner).to_contain_text('Listening for the cooker (step 1)')
        expect(banner).to_contain_text('1 of 2', timeout=20000)
        alarm = p.get_by_role('alertdialog', name='Whistles done')
        alarm.wait_for(timeout=25000)
        expect(alarm).to_contain_text('2 whistles! Turn off the stove.')
        assert any(s.startswith("That's 2 whistles. Turn off the stove now") for s in p.evaluate('window.__spoken')), 'it says so out loud'
        expect(banner).to_have_count(0)  # done: it stopped listening
        no_sideways_scroll(p, 'whistle alarm')
        snap(p, '07c-whistle-alarm')

        alarm.get_by_role('button', name="That wasn't a whistle").click()  # a wrong count: back to 1, and it listens again
        expect(alarm).to_have_count(0)
        expect(banner).to_contain_text('1 of 2')
    finally:
        b.close()
        pw.stop()


def test_kitchen_noise_is_not_a_whistle(site, sounds):
    pw, b, p = cook_with_the_cooker(site, sounds['noise'])
    try:
        p.get_by_label("🎧 Listen, and tell me when it's done").check()
        p.locator('.whistle-meter').wait_for()
        meter = p.locator('.whistle-meter span')
        loudest = 0
        for _ in range(32):  # 16 seconds: a tap, someone talking and a mixer
            p.wait_for_timeout(500)
            loudest = max(loudest, float(meter.evaluate('e => parseFloat(e.style.width) || 0')))
        assert loudest >= 30, f'the noise was heard (the meter reached {loudest}%), it just was not a whistle'
        expect(p.get_by_text('0 / 4 whistles')).to_be_visible()
        expect(p.get_by_role('alertdialog')).to_have_count(0)
    finally:
        b.close()
        pw.stop()


def test_listening_by_voice_and_a_counter_on_any_step(site, sounds):
    pw, b, p = cook_with_the_cooker(site, sounds['noise'])
    try:
        p.get_by_role('button', name='Next ›').click()
        p.get_by_role('button', name='Next ›').click()  # step 3 (the tadka) has no cooker
        expect(p.locator('.whistle')).to_have_count(0)
        p.get_by_role('button', name='🔔 Count cooker whistles on this step').click()
        p.get_by_text('0 / 3 whistles').wait_for()
        p.get_by_label(re.compile('Hands-free')).check()
        p.locator('.voice-status.listening').wait_for()
        p.wait_for_timeout(1400)
        p.evaluate("t => window.__say(t)", 'listen for whistles')
        p.locator('.whistle-meter').wait_for()
        p.wait_for_timeout(1400)
        p.evaluate("t => window.__say(t)", 'whistle')
        p.get_by_text('1 / 3 whistles').wait_for()
        p.wait_for_timeout(1400)
        p.evaluate("t => window.__say(t)", 'how many whistles')
        p.locator('.said.chef', has_text='1 of 3 whistles.').wait_for()  # Chef's answer, in the conversation on screen
        assert p.evaluate('window.__spoken')[-1] == '1 of 3 whistles.'
    finally:
        b.close()
        pw.stop()
