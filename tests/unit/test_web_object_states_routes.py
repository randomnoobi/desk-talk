"""GET /api/objects/states, /api/objects/smoothing and /api/objects/smoothing/trace (desktalk/web/routers/objects.py):
what the camera sees now and how each object's smoothing went, for a computer whose camera is the Pi to ask the Pi.
Any device on the Wi-Fi may ask. The developer page's /api/dev/states and the rest give the same replies on a
computer whose camera isn't elsewhere."""

from __future__ import annotations

import pytest

from tests.fakes import FakeFrameSource
from tests.integration.app_kit import CUP_FAR, DeskRig, changed, desk_config
from tests.integration.web_kit import ON_THE_WIFI
from tests.integration.web_kit import web_client as main_client

ROUTES = ['/api/objects/states?since=0', '/api/objects/smoothing', '/api/objects/smoothing/trace?label=cup']


@pytest.fixture
def rig(tmp_path) -> DeskRig:
    """A desk with a webcam (so the developer page answers from here) that watched a cup until it appeared. The
    webcam is a fake one the rig sends its pictures to, on the rig's clock, so no real camera is opened."""
    camera = FakeFrameSource('webcam')
    rig = DeskRig(tmp_path, config=changed(desk_config(tmp_path), 'camera', source='webcam'), source=camera)
    camera.clock = rig.clock
    rig.watch(rig.config.object_states.appear_sec + 2, CUP_FAR)
    return rig


def test_states_reply_matches_the_dev_reply(rig):
    client = main_client(rig.app)
    reply = client.get('/api/objects/states?since=0')
    assert reply.status_code == 200
    states = reply.json()
    assert states['objects']['cup']['state'] == 'PRESENT'
    assert states['changes']
    assert {**states, 'from': 'here', 'address': ''} == client.get('/api/dev/states?since=0').json()


def test_smoothing_lists_traced_labels(rig):
    reply = main_client(rig.app).get('/api/objects/smoothing').json()
    assert set(reply) == {'labels'}
    assert 'cup' in reply['labels']


def test_trace_of_a_word_never_seen_is_empty(rig):
    client = main_client(rig.app)
    reply = client.get('/api/objects/smoothing/trace?label=pen%2Fpencil')
    assert reply.status_code == 200
    assert (reply.json()['label'], reply.json()['steps']) == ('pen/pencil', [])
    cup = client.get('/api/objects/smoothing/trace?label=cup').json()
    assert {**cup, 'from': 'here', 'address': ''} == client.get('/api/dev/smoothing/trace?label=cup').json()
    assert cup['steps']


@pytest.mark.parametrize('path', ROUTES)
def test_any_device_on_the_wifi_may_ask(rig, path):
    assert main_client(rig.app, from_ip=ON_THE_WIFI).get(path).status_code == 200


def test_states_say_the_time_by_this_servers_clock(rig):
    """The page measures "for 5 s" and the last minute's flips from this, not from the computer's own clock."""
    rig.clock.advance(12.5)
    assert main_client(rig.app).get('/api/objects/states').json()['now'] == rig.clock.now()


def test_a_trace_carries_the_smoothing_rules_this_server_uses(rig):
    """The lines and waits the chart draws, the same as the developer page's settings → object_states here, so a
    computer drawing the Pi's trace uses the Pi's numbers (its own settings, its sensitivity slider)."""
    client = main_client(rig.app)
    normal = client.get('/api/dev/settings').json()['object_states']
    for label in ('cup', 'pen%2Fpencil'):
        assert client.get(f'/api/objects/smoothing/trace?label={label}').json()['rules'] == normal
    rig.app.preferences.update({'sensitivity': 0})
    picky = client.get('/api/objects/smoothing/trace?label=cup').json()['rules']
    assert picky == client.get('/api/dev/settings').json()['object_states']
    assert picky['appear_sec'] != normal['appear_sec']
