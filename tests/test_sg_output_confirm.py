#!/usr/bin/env python3
"""Headless tests for the Signal Gen Output ON question (#520; no
hardware, no Tk).

Output ON sends only OUTP ON, so the channel energizes with whatever the
generator holds. With home wiring CH1 drives the Trek at 1 V = 1 kV, and
this box is the only consent on that path. It used to quote the offset
typed in the tab: wrong when an offset was typed but not Applied, when the
front panel changed since the last read, and for any non-DC waveform (a
10 Vpp SINE read "offset 0 V"). What is pinned here:

* the box text comes from a background read of the channel through the
  real _sg_fetch_channel, never from the tab's inputs, and names the
  waveform, amplitude, offset, the peak in V and kV, load, polarity,
  burst and ARB name;
* a failed or unusable read says "Could not read CH<n> from the
  generator", and the box defaults to No either way;
* the read runs before the box, on the sg-io busy key, and nothing is
  written unless the operator answers Yes;
* what was checked before the read (LIVE run, SG sweep, the handle, the
  window closing) is checked again after Yes, since the tab stays live
  while the read and the box are up;
* Output OFF stays one click: no read, no box.

Everything drives the REAL methods on a Tk-free stub app, against a fake
signal generator with a state of its own.

Run: .venv/bin/python tests/test_sg_output_confirm.py
"""
import contextlib as _contextlib
import os as _os
import sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)

import gui  # noqa: E402

G = gui.InstrumentControlGUI
Q = gui.SG_ON_Q
TREK = "1 V = 1 kV at the DEA"


class _Var:
    """Tk variable / Entry stand-in: get() and set()."""

    def __init__(self, value=''):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _Label:
    def __init__(self):
        self.text = None

    def config(self, text=None, **_kw):
        if text is not None:
            self.text = text


class _FakeSG:
    """BK4055B stand-in holding a channel state of its own, in the shapes
    the driver's parsers return. Records reads and writes in one timeline;
    with `fail` set, the BSWV read raises."""

    def __init__(self, bswv=None, outp=None, burst=None, sync=False,
                 arb=None, fail=None):
        self.bswv = dict(bswv or {'WVTP': 'SINE', 'FRQ': 1000.0,
                                  'AMP': 4.0, 'OFST': 1.0})
        self.outp = dict(outp or {'state': False, 'load': 'HZ',
                                  'polarity': 'NOR'})
        self.burst = dict(burst or {'STATE': 'OFF'})
        self.sync = sync
        self.arb = arb
        self.fail = fail
        self.timeline = []
        self.writes = []

    def get_basic_wave_dict(self, ch):
        self.timeline.append(('read', 'bswv', ch))
        if self.fail is not None:
            raise self.fail
        return dict(self.bswv)

    def get_output_dict(self, ch):
        self.timeline.append(('read', 'outp', ch))
        return dict(self.outp)

    def get_burst_dict(self, ch):
        self.timeline.append(('read', 'burst', ch))
        return dict(self.burst)

    def get_sync(self, ch):
        self.timeline.append(('read', 'sync', ch))
        return self.sync

    def get_arb_dict(self, ch):
        self.timeline.append(('read', 'arb', ch))
        return {'index': 2, 'name': self.arb}

    def set_output(self, ch, on):
        self.timeline.append(('write', 'set_output', ch, on))
        self.writes.append(('set_output', ch, on))


class _MB:
    """tkinter.messagebox stand-in: records (kind, title, message, kw). A
    question is answered from `answers` by title (a value, or a callable
    run while the box would be up); one it has no answer for fails."""

    def __init__(self, answers=None):
        self.answers = dict(answers or {})
        self.calls = []

    def askyesno(self, title, message, **kw):
        self.calls.append(('askyesno', title, message, kw))
        if title not in self.answers:
            raise AssertionError(f"unexpected question: {title!r}")
        answer = self.answers[title]
        return answer() if callable(answer) else answer

    def __getattr__(self, name):
        if name.startswith('show'):
            def show(title, message, **kw):
                self.calls.append((name, title, message, kw))
            return show
        raise AttributeError(name)

    def questions(self):
        return [c for c in self.calls if c[0] == 'askyesno']

    def text(self):
        (q,) = self.questions()
        return q[2]


def _channel_widgets():
    """The tab's INPUTS, deliberately unlike the fake's state: DC, 0 V."""
    return {'waveform': _Var('DC'), 'freq': _Var('1000'),
            'amp': _Var('1'), 'offset': _Var('0'), 'output': _Var(False),
            'load': _Var('50'), 'polarity': _Var('INVT')}


