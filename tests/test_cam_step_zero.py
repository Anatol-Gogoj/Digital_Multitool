#!/usr/bin/env python3
"""Webcam stepped capture: a default-No box before anything is touched,
and its channel zeroed when it ends (#521). No hardware, no Tk.

The gap: Run sweep stepped SG CH1 from 0 to 5 V by default, with no
question, and left the last level on the channel at done, Stop and error.
With the output ON the Trek stayed at the last level (5 kV by default);
with it OFF the level stayed staged for the next Output ON. Window close
zeroed only a running SLDEA run's channel. What is pinned here:

* Run sweep asks first, Enter = No, before the camera or the SG is
  touched. The box quotes the levels, the peak kV at the DEA and the
  channel's output state, read from the generator just then (echo-checked,
  under the SG's I/O lock, no drain: PR #544 review). No writes nothing and leaves
  the camera alone. A read that fails says so and says to treat the
  output as ON.
* A finished, a stopped and a failed DC offset sweep each end with
  offset 0 V and output OFF on the generator, in that order, under one
  hold of the SG's I/O lock; the status line says so. An amplitude sweep
  gets the output OFF, then (once OFF reads back) its pre-sweep amplitude
  set back. A zero that fails still tries the output OFF, and says NOT
  zeroed in the status line and in a box. The Signal Gen tab's Output
  button follows what the zero left.
* Stop shows "stopped" only once the worker has zeroed the channel.
* Window close sets every channel a DC offset sweep was started on to
  0 V before both outputs go off, and while a sweep is still running it
  holds the SG's I/O lock until the session is closed, so a level write
  queued behind it fails on the closed session.

The start path, the worker and the queue drain are the REAL methods, on
the stub app of tests/test_sldea_interlock.py (borrowed, not edited) with
a fake SG of this file's own. The close is the REAL _on_app_close on a
small stub of its own.

Run: .venv/bin/python tests/test_cam_step_zero.py
"""
import os as _os
import sys as _sys
import tempfile as _tempfile
import threading as _threading
import time as _time
import traceback as _traceback

HERE = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, _os.path.dirname(HERE))
_sys.path.insert(0, HERE)

import gui  # noqa: E402
import test_sldea_interlock as T  # noqa: E402

G = gui.InstrumentControlGUI
CAM_Q = gui.CAM_STEP_Q


class _SG:
    """BK4055B stand-in with state. Writes take the SG's I/O lock, as the
    driver's do, and are recorded as (call, channel, args, lock held by
    the writer). After close() every call raises, as a closed VISA session
    does. A method named in `fail` raises after `fail_after` successful
    calls of it. With `hold` set, set_basic_wave waits on it before it
    takes the lock, and sets `held` while it waits."""

    def __init__(self, state=False, load='HZ', bswv=None):
        self.writes, self.reads = [], []
        self.state = {1: state, 2: state}
        self.offset = {1: None, 2: None}
        self.load = load
        self.bswv = {'WVTP': 'DC', 'OFST': 0.0} if bswv is None else bswv
        self.fail, self.fail_after, self.calls = set(), 0, {}
        self.closed = False
        self.hold = None
        self.held = _threading.Event()
        self.read_error = None
        self.on_write = None         # called as on_write(call, channel, args)
        self.stuck_on = False        # OUTP? keeps reading ON (wedged box)
        self.token = None            # PR #538's state word, when set
        self.swallow_amp = False     # an AMP write is taken and does nothing
        self.stale = []              # OUTP? states answered before the real

    def _check(self, name):
        if self.closed:
            raise IOError('VI_ERROR_INV_OBJECT (session closed)')
        n = self.calls.get(name, 0)
        self.calls[name] = n + 1
        if name in self.fail and n >= self.fail_after:
            raise IOError('VI_ERROR_TMO (fake dead link)')

    def _write(self, name, channel, *args):
        lock = gui._io_lock(self)
        owned = lock._is_owned()         # held by the caller already?
        with lock:
            self._check(name)
            self.writes.append((name, channel, args, owned))
        if self.on_write is not None:
            self.on_write(name, channel, args)

    def set_basic_wave(self, channel, **params):
        if self.hold is not None:
            self.held.set()
            if not self.hold.wait(10):
                raise TimeoutError("held write never released")
        self._write('set_basic_wave', channel, params)
        if 'OFST' in params:
            self.offset[channel] = params['OFST']
        if isinstance(self.bswv, dict) and not (
                self.swallow_amp and 'AMP' in params):
            self.bswv.update(params)

    def set_offset(self, channel, offset_v):
        self._write('set_offset', channel, offset_v)
        self.offset[channel] = offset_v

    def set_output(self, channel, on):
        self._write('set_output', channel, on)
        self.state[channel] = on

    def burst_trigger(self, channel):
        self._write('burst_trigger', channel)

    def _drain(self):
        self.reads.append(('drain', gui._io_lock(self)._is_owned()))

    def get_output_dict(self, channel, check_echo=False):
        self.reads.append(('OUTP?', channel, check_echo,
                           gui._io_lock(self)._is_owned()))
        if self.closed:
            raise IOError('VI_ERROR_INV_OBJECT (session closed)')
        if self.read_error is not None:
            raise self.read_error
        if self.stale:               # a late reply to an earlier OUTP?
            return {'state': self.stale.pop(0), 'load': self.load,
                    'polarity': 'NOR'}
        out = {'state': self.state[channel] or self.stuck_on,
               'load': self.load,
               'polarity': 'NOR'}
        if self.token is not None:   # as PR #538's driver reports it
            out['token'] = self.token
            out['state'] = self.token == 'ON'
        return out

    def get_basic_wave_dict(self, channel, check_echo=False):
        self.reads.append(('BSWV?', channel, check_echo,
                           gui._io_lock(self)._is_owned()))
        if isinstance(self.bswv, Exception):
            raise self.bswv
        return dict(self.bswv)

    def go_local(self):
        pass

    def close(self):
        self.closed = True


