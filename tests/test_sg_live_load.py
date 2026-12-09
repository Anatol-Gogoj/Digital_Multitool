#!/usr/bin/env python3
"""Headless tests for #524: SG presets and bench profiles into a live
channel, and a bench profile that would switch the LCR bias ON (no
hardware, no Tk).

Loading an SG preset or a bench profile pushes waveform and levels into
each channel it holds. Into a channel whose output is ON that changes the
level at once, and SG CH1 drives the Trek at 1 V = 1 kV. What is pinned:

* the channels go one at a time: each channel's output state is read
  (C<n>:OUTP?, echo-checked; BSWV? too when it may be ON) under the SG's
  busy key, then asked about if need be, then written, before the next
  channel is read;
* a channel the generator reads ON, whose Output button shows ON, or
  whose state could not be read gets one default-No question naming the
  current and new waveform, levels, load and polarity and the new peak
  (into High-Z when the Load is set for ohms); No skips it whole (no
  write, fields unchanged) and Yes sends it; a channel that is OFF loads
  with no question;
* a channel a LIVE run, the SG sweep or the Webcam stepped capture owns
  is neither read, filled nor written, also when the owner lets go
  during the load, and a run that claims it during the read stops it;
* a second load while one is still running is refused whole;
* a bad value or a refused apply is reported, never "sent", and never
  stalls the other channel; a busy SG or a busy LCR sends nothing and
  says so;
* the status line says what was sent and what was skipped, never
  "outputs untouched";
* a bench profile with the LCR bias ON asks first (default No) when the
  LCR is connected; No sends set_bias_enabled(False) and loads the rest;
  Yes sends it ON; with no LCR connected nothing is asked or sent.

Everything drives the REAL methods of gui.InstrumentControlGUI (the loads,
_sg_apply_state, _sg_fill_channel, apply_sg_channel, _apply_bench_profile,
apply_lcr_config) on a Tk-free stub app, against the recording fake SG and
message-box stand-in of tests/test_sg_sweep.py. The stub's _run_bg behaves
like the real one: it holds the busy key while the work runs and hands
`done` to root.after, released before `done` runs; a test plays the
pending callbacks with root.run_pending(), so it can act in between.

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
SWEEP_LOCK = 'Channel in use — SG sweep'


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


class _StatusLabel(S._Label):
    """The status bar, with cget('text') as Tk's has."""

    def cget(self, key):
        assert key == 'text', key
        return self.text or ''


class _TokenSG(S._FakeSG):
    """The fake SG with #538's get_output_dict: 'token' is the state word
    as parsed, 'state' True only for ON, and a load the reply did not
    carry is None."""

    def __init__(self, token='OFF', load='HZ'):
        super().__init__()
        self.token, self.outp_load = token, load

    def get_output_dict(self, channel, check_echo=False):
        out = super().get_output_dict(channel, check_echo)
        out.update(token=self.token, state=self.token == 'ON',
                   load=self.outp_load)
        return out


class _AliveThread:
    def is_alive(self):
        return True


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
    _cam_worker_alive = G._cam_worker_alive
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
        self.status_bar = _StatusLabel()
        self.sg_channel_widgets = {1: _channel_widgets(),
                                   2: _channel_widgets()}
        self._sldea_live_ch = None
        self._sg_sweep_ch = None
        self.sg_sweeping = False
        self.cam_seq_thread = None
        self._cam_seq_kind = self._cam_seq_ch = None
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
        """Like the real one: the key is held while `work` runs and
        released just before `done`, which arrives through root.after."""
        if self.bg_refuse > 0:
            self.bg_refuse -= 1
            return False
        if busy is not None:
            if busy in self._bg_busy:
                return False
            self._bg_busy.add(busy)
        self.bg.append(busy)
        result = error = None
        try:
            result = work()
        except Exception as e:
            error = e

        def finish():
            if busy is not None:
                self._bg_busy.discard(busy)
            done(result, error)
        self.root.after(0, finish)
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


def _go(app, action, *args):
    """Run a load to the end, the way the mainloop would."""
    action(*args)
    app.root.run_pending()


def _questions(mb, title):
    return [c for c in mb.calls if c[0] == 'askyesno' and c[1] == title]


DC_HALF = {'1': {'waveform': 'DC', 'offset_v': 0.5}}
BOTH = {'1': {'waveform': 'DC', 'offset_v': 0.5},
        '2': {'waveform': 'SINE', 'freq_hz': 10.0, 'amp_vpp': 2.0,
              'offset_v': 0.0}}
CH2_SINE = {'WVTP': 'SINE', 'FRQ': 10.0, 'AMP': 2.0, 'OFST': 0.0,
            'PHSE': 0.0}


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
        _go(app, app.sg_load_preset)
        assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
        assert _questions(mb, LIVE_Q)[0][3].get('default') == 'no', mb.calls
        assert app.sg.writes == [], app.sg.writes     # nothing at all
        # the fields keep what the box has, so a later Apply sends that
        assert (app.field(1, 'waveform'), app.field(1, 'offset')) == \
            ('SINE', '0'), app.sg_channel_widgets[1]
        assert app.status_bar.text == \
            "Preset 'P': SG CH1 skipped (output ON, you said No)", \
            app.status_bar.text
        assert not app._sg_loading and app._bg_busy == set()


