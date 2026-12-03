#!/usr/bin/env python3
"""Headless tests for #522: a DRY SLDEA run checks that its SG channel is
at rest before it starts (no hardware, no Tk).

The gap: the checkbox read "DRY RUN - HV OFF", but a DRY worker never
touches the signal generator and the start gate never looked at it. A
channel an earlier Apply, a stepped capture or the front panel left ON at
a level kept driving the Trek through a run whose records said dry. What
is pinned here:

* With the SG connected, a DRY start reads the run's channel (OUTP?, and
  BSWV? only when ON, both echo-checked, under the SG's I/O lock) and is
  refused when its output is ON, at the first gate call and again at the
  commit re-check. A read that fails refuses too.
* An OFF channel starts, and the start line says it was checked. With no
  SG the run starts and the start line says "SG not checked".
* A DRY run with the SG connected is held off by a Signal Gen tab command
  in flight, before any read (tests/test_sldea_interlock.py).
* Only the run's own channel counts; LIVE runs read nothing new.
* The checkbox says what the software controls, and the manual pipeline's
  callouts follow the new label.

The start path runs on the stub app from tests/test_sldea_interlock.py,
whose fake SG answers OFF unless a test sets `outp_on[channel]`.

Run: .venv/bin/python tests/test_sldea_dry_at_rest.py
"""
import inspect as _inspect
import json as _json
import os as _os
import sys as _sys
import tempfile as _tempfile
import threading as _threading

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_sys.path.insert(0, _ROOT)
_sys.path.insert(0, _HERE)

import gui  # noqa: E402
import instruments  # noqa: E402
from test_sldea_interlock import (  # noqa: E402
    BUSY, LIVE_OK, _App, _MB, _assert_refused, _patched)

G = gui.InstrumentControlGUI
LABEL = "DRY RUN (sends nothing to the SG)"


class _ReadSG:
    """Fake SG for the module-level check alone: answers from `outp` and
    `bswv` (an Exception instance raises), records each call with its
    check_echo flag, and whether another thread could take the SG's I/O
    lock while it answered."""

    def __init__(self, outp=None, bswv=None):
        self.outp = {'state': False} if outp is None else outp
        self.bswv = {'WVTP': 'DC', 'OFST': 0.5} if bswv is None else bswv
        self.calls = []
        self.lock_free = []

    def _other_thread_can_lock(self):
        got = []

        def probe():
            lock = instruments._io_lock(self)
            ok = lock.acquire(blocking=False)
            if ok:
                lock.release()
            got.append(ok)
        t = _threading.Thread(target=probe)
        t.start()
        t.join(5)
        return got[0]

    def _answer(self, name, value, check_echo):
        self.calls.append((name, check_echo))
        self.lock_free.append(self._other_thread_can_lock())
        if isinstance(value, Exception):
            raise value
        return value

    def get_output_dict(self, channel, check_echo=False):
        self.calls.append(('ch', channel))
        return self._answer('OUTP?', self.outp, check_echo)

    def get_basic_wave_dict(self, channel, check_echo=False):
        return self._answer('BSWV?', self.bswv, check_echo)


# --------------------------------------------------------------------------
# sldea_dry_sg_refusal on its own
# --------------------------------------------------------------------------

def test_an_off_channel_is_clear_and_reads_only_its_output():
    sg = _ReadSG()
    assert gui.sldea_dry_sg_refusal(sg, 1) is None
    assert sg.calls == [('ch', 1), ('OUTP?', True)], sg.calls


def test_an_on_channel_is_refused_with_its_wave_and_offset():
    sg = _ReadSG(outp={'state': True}, bswv={'WVTP': 'DC', 'OFST': 0.5})
    short, full = gui.sldea_dry_sg_refusal(sg, 2)
    assert 'SG CH2' in short and 'ON' in short, short
    assert full.startswith("SG CH2 output is ON (DC, offset 0.5 V)."), full
    assert "A DRY run sends nothing to the generator, but the Trek can " \
           "still be live. Switch CH2 OFF first" in full, full
    assert sg.calls == [('ch', 2), ('OUTP?', True), ('BSWV?', True)], \
        sg.calls