class _Label:
    def __init__(self):
        self.text, self.fg = None, None

    def config(self, text=None, foreground=None, **_kw):
        if text is not None:
            self.text = text
        if foreground is not None:
            self.fg = foreground


class _Bool:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


class _App(T._App):
    """The interlock suite's stub app, with the real queue drain and
    widgets that keep what they were told, the Signal Gen tab's output
    switch and button included."""
    _drain_cam_queue = G._drain_cam_queue

    def __init__(self, tmp, sg=None, **kw):
        super().__init__(tmp, **kw)
        self.sg = sg if sg is not None else _SG()
        self.status_bar = _Label()
        self.cam_seq_btn = _Label()
        self.cam_seq_status = _Label()
        # the panel shows ON (red) until the zero says otherwise
        self.sg_channel_widgets = {1: {'output': _Bool(True)},
                                   2: {'output': _Bool(True)}}
        self.buttons = []

    def _sg_set_output_button(self, ch, on):
        self.buttons.append((ch, on))


def _pump(app, until, timeout=10.0):
    """Play the root's queued callbacks a round at a time (the drain
    re-queues itself while a worker lives) until `until()` holds."""
    end = _time.monotonic() + timeout
    while _time.monotonic() < end:
        with app.root._lock:
            batch, app.root.pending[:] = list(app.root.pending), []
        for fn, args in batch:
            fn(*args)
        if until():
            return True
        _time.sleep(0.02)
    return until()


def _start(app, levels='1 2', dwell='0', param='DC offset (V)', ch='1'):
    app.cam_step_levels = T._var(levels)
    app.cam_step_dwell = T._var(dwell)
    app.cam_sg_param = T._var(param)
    app.cam_sg_ch = T._var(ch)
    app._cam_start_sequence()


def _finish(app):
    assert app.cam_seq_thread is not None, "no worker started"
    app.cam_seq_thread.join(10)
    assert not app.cam_seq_thread.is_alive()
    assert _pump(app, lambda: not app.root.pending and
                 app.cam_seq_btn.text == "Run sweep"), app.cam_seq_status.text


def _calls(sg):
    return [(w[0], w[1], w[2]) for w in sg.writes]


ZERO_1 = [('set_offset', 1, (0.0,)), ('set_output', 1, (False,))]


# --------------------------------------------------------------------------
# The box
# --------------------------------------------------------------------------

def test_no_at_the_box_writes_nothing_and_leaves_the_camera_alone():
    for state in (False, True):
        mb = T._MB({CAM_Q: False})
        with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
            app = _App(tmp, sg=_SG(state=state))
            _start(app)
            assert mb.titles() == [CAM_Q], mb.calls
            assert mb.calls[0][3].get('default') == 'no', mb.calls
            assert app.sg.writes == [], app.sg.writes
            assert app.events == [], "the camera was touched before Yes"
            assert app.cam_seq_thread is None and not app.cam_seq_running
            assert app._cam_seq_kind is None
            assert 'nothing written' in app.cam_seq_status.text
            assert not getattr(app, '_cam_seq_ofst_chs', None)


def test_the_box_quotes_the_output_state_read_now():
    for state, says in ((True, "CH1 output is ON (read now)"),
                        (False, "CH1 output is OFF (read now)")):
        mb = T._MB({CAM_Q: False})
        with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
            app = _App(tmp, sg=_SG(state=state))
            _start(app, levels='0 1 2 3 4 5')
            msg = mb.message(CAM_Q)
            assert says in msg, msg
            assert "from 0 to 5 V (6 levels)" in msg, msg
            assert "up to 5 kV at the DEA" in msg, msg
            # no drain (PR #544 review), each read echo-checked, all under
            # the lock
            assert [r[0] for r in app.sg.reads] == ['OUTP?',
                                                    'BSWV?'], app.sg.reads
            assert all(r[-1] for r in app.sg.reads), app.sg.reads
            assert all(r[2] for r in app.sg.reads), app.sg.reads


def test_a_read_that_fails_says_so_and_says_treat_it_as_on():
    mb = T._MB({CAM_Q: False})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG()
        sg.read_error = TimeoutError("VI_ERROR_TMO")
        app = _App(tmp, sg=sg)
        _start(app, levels='0 2.5')
        msg = mb.message(CAM_Q)
        assert "could not be read now (TimeoutError: VI_ERROR_TMO)" in msg, \
            msg
        assert "Treat it as ON" in msg, msg
        # BSWV? is not asked after a failed OUTP?: a lower bound only
        assert "at least 2.5 kV" in msg and "front panel" in msg, msg
        assert [r[0] for r in sg.reads] == ['OUTP?'], sg.reads
        assert sg.writes == []