def test_a_preset_into_ch1_on_with_yes_sends_it():
    with _patched(S._MB({LIVE_Q: True})) as mb:
        app = _live_app()
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
        assert app.sent(1) == [{'WVTP': 'DC', 'OFST': 0.5}], app.sg.writes
        # the output itself is never switched by a load
        assert not [w for w in app.sg.writes if w[0] == 'set_output'], \
            app.sg.writes
        assert app.status_bar.text == "Preset 'P': SG CH1 sent", \
            app.status_bar.text


def test_a_preset_into_ch1_off_loads_with_no_question():
    with _patched(S._MB()) as mb:       # any question fails the test
        app = _App()
        app.preset = BOTH
        _go(app, app.sg_load_preset)
        assert mb.calls == [], mb.calls
        assert app.sent(1) == [{'WVTP': 'DC', 'OFST': 0.5}], app.sg.writes
        assert app.sent(2) == [CH2_SINE], app.sg.writes
        assert app.status_bar.text == \
            "Preset 'P': SG CH1 sent, SG CH2 sent", \
            app.status_bar.text


def test_each_channel_is_read_then_written_before_the_next_is_read():
    with _patched(S._MB({LIVE_Q: True})):
        app = _live_app()
        app.preset = BOTH
        _go(app, app.sg_load_preset)
        tl = app.sg.timeline
        ch1_write = tl.index(('set_basic_wave', 1,
                              {'WVTP': 'DC', 'OFST': 0.5}))
        ch2_read = tl.index(('outp', 2))
        assert tl[:3] == [S.DRAIN, ('outp', 1), ('read', 1)], tl
        assert ch1_write < ch2_read, tl
        assert ('read', 2) not in tl[:tl.index(('set_basic_wave', 2,
                                                 CH2_SINE))], tl
        assert app.sg.outp_kw[0] is True and app.sg.read_kw[0] is True
        assert app.bg[0] == 'sg-io', app.bg


def test_the_question_names_now_new_load_polarity_and_the_new_peak():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app()
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        text = _questions(mb, LIVE_Q)[0][2]
        assert "SG CH1's output is ON." in text, text
        assert ('Now:  SINE, 2 Vpp, offset 0 V; load High-Z, polarity '
                'NOR') in text, text
        assert 'New:  DC, offset 0.5 V; load High-Z, polarity NOR' in text, \
            text
        assert 'New peak:  0.5 V (0.5 kV at the DEA if CH1 feeds the ' \
            'Trek)' in text, text
        assert 'Load changes' not in text and 'Polarity changes' not in \
            text, text
        assert 'No skips CH1' in text, text


def test_a_load_set_for_50_ohm_says_the_high_z_peak_and_the_change():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app()
        app.preset = {'1': {'waveform': 'DC', 'offset_v': 0.5,
                            'load': '50', 'polarity': 'INVT',
                            'burst_on': True}}
        _go(app, app.sg_load_preset)
        text = _questions(mb, LIVE_Q)[0][2]
        assert 'New:  DC, offset 0.5 V; load 50 ohm, polarity INVT' in \
            text, text
        assert ('New peak:  0.5 V as set for 50 ohm; a High-Z input such as '
                'the Trek sees about 1 V (1 kV at the DEA if CH1 feeds it; '
                'Load tooltip, not bench-verified)') in text, text
        # from SINE 2 Vpp at High-Z: (0.5 + 1) x 2 while it is written
        assert 'While it is written:  up to 3 V at a High-Z input ' \
            '(3 kV at the DEA if CH1 feeds the Trek)' in text, text
        assert 'Load changes from High-Z to 50 ohm' in text, text
        assert 'run at the old setting until the Load lands' in text, text
        assert 'Polarity changes from NOR to INVT' in text, text
        assert 'Burst changes from OFF to ON' in text, text


def test_a_preset_naming_only_amplitude_keeps_the_panel_offset():
    """The new levels mirror the fill: a key the preset lacks keeps the
    panel's value, so the peak is what will really be sent."""
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app()
        app.sg_channel_widgets[1]['offset'].set('1.5')
        app.preset = {'1': {'amp_vpp': 4.0}}
        _go(app, app.sg_load_preset)
        text = _questions(mb, LIVE_Q)[0][2]
        assert 'New:  SINE, 4 Vpp, offset 1.5 V' in text, text
        assert 'New peak:  3.5 V' in text, text


def test_the_output_button_showing_on_asks_even_if_the_box_reads_off():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _App()
        app.sg_channel_widgets[1]['output'].set(True)
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        text = _questions(mb, LIVE_Q)[0][2]
        assert "reads OFF at the generator, but its Output button shows " \
            "ON" in text, text
        assert ('read', 1) in app.sg.timeline, app.sg.timeline
        assert app.sg.writes == [], app.sg.writes


def test_an_unreadable_output_state_asks_and_no_skips():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _App()
        app.sg.outp_fail = True
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        text = _questions(mb, LIVE_Q)[0][2]
        assert "output state could not be read (OUTP? timed out)" in text, \
            text
        assert 'Now:  not read' in text, text
        assert app.sg.writes == [], app.sg.writes
        assert 'SG CH1 skipped (output state unreadable, you said No)' in \
            app.status_bar.text, app.status_bar.text


