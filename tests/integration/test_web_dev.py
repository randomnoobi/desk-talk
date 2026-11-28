"""The developer page's routes (/api/dev/..., desktalk/web/routers/dev.py) and the page itself at /dev/, on the
whole app with a fake test runner (nothing really runs) and the real database browser on the desk's own object
state history.

Only this computer may ask, only at the server's own address or the Vite dev server's (the Host header: so a
web site whose name was pointed at 127.0.0.1 can't read the data folder), and only from the server's own page or
the Vite dev server's (the Origin header): anything else is a 403 and nothing runs. With settings →
dev.enabled false there are no routes and no page."""

from __future__ import annotations

import html
from typing import Any

import pytest
from fastapi.testclient import TestClient

from desktalk.bootstrap import DeskTalk
from desktalk.domain import BBox, Detection, PiHealth, PiLogSource, TestItem
from desktalk.web.app import create_app
from tests.characterization.client import WebClient
from tests.fakes import FakeFrameSource, FakePiLog, FakePiStatsLink, FakeTestRunner
from tests.fakes.system import PHOTO_BYTES, PHOTO_ID
from tests.integration.app_kit import CUP_FAR, DeskRig, changed, desk_config, pi_camera
from tests.integration.web_kit import ON_THE_WIFI, THIS_COMPUTER
from tests.integration.web_kit import web_client as main_client

PEN = Detection('pen/pencil', 0.8, BBox(100, 380, 160, 400))
TESTS = [TestItem('tests/unit/test_a.py::test_one', 'tests/unit/test_a.py', ()),
         TestItem('tests/unit/test_a.py::test_slow', 'tests/unit/test_a.py', ('slow',))]
# The Pi logs the fake Pi log reader has, and what the first one prints.
PI_LOGS = [PiLogSource('all', 'Every container'), PiLogSource('camera', 'Camera')]
PI_PRINTS = {'all': ['camera  | started', 'detector  | ready']}
LONGEST_POLL = 20               # a fake run finishes the first time it is asked about; this only stops a stuck loop

# Every /api/dev route, with a request that would work from this computer.
EVERY_ROUTE: list[tuple[str, str, Any]] = [
    ('GET', '/api/dev/settings', None),
    ('GET', '/api/dev/states?since=0', None),
    ('GET', '/api/dev/smoothing', None),
    ('GET', '/api/dev/smoothing/trace?label=cup', None),
    ('GET', '/api/dev/tests', None),
    ('POST', '/api/dev/runs', {'check': True}),
    ('GET', '/api/dev/runs/run-1?from=0', None),
    ('POST', '/api/dev/runs/run-1/stop', None),
    ('GET', '/api/dev/db', None),
    ('GET', '/api/dev/db/object_states/tables', None),
    ('POST', '/api/dev/db/object_states/query', {'sql': 'SELECT 1'}),
    ('GET', '/api/dev/files', None),
    ('GET', '/api/dev/files/preview?path=preferences.json', None),
    ('GET', '/api/dev/objects/cup', None),
    ('GET', '/api/dev/objects/photo/nope', None),
    ('GET', '/api/dev/scenarios', None),
    ('POST', '/api/dev/scenarios', {'name': 'sip', 'after_sec': 0}),
    ('DELETE', '/api/dev/scenarios/demo-1', None),
    ('GET', '/api/dev/pi_stats?since=0', None),
    ('GET', '/api/dev/health', None),
    ('GET', '/api/dev/pi_log?source=all&after=0', None),
]


# The addresses this computer's browser may open the server or the Vite dev server at: {web} is settings →
# web.port, {vite} dev.vite_port. Vite passes the browser's Host on to the server unchanged.
OWN_ADDRESSES = ['localhost:{web}', '127.0.0.1:{web}', '[::1]:{web}',
                 'localhost:{vite}', '127.0.0.1:{vite}', '[::1]:{vite}']
# Addresses a request from this computer may name that aren't the server's own: a web site whose name was pointed
# at 127.0.0.1 (the request still comes from this computer, with no Origin on a GET), or another port.
OTHER_ADDRESSES = ['evil.example:{web}', 'evil.example', 'localhost:9999', '127.0.0.1.evil.example:{web}',
                   'localhost.evil.example:{web}', '192.168.1.20:{web}']


def own(address: str, rig: DeskRig) -> str:
    return address.format(web=rig.config.web.port, vite=rig.config.dev.vite_port)


