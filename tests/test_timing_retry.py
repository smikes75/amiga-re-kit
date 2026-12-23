"""The second chance of a timing test on a loaded machine (tests/conftest.py, kit 1.19.1): a test that measures a
browser in real time is run again when it fails, after a wait for a calmer machine; a real break fails every time."""
import inspect

import pytest

import conftest


def test_a_timing_test_gets_more_tries_and_a_break_fails_them_all():
    calls, waits, notes = [], [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise AssertionError('76 frames')
    assert conftest.retry_timing(flaky, tries=5, calm=lambda: waits.append(1), note=lambda *a: notes.append(a)) == 3
    assert len(calls) == 3 and len(waits) == 2 and notes[0][0] == 3 and notes[0][2] is True and len(notes[0][1]) == 2

    def broken():
        calls.append(1)
        raise AssertionError('always')
    del calls[:], waits[:], notes[:]
    with pytest.raises(AssertionError, match='always'):
        conftest.retry_timing(broken, tries=4, calm=lambda: waits.append(1), note=lambda *a: notes.append(a))
    assert len(calls) == 4 and len(waits) == 3 and notes[0][2] is False        # every try made, the last failure goes out

    def crash():
        calls.append(1)
        raise ValueError('not a matter of timing')
    del calls[:]
    with pytest.raises(ValueError):
        conftest.retry_timing(crash, tries=4, calm=lambda: None)
    assert len(calls) == 1
    assert conftest.retry_timing(lambda: None, tries=1) == 1                   # one try: as before


def test_the_wait_for_a_calm_machine_ends():
    loads = iter([3.0, 2.0, 0.5, 0.5])
    slept = []
    assert conftest.wait_for_calm(limit=0.7, longest=60, sleep=slept.append, load=lambda: next(loads)) == 0.5 and slept == [5, 5]
    slept = []
    conftest.wait_for_calm(limit=0.7, longest=20, sleep=slept.append, load=lambda: 9.0)
    assert slept == [5, 5, 5, 5]                                               # never calm: the wait still ends


def test_a_browser_test_that_measures_through_a_helper_gets_the_second_try():
    """1.20.1: test_web_smooth.py's browser tests measure through the module's helper `_run`; those whose own source
    and name say neither `websmooth`, `smooth` nor `latency` had no second try on a loaded machine. (This test's own
    name avoids those words: it measures nothing.)"""
    import test_web_smooth as m
    tests = {n: inspect.getsource(f) for n, f in vars(m).items() if n.startswith('test_') and callable(f)}
    in_browser = sorted(n for n, src in tests.items() if 'playwright' in src)
    assert len(in_browser) == 7
    for n in in_browser:
        assert conftest.marks_of(tests[n], n, m.__name__) == (True, True), n
    without_the_module = [n for n in in_browser if not conftest.marks_of(tests[n], n)[1]]
    assert without_the_module == ['test_keys_on_the_player_in_the_browser', 'test_measure_the_synthetic_page_in_chromium',
                                  'test_measure_the_synthetic_page_without_interpolation', 'test_messages_mode_runs_dry_under_stalls',
                                  'test_the_displays_rhythm_on_the_page']
    assert conftest.marks_of("pytest.importorskip('playwright')", 'test_the_page_loads', 'test_web_test') == (True, False)
    assert conftest.marks_of('x = 1', 'test_adf_info', 'test_adf') == (False, False)