class _App:
    """Just enough app for the Output button: the real methods under test,
    stubs for Tk. `_run_bg` runs the job inline and records its busy key;
    with `bg_refuse` > 0 it refuses that many jobs first, as a busy key
    would."""
    sg_toggle_output = G.sg_toggle_output
    _sg_fetch_channel = G._sg_fetch_channel
    _sg_live_locked = G._sg_live_locked
    _sg_sweep_locked = G._sg_sweep_locked

    def __init__(self, sg=None):
        self.sg = sg if sg is not None else _FakeSG()
        self.status_bar = _Label()
        self.sg_channel_widgets = {1: _channel_widgets(),
                                   2: _channel_widgets()}
        self._sldea_live_ch = None
        self._sg_sweep_ch = None
        self.sg_sweeping = False
        self._app_closing = False
        self.bg, self.bg_refuse, self.out_btn = [], 0, []

    def _run_bg(self, work, done, busy=None, quiet=False):
        if self.bg_refuse > 0:
            self.bg_refuse -= 1
            return False
        self.bg.append(busy)
        result = error = None
        try:
            result = work()
        except Exception as e:
            error = e
        done(result, error)
        return True

    def _sg_set_output_button(self, ch, on):
        self.out_btn.append((ch, on))


@_contextlib.contextmanager
def _patched(mb):
    saved = gui.messagebox
    gui.messagebox = mb
    try:
        yield mb
    finally:
        gui.messagebox = saved


def _press_on(app, answer, ch=1):
    with _patched(_MB({Q: answer})) as mb:
        app.sg_toggle_output(ch)
    return mb


# --------------------------------------------------------------------------
# The box text comes from the generator
# --------------------------------------------------------------------------

def test_the_box_quotes_the_generator_not_the_inputs():
    """Done-when 1: SINE 4 Vpp, offset 1 V on the box; DC 0 V in the tab."""
    app = _App()
    mb = _press_on(app, True)
    text = mb.text()
    assert "Waveform: SINE" in text, text
    assert "Amplitude: 4 Vpp" in text, text
    assert "Offset: 1 V" in text, text
    assert ("Peak: 3 V = 3 kV at the DEA if this channel feeds the Trek"
            in text), text
    assert "Load: High-Z" in text and "Polarity: NOR" in text, text
    assert "Burst: off" in text, text
    assert "DC" not in text and "INVT" not in text and "50 ohm" not in text
    assert TREK in text, text
    assert mb.questions()[0][3] == {'default': 'no'}
    assert app.sg.writes == [('set_output', 1, True)], app.sg.writes
    assert app.sg_channel_widgets[1]['output'].get() is True
    assert app.out_btn == [(1, True)]


def test_the_read_comes_first_in_the_background_and_no_writes_on_no():
    app = _App()
    seen = []

    def answer():
        seen.extend(app.sg.timeline)
        return False

    mb = _press_on(app, answer)
    assert len(mb.questions()) == 1
    assert seen and all(e[0] == 'read' for e in seen), seen
    assert ('read', 'bswv', 1) in seen and ('read', 'outp', 1) in seen
    assert all(e[2] == 1 for e in seen), "read the other channel"
    assert app.bg == ['sg-io'], app.bg
    assert app.sg.writes == [], app.sg.writes
    assert app.sg_channel_widgets[1]['output'].get() is False
    assert app.out_btn == []


def test_a_failed_read_says_so_and_defaults_to_no():
    """Done-when 2."""
    app = _App(_FakeSG(fail=IOError('BSWV? timed out')))
    mb = _press_on(app, False)
    text = mb.text()
    assert "Could not read CH1 from the generator" in text, text
    assert "BSWV? timed out" in text, text
    assert "Peak" not in text and "SINE" not in text and "DC" not in text
    assert TREK in text, text
    assert mb.questions()[0][3] == {'default': 'no'}
    assert app.sg.writes == []


def test_an_unusable_read_is_a_failed_read():
    for data in (None, {}, {'fetched': 1}, {'bswv': None, 'outp': {}},
                 {'bswv': {}, 'outp': 'ON'}):
        text = gui.sg_output_on_text(2, data)
        assert "Could not read CH2 from the generator" in text, (data, text)
        assert "Peak" not in text, text


def test_after_a_failed_read_yes_is_still_the_operators_call():
    app = _App(_FakeSG(fail=IOError('gone')))
    _press_on(app, True)
    assert app.sg.writes == [('set_output', 1, True)], app.sg.writes


def test_the_peak_covers_both_signs_and_dc_ignores_amplitude():
    cases = [
        ({'WVTP': 'SQUARE', 'AMP': 2.0, 'OFST': -1.5}, "Peak: 2.5 V = 2.5 kV"),
        ({'WVTP': 'SINE', 'AMP': 10.0, 'OFST': 0.0}, "Peak: 5 V = 5 kV"),
        ({'WVTP': 'DC', 'AMP': 4.0, 'OFST': -2.0}, "Peak: 2 V = 2 kV"),
        ({'WVTP': 'RAMP', 'AMP': 0.3, 'OFST': 0.1}, "Peak: 0.25 V = 0.25 kV"),
    ]
    for bswv, want in cases:
        data = {'bswv': bswv, 'outp': {'state': False, 'load': 'HZ',
                                       'polarity': 'NOR'}}
        text = gui.sg_output_on_text(1, data)
        assert want in text, (bswv, text)
    dc = gui.sg_output_on_text(1, {'bswv': {'WVTP': 'DC', 'AMP': 4.0,
                                            'OFST': -2.0},
                                   'outp': {}})
    assert "Amplitude: none (DC)" in dc and "Offset: -2 V" in dc, dc