def test_the_peak_follows_the_waveform_read():
    T_ = gui.cam_step_text
    on = {'state': True, 'load': 'HZ'}
    # DC offset on DC: the largest |level|, a middle one included
    msg = T_(1, 'OFST', [0.0, -4.0, 1.0], on, {'WVTP': 'DC', 'OFST': 1.0})
    assert "the largest 4 V" in msg and "up to 4 kV" in msg, msg
    # DC offset on SINE: plus half the amplitude read
    msg = T_(2, 'OFST', [0.0, 5.0], on, {'WVTP': 'SINE', 'AMP': 2.0})
    assert "SG CH2 DC offset" in msg and "up to 6 kV" in msg, msg
    # amplitude sweep: |offset| + half the largest amplitude
    msg = T_(1, 'AMP', [1.0, 4.0], on, {'WVTP': 'SINE', 'OFST': -0.5})
    assert "amplitude from 1 to 4 Vpp" in msg and "up to 2.5 kV" in msg, msg
    # its amplitude unread: the last one stays staged, and the box says so
    assert "output is switched OFF. Its amplitude could not be read" in msg
    assert "stays staged" in msg, msg
    msg = T_(1, 'AMP', [1.0, 4.0], on,
             {'WVTP': 'SINE', 'OFST': 0.0, 'AMP': 0.5})
    assert "amplitude is set back to 0.5 Vpp (read now)" in msg, msg
    # missing parts give a lower bound, NOISE and unknown types none
    msg = T_(1, 'OFST', [3.0], on, {'WVTP': 'SQUARE'})
    assert "at least 3 kV" in msg and "amplitude could not be read" in msg
    msg = T_(1, 'OFST', [3.0], on, {'WVTP': 'NOISE'})
    assert "peak at the DEA is unknown" in msg and "NOISE" in msg, msg
    msg = T_(1, 'OFST', [3.0], on, {'WVTP': 'HARM'})
    assert "peak at the DEA is unknown" in msg and "HARM" in msg, msg
    # a resistive load is named
    msg = T_(1, 'OFST', [3.0], {'state': False, 'load': '50'},
             {'WVTP': 'DC'})
    assert "Load is set to 50 ohm" in msg and "High-Z" in msg, msg
    # into the Trek's high impedance a 50 ohm setting doubles: 6 kV
    assert "up to 6 kV at the DEA" in msg and "2 times" in msg, msg
    msg = T_(1, 'OFST', [3.0], {'state': False, 'load': '1000'},
             {'WVTP': 'DC'})
    assert "up to 3.15 kV" in msg and "1.05 times" in msg, msg
    msg = T_(1, 'OFST', [3.0], {'state': False, 'load': 'ODD'},
             {'WVTP': 'DC'})
    assert "at least 3 kV" in msg and "not a number of ohms" in msg, msg
    # a lower bound includes a known Load's rise: 50 ohm and the waveform
    # unread is at least 6 kV, not 3
    msg = T_(1, 'OFST', [3.0], {'state': False, 'load': '50'}, None)
    assert "at least 6 kV" in msg, msg
    assert "which the figure above includes" in msg, msg
    msg = T_(1, 'OFST', [3.0], {'state': False, 'load': '50'},
             {'WVTP': 'NOISE'})
    assert "peak at the DEA is unknown" in msg, msg
    assert "the peak is unknown anyway" in msg, msg
    assert "figure above includes" not in msg, msg
    # no read at all: the Load is not High-Z either
    msg = T_(1, 'OFST', [3.0], None, {'WVTP': 'DC'})
    assert "up to" not in msg and "at least 3 kV" in msg, msg
    # a Load that could not be read (PR #538 gives None for a missing or
    # malformed LOAD) is not High-Z: no peak, only a lower bound
    for outp in ({'state': False, 'load': None, 'polarity': None},
                 {'state': True}):
        msg = T_(1, 'OFST', [3.0], outp, {'WVTP': 'DC'})
        assert "up to" not in msg, msg
        assert "at least 3 kV" in msg, msg
        assert "its Load setting could not be read" in msg, msg
        assert "Load setting could not be read now" in msg, msg
        assert "Set Load to High-Z first" in msg, msg
        # the output state is still quoted as read
        assert ("output is ON (read now)" in msg) is bool(outp['state'])
    assert "set to 0 V and its output switched OFF" in msg, msg


def test_the_box_comes_before_the_camera_and_nothing_written_until_yes():
    mb = T._MB({CAM_Q: True})
    seen = []
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp)
        real = mb.askyesno

        def ask(title, message, **kw):
            seen.append((list(app.events), list(app.sg.writes)))
            return real(title, message, **kw)
        mb.askyesno = ask
        _start(app)
        _finish(app)
        assert seen == [([], [])], seen
        assert app.events == ['cam_stop_preview'], app.events


def test_a_change_under_the_box_is_checked_again_after_yes():
    """The box is modal, but Tk runs under it: the SG reconnected, a
    Signal Gen sweep started on the channel, or a close begun while it
    was open starts nothing."""
    cases = {
        'reconnected': lambda app: setattr(app, 'sg', _SG()),
        'disconnected': lambda app: setattr(app, 'sg', None),
        'sg sweep': lambda app: (setattr(app, '_sg_sweep_ch', 1),
                                 setattr(app, 'sg_sweeping', True)),
        'closing': lambda app: setattr(app, '_app_closing', True),
    }
    for name, change in cases.items():
        mb = T._MB({CAM_Q: True})
        with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
            app = _App(tmp)
            first = app.sg
            real = mb.askyesno

            def ask(title, message, **kw):
                change(app)
                return real(title, message, **kw)
            mb.askyesno = ask
            _start(app)
            assert app.cam_seq_thread is None, name
            assert first.writes == [], (name, first.writes)
            assert app.events == [], name


# --------------------------------------------------------------------------
# The zero at done, Stop and error
# --------------------------------------------------------------------------

def test_a_finished_sweep_ends_at_0v_and_output_off():
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp, sg=_SG(state=True))
        _start(app, levels='1 2')
        _finish(app)
        assert _calls(app.sg) == [
            ('set_basic_wave', 1, ({'OFST': 1.0},)),
            ('set_basic_wave', 1, ({'OFST': 2.0},))] + ZERO_1, app.sg.writes
        # both zero writes under one hold of the lock, taken by the
        # worker; the level writes take only the driver's own
        assert [w[3] for w in app.sg.writes] == [False, False, True, True], \
            app.sg.writes
        assert app.sg.offset[1] == 0.0 and app.sg.state[1] is False
        # OFF read back after the writes, echo-checked, locked, no drain
        assert 'drain' not in [r[0] for r in app.sg.reads], app.sg.reads
        assert app.sg.reads[-1][0] == 'OUTP?'
        assert app.sg.reads[-1][2] is True and app.sg.reads[-1][3] is True
        # the Signal Gen tab's Output button follows: OFF
        assert app.sg_channel_widgets[1]['output'].get() is False
        assert app.buttons == [(1, False)], app.buttons
        text = app.cam_seq_status.text
        assert text.startswith("Capture complete: 2 shots"), text
        assert "(read back)" in text, text
        assert "SG CH1 set to 0 V, output OFF" in text, text
        assert app.status_bar.text == text
        assert mb.titles() == [CAM_Q], mb.calls
        assert app._cam_seq_ofst_chs == {1}