def test_an_echo_from_another_query_counts_as_unreadable():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _App()
        app.sg.outp_head = 'C1:BSWV'
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
        assert app.sg.writes == [], app.sg.writes


def test_ch2_on_and_no_still_sends_ch1():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app(ch=2)
        app.preset = BOTH
        _go(app, app.sg_load_preset)
        qs = _questions(mb, LIVE_Q)
        assert len(qs) == 1 and 'SG CH2' in qs[0][2], mb.calls
        assert app.sent(1) == [{'WVTP': 'DC', 'OFST': 0.5}], app.sg.writes
        assert app.sent(2) == [], app.sg.writes
        assert app.status_bar.text == (
            "Preset 'P': SG CH1 sent, SG CH2 skipped (output ON, "
            'you said No)'), app.status_bar.text


def test_a_live_owned_channel_is_not_read_filled_or_written():
    with _patched(S._MB()) as mb:
        app = _live_app()
        app._sldea_live_ch = 1
        app.preset = BOTH
        _go(app, app.sg_load_preset)
        assert ('outp', 1) not in app.sg.timeline, app.sg.timeline
        assert _questions(mb, LIVE_Q) == [], mb.calls
        assert [c[1] for c in mb.calls] == [LIVE_LOCK], mb.calls
        assert app.sent(1) == [] and app.sent(2) == [CH2_SINE], \
            app.sg.writes
        assert app.field(1, 'waveform') == 'SINE', app.sg_channel_widgets
        assert app.status_bar.text == (
            "Preset 'P': SG CH1 refused (a LIVE SLDEA run owns "
            'it), SG CH2 sent'), app.status_bar.text


def test_a_channel_freed_during_the_load_is_still_not_written():
    """The run on CH1 ends (its OFF maybe unconfirmed) while CH2 is being
    read: CH1 was refused at its turn and stays untouched."""
    with _patched(S._MB()) as mb:
        app = _live_app()
        app._sldea_live_ch = 1
        app.preset = {'2': BOTH['2'], '1': BOTH['1']}
        app.sg_load_preset()
        app._sldea_live_ch = None          # the run ends mid-load
        app.root.run_pending()
        assert app.sent(1) == [] and ('outp', 1) not in app.sg.timeline, \
            app.sg.timeline
        assert 'SG CH1 refused' in app.status_bar.text, app.status_bar.text
        assert [c[1] for c in mb.calls] == [LIVE_LOCK], mb.calls


def test_a_run_claiming_the_channel_during_the_read_stops_the_write():
    with _patched(S._MB()) as mb:
        app = _App()
        app.preset = DC_HALF
        app.sg_load_preset()               # CH1's read is in flight
        app._sldea_live_ch = 1
        app.root.run_pending()
        assert app.sg.writes == [], app.sg.writes
        assert app.field(1, 'offset') == '0.5' and \
            app.field(1, 'waveform') == 'DC'   # untouched panel values
        assert [c[1] for c in mb.calls] == [LIVE_LOCK], mb.calls
        assert 'SG CH1 refused (a LIVE SLDEA run owns it)' in \
            app.status_bar.text, app.status_bar.text


def test_the_sweep_and_the_webcam_capture_own_their_channels_too():
    with _patched(S._MB()) as mb:
        app = _live_app()
        app._sg_sweep_ch = 1
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        assert app.sg.writes == [] and [c[1] for c in mb.calls] == \
            [SWEEP_LOCK], mb.calls
        assert 'SG CH1 refused (the SG sweep owns it)' in \
            app.status_bar.text, app.status_bar.text
    with _patched(S._MB()) as mb:
        app = _live_app()
        app._cam_seq_kind, app._cam_seq_ch = 'sweep', 1
        app.cam_seq_thread = _AliveThread()
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        assert app.sg.writes == [] and mb.calls == [], mb.calls
        assert ("SG CH1 refused (the Webcam tab's stepped capture is "
                "writing it)") in app.status_bar.text, app.status_bar.text


def test_a_second_load_while_one_runs_is_refused_whole():
    got = []

    def answer():
        # the first load's question is up: a second load comes in
        app._sg_apply_state(BOTH, done=got.append)
        app._apply_bench_profile(
            {'version': 1, 'lcr': {'bias_on': True}, 'siggen': BOTH},
            done=got.append)
        return False

    with _patched(S._MB({LIVE_Q: answer})):
        app = _live_app(lcr=True)
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        assert got == [
            {1: 'not loaded (another load is still running)',
             2: 'not loaded (another load is still running)'},
            ['not loaded (another preset or profile is still loading, '
             'load again)']], got
        assert app.sg.writes == [] and app.lcr.calls == [], app.sg.writes
        assert app.lcr_bias_on.get() is False
        assert not app._sg_loading


def test_a_busy_sg_loads_nothing():
    with _patched(S._MB()) as mb:
        app = _live_app()
        app._bg_busy.add('sg-io')
        app.preset = BOTH
        _go(app, app.sg_load_preset)
        assert mb.calls == [] and app.sg.writes == [], mb.calls
        assert app.sg.timeline == [], app.sg.timeline
        assert app.field(1, 'waveform') == 'SINE', app.sg_channel_widgets
        assert app.status_bar.text == (
            "Preset 'P': SG CH1 not loaded (the SG was busy, load "
            'again), SG CH2 not loaded (the SG was busy, load again)'), \
            app.status_bar.text
        assert not app._sg_loading


