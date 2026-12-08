#!/usr/bin/env python3
"""Headless tests for #524: SG presets and bench profiles into a live
channel, and a bench profile that would switch the LCR bias ON (no
hardware, no Tk).

Loading an SG preset or a bench profile pushes waveform and levels into
each channel it holds. Into a channel whose output is ON that changes the
level at once, and SG CH1 drives the Trek at 1 V = 1 kV. What is pinned:

* each channel's output state is read (C<n>:OUTP?, echo-checked) before
  anything is written, and the BSWV? read only for a channel that is ON;
* a channel the box reads ON, whose Output button shows ON, or whose
  state could not be read gets one default-No question naming the current
  and new waveform, amplitude, offset and the new peak; No skips it whole
  (no write, fields unchanged) and Yes sends it; a channel that is OFF
  loads with no question;
* a channel a LIVE run owns is not read or asked about, and its apply
  refuses it as before; a busy SG loads nothing;
* the status line says what was sent and what was skipped, never
  "outputs untouched";
* a bench profile with the LCR bias ON asks first (default No) when the
  LCR is connected; No sends set_bias_enabled(False) and loads the rest;
  Yes sends it ON; with no LCR connected nothing is asked or sent.

Everything drives the REAL methods of gui.InstrumentControlGUI (the loads,
_sg_apply_state, _sg_fill_channel, apply_sg_channel, _apply_bench_profile,
apply_lcr_config) on a Tk-free stub app, against the recording fake SG and
message-box stand-in of tests/test_sg_sweep.py.

Run: .venv/bin/python tests/test_sg_live_load.py
"""
import contextlib as _contextlib
import os as _os
import shutil as _shutil
import sys as _sys
import tempfile as _tempfile
import time as _time
import types as _types
_TESTS = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, _os.path.dirname(_TESTS))
_sys.path.insert(0, _TESTS)

import bench_profiles  # noqa: E402
import gui  # noqa: E402
import test_sg_sweep as S  # noqa: E402  (fake SG, _MB, widget stand-ins)

G = gui.InstrumentControlGUI
LIVE_Q = gui.SG_LIVE_LOAD_Q
BIAS_Q = gui.LCR_BIAS_LOAD_Q
LIVE_LOCK = 'Channel in use — LIVE HV run'


class _Combo(S._Entry):
    """A Combobox stand-in that also answers widget['values']."""

    def __init__(self, value='', values=()):
        super().__init__(value)
        self.values = tuple(values)

    def __getitem__(self, key):
        assert key == 'values', key
        return self.values


def _channel_widgets():
    w = S._channel_widgets()
    w['polarity'] = _Combo('NOR', ('NOR', 'INVT'))
    for key, default in gui.SG_FIELD_DEFAULTS.items():
        w.setdefault(key, S._Entry(default))
    return w