def web_client(app: DeskTalk, *, from_ip: str = THIS_COMPUTER, address: str = 'localhost:{web}') -> TestClient:
    """Requests to the main server, sent to http://<address> (its Host header): http://localhost:<web.port>,
    as this computer's browser sends them, unless told otherwise."""
    client = main_client(app, from_ip=from_ip)
    client.base_url = f'http://{address.format(web=app.config.web.port, vite=app.config.dev.vite_port)}'
    return client


def settle_sec(rig: DeskRig) -> float:
    """Long enough for an object to appear (object_states.appear_sec), with room to spare."""
    return rig.config.object_states.appear_sec + 2


def webcam_rig(tmp_path, **build_kw: Any) -> DeskRig:
    """A desk whose camera is a webcam (settings → camera.source), so it isn't the Pi somewhere else. The webcam is
    a fake one the rig sends its pictures to, on the rig's clock, so no real camera is opened."""
    camera = FakeFrameSource('webcam')
    rig = DeskRig(tmp_path, config=changed(desk_config(tmp_path), 'camera', source='webcam'), source=camera,
                  **build_kw)
    camera.clock = rig.clock
    return rig


@pytest.fixture
def rig(tmp_path) -> DeskRig:
    """A desk that watched a cup and a pen long enough for both to appear, with a fake test runner and a fake
    Pi log reader. Its camera is a webcam, so the Live tab's routes answer from here (the Pi is never asked)."""
    rig = webcam_rig(tmp_path, test_runner=FakeTestRunner(TESTS), pi_log=FakePiLog(PI_LOGS, PI_PRINTS),
                     pi_stats_link=FakePiStatsLink(problem='it should not be asked'))
    rig.watch(settle_sec(rig), CUP_FAR, PEN)
    return rig


def runner(rig: DeskRig) -> FakeTestRunner:
    assert isinstance(rig.app.test_runner, FakeTestRunner)
    return rig.app.test_runner


def pi_log(rig: DeskRig) -> FakePiLog:
    assert isinstance(rig.app.pi_log, FakePiLog)
    return rig.app.pi_log


def test_settings_give_the_page_its_numbers(rig):
    settings = web_client(rig.app).get('/api/dev/settings').json()
    config = rig.config
    assert settings['poll_sec'] == config.dev.poll_sec
    assert settings['checks'] == [check.name for check in config.dev.checks]
    assert settings['health'] == config.dev.health.model_dump()
    assert settings['pi_hot'] == {'warning_c': config.pi.hot_warning_c, 'serious_c': config.pi.hot_serious_c}
    assert settings['trace_pictures'] == config.object_states.trace_pictures
    assert settings['sql_max_rows'] == config.dev.sql_max_rows
    assert settings['data_folder'] == str(rig.app.data_folder) == str(rig.tmp_path / 'run' / config.storage.folder)
    assert settings['object_states']['window_pictures'] == config.object_states.window_pictures
    assert set(settings['object_states']) == {'on_confidence', 'off_confidence', 'appear_sec', 'gone_sec',
                                              'window_pictures', 'vote_share'}
    assert settings['disconnect_after_sec'] == config.camera.disconnect_after_sec
    assert settings['web_port'] == config.web.port
    assert settings['flicker_flips_per_min'] == config.dev.flicker_flips_per_min


def test_the_smoothing_waits_are_the_ones_the_sensitivity_slider_has_now(rig):
    """The page draws the waits the tracker uses: object_states.appear_sec and gone_sec times the step's steady."""
    client, states = web_client(rig.app), rig.config.object_states
    normal = client.get('/api/dev/settings').json()['object_states']
    assert (normal['appear_sec'], normal['gone_sec']) == (states.appear_sec, states.gone_sec)
    rig.app.preferences.update({'sensitivity': 0})
    picky_steady = rig.config.agents.sensitivity_steps[0].steady
    picky = client.get('/api/dev/settings').json()['object_states']
    assert (picky['appear_sec'], picky['gone_sec']) == (states.appear_sec * picky_steady,
                                                        states.gone_sec * picky_steady)