def test_a_load_value_apply_cannot_parse_is_reported_and_ch2_still_goes():
    with _patched(S._MB()) as mb:
        app = _App()
        app.preset = {'1': {'waveform': 'DC', 'offset_v': 0.5,
                            'load': '50 ohm'},
                      '2': BOTH['2']}
        _go(app, app.sg_load_preset)
        # On main the Load parse raises outside Apply's try, and the load
        # reports it ("Load Error", "bad value"); with #538 Apply refuses it
        # in its own box ("Configuration Error", "see its message"). Either
        # way one box, CH1 not sent, CH2 still sent.
        titles = [c[1] for c in mb.calls]
        assert titles in (['Load Error'], ['Configuration Error']), mb.calls
        assert 'Load must be' in mb.calls[0][2], mb.calls
        assert app.sent(1) == [] and app.sent(2) == [CH2_SINE], \
            app.sg.writes
        assert "SG CH1 not sent (" in app.status_bar.text, \
            app.status_bar.text
        assert app.status_bar.text.endswith('SG CH2 sent'), \
            app.status_bar.text
        assert not app._sg_loading


def test_a_field_apply_rejects_is_not_reported_as_sent():
    with _patched(S._MB()) as mb:
        app = _App()
        app.preset = {'1': {'waveform': 'DC', 'offset_v': 'abc'}}
        _go(app, app.sg_load_preset)
        assert [c[1] for c in mb.calls] == ['Configuration Error'], mb.calls
        assert app.sg.writes == [], app.sg.writes
        assert app.status_bar.text == \
            "Preset 'P': SG CH1 not sent (see its message)", \
            app.status_bar.text


def test_a_fill_that_raises_is_reported_and_does_not_stall():
    with _patched(S._MB()) as mb:
        app = _App()
        app.preset = {'1': {'waveform': 'DC', 'burst_ncycles': 'many'},
                      '2': BOTH['2']}
        _go(app, app.sg_load_preset)
        assert [c[1] for c in mb.calls] == ['Load Error'], mb.calls
        assert app.sent(1) == [] and app.sent(2) == [CH2_SINE], \
            app.sg.writes
        assert 'SG CH1 not sent (bad value:' in app.status_bar.text, \
            app.status_bar.text
        assert not app._sg_loading


def test_no_sg_fills_the_fields_only():
    with _patched(S._MB()) as mb:
        app = _App(sg=False)
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        assert mb.calls == [], mb.calls
        assert (app.field(1, 'waveform'), app.field(1, 'offset')) == \
            ('DC', '0.5'), app.sg_channel_widgets[1]
        assert app.status_bar.text == \
            "Preset 'P': SG CH1 fields only (SG not connected)", \
            app.status_bar.text


def test_a_preset_file_into_ch1_on_asks_too():
    tmp = _tempfile.mkdtemp(prefix='sg_live_load_')
    try:
        path = _os.path.join(tmp, 'p.json')
        gui.siggen_presets.write_preset_file(path, DC_HALF)
        with _patched(S._MB({LIVE_Q: False}), open_path=path) as mb:
            app = _live_app()
            _go(app, app.sg_import_preset)
            assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
            assert app.sg.writes == [], app.sg.writes
            assert app.status_bar.text == (
                'Preset file p.json: SG CH1 skipped (output '
                'ON, you said No)'), app.status_bar.text
    finally:
        _shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------
# Bench profiles
# --------------------------------------------------------------------------

def test_a_profile_into_ch1_on_asks_and_no_leaves_ch1_alone():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _live_app()
        app.profile = {'version': 1, 'siggen': DC_HALF}
        _go(app, app.load_bench_profile)
        qs = _questions(mb, LIVE_Q)
        assert len(qs) == 1 and 'Loading this bench profile' in qs[0][2], \
            mb.calls
        assert app.sg.writes == [], app.sg.writes
        assert app.status_bar.text == (
            "Bench profile 'BENCH': SG CH1 skipped (output ON, "
            "you said No)"), app.status_bar.text


def test_a_profile_into_ch1_off_loads_with_no_question():
    with _patched(S._MB()) as mb:
        app = _App()
        app.profile = {'version': 1, 'siggen': DC_HALF}
        _go(app, app.load_bench_profile)
        assert mb.calls == [], mb.calls
        assert app.sent(1) == [{'WVTP': 'DC', 'OFST': 0.5}], app.sg.writes
        assert app.status_bar.text == \
            "Bench profile 'BENCH': SG CH1 sent", app.status_bar.text


