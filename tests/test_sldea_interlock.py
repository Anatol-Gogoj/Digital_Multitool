#!/usr/bin/env python3
"""Headless tests for the SLDEA Run start gate: what else may be driving
the signal generator or holding the camera when ▶ Run is pressed (no
hardware, no Tk).

The gap (adversarial review 2026-09-23, on 78315cc): ▶ Run never looked at
the Webcam tab. A stepped sweep started BEFORE a run kept writing the
signal generator, and on the run's own channel it overwrote the Trek
drive. The run loop re-sends its offset only when the commanded kV
changes, so one foreign write could hold the wrong voltage for a whole
landing. What is pinned here:

* Run refuses beside a stepped sweep on its own SG channel, a timed
  capture, a capture that is still stopping, a camera adjustment, and (LIVE
  only) a Signal Gen tab command in flight. It ASKS (Enter = No) beside a
  sweep on the other channel. The Signal Gen tab's own stepped sweep (#65)
  refuses a LIVE or DRY run on its channel, running or still stopping,
  and leaves the other channel free. The other order: a DRY run names
  its channel in _sldea_dry_ch until _sldea_finished, which is what the
  sweep's start refuses (tests/test_sg_sweep.py).
* The check comes before any HV question and before the camera is
  touched, and again at the commit point. The commit check never asks, so
  nothing can yield to Tk between it and the channel claim.
* The Webcam tab runs one capture worker at a time, so the gate always
  sees a worker that is still finishing a step.
* The sweep worker checks channel ownership before EVERY write, and the
  LIVE claim lasts from the commit point until after the Trek is zeroed
  (■ Abort included), so a sweep aimed at the run's channel never lands a
  write in between. The timed capture's burst trigger follows the same
  rule.
* What the pre-flight saw (a camera frame; a deliberate start on a flat
  one) reaches the worker through sldea_run with nothing stale, and end
  to end decides whether a flat or missing baseline frame ends the run
  (owner decisions 12 to 14, 2026-10-03).

Everything below drives the REAL methods -- sldea_run, the gate, the
Webcam starters, both capture workers, sldea_abort, _sldea_finished and,
where it matters, the real _sldea_worker -- on a stub app, against a fake
signal generator that records which thread wrote what.

Run: .venv/bin/python tests/test_sldea_interlock.py
"""
import contextlib as _contextlib
import os as _os
import queue as _queue
import sys as _sys
import tempfile as _tempfile
import threading as _threading
import time as _time
import types as _types
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(
    _os.path.abspath(__file__))))

import gui  # noqa: E402

G = gui.InstrumentControlGUI
# the questions a LIVE run asks with no scope connected (the stub has none)
LIVE_OK = {'No current monitoring': True, 'Energize HV?': True}
SWEEP_Q = 'Stepped sweep still running'
# the Webcam stepped capture's own question before it starts (#521)
CAM_Q = gui.CAM_STEP_Q
BUSY = 'SLDEA — run blocked'
# unrelated background work that must never hold a run off
OTHER_JOBS = {'connect', 'scope-io', 'psu-io', 'lcr-io', 'dmm-io',
              'lcr-corr'}


def _var(value):
    return _types.SimpleNamespace(get=lambda: value)


class _Widget:
    def config(self, **_kw):
        pass

    def insert(self, *_a):
        pass

    see = delete = insert


class _Root:
    """Tk root stand-in: after() queues its callbacks, and run_pending()
    plays them the way the mainloop would once it gets round to it."""

    def __init__(self):
        self.pending = []
        self._lock = _threading.Lock()

    def after(self, _ms, fn=None, *args):
        if fn is not None:
            with self._lock:
                self.pending.append((fn, args))
        return 'after#'

    def run_pending(self):
        while True:
            with self._lock:
                if not self.pending:
                    return
                fn, args = self.pending.pop(0)
            fn(*args)


class _FakeSG:
    """BK4055B stand-in. Records every write as (thread name, call,
    channel, args), then calls `on_call(call, channel, args)` if set.
    With `hold` set, set_basic_wave first waits on it -- a write stuck
    behind the instrument lock -- and sets `held` while it waits."""

    def __init__(self):
        self.writes = []
        self.on_call = None
        self.hold = None
        self.held = _threading.Event()
        self._lock = _threading.Lock()

    def _rec(self, call, channel, *args):
        with self._lock:
            self.writes.append((_threading.current_thread().name, call,
                                channel, args))
        if self.on_call is not None:
            self.on_call(call, channel, args)

    def set_basic_wave(self, channel, **params):
        if self.hold is not None:
            self.held.set()
            if not self.hold.wait(10):
                raise TimeoutError("held write never released")
        self._rec('set_basic_wave', channel, params)

    def set_offset(self, channel, offset_v):
        self._rec('set_offset', channel, offset_v)

    def set_output(self, channel, on):
        self._rec('set_output', channel, on)

    def set_load_polarity(self, channel, load=None, polarity=None):
        self._rec('set_load_polarity', channel, load, polarity)

    def burst_trigger(self, channel):
        self._rec('burst_trigger', channel)

    def get_output_dict(self, channel, check_echo=False):
        # A read, not recorded: the OUTP? the Webcam stepped capture's box
        # and zero read-back make (#521), answering the last set_output
        ons = [w[3][0] for w in self.writes
               if w[1] == 'set_output' and w[2] == channel]
        return {'state': bool(ons and ons[-1]), 'load': 'HZ',
                'polarity': 'NOR'}