def test_a_stopped_sweep_ends_at_0v_and_output_off_and_says_so_after():
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp, sg=_SG(state=True))
        _start(app, levels='3 4 5', dwell='30')        # parked mid-dwell
        assert T._wait_for(lambda: app.sg.writes), "sweep never wrote"
        lock = gui._io_lock(app.sg)
        lock.acquire()                         # the zero waits for this
        try:
            app.cam_toggle_sequence()          # Stop
            assert "Stopping" in app.cam_seq_status.text
            # the drain keeps polling while the worker zeroes: no
            # "stopped" yet, and the button still says Stop
            _pump(app, lambda: False, timeout=0.5)
            assert app.cam_seq_thread.is_alive()
            assert "Stopping" in app.cam_seq_status.text, \
                app.cam_seq_status.text
            assert app.root.pending, "the drain stopped polling"
        finally:
            lock.release()
        _finish(app)
        assert _calls(app.sg) == [
            ('set_basic_wave', 1, ({'OFST': 3.0},))] + ZERO_1, app.sg.writes
        text = app.cam_seq_status.text
        assert text.startswith("Capture stopped after 0 of 3 shots"), text
        assert "SG CH1 set to 0 V, output OFF" in text, text
        assert mb.titles() == [CAM_Q], mb.calls
        assert app.buttons == [(1, False)], app.buttons


def test_a_failed_sweep_ends_at_0v_and_output_off():
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=True)
        sg.fail, sg.fail_after = {'set_basic_wave'}, 1   # level 2 fails
        app = _App(tmp, sg=sg)
        _start(app, levels='1 2 3')
        _finish(app)
        assert _calls(sg) == [
            ('set_basic_wave', 1, ({'OFST': 1.0},))] + ZERO_1, sg.writes
        text = app.cam_seq_status.text
        assert text.startswith("Capture failed: VI_ERROR_TMO"), text
        assert "SG CH1 set to 0 V, output OFF" in text, text
        assert mb.titles() == [CAM_Q], mb.calls
        assert app.buttons == [(1, False)], app.buttons


def test_a_failed_first_write_still_zeroes():
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=True)
        sg.fail = {'set_basic_wave'}
        app = _App(tmp, sg=sg)
        _start(app, levels='5')
        _finish(app)
        assert _calls(sg) == ZERO_1, sg.writes


def test_an_amplitude_sweep_ends_output_off_then_its_amplitude_back():
    """Owner's decision on the PR #544 review: output OFF, OFF read back,
    then the amplitude the box read set back with the same BSWV AMP write
    under the zero's lock hold, then read back under the SG's I/O lock
    after the settle. No 0 V: the offset is the operator's."""
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp, sg=_SG(state=True, bswv={'WVTP': 'SINE',
                                                 'OFST': 0.0, 'AMP': 0.5}))
        _start(app, levels='1 2', param='Amplitude (Vpp)', ch='2')
        _finish(app)
        assert _calls(app.sg) == [
            ('set_basic_wave', 2, ({'AMP': 1.0},)),
            ('set_basic_wave', 2, ({'AMP': 2.0},)),
            ('set_output', 2, (False,)),
            ('set_basic_wave', 2, ({'AMP': 0.5},))], app.sg.writes
        # the zero's writes under the worker's lock hold
        assert [w[3] for w in app.sg.writes[2:]] == [True, True]
        # the amplitude goes back only after OFF was read back (twice), and
        # is itself read back, echo-checked, under the SG's I/O lock after
        # the settle
        kinds = [r[0] for r in app.sg.reads]
        assert kinds == ['OUTP?', 'BSWV?', 'OUTP?', 'OUTP?', 'BSWV?'], kinds
        assert all(r[2] and r[3] for r in app.sg.reads), app.sg.reads
        text = app.cam_seq_status.text
        assert "SG CH2 output OFF (read back), amplitude set back to " \
               "0.5 Vpp (read back)" in text, text
        assert app.cam_seq_status.fg == gui.uc.TEXT_OK
        assert mb.titles() == [CAM_Q], mb.calls
        assert app.buttons == [(2, False)], app.buttons
        # an amplitude sweep marks no channel for the close's 0 V
        assert not getattr(app, '_cam_seq_ofst_chs', None)


def test_the_amplitude_settle_is_outside_the_lock():
    """The 0.2 s settle before the amplitude's read-back is slept with the
    SG's I/O lock released, as the #65 sweep does: a LIVE run on the other
    channel and the window close do not wait it out. The write itself is
    under the zero's hold."""
    import types
    real = gui.time
    seen = []
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=True, bswv={'WVTP': 'SINE', 'OFST': 0.0, 'AMP': 0.5})
        app = _App(tmp, sg=sg)

        def sleep(s):
            if s == 0.2:
                seen.append(gui._io_lock(sg)._is_owned())
            real.sleep(s)
        gui.time = types.SimpleNamespace(sleep=sleep,
                                         monotonic=real.monotonic)
        try:
            _start(app, levels='1', param='Amplitude (Vpp)')
            _finish(app)
        finally:
            gui.time = real
        assert seen == [False], seen
        assert sg.writes[-1][0:3] == ('set_basic_wave', 1, ({'AMP': 0.5},))
        assert sg.writes[-1][3] is True, sg.writes      # under the hold
        assert "amplitude set back to 0.5 Vpp (read back)" in \
            app.cam_seq_status.text