def test_a_profile_file_into_ch1_on_asks_and_no_leaves_ch1_alone():
    tmp = _tempfile.mkdtemp(prefix='sg_live_load_')
    try:
        path = _os.path.join(tmp, 'bench.json')
        bench_profiles.write_profile_file(
            path, {'version': 1, 'siggen': DC_HALF})
        with _patched(S._MB({LIVE_Q: False}), open_path=path) as mb:
            app = _live_app()
            _go(app, app.import_bench_profile_file)
            assert len(_questions(mb, LIVE_Q)) == 1, mb.calls
            assert app.sg.writes == [], app.sg.writes
            assert app.status_bar.text == (
                'Bench profile file bench.json: SG CH1 '
                'skipped (output ON, you said No)'), app.status_bar.text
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
        _go(app, app.load_bench_profile)
        qs = _questions(mb, BIAS_Q)
        assert len(qs) == 1 and qs[0][3].get('default') == 'no', mb.calls
        assert 'DC bias ON at 1.5 V' in qs[0][2], qs[0][2]
        assert app.lcr.bias_sent() == [False], app.lcr.calls
        assert app.lcr_bias_on.get() is False
        assert app.lcr_bias_volt.get() == '1.5'   # the rest still loads
        # the summary goes up after the LCR apply's own line, not before
        assert app.status_bar.text == (
            "Bench profile 'BENCH': LCR sent with the bias OFF "
            "(you said No)"), app.status_bar.text


def test_a_profile_with_bias_on_and_yes_sends_bias_on():
    with _patched(S._MB({BIAS_Q: True})) as mb:
        app = _App(lcr=True)
        app.profile = _bias_profile()
        _go(app, app.load_bench_profile)
        assert len(_questions(mb, BIAS_Q)) == 1, mb.calls
        assert app.lcr.bias_sent() == [True], app.lcr.calls
        assert app.status_bar.text == \
            "Bench profile 'BENCH': LCR sent", app.status_bar.text


def test_a_profile_with_bias_off_asks_nothing():
    with _patched(S._MB()) as mb:
        app = _App(lcr=True)
        app.profile = _bias_profile(on=False)
        _go(app, app.load_bench_profile)
        assert mb.calls == [], mb.calls
        assert app.lcr.bias_sent() == [False], app.lcr.calls


def test_a_profile_with_bias_on_and_no_lcr_asks_too():
    """With no meter the tick would switch the bias ON at the next Apply,
    perhaps made only to change the frequency, so it asks as well."""
    with _patched(S._MB({BIAS_Q: False})) as mb:
        app = _App(lcr=False)
        app.profile = _bias_profile()
        _go(app, app.load_bench_profile)
        qs = _questions(mb, BIAS_Q)
        assert len(qs) == 1 and "next Apply" in qs[0][2], mb.calls
        assert app.lcr_bias_on.get() is False
        assert app.status_bar.text == (
            "Bench profile 'BENCH': LCR fields only (not connected) with "
            "the bias OFF (you said No)"), app.status_bar.text
    with _patched(S._MB({BIAS_Q: True})):
        app = _App(lcr=False)
        app.profile = _bias_profile()
        _go(app, app.load_bench_profile)
        assert app.lcr_bias_on.get() is True


def test_a_busy_lcr_is_reported_not_sent():
    with _patched(S._MB({BIAS_Q: False})):
        app = _App(lcr=True)
        app._bg_busy.add('lcr-io')         # a continuous-read tick
        app.profile = _bias_profile()
        _go(app, app.load_bench_profile)
        assert app.lcr.calls == [], app.lcr.calls
        assert app.status_bar.text == (
            "Bench profile 'BENCH': LCR not sent (another LCR "
            "command was running, load again)"), app.status_bar.text


def test_an_lcr_field_apply_rejects_is_reported_not_sent():
    with _patched(S._MB()) as mb:
        app = _App(lcr=True)
        prof = _bias_profile(on=False)
        prof['lcr']['freq_hz'] = 'abc'
        app.profile = prof
        _go(app, app.load_bench_profile)
        assert [c[1] for c in mb.calls] == ['Configuration Error'], mb.calls
        assert app.lcr.calls == [], app.lcr.calls
        assert app.status_bar.text == (
            "Bench profile 'BENCH': LCR not sent (see its "
            "message)"), app.status_bar.text


def test_bias_and_live_channel_both_asked_in_one_profile():
    with _patched(S._MB({BIAS_Q: False, LIVE_Q: False})) as mb:
        app = _live_app(lcr=True)
        app.profile = dict(_bias_profile(), siggen=DC_HALF)
        _go(app, app.load_bench_profile)
        assert [c[1] for c in mb.calls] == [BIAS_Q, LIVE_Q], mb.calls
        assert app.lcr.bias_sent() == [False], app.lcr.calls
        assert app.sg.writes == [], app.sg.writes
        assert app.status_bar.text == (
            "Bench profile 'BENCH': LCR sent with the bias OFF "
            "(you said No), SG CH1 skipped (output ON, you said No)"), \
            app.status_bar.text


def test_a_write_error_after_the_levels_says_partly_changed():
    """The apply's worker raises after BSWV landed: the box shows the
    error, and the status must say the channel may be partly changed, not
    that nothing was sent."""
    with _patched(S._MB()) as mb:
        app = _App()
        app.sg.fail = lambda entry: entry[0] == 'set_load_polarity'
        app.preset = BOTH
        _go(app, app.sg_load_preset)
        assert [c[1] for c in mb.calls] == ['Configuration Error'] * 2, \
            mb.calls
        assert app.sent(1) and app.sent(2), app.sg.writes  # levels landed
        partly = ("may be partly changed (see any error message; "
                  "Read Instrument shows what it holds)")
        assert app.status_bar.text == (
            f"Preset 'P': SG CH1 {partly}, SG CH2 {partly}"), \
            app.status_bar.text