def test_states_show_objects_and_changes(rig):
    states = web_client(rig.app).get('/api/dev/states?since=0').json()
    assert states['objects']['cup']['state'] == 'PRESENT'
    assert isinstance(states['objects']['cup']['since'], float)
    assert states['watched_since'] is not None
    assert {'label': 'cup', 'change': 'appeared'} in [{k: c[k] for k in ('label', 'change')}
                                                     for c in states['changes']]
    later = web_client(rig.app).get(f'/api/dev/states?since={rig.clock.now()}').json()
    assert later['changes'] == []
    assert web_client(rig.app).get('/api/dev/states?since=yesterday').status_code == 400


def test_smoothing_trace_for_a_label_with_a_slash(rig):
    client = web_client(rig.app)
    assert {'cup', 'pen/pencil'} <= set(client.get('/api/dev/smoothing').json()['labels'])
    reply = client.get('/api/dev/smoothing/trace?label=pen%2Fpencil')
    assert reply.status_code == 200
    trace = reply.json()
    assert trace['label'] == 'pen/pencil'
    assert trace['steps'] and trace['steps'][-1]['phase'] == 'PRESENT'
    assert set(trace['steps'][0]) == {'ts', 'conf', 'box_seen', 'votes_yes', 'votes_total', 'seen', 'center',
                                      'phase', 'heading', 'waiting_sec'}
    nothing = client.get('/api/dev/smoothing/trace?label=nothing')
    rules = client.get('/api/dev/settings').json()['object_states']
    assert (nothing.status_code, nothing.json()) == (200, {'label': 'nothing', 'steps': [], 'rules': rules,
                                                           'from': 'here', 'address': ''})
    assert client.get('/api/dev/smoothing/trace').status_code == 400


def test_the_test_list(rig):
    tests = web_client(rig.app).get('/api/dev/tests').json()['tests']
    assert tests[1] == {'id': 'tests/unit/test_a.py::test_slow', 'file': 'tests/unit/test_a.py', 'markers': ['slow']}


def test_run_and_poll(rig):
    client = web_client(rig.app)
    started = client.post('/api/dev/runs', json={'check': True})
    assert started.status_code == 200
    run_id = started.json()['run_id']
    second = client.post('/api/dev/runs', json={'check': True})
    assert (second.status_code, second.json()) == (409, {'error': rig.config.prompts.dev.run_already_going})
    for _ in range(LONGEST_POLL):
        status = client.get(f'/api/dev/runs/{run_id}?from=0').json()
        if status['state'] != 'running':
            break
    assert status['state'] == 'passed'
    assert status['run_id'] == run_id and status['steps'][0]['exit_code'] == 0
    end = status['output_end']
    assert client.get(f'/api/dev/runs/{run_id}?from={end}').json()['output'] == ''
    assert runner(rig).started == [('check', [])]


def test_run_some_tests_and_stop(rig):
    client = web_client(rig.app)
    client.get('/api/dev/tests')                                # the runner knows the tests it listed
    run_id = client.post('/api/dev/runs', json={'tests': [TESTS[0].id]}).json()['run_id']
    assert client.post(f'/api/dev/runs/{run_id}/stop').json() == {'ok': True}
    assert client.get(f'/api/dev/runs/{run_id}').json()['state'] == 'stopped'
    assert runner(rig).started == [('tests', [TESTS[0].id])]


def test_unknown_test_id_is_400(rig):
    client = web_client(rig.app)
    client.get('/api/dev/tests')
    reply = client.post('/api/dev/runs', json={'tests': ['tests/x.py::nope; rm -rf /']})
    assert reply.status_code == 400 and 'nope' in reply.json()['error']
    nothing = client.post('/api/dev/runs', json={})
    assert (nothing.status_code, nothing.json()) == (400, {'error': rig.config.prompts.dev.nothing_to_run})
    assert client.post('/api/dev/runs', json={'tests': 'all'}).status_code == 400
    assert runner(rig).started == []


def test_an_unknown_run_is_404(rig):
    reply = web_client(rig.app).get('/api/dev/runs/no-such-run')
    assert reply.status_code == 404
    assert web_client(rig.app).get('/api/dev/runs/run-1?from=-1').status_code == 400