def test_both_reads_hold_the_sgs_io_lock():
    """No other thread's query can land between OUTP? and BSWV? (or take
    a reply meant for them)."""
    sg = _ReadSG(outp={'state': True})
    gui.sldea_dry_sg_refusal(sg, 1)
    assert sg.lock_free == [False, False], sg.lock_free


def test_an_on_channel_whose_wave_cannot_be_read_is_still_refused():
    sg = _ReadSG(outp={'state': True}, bswv=TimeoutError('VI_ERROR_TMO'))
    short, full = gui.sldea_dry_sg_refusal(sg, 1)
    assert 'ON' in short, short
    assert "SG CH1 output is ON (waveform and offset not read)" in full, full


def test_an_output_that_cannot_be_read_refuses_the_run():
    for err in (TimeoutError('VI_ERROR_TMO'),
                ValueError("C1:OUTP? got a reply that is not its own"),
                OSError(19, 'No such device')):
        sg = _ReadSG(outp=err)
        short, full = gui.sldea_dry_sg_refusal(sg, 1)
        assert 'did not answer' in short, short
        assert 'not known to be OFF' in full, full
        assert type(err).__name__ in full, full
        assert [c for c in sg.calls if c[0] == 'BSWV?'] == [], sg.calls


def test_a_long_error_is_cut_short():
    sg = _ReadSG(outp=RuntimeError('x' * 500))
    _short, full = gui.sldea_dry_sg_refusal(sg, 1)
    assert 'x' * 200 not in full and '...' in full, full


def test_the_real_driver_parse_decides_on_and_off():
    """BK4055B's own parse and echo check behind the gate, with `ask`
    answering as the instrument's echo does ('C1:OUTP ON,LOAD,HZ,...',
    instruments.BK4055B.get_output_dict). A reply left over from another
    query refuses rather than reading as OFF."""
    def driver(replies):
        sg = instruments.BK4055B.__new__(instruments.BK4055B)
        sg.ask = lambda cmd: replies[cmd]
        return sg
    off = driver({'C1:OUTP?': 'C1:OUTP OFF,LOAD,HZ,PLRT,NOR'})
    assert gui.sldea_dry_sg_refusal(off, 1) is None
    on = driver({'C1:OUTP?': 'C1:OUTP ON,LOAD,HZ,PLRT,NOR',
                 'C1:BSWV?': 'C1:BSWV WVTP,DC,OFST,0.5V'})
    _short, full = gui.sldea_dry_sg_refusal(on, 1)
    assert "SG CH1 output is ON (DC, offset 0.5 V)" in full, full
    stale = driver({'C1:OUTP?': 'C1:BSWV WVTP,DC,OFST,0.5V'})
    short, _full = gui.sldea_dry_sg_refusal(stale, 1)
    assert 'did not answer' in short, short
    other = driver({'C1:OUTP?': 'C2:OUTP OFF,LOAD,HZ,PLRT,NOR'})
    assert gui.sldea_dry_sg_refusal(other, 1) is not None


# --------------------------------------------------------------------------
# ▶ Run, end to end on the stub app
# --------------------------------------------------------------------------

def test_a_dry_start_on_an_on_channel_is_refused_at_the_top():
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1)
        app.sg.outp_on[1] = True
        app.sldea_run()
        _assert_refused(app, mb)
        msg = mb.message(BUSY)
        assert "SG CH1 output is ON (DC, offset 0.5 V)" in msg, msg
        assert "Switch CH1 OFF first" in msg, msg
        assert any(l.startswith('run refused') and 'SG CH1' in l
                   for l in app.lines), app.lines
        assert app.sg.writes == [], app.sg.writes


def test_a_channel_switched_on_during_the_dialogs_is_refused_at_commit():
    """The second gate call reads again: an operator who switched CH1 on
    while the pre-flight was open does not get a dry run on it."""
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1)
        app.on_preflight = lambda: app.sg.outp_on.__setitem__(1, True)
        app.sldea_run()
        assert 'preflight' in app.events
        _assert_refused(app, mb, at_top=False)
        assert "SG CH1 output is ON" in mb.message(BUSY)
        outp_reads = [r for r in app.sg.reads if r[0] == 'OUTP?']
        assert outp_reads == [('OUTP?', 1)] * 2, app.sg.reads
        assert app.sg.writes == [], app.sg.writes


