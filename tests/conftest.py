import random
import struct

import pytest


@pytest.fixture
def rnd():
    r = random.Random(1234)
    return lambda n: bytes(r.getrandbits(8) for _ in range(n))


# A tiny hand-assembled 68000 program (big endian words). Addresses are
# relative to BASE. No game code anywhere in the tests.
BASE = 0x1000
CODE = bytes.fromhex(
    '7005'          # 1000 moveq  #5,d0
    '4e75'          # 1002 rts
    '41f900002000'  # 1004 lea    $2000.l,a0
    '3080'          # 100a move.w d0,(a0)
    '4e75'          # 100c rts
    '6100fff6'      # 100e bsr    $1006?  -> fixed below
    '4e75'
)
# bsr target: 0x100e+2 + disp; we want 0x1004 => disp = 0x1004-0x1010 = -0xc = 0xfff4
CODE = CODE[:0x0e] + bytes.fromhex('6100fff4') + CODE[0x12:]


@pytest.fixture
def code():
    return BASE, CODE


def be(*words):
    return b''.join(struct.pack('>H', w) for w in words)


# --- 1.0.41: markers and required tools --------------------------------------------------------------------------
# browser: the test drives a browser through playwright (minutes for the whole set); timing: it holds wall-clock
# behaviour to a limit (dropped frames, jitter, latency) and can fail on a loaded machine. Both are set from the
# test's own source, so a new test needs no decoration:  pytest -m "not browser"  is the fast suite.
# AREK_REQUIRE_TOOLS=1 (CI): a test skipped for want of a C compiler or node FAILS - a suite that skips its core
# without a word is green for the wrong reason.
import inspect
import os

_REQUIRED = ('no C compiler', 'no node')


def marks_of(src, name, module=''):
    """(browser, timing) for a test by its source, its name and its module's name. 1.20.1: a browser test of a smoothness
    module is a timing test too - four tests of test_web_smooth.py measure through the module's helper, so their own
    source does not say `websmooth`: at a load of 9 a core (2026-12-10, three sessions' parity sets) two of them failed
    without a second try, on a change that touches no page."""
    browser = 'playwright' in src or 'websmooth' in src or 'webreplay' in src or 'webtest.run' in src or '_fidelity(' in src   # 1.23.0: test_web_fidelity's helper
    timing = 'websmooth' in src or 'smooth' in name or 'latency' in name or 'real_time' in name or ('playwright' in src and 'smooth' in module)
    return browser, timing


def pytest_collection_modifyitems(config, items):
    for item in items:
        try:
            src = inspect.getsource(item.function)
        except (OSError, TypeError, AttributeError):
            continue
        browser, timing = marks_of(src, item.name, getattr(item.module, '__name__', ''))
        if browser:
            item.add_marker(pytest.mark.browser)
        if timing:
            item.add_marker(pytest.mark.timing)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.skipped and os.environ.get('AREK_REQUIRE_TOOLS') and not hasattr(rep, 'wasxfail'):
        reason = rep.longrepr[2] if isinstance(rep.longrepr, tuple) else str(rep.longrepr)
        if any(r in reason for r in _REQUIRED):
            rep.outcome = 'failed'
            rep.longrepr = 'AREK_REQUIRE_TOOLS: %s' % reason


# --- 1.19.1: a timing test on a loaded machine ---------------------------------------------------------------------
# A `timing` test measures what a browser does in real time (frames made in 3 s, jitter). When other work loads the
# machine it fails although nothing changed: on 2026-12-03 two game sessions ran parity sets (load average 11-19 on 10
# cores) and test_smooth_on_the_scene_page made 76 frames for "more than 100" - on the released sources too - and
# passed alone at the seventh try. A gate that fails for no reason of its own guards worse: such a test is run again -
# after the machine has had time to calm down - up to AREK_TIMING_TRIES times (5; 1 = no second try). A real break
# fails every time; a test that needed another try is named at the end of the run with the loads it met.
import sys
import time

TIMING_TRIES = int(os.environ.get('AREK_TIMING_TRIES', '5'))
TIMING_WAIT = float(os.environ.get('AREK_TIMING_WAIT', '90'))      # seconds to wait for a calmer machine before a try
_RETRIED = []


def machine_load():
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1)
    except (OSError, AttributeError):
        return 0.0


def wait_for_calm(limit=0.7, longest=None, sleep=time.sleep, load=machine_load):
    """Sleep until the 1-minute load per core is under ``limit`` or ``longest`` seconds are over; returns the load."""
    longest = TIMING_WAIT if longest is None else longest
    waited = 0.0
    while load() >= limit and waited < longest:
        sleep(5)
        waited += 5
    return load()


def retry_timing(run, tries=None, calm=wait_for_calm, note=None):
    """``run()`` again while it raises AssertionError, at most ``tries`` times, a wait for a calmer machine between
    two tries. Returns the number of tries it took; the last AssertionError goes out when none passed. Another
    exception is not a matter of timing and goes out at once."""
    tries = TIMING_TRIES if tries is None else tries
    loads = []
    for k in range(1, tries + 1):
        try:
            run()
        except AssertionError:
            loads.append(round(machine_load(), 2))
            if k == tries:
                if note is not None:
                    note(k, loads, False)
                raise
            calm()
            continue
        if k > 1 and note is not None:
            note(k, loads, True)
        return k


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    outcome = yield
    if outcome.excinfo is None or item.get_closest_marker('timing') is None or TIMING_TRIES < 2:
        return
    if not issubclass(outcome.excinfo[0], AssertionError):
        return
    first = round(machine_load(), 2)

    def note(k, loads, passed):
        _RETRIED.append((item.nodeid, k + 1, [first] + loads, passed))
    wait_for_calm()
    try:
        retry_timing(item.runtest, TIMING_TRIES - 1, note=note)
    except AssertionError:
        outcome.force_exception(sys.exc_info()[1])       # the last try's failure, not the first one's
        return
    if not any(n == item.nodeid for n, *_ in _RETRIED):
        _RETRIED.append((item.nodeid, 2, [first], True))
    outcome.force_result(None)


def pytest_terminal_summary(terminalreporter):
    if not _RETRIED:
        return
    terminalreporter.section('timing tests that were run again (a loaded machine)')
    for nodeid, tries, loads, passed in _RETRIED:
        terminalreporter.line('%s: %s at try %d; load per core at the failed tries %s'
                              % (nodeid, 'passed' if passed else 'FAILED', tries, ' '.join('%.2f' % x for x in loads)))