class _FakeLCR:
    """BK894 stand-in: records every call, whatever its name."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)

        def record(*args, **kw):
            self.calls.append((name,) + args)
        return record

    def bias_sent(self):
        return [c[1] for c in self.calls if c[0] == 'set_bias_enabled']


class _App:
    """Just enough app for the preset and profile loads."""
    sg_load_preset = G.sg_load_preset
    sg_import_preset = G.sg_import_preset
    _sg_apply_state = G._sg_apply_state
    _sg_fill_channel = G._sg_fill_channel
    apply_sg_channel = G.apply_sg_channel
    _sg_fetch_channel = G._sg_fetch_channel
    _sg_live_locked = G._sg_live_locked
    _sg_sweep_locked = G._sg_sweep_locked
    _sg_load_to_wire = G._sg_load_to_wire
    _set_entry = staticmethod(G._set_entry)
    _apply_bench_profile = G._apply_bench_profile
    load_bench_profile = G.load_bench_profile
    import_bench_profile_file = G.import_bench_profile_file
    apply_lcr_config = G.apply_lcr_config

    def __init__(self, sg=True, lcr=False):
        self.root = S._Root()
        self.sg = S._FakeSG() if sg else None
        self.lcr = _FakeLCR() if lcr else None
        self.scope = None
        self.status_bar = S._Label()
        self.sg_channel_widgets = {1: _channel_widgets(),
                                   2: _channel_widgets()}
        self._sldea_live_ch = None
        self._sg_sweep_ch = None
        self.sg_sweeping = False
        self._bg_busy = set()
        self.bg, self.bg_refuse = [], 0
        self.sg_presets = _types.SimpleNamespace(
            get=lambda name: {'channels': self.preset},
            load_arb=lambda name: None)
        self.sg_preset_select = S._Entry('P')
        self.preset = {}
        self.profile = {}
        self.bench_profiles = _types.SimpleNamespace(
            load=lambda name: self.profile)
        # LCR tab
        self.lcr_mode = S._Entry('CPD')
        self.lcr_freq, self.lcr_volt = S._Entry('1000'), S._Entry('1')
        self.lcr_bias_volt, self.lcr_avg = S._Entry('0'), S._Entry('1')
        self.lcr_speed = S._Entry('MED')
        self.lcr_bias_on = S._Entry(False)
        self.lcr_autorange = S._Entry(True)
        self.lcr_applied_mode = None
        # Oscilloscope tab (a profile always writes the timebase fields)
        self.scope_hscale = S._Entry('0.001')
        self.scope_trig_level = S._Entry('0')
        self.scope_trig_slope = S._Entry('RISE')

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

    def _bench_profile_pick(self, title, action):
        action('BENCH')

    def _sg_show_applied(self, ch, data):
        pass

    def _sg_update_visibility(self, ch):
        pass

    def _sg_redraw_preview(self, ch):
        pass

    # what the tests read
    def sent(self, ch):
        """The set_basic_wave params written to `ch`, in order."""
        return [w[2] for w in self.sg.writes
                if w[0] == 'set_basic_wave' and w[1] == ch]

    def field(self, ch, key):
        return self.sg_channel_widgets[ch][key].get()


class _NoSleep:
    """gui's `time` while a test runs: sleep() returns at once."""

    def sleep(self, _seconds):
        pass

    def __getattr__(self, name):
        return getattr(_time, name)


@_contextlib.contextmanager
def _patched(mb, open_path=None):
    saved = (gui.time, gui.filedialog)
    gui.time = _NoSleep()
    gui.filedialog = _types.SimpleNamespace(
        askopenfilename=lambda **kw: open_path)
    try:
        with S._patched(mb):
            yield mb
    finally:
        gui.time, gui.filedialog = saved


def _questions(mb, title):
    return [c for c in mb.calls if c[0] == 'askyesno' and c[1] == title]


DC_HALF = {'1': {'waveform': 'DC', 'offset_v': 0.5}}
BOTH = {'1': {'waveform': 'DC', 'offset_v': 0.5},
        '2': {'waveform': 'SINE', 'freq_hz': 10.0, 'amp_vpp': 2.0,
              'offset_v': 0.0}}


def _live_app(ch=1, **kw):
    """An app whose SG reads CH`ch` ON at SINE 2 Vpp, offset 0 V, with
    the panel showing the same."""
    app = _App(**kw)
    app.sg.out_state[ch] = True
    app.sg.state[ch] = {'WVTP': 'SINE', 'AMP': 2.0, 'OFST': 0.0}
    w = app.sg_channel_widgets[ch]
    w['waveform'].set('SINE')
    w['amp'].set('2')
    w['offset'].set('0')
    return app


# --------------------------------------------------------------------------
# SG preset into a live channel
# --------------------------------------------------------------------------

def test_a_preset_into_ch1_on_asks_and_no_leaves_ch1_alone():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app()
        app.preset = DC_HALF
        app.sg_load_preset()
        assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
        assert _questions(mb, LIVE_Q)[0][3].get('default') == 'no', mb.calls
        assert app.sent(1) == [], app.sg.writes
        assert app.sg.writes == [], app.sg.writes     # nothing at all
        # the fields keep what the box has, so a later Apply sends that
        assert (app.field(1, 'waveform'), app.field(1, 'offset')) == \
            ('SINE', '0'), app.sg_channel_widgets[1]
        assert app.status_bar.text == \
            'Preset loaded: P -- SG CH1 skipped (output ON; you said No)', \
            app.status_bar.text


def test_a_preset_into_ch1_on_with_yes_sends_it():
    with _patched(S._MB({LIVE_Q: True})) as mb:
        app = _live_app()
        app.preset = DC_HALF
        app.sg_load_preset()
        assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
        assert app.sent(1) == [{'WVTP': 'DC', 'OFST': 0.5}], app.sg.writes
        # the output itself is never switched by a load
        assert not [w for w in app.sg.writes if w[0] == 'set_output'], \
            app.sg.writes
        assert app.status_bar.text == 'Preset loaded: P -- SG CH1 sent', \
            app.status_bar.text