class _MB:
    """tkinter.messagebox stand-in: records (kind, title, message, kw) and
    answers questions by title. A question it has no answer for fails the
    test -- an unexpected dialog is a finding, not something to guess."""

    def __init__(self, answers=None):
        self.answers = dict(answers or {})
        self.calls = []

    def askyesno(self, title, message, **kw):
        self.calls.append(('askyesno', title, message, kw))
        if title not in self.answers:
            raise AssertionError(f"unexpected question: {title!r}")
        return self.answers[title]

    def _note(self, kind):
        def show(title, message, **kw):
            self.calls.append((kind, title, message, kw))
        return show

    def __getattr__(self, name):
        if name.startswith('show'):
            return self._note(name)
        raise AttributeError(name)

    def titles(self, kind=None):
        return [c[1] for c in self.calls if kind in (None, c[0])]

    def message(self, title):
        [msg] = [c[2] for c in self.calls if c[1] == title]
        return msg


class _App:
    """Just enough app for sldea_run and the Webcam capture paths: the real
    methods under test, stubs for Tk, the camera and the pre-flight."""
    SLDEA_POLL_S = G.SLDEA_POLL_S
    sldea_run = G.sldea_run
    sldea_abort = G.sldea_abort
    _sldea_finished = G._sldea_finished
    _sldea_start_conflicts = G._sldea_start_conflicts
    _sldea_start_gate = G._sldea_start_gate
    _sldea_cam_value = G._sldea_cam_value
    _sldea_capture = G._sldea_capture
    cam_toggle_sequence = G.cam_toggle_sequence
    _cam_worker_alive = G._cam_worker_alive
    _cam_start_sequence = G._cam_start_sequence
    _cam_start_timed = G._cam_start_timed
    _cam_seq_worker = G._cam_seq_worker
    _cam_timed_worker = G._cam_timed_worker
    _sg_sweep_locked = G._sg_sweep_locked   # #65: no SG sweep unless set
    sg_stop_sweep = G.sg_stop_sweep
    # claude/sldea-video-capture (unmerged 2026-09-23) calls these from the
    # paths driven here. Bound when present, so this suite survives that
    # merge as it stands; on main they do not exist and nothing calls them.
    if hasattr(G, '_sldea_video_preflight'):
        _sldea_video_preflight = G._sldea_video_preflight
    if hasattr(G, '_cam_owned_by_sldea'):
        _cam_owned_by_sldea = G._cam_owned_by_sldea
    if hasattr(G, '_sldea_video_wanted'):
        _sldea_video_wanted = G._sldea_video_wanted

    def __init__(self, tmp, dry=True, sgch=1, real_worker=False):
        self.real_worker = real_worker
        self.worker_done = _threading.Event()
        self.worker_args = self.worker_kw = self.worker_error = None
        self.lines, self.events = [], []
        self.on_preflight = self.on_cam_stop = None
        self.preflight_seen = None       # the stub leaves nothing by default
        self.root = _Root()
        self.sg, self.scope, self.cam = _FakeSG(), None, None
        # SLDEA tab
        self._sldea_running = False
        self._sldea_stop = False
        self._sldea_prelog = self._sldea_runlog = None
        self._sldea_loglock = _threading.Lock()
        self.sldea_log = _Widget()
        self.sldea_dryrun = _var(dry)
        self.sldea_vars = {k: _var(v) for k, v in {
            'sgch': str(sgch), 'vch': '2', 'ich': '3', 'diam_mm': '16',
            'electrode': 'CNT', 'conc_ml': '', 'wd_ua': '100', 'wd_s': '3',
            'tel_hz': '2'}.items()}
        for name in ('sldea_autoproc', 'sldea_trek_inv', 'sldea_wd_on',
                     'sldea_tel_on'):
            setattr(self, name, _var(False))
        self.sldea_outdir, self.sldea_runname = _var(tmp), _var('RUN')
        self.sldea_run_btn = self.sldea_abort_btn = _Widget()
        # what the video branch's hooks read (see the class body)
        self.sldea_vid_on = self.sldea_vid_detect = _var(False)
        self._sldea_video_jobs, self._sldea_recorder = [], None
        # Webcam tab
        self._bg_busy = set()
        self.cam_seq_running = False
        self.cam_seq_thread = None
        self.cam_seq_queue = _queue.Queue()
        self._cam_seq_kind = self._cam_seq_ch = None
        self.cam_index_var = _var('0')
        self.cam_sg_ch = _var('1')
        self.cam_sg_param = _var('DC offset (V)')
        self.cam_step_levels = _var('2.5')
        self.cam_step_start = _var('0')
        self.cam_step_stop = _var('1')
        self.cam_step_step = _var('1')
        self.cam_step_dwell = _var('0')
        self.cam_seq_focus = self.cam_tm_focus = _var(False)
        self.cam_dir_var, self.cam_prefix_var = _var(tmp), _var('cap')
        self.cam_tm_trigger = _var('on Start click')
        self.cam_tm_delays = _var('0')
        self.cam_tm_start = _var('0')
        self.cam_tm_interval = _var('1')
        self.cam_tm_count = _var('1')
        self.cam_seq_btn = self.cam_seq_status = _Widget()
        self.cam_tm_btn = self.cam_tm_status = _Widget()

    # --- SLDEA side -----------------------------------------------------
    def _sldea_log(self, msg):
        self.lines.append(str(msg))
        G._sldea_log(self, msg)          # the real prelog -> run.log path

    def _sldea_set_status(self, *a, **k):
        pass

    def _sldea_build_profile(self):
        return _short_profile(), None

    def _sldea_conc_applicable(self, electrode=None):
        return False

    def _sldea_preflight(self, cam_exp, cam_gain):
        self.events.append('preflight')
        if self.on_preflight is not None:
            self.on_preflight()          # "meanwhile, on the Webcam tab..."
        if self.preflight_seen is not None:
            # what the real pre-flight leaves for the start path
            self._sldea_preflight_seen = dict(self.preflight_seen)
        return True

    def _sldea_worker(self, *args, **kw):
        self.worker_args, self.worker_kw = args, kw
        try:
            if self.real_worker:
                G._sldea_worker(self, *args, **kw)
        except BaseException as e:           # a thread's traceback is lost
            self.worker_error = e
        finally:
            self.worker_done.set()

    def _sldea_animate_cursor(self):
        pass

    # --- Webcam side ----------------------------------------------------
    def cam_stop_preview(self):
        self.events.append('cam_stop_preview')
        if self.on_cam_stop is not None:
            self.on_cam_stop()

    def _drain_cam_queue(self):
        pass

    def _cam_save_frame(self, *a, **k):
        return None