def test_query_and_refusal(rig):
    client = web_client(rig.app)
    assert client.get('/api/dev/db').json() == {'databases': ['object_states']}
    tables = client.get('/api/dev/db/object_states/tables').json()['tables']
    assert 'events' in [table['name'] for table in tables]
    reply = client.post('/api/dev/db/object_states/query', json={'sql': 'SELECT count(*) AS n FROM events'})
    assert reply.status_code == 200
    result = reply.json()
    assert result['columns'] == ['n'] and result['rows'][0][0] >= 1
    assert result['truncated'] is False and result['took_ms'] >= 0
    refused = client.post('/api/dev/db/object_states/query', json={'sql': 'DELETE FROM events'})
    assert refused.status_code == 400 and refused.json()['error']
    assert client.post('/api/dev/db/object_states/query', json={'sql': 'SELECT count(*) AS n FROM events'}
                       ).json()['rows'] == result['rows']                       # nothing was deleted
    assert client.post('/api/dev/db/object_states/query', json={}).status_code == 400


def test_odd_values_in_a_query_still_make_json(rig):
    reply = web_client(rig.app).post('/api/dev/db/object_states/query',
                                     json={'sql': "SELECT x'00ff' AS blob, 1e999 AS big, 'text' AS words"})
    assert reply.status_code == 200
    assert reply.json()['rows'] == [["x'00ff'", 'inf', 'text']]


def test_an_unknown_database_is_404(rig):
    client = web_client(rig.app)
    words = rig.config.prompts.dev
    reply = client.get('/api/dev/db/nope/tables')
    assert (reply.status_code, reply.json()) == (404, {'error': words.unknown_database.format(name='nope')})
    assert client.post('/api/dev/db/nope/query', json={'sql': 'SELECT 1'}).status_code == 404


def test_files_and_previews(rig):
    rig.app.preferences.update({'wake_time': '06:45'})
    client = web_client(rig.app)
    files = {f['path']: f for f in client.get('/api/dev/files').json()['files']}
    assert files['preferences.json']['is_folder'] is False
    preview = client.get('/api/dev/files/preview?path=preferences.json').json()
    assert preview['path'] == 'preferences.json' and '06:45' in preview['text']
    missing = client.get('/api/dev/files/preview?path=nothing-here.txt')
    assert missing.status_code == 404
    assert missing.json() == {'error': rig.config.prompts.dev.no_such_file.format(path='nothing-here.txt')}


def test_the_pi_log_gives_the_lines_after_the_number_asked_for(rig):
    client = web_client(rig.app)
    page = client.get('/api/dev/pi_log?source=all').json()
    assert {key: page[key] for key in ('source', 'state', 'problem', 'retry_at', 'end', 'dropped')} == {
        'source': 'all', 'state': 'connected', 'problem': '', 'retry_at': None, 'end': 2, 'dropped': False}
    assert [(line['number'], line['text'], line['kind']) for line in page['lines']] == [
        (1, 'camera  | started', 'line'), (2, 'detector  | ready', 'line')]
    assert set(page['lines'][0]) == {'number', 'text', 'kind', 'at'}
    later = client.get('/api/dev/pi_log?source=all&after=1').json()
    assert [line['number'] for line in later['lines']] == [2]
    assert pi_log(rig).asked == [('all', 0), ('all', 1)]


def test_an_unknown_pi_log_is_404(rig):
    reply = web_client(rig.app).get('/api/dev/pi_log?source=nope')
    assert (reply.status_code, reply.json()) == (404, {'error': 'no Pi log called nope'})     # no quotes added


@pytest.mark.parametrize('query', ['', '?after=0', '?source=all&after=-1', '?source=all&after=soon'])
def test_a_pi_log_question_without_a_source_or_a_good_number_is_400(rig, query):
    assert web_client(rig.app).get(f'/api/dev/pi_log{query}').status_code == 400
    assert pi_log(rig).asked == []


# ── the System and Storage tabs: the Pi's health when the Pi is elsewhere, else this server's ──
def without_measured_numbers(reply: dict[str, Any]) -> dict[str, Any]:
    """The reply without the health checks' numbers: the free space on this computer's disk moves between asks."""
    checks = {key: {k: v for k, v in check.items() if k != 'value'} for key, check in reply.get('checks', {}).items()}
    return {**reply, 'checks': checks}


def test_on_a_computer_with_the_pi_as_camera_the_pi_answers(tmp_path):
    """web.public_address empty (a computer) and camera.source pi: the Pi's own reply, from dev.pi_address."""
    rig = DeskRig(tmp_path, pi_stats_link=FakePiStatsLink())
    assert rig.config.camera.source == 'pi' and rig.config.web.public_address == ''
    reply = web_client(rig.app).get('/api/dev/health').json()
    assert (reply['from'], reply['address']) == ('pi', rig.config.dev.pi_address)


