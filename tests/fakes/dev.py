"""Stand-ins for the developer page's tools (desktalk/ports.py: TestRunner, TracePhotos, PiLogReader). They pass
the same contracts as the real ones (tests/contracts/dev_contracts.py, test_trace_photos_contract.py and
pi_log_contract.py), but run nothing, open no file and reach no Pi."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from desktalk.domain import (
    PiLogLine,
    PiLogPage,
    PiLogSource,
    RunAlreadyGoing,
    RunStatus,
    StepStatus,
    TestItem,
    TestOutcome,
    TracePhoto,
    newest_trace_photos,
)
from tests.fakes.clock import FakeClock

CHECK = 'check'                                     # RunStatus.what for "Run everything"


class FakeTestRunner:
    """Knows the tests in `items` and runs nothing: a run finishes as soon as status() is called.

    `results`: test id → its outcome (a test not in it passes). `checks`: each "Run everything" step's name →
    the exit code it finishes with. `collect_error`: what collect() raises instead, like the real one when the
    tests can't be listed (a RuntimeError with prompts.yaml → dev.cannot_list_tests). `started` records every
    run started, as ('check', []) or ('tests', ids); `closed` says close() was called."""

    def __init__(self, items: Sequence[TestItem] = (), results: Mapping[str, TestOutcome] | None = None,
                 checks: Mapping[str, int] | None = None, clock: FakeClock | None = None,
                 collect_error: Exception | None = None):
        self.items = list(items)
        self.results = dict(results or {})
        self.checks = dict(checks if checks is not None else {'Fast tests': 0})
        self.clock = clock or FakeClock()
        self.collect_error = collect_error
        self.started: list[tuple[str, list[str]]] = []
        self.closed = False                         # close() was called (the app stopped)
        self._known: set[str] = set()
        self._runs: dict[str, RunStatus] = {}
        self._asked: dict[str, list[str]] = {}

    def collect(self) -> list[TestItem]:
        if self.collect_error is not None:
            raise self.collect_error
        self._known = {item.id for item in self.items} | {item.file for item in self.items}
        return list(self.items)

    def start_check(self) -> str:
        self._refuse_while_running()
        self.started.append((CHECK, []))
        steps = tuple(StepStatus(name, 'running' if i == 0 else 'waiting', None) for i, name in enumerate(self.checks))
        return self._start(CHECK, steps, [])

    def start_tests(self, ids: list[str]) -> str:
        unknown = [i for i in ids if i not in self._known]
        if not ids or unknown:
            raise ValueError(f'not a collected test: {", ".join(unknown) or "(none asked for)"}')
        self._refuse_while_running()
        self.started.append(('tests', list(ids)))
        return self._start(' '.join(ids), (), list(ids))

    def status(self, run_id: str, output_from: int) -> RunStatus:
        run = self._runs[run_id]
        if run.state == 'running':
            run = self._finish(run)
            self._runs[run_id] = run
        return replace(run, output=run.output[output_from:], output_end=len(run.output))

    def stop(self, run_id: str) -> None:
        run = self._runs.get(run_id)
        if run is not None and run.state == 'running':
            steps = tuple(replace(s, state='stopped') if s.exit_code is None else s for s in run.steps)
            output = run.output + 'stopped\n'
            self._runs[run_id] = replace(run, state='stopped', finished=self.clock.now(), steps=steps,
                                         output=output, output_end=len(output))

    def close(self) -> None:
        self.closed = True
        for run_id in list(self._runs):
            self.stop(run_id)

    def _refuse_while_running(self) -> None:
        if any(run.state == 'running' for run in self._runs.values()):
            raise RunAlreadyGoing('A run is already going.')

    def _start(self, what: str, steps: tuple[StepStatus, ...], ids: list[str]) -> str:
        run_id = f'run-{len(self._runs) + 1}'
        self._runs[run_id] = RunStatus(run_id, what, 'running', self.clock.now(), None, steps, (), '', 0)
        self._asked[run_id] = ids
        return run_id

    def _finish(self, run: RunStatus) -> RunStatus:
        if run.what == CHECK:
            steps = tuple(StepStatus(name, 'passed' if code == 0 else 'failed', code)
                          for name, code in self.checks.items())
            output = ''.join(f'{s.name}: {s.state}\n' for s in steps)
            state = 'passed' if all(s.exit_code == 0 for s in steps) else 'failed'
            return replace(run, state=state, finished=self.clock.now(), steps=steps, output=output,
                           output_end=len(output))
        asked = self._asked[run.run_id]
        tests = [item.id for item in self.items if item.id in asked or item.file in asked]
        outcomes = tuple(self.results.get(i, TestOutcome(i, 'passed', 0.0, '')) for i in tests)
        counts = {kind: sum(o.outcome == kind for o in outcomes) for kind in ('passed', 'failed', 'skipped', 'error')}
        output = ''.join(f'{o.id} {o.outcome.upper()}\n' for o in outcomes)
        output += ', '.join(f'{n} {kind}' for kind, n in counts.items() if n) + '\n'
        state = 'failed' if counts['failed'] or counts['error'] else 'passed'
        return replace(run, state=state, finished=self.clock.now(), outcomes=outcomes, output=output,
                       output_end=len(output))


class FakeTracePhotos:
    """Each object's story pictures, in memory: add(photo, jpeg) keeps one, and only the newest `timed_kept` timed
    pictures and `steps_kept` step pictures per kind of object stay (like the real files)."""

    def __init__(self, timed_kept: int = 6, steps_kept: int = 24):
        self._timed_kept = timed_kept
        self._steps_kept = steps_kept
        self._photos: dict[str, list[TracePhoto]] = {}
        self._jpegs: dict[str, bytes] = {}

    def add(self, photo: TracePhoto, jpeg: bytes) -> None:
        self._jpegs[photo.id] = jpeg
        everything = [*self._photos.get(photo.label, []), photo]
        kept = newest_trace_photos(everything, self._timed_kept, self._steps_kept)
        for gone in {p.id for p in everything} - {p.id for p in kept}:
            self._jpegs.pop(gone, None)
        self._photos[photo.label] = kept

    def photos(self, label: str) -> list[TracePhoto]:
        return list(self._photos.get(label, []))

    def jpeg(self, photo_id: str) -> bytes | None:
        return self._jpegs.get(photo_id)


class FakePiLog:
    """The Pi log tab's reader with no ssh and no Pi: `prints` is each source's name → the lines its log prints.
    Reading a source hands them all out at once (kind 'line', state 'connected'), numbered on from the last number
    given out, so a switch or a restart after close() never reuses one. `asked` records every read() as
    (source, after); `closed` counts the close() calls."""

    name = 'pi log'

    def __init__(self, sources: Sequence[PiLogSource] = (), prints: Mapping[str, Sequence[str]] | None = None,
                 clock: FakeClock | None = None, check_every_sec: float = 1.0):
        self._sources = list(sources)
        self.prints = {name: list(lines) for name, lines in (prints or {}).items()}
        self.clock = clock or FakeClock()
        self.check_every_sec = check_every_sec      # what tick() asks the Supervisor to wait
        self.asked: list[tuple[str, int]] = []
        self.closed = 0
        self._reading: str | None = None
        self._kept: list[PiLogLine] = []
        self._last = 0                              # the last number given out
        self._let_go = 0                            # lines up to this number aren't kept any more

    def sources(self) -> list[PiLogSource]:
        return list(self._sources)

    def read(self, source: str, after: int) -> PiLogPage:
        self.asked.append((source, after))
        if source not in {known.name for known in self._sources}:
            raise KeyError(f'no Pi log called {source}')
        if source != self._reading:
            self._let_go, self._reading = self._last, source
            self._kept = [PiLogLine(self._last + i, text, 'line', self.clock.now())
                          for i, text in enumerate(self.prints.get(source, []), start=1)]
            self._last += len(self._kept)
        lines = tuple(line for line in self._kept if line.number > after)
        return PiLogPage(source, 'connected', '', None, lines, self._last, after < self._let_go)

    def close(self) -> None:
        self.closed += 1
        self._reading, self._kept, self._let_go = None, [], self._last

    def tick(self, now: float) -> float:
        return self.check_every_sec