def _short_profile(**kw):
    from sldea_profile import SldeaProfile
    opts = dict(start_kv=0.0, end_kv=1.0, step_kv=1.0, ramp_s=0.4,
                landing_s=1.2, settle_s=0.2, snap_lead_s=0.2)
    opts.update(kw)
    return SldeaProfile(**opts)


@_contextlib.contextmanager
def _patched(mb):
    """Swap in the messagebox stub, a camera that yields no frames, and the
    Linux gate opened so the LIVE path runs on any OS."""
    saved = (gui.messagebox, gui.INSTRUMENTS_SUPPORTED,
             gui.webcam.resolve_camera, gui.webcam.oneshot_rgb)
    gui.messagebox = mb
    gui.INSTRUMENTS_SUPPORTED = True
    gui.webcam.resolve_camera = lambda idx: {'kind': 'cv2',
                                             'index': int(idx)}
    gui.webcam.oneshot_rgb = lambda spec, count=2: None
    try:
        yield mb
    finally:
        (gui.messagebox, gui.INSTRUMENTS_SUPPORTED,
         gui.webcam.resolve_camera, gui.webcam.oneshot_rgb) = saved


def _busy(app, kind='sweep', ch=1, running=True, alive=True):
    """Leave the app as a Webcam-tab capture does: flag, thread, and what
    the starter recorded. A fresh token each call = a fresh job."""
    app.cam_seq_running = running
    app.cam_seq_thread = _types.SimpleNamespace(is_alive=lambda: alive)
    app._cam_seq_kind = kind
    app._cam_seq_ch = ch if kind == 'sweep' else None
    app._cam_seq_gen = object()


def _drain(q):
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except _queue.Empty:
            return out


def _assert_refused(app, mb, at_top=True):
    """Nothing the run does happened: no claim, no worker, and the run.log
    buffer disarmed. Refused at the top, it also asked no HV question and
    never touched the camera."""
    assert not app._sldea_running
    assert getattr(app, '_sldea_live_ch', None) is None
    assert not app.worker_done.is_set()
    assert app._sldea_prelog is None
    assert mb.titles('showerror') == [BUSY], mb.calls
    if at_top:
        assert mb.titles('askyesno') == [], mb.calls
        assert app.events == [], app.events


def _assert_clean_run(app):
    assert app.worker_error is None, repr(app.worker_error)
    assert not any(l.startswith('ERROR') for l in app.lines), app.lines


def _wait_for(pred, timeout=5.0):
    end = _time.monotonic() + timeout
    while _time.monotonic() < end:
        if pred():
            return True
        _time.sleep(0.01)
    return pred()


def _sweep(app, ch=1, key='OFST', values=(2.0, 3.0, 4.0)):
    """Run the real sweep worker to completion, as its thread would."""
    app.cam_seq_running = True
    app._cam_seq_gen = object()
    app._cam_seq_worker(ch, key, list(values), 0.0, None, '.', 'cap',
                        {'kind': 'cv2', 'index': 0})
    return _drain(app.cam_seq_queue)


# --------------------------------------------------------------------------
# Run refuses (or asks) while something else is running
# --------------------------------------------------------------------------

def test_live_run_refuses_beside_a_sweep_on_its_own_channel():
    mb = _MB()                            # any question at all fails
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        _busy(app, 'sweep', ch=1)
        app.sldea_run()
        _assert_refused(app, mb)
        msg = mb.message(BUSY)
        assert 'SG CH1' in msg and 'whole landing' in msg, msg
        assert 'Webcam tab → Stop sweep' in msg, msg
        assert any(l.startswith('run refused') and 'SG CH1' in l
                   for l in app.lines), app.lines


def test_record_video_turns_the_other_channel_question_into_a_refusal():
    """With Record video ticked the camera is the recording's for the whole
    run, so an other-channel sweep photographing every level is refused
    (2026-10-05), LIVE and DRY, at the first gate and with no question.
    Unticked, the same sweep is asked about exactly as before."""
    for dry in (False, True):
        mb = _MB()
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp, dry=dry, sgch=1)
            app.sldea_vid_on = _var(True)
            _busy(app, 'sweep', ch=2)
            app.sldea_run()
            assert mb.titles() == [BUSY], (dry, mb.calls)
            msg = mb.message(BUSY)
            assert 'record video' in msg and 'Record video' in msg, msg
            assert 'SG CH2' in msg, msg
            assert not app._sldea_running and not app.worker_done.is_set()
            assert app.events == [], app.events
            assert any('run refused' in l and 'video' in l
                       for l in app.lines), app.lines
        mb = _MB({SWEEP_Q: False})
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp, dry=dry, sgch=1)
            _busy(app, 'sweep', ch=2)
            app.sldea_run()
            assert mb.titles() == [SWEEP_Q], (dry, mb.calls)