def test_a_signal_gen_command_in_the_gap_keeps_its_panel():
    """An Output ON run and finished on the Signal Gen tab in the gap
    before the amplitude's read-back sets the panel ON; the zero's OFF,
    read before it, must not draw over it."""
    import types
    real = gui.time
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=True, bswv={'WVTP': 'SINE', 'OFST': 0.0, 'AMP': 0.5})
        app = _App(tmp, sg=sg)

        def sleep(s):
            if s == 0.2:
                # the operator's Output ON, started and finished in the gap
                app._sg_io_starts = getattr(app, '_sg_io_starts', 0) + 1
                sg.set_output(1, True)
                app.sg_channel_widgets[1]['output'].set(True)
            real.sleep(s)
        gui.time = types.SimpleNamespace(sleep=sleep,
                                         monotonic=real.monotonic)
        try:
            _start(app, levels='1', param='Amplitude (Vpp)')
            _finish(app)
        finally:
            gui.time = real
        assert sg.state[1] is True
        assert app.sg_channel_widgets[1]['output'].get() is True
        assert app.buttons == [], app.buttons


def test_commands_before_the_sweep_do_not_hold_the_panel_off():
    """The sweep snapshots the Signal Gen command count when it starts:
    commands before it (the connect's own read, say) leave a confirmed OFF
    drawn. Without the snapshot the real app would never draw it."""
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp, sg=_SG(state=True))
        app._sg_io_starts = 5
        _start(app, levels='1')
        _finish(app)
        assert app._cam_seq_sg_starts == 5
        assert app.buttons == [(1, False)], app.buttons
        assert app.sg_channel_widgets[1]['output'].get() is False


def test_signal_gen_commands_are_counted_for_the_panel():
    """_run_bg counts every 'sg-io' start, which the stepped capture
    compares against its start's snapshot."""
    mb = T._MB()
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp)
        app.root.after = lambda ms, fn, *a: app.root.pending.append((fn, a))
        before = getattr(app, '_sg_io_starts', 0)
        done = []
        assert G._run_bg(app, lambda: None, lambda r, e: done.append(e),
                         busy='sg-io')
        assert _pump(app, lambda: bool(done))
        assert app._sg_io_starts == before + 1
        G._run_bg(app, lambda: None, lambda r, e: done.append(e),
                  busy='scope-io')
        assert _pump(app, lambda: len(done) == 2)
        assert app._sg_io_starts == before + 1


def test_an_amplitude_not_set_back_says_it_is_still_staged():
    """Its pre-sweep amplitude unread, or the write back failing: the
    output still reads OFF, so no alarm box, but the status line says the
    last amplitude is staged, in the alert color."""
    amp = {'WVTP': 'SINE', 'OFST': 0.0, 'AMP': 0.5}
    for name, bswv, fail_after, swallow, says in (
            ('unread', {'WVTP': 'SINE', 'OFST': 0.0}, None, False,
             "3 Vpp, is still staged (its amplitude before the sweep could"),
            ('write fails', dict(amp), 2, False,
             "3 Vpp, may still be staged (setting 0.5 Vpp back failed"),
            ('write swallowed', dict(amp), None, True,
             "3 Vpp, may still be staged (0.5 Vpp was sent back but the "
             "generator reads 3 Vpp)"),
            ('read-back fails', dict(amp), None, 'raise',
             "3 Vpp, may still be staged (0.5 Vpp was sent back but not "
             "read back: VI_ERROR_TMO")):
        mb = T._MB({CAM_Q: True})
        with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
            sg = _SG(state=True, bswv=bswv)
            if fail_after is not None:
                sg.fail, sg.fail_after = {'set_basic_wave'}, fail_after
            def on_write(call, ch, args, sg=sg, swallow=swallow):
                if call != 'set_output':
                    return
                if swallow == 'raise':
                    sg.bswv = IOError('VI_ERROR_TMO')
                else:
                    sg.swallow_amp = swallow
            sg.on_write = on_write
            app = _App(tmp, sg=sg)
            _start(app, levels='1 3', param='Amplitude (Vpp)')
            _finish(app)
            sent = ['set_basic_wave', 'set_basic_wave', 'set_output']
            if swallow:                 # the write went out either way
                sent.append('set_basic_wave')
            assert [c[0] for c in _calls(sg)] == sent, (name, sg.writes)
            text = app.cam_seq_status.text
            assert "SG CH1 output OFF (read back), but the last amplitude " \
                   "sent, " + says in text, (name, text)
            assert app.cam_seq_status.fg == gui.uc.TEXT_ALERT, name
            assert mb.titles('showerror') == [], (name, mb.calls)
            assert app.buttons == [(1, False)], (name, app.buttons)


def test_an_amplitude_goes_back_only_to_an_output_read_back_off():
    """The amplitude before the sweep can be larger than its last level,
    so it is never written to an output that may still be ON."""
    for setup in (lambda sg: setattr(sg, 'stuck_on', True),
                  lambda sg: sg.fail.add('set_output')):
        mb = T._MB({CAM_Q: True})
        with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
            sg = _SG(state=True, bswv={'WVTP': 'SINE', 'OFST': 0.0,
                                       'AMP': 8.0})
            app = _App(tmp, sg=sg)
            sg.on_write = (lambda call, ch, args, sg=sg, setup=setup:
                           setup(sg) if call == 'set_basic_wave' else None)
            _start(app, levels='1', param='Amplitude (Vpp)')
            _finish(app)
            assert ('set_basic_wave', 1, ({'AMP': 8.0},)) not in _calls(sg)
            assert "SG CH1 NOT zeroed" in app.cam_seq_status.text
            assert "check its amplitude" in app.cam_seq_status.text
            assert mb.titles('showerror') == [gui.CAM_STEP_NOT_ZEROED]
            # OFF not confirmed: the panel shows ON, energized
            assert app.sg_channel_widgets[1]['output'].get() is True
            assert app.buttons == [(1, True)], app.buttons

def test_a_zero_that_fails_still_tries_output_off_and_raises_the_alarm():
    for fail, tried in (({'set_offset'}, ['set_offset', 'set_output']),
                        ({'set_output'}, ['set_offset', 'set_output'])):
        mb = T._MB({CAM_Q: True})
        with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
            sg = _SG(state=True)
            app = _App(tmp, sg=sg)
            sg.fail = set(fail)
            _start(app, levels='2')
            _finish(app)
            assert [c for c, n in sg.calls.items()
                    if c != 'set_basic_wave'] == tried, sg.calls
            text = app.cam_seq_status.text
            assert "SG CH1 NOT zeroed" in text, text
            assert mb.titles('showerror') == [gui.CAM_STEP_NOT_ZEROED], \
                mb.calls
            assert "NOT zeroed" in mb.message(gui.CAM_STEP_NOT_ZEROED)
            if 'set_offset' in fail:
                assert sg.state[1] is False     # output OFF still went out