def test_a_load_change_from_50_ohm_quotes_the_old_setting_while_written():
    """50 ohm to High-Z: the new levels run at the old 50 ohm setting
    until the Load lands, so the while-written bound is the 2x one."""
    text = gui.sg_live_load_text(
        1, 'preset',
        {'wave': 'DC', 'offset': 0.0, 'load': '50', 'polarity': 'NOR'},
        {'wave': 'DC', 'offset': 0.5, 'load': 'HZ', 'polarity': 'NOR'})
    assert 'New peak:  0.5 V (0.5 kV' in text, text
    assert 'While it is written:  up to 1 V' in text, text
    assert 'Load changes from 50 ohm to High-Z' in text, text


def test_a_usb_split_write_is_inside_the_while_written_bound():
    """Over USB a long BSWV is split, and amplitude can land before
    offset: from SINE 1 Vpp at -5 V to 7.5 Vpp at -1.25 V the output can
    pass -5 - 3.75 = -8.75 V, above both settings' peaks."""
    now = {'wave': 'SINE', 'amp': 1.0, 'offset': -5.0, 'load': 'HZ'}
    new = {'wave': 'SINE', 'amp': 7.5, 'offset': -1.25, 'load': 'HZ'}
    assert gui.sg_change_bound(now, new) == 8.75
    text = gui.sg_live_load_text(1, 'preset', now, new)
    assert 'New peak:  5 V (5 kV' in text, text
    assert 'While it is written:  up to 8.75 V' in text, text
    # the other way round: the old, larger amplitude with the new offset
    # (offset lands first when the split puts AMP in the second command)
    down = gui.sg_live_load_text(
        1, 'preset', {'wave': 'SINE', 'amp': 4.0, 'offset': 0.0,
                      'load': 'HZ'},
        {'wave': 'SINE', 'amp': 1.0, 'offset': 3.0, 'load': 'HZ'})
    assert 'New peak:  3.5 V' in down, down
    assert 'While it is written:  up to 5 V' in down, down
    # no transient above the steady peak: no line
    same = dict(new, load='HZ')
    assert 'While it is written' not in \
        gui.sg_live_load_text(1, 'preset', same, new), same


def test_a_dc_channel_s_stored_amplitude_counts_when_going_periodic():
    """The 4055B keeps its last AMP in DC, and WVTP lands first: DC 3 V
    holding 18 Vpp going to SINE 1 Vpp can pass 3 + 9 V until AMP lands."""
    new = {'wave': 'SINE', 'amp': 1.0, 'offset': 3.0, 'load': 'HZ'}
    held = {'wave': 'DC', 'offset': 3.0, 'amp': 18.0, 'load': 'HZ'}
    assert gui.sg_change_bound(held, new) == 12.0
    text = gui.sg_live_load_text(1, 'preset', held, new)
    assert 'New peak:  3.5 V' in text, text
    assert 'While it is written:  up to 12 V' in text, text
    # DC with no AMP in the read: the stored amplitude is unknown
    blind = {'wave': 'DC', 'offset': 3.0, 'load': 'HZ'}
    assert gui.sg_change_bound(blind, new) is None
    assert 'cannot be bounded' in gui.sg_live_load_text(
        1, 'preset', blind, new)
    # DC to DC never runs an amplitude
    assert gui.sg_change_bound(
        blind, {'wave': 'DC', 'offset': 1.0, 'load': 'HZ'}) == 3.0


def test_unknown_waves_and_non_finite_values_cannot_be_bounded():
    dc1 = {'wave': 'DC', 'offset': 1.0, 'load': 'HZ'}
    for now in ({'wave': 'PRBS', 'offset': 0.0, 'amp': 10.0, 'load': 'HZ'},
                {'wave': 'SINE', 'offset': 0.0, 'amp': float('nan'),
                 'load': 'HZ'},
                {'wave': 'SINE', 'offset': float('inf'), 'amp': 1.0,
                 'load': 'HZ'}):
        assert gui.sg_change_bound(now, dc1) is None, now
    assert gui.sg_change_bound(
        {'wave': 'DC', 'offset': 0.0, 'amp': 1.0, 'load': 'HZ'},
        dict(dc1, load='inf')) is None
    assert gui.sg_highz_factor('inf') is None
    assert gui.sg_peak_v('SINE', float('nan'), 0.0) is None
    assert gui.sg_peak_v('DC', None, float('inf')) is None


def test_bounds_are_printed_rounded_up():
    assert gui.volts_up(12.345) == '12.4'
    assert gui.volts_up(8.75) == '8.75'
    assert gui.volts_up(1000.4) == '1010'
    assert gui.volts_up(1.0) == '1'
    assert gui.volts_up(0.0) == '0'
    for v in (0.0123456, 1.2345, 9.9999, 123.456, 7.0):
        assert float(gui.volts_up(v)) >= v, v