def test_a_previous_runs_recorder_still_closing_holds_off_the_next_run():
    """The recorder keeps reading the camera until its stop() returns,
    which can outlast the run. The Webcam tab already counts it as holding
    the camera; a new ▶ Run does too (2026-10-05), LIVE and DRY, and a
    recorder that has finished is not in the way."""
    for dry in (False, True):
        mb = _MB()
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp, dry=dry, sgch=1)
            app._sldea_recorder = _types.SimpleNamespace(
                reader_alive=lambda: True)
            app.sldea_run()
            assert mb.titles() == [BUSY], (dry, mb.calls)
            assert 'video recorder is still closing' in mb.message(BUSY)
            assert not app._sldea_running and app.events == []
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1, real_worker=True)
        app._sldea_recorder = _types.SimpleNamespace(
            reader_alive=lambda: False)
        app.sldea_run()
        assert app.worker_done.wait(30), app.lines
        assert BUSY not in mb.titles(), mb.calls


def test_live_run_asks_about_a_sweep_on_the_other_channel_enter_is_no():
    mb = _MB({SWEEP_Q: False})
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        _busy(app, 'sweep', ch=2)
        app.sldea_run()
        [(kind, title, msg, kw)] = mb.calls
        assert (kind, title) == ('askyesno', SWEEP_Q)
        assert kw.get('default') == 'no', kw
        assert 'SG CH2' in msg and '(CH1)' in msg and 'NO FRAME' in msg, msg
        assert not app._sldea_running and not app.worker_done.is_set()
        assert app._sldea_prelog is None and app.events == []
        assert any('run cancelled' in l for l in app.lines), app.lines


def test_an_allowed_sweep_is_asked_about_once_and_lands_in_run_log():
    """Yes means yes for THAT sweep: the commit-point re-check lets it
    through, and the choice is recorded where the run's data lives."""
    mb = _MB({SWEEP_Q: True})
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1, real_worker=True)
        _busy(app, 'sweep', ch=2)
        app.sldea_run()
        assert app.worker_done.wait(30), app.lines
        _assert_clean_run(app)
        assert any(l.startswith('run complete') for l in app.lines), \
            app.lines
        assert mb.titles() == [SWEEP_Q], mb.calls
        with open(_os.path.join(tmp, 'RUN', 'run.log'),
                  encoding='utf-8') as f:
            log = f.read()
        assert 'run-anyway beside a stepped sweep on SG CH2' in log, log


def test_a_timed_capture_refuses_live_and_dry():
    for dry in (False, True):
        mb = _MB()
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp, dry=dry, sgch=1)
            _busy(app, 'timed')
            app.sldea_run()
            _assert_refused(app, mb)
            msg = mb.message(BUSY)
            assert 'timed capture' in msg and 'Webcam tab → Stop.' in msg


def test_a_capture_of_unknown_kind_is_refused_not_ignored():
    # a starter that forgot to record its kind must fail safe, not open
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        _busy(app, None)
        app.sldea_run()
        _assert_refused(app, mb)
        assert 'A capture is running' in mb.message(BUSY)


def test_a_capture_still_stopping_refuses_it_is_judged_by_its_thread():
    """Stop clears the flag at once; the worker still finishes the step it
    was on (a camera grab, or an SG write already under way)."""
    for dry in (False, True):
        for kind, ch in (('sweep', 1), ('sweep', 2), ('timed', None)):
            mb = _MB()
            with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
                app = _App(tmp, dry=dry, sgch=1)
                _busy(app, kind, ch=ch, running=False, alive=True)
                app.sldea_run()
                _assert_refused(app, mb)
                assert 'still stopping' in mb.message(BUSY)


def test_a_finished_worker_is_not_in_the_way():
    # its 'done' can sit undrained for up to 50 ms with the flag still set
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1)
        _busy(app, 'sweep', ch=1, running=True, alive=False)
        app.sldea_run()
        assert app.worker_done.wait(5) and mb.calls == [], mb.calls


def test_a_camera_adjustment_in_flight_refuses():
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1)
        app._bg_busy.add('camera-ctrl')
        app.sldea_run()
        _assert_refused(app, mb)
        assert 'Apply & Lock' in mb.message(BUSY)


def test_a_refusal_beats_the_question_about_an_other_channel_sweep():
    """Nothing to ask about when the run cannot start anyway: a camera
    adjustment beside an other-channel sweep is refused outright."""
    mb = _MB({SWEEP_Q: True})             # a Yes, were it asked
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        _busy(app, 'sweep', ch=2)
        app._bg_busy.add('camera-ctrl')
        app.sldea_run()
        _assert_refused(app, mb)
        assert 'Apply & Lock' in mb.message(BUSY)


def test_every_reason_is_listed_in_one_dialog():
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        _busy(app, 'sweep', ch=1)
        app._bg_busy.update({'camera-ctrl', 'sg-io'})
        app.sldea_run()
        _assert_refused(app, mb)
        msg = mb.message(BUSY)
        for part in ('SG CH1', 'Apply & Lock', 'Signal Gen tab'):
            assert part in msg, (part, msg)
        [line] = [l for l in app.lines if l.startswith('run refused')]
        for part in ('SG CH1', 'camera adjustment', 'Signal Gen tab'):
            assert part in line, (part, line)