def test_a_preset_into_ch1_off_loads_with_no_question():
    with _patched(S._MB()) as mb:       # any question fails the test
        app = _App()
        app.preset = BOTH
        app.sg_load_preset()
        assert mb.calls == [], mb.calls
        assert app.sent(1) == [{'WVTP': 'DC', 'OFST': 0.5}], app.sg.writes
        assert app.sent(2) == [{'WVTP': 'SINE', 'FRQ': 10.0, 'AMP': 2.0,
                                'OFST': 0.0, 'PHSE': 0.0}], app.sg.writes
        assert app.status_bar.text == \
            'Preset loaded: P -- SG CH1 sent, SG CH2 sent', \
            app.status_bar.text


def test_the_output_states_are_read_echo_checked_before_any_write():
    with _patched(S._MB({LIVE_Q: True})):
        app = _live_app()
        app.preset = BOTH
        app.sg_load_preset()
        tl = app.sg.timeline
        first_write = next(i for i, e in enumerate(tl)
                           if e[0] not in ('outp', 'read'))
        assert tl[:first_write] == [('outp', 1), ('read', 1),
                                    ('outp', 2)], tl
        assert app.sg.outp_kw[:2] == [True, True], app.sg.outp_kw
        assert app.sg.read_kw[0] is True, app.sg.read_kw
        assert app.bg[0] == 'sg-io', app.bg


def test_the_question_names_now_new_and_the_new_peak():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app()
        app.preset = DC_HALF
        app.sg_load_preset()
        text = _questions(mb, LIVE_Q)[0][2]
        assert "SG CH1's output is ON." in text, text
        assert 'Now:  SINE, 2 Vpp, offset 0 V' in text, text
        assert 'New:  DC, offset 0.5 V' in text, text
        assert 'New peak:  0.5 V (0.5 kV at the DEA if CH1 feeds the ' \
            'Trek)' in text, text
        assert 'No skips CH1' in text, text


def test_a_preset_naming_only_amplitude_keeps_the_panel_offset():
    """The new levels mirror the fill: a key the preset lacks keeps the
    panel's value, so the peak is what will really be sent."""
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app()
        app.sg_channel_widgets[1]['offset'].set('1.5')
        app.preset = {'1': {'amp_vpp': 4.0}}
        app.sg_load_preset()
        text = _questions(mb, LIVE_Q)[0][2]
        assert 'New:  SINE, 4 Vpp, offset 1.5 V' in text, text
        assert 'New peak:  3.5 V' in text, text


def test_the_output_button_showing_on_asks_even_if_the_box_reads_off():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _App()
        app.sg_channel_widgets[1]['output'].set(True)
        app.preset = DC_HALF
        app.sg_load_preset()
        assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
        assert app.sg.writes == [], app.sg.writes


def test_an_unreadable_output_state_asks_and_no_skips():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _App()
        app.sg.outp_fail = True
        app.preset = DC_HALF
        app.sg_load_preset()
        text = _questions(mb, LIVE_Q)[0][2]
        assert "output state could not be read (OUTP? timed out)" in text, \
            text
        assert 'Now:  could not be read' in text, text
        assert app.sg.writes == [], app.sg.writes
        assert 'SG CH1 skipped (its output state could not be read; you ' \
            'said No)' in app.status_bar.text, app.status_bar.text


def test_an_echo_from_another_query_counts_as_unreadable():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _App()
        app.sg.outp_head = 'C1:BSWV'
        app.preset = DC_HALF
        app.sg_load_preset()
        assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
        assert app.sg.writes == [], app.sg.writes


def test_ch2_on_and_no_still_sends_ch1():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app(ch=2)
        app.preset = BOTH
        app.sg_load_preset()
        qs = _questions(mb, LIVE_Q)
        assert len(qs) == 1 and 'SG CH2' in qs[0][2], mb.calls
        assert app.sent(1) == [{'WVTP': 'DC', 'OFST': 0.5}], app.sg.writes
        assert app.sent(2) == [], app.sg.writes
        assert app.status_bar.text == (
            'Preset loaded: P -- SG CH1 sent, SG CH2 skipped (output ON; '
            'you said No)'), app.status_bar.text


