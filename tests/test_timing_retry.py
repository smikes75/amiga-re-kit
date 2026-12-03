"""The second chance of a timing test on a loaded machine (tests/conftest.py, kit 1.19.1): a test that measures a
browser in real time is run again when it fails, after a wait for a calmer machine; a real break fails every time."""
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