def test_on_the_pi_itself_it_answers_with_its_own(tmp_path):
    """web.public_address set: this server is the Pi, so it gives its own reply and asks no one."""
    config = changed(desk_config(tmp_path), 'web', public_address='desktalk.local:5000')
    link = FakePiStatsLink(problem='it should not be asked')
    rig = DeskRig(tmp_path, config=config, pi_stats_link=link)
    client = web_client(rig.app)
    reply = client.get('/api/dev/health').json()
    assert (reply.pop('from'), reply.pop('address')) == ('here', '')
    assert without_measured_numbers(reply) == without_measured_numbers(client.get('/api/health').json())


def test_with_a_camera_that_is_not_the_pi_it_answers_with_its_own(tmp_path):
    config = changed(desk_config(tmp_path), 'camera', source='webcam')
    rig = DeskRig(tmp_path, config=config, pi_stats_link=FakePiStatsLink(problem='it should not be asked'))
    assert rig.app.pi is None
    client = web_client(rig.app)
    reply = client.get('/api/dev/health').json()
    assert (reply.pop('from'), reply.pop('address')) == ('here', '')
    assert without_measured_numbers(reply) == without_measured_numbers(client.get('/api/health').json())


def test_a_pi_that_does_not_answer_is_502_in_plain_words(tmp_path):
    rig = DeskRig(tmp_path, pi_stats_link=FakePiStatsLink(problem='no answer in 3 s'))
    reply = web_client(rig.app).get('/api/dev/health')
    words = rig.config.prompts.dev.pi_health_unreachable.format(address=rig.config.dev.pi_address,
                                                                problem='no answer in 3 s')
    assert (reply.status_code, reply.json()) == (502, {'error': words})


def keys_of(reply: dict[str, Any]) -> dict[str, Any]:
    """A health reply's keys: the top level's, and those of the parts the System tab reads one by one."""
    parts = ('checks', 'camera', 'detection', 'ai', 'pi')
    return {'top': sorted(reply), **{part: sorted(reply[part] or {}) for part in parts}}


def test_the_fake_pi_health_has_the_same_keys_as_the_real_route(tmp_path):
    """FakePiStatsLink.health() stands in for the Pi's own GET /api/health: if the route gains or loses a key, the
    fake must too, or the tests of the Pi's health would pass on a shape the Pi never sends."""
    rig = DeskRig(tmp_path)
    # A heartbeat saying everything a Pi's camera says about itself (raspberry_pi/camera/heartbeat.py)
    pi_camera(rig.app).heartbeat(PiHealth(camera='picamera2', photos_stored=3, disk_free_mb=20000.0,
                                          last_cleanup_ts=9.0, cpu_temp_c=52.0, throttled='0x0'))
    real = web_client(rig.app).get('/api/health').json()
    assert keys_of(FakePiStatsLink().health()) == keys_of(real)


# ── the Live tab: the Pi's objects when the Pi is elsewhere, else this server's ──
# The Live tab's routes that answer JSON, and the photo route, as the page asks them.
LIVE_JSON_ROUTES = ['/api/dev/states?since=0', '/api/dev/smoothing', '/api/dev/smoothing/trace?label=cup',
                    '/api/dev/objects/cup']
LIVE_ROUTES = [*LIVE_JSON_ROUTES, f'/api/dev/objects/photo/{PHOTO_ID}']


def test_live_routes_ask_the_pi_when_it_is_the_camera(tmp_path):
    """web.public_address empty (a computer) and camera.source pi: the Pi's own replies, from dev.pi_address."""
    link = FakePiStatsLink()
    rig = DeskRig(tmp_path, pi_stats_link=link)
    client, pi = web_client(rig.app), {'from': 'pi', 'address': rig.config.dev.pi_address}
    assert client.get('/api/dev/states?since=7').json() == {**link.states_reply, **pi}
    assert link.asked_states == [7.0]
    assert client.get('/api/dev/smoothing').json() == {**link.labels_reply, **pi}
    trace = client.get('/api/dev/smoothing/trace?label=cup').json()
    assert trace == {'label': 'cup', 'steps': link.trace_steps, 'rules': link.trace_rules, **pi}
    never = client.get('/api/dev/smoothing/trace?label=pen%2Fpencil').json()      # a slash, and never seen there
    assert never == {'label': 'pen/pencil', 'steps': [], 'rules': link.trace_rules, **pi}
    assert client.get('/api/dev/objects/cup').json() == {**link.story_reply, 'label': 'cup', **pi}
    photo = client.get(f'/api/dev/objects/photo/{PHOTO_ID}')
    assert (photo.status_code, photo.headers['content-type'], photo.content) == (200, 'image/jpeg', PHOTO_BYTES)
    assert (link.asked_traces, link.asked_stories, link.asked_photos) == (['cup', 'pen/pencil'], ['cup'], [PHOTO_ID])