def test_a_live_owned_channel_is_not_read_asked_or_written():
    with _patched(S._MB()) as mb:
        app = _live_app()
        app._sldea_live_ch = 1
        app.preset = BOTH
        app.sg_load_preset()
        assert ('outp', 1) not in app.sg.timeline, app.sg.timeline
        assert _questions(mb, LIVE_Q) == [], mb.calls
        assert [c[1] for c in mb.calls] == [LIVE_LOCK], mb.calls
        assert app.sent(1) == [], app.sg.writes
        assert app.sent(2), app.sg.writes
        assert app.status_bar.text == (
            'Preset loaded: P -- SG CH1 refused (a LIVE SLDEA run owns '
            'it), SG CH2 sent'), app.status_bar.text


def test_a_busy_sg_loads_nothing():
    with _patched(S._MB()) as mb:
        app = _live_app()
        app.bg_refuse = 1
        app.preset = DC_HALF
        app.sg_load_preset()
        assert mb.calls == [] and app.sg.writes == [], mb.calls
        assert app.sg.timeline == [], app.sg.timeline
        assert app.field(1, 'waveform') == 'SINE', app.sg_channel_widgets
        assert 'SG CH1 not loaded (the SG was busy; load again)' in \
            app.status_bar.text, app.status_bar.text


def test_no_sg_fills_the_fields_only():
    with _patched(S._MB()) as mb:
        app = _App(sg=False)
        app.preset = DC_HALF
        app.sg_load_preset()
        assert mb.calls == [], mb.calls
        assert (app.field(1, 'waveform'), app.field(1, 'offset')) == \
            ('DC', '0.5'), app.sg_channel_widgets[1]
        assert app.status_bar.text == \
            'Preset loaded: P -- SG CH1 fields only (SG not connected)', \
            app.status_bar.text


def test_a_preset_file_into_ch1_on_asks_too():
    tmp = _tempfile.mkdtemp(prefix='sg_live_load_')
    try:
        path = _os.path.join(tmp, 'p.json')
        gui.siggen_presets.write_preset_file(path, DC_HALF)
        with _patched(S._MB({LIVE_Q: False}), open_path=path) as mb:
            app = _live_app()
            app.sg_import_preset()
            assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
            assert app.sg.writes == [], app.sg.writes
            assert app.status_bar.text == (
                'Preset loaded from file: p.json -- SG CH1 skipped (output '
                'ON; you said No)'), app.status_bar.text
    finally:
        _shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------
# Bench profiles
# --------------------------------------------------------------------------

def test_a_profile_into_ch1_on_asks_and_no_leaves_ch1_alone():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app()
        app.profile = {'version': 1, 'siggen': DC_HALF}
        app.load_bench_profile()
        qs = _questions(mb, LIVE_Q)
        assert len(qs) == 1 and 'Loading this bench profile' in qs[0][2], \
            mb.calls
        assert app.sg.writes == [], app.sg.writes
        assert app.status_bar.text == (
            "Bench profile 'BENCH' loaded -- SG CH1 skipped (output ON; "
            "you said No)"), app.status_bar.text


def test_a_profile_into_ch1_off_loads_with_no_question():
    with _patched(S._MB()) as mb:
        app = _App()
        app.profile = {'version': 1, 'siggen': DC_HALF}
        app.load_bench_profile()
        assert mb.calls == [], mb.calls
        assert app.sent(1) == [{'WVTP': 'DC', 'OFST': 0.5}], app.sg.writes
        assert app.status_bar.text == \
            "Bench profile 'BENCH' loaded -- SG CH1 sent", app.status_bar.text


def test_a_profile_file_into_ch1_on_asks_and_no_leaves_ch1_alone():
    tmp = _tempfile.mkdtemp(prefix='sg_live_load_')
    try:
        path = _os.path.join(tmp, 'bench.json')
        bench_profiles.write_profile_file(
            path, {'version': 1, 'siggen': DC_HALF})
        with _patched(S._MB({LIVE_Q: False}), open_path=path) as mb:
            app = _live_app()
            app.import_bench_profile_file()
            assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
            assert app.sg.writes == [], app.sg.writes
            assert app.status_bar.text == (
                'Bench profile loaded from file: bench.json -- SG CH1 '
                'skipped (output ON; you said No)'), app.status_bar.text
    finally:
        _shutil.rmtree(tmp, ignore_errors=True)


def _bias_profile(on=True):
    return {'version': 1,
            'lcr': {'mode': 'CPD', 'freq_hz': '1000', 'volt_v': '1',
                    'bias_v': '1.5', 'bias_on': on, 'speed': 'MED',
                    'avg': '1', 'autorange': True}}