def test_a_sweep_that_wrote_nothing_does_not_zero():
    """Stopped before its first level: the channel is as the operator
    left it, and the sweep does not reach for it."""
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp, sg=_SG(state=True))
        app.cam_seq_running = False            # Stop came first
        app._cam_seq_gen = object()
        app._cam_seq_worker(1, 'OFST', [1.0], 0.0, None, '.', 'cap',
                            {'kind': 'cv2', 'index': 0})
        assert app.sg.writes == []
        [evt] = T._drain(app.cam_seq_queue)
        assert evt[0] == 'stopped' and evt[3] == '', evt


# --------------------------------------------------------------------------
# Window close
# --------------------------------------------------------------------------

class _Root:
    def __init__(self):
        self.destroyed = False

    def update(self):
        pass

    def destroy(self):
        self.destroyed = True


class _CloseApp:
    """Just what the REAL _on_app_close reads, no SLDEA run going."""
    _on_app_close = G._on_app_close

    def __init__(self, sg, ofst_chs=(), worker=None):
        self.root = _Root()
        self.sg = sg
        self.lcr = self.scope = self.psu = self.dmm = self.cam = None
        self.sg_sweeping = False
        self._sldea_running = False
        self._sldea_live_ch = self._sldea_sg_dc_ch = None
        self._sldea_close_zeroed = None
        self.cam_seq_running = worker is not None
        self.cam_seq_thread = worker
        self._cam_seq_kind = 'sweep' if worker is not None else None
        self._cam_seq_ofst_chs = set(ofst_chs)

    def cam_stop_preview(self):
        pass


def test_close_after_a_sweep_zeroes_that_channel_first():
    for chs, zeroed in (({1}, [1]), ({2}, [2]), ({1, 2}, [1, 2])):
        sg = _SG(state=True)
        app = _CloseApp(sg, ofst_chs=chs)
        app._on_app_close()
        assert _calls(sg) == [('set_offset', c, (0.0,)) for c in zeroed] + [
            ('set_output', 1, (False,)), ('set_output', 2, (False,))], \
            sg.writes
        assert sg.closed and app.root.destroyed
        assert app._sldea_close_zeroed is None    # the run's record only


def test_close_with_no_sweep_writes_no_offset():
    sg = _SG(state=True)
    app = _CloseApp(sg)
    app._on_app_close()
    assert _calls(sg) == [('set_output', 1, (False,)),
                          ('set_output', 2, (False,))], sg.writes


def test_close_on_a_dead_link_still_switches_both_outputs_off():
    sg = _SG(state=True)
    sg.fail = {'set_offset'}
    app = _CloseApp(sg, ofst_chs={1})
    app._on_app_close()
    assert [w[0:2] for w in sg.writes] == [('set_output', 1),
                                          ('set_output', 2)], sg.writes
    assert app.root.destroyed


def test_close_during_a_sweep_holds_the_lock_until_the_session_closes():
    """A level write queued behind the close's zero lands on the closed
    session and fails, so the channel stays at 0 V and OFF."""
    sg = _SG(state=True)
    gate = _threading.Event()
    worker = _threading.Thread(target=gate.wait, args=(10,), daemon=True)
    worker.start()
    app = _CloseApp(sg, ofst_chs={1}, worker=worker)
    late = {}

    def level():
        try:
            sg.set_basic_wave(1, OFST=5.0)
            late['result'] = 'landed'
        except Exception as e:
            late['result'] = repr(e)

    queued = []
    real = sg.set_offset

    def set_offset(channel, offset_v):
        real(channel, offset_v)
        if not queued:                 # the sweep's next level, queued now
            t = _threading.Thread(target=level, daemon=True)
            queued.append(t)
            t.start()
            _time.sleep(0.2)           # it is waiting for the lock
    sg.set_offset = set_offset
    try:
        app._on_app_close()
    finally:
        gate.set()
    queued[0].join(5)
    assert 'session closed' in late.get('result', ''), late
    assert sg.offset[1] == 0.0 and sg.state[1] is False, sg.writes
    assert not app.cam_seq_running
    assert [w[0] for w in sg.writes] == ['set_offset', 'set_output',
                                         'set_output'], sg.writes
    assert not gui._io_lock(sg)._is_owned()


def test_close_with_no_sweep_running_holds_no_lock_past_its_writes():
    """With no LIVE run and no sweep running, nothing is waited for: the
    close takes no lock (as before #521)."""
    sg = _SG(state=True)
    app = _CloseApp(sg, ofst_chs={1})
    seen = []
    real = sg.set_output

    def set_output(channel, on):
        seen.append(gui._io_lock(sg)._is_owned())
        real(channel, on)
    sg.set_output = set_output
    app._on_app_close()
    # the driver's own per-write lock only: not held from outside
    lock = gui._io_lock(sg)
    assert not lock._is_owned()
    assert seen == [False, False], seen


# --------------------------------------------------------------------------
# Adversarial review (#521): the alarm paths, a Signal Gen command in
# flight, Restart and Update during a sweep
# --------------------------------------------------------------------------

def test_a_dead_link_fails_the_level_and_the_zero_and_raises_the_alarm():
    """The likeliest real alarm: the level write fails, then the zero
    does too. It ends in an error event that says NOT zeroed, and a box."""
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=True)
        app = _App(tmp, sg=sg)
        sg.fail = {'set_basic_wave', 'set_offset', 'set_output'}
        _start(app, levels='2')
        _finish(app)
        assert sg.writes == [], sg.writes
        assert [c for c in sg.calls] == ['set_basic_wave', 'set_offset',
                                         'set_output'], sg.calls
        text = app.cam_seq_status.text
        assert text.startswith("Capture failed:"), text
        assert "SG CH1 NOT zeroed" in text, text
        assert mb.titles('showerror') == [gui.CAM_STEP_NOT_ZEROED], mb.calls