@pytest.mark.parametrize('webcam', [False, True], ids=['on the Pi itself', 'with a webcam'])
def test_live_routes_answer_from_here_on_the_pi_and_with_another_camera(tmp_path, webcam):
    link = FakePiStatsLink(problem='it should not be asked')
    if webcam:
        rig = webcam_rig(tmp_path, pi_stats_link=link)
    else:
        rig = DeskRig(tmp_path, config=changed(desk_config(tmp_path), 'web', public_address='desktalk.local:5000'),
                      pi_stats_link=link)
    rig.watch(settle_sec(rig), CUP_FAR)
    client = web_client(rig.app)
    for path in LIVE_JSON_ROUTES:
        reply = client.get(path)
        assert reply.status_code == 200, path
        assert (reply.json()['from'], reply.json()['address']) == ('here', ''), path
    assert client.get('/api/dev/states?since=0').json()['objects']['cup']['state'] == 'PRESENT'
    photos = client.get('/api/dev/objects/cup').json()['photos']
    assert photos
    photo = client.get(f"/api/dev/objects/photo/{photos[0]['id']}")
    assert (photo.status_code, photo.headers['content-type']) == (200, 'image/jpeg')
    assert client.get(f'/api/dev/objects/photo/{PHOTO_ID}').status_code == 404       # only the Pi has that one
    assert link.asked_states == link.asked_traces == link.asked_stories == link.asked_photos == []


def test_a_story_the_pi_never_saw_is_empty(tmp_path):
    rig = DeskRig(tmp_path, pi_stats_link=FakePiStatsLink())
    reply = web_client(rig.app).get('/api/dev/objects/pen%2Fpencil')
    assert (reply.status_code, reply.json()) == (200, {'label': 'pen/pencil', 'timeline': [], 'photos': [],
                                                       'from': 'pi', 'address': rig.config.dev.pi_address})


def test_a_picture_gone_on_the_pi_is_404(tmp_path):
    link = FakePiStatsLink()
    rig = DeskRig(tmp_path, pi_stats_link=link)
    assert web_client(rig.app).get('/api/dev/objects/photo/nope').status_code == 404
    assert link.asked_photos == ['nope']


@pytest.mark.parametrize('path', LIVE_ROUTES)
def test_live_routes_are_502_when_the_pi_does_not_answer(tmp_path, path):
    rig = DeskRig(tmp_path, pi_stats_link=FakePiStatsLink(problem='no answer in 3 s'))
    reply = web_client(rig.app).get(path)
    words = rig.config.prompts.dev.pi_objects_unreachable.format(address=rig.config.dev.pi_address,
                                                                 problem='no answer in 3 s')
    assert (reply.status_code, reply.json()) == (502, {'error': words})


def object_keys(states: dict[str, Any], trace: dict[str, Any], story: dict[str, Any]) -> dict[str, Any]:
    """The keys of the Live tab's replies: the top level's, and those of the objects, changes, steps and pictures in
    them (the first of each)."""
    return {'states': sorted(states), 'object': sorted(next(iter(states['objects'].values()))),
            'change': sorted(states['changes'][0]), 'trace': sorted(trace), 'step': sorted(trace['steps'][0]),
            'rules': sorted(trace['rules']),
            'story': sorted(story), 'story_step': sorted(story['timeline'][0]), 'photo': sorted(story['photos'][0])}