def test_an_off_channel_starts_and_its_start_line_says_it_was_checked():
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1)
        app.sldea_run()
        assert app.worker_done.wait(5) and mb.calls == [], mb.calls
        assert app._sldea_running and app.worker_args[6] is True
        [start] = [l for l in app.lines if l.startswith('DRY-RUN start')]
        assert '[SG CH1 checked: output OFF]' in start, start
        # both gate calls read the run's channel, and only its output
        assert app.sg.reads == [('OUTP?', 1)] * 2, app.sg.reads
        assert app.sg.writes == [], app.sg.writes


def test_no_sg_starts_and_its_start_line_says_not_checked():
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1)
        app.sg = None
        app.sldea_run()
        assert app.worker_done.wait(5) and mb.calls == [], mb.calls
        [start] = [l for l in app.lines if l.startswith('DRY-RUN start')]
        assert '[SG not checked: not connected]' in start, start


def test_only_the_runs_own_channel_counts():
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=2)
        app.sg.outp_on[1] = True              # the other channel is ON
        app.sldea_run()
        assert app.worker_done.wait(5) and mb.calls == [], mb.calls
        assert app.sg.reads == [('OUTP?', 2)] * 2, app.sg.reads
        [start] = [l for l in app.lines if l.startswith('DRY-RUN start')]
        assert '[SG CH2 checked: output OFF]' in start, start


def test_a_live_run_reads_nothing_new_and_logs_no_sg_note():
    """A LIVE run sets its channel up itself; the at-rest read is DRY
    only, and so is the start line's SG note."""
    mb = _MB(LIVE_OK)
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        app.sg.outp_on[1] = True
        app.sldea_run()
        assert app.worker_done.wait(5), app.lines
        assert app.sg.reads == [], app.sg.reads
        [start] = [l for l in app.lines if l.startswith('LIVE HV start')]
        assert 'SG CH' not in start and 'not checked' not in start, start


def test_the_conflicts_name_the_on_channel_beside_other_reasons():
    """An ON channel is one more reason in the same list, so a DRY run
    blocked for two things names both at once."""
    app = _App('.', dry=True, sgch=1)
    app.sg.outp_on[1] = True
    app._bg_busy.add('camera-ctrl')
    reasons, ask, job = app._sldea_start_conflicts(1, True)
    shorts = [s for s, _ in reasons]
    assert ask is None and job is None
    assert any('camera adjustment' in s for s in shorts), shorts
    assert any('SG CH1' in s and 'ON' in s for s in shorts), shorts


# --------------------------------------------------------------------------
# The label, and the manual pipeline that points at it
# --------------------------------------------------------------------------

def test_the_checkbox_says_what_the_software_controls():
    for fn in (G._sldea_build_run_row, G._sldea_dry_toggle):
        src = _inspect.getsource(fn)
        assert f'"{LABEL}"' in src, fn.__name__
        assert '"DRY RUN — HV OFF"' not in src, fn.__name__


def test_the_manual_callouts_follow_the_new_label():
    """annotate.py and content.json find the checkbox by its text; left on
    the old label, the next manual build would lose those callouts."""
    with open(_os.path.join(_ROOT, 'docs', 'manual-src', 'annotate.py'),
              encoding='utf-8') as fh:
        annotate = fh.read()
    assert f'"match": "{LABEL}"' in annotate
    assert 'DRY RUN — HV OFF' not in annotate
    with open(_os.path.join(_ROOT, 'docs', 'manual-src', 'content.json'),
              encoding='utf-8') as fh:
        content = fh.read()
    _json.loads(content)
    assert f'"widget_text": "{LABEL}"' in content
    assert 'DRY RUN — HV OFF' not in content


def _run():
    # Failures are collected, not fatal (`#280`), as in the other suites.
    import traceback
    fns = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    failed = []
    for fn in fns:
        try:
            fn()
        except Exception:
            failed.append((fn.__name__, traceback.format_exc()))
            print(f"FAIL {fn.__name__}")
            continue
        print(f"ok  {fn.__name__}")
    if not failed:
        print(f"\n{len(fns)} tests passed")
        return 0
    head = f"{len(failed)} of {len(fns)} tests failed"
    print(f"\n{head}")
    for name, tb in failed:
        print(f"===== FAIL {name} =====")
        print(tb.rstrip('\n'))
    print(f"===== end {head} =====")
    return 1


if __name__ == '__main__':
    raise SystemExit(_run())