def test_a_profile_with_bias_on_asks_and_no_sends_bias_off():
    with _patched(S._MB({BIAS_Q: False})) as mb:
        app = _App(lcr=True)
        app.lcr_bias_on.set(True)          # even one ticked before
        app.profile = _bias_profile()
        app.load_bench_profile()
        qs = _questions(mb, BIAS_Q)
        assert len(qs) == 1 and qs[0][3].get('default') == 'no', mb.calls
        assert 'DC bias ON at 1.5 V' in qs[0][2], qs[0][2]
        assert app.lcr.bias_sent() == [False], app.lcr.calls
        assert app.lcr_bias_on.get() is False
        assert app.lcr_bias_volt.get() == '1.5'   # the rest still loads
        assert app.status_bar.text == (
            "Bench profile 'BENCH' loaded -- LCR sent with the bias OFF "
            "(you said No)"), app.status_bar.text


def test_a_profile_with_bias_on_and_yes_sends_bias_on():
    with _patched(S._MB({BIAS_Q: True})) as mb:
        app = _App(lcr=True)
        app.profile = _bias_profile()
        app.load_bench_profile()
        assert len(_questions(mb, BIAS_Q)) == 1, mb.calls
        assert app.lcr.bias_sent() == [True], app.lcr.calls
        assert app.status_bar.text == \
            "Bench profile 'BENCH' loaded -- LCR sent", app.status_bar.text


def test_a_profile_with_bias_off_asks_nothing():
    with _patched(S._MB()) as mb:
        app = _App(lcr=True)
        app.profile = _bias_profile(on=False)
        app.load_bench_profile()
        assert mb.calls == [], mb.calls
        assert app.lcr.bias_sent() == [False], app.lcr.calls


def test_a_profile_with_bias_on_and_no_lcr_asks_and_sends_nothing():
    with _patched(S._MB()) as mb:
        app = _App(lcr=False)
        app.profile = _bias_profile()
        app.load_bench_profile()
        assert mb.calls == [], mb.calls
        assert app.lcr_bias_on.get() is True   # waits for a deliberate Apply
        assert app.status_bar.text == (
            "Bench profile 'BENCH' loaded -- LCR fields only (not "
            "connected)"), app.status_bar.text


def test_bias_and_live_channel_both_asked_in_one_profile():
    with _patched(S._MB({BIAS_Q: False, LIVE_Q: False})) as mb:
        app = _live_app(lcr=True)
        app.profile = dict(_bias_profile(), siggen=DC_HALF)
        app.load_bench_profile()
        assert [c[1] for c in mb.calls] == [BIAS_Q, LIVE_Q], mb.calls
        assert app.lcr.bias_sent() == [False], app.lcr.calls
        assert app.sg.writes == [], app.sg.writes
        assert app.status_bar.text == (
            "Bench profile 'BENCH' loaded -- LCR sent with the bias OFF "
            "(you said No), SG CH1 skipped (output ON; you said No)"), \
            app.status_bar.text


def test_no_status_line_says_outputs_untouched():
    src = open(_os.path.join(_os.path.dirname(_TESTS), 'gui.py'),
               encoding='utf-8').read()
    assert 'outputs untouched' not in src


# --------------------------------------------------------------------------
# The pure helpers
# --------------------------------------------------------------------------

def test_peak_is_offset_plus_half_vpp_and_offset_alone_for_dc():
    assert gui.sg_peak_v('DC', None, -0.75) == 0.75
    assert gui.sg_peak_v('SINE', 2.0, 0.5) == 1.5
    assert gui.sg_peak_v('SQUARE', 2.0, -0.5) == 1.5
    assert gui.sg_peak_v('ARB', '1', '0') == 0.5
    assert gui.sg_peak_v('NOISE', 1.0, 0.0) is None
    assert gui.sg_peak_v('SINE', None, 0.0) is None
    assert gui.sg_peak_v('SINE', 1.0, '') is None


def test_the_noise_question_says_the_peak_is_not_bounded():
    text = gui.sg_live_load_text(
        1, 'preset', None,
        {'wave': 'NOISE', 'stdev': 0.2, 'mean': 0.0})
    assert 'New:  NOISE, stdev 0.2 V, mean 0 V' in text, text
    assert 'New peak:  not bounded (noise)' in text, text


def _run():
    # Failures are collected, not fatal (#280); see run_tests.py.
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