def test_dc_to_dc_ignores_the_stored_amplitude_and_dc_to_sine_says_why():
    held = {'wave': 'DC', 'offset': 3.0, 'amp': 18.0, 'load': 'HZ'}
    same = {'wave': 'DC', 'offset': 3.0, 'amp': 1.0, 'load': 'HZ'}
    assert gui.sg_change_bound(held, same) == 3.0       # no false alarm
    assert 'While it is written' not in gui.sg_live_load_text(
        1, 'preset', held, same)
    text = gui.sg_live_load_text(
        1, 'preset', held,
        {'wave': 'SINE', 'amp': 1.0, 'offset': 3.0, 'load': 'HZ'})
    assert ('the 18 Vpp (as set) the generator reports holding can run '
            'around the old offset') in text, text
    # the DC-amplitude reason only when it is the one unknown
    dc = {'wave': 'DC', 'offset': 3.0, 'load': 'HZ'}
    for new in ({'wave': 'NOISE', 'stdev': 0.2, 'mean': 0.0, 'load': 'HZ'},
                {'wave': 'SINE', 'amp': 1.0, 'offset': 3.0, 'load': 'abc'}):
        other = gui.sg_live_load_text(1, 'preset', dc, new)
        assert 'did not report the amplitude' not in other, other
        assert 'answer No unless you know them' in other, other
    blind = gui.sg_live_load_text(
        1, 'preset', {'wave': 'DC', 'offset': 3.0, 'load': 'HZ'},
        {'wave': 'SINE', 'amp': 1.0, 'offset': 3.0, 'load': 'HZ'})
    assert ('cannot be bounded (the generator did not report the '
            'amplitude it holds in DC') in blind, blind


def test_bounds_never_print_low_or_crash_on_odd_floats():
    for v in (0.1 + 0.2, 12.300000000000002, 1.0000000000000002,
              999.9999999999999, 1.7e308, 5e-324):
        assert float(gui.volts_up(v)) >= v, v
    assert gui.volts_up(0.1 + 0.2) == '0.301'
    for v in (float('inf'), float('nan')):
        gui.volts_up(v)                    # no exception
    assert gui.sg_highz_factor('1e-320') is None
    assert gui.sg_change_bound(
        {'wave': 'DC', 'offset': 1e308, 'amp': 1e308, 'load': '50'},
        {'wave': 'SINE', 'offset': 1e308, 'amp': 1e308,
         'load': '50'}) is None


def test_a_state_word_that_is_neither_on_nor_off_asks():
    """#538's driver reads any state word but ON as state False and hands
    the word over as 'token': a load must take that as unread."""
    for token in ('', 'C1:OUTP', 'ONX', 'ON ', 'OFF\r', ' OFF', 'LOAD'):
        with _patched(S._MB({LIVE_Q: False})) as mb:
            app = _App()
            app.sg = _TokenSG(token=token)
            app.preset = DC_HALF
            _go(app, app.sg_load_preset)
            text = _questions(mb, LIVE_Q)[0][2]
            assert "output state could not be read" in text, text
            assert "is neither ON nor OFF" in text, text
            assert app.sg.writes == [], app.sg.writes
    with _patched(S._MB()) as mb:            # OFF with a token: no question
        app = _App()
        app.sg = _TokenSG(token='OFF')
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        assert mb.calls == [] and app.sent(1), (mb.calls, app.sg.writes)


def test_unread_polarity_and_a_blank_new_load_are_said_plainly():
    now = {'wave': 'DC', 'offset': 0.0, 'load': 'HZ', 'polarity': None}
    new = {'wave': 'DC', 'offset': 0.5, 'load': '', 'polarity': 'INVT'}
    text = gui.sg_live_load_text(1, 'preset', now, new)
    assert 'Now:  DC, offset 0 V; load High-Z, polarity not read' in text, \
        text
    assert 'New:  DC, offset 0.5 V; load not set, polarity INVT' in text, \
        text
    assert 'current polarity was not read: setting INVT may flip' in text, \
        text
    assert 'Load not set: Apply refuses a blank Load' in text, text
    assert 'Load changes' not in text, text          # no change to ''
    assert gui.sg_levels_text({'wave': 'DC', 'offset': 1, 'load': ' '}) == \
        'DC, offset 1 V; load not read'


def test_a_long_junk_state_word_is_cut_in_the_question():
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _App()
        app.sg = _TokenSG(token='X' * 500)
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        text = _questions(mb, LIVE_Q)[0][2]
        assert "'" + 'X' * 40 + "'" in text and 'X' * 41 not in text, text


def test_an_unread_load_is_never_shown_or_bounded_as_high_z():
    """#538's driver gives load None when the reply does not carry it."""
    with _patched(S._MB({LIVE_Q: False})) as mb:
        app = _App()
        app.sg = _TokenSG(token='ON', load=None)
        app.sg.state[1] = {'WVTP': 'SINE', 'AMP': 2.0, 'OFST': 0.0}
        app.sg_channel_widgets[1]['load'].set('')   # #538 blanks it too
        app.preset = {'1': {'waveform': 'DC', 'offset_v': 0.5}}
        _go(app, app.sg_load_preset)
        text = _questions(mb, LIVE_Q)[0][2]
        assert 'Now:  SINE, 2 Vpp, offset 0 V; load not read' in text, text
        assert 'High-Z' not in text.split('New:')[0], text
        assert 'While it is written:  cannot be bounded' in text, text