def test_an_output_that_still_reads_on_or_cannot_be_read_is_not_zeroed():
    for setup, says in (
            (lambda sg: setattr(sg, 'stuck_on', True), "still reads ON"),
            (lambda sg: setattr(sg, 'read_error', IOError('VI_ERROR_TMO')),
             "OFF not read back")):
        mb = T._MB({CAM_Q: True})
        with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
            sg = _SG(state=False)
            app = _App(tmp, sg=sg)
            sg.on_write = (lambda call, ch, args, sg=sg, setup=setup:
                           setup(sg) if call == 'set_basic_wave' else None)
            _start(app, levels='2')
            _finish(app)
            assert _calls(sg)[-2:] == ZERO_1, sg.writes
            text = app.cam_seq_status.text
            assert "NOT zeroed" in text and says in text, text
            assert mb.titles('showerror') == [gui.CAM_STEP_NOT_ZEROED]


def test_only_an_exact_off_state_word_is_off():
    """PR #538 reads any OUTP? reply that is not ON as state False and
    reports the state word as 'token'. The box and the zero's read-back
    take OFF only from a token of exactly OFF; without a token (main),
    state False is OFF as before."""
    R = gui.cam_step_reads_off
    assert R({'state': False}) is True                      # main
    assert R({'state': False, 'token': 'OFF'}) is True
    assert R({'state': False, 'token': ''}) is False
    assert R({'state': False, 'token': 'C1:OUTP'}) is False
    assert R({'state': True, 'token': 'ON'}) is False
    assert R(None) is False
    # the box: an odd state word is not quoted as OFF
    mb = T._MB({CAM_Q: False})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=False)
        sg.token = 'C1:OUTP'
        app = _App(tmp, sg=sg)
        _start(app, levels='0 2')
        msg = mb.message(CAM_Q)
        assert "OFF (read now)" not in msg, msg
        assert "neither ON nor OFF" in msg and "Treat it as ON" in msg, msg
        assert "state word was 'C1:OUTP'" in msg, msg
        assert "report NOT zeroed too" in msg, msg
    # the zero: an odd state word after the OFF write raises the alarm
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=True)
        app = _App(tmp, sg=sg)
        sg.on_write = (lambda call, ch, args, sg=sg:
                       setattr(sg, 'token', '') if call == 'set_output'
                       else None)
        _start(app, levels='2')
        _finish(app)
        text = app.cam_seq_status.text
        assert "NOT zeroed" in text and "neither ON nor OFF" in text, text
        assert mb.titles('showerror') == [gui.CAM_STEP_NOT_ZEROED]
        assert app.buttons == [(1, True)], app.buttons
    # ...and a clean OFF token is believed
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=True)
        app = _App(tmp, sg=sg)
        sg.on_write = (lambda call, ch, args, sg=sg:
                       setattr(sg, 'token', 'OFF') if call == 'set_output'
                       else None)
        _start(app, levels='2')
        _finish(app)
        assert "set to 0 V, output OFF" in app.cam_seq_status.text
        assert mb.titles('showerror') == []


def test_a_stale_off_reply_is_not_taken_as_the_zeros_read_back():
    """A late reply to an earlier timed-out OUTP? passes the echo check.
    With the output stuck ON after a dropped OFF write, a single read would
    take that stale OFF; the second read gets the real ON."""
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=False)
        app = _App(tmp, sg=sg)

        def wedge(call, ch, args):
            if call == 'set_basic_wave':
                sg.stuck_on = True          # the OFF write will do nothing
                sg.stale[:] = [False]       # and a stale OFF is queued
        sg.on_write = wedge
        _start(app, levels='2')
        _finish(app)
        text = app.cam_seq_status.text
        assert "NOT zeroed" in text and "still reads ON" in text, text
        assert mb.titles('showerror') == [gui.CAM_STEP_NOT_ZEROED]
        assert app.buttons == [(1, True)], app.buttons


def test_the_panel_waits_for_a_signal_gen_command_and_never_blocks_the_alarm():
    # a Signal Gen command in flight sets the panel itself when it lands
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp)
        _start(app, levels='1')
        app.cam_seq_thread.join(10)
        app._bg_busy.add('sg-io')
        _finish(app)
        assert app.buttons == [], app.buttons
        assert "set to 0 V, output OFF" in app.cam_seq_status.text
    # ...but a zero NOT confirmed shows ON whatever is in flight: a Fire,
    # the other channel's command or a failing one never sets this panel
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=True)
        app = _App(tmp, sg=sg)
        app.sg_channel_widgets[1]['output'].set(False)
        sg.fail = {'set_output'}
        _start(app, levels='1')
        app.cam_seq_thread.join(10)
        app._bg_busy.add('sg-io')
        _finish(app)
        assert app.buttons == [(1, True)], app.buttons
        assert app.sg_channel_widgets[1]['output'].get() is True
    # a panel that raises still lets the NOT ZEROED alarm show
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=True)
        app = _App(tmp, sg=sg)

        def boom(ch, on):
            raise RuntimeError("widget destroyed")
        app._sg_set_output_button = boom
        sg.fail = {'set_offset', 'set_output'}
        _start(app, levels='1')
        _finish(app)
        assert "NOT zeroed" in app.cam_seq_status.text
        assert mb.titles('showerror') == [gui.CAM_STEP_NOT_ZEROED]


def test_an_sg_disconnected_mid_sweep_raises_the_alarm():
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp)
        _start(app, levels='1 2', dwell='30')
        assert T._wait_for(lambda: app.sg.writes), "sweep never wrote"
        first = app.sg
        app.sg = None                       # Reconnect drops the handle
        app.cam_toggle_sequence()
        _finish(app)
        assert _calls(first) == [('set_basic_wave', 1, ({'OFST': 1.0},))]
        assert "the generator is disconnected" in app.cam_seq_status.text
        assert mb.titles('showerror') == [gui.CAM_STEP_NOT_ZEROED]
        assert app.buttons == [(1, True)], app.buttons