def test_no_peak_is_claimed_when_it_cannot_be_computed():
    outp = {'state': False, 'load': 'HZ', 'polarity': 'NOR'}
    for bswv in ({'WVTP': 'NOISE', 'STDEV': 0.2, 'MEAN': 0.0},
                 {'WVTP': 'SINE', 'OFST': 1.0},
                 {'WVTP': 'SINE', 'AMP': '4V?', 'OFST': 1.0},
                 {'WVTP': 'DC'},
                 {'AMP': 1.0}):
        text = gui.sg_output_on_text(1, {'bswv': bswv, 'outp': outp})
        assert "Peak: unknown" in text, (bswv, text)
        assert " kV at the DEA if" not in text, text
    noise = gui.sg_output_on_text(
        1, {'bswv': {'WVTP': 'NOISE', 'STDEV': 0.2, 'MEAN': 0.0},
            'outp': outp})
    assert "stdev 0.2 V, mean 0 V" in noise, noise


def test_load_burst_arb_and_an_output_already_on_are_named():
    sg = _FakeSG(bswv={'WVTP': 'ARB', 'AMP': 2.0, 'OFST': 0.0},
                 outp={'state': True, 'load': '50', 'polarity': 'INVT'},
                 burst={'STATE': 'ON', 'TIME': 5.0, 'TRSR': 'MAN'},
                 arb='pulse')
    app = _App(sg)
    mb = _press_on(app, False)
    text = mb.text()
    assert "Load: 50 ohm" in text and "Polarity: INVT" in text, text
    assert "Burst: ON, 5 cycles, trigger MAN" in text, text
    assert "ARB: pulse" in text, text
    assert "already ON" in text, text
    assert "doubl" not in text.lower(), "no claim about 50 ohm doubling"


# --------------------------------------------------------------------------
# What happens around the box
# --------------------------------------------------------------------------

def test_output_off_needs_no_read_and_no_box():
    app = _App()
    app.sg_channel_widgets[1]['output'].set(True)
    with _patched(_MB()) as mb:
        app.sg_toggle_output(1)
    assert mb.calls == [], mb.calls
    assert app.sg.timeline == [('write', 'set_output', 1, False)]
    assert app.sg_channel_widgets[1]['output'].get() is False


def test_a_refused_read_opens_no_box_and_writes_nothing():
    app = _App()
    app.bg_refuse = 1
    with _patched(_MB()) as mb:
        app.sg_toggle_output(1)
    assert mb.calls == [] and app.sg.timeline == [], mb.calls


def test_a_live_run_claimed_while_the_box_was_up_blocks_the_write():
    app = _App()

    def answer():
        app._sldea_live_ch = 1
        return True

    mb = _press_on(app, answer)
    assert app.sg.writes == [], app.sg.writes
    assert [c[1] for c in mb.calls] == [Q, 'Channel in use — LIVE HV run']
    assert app.sg_channel_widgets[1]['output'].get() is False


def test_a_sweep_claimed_while_the_box_was_up_blocks_the_write():
    app = _App()

    def answer():
        app._sg_sweep_ch, app.sg_sweeping = 1, True
        return True

    mb = _press_on(app, answer)
    assert app.sg.writes == [], app.sg.writes
    assert [c[1] for c in mb.calls] == [Q, 'Channel in use — SG sweep']
    assert app._sg_sweep_ch == 1 and app.sg_sweeping, \
        "Yes on the Output box must not stop the sweep"


def test_a_claim_on_the_other_channel_does_not_block():
    app = _App()

    def answer():
        app._sldea_live_ch = 2
        return True

    _press_on(app, answer)
    assert app.sg.writes == [('set_output', 1, True)], app.sg.writes


def test_a_reconnect_or_disconnect_while_the_box_was_up_blocks_the_write():
    for replace in (lambda app: _FakeSG(), lambda app: None):
        app = _App()
        old = app.sg

        def answer():
            app.sg = replace(app)
            return True

        mb = _press_on(app, answer)
        assert old.writes == [], old.writes
        assert app.sg is None or app.sg.writes == []
        assert [c[0] for c in mb.calls] == ['askyesno', 'showwarning']
        assert "was not switched" in mb.calls[1][2]


def test_the_window_closing_while_the_box_was_up_blocks_the_write():
    app = _App()

    def answer():
        app._app_closing = True
        return True

    mb = _press_on(app, answer)
    assert app.sg.writes == [] and len(mb.calls) == 1, mb.calls


def test_the_tab_inputs_are_not_touched():
    app = _App()
    before = {k: v.get() for k, v in app.sg_channel_widgets[1].items()
              if k != 'output'}
    _press_on(app, False)
    after = {k: v.get() for k, v in app.sg_channel_widgets[1].items()
             if k != 'output'}
    assert before == after, (before, after)


def _run():
    # Failures are collected, not fatal (#280), as in the other suites.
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