def test_an_unknown_current_state_cannot_be_bounded():
    new = {'wave': 'DC', 'offset': 3.0, 'load': 'HZ'}
    for now in (None,
                {'wave': None, 'load': 'HZ', 'polarity': 'NOR'},
                {'wave': 'DC', 'offset': 0.0, 'load': '50OHM'},
                {'wave': 'NOISE', 'stdev': 0.2, 'mean': 0.0, 'load': 'HZ'}):
        assert gui.sg_change_bound(now, new) is None, now
        text = gui.sg_live_load_text(1, 'preset', now, new,
                                     read_error='timeout' if now is None
                                     else None)
        assert 'While it is written:  cannot be bounded' in text, text
        assert 'answer No unless you know them' in text, text


def test_the_state_read_is_drained_and_held_under_the_io_lock():
    with _patched(S._MB({LIVE_Q: False})):
        app = _live_app()
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        tl = app.sg.timeline
        assert tl[:3] == [S.DRAIN, ('outp', 1), ('read', 1)], tl
        assert app.sg.drain_owned == [True], app.sg.drain_owned
        assert app.sg.read_owned[:2] == [True, True], app.sg.read_owned


def test_the_profile_summary_waits_for_the_lcr_and_scope_lines():
    """With the SG read refused, the summary would have gone up first and
    the LCR apply's own line would have hidden the skipped SG."""
    with _patched(S._MB()):
        app = _App(lcr=True)
        app.profile = dict(_bias_profile(on=False), siggen=DC_HALF)
        app.bg_refuse = 0
        app._bg_busy.add('sg-io')
        _go(app, app.load_bench_profile)
        assert app.status_bar.text == (
            "Bench profile 'BENCH': LCR sent, SG CH1 not loaded (the SG "
            "was busy, load again)"), app.status_bar.text


def test_an_error_mid_load_frees_the_load_flag():
    with _patched(S._MB()):
        app = _App()
        app.preset = BOTH

        def boom(ch):
            raise RuntimeError('panel gone')
        app._sg_update_visibility = boom
        _go(app, app.sg_load_preset)
        assert not app._sg_loading
        assert 'SG CH1 not sent (bad value: panel gone)' in \
            app.status_bar.text, app.status_bar.text
        app._sg_update_visibility = lambda ch: None
        _go(app, app.sg_load_preset)          # a later load still runs
        assert app.sent(1) and app.sent(2), app.sg.writes


def test_an_error_outside_the_guarded_steps_still_ends_the_load():
    """Even the lock note raising (a window going away) ends the load with
    its flag freed and the channel saying why."""
    with _patched(S._MB()):
        app = _App()
        app._sldea_live_ch = 1
        app.preset = BOTH

        def gone(ch):
            raise RuntimeError('window gone')
        app._sg_live_locked = gone
        _go(app, app.sg_load_preset)
        assert not app._sg_loading
        assert "SG CH1 not loaded (error: window gone)" in \
            app.status_bar.text, app.status_bar.text
        assert app.sg.writes == [], app.sg.writes


def test_a_button_only_skip_says_so():
    with _patched(S._MB({LIVE_Q: False})):
        app = _App()
        app.sg_channel_widgets[1]['output'].set(True)
        app.preset = DC_HALF
        _go(app, app.sg_load_preset)
        assert app.status_bar.text == \
            "Preset 'P': SG CH1 skipped (Output button ON, you said No)", \
            app.status_bar.text


def test_an_unread_bswv_still_shows_load_and_polarity():
    text = gui.sg_live_load_text(
        1, 'preset', gui.sg_levels_from_read(
            None, {'state': True, 'load': 'HZ', 'polarity': 'NOR'}),
        {'wave': 'DC', 'offset': 0.5, 'load': '50', 'polarity': 'NOR'})
    assert 'Now:  levels not read; load High-Z, polarity NOR' in text, text
    assert 'Load changes from High-Z to 50 ohm' in text, text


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
    assert gui.sg_peak_v('RAMP', 1.0, 0.0) == 0.5
    assert gui.sg_peak_v('PULSE', 3.0, 1.0) == 2.5
    assert gui.sg_peak_v('ARB', '1', '0') == 0.5
    assert gui.sg_peak_v('NOISE', 1.0, 0.0) is None
    assert gui.sg_peak_v('SINE', None, 0.0) is None
    assert gui.sg_peak_v('SINE', 1.0, '') is None


def test_the_high_z_factor_follows_the_load_setting():
    for load in ('HZ', 'High-Z', ' hz '):
        assert gui.sg_highz_factor(load) == 1.0, load
    assert gui.sg_highz_factor('50') == 2.0
    assert gui.sg_highz_factor(50.0) == 2.0
    assert gui.sg_highz_factor('100') == 1.5
    assert gui.sg_highz_factor('50 ohm') is None
    assert gui.sg_highz_factor('-5') is None


def test_the_noise_question_says_the_peak_is_not_bounded():
    text = gui.sg_live_load_text(
        1, 'preset', None,
        {'wave': 'NOISE', 'stdev': 0.2, 'mean': 0.0, 'load': 'HZ'})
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