def test_a_live_claim_after_the_last_level_is_left_to_the_run():
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp)

        def claim(call, ch, args):
            if call == 'set_basic_wave' and args[0] == {'OFST': 2.0}:
                app._sldea_live_ch = 1      # lands after the last check
        app.sg.on_write = claim
        _start(app, levels='1 2')
        _finish(app)
        assert [c[0] for c in _calls(app.sg)] == ['set_basic_wave'] * 2
        assert "left to the LIVE SLDEA run" in app.cam_seq_status.text
        assert mb.titles('showerror') == []
        # the zero never touched the output: the panel is left alone
        assert app.buttons == [], app.buttons


def test_a_failed_bswv_read_gives_a_lower_bound():
    mb = T._MB({CAM_Q: False})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp, sg=_SG(state=True, bswv=IOError('VI_ERROR_TMO')))
        _start(app, levels='0 4')
        msg = mb.message(CAM_Q)
        assert "CH1 output is ON (read now)" in msg, msg
        assert "at least 4 kV" in msg and "waveform could not be read" in msg


def test_a_bswv_reply_that_is_not_its_own_makes_the_state_unknown():
    """No drain: a BSWV? that answers for another query means a late reply
    was queued ahead, so the OUTP? before it was one reply behind too. The
    box must not quote it as read now."""
    mb = T._MB({CAM_Q: False})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        bad = ValueError("C1:BSWV? got a reply that is not its own: "
                         "'C1:OUTP OFF,LOAD,HZ,PLRT,NOR'")
        app = _App(tmp, sg=_SG(state=False, bswv=bad))
        _start(app, levels='0 4')
        msg = mb.message(CAM_Q)
        assert "(read now)" not in msg, msg
        assert "replies are out of step" in msg, msg
        assert "C1:OUTP" not in msg, msg       # no ON/OFF quoted beside it
        assert "Treat it as ON" in msg, msg
        assert "report NOT zeroed" in msg, msg
    # an OUTP? that answers for another query: the same. Its own reply
    # stays queued for the zero's first read-back, so the end may report
    # NOT zeroed if the channel was ON then (a false alarm, safe side)
    mb = T._MB({CAM_Q: False})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        sg = _SG(state=False)
        sg.read_error = ValueError("C1:OUTP? got a reply that is not its "
                                   "own: 'C2:OUTP ON,LOAD,HZ,PLRT,NOR'")
        app = _App(tmp, sg=sg)
        _start(app, levels='0 4')
        msg = mb.message(CAM_Q)
        assert "replies are out of step" in msg, msg
        assert "OUTP ON" not in msg and "Treat it as ON" in msg, msg
        assert "may report NOT zeroed too if CH1 was ON" in msg, msg


def test_a_signal_gen_command_in_flight_holds_the_sweep_off():
    """Before the read, and again after Yes: an Output ON still being sent
    would land after the read the box quotes."""
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp)
        app._bg_busy.add('sg-io')
        _start(app)
        assert mb.titles() == ['Stepped capture'], mb.calls
        assert 'still being sent' in mb.message('Stepped capture')
        assert app.sg.reads == [] and app.cam_seq_thread is None
    mb = T._MB({CAM_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
        app = _App(tmp)
        real = mb.askyesno

        def ask(title, message, **kw):
            app._bg_busy.add('sg-io')       # an Output click under the box
            return real(title, message, **kw)
        mb.askyesno = ask
        _start(app)
        assert mb.titles() == [CAM_Q, 'Stepped capture'], mb.calls
        assert app.cam_seq_thread is None and app.sg.writes == []
        assert app.events == []


def test_restart_and_update_are_refused_while_a_sweep_lives():
    for action in ('restart', 'update'):
        mb = T._MB()
        with _tempfile.TemporaryDirectory() as tmp, T._patched(mb):
            app = _App(tmp)
            T._busy(app, 'sweep', ch=1, running=False, alive=True)
            assert gui.cam_sweep_blocks(app, action) is True
            [title] = mb.titles('showwarning')
            assert 'stepped capture running' in title, title
            assert 'SG CH1' in mb.message(title)
            # a timed capture, or a sweep worker that has ended, does not
            T._busy(app, 'timed', running=True, alive=True)
            assert gui.cam_sweep_blocks(app, action) is False
            T._busy(app, 'sweep', ch=1, running=False, alive=False)
            assert gui.cam_sweep_blocks(app, action) is False


def test_restart_and_update_ask_the_stepped_capture():
    """Pinned on the source, as the restart guard suite's stub app has no
    Webcam tab: each entry point asks cam_sweep_blocks in a top-level
    `if ...: return` before it does anything else past the SG sweep's."""
    import ast
    import inspect
    import textwrap
    for fn in (G._restart_app, G.open_update_software):
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        body = tree.body[0].body
        names = []
        for stmt in body:
            if (isinstance(stmt, ast.If) and isinstance(stmt.test, ast.Call)
                    and isinstance(stmt.body[-1], ast.Return)):
                f = stmt.test.func
                names.append(f.attr if isinstance(f, ast.Attribute)
                             else getattr(f, 'id', None))
        assert 'cam_sweep_blocks' in names, (fn.__name__, names)
        assert (names.index('cam_sweep_blocks')
                == names.index('_sg_sweep_blocks') + 1), (fn.__name__, names)


def _run():
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith('test_') and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"ok  {name}")
        except Exception:
            failed += 1
            print(f"===== FAIL {name} =====")
            _traceback.print_exc()
    if failed:
        print(f"===== end {failed} of {len(tests)} tests failed =====")
        _sys.exit(1)
    print(f"{len(tests)} tests passed")


if __name__ == '__main__':
    _run()