def test_dry_runs_follow_the_same_channel_rule_in_their_own_words():
    """A DRY run writes no SG channel, but a sweep on the channel it is set
    to drive the Trek with can still energize the Trek -- and a stopped
    sweep leaves its last level behind, which the message says."""
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=2)
        _busy(app, 'sweep', ch=2)
        app.sldea_run()
        _assert_refused(app, mb)
        msg = mb.message(BUSY)
        assert 'would not be dry' in msg, msg
        assert 'last level' in msg and 'CH2 to 0 V' in msg, msg
    mb = _MB({SWEEP_Q: False})
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=2)
        _busy(app, 'sweep', ch=1)
        app.sldea_run()
        msg = mb.message(SWEEP_Q)
        assert 'This DRY run writes no SG channel' in msg, msg
        assert not app._sldea_running


def test_a_signal_gen_command_in_flight_holds_off_a_live_run_only():
    """An Apply that landed after the run had set up its channel could swap
    the waveform under it, and the run re-sends only its offset. A DRY run
    writes no SG channel, so it is not held off."""
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        app._bg_busy.add('sg-io')
        app.sldea_run()
        _assert_refused(app, mb)
        assert 'Signal Gen tab' in mb.message(BUSY)
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1)
        app._bg_busy.add('sg-io')
        app.sldea_run()
        assert app.worker_done.wait(5) and mb.calls == [], mb.calls


SG_SWEEP = "Signal Gen tab's stepped sweep"


def test_the_signal_gen_sweep_on_the_runs_channel_refuses_live_and_dry():
    """The Signal Gen tab's sweep (#65) energizes its channel, so a run on
    that channel is refused, DRY included, with the sweep named and Stop
    Sweep as the way out; while it is still stopping (Stop pressed, its
    last event not yet drained) the reason says so."""
    for sweeping, says in ((True, 'Press Stop Sweep on the Signal Gen tab'),
                           (False, 'is still stopping')):
        for dry in (False, True):
            app = _App('.', dry=dry, sgch=1)
            app._sg_sweep_ch, app.sg_sweeping = 1, sweeping
            reasons, ask, job = app._sldea_start_conflicts(1, dry)
            assert ask is None and job is None, (ask, job)
            [(short, full)] = reasons
            assert 'SG CH1' in short and "Signal Gen tab's sweep" in short, \
                short
            assert SG_SWEEP in full and says in full, full
            if sweeping:
                assert ('would not be dry' in full) == dry, full
            # end to end through ▶ Run: refused at the top, no question
            mb = _MB()
            with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
                app = _App(tmp, dry=dry, sgch=1)
                app._sg_sweep_ch, app.sg_sweeping = 1, sweeping
                app.sldea_run()
                _assert_refused(app, mb)
                assert SG_SWEEP in mb.message(BUSY), mb.message(BUSY)
                assert any(l.startswith('run refused')
                           and "Signal Gen tab's sweep" in l
                           for l in app.lines), app.lines
            assert app._sg_sweep_ch == 1 and app.sg_sweeping is sweeping


def test_the_signal_gen_sweep_on_the_other_channel_lets_a_run_start():
    for sweeping in (True, False):
        for dry in (False, True):
            app = _App('.', dry=dry, sgch=2)
            app._sg_sweep_ch, app.sg_sweeping = 1, sweeping
            assert app._sldea_start_conflicts(2, dry) == ([], None, None)
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=2)
        app._sg_sweep_ch, app.sg_sweeping = 1, True
        app.sldea_run()
        assert app.worker_done.wait(5) and mb.calls == [], mb.calls
        assert app._sldea_running and app.worker_args[3] == 2


def test_a_dry_run_claims_its_channel_for_the_sg_sweep_until_it_finishes():
    """The other order (owner 2026-10-27): the Signal Gen tab's sweep is
    refused on the channel a DRY run is set to, and reads that channel
    from _sldea_dry_ch. sldea_run sets it beside _sldea_live_ch -- the
    DRY run's channel, and None for LIVE -- and _sldea_finished clears
    it, on the real worker's own path too."""
    for dry in (True, False):
        mb = _MB(LIVE_OK)
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp, dry=dry, sgch=2)
            app._sldea_dry_ch = 1            # stale: must not survive
            app.sldea_run()
            assert app.worker_done.wait(5), app.lines
            assert app._sldea_running
            assert app._sldea_dry_ch == (2 if dry else None), dry
            assert app._sldea_live_ch == (None if dry else 2), dry
            app._sldea_finished()
            assert app._sldea_dry_ch is None and app._sldea_live_ch is None
    mb = _MB()
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=True, sgch=1, real_worker=True)
        app.sldea_run()
        assert app._sldea_dry_ch == 1
        assert app.worker_done.wait(30), app.lines
        _assert_clean_run(app)
        assert app._sldea_dry_ch == 1, "released before the Tk side ran"
        app.root.run_pending()               # the worker's _sldea_finished
        assert app._sldea_dry_ch is None and not app._sldea_running


def test_nothing_running_starts_exactly_as_before():
    for dry, questions in ((True, []), (False, list(LIVE_OK))):
        mb = _MB(LIVE_OK)
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp, dry=dry, sgch=2)
            app._bg_busy.update(OTHER_JOBS)
            app.sldea_run()
            assert app.worker_done.wait(5), app.lines
            assert mb.titles() == questions, mb.calls
            assert app._sldea_running
            assert app._sldea_live_ch == (None if dry else 2)
            assert app.worker_args[3] == 2 and app.worker_args[6] is dry