def test_the_fake_pi_objects_have_the_same_keys_as_the_real_routes(tmp_path):
    """FakePiStatsLink's states(), trace() and story() stand in for the Pi's own GET /api/objects/states,
    /api/objects/smoothing/trace and /api/objects/<label>/story: if a route gains or loses a key, the fake must too,
    or the tests of the Live tab would pass on a shape the Pi never sends."""
    rig = DeskRig(tmp_path)
    rig.watch(settle_sec(rig), CUP_FAR)
    client = main_client(rig.app)
    real = object_keys(client.get('/api/objects/states?since=0').json(),
                       client.get('/api/objects/smoothing/trace?label=cup').json(),
                       client.get('/api/objects/cup/story').json())
    fake = FakePiStatsLink()
    assert object_keys(fake.states(0.0), fake.trace('cup'), fake.story('cup')) == real
    assert set(client.get('/api/objects/smoothing').json()) == set(fake.traced_labels())


def test_the_pi_trace_is_drawn_with_the_pis_rules_not_these(tmp_path):
    """The Pi's settings (its own settings.local.yaml, its sensitivity slider) may differ from this computer's: the
    trace passes on the Pi's rules as they are."""
    pis = {'on_confidence': 0.7, 'off_confidence': 0.6, 'appear_sec': 6.0, 'gone_sec': 9.0, 'window_pictures': 8,
           'vote_share': 0.75}
    rig = DeskRig(tmp_path, pi_stats_link=FakePiStatsLink(trace_rules=pis))
    client = web_client(rig.app)
    assert client.get('/api/dev/smoothing/trace?label=cup').json()['rules'] == pis
    assert client.get('/api/dev/settings').json()['object_states'] != pis


def test_the_pi_states_say_the_pis_time(tmp_path):
    link = FakePiStatsLink(states_reply={'objects': {}, 'watched_since': None, 'changes': [], 'now': 1234.5})
    rig = DeskRig(tmp_path, pi_stats_link=link)
    assert web_client(rig.app).get('/api/dev/states').json()['now'] == 1234.5


def test_states_here_say_this_servers_time(rig):
    assert web_client(rig.app).get('/api/dev/states').json()['now'] == rig.clock.now()


@pytest.mark.parametrize('path', ['../.env', '/etc/passwd', '../../config/settings.yaml'])
def test_file_outside_is_400(rig, path):
    reply = web_client(rig.app).get('/api/dev/files/preview', params={'path': path})
    assert reply.status_code == 400
    assert reply.json() == {'error': rig.config.prompts.dev.outside_data_folder.format(path=path)}


@pytest.mark.parametrize('method, path, body', EVERY_ROUTE, ids=[f'{m} {p}' for m, p, _ in EVERY_ROUTE])
def test_other_computers_get_403(rig, method, path, body):
    reply = web_client(rig.app, from_ip=ON_THE_WIFI).request(method, path, json=body)
    assert (reply.status_code, reply.json()) == (403, {'error': rig.config.prompts.dev.other_computer})
    assert runner(rig).started == []


def test_the_list_has_every_dev_route(rig):
    """So the 403 test above covers each route, including any added later."""
    server = WebClient(create_app(rig.app))
    dev_routes = {(method, rule) for method, rule in server.routes() if rule.startswith('/api/dev')}
    assert {server.route_for(method, path) for method, path, _ in EVERY_ROUTE} == dev_routes


@pytest.mark.parametrize('origin', ['https://example.com', 'http://localhost:9999', 'null',
                                    'http://192.168.1.20:5000'])
def test_other_web_pages_get_403(rig, origin):
    client = web_client(rig.app)
    reply = client.post('/api/dev/runs', json={'check': True}, headers={'Origin': origin})
    assert (reply.status_code, reply.json()) == (403, {'error': rig.config.prompts.dev.other_site})
    assert client.get('/api/dev/settings', headers={'Origin': origin}).status_code == 403
    assert runner(rig).started == []


@pytest.mark.parametrize('address', OWN_ADDRESSES)
def test_each_own_address_may_ask(rig, address):
    """The page opened at localhost, 127.0.0.1 or [::1], on the server's port or Vite's (which passes Host on)."""
    client = web_client(rig.app, address=address)
    assert client.get('/api/dev/settings').status_code == 200
    reply = client.post('/api/dev/runs', json={'check': True}, headers={'Origin': f'http://{own(address, rig)}'})
    assert reply.status_code == 200
    assert runner(rig).started == [('check', [])]