def test_the_start_path_hands_what_the_preflight_saw_to_the_worker():
    """Decisions 12 to 14 (2026-10-03): the pre-flight leaves whether
    the camera gave it a frame and whether the operator started anyway
    on a flat one in _sldea_preflight_seen; the start path resets that
    before the pre-flight and passes it to the worker by keyword. A
    pre-flight that leaves nothing, or a skipped one, hands over the
    defaults, which are the behaviour before those decisions."""
    cases = [
        (None, False, dict(cam_expected=False, picture_override='')),
        ({'frame': True, 'override': ''}, False,
         dict(cam_expected=True, picture_override='')),
        ({'frame': True, 'override': 'no picture'}, False,
         dict(cam_expected=True, picture_override='no picture')),
        ({'frame': True, 'override': 'no picture'}, True,      # skipped
         dict(cam_expected=False, picture_override='')),
    ]
    for seen, skip, expect in cases:
        for dry in (True, False):
            mb = _MB(LIVE_OK)
            with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
                app = _App(tmp, dry=dry, sgch=1)
                # stale from an earlier run: must not leak into this one
                app._sldea_preflight_seen = {'frame': True,
                                             'override': 'stale'}
                app.preflight_seen = seen
                if skip:
                    app._sldea_skip_preflight = True
                app.sldea_run()
                assert app.worker_done.wait(5), app.lines
                assert app._sldea_running
                # the pre-flight's findings exactly; the video recorder's
                # keywords (#359) ride along since the 2026-10-06 merge
                got = {k: app.worker_kw.get(k) for k in expect}
                assert got == expect, (seen, skip, app.worker_kw)
                assert {'vid_on', 'vid_fps', 'vid_detect'} \
                    <= set(app.worker_kw), app.worker_kw
                # positional arguments are untouched
                assert app.worker_args[3] == 1 and app.worker_args[6] is dry


def test_what_the_preflight_saw_decides_the_real_run_end_to_end():
    """Decisions 12 to 14 through the real start path AND the real
    worker, DRY and LIVE. With the override left by the pre-flight, a
    camera that gives only flat frames does not stop the run: it runs
    to the end, setup.txt carries the override line and run.log the
    override and the check's verdict. Without it, a camera that gave
    the pre-flight a frame and gives the run none for its baseline ends
    the run through the abort path, and on LIVE the zeroing pair is the
    last thing the signal generator hears."""
    import numpy as _np
    flat = _np.full((240, 320, 3), 66, _np.uint8)
    cases = [
        ('override', {'frame': True, 'override': 'no picture'},
         lambda spec, count=2: flat, 'run complete'),
        ('no frame', {'frame': True, 'override': ''},
         lambda spec, count=2: None, 'run aborted'),
    ]
    for name, seen, grab, end in cases:
        for dry in (True, False):
            mb = _MB(LIVE_OK)
            with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
                gui.webcam.oneshot_rgb = grab        # _patched restores it
                app = _App(tmp, dry=dry, sgch=1, real_worker=True)
                app.preflight_seen = seen
                app.sldea_run()
                assert app.worker_done.wait(30), (name, dry, app.lines)
                _assert_clean_run(app)
                rundir = _os.path.join(tmp, 'RUN')
                with open(_os.path.join(rundir, 'setup.txt'),
                          encoding='utf-8') as f:
                    setup = f.read().splitlines()
                with open(_os.path.join(rundir, 'run.log'),
                          encoding='utf-8') as f:
                    log = f.read()
                app.root.run_pending()
            assert any(l.startswith(end) for l in app.lines), \
                (name, dry, app.lines)
            key = [l for l in setup if l.startswith('Pre-flight override:')]
            if name == 'override':
                assert key == ['Pre-flight override: no picture (the '
                               'operator started anyway at the camera '
                               'pre-flight; the baseline picture stop is '
                               'off for this run)'], setup
                assert 'pre-flight override: no picture' in log, log
                assert 'so the run CARRIES ON' in log, log
                assert 'STOPPING' not in log and 'run stopped' not in log
                assert mb.titles('showwarning') == [], mb.calls
            else:
                assert key == [], setup
                assert 'NO BASELINE FRAME' in log and 'STOPPING NOW' in log
                assert 'run stopped at the baseline frame.' in log, log
                assert mb.titles('showwarning') == [
                    'Run stopped: no baseline frame'], mb.calls
            if not dry:
                writes = [w[1:] for w in app.sg.writes]
                assert writes[-2:] == [('set_offset', 1, (0.0,)),
                                       ('set_output', 1, (False,))], writes
                ups = [w[2][0] for w in writes
                       if w[0] == 'set_offset' and w[2][0] > 0]
                if name == 'override':
                    assert max(ups) > 0.499, ups    # the staircase ran
                else:
                    # at most the first ramp tick before the stop
                    assert len(ups) <= 1 and all(v < 0.05 for v in ups), \
                        ups
                assert 'FAILED TO ZERO' not in log, log


def test_the_gate_judges_a_sweep_by_the_channel_it_started_on():
    """Not by the channel box, which the operator can retarget while the
    sweep runs: a CH1 sweep with the box turned to 2 is still on the run's
    channel, and a CH2 sweep with the box turned to 1 is still only asked
    about."""
    for sweep_ch, box, refused in (('1', '2', True), ('2', '1', False)):
        mb = _MB(dict(LIVE_OK, **{SWEEP_Q: False, CAM_Q: True}))
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp, dry=False, sgch=1)
            app.cam_sg_ch = _var(sweep_ch)
            app.cam_step_dwell = _var('30')      # parked mid-dwell
            app._cam_start_sequence()
            assert _wait_for(lambda: app.sg.writes), "sweep never wrote"
            mb.calls.clear()                     # its own box (#521)
            app.cam_sg_ch = _var(box)            # retargeted mid-sweep
            app.events = []
            app.sldea_run()
            if refused:
                _assert_refused(app, mb)
            else:
                assert mb.titles() == [SWEEP_Q], mb.calls
                assert not app._sldea_running
            app.cam_toggle_sequence()
            app.cam_seq_thread.join(5)


# --------------------------------------------------------------------------
# The commit-point re-check: the dialogs can take as long as the operator
# likes, so what was clear at the top may not be clear at the end
# --------------------------------------------------------------------------

def test_the_commit_recheck_refuses_a_sweep_started_during_the_dialogs():
    for dry in (False, True):
        mb = _MB(LIVE_OK)
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp, dry=dry, sgch=1)
            app.on_preflight = lambda: _busy(app, 'sweep', ch=1)
            app.sldea_run()
            assert 'preflight' in app.events     # it got that far...
            _assert_refused(app, mb, at_top=False)   # ...and no further
            assert mb.titles() == ([] if dry else list(LIVE_OK)) + [BUSY]
            assert ('would not be dry' in mb.message(BUSY)) == dry


def test_the_commit_recheck_never_asks_it_refuses_a_different_sweep():
    """A question at the commit point would hand Tk the event loop between
    the check and the claim, so a sweep other than the one allowed at the
    top is refused there, never asked about."""
    mb = _MB(dict(LIVE_OK, **{SWEEP_Q: True}))
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        _busy(app, 'sweep', ch=2)
        app.on_preflight = lambda: _busy(app, 'sweep', ch=2)  # a NEW sweep
        app.sldea_run()
        assert mb.titles('askyesno').count(SWEEP_Q) == 1, mb.calls
        _assert_refused(app, mb, at_top=False)
        assert 'while this run was being set up' in mb.message(BUSY)


def test_the_commit_recheck_runs_even_when_the_preflight_is_skipped():
    mb = _MB(LIVE_OK)
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        app._sldea_skip_preflight = True
        app.on_cam_stop = lambda: _busy(app, 'sweep', ch=1)
        app.sldea_run()
        assert 'preflight' not in app.events
        _assert_refused(app, mb, at_top=False)


# --------------------------------------------------------------------------
# The Webcam tab: one worker at a time, recorded at its start
# --------------------------------------------------------------------------

def test_a_new_capture_never_displaces_a_worker_still_stopping():
    for start, title in (('_cam_start_sequence', 'Stepped capture'),
                         ('_cam_start_timed', 'Timed capture')):
        mb = _MB()
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp)
            _busy(app, 'sweep', ch=1, running=False, alive=True)
            worker, token = app.cam_seq_thread, app._cam_seq_gen
            getattr(app, start)()
            assert app.cam_seq_thread is worker, start
            assert app._cam_seq_gen is token and not app.cam_seq_running
            assert 'still stopping' in mb.message(title)
            assert app.events == [], "freed the camera before refusing"


def test_the_webcam_starters_record_what_they_started():
    with _tempfile.TemporaryDirectory() as tmp, _patched(_MB({CAM_Q: True})):
        app = _App(tmp)
        app.cam_sg_ch = _var('2')
        app._cam_start_sequence()
        assert (app._cam_seq_kind, app._cam_seq_ch) == ('sweep', 2)
        app.cam_seq_thread.join(5)
        app.cam_seq_running = False              # as the drain would
        app._cam_start_timed()
        assert (app._cam_seq_kind, app._cam_seq_ch) == ('timed', None)
        app.cam_seq_thread.join(5)


# --------------------------------------------------------------------------
# The workers: channel ownership checked before EVERY SG write
# --------------------------------------------------------------------------

def test_the_sweep_writes_nothing_to_a_channel_a_live_run_owns():
    for key in ('OFST', 'AMP'):               # an amplitude sweep as well
        with _tempfile.TemporaryDirectory() as tmp, _patched(_MB()):
            app = _App(tmp)
            app._sldea_live_ch = 1
            events = _sweep(app, ch=1, key=key)
            assert app.sg.writes == [], app.sg.writes
            [(kind, text)] = events
            assert kind == 'error', events
            assert 'SG CH1' in text and 'LIVE SLDEA run' in text, text
            assert 'before writing 2' in text, text


def test_the_sweep_checks_before_every_write_not_only_the_first():
    with _tempfile.TemporaryDirectory() as tmp, _patched(_MB()):
        app = _App(tmp)
        app._sldea_live_ch = None

        def claim(call, ch, args):          # a LIVE run takes CH1 the
            app._sldea_live_ch = 1          # moment level 1 has landed
        app.sg.on_call = claim
        events = _sweep(app, ch=1)
        assert [w[3][0] for w in app.sg.writes] == [{'OFST': 2.0}], \
            app.sg.writes
        assert [e[0] for e in events] == ['step', 'error'], events
        assert 'before writing 3' in events[-1][1]


def test_the_sweep_leaves_a_live_runs_other_channel_alone():
    with _tempfile.TemporaryDirectory() as tmp, _patched(_MB()):
        app = _App(tmp)
        app._sldea_live_ch = 2
        events = _sweep(app, ch=1)
        assert [w[3][0]['OFST'] for w in app.sg.writes
                if w[1] == 'set_basic_wave'] == [2.0, 3.0, 4.0]
        # its own channel zeroed at the end (#521), the run's not touched
        assert [w[1:] for w in app.sg.writes[3:]] == [
            ('set_offset', 1, (0.0,)), ('set_output', 1, (False,))]
        assert events[-1][0] == 'done', events
        assert events[-1][4] is True and events[-1][5] is True, events