@pytest.mark.parametrize('method, path, body', EVERY_ROUTE, ids=[f'{m} {p}' for m, p, _ in EVERY_ROUTE])
def test_another_address_gets_403(rig, method, path, body):
    """A web site whose name was pointed at 127.0.0.1: its own page asks this computer, with no Origin on a GET. The
    whole server refuses a name it doesn't go by (desktalk/web/middleware.py, KnownNamesOnly)."""
    reply = web_client(rig.app, address='evil.example:{web}').request(method, path, json=body)
    assert (reply.status_code, reply.json()) == (403, {'error': rig.config.prompts.dev.other_name})
    assert runner(rig).started == []


@pytest.mark.parametrize('address', OTHER_ADDRESSES)
def test_other_addresses_get_403(rig, address):
    """A name the server doesn't go by is refused by the whole server; its own names at another port, or its Wi-Fi
    address, by the developer page."""
    words = rig.config.prompts.dev
    reply = web_client(rig.app, address=address).get('/api/dev/files/preview?path=preferences.json')
    expected = words.other_name if 'evil' in address else words.other_web_page
    assert (reply.status_code, reply.json()) == (403, {'error': expected})


def test_no_address_gets_403(rig):
    reply = web_client(rig.app).get('/api/dev/settings', headers={'Host': ''})
    assert reply.status_code == 403


def test_the_page_files_answer_any_of_the_servers_addresses(tmp_path):
    """The page's own files are the same for everyone (they're built from dev_ui/ in git) and hold nothing
    from this computer, so /dev/ doesn't check which of the server's addresses it was sent to: only its /api/dev/
    routes do."""
    built = tmp_path / 'dist'
    built.mkdir()
    (built / 'index.html').write_text('<!DOCTYPE html><title>Desk Talk developer page</title>')
    rig = DeskRig(tmp_path, config=changed(desk_config(tmp_path), 'dev', ui_folder=built))
    assert web_client(rig.app, address='192.168.1.20:{web}').get('/dev/').status_code == 200


def test_dev_off_means_no_routes(tmp_path):
    rig = DeskRig(tmp_path, config=changed(desk_config(tmp_path), 'dev', enabled=False))
    client = web_client(rig.app)
    assert client.get('/api/dev/settings').status_code == 404
    # the app's page files answer every other path, and they only take GET
    assert client.post('/api/dev/runs', json={'check': True}).status_code == 405
    assert rig.app.test_runner is None
    assert client.get('/dev/').status_code == 404
    assert client.get('/').status_code == 200                   # the app's own page is still there


def test_a_missing_tool_is_404(rig):
    """An app built without the developer tools (bootstrap only builds them with dev.enabled) has none to use."""
    rig.app.test_runner = rig.app.databases = rig.app.data_files = rig.app.pi_log = None
    client = web_client(rig.app)
    assert client.get('/api/dev/tests').status_code == 404
    assert client.get('/api/dev/pi_log?source=all').status_code == 404
    assert client.get('/api/dev/db').status_code == 404
    assert client.get('/api/dev/files').status_code == 404


def test_page_not_built_says_how(tmp_path):
    empty = tmp_path / 'not-built'
    empty.mkdir()
    rig = DeskRig(tmp_path, config=changed(desk_config(tmp_path), 'dev', ui_folder=empty))
    client = web_client(rig.app)
    reply = client.get('/dev/')
    assert reply.status_code == 200
    assert reply.headers['content-type'].startswith('text/html')
    assert 'npm run build' in reply.text
    assert html.escape(rig.config.prompts.dev.not_built) in reply.text
    assert client.get('/dev/assets/index.js').status_code == 404


def test_the_built_page_is_served(tmp_path):
    built = tmp_path / 'dist'
    (built / 'assets').mkdir(parents=True)
    (built / 'index.html').write_text('<!DOCTYPE html><title>Desk Talk developer page</title>')
    (built / 'assets' / 'index.js').write_text('console.log("hi")')
    rig = DeskRig(tmp_path, config=changed(desk_config(tmp_path), 'dev', ui_folder=built))
    client = web_client(rig.app)
    page = client.get('/dev/')
    assert page.status_code == 200 and 'Desk Talk developer page' in page.text
    assert page.headers['cache-control'] == 'no-cache'
    assert client.get('/dev/assets/index.js').text == 'console.log("hi")'
    assert client.get('/dev/assets/nope.js').status_code == 404
    moved = client.get('/dev')
    assert moved.status_code in (301, 307, 308) and moved.headers['location'] == '/dev/'
    assert client.get('/').status_code == 200                   # the app's page is still at /