def test_the_timed_capture_never_fires_a_trigger_on_a_live_channel():
    def timed(app, trigger_ch):
        app.cam_seq_running = True
        app._cam_seq_gen = object()
        app._cam_timed_worker(trigger_ch, [0.0], None, '.', 'cap',
                              {'kind': 'cv2', 'index': 0})
        return _drain(app.cam_seq_queue)

    with _tempfile.TemporaryDirectory() as tmp, _patched(_MB()):
        app = _App(tmp)
        app._sldea_live_ch = 1
        [(kind, text)] = timed(app, 1)
        assert kind == 'error' and 'burst trigger not fired' in text, text
        assert app.sg.writes == []
        # the other channel, and no trigger at all, are untouched by it
        assert timed(app, 2)[-1][0] == 'done'
        assert timed(app, None)[-1][0] == 'done'
        assert [w[1:3] for w in app.sg.writes] == [('burst_trigger', 2)]


# --------------------------------------------------------------------------
# End to end: the real starters, runners and workers on both sides
# --------------------------------------------------------------------------

def test_end_to_end_a_real_sweep_holds_off_a_live_run_until_it_stops():
    mb = _MB(dict(LIVE_OK, **{CAM_Q: True}))
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        app.cam_step_dwell = _var('30')          # parked mid-dwell
        app._cam_start_sequence()
        assert _wait_for(lambda: app.sg.writes), "sweep never wrote"
        mb.calls.clear()                         # its own box (#521)
        app.events = []
        app.sldea_run()
        _assert_refused(app, mb)
        app.cam_toggle_sequence()                # the real Stop
        app.cam_seq_thread.join(5)
        assert not app.cam_seq_thread.is_alive()
        app.sldea_run()
        assert app.worker_done.wait(5) and app._sldea_live_ch == 1
        # the sweep wrote exactly its one level, and zeroed CH1 after Stop
        # (#521), all before the run began
        assert [w[1:] for w in app.sg.writes] == [
            ('set_basic_wave', 1, ({'OFST': 2.5},)),
            ('set_offset', 1, (0.0,)), ('set_output', 1, (False,))], \
            app.sg.writes
        # and read OFF back: the zero went through
        [evt] = [e for e in _drain(app.cam_seq_queue) if e[0] == 'stopped']
        assert evt[4] is True and evt[5] is True, evt


def test_end_to_end_a_stalled_write_holds_off_the_next_capture_and_the_run():
    """The displaced-worker hole (adversarial review, 2026-09-23). Stop
    clears the flag while the sweep's write is still stuck behind the
    instrument lock. A new capture used to replace cam_seq_thread and hide
    that worker from the gate, and the write then landed after the run had
    set up its channel. Now neither may start until the worker is gone."""
    mb = _MB(dict(LIVE_OK, **{CAM_Q: True}))
    with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
        app = _App(tmp, dry=False, sgch=1)
        app.sg.hold = _threading.Event()
        app._cam_start_sequence()                # its write sticks
        assert app.sg.held.wait(5), "the sweep never reached its write"
        mb.calls.clear()                         # its own box (#521)
        worker = app.cam_seq_thread
        app.cam_toggle_sequence()                # Stop: flag off, alive
        app._cam_start_timed()
        assert app.cam_seq_thread is worker, "a new capture displaced it"
        assert 'still stopping' in mb.message('Timed capture')
        app.events = []
        app.sldea_run()
        _assert_refused(app, mb)
        assert 'still stopping' in mb.message(BUSY)
        app.sg.hold.set()                        # the write lands at last
        worker.join(5)
        assert not worker.is_alive()
        app.sldea_run()
        assert app.worker_done.wait(5) and app._sldea_live_ch == 1
        assert [w[1:3] for w in app.sg.writes] == [
            ('set_basic_wave', 1), ('set_offset', 1), ('set_output', 1)]
        [evt] = [e for e in _drain(app.cam_seq_queue)
                 if e[0] in ('stopped', 'done', 'error')]
        assert evt[0] == 'stopped' and evt[4] is True, evt


def test_the_live_claim_lasts_until_the_trek_is_zeroed_abort_included():
    """The worker check is only as good as the claim it reads. A real LIVE
    run: a sweep aimed at its channel mid-landing, and again at the final
    output-off, must be refused -- after ■ Abort as well -- and the channel
    is free again only once the run has finished on the Tk side."""
    for abort in (False, True):
        mb = _MB(LIVE_OK)
        with _tempfile.TemporaryDirectory() as tmp, _patched(mb):
            app = _App(tmp, dry=False, sgch=1, real_worker=True)
            probes = []

            def probe(call, ch, args):
                if call == 'set_offset' and args[0] > 0 and not probes:
                    probes.append(('mid-landing', _sweep(app, ch=1)))
                    if abort:
                        app.sldea_abort()
                elif call == 'set_output' and args == (False,):
                    probes.append(('at output off', _sweep(app, ch=1)))
            app.sg.on_call = probe
            app.sldea_run()
            assert app.worker_done.wait(30), app.lines
            _assert_clean_run(app)
            assert any(l.startswith('run aborted' if abort
                                    else 'run complete')
                       for l in app.lines), app.lines
            assert [p[0] for p in probes] == ['mid-landing',
                                              'at output off'], probes
            for where, events in probes:
                assert [e[0] for e in events] == ['error'], (where, events)
            # only the run's own set-up ever wrote a waveform
            assert [w[3] for w in app.sg.writes
                    if w[1] == 'set_basic_wave'] == [
                ({'WVTP': 'DC', 'OFST': 0.0},)], app.sg.writes
            # the claim is released by _sldea_finished on the Tk side
            assert app._sldea_live_ch == 1
            app.root.run_pending()
            assert app._sldea_live_ch is None and not app._sldea_running
            assert _sweep(app, ch=1)[-1][0] == 'done'


def _run():
    # Failures are collected, not fatal (`#280`): failing fast reported one
    # broken test in suites that had five. Tracebacks land after the count
    # line, in name order, in one bounded block -- run_tests.py explains why.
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
