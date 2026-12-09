#!/usr/bin/env python3
"""
Lab Instrument Control GUI.

Tabbed Tk interface for the bench instruments (auto-connects on launch; each
tab has a Reconnect button):
  - LCR Meter (BK 894)
  - Oscilloscope (Tektronix MSO24)
  - Signal Generator (BK 4055B): per-channel waveform / frequency / amplitude /
    offset with an Apply-then-Output workflow, live preview, and presets.
    Arbitrary waveforms are designed in the Waveform Editor and delivered
    to the box as a flash-drive .bin (front USB port); direct upload over
    the wire is LAN-only -- see issue #20.
  - DC Supply (BK 9174B): dual-output V / current-limit with protection,
    live V/A/W readout, and an explicit output toggle. Serial (CP2102).
  - Continuous Logging (CSV at a cadence set in seconds or Hz, with a live
    current / min / max per logged quantity)
  - Webcam (live preview + capture; fully functional on Windows)
  - Battery Data (CSV post-processing and plots)
  - SLDEA Test (HV staircase runs -> run folders; launches the Edge
    Review / tuner / plot companion tools)

A version readout is shown in the footer. Instrument drivers live in
instruments.py; signal-gen presets in siggen_presets.py.
"""
import tk_fontfix                      # must precede tkinter:
tk_fontfix.apply()                     # colour emoji crash Tk
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext, simpledialog
from tkinter import font as tkfont
import csv
import math
import os
import queue
import re
import subprocess
import sys
import time
from datetime import datetime
import bench_profiles
from bench_profiles import BenchProfileStore
import continuous_log
import launch_check
import presets_path
import relaunch
from instruments import BK894, TekMSO24, BK4055B, BK9174B, BK5493C, _io_lock
import lcr_format
import output_folder
import scope_trace
import siggen_presets
from siggen_presets import SignalGenPresetStore
import sldea_liveview
import sldea_presets
from sldea_presets import SldeaPresetStore
import sldea_preview
import sldea_profile
import sldea_video
from sldea_profile import (SldeaProfile, control_v_for_kv, measured_kv,
                           measured_ua, fmt_duration)
import sweep_plan
import ui_colors as uc
import usage_tips
from ui_widgets import (ScrollableTab, SplashScreen, Tooltip, add_tooltip,
                        browse_folder, folder_buttons, new_folder,
                        show_tips)
from tk_checkmarks import install_check_marks, mark_classic_checkbutton
from arb_editor import ArbWaveformEditor
from waveform_render import unit_waveform, scale_waveform, unipolar_offset
from version import version_string
import webcam
import threading

# The folder this gui.py runs from. On the bench that is the share
# launcher's local cache, which decides what Restart now runs (see
# relaunch.py). Module-level so tests can pretend to run from there.
APP_DIR = os.path.dirname(os.path.abspath(__file__))

# ---- The tabs, and their STABLE slugs -------------------------------------
# (slug, progress noun, builder method name), in the order the tabs are
# built -- which is also the order they appear in the notebook.
#
# The slug is the tab's IDENTITY and never changes; the on-screen label
# (set inside each builder) and the position in this tuple are both free to
# change without breaking anything. Everything outside the GUI that has to
# name a tab -- the manual pipeline's screenshots, its callout specs and
# `content.json` -- keys off the slug, which is how "Data Logging" became
# "Continuous Logging" (`#30`) without its slug, `logging`, moving.
# The slug vocabulary is shared with `docs/manual-src/build_manual.py`'s
# NAV/SECTIONS ids; tests/test_gui_tabs.py pins the two together.
#
# Each built tab widget is tagged with `.manual_slug` below. A tab that
# FAILED to build is deliberately left untagged, so the capture stage
# refuses to photograph a degraded app instead of shipping a manual page
# showing an error box.
MANUAL_TABS = (
    ('lcr', 'LCR meter', 'create_lcr_tab'),
    ('scope', 'oscilloscope', 'create_scope_tab'),
    ('siggen', 'signal generator', 'create_sg_tab'),
    ('psu', 'DC supply', 'create_psu_tab'),
    ('dmm', 'DMM', 'create_dmm_tab'),
    ('logging', 'continuous logging', 'create_logging_tab'),
    ('battery', 'battery data', 'create_battery_tab'),
    ('webcam', 'webcam', 'create_webcam_tab'),
    ('sldea', 'SLDEA test', 'create_sldea_tab'),
)

# ---- Signal generator field rules -----------------------------------------
# Which fields exist, what they're called, which waveforms use them, and
# whether they're hidden behind the Advanced toggle.
SG_FIELD_ORDER = ('freq', 'amp', 'offset', 'stdev', 'mean', 'arb', 'duty',
                  'sym', 'phase', 'rise', 'fall', 'delay', 'load', 'polarity')

SG_FIELD_LABELS = {
    'freq': 'Frequency (Hz):', 'amp': 'Amplitude (Vpp):',
    'offset': 'DC Offset (V):', 'stdev': 'Noise Stdev (V):',
    'mean': 'Noise Mean (V):', 'arb': 'Arb Waveform:',
    'duty': 'Duty Cycle (%):',
    'sym': 'Symmetry (%):', 'phase': 'Phase (deg):',
    'rise': 'Rise Time (s):', 'fall': 'Fall Time (s):',
    'delay': 'Delay (s):', 'load': 'Load (Ω):', 'polarity': 'Polarity:',
}

SG_FIELD_DEFAULTS = {
    'freq': '1000', 'amp': '1.0', 'offset': '0.0', 'stdev': '0.2',
    'mean': '0.0', 'duty': '50',
    'sym': '50', 'phase': '0', 'rise': '1e-6', 'fall': '1e-6', 'delay': '0',
}

_PERIODIC = {'SINE', 'SQUARE', 'RAMP', 'PULSE', 'ARB'}
SG_FIELD_WAVEFORMS = {
    'freq': _PERIODIC,
    'amp': _PERIODIC,
    'offset': _PERIODIC | {'DC'},
    'stdev': {'NOISE'},     # issue #45: noise level was front-panel-only
    'mean': {'NOISE'},
    'arb': {'ARB'},
    'duty': {'SQUARE', 'PULSE'},
    'sym': {'RAMP'},
    'phase': {'SINE', 'SQUARE', 'RAMP', 'ARB'},
    'rise': {'PULSE'}, 'fall': {'PULSE'}, 'delay': {'PULSE'},
    'load': None,      # None = all waveforms
    'polarity': None,
}

SG_ADVANCED_FIELDS = {'phase', 'rise', 'fall', 'delay', 'load', 'polarity'}

# hover help per field (ui_widgets.add_tooltip); attached in the build loop
SG_FIELD_TOOLTIPS = {
    'freq': 'Output frequency (Hz). For ARB this is the repetition rate '
            'of the whole recalled waveform.',
    'amp': 'Peak-to-peak amplitude (V). Calibrated for the selected Load '
           '-- check Load before trusting the number.',
    'offset': 'DC level added to the waveform (V).',
    'stdev': 'Noise level: standard deviation of the gaussian noise (V).',
    'mean': 'Noise DC mean / center level (V).',
    'duty': 'High-time as a percentage of the period (0-100).',
    'sym': 'Ramp symmetry: 50% = triangle, 100% = rising sawtooth, '
           '0% = falling sawtooth.',
    'phase': 'Phase offset in degrees.',
    'rise': 'Pulse 10-90% rise time (s).',
    'fall': 'Pulse 90-10% fall time (s).',
    'delay': 'Pulse delay from the period start (s).',
    'load': 'What the output feeds: High-Z (e.g. scope 1 MOhm input) or '
            'ohms for a matched load. Amplitude is calibrated for this '
            'setting -- into open circuit the real voltage is ~2x the '
            '50 Ohm value.',
    'polarity': 'NOR = normal output, INVT = inverted.',
}

# field key -> BSWV SCPI parameter
SG_BSWV_KEYS = {'freq': 'FRQ', 'amp': 'AMP', 'offset': 'OFST',
                'stdev': 'STDEV', 'mean': 'MEAN',
                'duty': 'DUTY', 'sym': 'SYM', 'phase': 'PHSE',
                'rise': 'RISE', 'fall': 'FALL', 'delay': 'DLY'}

# field key -> preset ChannelState key
SG_STATE_KEYS = {'freq': 'freq_hz', 'amp': 'amp_vpp', 'offset': 'offset_v',
                 'stdev': 'stdev_v', 'mean': 'mean_v',
                 'duty': 'duty_pct', 'sym': 'sym_pct', 'phase': 'phase_deg',
                 'rise': 'rise_s', 'fall': 'fall_s', 'delay': 'delay_s'}

# Signal Gen stepped sweep (#65): the waveforms it offers, the 4055B's
# output limit into High-Z that every point is checked against before the
# start (+/-10 V, i.e. 20 Vpp: the cap the Waveform Editor enforces), and
# the columns of its CSV, one row per point.
SG_SWEEP_WAVES = ('SINE', 'SQUARE')
SG_MAX_V_HIGHZ = 10.0
SG_SWEEP_MAX_POINTS = 10000     # per axis and in all: a sanity cap only
# A read-back whose band leaves the approved lowest..highest by more than
# this stops the sweep (10 mV here is 10 V at the DEA through the Trek). It
# covers the box's own rounding of what it echoes, not a different level.
SG_SWEEP_BAND_SLACK_V = 0.01
SG_SWEEP_CSV_HEADER = (
    'Timestamp', 'Point', 'Channel', 'Waveform', 'Duty (%)',
    'Frequency (Hz)', 'Amplitude (Vpp)', 'Offset (V)', 'Min (V)', 'Max (V)',
    'Read-back Frequency (Hz)', 'Read-back Amplitude (Vpp)',
    'Read-back Offset (V)', 'Read-back matches')

# Arbitrary waveforms are back on: the editor exports a flash-drive .bin
# that the 4055B recalls from its FRONT USB port, so no waveform data has to
# cross the USB wire. The driver still refuses upload_arb over USB (the
# 52-byte firmware cap wedges the box -- issue #20); Upload & Select needs
# LAN. Flip to False to hide the ARB waveform + Waveform Editor again.
SG_ARB_ENABLED = True

MUTED = uc.TEXT_MUTED   # readable muted text (X11 'gray'=#bebebe is 1.3:1)
PREVIEW_MAX_HEIGHT = 520   # webcam preview height budget (px)

# ---- Webcam preview: when it runs, and what the view says when not (#375) --
# Opening the Webcam tab starts the preview by itself, through a start path
# that never opens a dialog (InstrumentControlGUI._cam_start_preview_quiet).
# When something holds that start off, or takes the camera from the preview
# (an SLDEA run, a capture, an adjustment, a dialog), the start runs once
# that clears, if the tab is still shown (#393). The Start Preview button
# keeps its own path, dialogs included. False brings back click-to-start,
# with no resume either; the manual's screenshot run and the full-app test
# harnesses set it False, so neither ever opens the camera of the PC they
# run on (the manual would otherwise ship a photo of whatever it sees).
CAM_AUTOSTART_ON_TAB = True
# Owner decision 2026-10-06 (#375): leaving the Webcam tab stops the preview.
# Interval capture is the exception: it saves frames from the preview, so
# it keeps it running. The stop is the Stop Preview button's: the tick ends
# and the device stays open, so coming back resumes the stream instead of
# reopening it. False leaves the preview reading frames on the Tk thread
# every 50 ms while you work on other tabs.
CAM_STOP_PREVIEW_ON_TAB_LEAVE = True
CAM_AUTOSTART_DELAY_MS = 50   # lets the tab paint its splash before the open
CAM_SPLASH_POLL_MS = 500      # keeps the reason current while it is on show
CAM_NO_FRAME_S = 2.0          # preview on, no frame for this long: NO FRAME
# The preview tick's read waits at most this long on the Tk thread. It
# blocked until a whole frame arrived, so a camera that went silent
# mid-frame froze the window for good (bench tk_stall.log 2026-11-03,
# _cam_preview_tick -> V4L2BayerCamera._read_exactly). A tick that gets
# no frame just draws nothing; the next one, 50 ms later, tries again.
CAM_PREVIEW_READ_WAIT_S = 0.03
CAM_SPLASH_DIM = 0.35         # brightness of the last frame under the splash
# Splash size with no frame yet: 4:3 at the preview's height budget, so the
# tab does not jump when the first frame arrives (the label is black around).
CAM_SPLASH_W = PREVIEW_MAX_HEIGHT * 4 // 3
# The splash's words. The state is carried by these words, never by color,
# so the splash is drawn white on black (or on the dimmed last frame).
CAM_SPLASH_OFF = "PREVIEW OFF"
CAM_SPLASH_NO_FRAME = "NO FRAME"
CAM_OFF_CLICK = "Click Start Preview"
CAM_OFF_OPENING = "Opening the camera..."
CAM_OFF_SLDEA = "SLDEA run owns the camera"
CAM_OFF_TIMED = "Timed capture is using the camera"
CAM_OFF_SWEEP = "Stepped capture is using the camera"
CAM_OFF_ADJUSTING = "A camera adjustment is running"
CAM_OFF_DIALOG = "A dialog is open"
CAM_OFF_NOT_FOUND = "Camera not found: {}"
CAM_NO_FRAME_REASON = "The camera is not sending frames"

# ---- Webcam tab: Auto-set camera, Advanced, the focus overlay (#400) -------
# The main view keeps what a run uses (exposure and gain), Apply & Lock
# beside them, and Auto-set camera. Every other control the camera
# reports and the single steps sit under Advanced, collapsed until
# opened.
CAM_MAIN_CONTROLS = ('exposure_time_absolute', 'gain')
CAM_AUTOSET_TEXT = "Auto-set camera"
CAM_ADVANCED_SHOW = "▸ Advanced camera settings"
CAM_ADVANCED_HIDE = "▾ Advanced camera settings"
# Status colors (ui_colors, #462). The words carry the state.
CAM_STATUS_DONE = uc.TEXT_OK
CAM_STATUS_WARN = uc.TEXT_ALERT
# The focus score is on by default, and its label is drawn about twice its
# old 11 px height (24 px type: 22 px tall in Arial Bold, 23 in DejaVu
# Sans Bold, measured 2026-10-07).
CAM_FOCUS_DEFAULT = True
CAM_FOCUS_LABEL_PX = 24

SG_LOAD_HIGHZ = 'High-Z'   # UI label for the SCPI 'HZ' (high impedance) token

# Signal generator over LAN. Arb upload works only over the wire (USB's
# 52-byte cap blocks it), so the GUI prefers LAN and falls back to USB.
# The box is statically set to 192.168.71.230; override with SCPI_SG_LAN
# (empty string disables the LAN attempt entirely). Verified 2026-07-22.
SG_LAN_RESOURCE = os.environ.get('SCPI_SG_LAN',
                                 'TCPIP0::192.168.71.230::INSTR')


def sldea_run_lock(lock, cam_exp, cam_gain):
    """The camera lock an SLDEA run holds: the Webcam tab's lock `lock`
    with manual exposure, WB off, and the run's exposure and gain on top.
    One definition for the pre-flight and the run (2026-10-05), so the
    pre-flight's snapshot is shot under exactly the controls the run's
    snapshots will be."""
    return dict(lock or {}, auto_exposure=1, white_balance_automatic=0,
                exposure_time_absolute=int(cam_exp), gain=int(cam_gain))


def sldea_lock_mismatch(lock, cam_exp, cam_gain):
    """One sentence when the Webcam tab's LOCK holds a different exposure
    or gain from the panel fields an SLDEA run takes (`cam_exp`,
    `cam_gain`), else ''. The preview runs on the lock and the run on the
    fields, so this is the one case where the two pictures differ (run
    13_backlight, 2026-10-05). Nothing locked = nothing to disagree with."""
    lock = lock or {}
    diffs = []
    for name, label, val in (('exposure_time_absolute', 'exposure', cam_exp),
                             ('gain', 'gain', cam_gain)):
        if name in lock and int(lock[name]) != int(val):
            diffs.append(f"{label} {int(val)} (locked: {int(lock[name])})")
    if not diffs:
        return ''
    return ("The Webcam tab's fields differ from its lock: "
            + ", ".join(diffs) + ". The Webcam preview uses the lock; this "
            "run uses the fields, as this picture does. Press Apply & Lock "
            "on the Webcam tab to make them agree.")


def draw_preflight_reticle(img):
    """Draw the camera pre-flight's centering reticle on the PIL image
    `img`, in place: a cross through the middle and a circle 0.32 of the
    height in radius, Tol white on a Tol black halo.

    The SLDEA live view draws the same reticle, so both go through
    sldea_liveview.draw_reticle (#476). The geometry is described there,
    and the measurements behind the colors sit beside RETICLE_INK."""
    sldea_liveview.draw_reticle(img)


# How often a launch error box held back by an SLDEA run looks for the
# run's end (#429 review).
SLDEA_LAUNCH_HOLD_MS = 500
SLDEA_LAUNCH_HELD = "; details when the run ends"


def sldea_run_going(app):
    """True while an SLDEA run is going (_sldea_running), or in the last
    stretch of its start (_sldea_starting, #393).

    sldea_run sets _sldea_starting just before the camera pre-flight:
    after the profile checks, the start gate, the video pre-flight, the
    monitor and video-copy questions, "Energize HV?" and the electrode,
    concentration and film-thickness questions. It clears it at the run
    flag, or on any exit before that. So a held launch box (see
    sldea_box_after_run) can still open on top of those earlier dialogs;
    there the HV is off and ■ Abort is disabled."""
    return bool(getattr(app, '_sldea_running', False)
                or getattr(app, '_sldea_starting', False))


def sldea_alarm(app, show, title, text):
    """Show one of an SLDEA run's own alarm boxes, `show(title, text)`
    (messagebox.showerror for HV NOT ZEROED, showwarning for why a run
    stopped), and count it open on `app` (_sldea_alarms_open) while it is
    up, so a held launch box waits for it too (#429 re-check).

    The worker queues these boxes before its finally queues
    _sldea_finished, so _sldea_finished runs inside the open alarm and
    clears the run flag; without the count, a held launch box would open
    on top of the HV alarm within SLDEA_LAUNCH_HOLD_MS. The box is always
    shown; the count is best effort and never raises past it."""
    try:
        app._sldea_alarms_open = getattr(app, '_sldea_alarms_open', 0) + 1
    except Exception:
        pass
    try:
        return show(title, text)
    finally:
        try:
            app._sldea_alarms_open = max(
                0, getattr(app, '_sldea_alarms_open', 1) - 1)
        except Exception:
            pass


def sldea_box_after_run(app, title, text):
    """An error box for a launch that failed: now, or, while an SLDEA run
    is starting or going (sldea_run_going) or one of its alarm boxes is
    open (sldea_alarm), once that has ended (#429 review).

    A message box takes a grab (msgbox.tcl) and on Windows is owner-modal,
    so while one is open ■ Abort, which has no key binding, does not
    respond. Edge Review..., Tune params and Plot runs... stay enabled
    during a run, and the worker opens Edge Review itself before it zeroes
    the SG, so a box that pops up 0.2 to 2 s after a launch could stand
    between the operator and Abort. Nor may it cover an HV NOT ZEROED
    alarm. Meanwhile the caller's status line says what happened, and this
    looks again every SLDEA_LAUNCH_HOLD_MS with after(). The box comes in
    a callback of its own, so the run's end path (_sldea_finished) is
    never held up by it.

    Window close (#481): a held box is kept on `app` while it waits
    (sldea_held_keep), so the close can stand it down (sldea_held_stop)
    before its wait for a run pumps Tk. Once the close has begun
    (_app_closing) no box opens at all, held or not: a box there would
    stand in the close's way before the SG outputs go off, and the window
    is going anyway. What survives a box stood down this way: for a
    program that started and then stopped (launch_check.report's box),
    its output stays in its launch_check log file, unless no log could be
    made, when it went to this app's own output. In place of the box, its
    title and text are printed to this app's own output (on the Linux
    bench the launcher keeps that in launch.log), whether it falls due
    once the close has begun or is stood down while it waits, so its exit
    code or its "Could not launch" reason is kept there."""
    hold = {'job': None, 'done': False, 'words': f"{title}: {text}"}

    def show():
        hold['job'] = None
        if hold['done']:
            return              # stood down by the window's close
        try:
            if getattr(app, '_app_closing', False):
                hold['done'] = True
                # inside the window's close: no box (#481), only the words
                sldea_say(f"Window closing, no box: {hold['words']}")
                return
            if sldea_run_going(app) or getattr(app, '_sldea_alarms_open', 0):
                hold['job'] = app.root.after(SLDEA_LAUNCH_HOLD_MS, show)
                sldea_held_keep(app, hold)
                return
        except Exception:
            hold['done'] = True
            return              # the window is gone: nobody left to tell
        hold['done'] = True
        messagebox.showerror(title, text)
    show()


def sldea_say(text):
    """Print `text` to this app's own output (launch.log on the Linux
    bench) in place of a box the window's close keeps from opening (#481).
    Never raises: on Windows a redirected stdout is cp1252, and a launch
    report quotes program output that may not encode."""
    try:
        print(text, flush=True)
    except Exception:
        pass


def sldea_held_keep(app, hold):
    """Keep a held box's state (see sldea_box_after_run: its pending
    after() id `job`, and `done`) on `app` while it waits, so the window's
    close can stand it down (#481). Boxes no longer waiting are dropped.
    Never raises."""
    try:
        held = getattr(app, '_sldea_held_boxes', None) or []
        app._sldea_held_boxes = [h for h in held
                                 if h is not hold and not h['done']] + [hold]
    except Exception:
        pass


def sldea_held_stop(app):
    """Window close: stand every held box down (#481), as sldea_launch_stop
    does the launch looks. Each is marked done before its timer is
    cancelled, so one whose cancel fails still never opens. A box still
    waiting has its words printed instead (see sldea_box_after_run). No
    waits, and never raises."""
    try:
        held = getattr(app, '_sldea_held_boxes', None) or []
        app._sldea_held_boxes = []
    except Exception:
        return
    for hold in held:
        try:
            was_done, hold['done'] = hold['done'], True
            if not was_done:
                sldea_say(f"Window closing, no box: {hold.get('words', '')}")
            job, hold['job'] = hold['job'], None
            if job is not None:
                app.root.after_cancel(job)
        except Exception:
            pass


def sldea_launch(app, program, cmd, target, title=None):
    """Start `cmd`, one of the SLDEA tab's programs, as a process of its
    own and say on the status bar whether it opened (#429). -> its Popen,
    or None when it could not be started (said in a box titled `title`,
    else `program`, as before).

    The launchers used to say "<program> opened on <run>" as soon as Popen
    returned, so a program that died at once read as opened and its error
    went nowhere the operator could see. Now the line says "starting"
    until the program has run for launch_check.CHECK_MS, then "opened" (if
    nothing else has used the status bar meanwhile). A program that
    exited with an error by then is said on the status bar, and in a box
    with its exit code, the last lines it printed and its log; during an
    SLDEA run the box waits for the run's end (sldea_box_after_run). Exit
    code 0 by then is a normal close, said as "closed" with no box: none
    of these programs hands off to a copy already running. The program's
    output is in that log, a local file (launch_check), never a pipe it
    could fill.

    The look goes on after "opened", until launch_check.WATCH_MS after
    the start (#473): on some Windows PCs a Python start is held about
    5 s, so a program can read as opened while it is still starting. One
    that dies in that time is said the same way, as "stopped on <run>
    within N s of starting", once; one that closes normally then (exit
    code 0, its user closed it) is not said. The window's close ends
    every look still going (sldea_launch_stop).

    Started as before: the same arguments, working folder and
    start_new_session, and the same environment but for
    PYTHONUNBUFFERED=1 (launch_check). The look is after() polls of
    proc.poll() on the Tk thread, so nothing here waits: this is the app
    that drives the HV, and the run worker's Tk calls wait on this thread
    (#397, #405). Module-level, like sldea_video_after_run, so a test's
    stand-in app can launch."""
    name = os.path.basename(target)
    title = title or program
    try:
        run = launch_check.start(cmd, program, popen=subprocess.Popen)
    except Exception as e:
        if sldea_run_going(app):
            app.status_bar.config(
                text=f"{program} could not be started on {name}"
                     + SLDEA_LAUNCH_HELD)
        sldea_box_after_run(app, title, f"Could not launch: {e}")
        return None
    starting = f"{program} starting on {name}…"
    app.status_bar.config(text=starting)

    def up():
        if app.status_bar.cget('text') == starting:
            app.status_bar.config(text=f"{program} opened on {name}")

    def stopped(code, secs=None):
        said = (f"{program} stopped on {name} "
                f"{launch_check.when_words(secs)} "
                f"({launch_check.exit_words(code)})")
        if sldea_run_going(app):
            said += SLDEA_LAUNCH_HELD
        app.status_bar.config(text=said)
        sldea_box_after_run(app, title, launch_check.report(run, code, secs))

    def down(code):
        if code == 0:
            if app.status_bar.cget('text') == starting:
                app.status_bar.config(text=f"{program} closed on {name}")
            return
        stopped(code)

    def late(code, secs):
        # exit code 0 after "opened": its user closed it, nothing to say
        if code != 0:
            stopped(code, secs)

    sldea_launch_keep(app, launch_check.watch(app.root, run.proc, up, down,
                                              late))
    return run.proc


def sldea_launch_keep(app, watch):
    """Keep a launch's look (a launch_check.Watch) on `app` while it goes
    on, so the window's close can end it (#473). The first one binds
    <Destroy> of the status bar, which every look reports on, to
    sldea_launch_stop."""
    watches = getattr(app, '_sldea_launch_watches', None)
    if watches is None:
        watches = []
        try:
            app.status_bar.bind('<Destroy>',
                                lambda _e: sldea_launch_stop(app), add='+')
        except Exception:
            pass
    app._sldea_launch_watches = [w for w in watches if not w.done] + [watch]


def sldea_launch_stop(app):
    """The window is closing: _on_app_close, before its wait for a run
    (#481), and <Destroy> of the status bar. Cancel every launch look
    still going (#473), so none fires into the close or into a window that
    is gone and none keeps its program's handle, as _sldea_folder_stop
    does for the run folder line. The programs themselves are not touched:
    they outlive the app. A look that cannot be cancelled does not keep
    the others going. With no look ever kept, nothing is set, so a launch
    made during the close's wait still binds <Destroy> (sldea_launch_keep)."""
    watches = getattr(app, '_sldea_launch_watches', None)
    if watches is None:
        return
    app._sldea_launch_watches = []
    for w in watches:
        try:
            w.cancel()
        except Exception:
            pass


def sldea_video_after_run(app, runlog):
    """Point the SLDEA tab's Video review... button at the run that has
    just ended (#395): live when that run recorded video, grey when it did
    not. `runlog` is the ended run's run.log, or None when the run never
    got a folder of its own.

    Called by _sldea_finished on the Tk thread once the tab is released.
    It never raises, because the live view is told after it.

    "Recorded" means that THIS run's recorder wrote frames. The recorder
    attribute outlives its run (the Webcam-tab guard reads it), so one
    left over from an earlier run is told apart by identity, as the live
    view does (sldea_liveview.LiveView.begin_run), and a recorder that
    wrote nothing (no stream, a failed codec check) leaves no video. Whether
    the recording has reached the run folder yet is asked when the button
    is pressed, not here. Anything that cannot be read leaves the button
    grey rather than on the previous run."""
    target = None
    try:
        rec = getattr(app, '_sldea_recorder', None)
        fresh = rec is not None and rec is not getattr(
            app, '_sldea_video_rec_seen', None)
        app._sldea_video_rec_seen = rec
        if runlog and fresh and int(getattr(rec, 'written', 0) or 0) > 0:
            target = os.path.dirname(runlog)
    except Exception:
        target = None
    try:
        app._sldea_video_run = target
    except Exception:
        pass
    sldea_video_btn_sync(app)


def sldea_video_btn_sync(app):
    """Show the SLDEA tab's Video review... button as the tab's state says
    (#395): live when the run the tab finished last recorded video
    (sldea_video_after_run), grey otherwise, and HIDDEN while a run is
    going. It follows the run, not the disk: whether the recording has
    reached the run folder is asked at the press, so nothing here touches
    the share.

    Hidden with pack_forget, and packed again once the run has ended, as
    the last slave of the run row, where it was built: after Live view...,
    so a row too short for everything takes its room from this button
    first. It acts on the last finished run only, so nothing is lost
    while it is away, and hidden it leaves the row exactly as it was
    before #395. Behind a maximized main window the live view is reached
    only through Live view..., which must therefore keep its room.

    sldea_run calls this once its worker has started; _sldea_finished
    calls it through sldea_video_after_run. It never raises, and an app
    without the button (a test's stand-in) is left alone."""
    btn = getattr(app, 'sldea_video_btn', None)
    if btn is None:
        return
    try:
        if getattr(app, '_sldea_running', False):
            btn.pack_forget()
            return
        if not btn.winfo_manager():
            btn.pack(side=tk.RIGHT, padx=(8, 0))
        btn.config(state='normal' if getattr(app, '_sldea_video_run', None)
                   else 'disabled')
    except Exception:
        pass


def _sldea_folder_look(job):
    """The SLDEA run folder line's check (#402), on its own thread: what
    the run folder of `job['outdir']` and `job['name']` holds, or that the
    share it is on is not mounted at `job['mount']`
    (sldea_profile.run_folder_look). It is handed a dict of text, nothing
    of the app's, so a check that outlives the window frees no Tk object
    off the Tk thread. `found` stays None when the check itself raised,
    which the line shows as not known."""
    try:
        job['found'] = sldea_profile.run_folder_look(
            job['outdir'], job['name'], job['mount'])
    finally:
        job['done'] = True


def sldea_share_mount():
    """The lab share's mount point, read off the SLDEA tab's built-in
    Output dir as New folder... reads it (#394): /mnt/shareDrive. Run
    refuses a run folder under it while nothing is mounted there, and the
    run folder line warns about it (#402 review); a folder anywhere else
    is not affected. A function, so a test can aim it at a folder of its
    own."""
    return output_folder.share_mount(InstrumentControlGUI.SLDEA_SHARE_DIR)


# ---- Webcam stepped capture: the box before it, the zero after it (#521) --
CAM_STEP_Q = "Run stepped capture"
CAM_STEP_NOT_ZEROED = "Stepped capture: SG NOT ZEROED"


def cam_step_read(sg, ch):
    """What SG CH`ch` holds before a Webcam stepped capture writes it
    (#521), as (outp, bswv, error).

    The reads are the two `_sg_fetch_channel` makes at every connect and
    Read Instrument (OUTP?, then BSWV?), echo-checked under one hold of the
    SG's I/O lock: the echo check refuses a reply to another query. There
    is no drain before them (PR #544 review): `_drain` on the 4055B is not
    bench-verified yet (BENCH_TEST section T, #369), and a refused read
    only makes the box say to treat the output as ON. A failed OUTP? gives
    outp None and its error, and BSWV? is then not asked (a dead link would
    only add its timeout). A BSWV? that times out gives bswv None; one that
    answers for another query gives outp None too, as the OUTP? before it
    was then one reply behind.

    Called on the Tk thread. Against a dead link it holds the window for
    the wait for the lock (another thread's query on the same link: up to
    BK4055B.TIMEOUT_MS, 5 s) plus the OUTP? timeout."""
    outp = bswv = error = None
    try:
        with _io_lock(sg):
            outp = sg.get_output_dict(ch, check_echo=True)
            try:
                bswv = sg.get_basic_wave_dict(ch, check_echo=True)
            except ValueError as e:
                # BSWV? got a reply that is not its own (or one that does
                # not parse): with no drain, the likeliest cause is a late
                # reply queued ahead, so the OUTP? just read was one reply
                # behind as well and its state is not "read now"
                # (adversarial pass on 810826c)
                outp, bswv, error = None, None, e
            except Exception:
                bswv = None
    except Exception as e:
        outp, error = None, e
    return outp, bswv, error


def cam_step_reads_off(outp):
    """True only when an OUTP? read says OFF. PR #538 adds 'token', the
    state word as parsed, to get_output_dict, and there any reply that is
    not ON reads state False: only a token of exactly 'OFF' is OFF. On
    main, with no token, state False is OFF (the driver's existing parse).
    A module function, so the stub apps need nothing new."""
    if not isinstance(outp, dict) or outp.get('state'):
        return False
    token = outp.get('token')
    return token is None or str(token).upper() == 'OFF'


def _cam_step_num(values, key):
    """A finite number the driver parsed out of a read, else None."""
    v = values.get(key) if isinstance(values, dict) else None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if math.isfinite(v) else None


def cam_step_text(ch, key, values, outp, bswv, error=None):
    """The question the Webcam stepped capture asks before it touches the
    camera or the SG (#521). `key` is the BSWV parameter it steps ('OFST'
    or 'AMP'), `values` its levels, and outp/bswv/error what cam_step_read
    got from the generator just now.

    The peak at the DEA is the largest level the channel reaches, at
    1 V = 1 kV through the Trek: the largest |level| for an offset sweep
    on DC, plus half the amplitude read for any other waveform; for an
    amplitude sweep, the |offset| read plus half the largest amplitude.
    When a read it needs failed, the box gives the part it knows as a
    lower bound and says why. NOISE, or a waveform type the app does not
    know, gives no peak. With a resistive load set, the level into the
    Trek's high-impedance input can be higher than the one set (general
    generator behavior, not bench-checked on the 4055B), so the box says
    so."""
    ofst = key == 'OFST'
    param, unit = ("DC offset", "V") if ofst else ("amplitude", "Vpp")
    first, last = values[0], values[-1]
    vmax = max(abs(v) for v in values)
    span = f"{len(values)} level" + ("" if len(values) == 1 else "s")
    if vmax > max(abs(first), abs(last)):
        span += f", the largest {vmax:g} {unit}"
    head = (f"Step SG CH{ch} {param} from {first:g} to {last:g} {unit} "
            f"({span}).")
    wave = (str(bswv.get('WVTP', '')).upper()
            if isinstance(bswv, dict) else '')
    amp, off = _cam_step_num(bswv, 'AMP'), _cam_step_num(bswv, 'OFST')
    # With a resistive Load set, the generator sets its level for that load;
    # into the Trek's high-impedance input the open-circuit level is
    # (R + 50) / R times higher, assuming the usual 50 ohm output impedance
    # (not bench-checked on the 4055B): twice the level for 50 ohm.
    load = outp.get('load') if isinstance(outp, dict) else None
    # A read with no Load in it (PR #538 makes get_output_dict give None
    # for a missing or malformed LOAD; on main it is always a string) is
    # not High-Z: a 50 ohm setting would double the level into the Trek,
    # so the peak cannot be bounded and the box says so (fail closed)
    load_unread = not load            # no read at all included
    factor = 1.0
    if load_unread:
        factor = None
    elif load and load != 'HZ':
        try:
            r = float(load)
            factor = (r + 50.0) / r if r > 0 and math.isfinite(r) else None
        except (TypeError, ValueError):
            factor = None
    peak = floor = why = None
    shown = False                     # a figure with the Load rise in it
    if not wave:
        floor = vmax if ofst else vmax / 2
        why = "its waveform could not be read"
    elif wave == 'NOISE':
        why = "it is set to NOISE, which has no bounded peak"
    elif wave not in BK4055B.WAVEFORMS:
        why = f"it is set to {wave}, a waveform type the app does not know"
    elif ofst and wave == 'DC':
        peak = vmax
    elif ofst:
        if amp is not None:
            peak = vmax + abs(amp) / 2
        else:
            floor, why = vmax, "its amplitude could not be read"
    elif off is not None:
        peak = abs(off) + vmax / 2
    else:
        floor, why = vmax / 2, "its offset could not be read"
    if peak is not None and factor is None:
        floor, why = peak, (
            "its Load setting could not be read" if load_unread else
            f"the Load setting ({load}) is not a number of ohms")
        peak = None
    elif floor is not None and factor is not None:
        # a lower bound is still one with a known Load's rise in it, and
        # leaving it out would understate it by up to 2x at 50 ohm
        floor *= factor
    if peak is not None:
        shown = True
        head += (f" If CH{ch} feeds the Trek, that is up to "
                 f"{peak * factor + 0.0:g} kV at the DEA"
                 + (f" (see the Load note below)." if factor != 1.0
                    else "."))
    elif floor is not None:
        head += (f" If CH{ch} feeds the Trek, that is at least "
                 f"{floor + 0.0:g} kV at the DEA. The full peak is unknown: "
                 f"{why}. Check the generator's front panel.")
        shown = factor is not None
    else:
        head += (f" The peak at the DEA is unknown: {why}. Check the "
                 f"generator's front panel.")
    parts = [head]
    if outp is None and isinstance(error, ValueError) and \
            "got a reply that is not its own" in str(error):
        # An echo check refused a reply (OUTP?'s own, or BSWV?'s, which
        # makes the OUTP? before it one reply behind): quoting that reply
        # would show an ON or OFF in the sentence that says the state is
        # unknown
        parts.append(f"CH{ch} output state could not be read now: the "
                     f"generator's replies are out of step (a reply to an "
                     f"earlier query came late). Treat it as ON."
                     + (" The read-back at the end of the sweep will likely "
                        "fail too and report NOT zeroed."
                        if f"C{ch}:BSWV?" in str(error) else
                        f" The read-back at the end of the sweep may report "
                        f"NOT zeroed too if CH{ch} was ON."))
    elif outp is None:
        err = (f"{type(error).__name__}: {error}" if error is not None
               else "no reply")
        if len(err) > 120:
            err = err[:117] + '...'
        parts.append(f"CH{ch} output state could not be read now ({err}). "
                     f"Treat it as ON.")
    elif outp.get('state') is True:
        parts.append(f"CH{ch} output is ON (read now): each level reaches "
                     f"the output as it is written.")
    elif cam_step_reads_off(outp):
        parts.append(f"CH{ch} output is OFF (read now).")
    else:
        token = str(outp.get('token'))[:20]
        parts.append(f"CH{ch} output state read now is neither ON nor OFF "
                     f"(its state word was {token!r}). Treat it as ON. The "
                     f"read-back at the end of the sweep will likely report "
                     f"NOT zeroed too.")
    if load and load != 'HZ':
        parts.append(
            f"CH{ch} Load is set to {load} ohm, so the generator sets each "
            f"level for that load. Into the Trek's high-impedance input the "
            f"level is higher: "
            + (f"{factor:.3g} times the set level, assuming the usual 50 ohm "
               f"output impedance (not bench-checked on this generator)"
               + (", which the figure above includes." if shown else
                  "; the peak is unknown anyway.")
               if factor is not None else "by how much is unknown.")
            + f" Set Load to {SG_LOAD_HIGHZ} first.")
    elif load_unread:
        parts.append(
            f"CH{ch} Load setting could not be read now. If it is set to a "
            f"resistance, the generator sets each level for that load, and "
            f"into the Trek's high-impedance input the level is higher "
            f"(twice the set level for 50 ohm). Set Load to {SG_LOAD_HIGHZ} "
            f"first.")
    if ofst:
        parts.append(f"When the sweep ends (done, Stop or an error), CH{ch} "
                     f"is set to 0 V and its output switched OFF.")
    elif amp is not None:
        parts.append(f"When the sweep ends (done, Stop or an error), CH{ch} "
                     f"output is switched OFF, then its amplitude is set back "
                     f"to {amp:g} Vpp (read now). Its offset stays as set.")
    else:
        parts.append(f"When the sweep ends (done, Stop or an error), CH{ch} "
                     f"output is switched OFF. Its amplitude could not be "
                     f"read now, so the last amplitude stays staged behind "
                     f"the OFF output. Its offset stays as set.")
    parts.append("Run the sweep?")
    return "\n\n".join(parts)


def cam_step_zero_note(ch, key, errors, amp=None, staged=None):
    """(text, ok) for the status line once a stepped capture has zeroed
    its channel (#521): 0 V then output OFF for an offset sweep, output
    OFF then the pre-sweep amplitude back for an amplitude sweep, and OFF
    read back. `errors` are the writes that failed, or the read-back that
    did not confirm OFF. `amp` is the amplitude set back and read back;
    `staged` is (last amplitude sent, why, sure) when it was not: `sure`
    when nothing was sent back, not when a write back was not confirmed.

    ok is True when all of it went through, False when the channel is NOT
    zeroed (the alarm), and None when the output reads OFF but the last
    amplitude is still staged behind it: no alarm, but the status line
    says so, because the Signal Gen tab's Output ON box quotes the panel's
    amplitude, not the generator's."""
    if errors:
        fix = ("set it to 0 V and its output OFF" if key == 'OFST' else
               "switch its output OFF and check its amplitude")
        return (f"SG CH{ch} NOT zeroed ({'; '.join(errors)}): {fix} on the "
                f"Signal Gen tab", False)
    if key == 'OFST':
        return f"SG CH{ch} set to 0 V, output OFF (read back)", True
    if staged is None:
        return (f"SG CH{ch} output OFF (read back), amplitude set back to "
                f"{amp:g} Vpp (read back); its offset is as set"), True
    last, why, sure = staged
    return (f"SG CH{ch} output OFF (read back), but the last amplitude sent, "
            f"{last:g} Vpp, {'is still' if sure else 'may still be'} staged "
            f"({why}): set the amplitude on the Signal Gen tab before the "
            f"next Output ON"), None


def cam_step_panel(app, ch, off):
    """Make the Signal Gen tab's Output button tell what the stepped
    capture's zero left on CH`ch` (PR #544 review), as the #65 sweep's end
    does: OFF read back shows OFF; a zero that was tried and not confirmed
    shows ON in the energized color, whatever it showed before. `off` None
    (the zero never touched the output) changes nothing. A module function
    reading the app with getattr, so stub apps need nothing new."""
    if off is None:
        return
    # A Signal Gen tab command started during the sweep (an Output ON
    # queued behind the zero's lock hold, or one run in the gap before the
    # amplitude's read-back) can land after the zero and set the panel when
    # it finishes; a confirmed OFF would overwrite that with the older
    # state (adversarial passes on 810826c and 505ef0c). So a confirmed
    # OFF is drawn only when no Signal Gen command is in flight and none
    # started since the sweep did; otherwise that command's own finish
    # draws the panel, at worst ON over an OFF output. A zero NOT confirmed
    # always shows ON: the command may be a Fire, the other channel's, or
    # fail, and none of those set this channel's panel (adversarial pass
    # on 0922994). ON is the safe direction.
    if off and ('sg-io' in (getattr(app, '_bg_busy', None) or ())
                or getattr(app, '_sg_io_starts', 0)
                != getattr(app, '_cam_seq_sg_starts', 0)):
        return
    widgets = (getattr(app, 'sg_channel_widgets', None) or {}).get(ch)
    if widgets is None:
        return
    try:
        widgets['output'].set(not off)
        app._sg_set_output_button(ch, not off)
    except Exception:
        pass        # the drain's status line and alarm must still run


def cam_sweep_blocks(app, action, parent=None):
    """True (+ a warning) while a Webcam stepped capture's worker lives,
    so `action` ('restart' or 'update') must wait (#521 review). Restart
    now re-execs the process at once: the worker's zero (0 V, output OFF)
    would never run, and the window-close zero is not part of a restart,
    so the channel would keep its last level under an app that shows
    nothing running. A module function, reading the app with getattr, so
    the stub apps that borrow _restart_app need nothing new."""
    t = getattr(app, 'cam_seq_thread', None)
    if (getattr(app, '_cam_seq_kind', None) != 'sweep' or t is None
            or not t.is_alive()):
        return False
    ch = getattr(app, '_cam_seq_ch', None)
    if action == 'restart':
        title = "Restart refused: stepped capture running"
        why = (f"Restarting now would end it before it sets SG CH{ch} to "
               f"0 V and its output OFF, leaving its last level on the "
               f"channel.")
        then = "then press Restart now again."
    else:
        title = "Update refused: stepped capture running"
        why = "Restart now would be refused until it ends anyway."
        then = "then choose Tools → Update Software… again."
    messagebox.showwarning(
        title,
        f"The Webcam tab's stepped capture is writing SG CH{ch}.\n\n{why}"
        f"\n\nPress Stop sweep on the Webcam tab (or let it finish) and wait "
        f"for its status line to say the channel is zeroed, {then}",
        **({} if parent is None else {'parent': parent}))
    return True


def new_csv_path(folder, prefix):
    """A sweep's CSV path when its Output CSV field is blank: a new
    `<prefix>_<YYYYMMDD_HHMMSS>.csv` in `folder` (made if missing) that
    does not exist yet, so two Starts in the same second still write two
    files (`_2`, `_3`, ... after the second one). The caller never writes
    it back into the field, so the next Start makes a new one again."""
    os.makedirs(folder, exist_ok=True)
    stem = os.path.join(
        folder, f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
    path, n = f"{stem}.csv", 2
    while os.path.exists(path):
        path, n = f"{stem}_{n}.csv", n + 1
    return path


CSV_OVERWRITE_Q = "Overwrite CSV"


def csv_overwrite_ok(path):
    """True when a sweep may write the CSV path typed in its field: the
    path does not exist yet, or the operator answers Yes to overwriting
    it (Enter = No). Asked on the Tk thread before anything is claimed.
    Browse... needs none of this: its save dialog asks by itself."""
    if not os.path.exists(path):
        return True
    return messagebox.askyesno(
        CSV_OVERWRITE_Q,
        f"This file already exists:\n{path}\n\nOverwrite it with this "
        f"sweep's rows?", default='no')


def _lan_reachable(resource, timeout=2.0):
    """Quick TCP liveness probe of a TCPIP VISA resource's host, so a missing
    box/cable falls back to USB fast instead of waiting out a long VISA open
    timeout. Probes the port that matches the resource: VXI-11's portmapper
    (111) for an ``INSTR`` resource, the socket port for a ``SOCKET`` one.
    Deliberately NOT the raw command socket (5025) for VXI-11 -- that port is
    single-session and briefly occupying it can stall the following VISA
    open (bench-observed 2026-07-22)."""
    import re
    import socket
    m = re.search(r'TCPIP\d*::([^:]+)(?:::(\d+))?', resource or '')
    if not m:
        return False
    host = m.group(1)
    port = int(m.group(2)) if m.group(2) else 111   # 111 = VXI-11 portmapper
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return True
    except OSError:
        return False


_SPLASH_FONTS = {}


def _splash_font(px):
    """A bold font `px` pixels tall for the preview splash, cached.

    DejaVu is the Linux bench's usual bold face and Arial Bold the Windows
    one. Pillow's own font comes next (sizable since Pillow 10.1), and its
    fixed-size bitmap font last, so the splash still draws, small, on any
    Pillow at all."""
    font = _SPLASH_FONTS.get(px)
    if font is not None:
        return font
    from PIL import ImageFont
    for name in ('DejaVuSans-Bold.ttf', 'arialbd.ttf',
                 'LiberationSans-Bold.ttf'):
        try:
            font = ImageFont.truetype(name, px)
            break
        except OSError:
            continue
    if font is None:
        try:
            font = ImageFont.load_default(size=px)
        except TypeError:
            font = ImageFont.load_default()
    _SPLASH_FONTS[px] = font
    return font


def draw_focus_overlay(img, score):
    """Draw the focus score's area-of-interest circle, its center cross and
    its label on `img` (an RGB PIL image, changed in place); return the
    label's height in pixels, 0 with no label (#400).

    Tol cyan over a black under-stroke, so it reads on a bright picture
    and on a dark one (the live view's reticle wore these colors until
    #476 made it the pre-flight's white on black).
    The label is CAM_FOCUS_LABEL_PX type, about twice its old height, and
    shrinks only when the picture is too narrow for it. `score` None draws
    the circle alone."""
    from PIL import ImageDraw
    draw = ImageDraw.Draw(img)
    tw, th = img.size
    cx, cy = tw // 2, th // 2
    r = int(webcam.FOCUS_AOI_RADIUS_FRAC * min(tw, th))
    for fill, cw, lw in (('#000000', 5, 3),
                         (sldea_liveview.TOL_CYAN, 3, 1)):
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=fill,
                     width=cw)
        draw.line([cx - 6, cy, cx + 6, cy], fill=fill, width=lw)
        draw.line([cx, cy - 6, cx, cy + 6], fill=fill, width=lw)
    if score is None:
        return 0
    label = f"focus {score:.0f}  (higher = sharper)"
    px = CAM_FOCUS_LABEL_PX
    font = _splash_font(px)
    while px > 10 and draw.textlength(label, font=font) > tw - 12:
        px -= 2
        font = _splash_font(px)
    draw.text((6, 4), label, font=font, fill=sldea_liveview.TOL_CYAN,
              stroke_width=2, stroke_fill='#000000')
    box = draw.textbbox((6, 4), label, font=font)
    return box[3] - box[1]


def draw_preview_splash(img, headline, reason, stamp=None):
    """`img` (an RGB PIL image) with a large centered `headline`, the
    `reason` line under it and an optional `stamp` line, in white on a dark
    band across the image. Returns a new image; `img` is not modified.

    The words carry the state, so nothing here depends on color (#375). A
    reason too long for the width is cut short with '...'; the headline
    shrinks to fit instead, because it is the part that must be read."""
    from PIL import Image, ImageDraw
    w, h = img.size
    max_w = max(1, int(w * 0.94))
    measure = ImageDraw.Draw(img)

    def fitted(text, px, shrink):
        font = _splash_font(px)
        if shrink:
            while px > 10 and measure.textlength(text, font=font) > max_w:
                px -= 2
                font = _splash_font(px)
            return text, font
        if measure.textlength(text, font=font) > max_w:
            while len(text) > 1 and measure.textlength(
                    text + '...', font=font) > max_w:
                text = text[:-1]
            text = text.rstrip() + '...'
        return text, font

    head_px = max(16, min(w // 8, h // 4, 96))
    sub_px = max(12, head_px // 3)
    lines = [fitted(headline, head_px, True), fitted(reason, sub_px, False)]
    if stamp:
        lines.append(fitted(stamp, max(11, sub_px * 4 // 5), False))
    boxes = [measure.textbbox((0, 0), t, font=f) for t, f in lines]
    gap = max(6, head_px // 4)
    total = sum(b[3] - b[1] for b in boxes) + gap * (len(lines) - 1)
    top = (h - total) // 2
    band = Image.new('RGBA', img.size, (0, 0, 0, 0))
    ImageDraw.Draw(band).rectangle(
        [0, max(0, top - gap), w, min(h, top + total + gap)],
        fill=(0, 0, 0, 160))
    out = Image.alpha_composite(img.convert('RGBA'), band).convert('RGB')
    draw = ImageDraw.Draw(out)
    y = top
    for (text, font), box in zip(lines, boxes):
        x = (w - (box[2] - box[0])) // 2 - box[0]
        draw.text((x, y - box[1]), text, font=font, fill=(255, 255, 255))
        y += (box[3] - box[1]) + gap
    return out

# Instrument I/O works only on the Linux bench box (pyvisa-py drives the
# USB-TMC boxes via libusb with a udev/blacklist setup that exists only
# there). On Windows/macOS the app still runs: Battery Data and Webcam
# are fully functional, and every instrument tab stays editable so
# presets/bench profiles can be prepared -- only connecting is locked out.
INSTRUMENTS_SUPPORTED = sys.platform.startswith('linux')
NOT_LINUX_SHORT = "Linux bench only -- view/edit (presets OK)"
NOT_LINUX_NOTE = ("Instrument control needs the Linux bench PC "
                  f"(this is {sys.platform}). Battery Data and Webcam are "
                  "fully functional here, and instrument settings can "
                  "still be edited and saved as presets/profiles.")

class InstrumentControlGUI:
    def __init__(self, root, progress=None):
        # `progress` is an optional callable(str) used by the splash screen
        # to report what is being built (tab construction takes ~2.6 s).
        self._progress = progress or (lambda _text: None)
        self.root = root
        # a check mark in every checkbox, not the Linux theme's filled
        # square (#407); before any widget, so all of them get it
        install_check_marks(root)
        self.root.title(f"Lab Instrument Control  —  {version_string()}")
        # A comfortable default, no longer load-bearing. This size used to
        # be the only thing keeping the LCR tab's right-hand column
        # (bias/speed/correction) and the footer version readout on screen
        # (`#26`/`#27`) -- both were clipped at the previous 1000 px and the
        # window was widened rather than the clipping fixed. Both now hold
        # at ANY size: the column scrolls (`#225`) and the version readout
        # is packed first, so shrinking the window costs nothing but room.
        self.root.geometry("1320x800")

        # Menu bar: Tools -> bench profiles + Update Software
        menubar = tk.Menu(self.root)
        tools_menu = tk.Menu(menubar, tearoff=0)
        tools_menu.add_command(label="Save Bench Profile…",
                               command=self.save_bench_profile)
        tools_menu.add_command(label="Load Bench Profile…",
                               command=self.load_bench_profile)
        tools_menu.add_command(label="Delete Bench Profile…",
                               command=self.delete_bench_profile)
        tools_menu.add_separator()
        tools_menu.add_command(label="Save Bench Profile to File…",
                               command=self.export_bench_profile_file)
        tools_menu.add_command(label="Load Bench Profile from File…",
                               command=self.import_bench_profile_file)
        tools_menu.add_separator()
        tools_menu.add_command(
            label="Update Software…",
            command=self.open_update_software,
            state=('normal' if INSTRUMENTS_SUPPORTED else 'disabled'))
        menubar.add_cascade(label="Tools", menu=tools_menu)
        self.root.config(menu=menubar)
        self._updating = False

        # Instrument connections
        self.lcr = None
        self.scope = None
        self.sg = None
        self.psu = None
        self.dmm = None
        self.dmm_live_job = None
        # The DC supply is on a stateful serial link (INST:SEL then query);
        # the live-readout poller and the logging thread both reach it, so
        # every PSU serial op is serialised through this lock.
        self.psu_lock = threading.Lock()
        self.psu_channel_widgets = {}
        self.psu_live_job = None
        # SLDEA test state (host-sequenced staircase runner in a daemon thread)
        self.sldea_vars = {}
        self.sldea_presets = SldeaPresetStore()   # named run configs (`#265`)
        self._sldea_profile = None
        self._sldea_running = False
        self._sldea_stop = False
        # The SG channel a LIVE run has set to DC, from that write until the
        # run has finished; what window close zeroes if the run has not
        # (#460). Never a channel the run has not written.
        self._sldea_sg_dc_ch = None
        # (SG handle, channel, zeroed) once window close has set a LIVE
        # run's marked channel to 0 V AND switched it off (zeroed True), or
        # switched off the channel of a run that had not marked one (zeroed
        # False), each write having gone through. A run whose own zero then
        # fails logs that instead of FAILED TO ZERO (#472). Written and read
        # only under that SG's I/O lock.
        self._sldea_close_zeroed = None
        # Set as window close begins. Only then does a run's own zero take
        # the SG's I/O lock and read that record (#472); a run that ends
        # any other way zeroes exactly as before.
        self._app_closing = False
        # (V_Out, I_Out) scope channels a LIVE run reads, while it runs --
        # their settings and the shared ones are locked (2026-09-24)
        self._sldea_scope_chs = None
        self._sldea_plot = None        # preview geometry, for the run cursor
        self._sldea_elapsed = 0.0      # current run time (worker -> cursor)
        # run-log persistence (D4 2026-08-04): the Tk log dies with the
        # session, but the watchdog-blind alarm / rescale-dialog outcome
        # must survive it. Lines logged before the run dir exists are
        # buffered (_sldea_prelog) and flushed into <run>/run.log.
        self._sldea_runlog = None      # active run.log path, worker-set
        self._sldea_prelog = None      # pre-run-dir line buffer
        # _sldea_log runs on the Tk thread AND the worker; the worker's
        # prelog->runlog swap raced a concurrent append and could silently
        # drop lines. One lock around buffer access + the flush/swap
        # (writes stay best-effort inside it). Review 2026-08-04.
        self._sldea_loglock = threading.Lock()
        # video runs (2026-09-23): the last run's recorder (the Webcam tab
        # stays locked while its reader still holds the camera), and the
        # detached post-run jobs moving recordings into run folders (a LIVE
        # start asks first while one is copying to the share)
        self._sldea_recorder = None
        self._sldea_video_jobs = []
        # The job line (#396): the run whose background video jobs it
        # follows (see _sldea_job_watch), and the Edge Review windows this
        # tab opened, whose Save may start a re-run of the video pass
        self._sldea_job = None
        self._sldea_edge_procs = []
        # The live view (#376): a window that shows frames the run already
        # holds, never the camera itself. A stills-only run hands each
        # still over in ONE attribute (a reference swap in _sldea_capture);
        # the view reads it from a Tk `after` loop (sldea_liveview).
        self._sldea_live_still = None
        self._sldea_live_view = sldea_liveview.LiveView(self)
        self.recording = False
        self.record_thread = None
        # Keys of background instrument operations in flight (issue #40) --
        # guards against double-starting a connect/capture from the UI.
        self._bg_busy = set()
        # True while the scope's own Reconnect is in flight, from just
        # before its handle goes to just after the new one is in place:
        # what a ticked LIVE run waits for while it arms its watchdog, at
        # the arming line or after a baseline cut short (#423). The
        # 'connect' key above is shared by every instrument's connect and
        # is cleared before the done callback sets the handle.
        self._scope_reconnecting = False

        # LCR sweep state (worker thread + thread-safe UI queue)
        self.sweeping = False
        self._sweep_holds_lcr = False   # sweep owns 'lcr-io' (#495)
        self.sweep_thread = None
        self.sweep_queue = queue.Queue()

        # Signal Gen stepped sweep (#65): its own worker and queue, like the
        # LCR sweep's. `_sg_sweep_ch` is the channel it owns, from Start
        # until its last event is drained -- after Stop too, while the
        # worker finishes its write and switches the output off.
        self.sg_sweeping = False
        self._sg_sweep_gen = None
        self._sg_sweep_ch = None
        self.sg_sweep_thread = None
        self.sg_sweep_queue = queue.Queue()

        # Signal-generator state
        self.sg_channel_widgets = {}
        self.sg_presets = SignalGenPresetStore()
        self.bench_profiles = BenchProfileStore()

        # Webcam state (worker thread + thread-safe UI queue, like the sweep)
        self.cam = None
        self.cam_previewing = False
        self.cam_preview_job = None
        self.cam_last_frame = None        # last RGB frame (numpy) for snapshots
        self.cam_last_frame_at = None     # when it was read (splash stamp)
        self.cam_photo = None             # keep a ref so Tk doesn't GC the image
        # The PREVIEW OFF splash (#375): what it says now, as (headline,
        # reason, stamp), or None while live frames show; the image drawn;
        # the key it was drawn for; why the last open failed; and the jobs
        # behind the tab-click start and the reason watch. Plus whether a
        # quiet start is owed for when whatever holds the preview off
        # clears (#393; _cam_resume_if_clear says who owes it).
        self.cam_splash = None
        self.cam_splash_img = None
        self._cam_splash_key = None
        self._cam_open_error = None
        self._cam_autostart_job = None
        self._cam_splash_idle = None
        self._cam_watch_job = None
        self._cam_resume_pending = False
        self.cam_interval_job = None
        self.cam_capture_index = 0
        self.cam_seq_running = False
        self.cam_seq_thread = None
        self.cam_seq_queue = queue.Queue()
        # What the running stepped/timed capture is, recorded at its start
        # for the SLDEA Run interlock: 'sweep' or 'timed', and the SG
        # channel a sweep writes. Never read back from the widgets -- the
        # operator can change those while the sweep runs.
        self._cam_seq_kind = None
        self._cam_seq_ch = None
        # The SG channels whose DC offset a stepped capture has been started
        # on in this session (#521): window close sets them to 0 V before
        # both outputs go off. Tk thread only.
        self._cam_seq_ofst_chs = set()

        # Footer BEFORE the notebook: same packing rule as `#27`, one level
        # up. The packer serves slaves in packing order, so the footer must
        # claim its strip of the cavity before the notebook packs with
        # expand=True -- packed after, it sat pinned at its full-height y
        # and was pushed clean off the bottom at window heights < ~400 px.
        self.build_footer(root)

        # Create notebook (tabbed interface)
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill='both', expand=True, padx=10, pady=10)
        
        # Create tabs (reporting each one; this is the slow part of start-up)
        for slug, label, builder in MANUAL_TABS:
            self._progress(f"Loading {label}...")
            before = set(self.notebook.tabs())
            try:
                getattr(self, builder)()
            except Exception as e:
                # One broken tab (torn pylibs, bad import) must degrade,
                # not kill the whole app before the window even appears
                # (audit 2026-07-25 — startup had no guard at all).
                err = ttk.Frame(self.notebook)
                self.notebook.add(err, text=f"{label} (unavailable)")
                tk.Label(err, fg=uc.TEXT_ALERT, justify='left', wraplength=700,
                         text=f"This tab failed to load:\n\n{e}\n\n"
                              f"The rest of the app keeps working. Try "
                              f"Help → Update Software, or report this."
                         ).pack(padx=20, pady=20, anchor='w')
            else:
                # Tag the tab this builder just added with its stable slug.
                # Done here, once, rather than in nine builders: MANUAL_TABS
                # is then the single place the vocabulary lives. On the
                # except path nothing is tagged, on purpose -- see above.
                for tid in self.notebook.tabs():
                    if tid not in before:
                        self.root.nametowidget(tid).manual_slug = slug

        # Clean up the camera (and any capture loop) on window close.
        self.root.protocol('WM_DELETE_WINDOW', self._on_app_close)

        # Auto-connect on startup (in the background -- issue #40)
        self._progress("Looking for instruments...")
        self.root.after(100, self.auto_connect)

    def tab_widget(self, slug):
        """The tab widget carrying `slug`, or None if it never built.

        Look tabs up through this, never by their display label: a label is
        prose and gets reworded (`#30`), and a label match that stops
        matching fails as a silent no-op.
        """
        for tid in self.notebook.tabs():
            w = self.root.nametowidget(tid)
            if getattr(w, 'manual_slug', None) == slug:
                return w
        return None

    def select_manual_tab(self, slug):
        """Bring the tab named by `slug` to the front. True if it exists."""
        w = self.tab_widget(slug)
        if w is None:
            # Only reachable if that tab failed to build, in which case it
            # already says so on screen -- say it here too rather than
            # doing nothing at all.
            self.status_bar.config(text=f"The {slug} tab is not available")
            return False
        self.notebook.select(w)
        return True

    def build_footer(self, parent):
        """Footer: version readout (right) + status bar (left, stretches).

        The version label is packed FIRST on purpose (`#27`). The packer
        serves slaves in PACKING order, each taking its requested size out
        of what is left of the cavity -- so whoever is packed first is the
        one guaranteed to get its width. With the status bar first, any
        status message wider than the window swallowed the whole footer and
        the version readout vanished: measured at a 500 px window with a
        497 px status line, the readout collapsed from 96 px to 3 px.
        Reversed, the version keeps its width at every window width and the
        (re-settable, non-critical) status text is what truncates instead.

        A method rather than inline so the rule can be tested on its own,
        without building all nine tabs first.
        """
        footer = tk.Frame(parent)
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        self.version_label = tk.Label(footer, text=version_string(), bd=1,
                                      relief=tk.SUNKEN, anchor=tk.E, padx=8)
        self.version_label.pack(side=tk.RIGHT)
        self.status_bar = tk.Label(footer, text="Ready", bd=1,
                                   relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.pack(side=tk.LEFT, fill=tk.X, expand=True)
        return footer

    def _on_app_close(self):
        """Safety shutdown on window close (user request 2026-07-20: the
        sig gen used to keep DRIVING after the app was closed). Best-effort
        per output -- a dead instrument must never block exit."""
        # Stop a running SLDEA test FIRST so its worker sets its SG channel
        # to 0 V and switches it off (a step, not a ramp) before we cut
        # outputs (audit 2026-07-25: close never set _sldea_stop, racing
        # the worker's 10 Hz drive).
        # From here a run's own zero takes the SG's I/O lock and reads this
        # close's record under it (#472, see the zero below).
        self._app_closing = True
        # No launch-check box or held box may open inside this close
        # (#481): the wait below pumps Tk, and a look or a held box falling
        # due there, right after the run's end clears its flag, would open
        # one before the SG outputs go off. Stand them down first (no
        # waits); a failure here must not skip the outputs-off below, and
        # from here sldea_box_after_run opens no box either.
        for stand_down in (sldea_launch_stop, sldea_held_stop):
            try:
                stand_down(self)
            except Exception:
                pass
        # The Signal Gen tab's sweep (#65) stops at its next check. No wait
        # is needed: its writes are made holding the SG's I/O lock, which
        # the outputs-off below takes too, so the OFF lands after any ON.
        self.sg_sweeping = False
        if getattr(self, '_sldea_running', False):
            self._sldea_stop = True
            for _ in range(30):                     # up to ~3 s
                if not self._sldea_running:
                    break
                try:
                    self.root.update()
                except Exception:
                    # a TclError here must not skip the zero and the
                    # outputs-off below: stop waiting and go on to them
                    break
                time.sleep(0.1)
        # A run still flagged now may not have zeroed its channel: the flag
        # clears only in _sldea_finished, which the worker queues at the
        # end of its finally block, after its zeroing attempt. Output off
        # alone would leave the run's last level set for the next Output ON
        # (#460), so zero it first, in the worker's order: offset, then
        # output. A run that did zero gets a second 0 V on a channel still
        # in DC. Only the channel the run set to DC -- OFST in another mode
        # (NOISE) is not bench-verified, and on the other channel it would
        # rewrite the operator's set-up.
        running = getattr(self, '_sldea_running', False)
        run_ch = getattr(self, '_sldea_live_ch', None) if running else None
        # A Webcam stepped capture (#521) zeroes its own channel when it
        # ends, but a close does not wait for it, and its zero may have
        # failed. So every channel whose offset one was started on in this
        # session is set to 0 V here too, before both outputs go off: a
        # level left staged behind an OFF output would come back at the
        # next Output ON. One still running is stopped below; its last
        # level write may be waiting on the SG's I/O lock, so the lock is
        # held from before these writes until the SG session is closed
        # (see below), and a write that lands after the zero lands on a
        # closed session and fails.
        cam_t = getattr(self, 'cam_seq_thread', None)
        cam_sweep = (getattr(self, '_cam_seq_kind', None) == 'sweep'
                     and cam_t is not None and cam_t.is_alive())
        cam_chs = sorted(getattr(self, '_cam_seq_ofst_chs', None) or ())
        try:
            self.cam_seq_running = False
            self.cam_stop_preview()
            if self.cam is not None:
                self.cam.close()
        except Exception:
            pass
        # For a LIVE run still flagged, the SG writes below are made holding
        # the SG's I/O lock (instruments._io_lock, which every SG write
        # takes), and the run's mark is read under it. The close records
        # what it did in _sldea_close_zeroed as (SG handle, channel,
        # zeroed) and keeps the lock until the SG session is closed below
        # (#472), when either:
        # - the run had marked its channel, and the offset AND the
        #   output-off writes on it both went through (zeroed: 0 V, off);
        # - the run had not marked one, so it never switched its channel
        #   on, and the output-off write on that channel went through
        #   (not zeroed: off, offset untouched).
        # Nothing else can then write to this session between those writes
        # and the session close: not the run's start-up writes, not a
        # level, not another thread. A run's zeroing attempt that begins
        # once _app_closing is set reads the record under the same lock,
        # so one that sees it began after the session was closed. An
        # attempt that began before this close reads no record at all and
        # keeps its alarm. When the writes fail, nothing is recorded and
        # the lock is let go right after the outputs-off writes, so the
        # run's own zero still gets the open session. The SCPI sent is
        # unchanged. It cannot deadlock: no thread waits for the Tk thread
        # while it holds an SG I/O lock, and none waits for this lock while
        # it holds another instrument's (this close takes the LCR's and the
        # scope's while it holds it).
        # A running stepped capture (#521) is the other reason to take the
        # lock. With no LIVE run flagged, it is kept until the SG session is
        # closed whatever the writes did, and nothing is recorded. The
        # stepped capture's worker does not wait for the Tk thread while it
        # holds the lock either (its writes and its zero make no Tk call).
        sg_hold = None
        try:
            if self.sg:
                if run_ch is not None or cam_sweep:
                    try:
                        lock = _io_lock(self.sg)
                        lock.acquire()
                        sg_hold = lock
                    except Exception:
                        pass                # write anyway, record nothing
                zero_ch = (getattr(self, '_sldea_sg_dc_ch', None)
                           if running else None)
                offset_ok = False
                off = set()
                # the run's channel first, then the stepped captures'
                zero_chs = ([] if zero_ch is None else [zero_ch]) + [
                    c for c in cam_chs if c != zero_ch]
                for zc in zero_chs:
                    try:
                        self.sg.set_offset(zc, 0.0)
                        if zc == zero_ch:
                            offset_ok = True
                    except Exception:
                        pass
                for ch in (1, 2):
                    try:
                        self.sg.set_output(ch, False)
                        off.add(ch)
                    except Exception:
                        pass
                if zero_ch is not None:
                    done = ((zero_ch, True) if offset_ok and zero_ch in off
                            else None)
                else:
                    done = (run_ch, False) if run_ch in off else None
                if (sg_hold is not None and run_ch is not None
                        and done is not None):
                    self._sldea_close_zeroed = (self.sg,) + done
                elif sg_hold is not None and run_ch is not None:
                    # the run's own zero still gets the open session; a
                    # stepped capture's late write could land too, on a
                    # link whose writes just failed
                    sg_hold.release()
                    sg_hold = None
            if self.lcr:
                try:
                    self.lcr.set_bias_enabled(False)
                except Exception:
                    pass
            # Hand each instrument back to LOCAL and close its link so the
            # front panels work again without a power cycle (pyvisa-py
            # asserts remote on connect). Best-effort: a dead or wedged
            # link must never block exit.
            for inst in (self.lcr, self.scope, self.sg, self.psu, self.dmm):
                if inst is None:
                    continue
                for action in ('go_local', 'close'):
                    fn = getattr(inst, action, None)
                    if fn is not None:
                        try:
                            fn()
                        except Exception:
                            pass
                if inst is self.sg and sg_hold is not None:
                    sg_hold.release()       # the session is closed now
                    sg_hold = None
        finally:
            if sg_hold is not None:
                sg_hold.release()
        self.root.destroy()

    # ---- Background instrument I/O (issue #40) ---------------------------
    # VISA opens and long transfers used to run on the Tk main thread, so a
    # powered-off or slow instrument froze the whole window. _run_bg moves
    # the blocking call to a daemon thread and marshals the completion back
    # onto the main thread; ALL Tk work stays in the `done` callback.

    def _run_bg(self, work, done, busy=None, quiet=False):
        """Run `work` (blocking, NO Tk calls) in a daemon thread, then call
        `done(result, error)` on the Tk main thread. `busy` is an optional
        exclusion key: while an operation with the same key is in flight,
        further requests are refused (with a status-bar note unless `quiet`
        -- periodic pollers pass quiet=True and just skip the tick).
        Returns True if the work was started."""
        if busy is not None:
            if busy in self._bg_busy:
                if not quiet:
                    self.status_bar.config(
                        text=f"Still working on the previous {busy} "
                             "operation...")
                return False
            self._bg_busy.add(busy)
            if busy == 'sg-io':
                # Counted for the Webcam stepped capture (#521): a Signal
                # Gen command started during a sweep sets the panel when it
                # finishes, so the sweep's zero must not draw over it
                self._sg_io_starts = getattr(self, '_sg_io_starts', 0) + 1

        def runner():
            result, error = None, None
            try:
                result = work()
            except Exception as e:
                error = e

            def finish():
                if busy is not None:
                    self._bg_busy.discard(busy)
                done(result, error)
            self.root.after(0, finish)

        threading.Thread(target=runner, daemon=True).start()
        return True

    def _bg_simple(self, work, ok_text, busy, err_title="Error"):
        """_run_bg for fire-and-forget commands: status text on success,
        one error dialog on failure."""
        def done(_result, error):
            if error:
                messagebox.showerror(err_title, str(error))
            else:
                self.status_bar.config(text=ok_text)
        self._run_bg(work, done, busy=busy)

    @staticmethod
    def _preset_note(text):
        """Append 'the share was down, saved locally' to a status message
        when the last write fell back (presets_path)."""
        note = presets_path.fallback_note()
        if not note:
            return text
        presets_path.clear_note()
        return f"{text} -- {note}"

    # ---- Bench profiles (issue #47) --------------------------------------
    # A profile is a widget-level snapshot of the whole bench (LCR, scope,
    # both sig-gen channels). Entry values are stored as their raw strings
    # so Save never fails on a half-typed field; Load writes them back and
    # pushes the config to whichever instruments are connected (outputs
    # are never switched by a profile load).

    def _collect_bench_profile(self):
        scope_channels = {}
        for ch in range(1, 5):
            w = self.channel_widgets[ch]
            scope_channels[ch] = {
                'enable': w['enable'].get(),
                'vscale': w['vscale'].get(),
                'position': w['position'].get(),
                'coupling': w['coupling'].get(),
                'trigger': w['trigger'].get(),
            }
        return {
            'version': 1,
            'lcr': {
                'mode': self.lcr_mode.get(),
                'freq_hz': self.lcr_freq.get(),
                'volt_v': self.lcr_volt.get(),
                'bias_v': self.lcr_bias_volt.get(),
                'bias_on': self.lcr_bias_on.get(),
                'speed': self.lcr_speed.get(),
                'avg': self.lcr_avg.get(),
                'autorange': self.lcr_autorange.get(),
            },
            'scope': {
                'channels': scope_channels,
                'hscale': self.scope_hscale.get(),
                'trig_level': self.scope_trig_level.get(),
                'trig_slope': self.scope_trig_slope.get(),
            },
            'siggen': self._sg_collect_state(),
        }

    def _apply_bench_profile(self, p):
        lcr = p.get('lcr') or {}
        if lcr:
            if lcr.get('mode') in BK894.MODES:
                self.lcr_mode.set(lcr['mode'])
            for key, widget in (('freq_hz', self.lcr_freq),
                                ('volt_v', self.lcr_volt),
                                ('bias_v', self.lcr_bias_volt),
                                ('avg', self.lcr_avg)):
                if lcr.get(key) is not None:
                    self._set_entry(widget, lcr[key])
            if lcr.get('speed') in BK894.APERTURE_SPEEDS:
                self.lcr_speed.set(lcr['speed'])
            self.lcr_bias_on.set(bool(lcr.get('bias_on')))
            self.lcr_autorange.set(bool(lcr.get('autorange', True)))
        scope = p.get('scope') or {}
        chans = scope.get('channels') or {}
        for ch in range(1, 5):
            s = chans.get(str(ch)) or chans.get(ch)   # JSON stringifies keys
            if not s:
                continue
            w = self.channel_widgets[ch]
            w['enable'].set(bool(s.get('enable')))
            w['trigger'].set(bool(s.get('trigger')))
            for key in ('vscale', 'position'):
                if s.get(key) is not None:
                    self._set_entry(w[key], s[key])
            if s.get('coupling'):
                w['coupling'].set(s['coupling'])
        for key, widget in (('hscale', self.scope_hscale),
                            ('trig_level', self.scope_trig_level)):
            if scope.get(key) is not None:
                self._set_entry(widget, scope[key])
        if scope.get('trig_slope'):
            self.scope_trig_slope.set(scope['trig_slope'])
        # Push to whatever is connected; each apply guards itself and runs
        # in the background under its own busy key. A LIVE SLDEA run holds
        # back what it relies on: the SG channel driving the Trek, and the
        # scope's monitor channels, timebase and trigger.
        if self.lcr and lcr:
            self.apply_lcr_config()
        if self.scope and scope:
            self.apply_all_scope_config()
        if p.get('siggen'):
            self._sg_apply_state(p['siggen'])

    def export_bench_profile_file(self):
        """Browse to a file and save the whole current bench setup there."""
        path = filedialog.asksaveasfilename(
            title="Save bench profile to file", defaultextension=".json",
            initialfile="bench_profile.json",
            filetypes=[("Profile files", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            bench_profiles.write_profile_file(path,
                                              self._collect_bench_profile())
        except Exception as e:
            messagebox.showerror("Save to File", str(e))
            return
        self.status_bar.config(text=f"Bench profile saved to file: {path}")

    def import_bench_profile_file(self):
        """Browse to a bench-profile file and apply it to every connected
        instrument (outputs untouched, same as a library load)."""
        path = filedialog.askopenfilename(
            title="Load bench profile from file",
            filetypes=[("Profile files", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            profile = bench_profiles.read_profile_file(path)
        except Exception as e:
            messagebox.showerror("Load from File", str(e))
            return
        self._apply_bench_profile(profile)
        self.status_bar.config(
            text=f"Bench profile loaded from file: {os.path.basename(path)} "
                 "-- pushed to every connected instrument (outputs untouched)")

    def save_bench_profile(self):
        name = simpledialog.askstring("Save Bench Profile",
                                      "Profile name:", parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()
        if name in self.bench_profiles.names() and not messagebox.askyesno(
                "Save Bench Profile", f"Overwrite profile '{name}'?"):
            return
        try:
            self.bench_profiles.save(name, self._collect_bench_profile())
        except Exception as e:
            messagebox.showerror("Save Bench Profile", str(e))
            return
        self.status_bar.config(
            text=self._preset_note(f"Bench profile saved: {name}"))

    def load_bench_profile(self):
        def action(name):
            try:
                profile = self.bench_profiles.load(name)
            except Exception as e:
                messagebox.showerror("Load Bench Profile", str(e))
                return
            self._apply_bench_profile(profile)
            self.status_bar.config(
                text=f"Bench profile '{name}' loaded -- pushed to every "
                     "connected instrument (outputs untouched)")
        self._bench_profile_pick("Load Bench Profile", action)

    def delete_bench_profile(self):
        def action(name):
            if not messagebox.askyesno("Delete Bench Profile",
                                       f"Delete profile '{name}'?"):
                return
            self.bench_profiles.delete(name)
            self.status_bar.config(text=f"Bench profile deleted: {name}")
        self._bench_profile_pick("Delete Bench Profile", action)

    def _bench_profile_pick(self, title, action):
        names = self.bench_profiles.names()
        if not names:
            messagebox.showinfo(title, "No bench profiles saved yet -- use "
                                       "Tools > Save Bench Profile first.")
            return
        win = tk.Toplevel(self.root)
        win.title(title)
        win.transient(self.root)
        win.resizable(False, False)
        ttk.Label(win, text="Profile:").pack(padx=12, pady=(12, 4),
                                             anchor='w')
        var = tk.StringVar(value=names[0])
        ttk.Combobox(win, state='readonly', values=names, textvariable=var,
                     width=30).pack(padx=12, pady=4)
        btns = ttk.Frame(win)
        btns.pack(pady=10)

        def ok():
            win.destroy()
            action(var.get())
        okb = ttk.Button(btns, text="OK", command=ok)
        okb.pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="Cancel",
                   command=win.destroy).pack(side=tk.LEFT, padx=4)
        # keyboard path: a Tk grab blocks only the POINTER — without focus
        # + key bindings a keyboard user was locked out (audit 2026-07-25)
        okb.focus_set()
        win.bind('<Return>', lambda e: ok())
        win.bind('<Escape>', lambda e: win.destroy())
        win.grab_set()

    def auto_connect(self):
        """Connect to all instruments in the background at startup."""
        if not INSTRUMENTS_SUPPORTED:
            for label in (self.lcr_status, self.scope_status,
                          self.sg_status, self.psu_status, self.dmm_status):
                label.config(text=NOT_LINUX_SHORT, fg=uc.TEXT_ALERT)
            self.status_bar.config(
                text="Non-Linux platform: instrument tabs are view/edit "
                     "only; Battery Data and Webcam are fully available")
            return
        for label in (self.lcr_status, self.scope_status, self.sg_status,
                      self.psu_status, self.dmm_status):
            label.config(text="Connecting...", fg=uc.TEXT_ALERT)

        def work():
            # One serial worker on purpose: the drivers share a process-wide
            # pyvisa-py ResourceManager, which is not re-entrant.
            results = {}
            for key, factory in (('lcr', BK894), ('scope', TekMSO24),
                                 ('sg', self._connect_sg),
                                 ('psu', self._connect_psu),
                                 ('dmm', self._connect_dmm)):
                try:
                    results[key] = factory()
                except Exception as e:
                    results[key] = e
            return results

        self._run_bg(work, self._auto_connect_done, busy='connect')

    @staticmethod
    def _connect_sg():
        """Connect the signal generator LAN-first (arb upload is LAN-only),
        USB fallback. Runs in a worker thread -- no Tk here."""
        if SG_LAN_RESOURCE and _lan_reachable(SG_LAN_RESOURCE):
            try:
                return BK4055B(resource=SG_LAN_RESOURCE)
            except Exception:
                pass          # box answered the probe but VISA failed -> USB
        return BK4055B()      # USB auto-discover

    @staticmethod
    def _connect_psu():
        """Connect the BK9174B DC supply over its CP2102 serial port.
        Read-only on connect (*IDN? only -- never changes the output). Runs
        in a worker thread, so no Tk here.

        SCPI_PSU_PORT overrides the port ('/dev/ttyUSB0' default); set it to
        an empty string to keep the GUI off the supply entirely -- useful
        when the box is mid-experiment and must see zero serial traffic."""
        port = os.environ.get('SCPI_PSU_PORT', BK9174B.DEFAULT_PORT)
        if not port:
            raise RuntimeError("PSU auto-connect disabled (SCPI_PSU_PORT empty)")
        return BK9174B(port=port)

    @staticmethod
    def _connect_dmm():
        """Connect the BK5493C DMM over LAN (raw socket, port 45454). Probes
        reachability first so a missing meter never stalls start-up.
        SCPI_DMM_ADDR overrides the IP; empty disables auto-connect."""
        addr = os.environ.get('SCPI_DMM_ADDR', BK5493C.DEFAULT_ADDR)
        if not addr:
            raise RuntimeError("DMM auto-connect disabled (SCPI_DMM_ADDR empty)")
        resource = f'TCPIP0::{addr}::{BK5493C.PORT}::SOCKET'
        if not _lan_reachable(resource):
            raise RuntimeError(f"DMM not reachable at {addr}:{BK5493C.PORT}")
        return BK5493C(addr=addr)

    @staticmethod
    def _transport(inst):
        res = str(getattr(inst, 'resource', ''))
        if res.startswith('TCPIP'):
            return 'LAN'
        if res.startswith('ASRL') or res.startswith('/dev/') \
                or res[:3].upper() == 'COM':
            return 'Serial'
        return 'USB'

    def _auto_connect_done(self, results, error):
        if error:   # work() catches per-instrument; this is belt-and-braces
            self.status_bar.config(text=f"Auto-connect failed: {error}")
            return
        for key, label, sync in (
                ('lcr', self.lcr_status, self.update_lcr_config),
                ('scope', self.scope_status, None),
                ('sg', self.sg_status, self.update_sg_config),
                ('psu', self.psu_status, self._psu_after_connect),
                ('dmm', self.dmm_status, None)):
            inst = results.get(key)
            if isinstance(inst, Exception) or inst is None:
                label.config(text=f"Not connected: {inst}", fg=uc.TEXT_ALERT)
                continue
            setattr(self, key, inst)
            label.config(
                text=f"Connected ({self._transport(inst)}): {inst.idn}",
                fg=uc.TEXT_OK)
            if sync:
                sync()   # reads config; catches its own errors

    def _reconnect(self, key, cls, label, sync=None):
        """Close + reopen one instrument off the UI thread (issue #40)."""
        if not INSTRUMENTS_SUPPORTED:
            messagebox.showinfo("Linux only", NOT_LINUX_NOTE)
            return
        # A LIVE SLDEA run owns the SG: nulling self.sg mid-run used to skip
        # the safety shutdown entirely (audit 2026-07-25, critical C1).
        if key == 'sg' and getattr(self, '_sldea_live_ch', None) is not None:
            self._sg_live_locked(self._sldea_live_ch)
            return
        # ...and so does the Signal Gen tab's sweep: its worker holds the
        # handle, and only it switches its channel OFF at the end (#65)
        if key == 'sg' and self._sg_sweep_locked():
            return
        # One connect at a time, refused BEFORE the handle or the label is
        # touched. _run_bg's own check comes after the lines below, and it
        # was the only one until review 2026-09-24: with another tab's
        # Reconnect in flight, this tab was left with no handle and its
        # label stuck at "Connecting..." until a later Reconnect succeeded.
        # A scope dropped that way mid-run left a LIVE run's breakdown
        # watchdog blind. The note is _run_bg's own, word for word.
        if 'connect' in self._bg_busy:
            self.status_bar.config(
                text="Still working on the previous connect operation...")
            return
        # During a LIVE run the scope asks first (owner's decision
        # 2026-09-24). The run reads self.scope on every monitor tick -- the
        # breakdown watchdog, telemetry, each snapshot's kV/uA -- so closing
        # it leaves the run blind until the new session is up, and until a
        # later Reconnect succeeds if this one fails. Worse in the worker's
        # first seconds: it arms the watchdog only if a scope is there when
        # it gets to it. Reconnect is also how monitoring comes back after a
        # link drop, which is why the scope asks where the SG above is
        # refused. No scope, nothing to lose.
        if (key == 'scope' and self.scope is not None
                and getattr(self, '_sldea_live_ch', None) is not None):
            if not messagebox.askyesno(
                    "Scope in use — LIVE HV run",
                    "A LIVE SLDEA run is reading this scope: its breakdown "
                    "watchdog, telemetry and snapshot kV/µA all come from "
                    "it.\n\nReconnecting closes the scope's session. Until "
                    "a new one is open, the run reads no kV or µA and the "
                    "watchdog cannot trip. If the connect fails, that lasts "
                    "until a Reconnect succeeds. The run keeps going either "
                    "way.\n\nSay Yes only if the scope has stopped "
                    "answering. If it is still answering, or the run "
                    "started only seconds ago (its watchdog is still "
                    "arming), say No: abort the run on the SLDEA tab first, "
                    "then reconnect.\n\nReconnect the scope now?",
                    default='no'):
                return
            # The question ran the event loop, so the checks above are
            # stale: a connect started meanwhile would drop the handle just
            # as before (same check, same note), and the run may be over.
            if 'connect' in self._bg_busy:
                self.status_bar.config(
                    text="Still working on the previous connect operation...")
                return
            if getattr(self, '_sldea_live_ch', None) is not None:
                self._sldea_log("⚠ scope Reconnect during the LIVE run "
                                "(confirmed) — no kV/µA readings until its "
                                "new session is open")
        old = getattr(self, key)
        # The scope's Reconnect is marked in flight BEFORE its handle goes
        # (#423): a ticked LIVE run that is arming its watchdog meanwhile
        # waits for it at 0 V. At its arming line it reads the handle and
        # then this mark, so a handle it finds gone always comes with the
        # mark already set; a baseline cut short reads the mark alone.
        # done() clears the mark only after the new handle is in place,
        # and the waiting run reads the mark and then the handle, so a
        # cleared mark means the handle it reads next is the Reconnect's
        # outcome. Plain attribute writes on this thread and
        # reads on the worker's, as for the handle itself.
        if key == 'scope':
            self._scope_reconnecting = True
        setattr(self, key, None)   # nothing may use the handle meanwhile
        label.config(text="Connecting...", fg=uc.TEXT_ALERT)

        def work():
            if old:
                try:
                    old.close()
                except Exception:
                    pass
            return cls()

        def done(inst, error):
            if not error:
                setattr(self, key, inst)
            if key == 'scope':
                self._scope_reconnecting = False   # after the handle
            if error:
                label.config(text=f"Error: {error}", fg=uc.TEXT_ALERT)
                messagebox.showerror("Connection Error", str(error))
                return
            label.config(
                text=f"Connected ({self._transport(inst)}): {inst.idn}",
                fg=uc.TEXT_OK)
            if sync:
                sync()

        if not self._run_bg(work, done, busy='connect') and key == 'scope':
            self._scope_reconnecting = False       # never started
    
    # ---- Usage Tips (#480) ----------------------------------------------
    # Each instrument tab's "Show Usage Tips" button opens its page in a
    # window of its own: resizable, scrolled and modeless, one per tab
    # (ui_widgets.show_tips). Until #480 these were messagebox.showinfo
    # strings, which the native Windows box could neither grow nor scroll.
    # The words are usage_tips.PAGES, keyed by the tab's slug.

    def _show_usage_tips(self, slug):
        """Open tab `slug`'s Usage Tips window, or raise it if it is open."""
        return show_tips(self.root, slug, usage_tips.PAGES[slug])

    def show_lcr_tips(self):
        return self._show_usage_tips('lcr')

    def show_scope_tips(self):
        return self._show_usage_tips('scope')

    def show_sg_tips(self):
        return self._show_usage_tips('siggen')

    def show_logging_tips(self):
        return self._show_usage_tips('logging')

    def create_lcr_tab(self):
        """Create LCR meter control tab"""
        _tab = ScrollableTab(self.notebook)
        self.notebook.add(_tab, text="LCR Meter (BK 894)")
        lcr_frame = _tab.body
        
        # Connection status
        status_frame = ttk.LabelFrame(lcr_frame, text="Connection", padding=10)
        status_frame.pack(fill='x', padx=10, pady=10)
        
        self.lcr_status = tk.Label(status_frame, text="Not connected", fg=uc.TEXT_ALERT)
        self.lcr_status.pack(side=tk.LEFT)
        
        ttk.Button(status_frame, text="Reconnect", command=self.reconnect_lcr).pack(side=tk.RIGHT)
        
        # Configuration
        config_frame = ttk.LabelFrame(lcr_frame, text="Configuration", padding=10)
        config_frame.pack(fill='x', padx=10, pady=10)
        
        # Measurement mode
        ttk.Label(config_frame, text="Mode:").grid(row=0, column=0, sticky='w', pady=5)
        self.lcr_mode = ttk.Combobox(config_frame, width=20, state='readonly')
        self.lcr_mode.grid(row=0, column=1, padx=10, pady=5)
        self.lcr_mode['values'] = list(BK894.MODES.keys())
        self.lcr_mode.set('CPD')
        add_tooltip(self.lcr_mode,
                    "Measurement pair (primary + secondary):\n"
                    + "\n".join(f"  {k}: {v}"
                                 for k, v in BK894.MODES.items())
                    + "\nCP/LP = parallel model (small C / large L);"
                    " CS/LS = series model (large C / low impedance).")
        
        # Frequency
        ttk.Label(config_frame, text="Frequency (Hz):").grid(row=1, column=0, sticky='w', pady=5)
        self.lcr_freq = ttk.Entry(config_frame, width=20)
        self.lcr_freq.grid(row=1, column=1, padx=10, pady=5)
        self.lcr_freq.insert(0, "1000")
        add_tooltip(self.lcr_freq,
                    "AC test frequency, 20 Hz to 500 kHz. 1 kHz is the "
                    "standard capacitor test; use 100 Hz for electrolytics.")
        
        # Voltage
        ttk.Label(config_frame, text="Voltage (V):").grid(row=2, column=0, sticky='w', pady=5)
        self.lcr_volt = ttk.Entry(config_frame, width=20)
        self.lcr_volt.grid(row=2, column=1, padx=10, pady=5)
        self.lcr_volt.insert(0, "1.0")
        add_tooltip(self.lcr_volt,
                    "AC test level, 0.01 to 2.0 V. 1.0 V is standard; a "
                    "level outside that stops Apply with a Configuration "
                    "Error.")

        # Bias / aperture / range / correction (issue #44) -- laid out to
        # the RIGHT of mode/freq/volt so the tab gets no taller (issue #26).
        ttk.Label(config_frame, text="DC Bias (V):").grid(
            row=0, column=2, sticky='e', padx=(24, 0))
        self.lcr_bias_volt = ttk.Entry(config_frame, width=8)
        self.lcr_bias_volt.grid(row=0, column=3, padx=6, sticky='w')
        self.lcr_bias_volt.insert(0, "0.0")
        add_tooltip(self.lcr_bias_volt,
                    "Steady DC voltage held across the DUT during the AC "
                    "test (for C-vs-bias curves). Takes effect only while "
                    "'Bias ON' is ticked, pushed on Apply.")
        self.lcr_bias_on = tk.BooleanVar(value=False)
        add_tooltip(ttk.Checkbutton(config_frame, text="Bias ON",
                                    variable=self.lcr_bias_on),
                    "Switch the internal DC bias source on/off "
                    "(applied on Apply Configuration).").grid(
            row=0, column=4, columnspan=2, sticky='w')

        ttk.Label(config_frame, text="Speed:").grid(
            row=1, column=2, sticky='e', padx=(24, 0))
        self.lcr_speed = ttk.Combobox(config_frame, width=6, state='readonly',
                                      values=list(BK894.APERTURE_SPEEDS))
        self.lcr_speed.set('MED')
        self.lcr_speed.grid(row=1, column=3, padx=6, sticky='w')
        add_tooltip(self.lcr_speed,
                    "Measurement aperture (integration time per reading): "
                    "SLOW = most accurate, quietest D readings; FAST = "
                    "quickest updates; MED is the everyday default.")
        ttk.Label(config_frame, text="Avg:").grid(row=1, column=4, sticky='e')
        self.lcr_avg = ttk.Entry(config_frame, width=5)
        self.lcr_avg.grid(row=1, column=5, padx=4, sticky='w')
        self.lcr_avg.insert(0, "1")
        add_tooltip(self.lcr_avg,
                    "Instrument-side averaging: the meter averages this "
                    "many raw measurements (1-256) into each reported "
                    "reading. Higher = smoother but slower.")

        self.lcr_autorange = tk.BooleanVar(value=True)
        add_tooltip(ttk.Checkbutton(config_frame, text="Auto range",
                                    variable=self.lcr_autorange),
                    "ON: the meter picks its range automatically. Turn OFF "
                    "to hold the current range during sweeps on a fixed "
                    "DUT (no mid-sweep range-change glitches).").grid(
            row=2, column=2, columnspan=2, sticky='w', padx=(24, 0))
        add_tooltip(
            ttk.Button(config_frame, text="Open Correction...",
                       command=lambda: self.lcr_run_correction('open')),
            "Fixture de-embedding: with NOTHING connected, sweep every "
            "test frequency and subtract the fixture's stray capacitance "
            "from all future readings. Takes tens of seconds.").grid(
            row=2, column=4, padx=2)
        add_tooltip(
            ttk.Button(config_frame, text="Short Correction...",
                       command=lambda: self.lcr_run_correction('short')),
            "Fixture de-embedding: with the terminals SHORTED, sweep and "
            "subtract lead resistance/inductance. Takes tens of "
            "seconds.").grid(
            row=2, column=5, padx=2)

        # Apply button
        ttk.Button(config_frame, text="Apply Configuration",
                   command=self.apply_lcr_config).grid(row=3, column=0, columnspan=2, pady=10)
        self.lcr_corr_label = ttk.Label(config_frame, text="Correction: --")
        self.lcr_corr_label.grid(row=3, column=2, columnspan=4, sticky='w',
                                 padx=(24, 0))
        
        # Measurement display
        meas_frame = ttk.LabelFrame(lcr_frame, text="Current Measurement", padding=10)
        meas_frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        self.lcr_primary_label = tk.Label(meas_frame, text="Primary: --", font=("Arial", 16))
        self.lcr_primary_label.pack(pady=10)
        
        self.lcr_secondary_label = tk.Label(meas_frame, text="Secondary: --", font=("Arial", 16))
        self.lcr_secondary_label.pack(pady=10)
        
        self.lcr_status_label = tk.Label(meas_frame, text="Status: --")
        self.lcr_status_label.pack(pady=5)
        
        # Control buttons
        button_frame = ttk.Frame(meas_frame)
        button_frame.pack(pady=10)
        
        ttk.Button(button_frame, text="Single Measurement", 
                   command=self.lcr_single_measurement).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Start Continuous", 
                   command=self.lcr_start_continuous).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Stop",
                   command=self.lcr_stop_continuous).pack(side=tk.LEFT, padx=5)

        # Sweep section (freq × voltage × dwell)
        self._create_lcr_sweep_section(lcr_frame)

        # Tips button at bottom
        tips_frame = ttk.Frame(lcr_frame)
        tips_frame.pack(side=tk.BOTTOM, fill='x', padx=10, pady=5)
        ttk.Button(tips_frame, text="📖 Show Usage Tips",
                   command=self.show_lcr_tips).pack(side=tk.RIGHT)

        self.lcr_continuous = False
        # Mode the instrument is actually in (set on Apply / read-back);
        # readouts are labeled by THIS, not the dropdown (issue #38).
        self.lcr_applied_mode = None

    # ---- LCR Sweep ------------------------------------------------------

    def _create_lcr_sweep_section(self, parent):
        """Build the Sweep section on the LCR tab.

        Layout: Frequency axis box and Voltage axis box side by side,
        then sweep-wide options (order, dwell, samples, inter-sample
        delay), output path, Start/Stop, progress bar, status line.
        """
        sweep_frame = ttk.LabelFrame(parent, text="Sweep (freq × voltage × dwell)", padding=10)
        sweep_frame.pack(fill='x', padx=10, pady=10)
        sweep_frame.columnconfigure(0, weight=1)
        sweep_frame.columnconfigure(1, weight=1)

        # Frequency axis
        self._build_sweep_axis(
            sweep_frame, axis='freq', title="Frequency axis",
            unit='Hz', default_start='100', default_stop='100000',
            default_points='11', default_scale='log',
            default_list='100, 1000, 10000, 100000', column=0,
        )

        # Voltage axis
        self._build_sweep_axis(
            sweep_frame, axis='volt', title="Voltage axis",
            unit='V', default_start='0.1', default_stop='1.0',
            default_points='5', default_scale='linear',
            default_list='0.1, 0.5, 1.0', column=1,
        )

        # Sweep-wide options
        opts = ttk.Frame(sweep_frame)
        opts.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(10, 4))

        ttk.Label(opts, text="Order:").grid(row=0, column=0, sticky='w')
        self.sw_order = ttk.Combobox(opts, width=24, state='readonly',
                                     values=['Freq outer, V inner',
                                             'V outer, Freq inner'])
        self.sw_order.set('Freq outer, V inner')
        self.sw_order.grid(row=0, column=1, padx=(4, 16))

        ttk.Label(opts, text="Dwell (s):").grid(row=0, column=2, sticky='w')
        self.sw_dwell = ttk.Entry(opts, width=8)
        self.sw_dwell.insert(0, '0.5')
        self.sw_dwell.grid(row=0, column=3, padx=(4, 16))

        ttk.Label(opts, text="Samples/point:").grid(row=0, column=4, sticky='w')
        self.sw_samples = ttk.Entry(opts, width=6)
        self.sw_samples.insert(0, '5')
        self.sw_samples.grid(row=0, column=5, padx=(4, 16))

        ttk.Label(opts, text="Inter-sample (s):").grid(row=0, column=6, sticky='w')
        self.sw_isd = ttk.Entry(opts, width=8)
        self.sw_isd.insert(0, '0.05')
        self.sw_isd.grid(row=0, column=7, padx=(4, 0))

        # Output path
        out = ttk.Frame(sweep_frame)
        out.grid(row=2, column=0, columnspan=2, sticky='ew', pady=4)
        out.columnconfigure(1, weight=1)
        ttk.Label(out, text="Output CSV:").grid(row=0, column=0, sticky='w')
        self.sw_output = tk.StringVar()
        ttk.Entry(out, textvariable=self.sw_output).grid(row=0, column=1, sticky='ew', padx=4)
        ttk.Button(out, text="Browse...", command=self._browse_sweep_output).grid(row=0, column=2)
        ttk.Label(out, text="(blank → <log dir>/sweep_<timestamp>.csv)",
                  foreground=MUTED).grid(row=1, column=1, sticky='w', padx=4)

        # Controls + progress
        ctrl = ttk.Frame(sweep_frame)
        ctrl.grid(row=3, column=0, columnspan=2, sticky='ew', pady=(8, 0))
        ctrl.columnconfigure(2, weight=1)
        self.sw_start_btn = ttk.Button(ctrl, text="Start Sweep", command=self.lcr_start_sweep)
        self.sw_start_btn.grid(row=0, column=0, padx=(0, 6))
        self.sw_stop_btn = ttk.Button(ctrl, text="Stop", command=self.lcr_stop_sweep, state='disabled')
        self.sw_stop_btn.grid(row=0, column=1, padx=(0, 12))
        self.sw_progress = ttk.Progressbar(ctrl, mode='determinate')
        self.sw_progress.grid(row=0, column=2, sticky='ew')

        self.sw_status = ttk.Label(sweep_frame, text="Idle.", foreground=MUTED)
        self.sw_status.grid(row=4, column=0, columnspan=2, sticky='w', pady=(4, 0))

        self._update_sweep_mode_state('freq')
        self._update_sweep_mode_state('volt')

    def _build_sweep_axis(self, parent, axis, title, unit, default_start, default_stop,
                          default_points, default_scale, default_list, column):
        """Build one axis (freq or volt) sub-LabelFrame inside the sweep frame."""
        box = ttk.LabelFrame(parent, text=title, padding=8)
        box.grid(row=0, column=column, sticky='nsew', padx=4)
        box.columnconfigure(1, weight=1)
        box.columnconfigure(3, weight=1)

        mode_var = tk.StringVar(value='range')
        scale_var = tk.StringVar(value=default_scale)
        list_var = tk.StringVar(value=default_list)
        # Trace so the enabled/disabled state follows mode_var no matter how
        # it changes (radio click, programmatic set, future load-config, etc.).
        mode_var.trace_add('write', lambda *_a, ax=axis: self._update_sweep_mode_state(ax))

        radios = [ttk.Radiobutton(box, text="Range", variable=mode_var,
                                  value='range'),
                  ttk.Radiobutton(box, text="List", variable=mode_var,
                                  value='list')]
        radios[0].grid(row=0, column=0, sticky='w')
        radios[1].grid(row=0, column=1, sticky='w')

        ttk.Label(box, text=f"Start ({unit}):").grid(row=1, column=0, sticky='w', pady=2)
        start_entry = ttk.Entry(box, width=12)
        start_entry.insert(0, default_start)
        start_entry.grid(row=1, column=1, sticky='ew', padx=(4, 12), pady=2)

        ttk.Label(box, text=f"Stop ({unit}):").grid(row=1, column=2, sticky='w', pady=2)
        stop_entry = ttk.Entry(box, width=12)
        stop_entry.insert(0, default_stop)
        stop_entry.grid(row=1, column=3, sticky='ew', padx=(4, 0), pady=2)

        ttk.Label(box, text="Points:").grid(row=2, column=0, sticky='w', pady=2)
        points_entry = ttk.Entry(box, width=12)
        points_entry.insert(0, default_points)
        points_entry.grid(row=2, column=1, sticky='ew', padx=(4, 12), pady=2)

        ttk.Label(box, text="Scale:").grid(row=2, column=2, sticky='w', pady=2)
        scale_combo = ttk.Combobox(box, width=10, state='readonly',
                                   values=['linear', 'log'], textvariable=scale_var)
        scale_combo.grid(row=2, column=3, sticky='ew', padx=(4, 0), pady=2)

        ttk.Label(box, text=f"List ({unit}):").grid(row=3, column=0, sticky='w', pady=2)
        list_entry = ttk.Entry(box, textvariable=list_var)
        list_entry.grid(row=3, column=1, columnspan=3, sticky='ew', padx=(4, 0), pady=2)

        # Store handles under axis prefix
        setattr(self, f'sw_{axis}_mode', mode_var)
        setattr(self, f'sw_{axis}_scale', scale_var)
        setattr(self, f'sw_{axis}_list_var', list_var)
        setattr(self, f'sw_{axis}_range_widgets', [start_entry, stop_entry, points_entry, scale_combo])
        setattr(self, f'sw_{axis}_list_widget', list_entry)
        setattr(self, f'sw_{axis}_radios', radios)
        setattr(self, f'sw_{axis}_start_entry', start_entry)
        setattr(self, f'sw_{axis}_stop_entry', stop_entry)
        setattr(self, f'sw_{axis}_points_entry', points_entry)

    def _update_sweep_mode_state(self, axis):
        """Grey out the inactive set of inputs for the given axis."""
        mode = getattr(self, f'sw_{axis}_mode').get()
        range_widgets = getattr(self, f'sw_{axis}_range_widgets')
        list_widget = getattr(self, f'sw_{axis}_list_widget')
        if mode == 'range':
            for w in range_widgets:
                w.configure(state='normal' if not isinstance(w, ttk.Combobox) else 'readonly')
            list_widget.configure(state='disabled')
        else:
            for w in range_widgets:
                w.configure(state='disabled')
            list_widget.configure(state='normal')

    def _browse_sweep_output(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile=f"sweep_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        )
        if path:
            self.sw_output.set(path)

    def _default_sweep_path(self):
        log_dir = self.log_dir.get() if hasattr(self, 'log_dir') else './logs'
        return new_csv_path(log_dir, 'sweep')

    def _parse_sweep_axis(self, axis, vmin, vmax, name):
        """Return a list[float] for the given axis, validated against [vmin, vmax].

        Widget reader only: the planning maths lives in `sweep_plan.plan_axis`
        so it can be tested headlessly and reused by the signal-generator
        sweep of `#65`. Raises ValueError, which callers show in a messagebox.
        """
        return sweep_plan.plan_axis(
            getattr(self, f'sw_{axis}_mode').get(),
            list_text=getattr(self, f'sw_{axis}_list_var').get(),
            start=getattr(self, f'sw_{axis}_start_entry').get(),
            stop=getattr(self, f'sw_{axis}_stop_entry').get(),
            points=getattr(self, f'sw_{axis}_points_entry').get(),
            scale=getattr(self, f'sw_{axis}_scale').get(),
            vmin=vmin, vmax=vmax, name=name)

    def _set_sweep_ui_state(self, running):
        """Enable/disable sweep controls while a sweep is in progress."""
        state = 'disabled' if running else 'normal'
        # Lock the per-axis inputs (re-running _update_sweep_mode_state will
        # restore proper enabled set when running=False).
        for axis in ('freq', 'volt'):
            for w in getattr(self, f'sw_{axis}_range_widgets'):
                w.configure(state='disabled')
            getattr(self, f'sw_{axis}_list_widget').configure(state='disabled')
        self.sw_dwell.configure(state=state)
        self.sw_samples.configure(state=state)
        self.sw_isd.configure(state=state)
        self.sw_order.configure(state='disabled' if running else 'readonly')
        self.sw_start_btn.configure(state='disabled' if running else 'normal')
        self.sw_stop_btn.configure(state='normal' if running else 'disabled')
        if not running:
            self._update_sweep_mode_state('freq')
            self._update_sweep_mode_state('volt')

    def lcr_start_sweep(self):
        if not self.lcr:
            messagebox.showerror("Error", "LCR meter not connected")
            return
        if self.sweeping:
            return
        # A typed file that exists is asked about first, so a No changes
        # nothing (not even the continuous poll). A blank field gets a new
        # file at each Start, made just before the claim and never written
        # back into the field.
        typed = self.sw_output.get().strip()
        if typed and not csv_overwrite_ok(typed):
            return
        # The 200 ms continuous poller shares the LCR session; running both
        # interleaved write/read pairs on one wire (audit 2026-07-25).
        self.lcr_stop_continuous()
        try:
            freqs = self._parse_sweep_axis('freq', 20, 500000, 'Frequency')
            volts = self._parse_sweep_axis('volt', 0.01, 2.0, 'Voltage')
            dwell = float(self.sw_dwell.get())
            n_samples = int(self.sw_samples.get())
            isd = float(self.sw_isd.get())
            if dwell < 0 or isd < 0:
                raise ValueError("Dwell and inter-sample delay must be ≥ 0")
            if n_samples < 1:
                raise ValueError("Samples per point must be ≥ 1")
        except ValueError as e:
            messagebox.showerror("Invalid sweep parameters", str(e))
            return

        mode = self.lcr_mode.get()
        order = self.sw_order.get()

        total_samples = len(freqs) * len(volts) * n_samples
        # Crude estimate so user can sanity-check: per-sample ~0.2s + dwell once per point.
        est_seconds = total_samples * 0.2 + len(freqs) * len(volts) * dwell + total_samples * isd
        if est_seconds > 300:
            mins = est_seconds / 60.0
            if not messagebox.askyesno("Long sweep",
                                       f"Estimated run time: ~{mins:.1f} min "
                                       f"({total_samples} samples). Continue?"):
                return

        # The sweep holds the LCR's busy key for its whole run, so Apply,
        # Single and the config sync are refused instead of talking to the
        # meter between its samples (#495). The key is let go only when the
        # worker's last event is drained, so a Start right after Stop waits
        # for the old worker to finish its sample. Claimed after the dialog
        # above, which a config sync could otherwise slip in behind.
        if self._bg_busy & {'lcr-io', 'lcr-corr'}:
            self.sw_status.config(
                text="LCR still busy (a read, Apply, correction or the "
                     "previous sweep) -- press Start Sweep again in a moment",
                foreground=uc.TEXT_ALERT)
            return
        try:
            out_path = typed or self._default_sweep_path()
        except OSError as e:
            messagebox.showerror("Sweep error", f"Could not make the log "
                                                f"folder for the CSV: {e}")
            return
        self._bg_busy.add('lcr-io')
        self._sweep_holds_lcr = True
        self.sweeping = True
        # generation token: Stop→Start used to revive the old sweep worker
        self._sweep_gen = object()
        self._set_sweep_ui_state(running=True)
        self.sw_progress.configure(maximum=total_samples, value=0)
        self.sw_status.config(text=f"Starting sweep: {len(freqs)} freqs × {len(volts)} V × "
                                   f"{n_samples} samples → {out_path}", foreground='black')
        self.status_bar.config(text="LCR sweep running...")

        # Drain the queue in case anything stale is in there from a previous run.
        while not self.sweep_queue.empty():
            try:
                self.sweep_queue.get_nowait()
            except queue.Empty:
                break

        self.sweep_thread = threading.Thread(
            target=self._lcr_sweep_worker,
            args=(freqs, volts, mode, order, dwell, n_samples, isd, out_path,
                  total_samples, self._sweep_gen),
            daemon=True,
        )
        self.sweep_thread.start()
        self.root.after(50, self._drain_sweep_queue)

    def lcr_stop_sweep(self):
        if self.sweeping:
            self.sweeping = False
            self._sweep_gen = object()   # retire the worker unconditionally
            self.sw_status.config(text="Stop requested — finishing current sample...",
                                  foreground=uc.TEXT_ALERT)

    def _interruptible_sleep(self, seconds, chunk=0.05, alive=None):
        """Sleep in small chunks so cancellation stays snappy."""
        end = time.monotonic() + seconds
        while (alive() if alive is not None else self.sweeping):
            remaining = end - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(chunk, remaining))

    def _lcr_sweep_worker(self, freqs, volts, mode, order, dwell, n_samples, isd,
                          out_path, total_samples, tok=None):
        """Background thread: run the sweep, write CSV, push events onto sweep_queue.

        Worker NEVER touches Tk directly — all UI changes go through the queue,
        which is drained on the main thread by _drain_sweep_queue. Calling
        root.after() from a worker thread is not safe in tkinter and crashes
        with "main thread is not in main loop".

        `tok` is this run's generation token: Stop→Start within one dwell
        used to REVIVE the old worker alongside the new one (audit
        2026-07-25).
        """
        alive = (lambda: self.sweeping and self._sweep_gen is tok) \
            if tok is not None else (lambda: self.sweeping)
        sample_count = 0
        # measure() retries once after a read raises (#503); the done
        # message says how many reads this run retried.
        recovered0 = getattr(self.lcr, 'recovered', 0)
        try:
            # Realign first: a reply left over from earlier traffic (a
            # timed-out query) would put every sample one reading behind,
            # silently once the stale reply is itself a :FETC? answer (#495).
            self.lcr._drain()
            self.lcr.set_mode(mode)
            if order == 'Freq outer, V inner':
                outer_vals, inner_vals = freqs, volts
                outer_setter, inner_setter = self.lcr.set_frequency, self.lcr.set_voltage
            else:
                outer_vals, inner_vals = volts, freqs
                outer_setter, inner_setter = self.lcr.set_voltage, self.lcr.set_frequency

            with open(out_path, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['Timestamp', 'Mode', 'Frequency (Hz)', 'Voltage (V)',
                                 'Sample Index', 'Primary', 'Secondary', 'Status'])

                for outer_val in outer_vals:
                    if not alive():
                        break
                    outer_setter(outer_val)
                    for inner_val in inner_vals:
                        if not alive():
                            break
                        inner_setter(inner_val)
                        if order == 'Freq outer, V inner':
                            freq_val, volt_val = outer_val, inner_val
                        else:
                            volt_val, freq_val = outer_val, inner_val

                        if dwell > 0:
                            self._interruptible_sleep(dwell, alive=alive)
                        if not alive():
                            break

                        for s in range(n_samples):
                            if not alive():
                                break
                            primary, secondary, status = self.lcr.measure()
                            ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
                            writer.writerow([ts, mode, freq_val, volt_val, s + 1,
                                             primary, secondary, status])
                            f.flush()
                            sample_count += 1
                            self.sweep_queue.put(('progress', sample_count, total_samples,
                                                  freq_val, volt_val, s + 1, n_samples))
                            if isd > 0 and s < n_samples - 1 and alive():
                                self._interruptible_sleep(isd, alive=alive)
        except Exception as e:
            # The type names the layer: pyvisa-py raises "[Errno 32] Pipe
            # error" as a ValueError from a write and a USBError from a
            # read, and the bare text hid which (#503).
            self.sweep_queue.put(('error', f"{type(e).__name__}: {e}",
                                  out_path, sample_count))
            return

        cancelled = not self.sweeping
        retried = getattr(self.lcr, 'recovered', 0) - recovered0
        self.sweep_queue.put(('done', out_path, sample_count, total_samples, cancelled,
                              retried, getattr(self.lcr, 'last_recovered', None)))

    def _drain_sweep_queue(self):
        """Main-thread poller: drain events from the worker and update UI."""
        final = False
        try:
            while True:
                event = self.sweep_queue.get_nowait()
                kind = event[0]
                if kind == 'progress':
                    _, count, total, freq, volt, sample, n_samples = event
                    self.sw_progress.configure(value=count)
                    self.sw_status.config(
                        text=f"{count}/{total} samples — {freq:g} Hz, {volt:g} V, "
                             f"sample {sample}/{n_samples}",
                        foreground='black',
                    )
                elif kind == 'done':
                    _, out_path, written, total, cancelled, retried, last = event
                    self._sweep_finished_ui(out_path, written, total, cancelled,
                                            retried, last)
                    final = True
                elif kind == 'error':
                    _, err, out_path, written = event
                    self._sweep_failed_ui(err, out_path, written)
                    final = True
        except queue.Empty:
            pass
        if not final:
            self.root.after(50, self._drain_sweep_queue)

    def _sweep_release_lcr(self):
        """Let go of the LCR busy key the sweep took at Start (#495)."""
        if getattr(self, '_sweep_holds_lcr', False):
            self._bg_busy.discard('lcr-io')
            self._sweep_holds_lcr = False

    def _sweep_finished_ui(self, out_path, samples_written, total_samples, cancelled,
                           retried=0, last=None):
        self.sweeping = False
        self._sweep_release_lcr()
        self._set_sweep_ui_state(running=False)
        if cancelled:
            msg = (f"Sweep cancelled after {samples_written}/{total_samples} samples. "
                   f"Partial data: {out_path}")
        else:
            msg = f"Sweep complete: {samples_written} samples written to {out_path}"
        if retried:
            # A retried read is a good reading, but a meter that needs
            # retries is worth knowing about (#503).
            msg += (f". {retried} read{'s' if retried != 1 else ''} retried "
                    f"after a failed query (last: {last})")
        self.sw_status.config(text=msg, foreground=uc.TEXT_ALERT if cancelled
                              else uc.TEXT_OK)
        self.status_bar.config(text=msg)

    def _sweep_failed_ui(self, err, out_path, samples_written):
        self.sweeping = False
        self._sweep_release_lcr()
        self._set_sweep_ui_state(running=False)
        self.sw_status.config(text=f"Sweep failed after {samples_written} samples: {err}",
                              foreground=uc.TEXT_ALERT)
        self.status_bar.config(text=f"Sweep failed: {err}")
        messagebox.showerror("Sweep error", f"{err}\n\nPartial CSV (if any): {out_path}")

    # ---- Software update (git pull + redeploy to the shared drive) ---------
    def _find_update_script(self):
        """Locate update_software.sh (deployed beside the app on the share)."""
        here = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.normpath(os.path.join(here, os.pardir, 'update_software.sh')),
            '/mnt/shareDrive/_software/update_software.sh',
        ]
        for path in candidates:
            if os.path.isfile(path):
                return path
        return None

    def open_update_software(self):
        """Pull the latest code and redeploy to the shared drive, then offer to
        restart. Runs update_software.sh in a worker thread; output is streamed
        to a dialog (queue-marshalled, never touching Tk off the main thread)."""
        if self._updating:
            return
        # Refused up front during an SLDEA run (owner, 2026-09-24): its
        # Restart would be refused until the run ends anyway, and the update
        # copies onto the shared drive runs save to. See _sldea_run_blocks.
        if self._sldea_run_blocks('update'):
            return
        if self._sg_sweep_blocks('update'):
            return
        if cam_sweep_blocks(self, 'update'):
            return
        script = self._find_update_script()
        if not script:
            messagebox.showerror(
                "Update Software",
                "Could not find update_software.sh.\n\nExpected it on the shared "
                "drive at /mnt/shareDrive/_software/update_software.sh.")
            return
        if not messagebox.askyesno(
                "Update Software",
                "This pulls the latest code from GitHub, redeploys it to the "
                "shared drive for all users, then offers to restart.\n\nContinue?"):
            return

        win = tk.Toplevel(self.root)
        win.title("Update Software")
        win.geometry("720x430")
        win.transient(self.root)
        # Closing mid-update is allowed: the drain loop below survives the
        # destroyed widgets and clears _updating at the end. It used to die
        # on the first TclError and latch _updating forever, silently
        # killing the menu item for the session (audit 2026-07-25).
        win.protocol('WM_DELETE_WINDOW', win.destroy)
        txt = scrolledtext.ScrolledText(win, wrap='word', font='TkFixedFont')
        txt.pack(fill='both', expand=True, padx=8, pady=(8, 4))
        txt.configure(state='disabled')
        btns = tk.Frame(win)
        btns.pack(fill='x', padx=8, pady=(0, 8))
        close_btn = tk.Button(btns, text="Close", command=win.destroy, state='disabled')
        close_btn.pack(side='right')
        # The run check happens on the click, not here: a run can be started
        # while this dialog is open.
        restart_btn = tk.Button(btns, text="Restart now",
                                command=lambda: self._restart_app(parent=win),
                                state='disabled')
        restart_btn.pack(side='right', padx=(0, 6))

        q = queue.Queue()
        self._updating = True
        self.status_bar.config(text="Updating software…")
        self._append_update_text(txt, f"$ bash {script}\n\n")
        threading.Thread(target=self._update_worker, args=(script, q),
                         daemon=True).start()
        self.root.after(50, self._drain_update_queue, q, txt, close_btn, restart_btn)

    def _update_worker(self, script, q):
        """Background thread: run update_software.sh, stream output to the queue."""
        try:
            proc = subprocess.Popen(
                ['bash', script], stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, bufsize=1)
            for line in proc.stdout:
                q.put(('line', line))
            proc.wait()
            q.put(('done', proc.returncode))
        except Exception as e:
            q.put(('line', f"\n[error launching update] {e}\n"))
            q.put(('done', 1))

    def _append_update_text(self, txt, s):
        txt.configure(state='normal')
        txt.insert('end', s)
        txt.see('end')
        txt.configure(state='disabled')

    def _drain_update_queue(self, q, txt, close_btn, restart_btn):
        """Main-thread poller: drain update output and update the dialog.
        Survives the dialog being closed mid-update (widgets gone): keeps
        consuming the queue and still clears _updating at the end."""
        alive = bool(txt.winfo_exists())
        final = False
        rc = None
        try:
            while True:
                kind, payload = q.get_nowait()
                if kind == 'line':
                    if alive:
                        self._append_update_text(txt, payload)
                elif kind == 'done':
                    rc = payload
                    final = True
        except queue.Empty:
            pass
        if not final:
            self.root.after(50, self._drain_update_queue, q, txt, close_btn, restart_btn)
            return
        self._updating = False
        if not alive:
            self.status_bar.config(
                text="Update finished in the background"
                     + (" — restart to apply" if rc == 0 else " (FAILED)"))
            return
        close_btn.config(state='normal')
        if rc == 0:
            self._append_update_text(
                txt, "\n✓ Update complete. Restart now to load the new "
                     "version: this PC's copy is refreshed first, so the "
                     "app is gone for about half a minute. Close any Edge "
                     "Review, tuner or plot window before you restart. "
                     "Instrument outputs stay as they are.\n")
            self.status_bar.config(text="Update complete — restart to apply")
            restart_btn.config(state='normal')
        else:
            self._append_update_text(
                txt, f"\n✗ Update failed (exit {rc}). See output above.\n")
            self.status_bar.config(text=f"Update failed (exit {rc})")

    def _restart_app(self, parent=None):
        """Re-exec the GUI process to load freshly-updated code.

        Never while an SLDEA run is going (2026-09-24, see
        _sldea_run_blocks). With no run going it is NOT the window-close
        shutdown: instrument outputs stay exactly as they are.

        When the app runs from the share launcher's local cache, it runs
        the launch chain again -- the desktop launcher, as a click on the
        icon does, or else the share launcher -- which refreshes the cache
        first (relaunch.py, 2026-09-24). Re-running the app's own command
        line from there reloaded the OLD cached code: the update deploys
        to the share."""
        if self._sldea_run_blocks('restart', parent=parent):
            return
        if self._sg_sweep_blocks('restart', parent=parent):
            return
        if cam_sweep_blocks(self, 'restart', parent=parent):
            return
        prog, argv = relaunch.restart_command(
            APP_DIR, os.environ, sys.argv, sys.executable)
        try:
            self.root.destroy()
        except Exception:
            pass
        os.execv(prog, argv)

    def _sldea_run_blocks(self, action, parent=None):
        """True (+ a warning saying why) while an SLDEA run is going, so
        `action` ('restart' or 'update') must wait for it to end.

        Found 2026-09-24 by the adversarial review of the SG writer lock:
        Restart now re-exec'd mid-run. os.execv replaces the process at
        once, so neither the run's own zeroing (the worker's finally) nor
        the window-close shutdown ever ran, and a LIVE run left the Trek
        energized behind an idle SLDEA tab -- the same class as audit
        2026-07-25 C1. The owner's decision (2026-09-24): refuse, and send
        the operator to ■ Abort. A run ends through ■ Abort, never as a
        side effect of a restart.

        `_sldea_running` is the right flag: sldea_run sets it before it
        starts the worker, so before the worker's first SG write, and it
        clears only in _sldea_finished, which the worker queues as the last
        step of its finally -- after its attempt to zero the SG. So a run
        that is still stopping is refused too. (If the attempt fails, the
        HV NOT ZEROED alarm goes up and the flag still clears.) Both
        orderings are pinned in tests/test_update_restart_guard.py. A DRY
        run is refused as well: a restart would cut it off before it
        closes its run folder."""
        if not getattr(self, '_sldea_running', False):
            return False
        ch = getattr(self, '_sldea_live_ch', None)     # None: a DRY run
        if getattr(self, '_sldea_stop', False):
            state = (f"The LIVE HV run on SG CH{ch} is still stopping."
                     if ch is not None else "The DRY run is still stopping.")
            then = "Wait until ▶ Run is available again on the SLDEA tab"
        else:
            state = (f"A LIVE HV run is driving the Trek on SG CH{ch}."
                     if ch is not None else
                     "A DRY run is in progress on the SLDEA tab.")
            then = "■ Abort the run on the SLDEA tab (or let it finish)"
        if action == 'restart':
            title = "Restart refused — SLDEA run in progress"
            why = ("Restarting now would end the run before it can set the "
                   "SG to 0 V and switch it off, leaving the Trek energized "
                   "while the restarted app shows an idle SLDEA tab."
                   if ch is not None else
                   "Restarting now would cut the run off before it closes "
                   "its run folder.")
            then += ", then press Restart now again."
        else:
            title = "Update refused — SLDEA run in progress"
            why = ("Update after the run ends: Restart now is refused until "
                   "then anyway, and the update copies files onto the "
                   "shared drive the run may be saving to.")
            then += ", then choose Tools → Update Software… again."
        kw = {} if parent is None else {'parent': parent}
        messagebox.showwarning(title, f"{state}\n\n{why}\n\n{then}", **kw)
        return True

    def create_scope_tab(self):
        """Create oscilloscope control tab"""
        _tab = ScrollableTab(self.notebook)
        self.notebook.add(_tab, text="Oscilloscope (MSO24)")
        scope_frame = _tab.body
        
        # Connection status
        status_frame = ttk.LabelFrame(scope_frame, text="Connection", padding=10)
        status_frame.pack(fill='x', padx=10, pady=10)
        
        self.scope_status = tk.Label(status_frame, text="Not connected", fg=uc.TEXT_ALERT)
        self.scope_status.pack(side=tk.LEFT)
        
        ttk.Button(status_frame, text="Reconnect", command=self.reconnect_scope).pack(side=tk.RIGHT)
        
        # Channel configuration - using notebook for each channel
        config_notebook = ttk.Notebook(scope_frame)
        config_notebook.pack(fill='x', padx=10, pady=10)
        
        # Store channel widgets
        self.channel_widgets = {}
        
        for ch in range(1, 5):
            ch_frame = ttk.Frame(config_notebook)
            config_notebook.add(ch_frame, text=f"Channel {ch}")
            
            # Enable checkbox
            enable_var = tk.BooleanVar(value=(ch == 1))
            ttk.Checkbutton(ch_frame, text="Enable Channel", 
                           variable=enable_var,
                           command=lambda c=ch, v=enable_var: self.toggle_channel(c, v)).grid(
                               row=0, column=0, columnspan=4, sticky='w', padx=10, pady=10)
            
            # Vertical scale
            ttk.Label(ch_frame, text="Vertical (V/div):").grid(row=1, column=0, sticky='w', padx=10, pady=5)
            vscale = ttk.Entry(ch_frame, width=12)
            vscale.grid(row=1, column=1, padx=5, pady=5)
            vscale.insert(0, "1.0")
            add_tooltip(vscale, "Vertical sensitivity: volts per grid "
                                "division for this channel.")
            
            # Coupling
            ttk.Label(ch_frame, text="Coupling:").grid(row=1, column=2, sticky='w', padx=(20,0), pady=5)
            coupling = ttk.Combobox(ch_frame, width=10, state='readonly')
            coupling.grid(row=1, column=3, padx=5, pady=5)
            coupling['values'] = ['DC', 'AC', 'GND']
            coupling.set('DC')
            add_tooltip(coupling, "DC = show everything; AC = block the DC "
                                  "level (ripple on a bias); GND = flat "
                                  "zero-reference.")
            
            # Position
            ttk.Label(ch_frame, text="Position (div):").grid(row=2, column=0, sticky='w', padx=10, pady=5)
            position = ttk.Entry(ch_frame, width=12)
            position.grid(row=2, column=1, padx=5, pady=5)
            position.insert(0, "0")
            add_tooltip(position, "Vertical position of the trace, in "
                                  "divisions from center.")
            
            # Trigger source option (only show on CH1-4)
            ttk.Label(ch_frame, text="Use as trigger:").grid(row=2, column=2, sticky='w', padx=(20,0), pady=5)
            trigger_var = tk.BooleanVar(value=(ch == 1))
            add_tooltip(ttk.Checkbutton(ch_frame, variable=trigger_var),
                        "Use this channel as the edge-trigger source. If "
                        "several are ticked the lowest-numbered wins; "
                        "takes effect on Apply All Settings.").grid(
                row=2, column=3, padx=5, pady=5)
            
            # Apply button for this channel
            ttk.Button(ch_frame, text=f"Apply CH{ch} Config", 
                      command=lambda c=ch: self.apply_channel_config(c)).grid(
                          row=3, column=0, columnspan=4, pady=10)
            
            # Store widgets
            self.channel_widgets[ch] = {
                'enable': enable_var,
                'vscale': vscale,
                'coupling': coupling,
                'position': position,
                'trigger': trigger_var
            }
        
        # Horizontal and trigger configuration
        control_frame = ttk.LabelFrame(scope_frame, text="Timebase & Trigger", padding=10)
        control_frame.pack(fill='x', padx=10, pady=10)
        
        # Horizontal scale
        ttk.Label(control_frame, text="Horizontal (s/div):").grid(row=0, column=0, sticky='w', pady=5)
        self.scope_hscale = ttk.Entry(control_frame, width=15)
        self.scope_hscale.grid(row=0, column=1, padx=10, pady=5)
        self.scope_hscale.insert(0, "0.001")
        add_tooltip(self.scope_hscale, "Timebase: seconds per grid "
                                       "division (whole screen = 10 div).")
        
        # Trigger level
        ttk.Label(control_frame, text="Trigger Level (V):").grid(row=0, column=2, sticky='w', pady=5, padx=(20,0))
        self.scope_trig_level = ttk.Entry(control_frame, width=10)
        self.scope_trig_level.grid(row=0, column=3, padx=10, pady=5)
        self.scope_trig_level.insert(0, "0")
        add_tooltip(self.scope_trig_level,
                    "Voltage the trigger-source signal must cross to "
                    "start an acquisition.")
        
        # Trigger slope
        ttk.Label(control_frame, text="Trigger Slope:").grid(row=1, column=0, sticky='w', pady=5)
        self.scope_trig_slope = ttk.Combobox(control_frame, width=12, state='readonly')
        self.scope_trig_slope.grid(row=1, column=1, padx=10, pady=5)
        self.scope_trig_slope['values'] = ['RISE', 'FALL']
        self.scope_trig_slope.set('RISE')
        add_tooltip(self.scope_trig_slope,
                    "Trigger on the rising or falling edge crossing the "
                    "trigger level.")
        
        # Apply all button
        ttk.Button(control_frame, text="Apply All Settings", 
                  command=self.apply_all_scope_config).grid(row=2, column=0, columnspan=4, pady=10)
        
        # Measurements display - tabbed by channel
        meas_notebook = ttk.Notebook(scope_frame)
        meas_notebook.pack(fill='both', expand=True, padx=10, pady=10)
        
        self.scope_meas_labels = {}
        
        for ch in range(1, 5):
            meas_frame = ttk.Frame(meas_notebook)
            meas_notebook.add(meas_frame, text=f"CH{ch} Measurements")
            
            # Create measurement labels for this channel
            ch_labels = {}
            row = 0
            for meas in ['Frequency', 'Period', 'Mean', 'Pk-Pk', 'RMS', 'Amplitude']:
                label = tk.Label(meas_frame, text=f"{meas}: --", font=("Arial", 12), anchor='w')
                label.grid(row=row//2, column=row%2, sticky='w', padx=20, pady=5)
                ch_labels[meas.lower().replace('-', '')] = label
                row += 1
            
            # Buttons for this channel
            button_frame = ttk.Frame(meas_frame)
            button_frame.grid(row=3, column=0, columnspan=2, pady=10)
            
            ttk.Button(button_frame, text=f"Get CH{ch} Measurements", 
                      command=lambda c=ch: self.scope_get_measurements(c)).pack(side=tk.LEFT, padx=5)
            ttk.Button(button_frame, text=f"Capture CH{ch} Waveform", 
                      command=lambda c=ch: self.scope_capture_waveform(c)).pack(side=tk.LEFT, padx=5)
            
            self.scope_meas_labels[ch] = ch_labels
        
        # Acquisition control buttons
        acq_frame = ttk.LabelFrame(scope_frame, text="Acquisition Control", padding=10)
        acq_frame.pack(fill='x', padx=10, pady=10)
        
        button_frame = ttk.Frame(acq_frame)
        button_frame.pack()
        
        ttk.Button(button_frame, text="Run", 
                  command=self.scope_run).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Stop", 
                  command=self.scope_stop).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Single", 
                  command=self.scope_single).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="AutoSet", 
                  command=self.scope_autoset).pack(side=tk.LEFT, padx=5)
        
        # Tips button at bottom
        tips_frame = ttk.Frame(scope_frame)
        tips_frame.pack(side=tk.BOTTOM, fill='x', padx=10, pady=5)
        ttk.Button(tips_frame, text="📖 Show Usage Tips", 
                   command=self.show_scope_tips).pack(side=tk.RIGHT)
    
    def create_sg_tab(self):
        """Create signal generator control tab"""
        _tab = ScrollableTab(self.notebook)
        self.notebook.add(_tab, text="Signal Gen (BK 4055B)")
        sg_frame = _tab.body

        # Connection status
        status_frame = ttk.LabelFrame(sg_frame, text="Connection", padding=10)
        status_frame.pack(fill='x', padx=10, pady=10)

        self.sg_status = tk.Label(status_frame, text="Not connected", fg=uc.TEXT_ALERT)
        self.sg_status.pack(side=tk.LEFT)

        ttk.Button(status_frame, text="Reconnect", command=self.reconnect_sg).pack(side=tk.RIGHT)

        # Basic/Advanced toggle: advanced reveals load/polarity/phase and the
        # pulse edge-timing fields; basic keeps the form to the essentials.
        self.sg_advanced = tk.BooleanVar(value=False)
        ttk.Checkbutton(status_frame, text="Advanced mode",
                        variable=self.sg_advanced,
                        command=self._sg_advanced_toggled).pack(side=tk.RIGHT, padx=10)

        # Per-channel configuration - one inner tab per output
        config_notebook = ttk.Notebook(sg_frame)
        config_notebook.pack(fill='x', padx=10, pady=10)

        self.sg_channel_widgets = {}

        for ch in (1, 2):
            ch_frame = ttk.Frame(config_notebook)
            config_notebook.add(ch_frame, text=f"Channel {ch}")
            self._sg_build_channel_panel(ch_frame, ch)

        # Stepped sweep (#65)
        self._create_sg_sweep_section(sg_frame)

        # Presets
        preset_frame = ttk.LabelFrame(sg_frame, text="Presets", padding=10)
        preset_frame.pack(fill='x', padx=10, pady=10)

        ttk.Label(preset_frame, text="Saved presets:").grid(row=0, column=0, sticky='w', pady=5)
        self.sg_preset_select = ttk.Combobox(preset_frame, width=22, state='readonly')
        self.sg_preset_select.grid(row=0, column=1, padx=10, pady=5)

        ttk.Button(preset_frame, text="Load Preset",
                   command=self.sg_load_preset).grid(row=0, column=2, padx=5)
        ttk.Button(preset_frame, text="Delete Preset",
                   command=self.sg_delete_preset).grid(row=0, column=3, padx=5)

        ttk.Label(preset_frame, text="Save current as:").grid(row=1, column=0, sticky='w', pady=5)
        self.sg_preset_name = ttk.Entry(preset_frame, width=24)
        self.sg_preset_name.grid(row=1, column=1, padx=10, pady=5)
        ttk.Button(preset_frame, text="Save Preset",
                   command=self.sg_save_preset).grid(row=1, column=2, padx=5)

        # Browse to a file, so a preset can live anywhere (a USB stick, a
        # project folder) and move between machines, not just the shared
        # preset library.
        ttk.Label(preset_frame, text="Or use a file:").grid(
            row=2, column=0, sticky='w', pady=5)
        add_tooltip(ttk.Button(preset_frame, text="Save to File...",
                               command=self.sg_export_preset),
                    "Browse to save the CURRENT CH1+CH2 settings as a "
                    ".json preset file anywhere you choose.").grid(
            row=2, column=1, padx=10, pady=5, sticky='w')
        add_tooltip(ttk.Button(preset_frame, text="Load from File...",
                               command=self.sg_import_preset),
                    "Browse to load a preset .json file and apply it to "
                    "both channels.").grid(row=2, column=2, padx=5)

        self.sg_refresh_presets()

        # Tips button at bottom
        tips_frame = ttk.Frame(sg_frame)
        tips_frame.pack(side=tk.BOTTOM, fill='x', padx=10, pady=5)
        ttk.Button(tips_frame, text="📖 Show Usage Tips",
                   command=self.show_sg_tips).pack(side=tk.RIGHT)

    # ==================== DC supply tab (BK 9174B) ====================
    PSU_POLL_MS = 500       # live-readout cadence

    def create_psu_tab(self):
        """DC power supply (BK 9174B) control: per-channel V/I setpoint,
        protection, live V/A/W readout, and an explicit output toggle."""
        _tab = ScrollableTab(self.notebook)
        self.notebook.add(_tab, text="DC Supply (BK 9174B)")
        psu_frame = _tab.body

        status_frame = ttk.LabelFrame(psu_frame, text="Connection", padding=10)
        status_frame.pack(fill='x', padx=10, pady=10)
        self.psu_status = tk.Label(status_frame, text="Not connected",
                                   fg=uc.TEXT_ALERT)
        self.psu_status.pack(side=tk.LEFT)
        ttk.Button(status_frame, text="Reconnect",
                   command=self.reconnect_psu).pack(side=tk.RIGHT)
        self.psu_live = tk.BooleanVar(value=False)
        add_tooltip(ttk.Checkbutton(status_frame, text="Live readout",
                                    variable=self.psu_live,
                                    command=self.psu_start_live),
                    "Poll measured voltage/current on both channels every "
                    f"{self.PSU_POLL_MS/1000:g} s (read-only).").pack(
            side=tk.RIGHT, padx=12)

        note = tk.Label(
            psu_frame, fg=uc.TEXT_ALERT, justify='left', anchor='w',
            text="Safety: Apply sets the voltage and current limit but never "
                 "switches the output — use the Output button (it confirms "
                 "before energizing). Closing the app leaves the supply as-is "
                 "(it may be powering a live load).")
        note.pack(fill='x', padx=14, pady=(0, 6))

        config_notebook = ttk.Notebook(psu_frame)
        config_notebook.pack(fill='x', padx=10, pady=10)
        self.psu_channel_widgets = {}
        for ch in (1, 2):
            ch_frame = ttk.Frame(config_notebook)
            config_notebook.add(ch_frame, text=f"Channel {ch}")
            self._psu_build_channel_panel(ch_frame, ch)

        tips_frame = ttk.Frame(psu_frame)
        tips_frame.pack(side=tk.BOTTOM, fill='x', padx=10, pady=5)
        ttk.Button(tips_frame, text="📖 Show Usage Tips",
                   command=self.show_psu_tips).pack(side=tk.RIGHT)

    def _psu_build_channel_panel(self, parent, ch):
        w = {}
        self.psu_channel_widgets[ch] = w

        setf = ttk.LabelFrame(parent, text="Setpoint", padding=10)
        setf.pack(fill='x', padx=10, pady=8)
        ttk.Label(setf, text="Set Voltage (V):").grid(row=0, column=0,
                                                      sticky='w', pady=4)
        w['set_v'] = ttk.Entry(setf, width=12)
        w['set_v'].grid(row=0, column=1, padx=8)
        w['set_v'].insert(0, '0')
        ttk.Label(setf, text="Current Limit (A):").grid(row=0, column=2,
                                                        sticky='w',
                                                        padx=(16, 0))
        w['set_i'] = ttk.Entry(setf, width=12)
        w['set_i'].grid(row=0, column=3, padx=8)
        w['set_i'].insert(0, '0.1')
        add_tooltip(ttk.Button(setf, text="Apply V / I limit",
                               command=lambda: self.psu_apply_channel(ch)),
                    f"Send the voltage and current limit to CH{ch}. Does NOT "
                    "switch the output on or off.").grid(row=0, column=4,
                                                         padx=10)
        ttk.Label(setf, foreground=MUTED,
                  text="Dual-range:  ≤35 V → up to 3 A,   35–70 V → up to "
                       "1.5 A").grid(row=1, column=0, columnspan=5, sticky='w',
                                     pady=(6, 0))

        protf = ttk.LabelFrame(parent, text="Protection", padding=10)
        protf.pack(fill='x', padx=10, pady=8)
        ttk.Label(protf, text="OVP (V):").grid(row=0, column=0, sticky='w',
                                               pady=4)
        w['ovp'] = ttk.Entry(protf, width=12)
        w['ovp'].grid(row=0, column=1, padx=8)
        w['ovp'].insert(0, '71')
        ttk.Label(protf, text="OCP (A):").grid(row=0, column=2, sticky='w',
                                               padx=(16, 0))
        w['ocp'] = ttk.Entry(protf, width=12)
        w['ocp'].grid(row=0, column=3, padx=8)
        w['ocp'].insert(0, '3.1')
        add_tooltip(ttk.Button(protf, text="Set Protection",
                               command=lambda: self.psu_set_protection(ch)),
                    f"Set over-voltage / over-current trip points for CH{ch}."
                    ).grid(row=0, column=4, padx=10)

        rdf = ttk.LabelFrame(parent, text="Readout", padding=10)
        rdf.pack(fill='x', padx=10, pady=8)
        big = ('TkDefaultFont', 15, 'bold')
        ttk.Label(rdf, text="Set:").grid(row=0, column=0, sticky='e', padx=4)
        w['rd_setv'] = tk.Label(rdf, text="—  V", width=12, anchor='w')
        w['rd_setv'].grid(row=0, column=1, sticky='w')
        ttk.Label(rdf, text="Power:").grid(row=1, column=0, sticky='e', padx=4)
        w['rd_power'] = tk.Label(rdf, text="—  W", width=12, anchor='w',
                                 font=big, fg=uc.TEXT_ACCENT)
        w['rd_power'].grid(row=1, column=1, sticky='w')
        ttk.Label(rdf, text="Meas V:").grid(row=0, column=2, sticky='e',
                                            padx=(18, 4))
        w['rd_measv'] = tk.Label(rdf, text="—  V", width=12, anchor='w',
                                 font=big, fg=uc.TEXT_ACCENT)
        w['rd_measv'].grid(row=0, column=3, sticky='w')
        ttk.Label(rdf, text="Meas I:").grid(row=1, column=2, sticky='e',
                                            padx=(18, 4))
        w['rd_measi'] = tk.Label(rdf, text="—  A", width=12, anchor='w',
                                 font=big, fg=uc.TEXT_ACCENT)
        w['rd_measi'].grid(row=1, column=3, sticky='w')

        w['output'] = tk.BooleanVar(value=False)
        w['out_btn'] = tk.Button(rdf, text="Output: OFF", width=14,
                                 command=lambda: self.psu_toggle_output(ch))
        w['out_btn'].grid(row=0, column=4, rowspan=2, padx=24)
        w['out_btn_bg'] = w['out_btn'].cget('bg')

    def reconnect_psu(self):
        self._reconnect('psu', BK9174B, self.psu_status,
                        sync=self._psu_after_connect)

    def psu_apply_channel(self, ch):
        """Push voltage + current limit to a channel. Never switches output."""
        if not self.psu:
            messagebox.showerror("Error", "DC supply not connected")
            return
        w = self.psu_channel_widgets[ch]
        try:
            v = float(w['set_v'].get())
            a = float(w['set_i'].get())
        except (TypeError, ValueError) as e:
            messagebox.showerror("Configuration Error",
                                 f"Voltage and current limit must be numbers "
                                 f"({e})")
            return
        try:                                   # friendly message on the main
            self.psu._check_envelope(v, a)     # thread before the worker
        except ValueError as e:
            messagebox.showerror("Out of range", str(e))
            return

        def work():
            with self.psu_lock:
                self.psu.apply(ch, v, a)       # output=None -> left untouched

        self._bg_simple(
            work, f"CH{ch} set: {v:g} V, {a:g} A limit (output unchanged)",
            busy='psu-io', err_title="Apply")

    def psu_set_protection(self, ch):
        if not self.psu:
            messagebox.showerror("Error", "DC supply not connected")
            return
        w = self.psu_channel_widgets[ch]
        try:
            ovp = float(w['ovp'].get())
            ocp = float(w['ocp'].get())
        except (TypeError, ValueError) as e:
            messagebox.showerror("Configuration Error",
                                 f"OVP and OCP must be numbers ({e})")
            return

        def work():
            with self.psu_lock:
                self.psu.set_ovp(ch, ovp)
                self.psu.set_ocp(ch, ocp)

        self._bg_simple(work, f"CH{ch} protection: OVP {ovp:g} V, "
                        f"OCP {ocp:g} A", busy='psu-io', err_title="Protection")

    def psu_toggle_output(self, ch):
        """Flip a channel output on/off; confirm before energizing."""
        if not self.psu:
            messagebox.showerror("Error", "DC supply not connected")
            return
        w = self.psu_channel_widgets[ch]
        new_state = not w['output'].get()
        if new_state:
            try:
                detail = (f"Enable CH{ch} output at {float(w['set_v'].get()):g}"
                          f" V with a {float(w['set_i'].get()):g} A limit?")
            except (TypeError, ValueError):
                detail = f"Enable CH{ch} output?"
            if not messagebox.askyesno(
                    "Enable output",
                    detail + "\n\nThis energizes the terminals.",
                    default='no'):
                return

        def done(_result, error):
            if error:
                messagebox.showerror("Error", str(error))
                return
            w['output'].set(new_state)
            self._psu_set_output_button(ch, new_state)
            self.status_bar.config(
                text=f"CH{ch} output {'ON' if new_state else 'OFF'}")

        def work():
            with self.psu_lock:
                self.psu.set_output(ch, new_state)

        self._run_bg(work, done, busy='psu-io')

    def _psu_set_output_button(self, ch, on):
        btn = self.psu_channel_widgets[ch]['out_btn']
        if on:
            btn.config(text="Output: ON", bg=uc.FILL_LIVE, fg=uc.TEXT_ON_FILL,
                       activebackground=uc.FILL_LIVE_ACTIVE,
                       activeforeground=uc.TEXT_ON_FILL)
        else:
            bg = self.psu_channel_widgets[ch]['out_btn_bg']
            btn.config(text="Output: OFF", bg=bg, fg='black',
                       activebackground=bg, activeforeground='black')

    def _psu_show_reading(self, ch, r):
        w = self.psu_channel_widgets[ch]
        w['rd_setv'].config(text=f"{r['set_voltage_v']:.3f}  V")
        w['rd_measv'].config(text=f"{r['meas_voltage_v']:.3f}  V")
        w['rd_measi'].config(text=f"{r['meas_current_a']:.4f}  A")
        w['rd_power'].config(text=f"{r['power_w']:.3f}  W")

    def psu_start_live(self):
        """Checkbox handler: (re)start the poller when ticked."""
        if self.psu_live.get():
            self._psu_poll()

    def _psu_poll(self):
        """Live readout: read both channels off the UI thread, then re-arm.
        Re-arms unconditionally while ticked (a busy tick just skips, like the
        LCR continuous poller)."""
        if not self.psu_live.get():
            return
        if self.psu:
            def work():
                with self.psu_lock:
                    return {c: self.psu.read_channel(c) for c in (1, 2)}

            def done(readings, error):
                if not error and readings:
                    for c, r in readings.items():
                        self._psu_show_reading(c, r)

            self._run_bg(work, done, busy='psu-io', quiet=True)
        self.psu_live_job = self.root.after(self.PSU_POLL_MS, self._psu_poll)

    def _psu_after_connect(self):
        """On (re)connect: pull each channel's setpoint + output state into
        the UI and show one live reading. Read-only."""
        if not self.psu:
            return

        def work():
            out = {}
            with self.psu_lock:
                for ch in (1, 2):
                    out[ch] = {
                        'set_v': self.psu.get_setpoint_voltage(ch),
                        'set_i': self.psu.get_setpoint_current(ch),
                        'output': self.psu.get_output(ch),
                        'reading': self.psu.read_channel(ch),
                    }
            return out

        def done(data, error):
            if error or not data:
                return
            for ch, d in data.items():
                w = self.psu_channel_widgets[ch]
                self._set_entry(w['set_v'], f"{d['set_v']:g}")
                self._set_entry(w['set_i'], f"{d['set_i']:g}")
                w['output'].set(bool(d['output']))
                self._psu_set_output_button(ch, bool(d['output']))
                self._psu_show_reading(ch, d['reading'])

        self._run_bg(work, done, busy='psu-io', quiet=True)

    def show_psu_tips(self):
        return self._show_usage_tips('psu')

    # ==================== DMM tab (BK 5493C) ====================
    DMM_POLL_MS = 500

    def create_dmm_tab(self):
        """Bench DMM (BK 5493C) over LAN: pick a function, live reading."""
        _tab = ScrollableTab(self.notebook)
        self.notebook.add(_tab, text="DMM (BK 5493C)")
        frame = _tab.body

        status_frame = ttk.LabelFrame(frame, text="Connection", padding=10)
        status_frame.pack(fill='x', padx=10, pady=10)
        self.dmm_status = tk.Label(status_frame, text="Not connected", fg=uc.TEXT_ALERT)
        self.dmm_status.pack(side=tk.LEFT)
        ttk.Button(status_frame, text="Reconnect",
                   command=self.reconnect_dmm).pack(side=tk.RIGHT)
        self.dmm_addr = ttk.Entry(status_frame, width=15)
        self.dmm_addr.insert(0, os.environ.get('SCPI_DMM_ADDR',
                                               BK5493C.DEFAULT_ADDR))
        self.dmm_addr.pack(side=tk.RIGHT, padx=(0, 6))
        add_tooltip(self.dmm_addr,
                    "DMM IP (LAN socket, port 45454). Set on the meter's LAN "
                    "menu; 'DHCP Once' puts it on the bench subnet.")
        ttk.Label(status_frame, text="IP:").pack(side=tk.RIGHT, padx=(12, 2))

        meas = ttk.LabelFrame(frame, text="Measurement", padding=12)
        meas.pack(fill='x', padx=10, pady=10)
        ttk.Label(meas, text="Function:").grid(row=0, column=0, sticky='e',
                                               padx=4)
        self.dmm_function = ttk.Combobox(meas, width=16, state='readonly',
                                         values=BK5493C.function_labels())
        self.dmm_function.set('DC Voltage')
        self.dmm_function.grid(row=0, column=1, sticky='w', padx=4)
        self.dmm_live = tk.BooleanVar(value=False)
        add_tooltip(ttk.Checkbutton(meas, text="Live reading",
                                    variable=self.dmm_live,
                                    command=self.dmm_start_live),
                    f"Poll the selected function every "
                    f"{self.DMM_POLL_MS/1000:g} s.").grid(row=0, column=2,
                                                          padx=12)
        ttk.Button(meas, text="Read once",
                   command=self.dmm_read_once).grid(row=0, column=3, padx=4)

        self.dmm_reading = tk.Label(meas, text="—",
                                    font=('TkDefaultFont', 28, 'bold'),
                                    fg=uc.TEXT_OK)
        self.dmm_reading.grid(row=1, column=0, columnspan=4, pady=(12, 0))
        self.dmm_reading_sub = tk.Label(meas, text="", fg=MUTED)
        self.dmm_reading_sub.grid(row=2, column=0, columnspan=4, pady=(0, 4))

        tips = ttk.Frame(frame)
        tips.pack(side=tk.BOTTOM, fill='x', padx=10, pady=5)
        ttk.Button(tips, text="📖 Show Usage Tips",
                   command=self.show_dmm_tips).pack(side=tk.RIGHT)

    def reconnect_dmm(self):
        addr = self.dmm_addr.get().strip() or BK5493C.DEFAULT_ADDR

        def factory():
            resource = f'TCPIP0::{addr}::{BK5493C.PORT}::SOCKET'
            if not _lan_reachable(resource):
                raise RuntimeError(f"DMM not reachable at {addr}:{BK5493C.PORT}")
            return BK5493C(addr=addr)

        self._reconnect('dmm', factory, self.dmm_status)

    @staticmethod
    def _eng(val, unit):
        """Engineering-notation reading with an SI prefix (16.74 µV)."""
        import math
        if val == 0 or not math.isfinite(val):
            return f"{val:g} {unit}"
        pre = {-12: 'p', -9: 'n', -6: 'µ', -3: 'm', 0: '', 3: 'k', 6: 'M',
               9: 'G'}
        exp = int(math.floor(math.log10(abs(val)) / 3) * 3)
        exp = max(-12, min(9, exp))
        return f"{val / 10 ** exp:.5g} {pre[exp]}{unit}"

    def _dmm_show(self, fn, val):
        unit = self.dmm.unit(fn) if self.dmm else ''
        if val is None:
            self.dmm_reading.config(text="OVLD", fg=uc.TEXT_ALERT)
            self.dmm_reading_sub.config(text=f"{fn} — overload / no reading")
        else:
            self.dmm_reading.config(text=self._eng(val, unit), fg=uc.TEXT_OK)
            self.dmm_reading_sub.config(text=f"{fn}    ({val:.6g} {unit})")

    def dmm_read_once(self):
        if not self.dmm:
            messagebox.showerror("Error", "DMM not connected")
            return
        fn = self.dmm_function.get()
        self._run_bg(lambda: self.dmm.measure(fn),
                     lambda val, err: (messagebox.showerror("Error", str(err))
                                       if err else self._dmm_show(fn, val)),
                     busy='dmm-io')

    def dmm_start_live(self):
        if self.dmm_live.get():
            self._dmm_poll()

    def _dmm_poll(self):
        if not self.dmm_live.get():
            return
        if self.dmm:
            fn = self.dmm_function.get()

            def done(val, error):
                if not error:
                    self._dmm_show(fn, val)
            self._run_bg(lambda: self.dmm.measure(fn), done, busy='dmm-io',
                         quiet=True)
        self.dmm_live_job = self.root.after(self.DMM_POLL_MS, self._dmm_poll)

    def show_dmm_tips(self):
        return self._show_usage_tips('dmm')

    # ==================== SLDEA test tab ====================
    # A dedicated Single-Layer DEA characterisation tab: plug in a voltage
    # staircase (no arb authoring), preview it, and run it host-sequenced --
    # the SG drives a DC control voltage into a Trek HV amp (1 V = 1 kV), the
    # scope reads the Trek V_Out/I_Out monitors, and the webcam snapshots each
    # landing for the later area-vs-voltage edge trace. The DC supply tab is
    # unrelated to this. Profile math lives in sldea_profile.py.

    SLDEA_POLL_S = 0.1
    SLDEA_PREVIEW_FONT = ('TkDefaultFont', 8)

    # Video runs (2026-09-23): the full camera restamp is requested this
    # long before each still, and a still waits at most this long past its
    # scheduled moment for a frame captured after both, before it is
    # logged NO FRAME. Neither ever blocks the loop.
    SLDEA_STAMP_LEAD_S = 0.6
    SLDEA_STILL_WAIT_S = 1.5

    # A ticked LIVE run that reaches its watchdog's arming line while the
    # scope's Reconnect is still in flight waits for it at 0 V, before the
    # run clock starts, for at most this long (#423). A connect that
    # succeeds makes four USB transfers, each bounded by
    # TekMSO24.TIMEOUT_MS = 5 s: the *IDN? write and its reply, and the
    # two data-format writes. Its device clear fails at once over USB
    # (PyVISA-py 0.8.1's USB session does not implement it, and the
    # driver swallows the error). So 20 s. Closing the old session and
    # finding the USB device are not bounded by that timeout, and no bench
    # session has timed them: the 5 s on top is margin, not a measurement.
    SLDEA_SCOPE_WAIT_S = 25.0

    def create_sldea_tab(self):
        _tab = ScrollableTab(self.notebook)
        self.notebook.add(_tab, text="SLDEA Test")
        f = _tab.body

        # The tab's layout (#403, owner's choice 2026-10-08, from three
        # drafts rendered at 96 dpi): the presets first, then two columns,
        # then the run row and the log. What the operator SETS is in the
        # left column (staircase, output and device, watchdog / telemetry /
        # video) and what they LOOK AT is in the right one (the kV preview,
        # and later the camera panel #404 adds). It fits a 1320 x 990 window
        # with no scrolling (847 px at 96 dpi; the single column it replaced
        # was 1183 px), and the Run button stays in the lower third of the
        # tab, under everything it acts on. At 1024 x 768 the whole Run
        # button is in view as well (owner decision 2026-10-08), with 11 px
        # to spare once #402's run folder line, two text lines tall, is in.
        # The vertical padding above the run row was trimmed by 28 px for
        # that: the columns sit right under the presets, the boxes are 4 px
        # apart, Test Profile and Output & Measurement take 6 px of
        # vertical padding instead of 8, and the snapshot line, the summary
        # and the run row have 4 px of top padding instead of 6. Anything
        # that adds height above the run row cuts the button's bottom edge
        # off again.
        #
        # Named run-configuration presets (`#265`) come FIRST, across the
        # top: a session starts by loading the campaign's preset, and
        # everything the operator then checks or changes is below it.
        # A load always leaves the tab in DRY (the DRY/LIVE box in the run
        # row says so), so arming the HV stays a separate, deliberate
        # click at the bottom. What a preset does NOT carry (run name,
        # DRY/LIVE) and why is in sldea_presets.py.
        presf = ttk.LabelFrame(f, text="Run configuration presets", padding=6)
        presf.pack(fill='x', padx=10, pady=(6, 2))
        ttk.Label(presf, text="Preset:").pack(side=tk.LEFT)
        self.sldea_preset_select = ttk.Combobox(presf, width=22,
                                                state='readonly')
        self.sldea_preset_select.pack(side=tk.LEFT, padx=(4, 6))
        add_tooltip(self.sldea_preset_select,
                    "Saved run configurations. They live in the same shared "
                    "presets/ library as the signal-generator presets, so "
                    "the other bench user sees yours.")
        add_tooltip(ttk.Button(presf, text="Load",
                               command=self.sldea_load_preset),
                    "Fill this tab from the selected preset: the staircase, "
                    "Output dir, scope/SG channels, DEA diameter, electrode, "
                    "Trek inverts, and the watchdog and telemetry settings.\n"
                    "Your RUN NAME is left alone, and the tab always comes "
                    "back in DRY — a preset never re-arms the HV. Anything "
                    "the preset could not supply is listed rather than "
                    "quietly skipped.").pack(side=tk.LEFT)
        add_tooltip(ttk.Button(presf, text="Delete",
                               command=self.sldea_delete_preset),
                    "Remove the selected preset from the shared library. "
                    "Asks first.").pack(side=tk.LEFT, padx=(4, 0))
        ttk.Label(presf, text="Save current as:").pack(side=tk.LEFT,
                                                       padx=(16, 2))
        self.sldea_preset_name = ttk.Entry(presf, width=20)
        self.sldea_preset_name.pack(side=tk.LEFT)
        add_tooltip(self.sldea_preset_name,
                    "Name for the settings currently on this tab. Reusing a "
                    "name overwrites that preset, after asking.")
        add_tooltip(ttk.Button(presf, text="Save",
                               command=self.sldea_save_preset),
                    "Store this tab's settings under that name. Fields are "
                    "saved exactly as typed, so a half-finished number is "
                    "never the reason a save fails.").pack(side=tk.LEFT,
                                                           padx=(4, 0))
        self.sldea_refresh_presets()

        # The two columns. Built left first, so the Tab key walks the
        # left column top to bottom before the right one.
        top = ttk.Frame(f)
        top.pack(fill='x', padx=4)
        top.columnconfigure(1, weight=1)
        left = ttk.Frame(top)
        left.grid(row=0, column=0, sticky='nw')
        right = ttk.Frame(top)
        right.grid(row=0, column=1, sticky='nsew')

        inp = ttk.LabelFrame(left, text="Test Profile (voltages in kV; "
                             "1 V control = 1 kV, Trek max 10 kV)",
                             padding=(8, 6))
        inp.pack(fill='x', padx=6, pady=(4, 4))

        def entry(parent, key, default, tip=None, width=8):
            e = ttk.Entry(parent, width=width)
            e.insert(0, str(default))
            e.bind('<KeyRelease>', lambda _ev: self._sldea_refresh())
            if tip:
                add_tooltip(e, tip)
            self.sldea_vars[key] = e
            return e

        def field(r, c, label, key, default, tip=None):
            ttk.Label(inp, text=label).grid(row=r, column=c*2, sticky='e',
                                            pady=3, padx=(8, 2))
            entry(inp, key, default, tip).grid(row=r, column=c*2+1,
                                               sticky='w', padx=(0, 10))

        field(0, 0, "Start (kV):", 'start_kv', 0,
              "First voltage. 0 kV is captured as the baseline, not held.")
        field(0, 1, "End (kV):", 'end_kv', 10, "Final voltage (<= 10 kV).")
        field(0, 2, "Step (kV):", 'step_kv', 0.25, "Voltage increment per step.")
        field(1, 0, "Ramp (s):", 'ramp_s', 5, "Transition time between levels.")
        field(1, 1, "Landing (s):", 'landing_s', 60, "Hold time at each level.")
        field(1, 2, "Repeat:", 'repeat', 1, "Repeat the whole sweep N times.")

        self.sldea_updown = tk.BooleanVar(value=False)
        ttk.Checkbutton(inp, text="Up/down (hysteresis)",
                        variable=self.sldea_updown,
                        command=self._sldea_refresh).grid(row=1, column=6,
                                                          columnspan=2,
                                                          sticky='w')

        # The two per-landing snapshot timings, side by side and named after
        # the tags they time (2026-09-23). They were "Settle" and "Snap lead"
        # on two different rows, which never said which snapshot either one
        # moved; each now carries the glyph its snapshot gets on the preview.
        snap_head = ttk.Label(inp, text="Snapshots each landing:")
        snap_head.grid(row=2, column=0, columnspan=8, sticky='w',
                       padx=(8, 0), pady=(4, 0))
        add_tooltip(snap_head, "Two snapshots are taken at every voltage "
                               "landing, one near each end of the hold. The "
                               "preview below marks each with the same "
                               "symbol.")
        snap = ttk.Frame(inp)
        snap.grid(row=3, column=0, columnspan=8, sticky='w', padx=(22, 0),
                  pady=(2, 0))
        for tag, name, key, default, after, tip in (
                ('post-ramp', "Post-ramp", 'settle_s', 2,
                 "s after the ramp ends",
                 "Seconds after each ramp ends (the landing voltage is "
                 "reached) before the post-ramp snapshot, so the DEA "
                 "settles at the new voltage first."),
                ('pre-ramp', "Pre-ramp", 'snap_lead_s', 1,
                 "s before the next ramp",
                 "Seconds before each landing ends (the next ramp starts) "
                 "that the pre-ramp snapshot is taken, after the DEA has "
                 "held the voltage for the whole landing.")):
            self._sldea_glyph(snap, tag).pack(side=tk.LEFT, padx=(0, 3))
            ttk.Label(snap, text=name).pack(side=tk.LEFT, padx=(0, 4))
            entry(snap, key, default, tip, width=6).pack(side=tk.LEFT)
            ttk.Label(snap, text=after).pack(side=tk.LEFT, padx=(4, 22))
        # The 0 kV baseline frame is always captured (checkbox removed
        # 2026-08-02): Edge Review measures every area against it, and an
        # unticked baseline silently made the first mid-run frame the
        # reference — every outline wrong with no error anywhere.
        self.sldea_summary = tk.Label(inp, text="", fg=uc.TEXT_ACCENT, anchor='w',
                                      justify='left')
        self.sldea_summary.grid(row=4, column=0, columnspan=8, sticky='w',
                                pady=(4, 0))

        # The legend is drawn ON the canvas with the markers' own drawing
        # code, so it cannot drift from them; the title used to carry it as
        # colour words ("green=post-ramp red=pre-ramp") -- colour was the
        # only cue, and green/red is the commonest colour-blind confusion.
        prev = ttk.LabelFrame(right, text="Preview — kV vs time  (hover a "
                                          "marker for its landing, kV and "
                                          "time)",
                              padding=6)
        # The preview fills the right column, down to the bottom of the
        # left one, which sets the row's height (owner decision 2026-10-08:
        # no "planned" box for #404 until the panel itself lands). 230 px
        # is only what it asks for, so it never makes the row taller or
        # moves the run row. #404 puts its camera panel back by building
        # it into `right` and packing it under this frame (fill='x',
        # padx=6, pady=(0, 4)): pack serves every requested height before
        # an expanding slave grows, so the preview then takes what is left,
        # never less than its 230 px. _sldea_redraw reads the canvas's
        # real size, so the plot follows either way.
        prev.pack(fill='both', expand=True, padx=6, pady=(4, 4))
        self.sldea_canvas = tk.Canvas(prev, height=230, bg='white',
                                      highlightthickness=0)
        self.sldea_canvas.pack(fill='both', expand=True)
        self.sldea_canvas.bind('<Configure>', lambda _ev: self._sldea_redraw())
        self.sldea_canvas.bind('<Motion>', self._sldea_hover)
        self.sldea_canvas.bind('<Leave>',
                               lambda _ev: self.sldea_canvas.delete('hover'))
        self._sldea_marks = []
        self._sldea_reach = 0.0           # the pointer's reach, px (#401)

        outf = ttk.LabelFrame(left, text="Output & Measurement",
                              padding=(8, 6))
        outf.pack(fill='x', padx=6, pady=(0, 4))
        ttk.Label(outf, text="Output dir:").grid(row=0, column=0, sticky='e')
        self.sldea_outdir = tk.StringVar(value=os.environ.get(
            'SCPI_SLDEA_DIR', self.SLDEA_SHARE_DIR))
        ttk.Entry(outf, textvariable=self.sldea_outdir, width=34).grid(
            row=0, column=1, padx=6)
        # Browse opens at the folder in the box; New folder... makes one
        # inside it (#394), because the bench's Tk folder dialog cannot.
        # Both refuse while a run is on (_sldea_out_locked): the run keeps
        # the folder it started in, while the box also aims Edge Review...,
        # Tune params... and Plot runs... and is what a preset Save stores.
        btns, self.sldea_browse_btn, self.sldea_newdir_btn = folder_buttons(
            outf, self._sldea_browse_out, self._sldea_new_folder,
            "Output dir", "the runs that follow")
        btns.grid(row=0, column=2)
        ttk.Label(outf, text="Run name (blank = auto):").grid(row=1, column=0,
                                                              sticky='e')
        self.sldea_runname_var = tk.StringVar()
        self.sldea_runname = ttk.Entry(outf, width=26,
                                       textvariable=self.sldea_runname_var)
        self.sldea_runname.grid(row=1, column=1, columnspan=2, sticky='w',
                                padx=6)
        # The folder the run will write to (#402), under the Run name box:
        # the Output dir and the name joined as the worker joins them
        # (sldea_profile.run_folder), redrawn at every keystroke and every
        # change of the Output dir, which Browse and New folder... set too.
        # A run name used before used to overwrite that run's setup.txt and
        # data.csv without a word; the line warns, in words and in the
        # alert brown, when the folder already holds a run, and Run refuses
        # it. The check behind the warning runs on a thread
        # (_sldea_folder_check). Row 2, under the Run name box. Its size
        # never follows its text, which changes at every keystroke: it asks
        # for no width of its own (width=1) and takes the width its two
        # columns already have, so the boxes above it stay put, and it is
        # always two lines high (height=2), so the rows below it, the Run
        # button's included, stay put too (#402 review). Line 1 is the
        # folder, cut from the left to that width; line 2 a warning or
        # nothing. It never wraps: run_folder_line fits each line to the
        # width.
        self.sldea_folder_line = tk.Label(outf, text='', anchor='nw',
                                          justify='left', fg=MUTED, width=1,
                                          height=2)
        self.sldea_folder_line.grid(row=2, column=1, columnspan=2,
                                    sticky='ew', padx=6)
        try:
            self._sldea_folder_font = tkfont.nametofont(
                str(self.sldea_folder_line.cget('font')))
        except tk.TclError:
            self._sldea_folder_font = tkfont.Font(
                root=self.root, font=self.sldea_folder_line.cget('font'))
        self._sldea_folder_width = None    # the width last fitted to
        self.sldea_folder_line.bind('<Configure>', self._sldea_folder_resized,
                                    add='+')
        self._sldea_folder_tip = Tooltip(self.sldea_folder_line, '')
        self._sldea_folder_seen = None     # (folder, what its check found)
        self._sldea_folder_pause = None    # after id: check once typing stops
        self._sldea_folder_job = None      # the check out on its thread
        self._sldea_folder_poll_id = None  # after id: its next look
        self._sldea_folder_run_id = None   # after id: a run's folder again
        self._sldea_folder_run = None      # (Output dir, Run name) of a run
        self.sldea_folder_line.bind('<Destroy>', self._sldea_folder_stop,
                                    add='+')
        self.sldea_runname_var.trace_add('write', self._sldea_folder_refresh)
        self.sldea_outdir.trace_add('write', self._sldea_folder_refresh)
        # The three channels on one line under the run folder line (draft
        # A, #403): they used to fill a column of their own at the frame's
        # right edge.
        chans = ttk.Frame(outf)
        chans.grid(row=3, column=0, columnspan=4, sticky='w', pady=(2, 2))
        for lbl, key, default, vals in (
                ("V_Out scope CH:", 'vch', '2', ['1', '2', '3', '4']),
                ("I_Out scope CH:", 'ich', '3', ['1', '2', '3', '4']),
                ("SG CH:", 'sgch', '1', ['1', '2'])):
            ttk.Label(chans, text=lbl).pack(side=tk.LEFT, padx=(14, 2))
            cb = ttk.Combobox(chans, width=4, state='readonly', values=vals)
            cb.set(default)
            cb.pack(side=tk.LEFT)
            self.sldea_vars[key] = cb
        ttk.Label(outf, text="DEA active area diam (mm):").grid(
            row=4, column=0, sticky='e')
        diam = ttk.Entry(outf, width=8)
        diam.insert(0, '16')
        diam.grid(row=4, column=1, sticky='w', padx=6)
        add_tooltip(diam, "Nominal resting active-area diameter. Written to "
                          "setup.txt and used by Edge Review for the px→mm "
                          "scale.")
        self.sldea_vars['diam_mm'] = diam
        # Which compliant electrode this device uses. Deliberately blank
        # by default and free-text: the study compares materials (CNT so
        # far, carbon black since 2026-08-05, liquid metal expected), and
        # until now the material lived only in folder names. Run asks for
        # confirmation if it is left empty rather than silently recording
        # an unknown device class.
        ttk.Label(outf, text="Electrode:").grid(row=5, column=0, sticky='e')
        # width 24 fits the longest brand ('Carbon Solutions P3-SWNT',
        # `#272`) without truncating it in the box.
        electrode = ttk.Combobox(
            outf, width=24,
            values=[c for c in sldea_profile.ELECTRODE_CHOICES if c])
        electrode.set('')
        electrode.grid(row=5, column=1, columnspan=2, sticky='w', padx=6)
        add_tooltip(electrode,
                    "Compliant electrode material for this device. Pick one "
                    "of the listed inks — or TYPE ANY MATERIAL straight into "
                    "the box: the list is a convenience, not a constraint, "
                    "and whatever you type is recorded word for word. "
                    "Written to setup.txt so the campaign's device class "
                    "lives in the data rather than in folder names. "
                    "Optional, but the run will ask before starting without "
                    "it — leave it BLANK if the sample is genuinely unknown, "
                    "rather than naming something you are not sure of. "
                    "Nothing in detection keys off it yet (see issue #229).")
        self.sldea_vars['electrode'] = electrode
        # Concentration (mL) -- the CNT ink volume (`#276`). This formalises
        # the campaign's folder-name convention (P3_2.5mL_Triazole) into the
        # data, where it can be grouped on.
        ttk.Label(outf, text="Concentration (mL):").grid(row=6, column=0,
                                                         sticky='e')
        conc = ttk.Entry(outf, width=8)
        conc.grid(row=6, column=1, sticky='w', padx=6)
        add_tooltip(conc,
                    "How much CNT ink went on this device — the '2.5mL' in a "
                    "folder name like P3_2.5mL_Triazole, recorded in the run "
                    "instead of in the folder name.\n"
                    "Greyed out for carbon black and eGaIn: those are not "
                    "inks dispensed by volume, so the figure is only "
                    "meaningful for CNT-family inks. When it is greyed the "
                    "run neither asks for it nor writes it to setup.txt.")
        self.sldea_vars['conc_ml'] = conc
        # Says WHY the box is greyed, right beside it -- a disabled field
        # with no explanation is a support question.
        self.sldea_conc_note = tk.Label(outf, text='', fg=MUTED, anchor='w')
        self.sldea_conc_note.grid(row=6, column=2, columnspan=2, sticky='w')
        # Follow the electrode as it is SELECTED and as it is TYPED: the box
        # is free text, so a custom material never fires ComboboxSelected.
        electrode.bind('<<ComboboxSelected>>',
                       lambda _ev: self._sldea_conc_sync())
        electrode.bind('<KeyRelease>', lambda _ev: self._sldea_conc_sync())
        self._sldea_conc_sync()
        # Film thickness (`#398`): t0 for the plot window's field axis,
        # E = V / t0 in V/um. Measured with the film MOUNTED AND
        # PRESTRETCHED (owner decision 2026-10-06), so the number is t0
        # itself and no prestretch is asked for. Blank by default and
        # never greyed: every film has a thickness, whatever the electrode.
        # The row under Concentration, because it describes the device too.
        ttk.Label(outf, text="Film thickness (µm):").grid(row=7, column=0,
                                                          sticky='e')
        thick = ttk.Entry(outf, width=8)
        thick.grid(row=7, column=1, sticky='w', padx=6)
        add_tooltip(thick,
                    "Thickness of the dielectric film in micrometres, "
                    "measured with the film MOUNTED AND PRESTRETCHED on the "
                    "frame, the way the device is tested. That is t0, the "
                    "thickness the plot window's field axis divides the "
                    "voltage by (V/µm), so a stretch ratio is not needed.\n"
                    "Written to setup.txt as 'Film thickness: 50 um'. "
                    "Optional, but the run will ask before starting without "
                    "it: a run with no thickness cannot be plotted against "
                    "the field.")
        self.sldea_vars['thick_um'] = thick
        # Ticked by default (owner decision 2026-10-05): every run on file
        # with monitor readings read NEGATIVE kV with the box unticked and
        # no INVERTED line in setup.txt, i.e. the lab's Trek inverts. Ticked,
        # the run negates the CONTROL voltage only: the HV output and both
        # monitors (which measure the output) then read positive, inside the
        # 0..+kV window the monitor check frames. A preset still sets the
        # box either way; setup.txt records INVERTED.
        self.sldea_trek_inv = tk.BooleanVar(value=True)
        add_tooltip(ttk.Checkbutton(outf, text="Trek inverts (negate "
                                                "control)",
                                    variable=self.sldea_trek_inv),
                    "Tick when the Trek outputs NEGATIVE kV for a positive "
                    "control voltage (inverting amp config/input). The run "
                    "then drives a negative control so the HV output, and "
                    "the V_Out and I_Out monitors, read positive. Ticked by "
                    "default: the lab's Trek inverts. Untick it for an "
                    "amplifier wired non-inverting.").grid(row=8, column=0,
                                                  columnspan=3, sticky='w',
                                                  pady=(4, 0))
        # BELOW the electrode, concentration and film thickness: those
        # define the DEVICE and read as one flow (operator note 2026-08-08:
        # the checkbutton between them broke it); this is a DRIVE setting
        # and comes after. History: it once overlapped the electrode row
        # outright (`#231` moved the field in, `#262` un-stacked it), sat
        # on row 5 until the thickness took it (`#398`), and moved down
        # two more when the three channels took a line of their own
        # (`#403`) under the run folder line (`#402`).

        # Breakdown watchdog (LIVE runs): deliberately slow-to-trip monitor
        # of the Trek I_Out on the scope; sustained overcurrent -> snapshot
        # the breakdown + abort (SG to 0 V, then output off).
        wdf = ttk.LabelFrame(left, text="⚡ Breakdown watchdog (LIVE runs)",
                             padding=6)
        wdf.pack(fill='x', padx=6, pady=(0, 4))
        # Ticked by default (owner decision 2026-10-08, #406): the 100 uA /
        # 3 s rule misses small breakdowns (#219), but it is the only
        # thing that stops a LIVE run on a breakdown, and replayed on the
        # single-layer runs on file it stops none that was not breaking
        # down (healthy runs stayed within 15 uA of their baseline). A
        # preset saved unticked still loads unticked, so "Energize HV?",
        # run.log and setup.txt name the state either way
        # (sldea_profile.watchdog_record).
        self.sldea_wd_on = tk.BooleanVar(value=True)
        add_tooltip(ttk.Checkbutton(wdf, text="Enabled",
                                    variable=self.sldea_wd_on),
                    "Watch the Trek current during a live run; a CONFIRMED "
                    "breakdown captures a frame, then aborts: the run's SG "
                    "channel is set to 0 V and switched off. "
                    "Unticked, only ■ Abort or the end of the run stops a "
                    "run that breaks down; Energize HV? says which. Ignored "
                    "on dry runs.").pack(side=tk.LEFT)
        ttk.Label(wdf, text="Trip (µA):").pack(side=tk.LEFT, padx=(14, 2))
        wd_ua = ttk.Entry(wdf, width=7)
        wd_ua.insert(0, '100')
        wd_ua.pack(side=tk.LEFT)
        add_tooltip(wd_ua, "Current DEVIATION from the run-start baseline "
                           "(median of ~8 reads at 0 kV) at/above this "
                           "counts toward breakdown — cancels the bench's "
                           "standing I_Out offset (−16 µA on the 07-29 "
                           "runs). Falls back to absolute |I| when the "
                           "baseline could not be read. I_Out scale: "
                           "10 V = 2000 µA.")
        self.sldea_vars['wd_ua'] = wd_ua
        ttk.Label(wdf, text="Confirm (s):").pack(side=tk.LEFT, padx=(12, 2))
        wd_s = ttk.Entry(wdf, width=6)
        wd_s.insert(0, '3')
        wd_s.pack(side=tk.LEFT)
        add_tooltip(wd_s, "Current must stay over the trip level for this "
                          "many seconds of consecutive reads before the "
                          "abort fires -- a single dip resets the clock, so "
                          "transients never trip it.")
        self.sldea_vars['wd_s'] = wd_s
        tk.Label(wdf, fg=uc.TEXT_ALERT,
                 text="waits until it is SURE — sustained overcurrent only"
                 ).pack(side=tk.LEFT, padx=12)

        # Continuous monitor log (#157/#189). The watchdog samples the
        # current at 2 Hz on every run and used to discard every sample,
        # so nothing electrical was recorded between snapshots and a
        # breakdown could not even be dated afterwards.
        # The label names the instrument and the quantities on purpose:
        # "telemetry" alone could mean run progress or link health. The
        # FILE keeps its name (#224) -- telemetry.csv is already written by
        # shipped code and referenced in README/BENCH_TEST/the manual, and
        # renaming it would strand every run captured with v1.1.0.
        #
        # THIS LABEL IS DUPLICATED BY HAND and nothing enforces the
        # copies, so changing the text here means changing all of these
        # in the same commit:
        #   docs/manual-src/content.json -- the control entry ("label")
        #   docs/manual-src/content.json -- the inert callout entry
        #        ("widget_text"), a second, separate copy
        #   docs/manual-src/annotate.py  -- the callout matcher; it
        #        matches this literal on-screen string and merely PRINTS
        #        "no match" when it drifts, so the manual silently loses
        #        the callout instead of failing the build
        #   BENCH_TEST.md, section M step 2 -- tells a bench operator to
        #        find this box by name; if it drifts they hunt for a box
        #        title that no longer exists
        # Do NOT trust that list to be complete -- re-derive it, because
        # every previous attempt at this undercounted by one:
        #     git grep -n "Scope kV"
        # Keep such a search ASCII-only. git grep matches BYTES, so the
        # micro sign is two bytes and a pattern like "kV/.A log" matches
        # NOTHING while still looking like it worked.
        # docs/digital-multitool-manual.{html,pdf} carry the label too,
        # but they are GENERATED: the manual pipeline rewrites them at the
        # next version bump. Never hand-edit those.
        telf = ttk.LabelFrame(left, text="📈 Scope kV/µA log (telemetry.csv)",
                              padding=6)
        telf.pack(fill='x', padx=6, pady=(0, 4))
        self.sldea_tel_on = tk.BooleanVar(value=True)
        add_tooltip(ttk.Checkbutton(telf, text="Enabled",
                                    variable=self.sldea_tel_on),
                    "Write the scope's kV/µA continuously to telemetry.csv "
                    "beside data.csv, so the current between snapshots is "
                    "recorded and a breakdown can be dated electrically. "
                    "Needs the scope; works on dry runs too. data.csv and "
                    "everything that reads it are unaffected.").pack(
            side=tk.LEFT)
        ttk.Label(telf, text="Rate (Hz):").pack(side=tk.LEFT, padx=(14, 2))
        tel_hz = ttk.Entry(telf, width=6)
        tel_hz.insert(0, f"{sldea_profile.TELEMETRY_MAX_HZ:g}")
        tel_hz.pack(side=tk.LEFT)
        add_tooltip(tel_hz,
                    f"Samples per second, "
                    f"{sldea_profile.TELEMETRY_MIN_HZ:g}–"
                    f"{sldea_profile.TELEMETRY_MAX_HZ:g}. At the "
                    f"{sldea_profile.TELEMETRY_MAX_HZ:g} Hz default the "
                    f"current rows are FREE — they are the watchdog's own "
                    f"samples, which were previously thrown away. Faster is "
                    f"not offered: it would be new scope traffic inside the "
                    f"live run loop and is not bench-verified. V_Out is read "
                    f"at most every "
                    f"{sldea_profile.TELEMETRY_KV_MIN_PERIOD_S:g} s (a second "
                    f"locked round-trip); nominal_kV is on every row. The "
                    f"rate ACHIEVED is reported in the run log at the end.")
        self.sldea_vars['tel_hz'] = tel_hz

        # Video beside the snapshots (2026-09-23). Off by default: it costs
        # gigabytes. The snapshots keep coming at their scheduled times --
        # taken off the same stream -- so data.csv and every tool reading
        # it are untouched; the video is an addition, never a replacement.
        vidf = ttk.LabelFrame(left, text="🎥 Video beside the snapshots "
                                         "(lossless)", padding=6)
        vidf.pack(fill='x', padx=6, pady=(0, 4))
        self.sldea_vid_on = tk.BooleanVar(value=False)
        add_tooltip(ttk.Checkbutton(vidf, text="Record",
                                    variable=self.sldea_vid_on,
                                    command=self._sldea_refresh),
                    f"Record the whole run as a lossless video "
                    f"({sldea_video.VIDEO_FILENAME}, FFV1, 8-bit grey) "
                    f"beside the snapshots, with every frame's time and "
                    f"commanded kV in {sldea_video.VIDEO_INDEX_FILENAME}. "
                    f"Lossless because compression smears the fine texture "
                    f"edge detection measures. Written to this PC's local "
                    f"disk during the run and moved into the run folder "
                    f"once the HV is off. The snapshots are still taken on "
                    f"schedule, from the same stream.").pack(side=tk.LEFT)
        ttk.Label(vidf, text="fps:").pack(side=tk.LEFT, padx=(14, 2))
        vid_fps = ttk.Entry(vidf, width=5)
        vid_fps.insert(0, f"{sldea_video.VIDEO_FPS_DEFAULT:g}")
        vid_fps.pack(side=tk.LEFT)
        vid_fps.bind('<KeyRelease>', lambda _ev: self._sldea_refresh())
        mb_frame = sldea_video.BYTES_PER_PIXEL_EST * 1920 * 1080 / 1e6
        add_tooltip(vid_fps,
                    f"Frames per second RECORDED, "
                    f"{sldea_video.VIDEO_FPS_MIN:g}–"
                    f"{sldea_video.VIDEO_FPS_MAX:g}. About "
                    f"{mb_frame:.1f} MB per 1080p frame, so 1 fps is "
                    f"~2.5 GB for a "
                    f"40-minute run. The size estimate beside this box "
                    f"follows the staircase above.")
        self.sldea_vars['vid_fps'] = vid_fps
        self.sldea_vid_detect = tk.BooleanVar(value=False)
        add_tooltip(ttk.Checkbutton(
            vidf, text="then detect edges on every frame",
            variable=self.sldea_vid_detect),
            f"When a completed run's video is in place, run the same edge "
            f"detector Edge Review uses on EVERY recorded frame, in a "
            f"separate background program (a long run takes ~0.2 s per "
            f"frame). Writes {sldea_video.VIDEO_EDGES_FILENAME} and "
            f"{sldea_video.VIDEO_PLOT_FILENAME} into the run folder; "
            f"data.csv is not touched. No review queue: every row carries "
            f"the detector's own confidence and needs-review verdict.").pack(
            side=tk.LEFT, padx=(14, 0))
        self.sldea_vid_info = tk.Label(vidf, text='', fg=MUTED)
        self.sldea_vid_info.pack(side=tk.LEFT, padx=12)

        # The run row, the background job's line and the camera line stay
        # one pack column: _sldea_job_show packs the job line before the
        # camera line, and sldea_video_btn_sync re-packs Video review...
        # as the run row's last slave.
        runarea = ttk.Frame(f)
        runarea.pack(fill='x')
        runf = ttk.Frame(runarea)
        runf.pack(fill='x', padx=10, pady=(4, 6))
        self._sldea_build_run_row(runf, runarea)

        logf = ttk.LabelFrame(f, text="Run log", padding=6)
        logf.pack(fill='both', expand=True, padx=10, pady=8)
        self.sldea_log = tk.Text(logf, height=8, state='disabled')
        self.sldea_log.pack(fill='both', expand=True)

        self._sldea_dry_toggle()
        self._sldea_refresh()
        self.notebook.bind('<<NotebookTabChanged>>',
                           lambda _ev: self._sldea_cam_line_refresh(),
                           add='+')
        for w in (f, runarea):
            w.bind('<Enter>', lambda _ev: self._sldea_cam_line_refresh(),
                   add='+')
        self._sldea_cam_line_refresh()
        # The run folder line (#402) checks again when a tab is selected:
        # another PC may have written a run there meanwhile. Not on <Enter>,
        # which fires at every move between the tab's widgets and would
        # stat the share each time.
        self.notebook.bind('<<NotebookTabChanged>>',
                           lambda _ev: self._sldea_folder_refresh(), add='+')
        self._sldea_folder_refresh()

    def _sldea_build_run_row(self, runf, column):
        """The run row in `runf`, then the background job's line and the
        camera line under it in `column`, the pack column that holds
        `runf` (#403). Nothing here changed from the single-column tab
        but the parents."""
        self.sldea_dryrun = tk.BooleanVar(value=True)
        self.sldea_dry_cb = tk.Checkbutton(
            runf, text="DRY RUN — HV OFF", variable=self.sldea_dryrun,
            command=self._sldea_dry_toggle, font=('TkDefaultFont', 10, 'bold'),
            indicatoron=True, padx=6)
        # the same drawn box as every ttk checkbox (#407): on X11 the
        # classic indicator is a square filled with selectcolor, which is
        # this box's own background, so DRY and LIVE drew the same square
        mark_classic_checkbutton(self.sldea_dry_cb)
        self.sldea_dry_cb.pack(side=tk.LEFT, padx=4)
        self.sldea_run_btn = tk.Button(runf, text="▶ Run", command=self.sldea_run,
                                       font=('TkDefaultFont', 10, 'bold'),
                                       fg='white', width=16)
        self.sldea_run_btn.pack(side=tk.LEFT, padx=8)
        self.sldea_abort_btn = ttk.Button(runf, text="■ Abort",
                                          command=self.sldea_abort,
                                          state='disabled')
        self.sldea_abort_btn.pack(side=tk.LEFT)
        self.sldea_autoproc = tk.BooleanVar(value=True)
        add_tooltip(ttk.Checkbutton(runf, text="Auto-open Edge Review",
                                    variable=self.sldea_autoproc),
                    "When the run completes with frames captured, launch the "
                    "SLDEA Edge Review program on it and start a default "
                    "detection pass (human review still in the loop).").pack(
            side=tk.LEFT, padx=10)
        add_tooltip(ttk.Button(runf, text="🔍 Edge Review…",
                               command=lambda:
                               self._sldea_open_edge_review(None)),
                    "Open the offline edge-detection/review program on a "
                    "finished run (defaults to the output dir's newest "
                    "run).").pack(side=tk.LEFT)
        add_tooltip(ttk.Button(runf, text="🎚 Tune params…",
                               command=lambda: self._sldea_open_tuner(None)),
                    "Live slider tuner: baseline / mid-run / late frames "
                    "with the current outlines, redrawn as you drag the "
                    "thresholds. Save writes them into the run's setup.txt "
                    "for Edge Review.").pack(side=tk.LEFT, padx=(8, 0))
        add_tooltip(ttk.Button(runf, text="📊 Plot runs…",
                               command=lambda: self._sldea_open_plot(None)),
                    "Put several finished runs on one figure: pick the runs, "
                    "tick what to draw, watch it redraw. Export writes the "
                    "figure — PNG at a dpi you set (300 by default) or SVG — "
                    "and the tidy per-snapshot CSV behind it, so the figure "
                    "can be traced back to its numbers. Area "
                    "needs reviewed runs; current and power work on raw "
                    "ones.").pack(side=tk.LEFT, padx=(8, 0))
        self.sldea_status = tk.Label(runf, text="idle", anchor='w', fg=MUTED)
        self.sldea_status.pack(side=tk.LEFT, padx=12)
        # The live view (#376), at the far right and packed AFTER the
        # status: the status line carries the run's alarms ("NOT ZEROED"),
        # so it keeps its place and its claim on the row's width, and on
        # a narrow window it is this button that gets squeezed.
        add_tooltip(ttk.Button(runf, text="Live view…",
                               command=lambda: sldea_liveview.notify(
                                   self, 'open')),
                    "The camera during a run: a video run's stream, "
                    "or a stills-only run's newest still labelled with its "
                    "age, with the commanded kV and the exposure of the "
                    "frame shown. It opens by itself when a run starts and "
                    "keeps the last frame after it ends. It only reads "
                    "frames the run already holds and never opens the "
                    "camera, so closing it never affects the run."
                    ).pack(side=tk.RIGHT, padx=(8, 4))
        # The video review of the run this tab FINISHED last (#395), next
        # to Live view... and launched like the tools on the left. Packed
        # AFTER Live view..., so a row too short for everything takes its
        # room from this button first: the status line and Live view...
        # keep exactly what they had before it existed, during a run and
        # after one that ended on a long alarm (measured: beside Plot
        # runs..., it left Live view... 6 px during a run in the default
        # window and pushed it off the row after "NOT ZEROED"). HIDDEN
        # while a run is going, since it opens the last finished run only.
        # Grey until a run that recorded video has ended here, and again
        # after a run without video: sldea_video_after_run moves it on as
        # each run ends, sldea_video_btn_sync shows and hides it. The
        # reviews it started are kept per run folder, so a second press
        # while one is still open starts no second window.
        self._sldea_video_run = None
        self._sldea_video_rec_seen = None
        self._sldea_video_reviews = {}
        self.sldea_video_btn = ttk.Button(
            runf, text="🎞 Video review…",
            command=self._sldea_open_video_review, state='disabled')
        add_tooltip(self.sldea_video_btn,
                    "Review the video of the last run this tab finished, "
                    "when that run recorded one: the frames the detector "
                    "doubts, or that disagree with the run's accepted "
                    "stills. It opens as its own program, so it stays open "
                    "if this app closes. Grey until a run with video has "
                    "ended here, and hidden while a run is going. The "
                    "recording reaches the run folder only once a separate "
                    "program has moved it there after the run; a press "
                    "before then says so. Older runs: the plot window's "
                    "right-click menu, or "
                    "Edge Review.").pack(side=tk.RIGHT, padx=(8, 0))

        # The background video job's line (#396), under the run row: the
        # post-run move of a recording into the run folder (with its edge
        # detection), then a re-run after Edge Review's Save, each as its
        # program reports it (_sldea_job_watch). A line of its own, never
        # the status above: that one carries the run's alarms ("NOT
        # ZEROED"), which a progress line must not overwrite. Packed the
        # first time a job reports (_sldea_job_show, before the camera
        # line), so a session without video looks as it did.
        self.sldea_job_line = tk.Label(column, text="", anchor='w',
                                       justify='left', fg=MUTED,
                                       wraplength=1100)

        # The camera settings a run started now would use (2026-10-02). A
        # run takes its exposure and gain from the Webcam tab's entry
        # boxes, and nothing on this tab said so: the 2026-10-01 run went
        # out at exposure 3 with no screen showing that number. Refreshed
        # whenever a tab is selected and whenever the pointer comes onto
        # this tab (the Webcam tab fills its boxes from the camera in a
        # background job at startup, possibly after this tab is showing);
        # it reads two entry boxes and the lock dict, never the camera.
        self.sldea_cam_line = tk.Label(column, text="", anchor='w',
                                       justify='left', fg=MUTED,
                                       wraplength=1100)
        self.sldea_cam_line.pack(fill='x', padx=14, pady=(0, 2))

    def _sldea_build_profile(self):
        try:
            g = lambda k: self.sldea_vars[k].get()
            p = SldeaProfile(
                start_kv=float(g('start_kv')), end_kv=float(g('end_kv')),
                step_kv=float(g('step_kv')), ramp_s=float(g('ramp_s')),
                landing_s=float(g('landing_s')), settle_s=float(g('settle_s')),
                snap_lead_s=float(g('snap_lead_s')),
                repeat=int(float(g('repeat'))),
                updown=self.sldea_updown.get(),
                baseline=True)
            return p, None
        except (ValueError, KeyError) as e:
            return None, str(e)

    def _sldea_refresh(self):
        p, err = self._sldea_build_profile()
        self._sldea_profile = p
        if p:
            self.sldea_summary.config(
                text=p.summary() + "   |   control 0–"
                f"{control_v_for_kv(max(p.levels)):g} V", fg=uc.TEXT_ACCENT)
        else:
            self.sldea_summary.config(text=f"⚠ {err}", fg=uc.TEXT_ALERT)
        self._sldea_video_info(p)
        self._sldea_redraw()

    def _sldea_draw_marker(self, c, tag, x, y, r, tags=()):
        """One snapshot marker (shape + Tol fill + black edge) on canvas `c`.
        The preview, its legend and the field-row glyphs all draw through
        here, so the three can never disagree."""
        shape, fill, _label = sldea_preview.MARKERS[tag]
        kind, coords = sldea_preview.marker_coords(shape, x, y, r)
        make = c.create_oval if kind == 'oval' else c.create_polygon
        return make(*coords, fill=fill, outline=sldea_preview.OUTLINE,
                    width=1, tags=tags)

    def _sldea_ui_scale(self):
        """Screen px per 96-dpi px (1.0 on a standard display). Tk scales
        FONTS with the display's dpi but not raw pixel sizes, so the
        preview's markers and margins are multiplied by this to stay in
        proportion to its text."""
        try:
            f = float(self.root.tk.call('tk', 'scaling')) / (96 / 72)
        except (tk.TclError, ValueError):
            return 1.0
        return min(3.0, max(1.0, f))

    def _sldea_glyph(self, parent, tag, r=5):
        """A small canvas showing `tag`'s preview marker, to sit beside the
        field that times that snapshot."""
        r *= self._sldea_ui_scale()
        size = int(2 * 1.35 * r) + 4
        try:
            bg = ttk.Style().lookup('TFrame', 'background') or None
        except tk.TclError:
            bg = None
        g = tk.Canvas(parent, width=size, height=size, highlightthickness=0,
                      **({'bg': bg} if bg else {}))
        self._sldea_draw_marker(g, tag, size / 2, size / 2, r)
        return g

    def _sldea_video_info(self, p):
        """The video frame's size line: what this staircase will cost on
        disk at the typed rate, so gigabytes are never a surprise."""
        lbl = getattr(self, 'sldea_vid_info', None)
        if lbl is None:
            return
        if not self.sldea_vid_on.get():
            lbl.config(text="off — snapshots only")
            return
        fps = sldea_video.clamp_fps(self.sldea_vars['vid_fps'].get())
        if p is None:
            lbl.config(text=f"{fps:g} fps")
            return
        size = sldea_video.fmt_bytes(
            sldea_video.estimate_bytes(p.total_duration_s, fps))
        lbl.config(text=f"{fps:g} fps · ≈ {size} for this "
                        f"{fmt_duration(p.total_duration_s)} run")

    def _sldea_redraw(self):
        c = self.sldea_canvas
        c.delete('all')
        self._sldea_marks = []
        p = self._sldea_profile
        w = c.winfo_width()
        h = c.winfo_height()
        w = w if w > 50 else 700           # guard an unrealized canvas (width 1)
        h = h if h > 50 else 240
        font = self.SLDEA_PREVIEW_FONT
        fnt = getattr(self, '_sldea_fnt', None)
        if fnt is None:                        # measured once, not per redraw
            fnt = self._sldea_fnt = tkfont.Font(root=c, font=font)
        lh = fnt.metrics('linespace')
        k = self._sldea_ui_scale()
        vtop = (max([p.end_kv] + p.levels) or 1.0) if p else 1.0
        # margins from the font, not constants: Tk grows text with the
        # display dpi, and fixed pixels crowded the rows on a scaled screen.
        # mT holds two rows: the legend on top, the playhead's clock below.
        mL = max(52, fnt.measure(f"{vtop:g} kV") + 14)
        mR, mT, mB = 14, 2 * lh + 10, lh + 10
        x0, y0, x1, y1 = mL, mT, w - mR, h - mB
        c.create_line(x0, y1, x1, y1)
        c.create_line(x0, y0, x0, y1)
        if not p:
            c.create_text(w / 2, h / 2, text="enter valid values", fill=MUTED)
            self._sldea_plot = None
            return
        total = p.total_duration_s or 1.0
        self._sldea_plot = {'x0': x0, 'x1': x1, 'y0': y0, 'y1': y1,
                            'total': total}
        vmax = max([p.end_kv] + p.levels) or 1.0
        pts = sldea_preview.staircase(p, x0, y0, x1, y1)
        if pts:
            c.create_line(*pts, fill=sldea_preview.LINE, width=2)
        marks = sldea_preview.snapshot_points(p, x0, y0, x1, y1)
        landing = [(x, y) for x, y, s in marks if s['step'] > 0]
        r = sldea_preview.marker_radius(
            landing,
            r_min=sldea_preview.R_MIN * k, r_max=sldea_preview.R_MAX * k)
        # The pointer's reach is the radius the markers had before #401,
        # plus 3 px, so the smaller markers are no harder to hover.
        self._sldea_reach = sldea_preview.marker_radius(
            landing, r_min=sldea_preview.HOVER_R_MIN * k,
            r_max=sldea_preview.HOVER_R_MAX * k) + 3
        # time order: the baseline lands on top of the warm-up ring it
        # shares 0 kV with, and each landing's markers over the one before
        for x, y, s in marks:
            self._sldea_draw_marker(c, s['tag'], x, y, r,
                                    tags=('marker', f"marker-{s['tag']}"))
            self._sldea_marks.append((x, y, r, s))
        c.create_text(x0 - 6, y0, text=f"{vmax:g} kV", anchor='e',
                      font=font)
        # clear of the baseline diamond, which sits on the origin
        c.create_text(x0 - 6 - 1.25 * r, y1, text="0", anchor='e', font=font)
        c.create_text(x1, y1 + 4, text=fmt_duration(total), anchor='ne',
                      font=font, fill=MUTED)
        ly = 4 + lh / 2                          # legend row, top margin
        frames = c.create_text(x0, ly, anchor='w', font=font, fill=MUTED,
                               text=f"{p.n_frames} frames")
        self._sldea_draw_legend(c, sldea_preview.legend_tags(p),
                                c.bbox(frames)[2] + 22, ly, k)
        if self._sldea_running:                # keep the playhead through a redraw
            self._sldea_draw_cursor(self._sldea_elapsed)

    def _sldea_draw_legend(self, c, tags, left, y, k=1.0):
        """Marker legend from x=`left`, left to right, glyphs scaled by the
        display factor `k`. Anchored LEFT on purpose: the tab scrolls
        sideways when the window is narrower than its widest row, and a
        right-aligned legend went off-screen."""
        r = sldea_preview.R_LEGEND * k
        x = left
        for tag in tags:
            self._sldea_draw_marker(c, tag, x + 1.4 * r, y, r, tags='legend')
            item = c.create_text(x + 2.8 * r + 5, y, anchor='w',
                                 text=sldea_preview.MARKERS[tag][2],
                                 font=self.SLDEA_PREVIEW_FONT, fill=uc.TEXT,
                                 tags='legend')
            x = c.bbox(item)[2] + 16 * k

    def _sldea_hover(self, ev):
        """Describe the snapshot(s) under the pointer in a box by the cursor.
        Every marker within reach is listed, because the warm-up frame and
        the baseline share 0 kV and overlap by design."""
        c = self.sldea_canvas
        c.delete('hover')
        p = self._sldea_profile
        if not p or not self._sldea_marks:
            return
        reach = self._sldea_reach
        near = [(abs(x - ev.x) + abs(y - ev.y), s)
                for x, y, _r, s in self._sldea_marks
                if abs(x - ev.x) <= reach and abs(y - ev.y) <= reach]
        if not near:
            return
        near.sort(key=lambda d: (d[0], -d[1]['t']))
        text = "\n".join(sldea_preview.describe(s, p)
                         for _d, s in near[:3])
        item = c.create_text(ev.x + 14, ev.y + 12, anchor='nw', text=text,
                             font=self.SLDEA_PREVIEW_FONT, fill='#000',
                             justify='left', tags='hover')
        bx0, by0, bx1, by1 = c.bbox(item)
        # keep the box on the canvas: flip left/up at the far edges
        dx = -(bx1 - bx0) - 28 if bx1 + 4 > c.winfo_width() else 0
        dy = -(by1 - by0) - 24 if by1 + 4 > c.winfo_height() else 0
        c.move(item, dx, dy)
        bx0, by0, bx1, by1 = c.bbox(item)
        box = c.create_rectangle(bx0 - 4, by0 - 3, bx1 + 4, by1 + 3,
                                 fill='#FFFFFF', outline='#000000',
                                 tags='hover')
        c.tag_lower(box, item)

    def _sldea_draw_cursor(self, elapsed):
        """Draw/move the run playhead -- a scrolling vertical line at the
        current test time -- on the preview (tagged so only it is redrawn).
        Dashed black: it used to be the pre-ramp dots' red."""
        c = self.sldea_canvas
        c.delete('cursor')
        pl = self._sldea_plot
        if not pl or pl['total'] <= 0:
            return
        frac = min(1.0, max(0.0, elapsed / pl['total']))
        x = pl['x0'] + (pl['x1'] - pl['x0']) * frac
        c.create_line(x, pl['y0'], x, pl['y1'], fill=sldea_preview.PLAYHEAD,
                      width=1, dash=(4, 3), tags='cursor')
        c.create_text(x, pl['y0'] - 3, text=fmt_duration(elapsed), anchor='s',
                      fill=sldea_preview.PLAYHEAD,
                      font=self.SLDEA_PREVIEW_FONT, tags='cursor')

    def _sldea_animate_cursor(self):
        """Main-thread ~10 Hz loop scrolling the cursor while a run is on."""
        if not self._sldea_running:
            self.sldea_canvas.delete('cursor')
            return
        self._sldea_draw_cursor(self._sldea_elapsed)
        self.root.after(100, self._sldea_animate_cursor)

    def _sldea_dry_toggle(self):
        # The checkbox TEXT must state the current mode, not just tint it:
        # in LIVE mode it used to still read 'DRY RUN — HV OFF' (audit
        # 2026-07-25 — color was the only signal).
        if self.sldea_dryrun.get():
            self.sldea_dry_cb.config(text="DRY RUN — HV OFF",
                                     bg=uc.ROW_DRY, fg=uc.TEXT,
                                     selectcolor=uc.ROW_DRY)
            self.sldea_run_btn.config(text="▶ Run (DRY)", bg=uc.FILL_DRY,
                                      activebackground=uc.FILL_DRY_ACTIVE,
                                      activeforeground=uc.TEXT_ON_FILL)
        else:
            self.sldea_dry_cb.config(text="⚡ LIVE — HV WILL BE DRIVEN",
                                     bg=uc.ROW_LIVE, fg=uc.TEXT,
                                     selectcolor=uc.ROW_LIVE)
            self.sldea_run_btn.config(text="▶ Run — LIVE HV", bg=uc.FILL_LIVE,
                                      activebackground=uc.FILL_LIVE_ACTIVE,
                                      activeforeground=uc.TEXT_ON_FILL)

    def _sldea_out_locked(self):
        """True (+ a note) while an SLDEA run is on, LIVE or DRY: Output
        dir's Browse and New folder... wait for it to end (#394).

        The run keeps writing to the folder it started in, but the box also
        aims Edge Review..., Tune params... and Plot runs..., and a preset
        Save stores it, so a change mid-run would point those at a folder
        the run is not using. New folder... can also chain several modal
        prompts, and the Abort button cannot be clicked until they all
        close. Refused here in the handlers, like a mid-run preset load
        (sldea_load_preset), so the run's start and end paths are
        untouched."""
        if not self._sldea_running:
            return False
        messagebox.showinfo(
            "SLDEA Output dir",
            "A run is in progress. It keeps writing to the folder it "
            "started in, so changing Output dir now would not move it, and "
            "Edge Review…, Tune params… and Plot runs… would open on a "
            "folder the run is not using.\n\nWait for the run to finish, or "
            "■ Abort first.")
        return True

    def _sldea_browse_out(self):
        # opens at the folder in the box (#394); it used to open at the
        # process's working directory whatever the box said
        if self._sldea_out_locked():
            return
        browse_folder(self.sldea_outdir, parent=self.root)

    def _sldea_new_folder(self):
        if self._sldea_out_locked():
            return
        self._new_folder_into(self.sldea_outdir, "Output dir")

    # The run folder line under Run name (#402). Its check is two stats in
    # the run folder, on a thread, once the typing has paused, one at a
    # time: a stat on a share that has gone away can block for minutes,
    # and on the Tk thread that would freeze the window at every
    # keystroke. A check with no answer after SLDEA_FOLDER_SLOW_S says so
    # on the line and keeps waiting at a slower pace. Once the boxes name
    # another folder, a check that slow is left to finish on its own and
    # the folder named now is checked instead (#402 review), so a new
    # check goes out at most once per SLDEA_FOLDER_SLOW_S however long a
    # share hangs. While a run is on, the line names the folder that run
    # writes to instead of judging the boxes.
    SLDEA_FOLDER_PAUSE_MS = 300
    SLDEA_FOLDER_POLL_MS = 100
    SLDEA_FOLDER_SLOW_S = 2.0
    SLDEA_FOLDER_RUN_MS = 500
    # The line's colors (ui_colors, #462): the muted gray, and the alert
    # brown for a warning (4.8:1 as text on the bench's #d9d9d9).
    SLDEA_FOLDER_COLORS = {'ok': MUTED, 'warn': uc.TEXT_ALERT}

    def _sldea_folder_boxes(self):
        """(Output dir, Run name) as the line reads them. The name comes
        from its variable: Tcl runs the newest trace on a variable first,
        so while this line's trace runs, the Entry still shows the text
        from before the change."""
        return (self.sldea_outdir.get(),
                self.sldea_runname_var.get().strip())

    def _sldea_folder_stuck(self, job):
        """Has this check been out longer than SLDEA_FOLDER_SLOW_S?"""
        return bool(job is not None and not job['done']
                    and time.monotonic() - job['t0']
                    > self.SLDEA_FOLDER_SLOW_S)

    def _sldea_folder_slow(self, folder):
        """True while the check of `folder` has been out longer than
        SLDEA_FOLDER_SLOW_S. A check of another folder never makes the
        line say "not answering" (#402 review): the line describes the
        folder the boxes name now."""
        job = self._sldea_folder_job
        return (job is not None and job['folder'] == folder
                and self._sldea_folder_stuck(job))

    def _sldea_folder_writing(self):
        """The folder the run in progress writes to: the worker's own, once
        its run.log is live (exact for a blank name too), else the boxes
        sldea_run read when Run was pressed -> (folder, exact)."""
        runlog = getattr(self, '_sldea_runlog', None)
        if runlog:
            return os.path.dirname(runlog), True
        where = getattr(self, '_sldea_folder_run', None)
        if where:
            return sldea_profile.run_folder(*where), bool(where[1])
        return sldea_profile.run_folder(*self._sldea_folder_boxes()), False

    def _sldea_folder_redraw(self):
        """Draw the line for what the boxes name now, from the last check
        of that folder when there is one, or, while a run is on, for the
        folder that run writes to -> (Output dir, Run name)."""
        outdir, name = self._sldea_folder_boxes()
        if self._sldea_running:
            folder, exact = self._sldea_folder_writing()
            text, warn, full = sldea_profile.run_folder_writing_line(
                folder, fits=self._sldea_folder_fits())
            self.sldea_folder_line.config(
                text=text,
                fg=self.SLDEA_FOLDER_COLORS['warn' if warn else 'ok'])
            self._sldea_folder_tip.text = full
            if not exact and self._sldea_folder_run_id is None:
                # a blank name's folder is stamped by the worker: look again
                self._sldea_folder_run_id = self.root.after(
                    self.SLDEA_FOLDER_RUN_MS, self._sldea_folder_run_tick)
            return outdir, name
        folder = sldea_profile.run_folder(outdir, name)
        seen = self._sldea_folder_seen
        self._sldea_folder_show(
            outdir, name, seen[1] if seen and seen[0] == folder else None,
            slow=self._sldea_folder_slow(folder))
        return outdir, name

    def _sldea_folder_run_tick(self):
        self._sldea_folder_run_id = None
        if self._sldea_running:
            try:
                self._sldea_folder_redraw()
            except Exception:
                pass

    def _sldea_folder_wanted(self, outdir, name):
        """Is there anything to check for this folder? A typed name it can
        use, or a blank name on the share, whose mount is checked (#402
        review), and never while a run is on. Text only, no file system
        call."""
        if self._sldea_running:
            return False
        if name:
            return not sldea_profile.run_name_problem(name)
        return output_folder.on_share(sldea_profile.run_folder(outdir, name),
                                      sldea_share_mount())

    def _sldea_folder_refresh(self, *_args):
        """Redraw the run folder line from the two boxes now, then check
        that folder once the typing pauses. A trace, a tab change, the
        start of a run and its end call this; it never raises, it is a
        label."""
        try:
            outdir, name = self._sldea_folder_redraw()
            self._sldea_folder_unpause()
            if self._sldea_folder_wanted(outdir, name):
                self._sldea_folder_pause = self.root.after(
                    self.SLDEA_FOLDER_PAUSE_MS, self._sldea_folder_paused)
        except Exception:
            pass

    def _sldea_folder_unpause(self):
        """Cancel the pause the last key armed, if it still waits."""
        pause, self._sldea_folder_pause = self._sldea_folder_pause, None
        if pause is not None:
            try:
                self.root.after_cancel(pause)
            except Exception:
                pass

    def _sldea_folder_paused(self):
        """The pause after the last key is up: check the folder."""
        self._sldea_folder_pause = None
        self._sldea_folder_check()

    def _sldea_folder_show(self, outdir, name, found, slow=False):
        text, warn, full = sldea_profile.run_folder_line(
            outdir, name, found, slow, fits=self._sldea_folder_fits(),
            mount=sldea_share_mount())
        self.sldea_folder_line.config(
            text=text, fg=self.SLDEA_FOLDER_COLORS['warn' if warn else 'ok'])
        self._sldea_folder_tip.text = full

    def _sldea_folder_fits(self):
        """fits(text): does one line of text fit the run folder line's
        width, in its font? None before Tk has laid the line out, and
        run_folder_line then counts characters until the <Configure> that
        gives it a width redraws it."""
        line = self.sldea_folder_line
        width = line.winfo_width()
        if width <= 1:
            return None
        room = width - 2 * sum(line.winfo_pixels(line.cget(opt)) for opt in
                               ('borderwidth', 'highlightthickness', 'padx'))
        measure = self._sldea_folder_font.measure
        return lambda text: measure(text) <= room

    def _sldea_folder_resized(self, event):
        """<Configure> of the line: fit its text to its new width. The text
        never changes its size (width=1, height=2), so this cannot loop."""
        if event.width == self._sldea_folder_width:
            return
        self._sldea_folder_width = event.width
        try:
            self._sldea_folder_redraw()
        except Exception:
            pass

    def _sldea_folder_abandon(self):
        """Leave the check out now to finish on its own thread, into its own
        dict, which nothing reads any more, and stop polling it."""
        self._sldea_folder_job = None
        if self._sldea_folder_poll_id is not None:
            try:
                self.root.after_cancel(self._sldea_folder_poll_id)
            except Exception:
                pass
            self._sldea_folder_poll_id = None

    def _sldea_folder_check(self):
        """Send the check of the run folder the boxes name out on its
        thread, or, while one is still out, ask for another when it is
        back. A check stuck on a folder the boxes no longer name is
        abandoned instead of waited for.

        When the poll calls this itself, a key's pause may still wait: it
        is cancelled, as this check reads the boxes now and a later key
        arms another. Left to run, it asked for the same folder again once
        this check was back, and the line's <Destroy> could not cancel it
        (#459)."""
        self._sldea_folder_unpause()
        try:
            outdir, name = self._sldea_folder_boxes()
            if not self._sldea_folder_wanted(outdir, name):
                return
            folder = sldea_profile.run_folder(outdir, name)
            mount = sldea_share_mount()
        except Exception:
            return
        job = self._sldea_folder_job
        if job is not None:
            if job['folder'] == folder or not self._sldea_folder_stuck(job):
                job['again'] = True
                return
            self._sldea_folder_abandon()
        job = {'folder': folder, 'outdir': outdir, 'name': name,
               'mount': mount, 'found': None, 'done': False,
               'again': False, 't0': time.monotonic()}
        self._sldea_folder_job = job
        threading.Thread(target=_sldea_folder_look, args=(job,),
                         name='sldea-run-folder-line', daemon=True).start()
        self._sldea_folder_next(self.SLDEA_FOLDER_POLL_MS)

    def _sldea_folder_next(self, ms):
        try:
            self._sldea_folder_poll_id = self.root.after(
                ms, self._sldea_folder_poll)
        except Exception:
            self._sldea_folder_poll_id = None

    def _sldea_folder_poll(self):
        """Read the check's answer on the Tk thread, and show it when the
        boxes still name that folder."""
        self._sldea_folder_poll_id = None
        job = self._sldea_folder_job
        if job is None:
            return
        try:
            if not job['done']:
                stuck = self._sldea_folder_stuck(job)
                if stuck:
                    outdir, name = self._sldea_folder_boxes()
                    if sldea_profile.run_folder(outdir, name) != \
                            job['folder']:
                        # stuck on a folder the boxes no longer name: it
                        # has no claim on the line (#402 review)
                        self._sldea_folder_abandon()
                        self._sldea_folder_redraw()
                        self._sldea_folder_check()
                        return
                    self._sldea_folder_redraw()
                self._sldea_folder_next(
                    self.SLDEA_FOLDER_POLL_MS * (5 if stuck else 1))
                return
            self._sldea_folder_job = None
            self._sldea_folder_seen = (job['folder'], job['found'])
            outdir, name = self._sldea_folder_redraw()
            now = sldea_profile.run_folder(outdir, name)
            if job['again'] or now != job['folder']:
                self._sldea_folder_check()
        except Exception:
            pass

    def _sldea_folder_stop(self, _event=None):
        """<Destroy> of the line: cancel its timers, so none fires into a
        window that is gone. A check still out on its thread finishes on
        its own; it holds nothing of the app's."""
        for attr in ('_sldea_folder_pause', '_sldea_folder_poll_id',
                     '_sldea_folder_run_id'):
            job = getattr(self, attr, None)
            setattr(self, attr, None)
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass

    # The SLDEA tab's built-in Output dir: the lab share as the Linux bench
    # mounts it (SCPI_SLDEA_DIR overrides the box per PC). New folder... on
    # every tab reads the share's mount point off it, to refuse a folder on
    # the bare mount point while the share is not mounted (#394).
    SLDEA_SHARE_DIR = '/mnt/shareDrive/robot_incubator/SLDEA_data'

    def _new_folder_into(self, var, box):
        """New folder... on any tab (#394): make a folder inside the one in
        `var` and put it there; the status bar names the folder made.
        -> its path, or None when nothing was made.

        Refused on every tab while a LIVE SLDEA run drives the HV (the
        v1.4.4 HV-safety review, 2026-10-07): making the folder checks and
        writes the share on the Tk thread, and the run's worker reaches Tk
        through root.after, which waits for this thread (a 2 s block held
        a worker's root.after for 1.99 s, measured), so a stalled share
        would hold up the run's staircase and watchdog for as long as it
        stalls. The SLDEA tab's own pickers refuse during any run
        (_sldea_out_locked)."""
        if getattr(self, '_sldea_live_ch', None) is not None:
            messagebox.showinfo(
                "New folder",
                "A LIVE SLDEA run is driving the HV. New folder… waits for "
                "it to end: making a folder checks the share from this "
                "window, and a slow share would hold up the run.\n\nWait "
                "for the run to finish, or ■ Abort first.")
            return None
        path = new_folder(var, box, parent=self.root,
                          share=self.SLDEA_SHARE_DIR)
        if path and hasattr(self, 'status_bar'):
            self.status_bar.config(text=f"New folder made: {path}")
        return path

    def _sldea_conc_applicable(self, electrode=None):
        """Does Concentration (mL) mean anything for the chosen electrode?

        The rule itself lives in sldea_profile.concentration_applies so the
        widget state, the run-start question and what setup.txt records all
        read the SAME decision (`#276`).
        """
        if electrode is None:
            electrode = self.sldea_vars['electrode'].get()
        return sldea_profile.concentration_applies(electrode)

    def _sldea_conc_sync(self):
        """Grey/ungrey Concentration (mL) to follow the electrode.

        The typed value is deliberately NOT cleared when the box greys: an
        operator flipping between materials would lose it, and a greyed
        value is never asked about nor written to setup.txt anyway.
        """
        ok = self._sldea_conc_applicable()
        self.sldea_vars['conc_ml'].config(state='normal' if ok else 'disabled')
        self.sldea_conc_note.config(
            text='' if ok else "— not an ink; nothing recorded for this "
                               "electrode")

    # ---- Named run-configuration presets (`#265`) ------------------------
    # A widget-level snapshot of this tab, stored in the shared presets/
    # library by sldea_presets.py -- the same storage conventions as the
    # sig-gen presets and the bench profiles. Values are collected as the
    # raw strings in the boxes (bench_profiles' rule) so Save never fails
    # on a half-typed field.
    #
    # NOT in a preset: the run name (it identifies one run) and the
    # DRY/LIVE state (a preset must never re-arm the HV). A load therefore
    # forces the tab back to DRY -- see _sldea_apply_preset.

    def _sldea_preset_targets(self):
        """{preset field key -> widget or Tk variable} for every field.

        sldea_presets owns the field LIST; this owns where each one lives on
        screen. Both directions of drift are caught by the collector below
        raising KeyError, and by the source-scan test in
        tests/test_sldea_presets.py.
        """
        targets = dict(self.sldea_vars)          # entries + comboboxes
        targets.update({
            'outdir': self.sldea_outdir,
            'updown': self.sldea_updown,
            'trek_inv': self.sldea_trek_inv,
            'wd_on': self.sldea_wd_on,
            'tel_on': self.sldea_tel_on,
            'autoproc': self.sldea_autoproc,
            'vid_on': self.sldea_vid_on,
            'vid_detect': self.sldea_vid_detect,
        })
        return targets

    def _sldea_collect_preset(self):
        """The tab's current settings as a complete preset snapshot."""
        targets = self._sldea_preset_targets()
        return {key: targets[key].get() for key in sldea_presets.ALL_FIELDS}

    def _sldea_apply_preset(self, fields):
        """Push a loaded preset's fields into the widgets.

        Only the keys the preset actually carried are touched; anything
        absent keeps whatever is on screen (the caller reports that). The
        DRY/LIVE toggle is then forced back to DRY regardless of what it
        was: reconfiguring a run and re-arming the high voltage stay two
        separate, deliberate acts.
        """
        targets = self._sldea_preset_targets()
        # Concentration (mL) may currently be greyed (`#276`), and a
        # disabled ttk.Entry refuses a programmatic write. Enable it for the
        # duration; the sync at the end sets its real state from whatever
        # electrode this preset just loaded.
        self.sldea_vars['conc_ml'].config(state='normal')
        for key, value in fields.items():
            w = targets.get(key)
            if w is None:
                continue
            if key in sldea_presets.BOOL_FIELDS:
                w.set(bool(value))
            elif isinstance(w, ttk.Entry) and not isinstance(w, ttk.Combobox):
                self._set_entry(w, value)
            else:                                # Combobox or StringVar
                w.set(value)
        self._sldea_conc_sync()
        self.sldea_dryrun.set(True)
        self._sldea_dry_toggle()
        self._sldea_refresh()

    def sldea_refresh_presets(self):
        """Reload the preset list into the combobox."""
        try:
            names = self.sldea_presets.names()
        except Exception:                        # unreadable share, say so
            names = []                           # rather than fail the tab
        self.sldea_preset_select['values'] = names
        if names and self.sldea_preset_select.get() not in names:
            self.sldea_preset_select.set(names[0])
        elif not names:
            self.sldea_preset_select.set('')

    def sldea_save_preset(self):
        name = self.sldea_preset_name.get().strip()
        if not name:
            messagebox.showerror("SLDEA preset", "Enter a preset name first")
            return
        if name in self.sldea_presets.names() and not messagebox.askyesno(
                "SLDEA preset", f"Overwrite preset '{name}'?"):
            return
        try:
            self.sldea_presets.save(name, self._sldea_collect_preset())
        except Exception as e:
            messagebox.showerror("SLDEA preset", str(e))
            return
        self.sldea_refresh_presets()
        self.sldea_preset_select.set(name)
        self.status_bar.config(
            text=self._preset_note(f"SLDEA preset saved: {name}"))

    def sldea_load_preset(self):
        name = self.sldea_preset_select.get()
        if not name:
            messagebox.showerror("SLDEA preset", "Select a preset to load")
            return
        # Mid-run the worker already holds its own copy of every setting, so
        # a load would change nothing except what the operator is looking
        # at -- which is worse than refusing.
        if self._sldea_running:
            messagebox.showinfo("SLDEA preset",
                                "A run is in progress. Loading a preset now "
                                "would not change it — wait for it to "
                                "finish, or ■ Abort first.")
            return
        try:
            fields, warnings = self.sldea_presets.load(name)
        except Exception as e:
            messagebox.showerror("SLDEA preset", str(e))
            return
        self._sldea_apply_preset(fields)
        # Never half-apply in silence: fields have been moving (`#231`), so
        # say exactly what did not come across.
        if warnings:
            messagebox.showwarning(
                "SLDEA preset",
                f"Preset '{name}' loaded, but not everything in it was "
                f"applied:\n\n- " + "\n- ".join(warnings))
        self.status_bar.config(
            text=f"SLDEA preset loaded: {name} — run name untouched, tab "
                 f"left in DRY")
        self._sldea_log(f"preset loaded: {name}" + (
            f" — {len(warnings)} setting(s) NOT applied" if warnings else ""))

    def sldea_delete_preset(self):
        name = self.sldea_preset_select.get()
        if not name:
            messagebox.showerror("SLDEA preset", "Select a preset to delete")
            return
        if not messagebox.askyesno("SLDEA preset",
                                   f"Delete preset '{name}'?"):
            return
        try:
            self.sldea_presets.delete(name)
        except Exception as e:
            messagebox.showerror("SLDEA preset", str(e))
            return
        self.sldea_refresh_presets()
        self.status_bar.config(text=f"SLDEA preset deleted: {name}")

    def _sldea_start_conflicts(self, sgch, dry):
        """What else is running that a run set to SG CH`sgch` must not
        start beside?

        -> (reasons, ask, job). `reasons` lists (short, full) texts for why
        the run cannot start yet; `ask` is the question to put before it
        may; nothing in either = clear. `job` is the start token of the
        sweep `ask` is about, so the commit-point re-check can tell the
        sweep the operator allowed from any other.

        Found 2026-09-23 by an adversarial review of 78315cc: nothing
        stopped a run from starting while the Webcam tab's stepped sweep
        was still writing the signal generator. On the run's own channel
        the sweep overwrites the Trek drive, and the run loop re-sends its
        offset only when the commanded kV changes, so a wrong level can
        hold for a whole landing. Every Webcam-tab job also wants the
        camera (the run always shoots camera 0, the one camera this rig
        has), and a camera-control job rewrites the settings the run is
        about to lock. The owner's rule (2026-09-23): refuse, except a
        sweep on the OTHER SG channel, which is asked about -- the line the
        LIVE channel lock already draws (driven channel locked, the other
        usable). A capture is judged by its worker THREAD, not its flag:
        after Stop the worker still finishes the step it was on, and the
        Webcam starters never let a new capture displace it (see
        _cam_worker_alive). A Signal Gen tab command still in flight holds
        off a LIVE run as well: landing after the run has set up its
        channel, it could change the drive under the run, which re-sends
        only its offset.
        """
        reasons = []
        ask = job = None
        if self._cam_worker_alive():
            kind, ch = self._cam_seq_kind, self._cam_seq_ch
            if not self.cam_seq_running:
                reasons.append((
                    "a Webcam-tab capture is still stopping",
                    "The Webcam tab's capture is still stopping: it "
                    "finishes the step it was on first (a photo, or a "
                    "signal-generator write already under way). That "
                    "usually takes a moment."))
            elif kind == 'sweep' and ch == sgch:
                reasons.append((
                    f"a stepped sweep is writing SG CH{ch}, the run's "
                    f"channel",
                    f"A stepped sweep on the Webcam tab is writing SG "
                    f"CH{ch}, the channel this run "
                    + (f"is set to drive the Trek with. A DRY run started "
                       f"now would not be dry: the sweep can still energize "
                       f"the Trek. Stop it first (Webcam tab → Stop sweep). "
                       f"A sweep leaves CH{ch} at its last level when it "
                       f"stops, so also set CH{ch} to 0 V, or its output "
                       f"OFF, on the Signal Gen tab." if dry else
                       "drives the Trek with. It would overwrite the drive "
                       "mid-run, and the run re-sends its voltage only when "
                       "the staircase moves, so a wrong level could hold "
                       "for a whole landing. Stop it first: Webcam tab → "
                       "Stop sweep.")))
            elif kind == 'sweep' and self._sldea_video_wanted():
                # RECORD IS TICKED (2026-10-05, owed since #334 met the
                # video branch). The question below exists because a
                # snapshot that loses the camera costs one frame. A
                # recording holds the camera for the whole run, so beside
                # a sweep photographing every level it is the recording
                # that fails, from the first level on. Refused, not asked.
                reasons.append((
                    f"a stepped sweep on SG CH{ch} needs the camera this "
                    f"run's video records with",
                    f"A stepped sweep on the Webcam tab (SG CH{ch}) "
                    f"photographs every level with the camera. This run is "
                    f"set to record video, which holds the camera for the "
                    f"whole run, so the two cannot share it. Stop the sweep "
                    f"first (Webcam tab → Stop sweep), or untick Record "
                    f"video to be asked about running beside it."))
            elif kind == 'sweep':
                job = getattr(self, '_cam_seq_gen', None)
                ask = (
                    f"A stepped sweep on the Webcam tab is still writing SG "
                    f"CH{ch}. "
                    + ("This DRY run writes no SG channel, but the sweep"
                       if dry else
                       f"It does not write this run's drive channel "
                       f"(CH{sgch}), but it")
                    + " photographs every level with the camera this run's "
                      "snapshots need. A snapshot that loses the camera to "
                      "it is logged NO FRAME.\n\n"
                      "Stop it first (Webcam tab → Stop sweep) unless you "
                      "mean to run both.\n\n"
                      "Start the run with the sweep still going?")
            else:
                timed = kind == 'timed'
                reasons.append((
                    "a timed capture is running" if timed
                    else "a Webcam-tab capture is running",
                    ("A timed capture" if timed else "A capture")
                    + " is running on the Webcam tab. It takes photos on "
                      "its own schedule, competing with this run's "
                      "snapshots for the camera. Stop it first"
                    + (": Webcam tab → Stop." if timed
                       else " on the Webcam tab.")))
        rec = getattr(self, '_sldea_recorder', None)
        if rec is not None and rec.reader_alive():
            # THE PREVIOUS RUN'S RECORDER (2026-10-05, owed since #334 met
            # the video branch). It keeps reading the camera until its
            # stop() returns, which can outlast the run by seconds; the
            # Webcam tab already counts it as holding the camera
            # (_cam_owned_by_sldea), and a new run's pre-flight and
            # snapshots need the same device.
            reasons.append((
                "the previous run's video recorder is still releasing the "
                "camera",
                "The previous run's video recorder is still closing and "
                "holds the camera until it has. That usually takes a few "
                "seconds."))
        if 'camera-ctrl' in self._bg_busy:
            reasons.append((
                "a camera adjustment is running",
                "A camera adjustment (Auto-set camera, Apply & Lock, "
                "Auto-expose, Auto-WB once or Stabilize) is still running on "
                "the Webcam tab. It "
                "rewrites the camera settings this run is about to lock. "
                "It finishes by itself, usually within seconds."))
        # The Signal Gen tab's sweep (#65), on the run's own channel, DRY
        # runs included: it energizes that channel, so a DRY run beside it
        # would not be dry. The other channel is allowed, the line the LIVE
        # lock draws. It owns the channel until its last event is drained,
        # after its output-off.
        sweep_ch = getattr(self, '_sg_sweep_ch', None)
        if sweep_ch is not None and sweep_ch == sgch:
            if self.sg_sweeping:
                reasons.append((
                    f"the Signal Gen tab's sweep is stepping SG CH{sgch}, "
                    f"the run's channel",
                    f"The Signal Gen tab's stepped sweep is stepping SG "
                    f"CH{sgch}, the channel this run "
                    + ("is set to drive the Trek with. A DRY run started now "
                       "would not be dry: the sweep energizes that channel."
                       if dry else
                       "drives the Trek with. It would overwrite the drive "
                       "mid-run.")
                    + f" Press Stop Sweep on the Signal Gen tab first; it "
                      f"switches CH{sgch} OFF."))
            else:
                reasons.append((
                    f"the Signal Gen tab's sweep on SG CH{sgch} is still "
                    f"stopping",
                    f"The Signal Gen tab's stepped sweep on SG CH{sgch}, the "
                    f"run's channel, is still stopping: it finishes its "
                    f"write and switches CH{sgch} OFF first. That usually "
                    f"takes a moment."))
        if not dry and 'sg-io' in self._bg_busy:
            reasons.append((
                "a Signal Gen tab command is still being sent",
                "A command from the Signal Gen tab (Apply, Output, Fire or "
                "Read Instrument) is still being sent. A write "
                "that landed after this run had set up its channel could "
                "change the drive under it. It finishes by itself, usually "
                "within seconds."))
        return reasons, ask, job

    def _sldea_start_gate(self, sgch, dry, allowed=None, final=False):
        """Apply _sldea_start_conflicts: refuse, or ask. -> (go, allowed).

        `allowed` is the sweep the operator agreed to run beside. `final`
        is the commit-point re-check, and it never asks: a sweep other than
        the allowed one is refused instead, so no dialog can yield to Tk
        between this check and the run claiming its channel."""
        reasons, ask, job = self._sldea_start_conflicts(sgch, dry)
        if ask and job is not None and job is allowed:
            ask = None                          # asked once already
        if ask and final:
            ask = None
            reasons.append((
                f"a stepped sweep on SG CH{self._cam_seq_ch} was started "
                f"during setup",
                f"A stepped sweep on SG CH{self._cam_seq_ch} was started on "
                f"the Webcam tab while this run was being set up. Stop it, "
                f"or press ▶ Run again to be asked about it."))
        if reasons:
            self._sldea_log("run refused — "
                            + "; ".join(short for short, _ in reasons))
            messagebox.showerror(
                "SLDEA — run blocked",
                "This run cannot start yet:\n\n• "
                + "\n\n• ".join(full for _, full in reasons)
                + "\n\nPress ▶ Run again once it is clear.")
            return False, None
        if ask:
            if not messagebox.askyesno("Stepped sweep still running", ask,
                                       default='no'):
                self._sldea_log("run cancelled — a stepped sweep is still "
                                "running on the Webcam tab")
                return False, None
            self._sldea_log(
                f"⚠ Webcam tab: operator chose run-anyway beside a stepped "
                f"sweep on SG CH{self._cam_seq_ch} — snapshots may lose the "
                f"camera to it")
            return True, job
        return True, allowed

    def sldea_run(self):
        if self._sldea_running:
            return
        p, err = self._sldea_build_profile()
        if not p:
            messagebox.showerror("SLDEA", f"Fix the profile first:\n{err}")
            return
        dry = self.sldea_dryrun.get()
        # start buffering log lines NOW: the monitor-check outcome must land
        # in run.log even though the run dir does not exist yet (D4).
        # `started` disarms the buffer on EVERY early exit below (start gate,
        # no SG, monitor-dialog cancel, Energize-HV cancel, camera pre-flight
        # cancel): an armed prelog with no worker to flush it silently
        # swallowed session log lines forever (review 2026-08-04).
        self._sldea_prelog = []
        started = False
        try:
            # The start gate comes FIRST, before any HV question: a stepped
            # sweep on the Webcam tab may be writing this run's SG channel.
            sgch = int(self.sldea_vars['sgch'].get())
            go, allowed_sweep = self._sldea_start_gate(sgch, dry)
            if not go:
                return
            # The run folder (#402), right after the gate and before any HV
            # question, so no operator answers the HV questions only to be
            # refused over a name. A name used before made the worker write
            # over that run's setup.txt and data.csv; that folder, a name
            # that cannot be a folder name, a folder that could not be
            # checked or does not answer within RUN_FOLDER_CHECK_S, and a
            # folder on the share while the share is not mounted (#402
            # review) are refused, with no "start anyway". Both boxes are
            # read once, here, and handed to the worker, so the folder
            # checked is the folder written.
            outdir = self.sldea_outdir.get()
            runname = self.sldea_runname.get().strip()
            refusal = sldea_profile.run_folder_refusal(
                outdir, runname, mount=sldea_share_mount())
            if refusal:
                messagebox.showerror("SLDEA run folder", refusal)
                self._sldea_log("run refused: " + " ".join(refusal.split()))
                return
            # Video (2026-09-23) is settled next, still before any HV
            # question (the start gate above asks only whether to run
            # beside a stepped sweep, which writes to no instrument):
            # an operator who asked for a recording must not learn it is
            # impossible after agreeing to energize the Trek.
            vid_on, vid_fps = self._sldea_video_preflight(p)
            if vid_on is None:
                return
            vid_detect = bool(vid_on and self.sldea_vid_detect.get())
            # Breakdown watchdog (live only), read ONCE, here, so "Energize
            # HV?" below names exactly the watchdog the worker is handed
            # (#406). Only claim it is armed when it actually will be: the
            # worker needs a scope to read the current (audit 2026-07-25).
            wd_ticked = bool(self.sldea_wd_on.get())
            wd_on = bool(wd_ticked and not dry and self.scope is not None)
            # Trip and Confirm. Ticked on a LIVE run, they are the rule
            # "Energize HV?" and the records quote as ON, so anything but a
            # finite number above zero is refused here, before any HV
            # question (HV review 2026-10-08, #406; the start gate and the
            # video pre-flight above may already have asked theirs, which
            # write to no instrument). Junk used to fall back
            # to 100 uA / 3 s unsaid; a nan or inf trip (or confirm) was
            # armed and could never fire; a zero or negative trip fires on
            # every read. A DRY or unticked run arms nothing from them and
            # keeps the old fallback.
            if wd_ticked and not dry:
                for key, box, default in (('wd_ua', 'Trip (µA)', '100'),
                                          ('wd_s', 'Confirm (s)', '3')):
                    try:
                        text = str(self.sldea_vars[key].get()).strip()
                    except KeyError:
                        continue          # no such box: the default below
                    try:
                        sldea_profile.parse_watchdog_value(text)
                    except ValueError:
                        self._sldea_log(f"run refused — breakdown watchdog "
                                        f"{box} is '{text}', not a "
                                        f"positive number")
                        messagebox.showerror(
                            "SLDEA",
                            f"Breakdown watchdog {box} must be a positive "
                            f"number — '{text}' is not one.\n\nThe watchdog "
                            f"is ticked for this LIVE run, and Energize HV? "
                            f"and the run's records would quote this box as "
                            f"its rule. Fix the box (the default is "
                            f"{default}), then press ▶ Run again.")
                        return
            try:
                wd_ua = float(self.sldea_vars['wd_ua'].get())
                wd_s = float(self.sldea_vars['wd_s'].get())
            except (KeyError, ValueError):
                wd_ua, wd_s = 100.0, 3.0
            wd_setup, wd_log, wd_dialog = sldea_profile.watchdog_record(
                wd_ticked, wd_on, dry, wd_ua, wd_s)
            if not dry:
                if not INSTRUMENTS_SUPPORTED:
                    messagebox.showinfo("Linux only", NOT_LINUX_NOTE)
                    return
                if not self.sg:
                    messagebox.showerror(
                        "SLDEA", "Signal generator not connected — it drives "
                        "the Trek. Connect it (Signal Gen tab) or use Dry "
                        "Run.")
                    return
                if not self.scope and not messagebox.askyesno(
                        "No current monitoring",
                        "No oscilloscope connected — this LIVE run will have "
                        "NO measured kV/µA columns, NO breakdown watchdog "
                        "and NO telemetry log.\n\n"
                        "Proceed without monitoring?", default='no'):
                    return
                if self.scope and not self._sldea_check_monitors(p):
                    return
                # A previous run's video still copying to the share competes
                # with this run's own writes there, which happen on the
                # thread that runs the watchdog (share stalls of seconds are
                # measured). Asked, not refused: the copy is throttled, and
                # the operator may know the output dir is elsewhere.
                self._sldea_video_jobs = [
                    j for j in self._sldea_video_jobs if j.poll() is None]
                if self._sldea_video_jobs and not messagebox.askyesno(
                        "A video is still being copied",
                        "A previous run's video is still being moved into "
                        "its run folder (and perhaps analysed) by a "
                        "separate program. That copy writes to the same "
                        "share this run will, and a stalled share delays "
                        "the writes made by the thread that runs the "
                        "breakdown watchdog.\n\nStart the LIVE run anyway?",
                        default='no'):
                    return
                if not messagebox.askyesno(
                        "Energize HV?",
                        f"LIVE run — this drives the Trek up to "
                        f"{max(p.levels):g} kV via SG CH{sgch}"
                        f".\n\n{p.summary()}\n\n{wd_dialog}\n\nProceed?",
                        default='no'):
                    return
            vch = int(self.sldea_vars['vch'].get())
            ich = int(self.sldea_vars['ich'].get())
            # Provenance (2026-08-04): read back the vertical setup actually
            # in force — after any auto-fix — and persist it in setup.txt.
            # The 07-29 row-34 investigation was ambiguous only because no
            # run recorded its scope state.
            scope_setup = (self._sldea_scope_readback(vch, ich)
                           if (self.scope and not dry) else None)
            if scope_setup:
                for ln in scope_setup:
                    self._sldea_log(f"scope readback: {ln}")
            # Read the camera entries HERE, on the main thread -- Tk widgets
            # must never be touched from the worker (it can hang the Tcl
            # interpreter).
            cam_exp = self._sldea_cam_value('cam_exposure', 6)
            cam_gain = self._sldea_cam_value('cam_gain', 60)
            try:
                diam_mm = float(self.sldea_vars['diam_mm'].get())
            except (KeyError, ValueError):
                diam_mm = 16.0
            try:
                electrode = self.sldea_vars['electrode'].get().strip()
            except KeyError:
                electrode = ''
            # The study compares electrode materials; a run that does not
            # say which one it used is a data point that cannot be sorted
            # later. Ask rather than refuse -- there are legitimate
            # reasons (rig shakedown, unknown sample).
            if not electrode and not messagebox.askyesno(
                    "No electrode specified",
                    "This run will not record which compliant electrode "
                    "the device uses (CNT / carbon black / eGaIn / …).\n\n"
                    "The study compares electrode materials, so the run "
                    "folder would be the only place that knowledge "
                    "lives.\n\nStart the run without it?", default='no'):
                self._sldea_log("run cancelled — electrode not specified")
                return
            # Ink concentration (`#276`). Only ever raised when it means
            # something: for carbon black / eGaIn there is no ink volume, so
            # the box is greyed, no question is asked, and nothing is
            # recorded. `None` (not '') is what tells setup.txt to omit the
            # key entirely rather than write it empty.
            concentration_ml = None
            if self._sldea_conc_applicable(electrode):
                concentration_ml = self.sldea_vars['conc_ml'].get().strip()
                if concentration_ml:
                    try:
                        sldea_profile.parse_concentration_ml(concentration_ml)
                    except ValueError:
                        messagebox.showerror(
                            "SLDEA",
                            f"Concentration (mL) must be a positive number — "
                            f"'{concentration_ml}' is not one.\n\nFix it, or "
                            f"clear the box if you do not want to record a "
                            f"concentration for this run.")
                        return
                elif not messagebox.askyesno(
                        "No concentration specified",
                        "This run will not record how much CNT ink went on "
                        "the device — the '2.5mL' in a folder name like "
                        "P3_2.5mL_Triazole.\n\nStart the run without it?",
                        default='no'):
                    self._sldea_log(
                        "run cancelled — concentration not specified")
                    return
            # Film thickness (`#398`), checked the way the concentration
            # is, here, before the worker exists and so before anything
            # drives the HV: a positive number, or blank after a question.
            # '' records "(not specified)". None (no such box: a stripped-
            # down tab) asks nothing and writes no line, as a run from
            # before the box did. A number outside the usual range asks
            # too, default No: a thickness typed in mm or nm lands there
            # (sldea_profile.FILM_THICKNESS_PLAUSIBLE_UM).
            try:
                film_thickness_um = self.sldea_vars['thick_um'].get().strip()
            except KeyError:
                film_thickness_um = None
            if film_thickness_um:
                try:
                    t0_um = sldea_profile.parse_film_thickness_um(
                        film_thickness_um)
                except ValueError:
                    messagebox.showerror(
                        "SLDEA",
                        f"Film thickness (µm) must be a positive number — "
                        f"'{film_thickness_um}' is not one.\n\nFix it, or "
                        f"clear the box if you do not want to record a "
                        f"film thickness for this run.")
                    return
                lo_um, hi_um = sldea_profile.FILM_THICKNESS_PLAUSIBLE_UM
                if (not sldea_profile.film_thickness_plausible(t0_um)
                        and not messagebox.askyesno(
                            "Film thickness looks unusual",
                            f"Film thickness {t0_um:g} µm is outside "
                            f"{lo_um:g} to {hi_um:g} µm, where prestretched "
                            f"films usually are. A thickness typed in mm "
                            f"(0.05 for 50 µm) or in nm lands out here.\n\n"
                            f"Start the run with {t0_um:g} µm?",
                            default='no')):
                    self._sldea_log(
                        "run cancelled — film thickness outside the usual "
                        "range")
                    return
            elif film_thickness_um is not None and not messagebox.askyesno(
                    "No film thickness specified",
                    "This run will not record the film thickness (the "
                    "film measured mounted and prestretched, in µm).\n\n"
                    "The plot window's field axis (V/µm) divides the "
                    "voltage by it, so this run could only go on that axis "
                    "after the line is added to its setup.txt by hand.\n\n"
                    "Start the run without it?", default='no'):
                self._sldea_log(
                    "run cancelled — film thickness not specified")
                return
            autoproc = self.sldea_autoproc.get()
            trek_sign = -1.0 if self.sldea_trek_inv.get() else 1.0
            # Breakdown watchdog: wd_on, wd_ua and wd_s were read above,
            # before "Energize HV?" (#406).
            if wd_ticked and not dry and self.scope is None:
                self._sldea_log("⚠ watchdog requested but NO SCOPE — running "
                                "without breakdown protection")
            # Telemetry needs the scope, not HV: a dry run logs its monitor
            # readings too, which is how the rig gets checked before the
            # Trek is energized. clamp_telemetry_hz absorbs an empty or
            # nonsense entry box rather than failing the run.
            tel_on = self.sldea_tel_on.get() and self.scope is not None
            try:
                tel_hz = sldea_profile.clamp_telemetry_hz(
                    self.sldea_vars['tel_hz'].get())
            except KeyError:
                tel_hz = sldea_profile.TELEMETRY_MAX_HZ
            if self.sldea_tel_on.get() and self.scope is None:
                self._sldea_log("telemetry requested but NO SCOPE — no "
                                "monitor log for this run")
            # The #219 N-sigma rule runs in shadow on a LIVE run whose
            # monitor reads run; its setup.txt line, decided here from the
            # same wd_on and tel_on the worker is handed.
            shadow_setup = sldea_profile.shadow_record(
                not dry, bool(wd_on or tel_on))
            # Free the camera: the Webcam preview holds /dev/video0 open and
            # a one-shot grab can't run while it streams (empty frames
            # otherwise).
            # From here to the run flag the Webcam tab counts the camera as
            # this run's (#393): the pre-flight can ask a question before
            # its dialog exists, and on Windows that box holds no Tk grab.
            # Cleared at the run flag, or in the finally on any exit before
            # that.
            self._sldea_starting = True
            try:
                self.cam_stop_preview()
                if self.cam is not None:
                    self.cam.close()
                    self.cam = None
            except Exception:
                pass
            # Camera pre-flight gate: check focus / exposure / centering on
            # a live snapshot before anything runs. What it saw is reset
            # here and read back after it, for the worker: whether the
            # camera gave it a frame, and whether the operator started
            # anyway on a flat one (decisions 12 to 14, 2026-10-03). A
            # skipped pre-flight leaves both at their defaults, which is
            # the behaviour before those decisions.
            self._sldea_preflight_seen = {'frame': False, 'override': ''}
            # ...and so is the camera it found, for setup.txt (#400): a
            # skipped pre-flight leaves it unknown, never the last run's
            self._sldea_preflight_camera = None
            if not getattr(self, '_sldea_skip_preflight', False):
                if not self._sldea_preflight(cam_exp, cam_gain):
                    self._sldea_log("run cancelled at camera pre-flight")
                    return
            seen = self._sldea_preflight_seen
            cam_expected = bool(seen.get('frame'))
            picture_override = str(seen.get('override') or '')
            # setup.txt's camera block (#400), built here on the Tk thread
            # from what the app already holds: the lock the run will stamp,
            # what the pre-flight resolved, and which values are fallbacks.
            # No camera I/O, and it never raises; None leaves the worker
            # its plain line.
            try:
                cam_record = sldea_profile.camera_record(
                    cam_exp, cam_gain,
                    sldea_run_lock(dict(webcam.LOCKED_CONTROLS), cam_exp,
                                   cam_gain),
                    camera=getattr(self, '_sldea_preflight_camera', None),
                    defaults=self._sldea_cam_defaults())
            except Exception:
                cam_record = None
            # ...and again at the commit point, where it asks nothing: every
            # question above waits on the operator for as long as they take,
            # and nothing between this check and _sldea_live_ch claiming the
            # channel may yield to Tk.
            go, _ = self._sldea_start_gate(sgch, dry, allowed_sweep,
                                           final=True)
            if not go:
                return
            # The watchdog decision once more, here, with the expression
            # it was first read with (HV review 2026-10-08, #406). "Energize
            # HV?", the start line and setup.txt are worded from the
            # reading taken before the questions, and a scope Reconnect
            # whose done callback ran inside one of them changes it: the
            # scope back means a ticked run would start unarmed beside a
            # connected scope, the scope gone means records that say ON
            # for a run that cannot arm. Nothing from here to the worker
            # yields to Tk, so a run whose state still matches starts with
            # exactly what it was asked about; one whose state changed is
            # refused before any HV, like the start gate above.
            wd_ticked_now = bool(self.sldea_wd_on.get())
            wd_now = bool(wd_ticked_now and not dry
                          and self.scope is not None)
            if wd_now != wd_on:
                was = sldea_profile.watchdog_state(wd_ticked, wd_on, dry)
                now = sldea_profile.watchdog_state(wd_ticked_now, wd_now,
                                                   dry)
                change = f"{was} → {now}"
                self._sldea_log(f"run refused — the breakdown watchdog's "
                                f"state changed since Energize HV? "
                                f"({change}); nothing was sent to the SG")
                messagebox.showerror(
                    "SLDEA — run blocked",
                    f"The breakdown watchdog's state changed since "
                    f"Energize HV? ({change}). A scope Reconnect that "
                    f"finished while a question was open does this.\n\n"
                    f"Nothing was sent to the signal generator. Press ▶ Run "
                    f"again to be asked with the state as it is now.")
                return
            self._sldea_stop = False
            self._sldea_bd_tripped = False
            self._sldea_running = True
            self._sldea_starting = False      # the run flag holds it now
            # LIVE interlock: the driven SG channel belongs to the run until
            # it ends (user decision 2026-07-25: lock the active channel,
            # leave the other usable, loud note on any attempt).
            self._sldea_live_ch = sgch if not dry else None
            # A DRY run writes no SG channel, but the Signal Gen tab's sweep
            # must not energize the one it is set to either, or the run
            # would not be dry (#65, owner 2026-10-27). Only that sweep
            # reads this; it clears with the run, in _sldea_finished.
            self._sldea_dry_ch = sgch if dry else None
            self._sldea_sg_dc_ch = None      # the worker sets it (#460)
            # ...and the scope channels its watchdog, telemetry and setup.txt
            # readback depend on, with the settings every channel shares
            # (user decision 2026-09-24: LIVE only, like the SG lock).
            self._sldea_scope_chs = (vch, ich) if not dry else None
            self.sldea_run_btn.config(state='disabled')
            self.sldea_abort_btn.config(state='normal')
            self._sldea_elapsed = 0.0
            self._sldea_log(
                f"{'DRY-RUN' if dry else 'LIVE HV'} start — {p.summary()}"
                + f"  [{wd_log}]"
                + (f"  [telemetry: {tel_hz:g} Hz → "
                   f"{sldea_profile.TELEMETRY_FILENAME}]" if tel_on else "")
                + (f"  [video: {vid_fps:g} fps → "
                   f"{sldea_video.VIDEO_FILENAME}"
                   + (", edges after" if vid_detect else "") + "]"
                   if vid_on else ""))
            # The live view (#376) forgets the previous run BEFORE this
            # run's worker exists, so nothing from that run can pass as
            # this one's: the still handed over last time is dropped here,
            # and begin_run notes which recorder predates this run. Plain
            # attribute writes on the Tk thread; notify never raises.
            self._sldea_live_still = None
            sldea_liveview.notify(self, 'begin_run', p, dry)
            started = True
            threading.Thread(
                target=self._sldea_worker,
                args=(p, outdir, runname,
                      sgch, vch, ich, dry, cam_exp, cam_gain, diam_mm,
                      autoproc, wd_on, wd_ua, wd_s, trek_sign, scope_setup,
                      tel_on, tel_hz, electrode, concentration_ml),
                kwargs=dict(cam_expected=cam_expected,
                            picture_override=picture_override,
                            vid_on=vid_on, vid_fps=vid_fps or 1.0,
                            vid_detect=vid_detect,
                            film_thickness_um=film_thickness_um,
                            cam_record=cam_record,
                            watchdog_setup=wd_setup,
                            watchdog_shadow=shadow_setup),
                daemon=True).start()
            self.root.after(100, self._sldea_animate_cursor)  # playhead
            # ...and opens with the run, once the worker is on its way:
            # beside this window when there is room, otherwise behind it,
            # and the keyboard focus comes back here either way
            sldea_liveview.notify(self, 'open_with_run')
            # The run folder line names the folder this run writes to until
            # it ends, instead of judging the boxes, which stay editable
            # (#402 review). A label: no file system call, it never raises,
            # and a test's stand-in app has no line.
            self._sldea_folder_run = (outdir, runname)
            refresh = getattr(self, '_sldea_folder_refresh', None)
            if refresh is not None:
                refresh()
            # Video review... steps out of the run row until the run ends,
            # so the status line and Live view... keep their room (#395).
            # Last, once the run is under way; it never raises.
            sldea_video_btn_sync(self)
        finally:
            if not started:
                self._sldea_starting = False
                with self._sldea_loglock:
                    self._sldea_prelog = None

    def _sldea_video_wanted(self):
        """True when the operator has ticked Record video. Read by the start
        gate, which runs before the video pre-flight: a run whose
        recording the pre-flight later drops still counts here, and the
        refusal it causes says to untick Record instead."""
        var = getattr(self, 'sldea_vid_on', None)
        try:
            return bool(var is not None and var.get())
        except Exception:
            return False

    def _sldea_video_preflight(self, p):
        """-> (record?, fps), or (None, None) when the operator cancelled.

        Checks the two things that would otherwise fail an hour into a run
        -- that this PC's OpenCV can write lossless FFV1 at all (a build
        without the encoder fails at the first frame), and that the LOCAL
        staging disk has room for the estimate -- and offers a
        snapshots-only run instead of refusing outright."""
        if not self.sldea_vid_on.get():
            return False, None
        import shutil
        fps = sldea_video.clamp_fps(self.sldea_vars['vid_fps'].get())
        # A codec check given up on in an earlier run may still be stuck
        # in FFmpeg or on the staging disk, and either probe below could
        # then hang this, the Tk thread: refused in words instead, with
        # both probes skipped (#392 review).
        why = sldea_video.codec_check_stuck()
        ok = not why
        if ok:
            ok, why = sldea_video.codec_available()
        if not ok:
            if messagebox.askyesno(
                    "Video unavailable",
                    f"This PC cannot record the lossless video: {why}.\n\n"
                    f"Run WITHOUT video (snapshots only)?", default='no'):
                self._sldea_log(f"⚠ video requested but unavailable "
                                f"({why}) — snapshots only")
                return False, None
            return None, None
        need = sldea_video.estimate_bytes(p.total_duration_s, fps)
        probe = sldea_video.staging_root()
        while probe and not os.path.exists(probe):
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        try:
            free = shutil.disk_usage(probe).free
        except OSError:
            free = None
        if free is not None and free < 1.3 * need:
            if messagebox.askyesno(
                    "Not enough disk for the video",
                    f"The video needs about "
                    f"{sldea_video.fmt_bytes(need)}, and the local disk it "
                    f"is written to during the run ({probe}) has "
                    f"{sldea_video.fmt_bytes(free)} free.\n\nRun WITHOUT "
                    f"video (snapshots only)?", default='no'):
                self._sldea_log("⚠ video skipped — not enough local disk")
                return False, None
            return None, None
        return True, fps

    def _sldea_scope_readback(self, vch, ich):
        """Read back SCALE/POSITION/OFFSET/EXTATTEN for both monitor
        channels — the setup the run will actually record with. Returns
        printable lines; a channel whose queries all fail is stated as
        unverified rather than omitted."""
        lines = []
        for label, ch in (('V_Out', vch), ('I_Out', ich)):
            vals = {}
            for key, cmd in (('scale', 'SCALE?'), ('position', 'POSITION?'),
                             ('offset', 'OFFSET?'),
                             ('atten', 'PROBEFUNC:EXTATTEN?')):
                try:
                    vals[key] = float(self.scope.ask(f'CH{ch}:{cmd}'))
                except Exception:
                    vals[key] = None
            if all(v is None for v in vals.values()):
                lines.append(f"CH{ch} ({label}): could not be read back")
            else:
                f = lambda v: '?' if v is None else f'{v:g}'
                lines.append(
                    f"CH{ch} ({label}): {f(vals['scale'])} V/div, position "
                    f"{f(vals['position'])} div, offset {f(vals['offset'])} "
                    f"V, ext atten {f(vals['atten'])}x")
        return lines

    def _sldea_check_monitors(self, p):
        """Verify the scope can actually SEE the Trek monitors before a LIVE
        run; offer to fix the scaling. Returns True to proceed.

        Bench 2026-07-25: CH2 was left at 2.6 mV/div for a 0-10 V monitor
        and CH3 carried a 10x factor on a plain BNC, so five whole runs
        logged blank measured_kV and tenfold currents with nothing on
        screen to hint at it."""
        vch = int(self.sldea_vars['vch'].get())
        ich = int(self.sldea_vars['ich'].get())
        try:
            wd_ua = float(self.sldea_vars['wd_ua'].get())
        except (KeyError, ValueError):
            wd_ua = 100.0

        def _q(ch, cmd):
            try:
                return float(self.scope.ask(f'CH{ch}:{cmd}'))
            except Exception:
                return None

        # POSITION/OFFSET queried since 2026-08-04: the 07-29 batch clipped
        # from 4.25 kV with this check PASSING — span was fine, but CH2 at
        # 1 V/div / position 0 put the top of screen at 4 V for a 6 kV run.
        qs = {}
        for role, ch in (('v', vch), ('i', ich)):
            for key, cmd in (('scale', 'SCALE?'), ('atten',
                             'PROBEFUNC:EXTATTEN?'), ('position',
                             'POSITION?'), ('offset', 'OFFSET?')):
                qs[f'{role}_{key}'] = _q(ch, cmd)
        # a failed query still skips its check (never guess), but no longer
        # silently: the operator learns which channels went unverified
        for role, ch, lbl in (('v', vch, 'V_Out'), ('i', ich, 'I_Out')):
            missing = [k for k in ('scale', 'atten', 'position', 'offset')
                       if qs[f'{role}_{k}'] is None]
            if missing:
                self._sldea_log(f"⚠ monitor check: CH{ch} ({lbl}) "
                                f"{'/'.join(missing)} query failed — those "
                                f"checks were SKIPPED, not passed")
        # V_Out is framed 0..+need whatever 'Trek inverts' says. The
        # monitors measure the Trek OUTPUT, and the box exists to make that
        # output positive by negating the control (2026-10-05). The
        # 2026-08-04 polarity-aware window framed it 0..-need instead,
        # which put a correctly ticked run's readings off-screen: on this
        # bench V_Out reads the opposite sign to the control, so a
        # negative control gives a POSITIVE V_Out.
        probs = sldea_profile.monitor_problems(
            max(p.levels), v_scale=qs['v_scale'], v_atten=qs['v_atten'],
            i_scale=qs['i_scale'], i_atten=qs['i_atten'], breakdown_ua=wd_ua,
            v_position=qs['v_position'], v_offset=qs['v_offset'],
            i_position=qs['i_position'], i_offset=qs['i_offset'],
            v_sign=1.0)
        if not probs:
            self._sldea_log("monitor check: OK")
            return True
        plan = sldea_profile.monitor_fix_plan(max(p.levels), wd_ua,
                                              v_sign=1.0)
        pol = "V_Out swings 0 to +{:g} V".format(max(p.levels))
        msg = ("The oscilloscope cannot correctly record this run:\n\n• "
               + "\n\n• ".join(probs)
               + f"\n\nFix it automatically?  ({pol})\n"
                 f"  CH{vch} (V_Out) → {plan['v_scale']:g} V/div, 1x, "
                 f"position {plan['v_position']:g} div\n"
                 f"  CH{ich} (I_Out) → {plan['i_scale']:g} V/div, 1x, "
                 f"position 0 (centred: breakdowns swing negative)\n\n"
                 f"Yes = fix and continue · No = run anyway · Cancel = stop")
        ans = messagebox.askyesnocancel("Scope monitor setup", msg,
                                        default='yes')
        if ans is None:
            return False
        if ans:
            try:
                for ch, sc, pos in (
                        (vch, plan['v_scale'], plan['v_position']),
                        (ich, plan['i_scale'], plan['i_position'])):
                    self.scope.write(f'CH{ch}:PROBEFUNC:EXTATTEN '
                                     f"{plan['atten']:g}")
                    self.scope.write(f'CH{ch}:SCALE {sc:g}')
                    self.scope.write(f'CH{ch}:OFFSET 0')
                    self.scope.write(f"CH{ch}:POSITION {pos:g}")
                    self.scope.write(f'CH{ch}:COUPLING DC')
                    self.scope.write(f'SELECT:CH{ch} ON')
                self._sldea_log(f"monitor check: fixed — CH{vch} "
                                f"{plan['v_scale']:g} V/div position "
                                f"{plan['v_position']:g} div, CH{ich} "
                                f"{plan['i_scale']:g} V/div position "
                                f"{plan['i_position']:g} div, 1x "
                                f"attenuation, offset 0")
            except Exception as e:
                messagebox.showerror("Scope", f"Could not rescale: {e}")
                return False
        else:
            self._sldea_log("⚠ monitor check: user chose run-anyway with "
                            "problems: " + " | ".join(probs))
        return True

    def _sldea_preflight(self, cam_exp, cam_gain):
        """Modal camera pre-flight: one fresh snapshot with a centering
        reticle + focus/exposure stats. Returns True to proceed.

        Since 2026-10-02 the start button is the default (focused, and
        pressed by Return) only when the verdict is OK, the picture check
        really ran, and the preview was taken with the run's own camera
        settings. A flat frame is a gate like a clipped one, and every
        pre-flight reaches run.log. The rules live Tk-free in
        sldea_profile.preflight_report so they are tested without a
        bench.

        What this pre-flight saw is left in self._sldea_preflight_seen
        for the start path to hand to the worker (decisions 12 to 14,
        2026-10-03): 'frame' is True when the camera gave a frame here,
        and 'override' names a deliberate start past the flat gate ('',
        or sldea_profile.PREFLIGHT_OVERRIDE_NO_PICTURE).

        THE PRE-FLIGHT SHOWS WHAT THE RUN WILL SHOOT (2026-10-05, run
        13_backlight). It used to write `cam_exp`/`cam_gain` and then grab
        through oneshot_rgb, which re-stamps the Webcam tab's LOCK just
        before the shutter -- so the dialog showed the lock's exposure,
        while the run (`_sldea_worker`) overrides the lock with
        `cam_exp`/`cam_gain` for every grab. With the panel fields at
        exposure 20 and a different value locked, the pre-flight looked
        reasonable and every one of the run's 60 frames came out 57-66 %
        saturated. The grab now goes through the very lock the run will
        hold (the tab's lock with the run's four controls on top), and
        the tab's own lock is put back afterwards. When the panel fields
        and the tab's lock disagree, the dialog says so: the preview the
        operator tuned on runs on the lock, the run on the fields.

        Merged 2026-10-06 (#348 with #361): the frame the picture check
        judges is now taken under the run's own lock, so the check is
        handed that lock, and its 'preview NOT taken with the run's
        settings' gate can no longer fire from here. The Webcam tab's live
        preview running on a different lock is #361's sentence below, and
        like every warning it costs the start button its default
        (sldea_profile.preflight_start_button's `tab_mismatch`: Return
        only starts a clean pre-flight)."""
        frame = None
        self._sldea_preflight_seen = {'frame': False, 'override': ''}
        lock_before = dict(webcam.LOCKED_CONTROLS)
        # The lock the frame below is taken under, for the picture check:
        # the run's own (sldea_run_lock), set before the grab and the
        # Webcam tab's put back after it. A camera with no device path is
        # stamped by neither the pre-flight nor the run, so it has no lock
        # to disagree with and `lock` stays empty.
        lock = {}
        seen_spec = None
        try:
            spec = webcam.resolve_camera(0)
            seen_spec = spec
            if spec.get('device'):
                dev = spec['device']
                lock = sldea_run_lock(lock_before, cam_exp, cam_gain)
                for ctrl, val in (('auto_exposure', 1),
                                  ('white_balance_automatic', 0),
                                  ('exposure_time_absolute', cam_exp),
                                  ('gain', cam_gain)):
                    webcam.set_control(dev, ctrl, val)
                webcam.set_locked(lock)
            frame = webcam.oneshot_rgb(spec, count=3)
        except Exception:
            frame = None
        finally:
            webcam.set_locked(lock_before)
        # What the camera is, for the run's setup.txt (#400): the spec this
        # pre-flight resolved anyway, and the size of the picture it took.
        # No camera I/O of its own, and nothing here can change the verdict.
        self._sldea_preflight_camera = None
        if seen_spec is not None:
            try:
                cam = dict(seen_spec)
                if frame is not None:
                    cam['frame'] = (int(frame.shape[1]), int(frame.shape[0]))
                self._sldea_preflight_camera = cam
            except Exception:
                pass
        # #361's sentence, for a camera the lock applies to: one with a
        # device path (`lock` is set only then). Neither the pre-flight
        # nor the run stamps any other camera, so it has no lock to
        # disagree with (#348's rule; merged 2026-10-06).
        mismatch = (sldea_lock_mismatch(lock_before, cam_exp, cam_gain)
                    if lock else '')
        if mismatch:
            self._sldea_log(f"⚠ camera pre-flight: {mismatch}")
        if frame is None:
            self._sldea_log("camera pre-flight: NO FRAME from the camera")
            blind = messagebox.askyesno(
                "Camera pre-flight",
                "No camera frame available — the run would capture no "
                "images.\n\nContinue anyway?", default='no')
            if blind:
                self._sldea_log("⚠⚠ operator started the run ANYWAY with "
                                "no camera frame")
            return blind
        # The camera is in use: a run that then gets no baseline frame
        # at all is stopped by the worker (decision 13). Not an
        # override: that word is kept for the flat gate below.
        self._sldea_preflight_seen['frame'] = True

        from PIL import Image, ImageTk
        try:
            focus = webcam.focus_score(frame)
        except Exception:
            focus = None
        # A value with no readable box on the Webcam tab is a built-in
        # fallback; the dialog must not call it "set on the Webcam tab".
        try:
            defaults = self._sldea_cam_defaults()
        except Exception:
            defaults = []
        try:
            rep = sldea_profile.preflight_report(
                frame, cam_exp, cam_gain, lock, focus, defaults,
                tab_mismatch=bool(mismatch))
        except Exception as e:
            # A check that cannot run must not wave a run through, and
            # must not be the reason the bench cannot run at all: ask,
            # default No, and write the answer down.
            self._sldea_log(f"⚠ camera pre-flight: the picture check "
                            f"failed ({e})")
            unchecked = messagebox.askyesno(
                "Camera pre-flight",
                f"The picture check could not run ({e}), so nothing has "
                f"checked this camera frame.\n\nStart the run anyway?",
                default='no')
            if unchecked:
                self._sldea_log("⚠⚠ operator started the run ANYWAY with "
                                "the camera picture unchecked")
            return unchecked
        # Into run.log via the prelog buffer, for EVERY pre-flight, so a
        # run carries the numbers it was started on (it used to be
        # clipped ones only, and the 2026-10-01 run left no trace).
        for ln in rep['log_lines']:
            self._sldea_log(ln)
        hint = rep['hint']
        clipped = rep['level'] == 'clipped'
        flat = rep['level'] == 'flat'
        gate = rep['gate']

        win = tk.Toplevel(self.root)
        win.title("Camera pre-flight — SLDEA run")
        win.grab_set()
        result = {'go': False}
        h, w = frame.shape[:2]
        scale = 520 / w
        img = Image.fromarray(frame).resize((520, int(h * scale)))
        draw_preflight_reticle(img)
        photo = ImageTk.PhotoImage(img)
        lbl = tk.Label(win, image=photo)
        lbl.image = photo               # keep a reference
        lbl.pack(padx=8, pady=8)
        tk.Label(win, text=rep['stats_line'], fg=uc.TEXT_ACCENT).pack()
        tk.Label(win, text=hint, fg=uc.TEXT_ALERT if gate else uc.TEXT_ACCENT,
                 wraplength=520,
                 font=('TkDefaultFont', 9, 'bold' if gate else 'normal')
                 ).pack(pady=(2, 0))
        # Advice, never a gate: a device that is not a disc refuses the
        # fit by design, and such runs are reviewed by hand.
        if rep['disc_line']:
            tk.Label(win, text=rep['disc_line'], fg=MUTED,
                     wraplength=520).pack(pady=(2, 0))
        tk.Label(win, text=rep['camera_line'], fg=uc.TEXT_ACCENT,
                 wraplength=520).pack(pady=(4, 0))
        if mismatch:
            # the warning sign and the bold weight are the cue; the colour
            # only repeats it (#361)
            tk.Label(win, text="⚠ " + mismatch, fg=uc.TEXT_ALERT, wraplength=520,
                     justify='left', font=('TkDefaultFont', 9, 'bold')
                     ).pack(pady=(2, 0))
        if rep['mismatch']:
            tk.Label(win,
                     text="⚠ " + sldea_profile.PREVIEW_MISMATCH_HEADLINE,
                     fg=uc.TEXT_ALERT, wraplength=520,
                     font=('TkDefaultFont', 9, 'bold')).pack(pady=(2, 0))
            tk.Label(win, text=rep['mismatch_line'], fg=uc.TEXT_ALERT,
                     wraplength=520).pack()
        tk.Label(win, text="Check: DEA centred in the circle · in focus · "
                           "no glare / clipping", fg=MUTED).pack(pady=(0, 6))
        bf = ttk.Frame(win)
        bf.pack(pady=(0, 10))

        def go():
            # A blown-out baseline is a gate, not a hint: every area this
            # run reports is a difference against this frame. Same
            # treatment as the scope-window check -- you may still
            # proceed, but on purpose, and run.log records it.
            if clipped and not messagebox.askyesno(
                    "Baseline is blown out",
                    f"{hint}\n\nMeasured on the 2026-08-05 CB run: a "
                    f"clipped BACKGROUND did not stop detection (conf "
                    f"0.98-0.99 at every level) because the device "
                    f"itself was in range. What it did cost was a "
                    f"baseline shot at a different exposure from its own "
                    f"ramp frames, which no normalisation can undo."
                    f"\n\nLower the exposure on the Webcam tab and this "
                    f"stops being a question.\n\nStart the run anyway?",
                    default='no', parent=win):
                return
            # A flat frame is the same kind of gate (2026-10-02): there
            # is no disc in it for any later step to find. Yes here is
            # the pre-flight override (decisions 12 and 14, 2026-10-03):
            # it carries into the run, which then does not stop itself
            # on a flat baseline, and the question says so.
            if flat and not messagebox.askyesno(
                    "No picture in this frame",
                    f"{hint}\n\nA run started on a frame like this "
                    f"cannot be measured: Edge Review finds the disc by "
                    f"its darker colour, and this frame has none. The "
                    f"2026-10-01 run recorded a picture like this: 209 s "
                    f"of high voltage up to 3 kV, and 25 of its 26 frames "
                    f"were "
                    f"rejected.\n\nPress No, then Adjust, and fix the "
                    f"picture on the Webcam tab.\n\nIf you start anyway, "
                    f"the run will NOT stop itself on a flat baseline: "
                    f"its baseline picture is still checked and the "
                    f"verdict goes to the Run log, and setup.txt records "
                    f"that you started anyway. Do this only for a faint "
                    f"device you will review by hand.\n\nStart the run "
                    f"anyway?",
                    default='no', parent=win):
                return
            if clipped:
                self._sldea_log("⚠⚠ operator started the run ANYWAY "
                                "on a blown-out baseline")
            if flat:
                self._sldea_preflight_seen['override'] = \
                    sldea_profile.PREFLIGHT_OVERRIDE_NO_PICTURE
                self._sldea_log("⚠⚠ operator started the run ANYWAY "
                                "on a flat pre-flight frame (no picture): "
                                "the baseline picture stop is OFF for "
                                "this run")
            if not gate and not rep['start_default']:
                # a warning that is not a gate: one click starts, and
                # run.log says which button that click was
                self._sldea_log(f"operator pressed: {rep['start_label']}")
            result['go'] = True
            win.destroy()

        def adjust():
            win.destroy()
            self.select_manual_tab('webcam')

        gob = ttk.Button(bf, text=rep['start_label'], command=go)
        gob.pack(side=tk.LEFT, padx=6)
        adjb = ttk.Button(bf, text="✎ Adjust (open Webcam tab)",
                          command=adjust)
        adjb.pack(side=tk.LEFT, padx=6)
        ttk.Button(bf, text="✖ Cancel",
                   command=win.destroy).pack(side=tk.LEFT, padx=6)
        # keyboard path + stacking: a Tk grab blocks only the pointer, and a
        # non-transient dialog could sink behind the main window leaving the
        # app apparently frozen (audit 2026-07-25)
        win.transient(self.root)
        # Return starts the run ONLY from a clean pre-flight. On anything
        # else the start button is not the default and Return is not
        # bound at all, so a reflex Enter cannot energize HV on a picture
        # nobody looked at (2026-10-01: this dialog was confirmed within
        # 4 s, and the run recorded a flat picture).
        if rep['start_default']:
            gob.focus_set()
            win.bind('<Return>', lambda e: go())
        else:
            adjb.focus_set()
        win.bind('<Escape>', lambda e: win.destroy())
        self.root.wait_window(win)
        return result['go']

    def _sldea_open_edge_review(self, rundir, auto=False):
        """Launch the offline SLDEA Edge Review program (its own process, so
        it outlives this GUI). rundir=None opens it on the output dir and it
        preselects the newest run."""
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              'sldea_edge_gui.py')
        target = rundir or self.sldea_outdir.get()
        cmd = [sys.executable, script, target] + (['--auto'] if auto else [])
        proc = sldea_launch(self, "Edge Review", cmd, target)
        if proc is None:
            return
        # Kept (#396): while a window opened here is open, its Save may
        # start a re-run of the video pass, and the job line reports it.
        procs = getattr(self, '_sldea_edge_procs', [])
        self._sldea_edge_procs = [p for p in procs if p.poll() is None]
        self._sldea_edge_procs.append(proc)
        self._sldea_job_resume()

    def _sldea_tuner_confirmed(self):
        """Modal 'are you sure' gate in front of the parameter tuner.

        The tuner's Save rewrites the run's setup.txt — the detection
        settings every later analysis pass will silently use — so casual
        slider-dragging can quietly invalidate a whole run's numbers.
        Returns True only on an explicit 'I understand'."""
        win = tk.Toplevel(self.root)
        win.title("Tune params — advanced")
        win.transient(self.root)
        win.resizable(False, False)
        tk.Label(win, justify='left', wraplength=420, padx=18, pady=14,
                 text="The parameter tuner is an ADVANCED tool.\n\n"
                      "Saving from it rewrites the run's setup.txt — the "
                      "edge-detection settings that Edge Review and every "
                      "later analysis pass will use for that run. Badly "
                      "tuned values silently change every area number.\n\n"
                      "Be sure you know what you are doing.").pack()
        result = {'ok': False}
        btns = tk.Frame(win, pady=10)
        btns.pack()

        def _ok():
            result['ok'] = True
            win.destroy()

        ttk.Button(btns, text="I understand", command=_ok).pack(
            side=tk.LEFT, padx=8)
        cancel = ttk.Button(btns, text="Cancel", command=win.destroy)
        cancel.pack(side=tk.LEFT, padx=8)
        cancel.focus_set()
        win.bind('<Escape>', lambda _e: win.destroy())
        win.grab_set()
        self.root.wait_window(win)
        return result['ok']

    def _sldea_open_tuner(self, rundir):
        """Launch the live parameter tuner (its own process). rundir=None
        resolves the output dir HERE — passing the parent dir straight
        through made the tuner exit code 2 invisibly, so the button never
        worked (audit 2026-07-25).

        Resolution goes through `resolve_run`, NOT `newest_run`: the
        latter only inspects SUB-directories, so with the output dir set
        to a run folder itself — the obvious thing to do while working on
        one run — the button reported "no finished runs (data.csv)" about
        a directory with data.csv sitting in it (bench 2026-08-05).
        `resolve_run` is the shared resolver the CLI and the Windows
        launcher already use, and it accepts a run dir, a parent full of
        runs, or a bench shortcut. Tuning has never required a prior
        detection pass; the resolver was the only thing saying otherwise.
        """
        if not self._sldea_tuner_confirmed():
            return
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              'sldea_tuner.py')
        target = rundir
        if not target:
            parent = self.sldea_outdir.get()
            try:
                import sldea_tuner as _st
                target = _st.resolve_run(parent)
            except Exception:
                target = None
            if not target:
                messagebox.showinfo(
                    "Edge tuner",
                    f"No run found at or under\n{parent}\n\n"
                    f"A run is any folder holding data.csv (or data1.csv, "
                    f"data2.csv …) and a frames/ folder. Point the output "
                    f"dir at the run itself or at a folder of runs.")
                return
        sldea_launch(self, "Edge tuner", [sys.executable, script, target],
                     target)

    def _sldea_open_plot(self, rundir):
        """Launch the cross-run plot window (its own process, like the two
        buttons above) — issue `#223`.

        It is passed the output dir, NOT a resolved run: unlike Edge Review
        and the tuner this tool works on SEVERAL runs at once, so what it
        needs is the folder to list, and it does its own multi-select.
        Passing a single run still works — it lists that run's siblings and
        preselects it — which is what makes this safe to call with a
        rundir from anywhere later."""
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              'sldea_plot_gui.py')
        target = rundir or self.sldea_outdir.get()
        sldea_launch(self, "Plot window", [sys.executable, script, target],
                     target, title="SLDEA plot")

    def _sldea_open_video_review(self):
        """Launch the video review window on the run this tab finished
        last (#395). Its own process, launched like the buttons beside it
        (the same interpreter, the inherited working directory and
        start_new_session), so a decoder stall or a crash in it cannot take
        this GUI down, and it outlives this GUI.

        Nothing here reads the run folder, which is usually on the share:
        this is the Tk thread of the app that drives the HV, and the run
        worker's own Tk calls wait on it. Whether the recording is there
        yet, and whether its video edges are, is the review program's to
        say, in its own process (sldea_video_review.main).

        One review per run from this button: a press while the review it
        started for that run is still running says so on the status bar
        and starts no second one."""
        rundir = getattr(self, '_sldea_video_run', None)
        if not rundir:
            return
        name = os.path.basename(rundir)
        # finished reviews are dropped (poll() also reaps them on Linux)
        self._sldea_video_reviews = {
            k: proc for k, proc in self._sldea_video_reviews.items()
            if proc.poll() is None}
        key = os.path.normcase(os.path.abspath(rundir))
        if key in self._sldea_video_reviews:
            self.status_bar.config(
                text=f"Video review of {name} is already open (started "
                     f"from the SLDEA tab); close it to open it again")
            return
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              'sldea_video_review.py')
        proc = sldea_launch(self, "Video review",
                            [sys.executable, script, rundir], rundir)
        if proc is not None:
            self._sldea_video_reviews[key] = proc

    def sldea_abort(self):
        self._sldea_stop = True
        self._sldea_log("abort requested — stopping; a LIVE run then sets "
                        "its SG channel to 0 V and switches it off…")

    def _sldea_finished(self):
        self._sldea_running = False
        self._sldea_live_ch = None
        self._sldea_dry_ch = None
        self._sldea_sg_dc_ch = None
        self._sldea_scope_chs = None
        # runs after the worker's final finally-block logs, so the SG
        # never-zeroed alarm still reaches run.log before detaching
        with self._sldea_loglock:
            runlog = self._sldea_runlog     # names the run folder, below
            self._sldea_runlog = None
            self._sldea_prelog = None
        self.sldea_run_btn.config(state='normal')
        self.sldea_abort_btn.config(state='disabled')
        # Video review... now opens THIS run's video, when it recorded one
        # (#395). Never raises, so the live view below is still told.
        sldea_video_after_run(self, runlog)
        # The run folder line now warns that this run's folder holds a run
        # (#402), before the next Run press is refused for it. It only
        # schedules a check on a thread and never raises; a test's
        # stand-in app has no line.
        refresh = getattr(self, '_sldea_folder_refresh', None)
        if refresh is not None:
            refresh()
        # Last, once the tab is released: the live view keeps its last
        # frame, labelled RUN ENDED (#376). notify never raises.
        sldea_liveview.notify(self, 'end_run')

    def _sg_live_locked(self, channel=None, parent=None):
        """True (+ loud note) when a LIVE SLDEA run owns this SG channel.

        The Signal Gen tab's writers ask this before they write (Apply,
        Output, Fire, Reconnect), and so does the Waveform Editor's upload.
        `parent` is the window the note belongs to: the editor passes
        itself, as its own dialogs do, so the note opens over the editor
        instead of over the main window."""
        ch = getattr(self, '_sldea_live_ch', None)
        if ch is None or (channel is not None and channel != ch):
            return False
        messagebox.showwarning(
            "Channel in use — LIVE HV run",
            f"SG CH{ch} is driving the Trek in a LIVE SLDEA run.\n\n"
            f"Its controls are locked until the run ends (the other channel "
            f"stays available). Abort the run on the SLDEA tab first if you "
            f"must take over.",
            **({} if parent is None else {'parent': parent}))
        return True

    def _cam_owned_by_sldea(self):
        """True (+ a note) while an SLDEA run owns the camera.

        Found 2026-09-23 while adding video: NOTHING stopped the Webcam tab
        from opening the camera, or rewriting its controls, in the middle
        of a run. A preview grabbed the device the run's stills needed
        (they logged NO FRAME); Apply & Lock replaced the exposure the run
        had locked, so frames on either side of the click were exposed
        differently -- and a video run holds the camera for the whole
        hour. Refused, with the reason, like a LIVE-owned SG channel.

        The run holds it from the moment sldea_run frees the camera for it,
        before the run flag is set (_sldea_starting, #393)."""
        rec = getattr(self, '_sldea_recorder', None)
        held = (getattr(self, '_sldea_running', False)
                or getattr(self, '_sldea_starting', False))
        if not held and not (rec is not None and rec.reader_alive()):
            # ...a run's recorder that is still shutting down holds the
            # camera too, even though the run itself has ended
            return False
        messagebox.showwarning(
            "Camera in use — SLDEA run",
            "An SLDEA run is using the camera until it ends: its snapshots"
            " (and its video, when recording) need the device, and its "
            "exposure is locked for the whole run so every frame is "
            "comparable.\n\nAbort the run on the SLDEA tab first if you "
            "must take the camera over.")
        return True

    def _sldea_log(self, msg):
        line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}\n"
        # Best-effort persistence to <run>/run.log: the messages that
        # matter most (watchdog BLIND, rescale-dialog outcome, the SG
        # never-zeroed alarm) only lived in this Tk widget before. The
        # lock keeps a Tk-thread append from racing the worker's
        # prelog->runlog swap (a line landing between flush and swap was
        # silently dropped).
        try:
            with self._sldea_loglock:
                if self._sldea_runlog:
                    with open(self._sldea_runlog, 'a',
                              encoding='utf-8') as f:
                        f.write(line)
                elif self._sldea_prelog is not None:
                    self._sldea_prelog.append(line)
        except Exception:
            pass

        def up():
            self.sldea_log.config(state='normal')
            self.sldea_log.insert(tk.END, line)
            self.sldea_log.see(tk.END)
            self.sldea_log.config(state='disabled')
        self.root.after(0, up)

    def _sldea_set_status(self, text, fg=MUTED):
        self.root.after(0, lambda: self.sldea_status.config(text=text, fg=fg))

    def _sldea_worker(self, p, outdir, runname, sgch, vch, ich, dry,
                      cam_exp=6, cam_gain=60, diam_mm=16.0, autoproc=False,
                      wd_on=False, wd_ua=100.0, wd_s=3.0, trek_sign=1.0,
                      scope_setup=None, tel_on=False,
                      tel_hz=sldea_profile.TELEMETRY_MAX_HZ, electrode='',
                      concentration_ml=None, cam_expected=False,
                      picture_override='', vid_on=False, vid_fps=1.0,
                      vid_detect=False, film_thickness_um=None,
                      cam_record=None,
                      watchdog_setup=None, watchdog_shadow=None):
        """Host-sequenced staircase runner (daemon thread; no Tk calls except
        via _sldea_log/_sldea_set_status/after). Drives the SG DC offset along
        p.kv_at(t), fires webcam+scope snapshots on schedule, writes the run
        dir (setup.txt + data.csv + telemetry.csv + frames/, and with
        `vid_on` video.mkv + video_frames.csv once the HV is off).

        `cam_expected` is True when the pre-flight got a frame from the
        camera, and `picture_override` names a deliberate start past the
        pre-flight's flat gate ('' for none); both come from
        _sldea_preflight_seen (decisions 12 to 14, 2026-10-03) and decide
        what the baseline frame may do to the run, see
        sldea_profile.baseline_stop_reason.

        `film_thickness_um` is the film thickness box as sldea_run checked
        it (`#398`): the number, '' when the operator declined, None with
        no box. It only reaches setup.txt (sldea_profile.setup_text).

        `cam_record` is setup.txt's camera block as sldea_run built it on
        the Tk thread (sldea_profile.camera_record, #400): the lock this run
        stamps, the camera the pre-flight found, and any fallback value.
        None (a caller that predates it) writes the plain summary line.

        `watchdog_setup` is sldea_run's setup.txt line for the watchdog it
        armed or not (sldea_profile.watchdog_record, #406); None writes no
        line. It only reaches setup.txt: arming still reads wd_on.

        `watchdog_shadow` is sldea_run's setup.txt line for the #219
        N-sigma rule (sldea_profile.shadow_record). With it, a LIVE run
        whose monitor reads run feeds the rule those same reads in SHADOW:
        it acts on nothing, and its outcome and every away read it saw are
        written after the SG is zeroed. None (a caller that predates it)
        runs no shadow."""
        import os
        import csv as _csv
        started = datetime.now()
        tel_hz = sldea_profile.clamp_telemetry_hz(tel_hz)
        tel = None                    # telemetry sidecar (opened below)
        rec = None                    # video recorder (started below)
        vid_staging = None
        vid_stop = None               # words, when its codec check stopped it
        completed = False
        cam_lock_saved = None         # Webcam-tab lock, restored at the end
        shadow = None                 # #219 N-sigma rule, shadow (below)
        shadow_rule = None            # ...the same rule, kept after an error
        shadow_end = None             # its outcome when it could not run
        shadow_base = (None, None)    # 0 kV baseline (median, sigma) for it
        shadow_refused = None         # ...or the baseline the bound refused
        # the folder the SLDEA tab's line showed and sldea_run checked (#402)
        rundir = sldea_profile.run_folder(outdir, runname, started)
        framedir = os.path.join(rundir, 'frames')
        fh = None
        # Capture the SG handle ONCE: a mid-run Reconnect nulls self.sg, and
        # the finally-block shutdown must always reach the instrument this
        # run actually drove (audit 2026-07-25, critical C1/C3 — HV could be
        # left energized while the UI reported 'complete').
        sg = self.sg if not dry else None
        try:
            os.makedirs(framedir, exist_ok=True)
            # Write run metadata FIRST -- before any (possibly slow) camera
            # setup -- so even an interrupted run leaves setup.txt + the header.
            # A typed run name opens it, and data.csv below, with mode 'x'
            # (#402 review): sldea_run checked the folder held no run, but
            # a run that started there since (the dialogs take minutes)
            # makes this one fail HERE, before the camera and the SG, the
            # way a makedirs failure does, instead of writing over it.
            with sldea_profile.open_run_file(rundir, 'setup.txt',
                                             runname) as sf:
                sf.write(p.setup_text(
                    runname or p.run_dirname(started),
                    started.isoformat(timespec='seconds'),
                    sgch, vch, ich, dry,
                    cam_record or sldea_profile.camera_record(cam_exp,
                                                              cam_gain),
                    dea_diam_mm=diam_mm, electrode=electrode,
                    concentration_ml=concentration_ml,
                    film_thickness_um=film_thickness_um,
                    watchdog=watchdog_setup,
                    watchdog_shadow=watchdog_shadow))
                if trek_sign < 0:
                    sf.write("Trek control polarity: INVERTED (control = "
                             "-kV/gain; monitor readings logged as read)\n")
                # The pre-flight override, written where the run's record
                # lives (plain Key: value, like the lines above, on its
                # own after the Snapshots block) and into run.log, before
                # any frame is shot. ASCII, so the locale-encoded open
                # above cannot refuse it.
                override_line, override_log = \
                    sldea_profile.preflight_override_record(picture_override)
                if override_line:
                    sf.write("\n" + override_line + "\n")
                    self._sldea_log(override_log)
                if scope_setup:
                    sf.write("\n--- Scope vertical (read back at run "
                             "start) ---\n")
                    for ln in scope_setup:
                        sf.write(ln + "\n")
                if tel_on and self.scope:
                    sf.write(
                        f"\n--- Telemetry ---\n"
                        f"{sldea_profile.TELEMETRY_FILENAME}: continuous "
                        f"monitor log at {tel_hz:g} Hz "
                        f"(I_Out every sample, V_Out at most every "
                        f"{max(sldea_profile.TELEMETRY_KV_MIN_PERIOD_S, 1.0 / tel_hz):g} s); "
                        f"same sign convention and units as data.csv\n")
                if vid_on:
                    sf.write(
                        f"\n--- Video ---\n"
                        f"{sldea_video.VIDEO_FILENAME}: lossless "
                        f"{sldea_video.VIDEO_FOURCC}, 8-bit grey, "
                        f"{sldea_video.clamp_fps(vid_fps):g} fps target; "
                        f"frame times and commanded kV in "
                        f"{sldea_video.VIDEO_INDEX_FILENAME} (the run's own "
                        f"clock, as telemetry.csv). Snapshots are taken on "
                        f"schedule from the same stream. Written to local "
                        f"disk during the run and moved here once the HV "
                        f"was off; the run log says whether that "
                        f"succeeded.\n")
            # run.log goes live: flush everything logged since Run was
            # pressed (monitor-check outcome included), then append-through.
            # Flush AND swap inside one locked section: a Tk-thread log
            # line arriving between them appended to a buffer that was
            # about to be discarded (review 2026-08-04).
            runlog = os.path.join(rundir, 'run.log')
            with self._sldea_loglock:
                try:
                    with open(runlog, 'a', encoding='utf-8') as lf:
                        lf.writelines(self._sldea_prelog or [])
                except Exception:
                    pass
                self._sldea_runlog = runlog
                self._sldea_prelog = None
            fh = sldea_profile.open_run_file(rundir, 'data.csv', runname,
                                             newline='')
            writer = _csv.DictWriter(fh, fieldnames=p.CSV_COLUMNS)
            writer.writeheader()
            fh.flush()
            self._sldea_log(f"run dir: {rundir}")
            # Telemetry sidecar (#157/#189): the monitor samples this loop
            # already takes, written down instead of discarded. Its own
            # file, so data.csv keeps its one-row-per-frame schema and
            # every reader of it is untouched. A telemetry failure is
            # never a run failure — worst case the run continues blind to
            # its own record.
            if tel_on and self.scope:
                try:
                    tel = sldea_profile.TelemetryLog(
                        os.path.join(rundir,
                                     sldea_profile.TELEMETRY_FILENAME),
                        target_hz=tel_hz)
                    self._sldea_log(
                        f"telemetry: logging to "
                        f"{sldea_profile.TELEMETRY_FILENAME} at "
                        f"{tel.target_hz:g} Hz (kV every "
                        f"{tel.kv_period_s:g} s)")
                except Exception as e:
                    tel = None
                    self._sldea_log(f"⚠ telemetry log could not be opened "
                                    f"({e}) — run continues without it")
            elif tel_on:
                # setup.txt was written from the same condition a moment
                # ago; if the scope went away in between (a Reconnect),
                # say so rather than leaving a promised file missing.
                self._sldea_log("⚠ telemetry armed but the scope is gone — "
                                "no monitor log for this run")
            # --- camera: lock fully manual (WB off) so nothing drifts ---
            spec = None
            try:
                spec = webcam.resolve_camera(0)
                # Gate on a device path, NOT on the bayer kind: an
                # ordinary webcam has the same V4L2 controls, and gating
                # on kind meant the tab's exposure/gain were silently
                # ignored on it (2026-08-05).
                if spec.get('device'):
                    dev = spec['device']
                    for ctrl, val in (('auto_exposure', 1),
                                      ('white_balance_automatic', 0),
                                      ('exposure_time_absolute', cam_exp),
                                      ('gain', cam_gain)):
                        webcam.set_control(dev, ctrl, val)
                    # Re-stamp before EVERY grab -- that is where the
                    # firmware actually wins, since it walks a written
                    # value back within ~0.5 s. LOCKED_CONTROLS is shared
                    # with the Webcam tab's Apply & Lock, so the previous
                    # set is saved and restored in the finally block; a
                    # run must not silently redefine the operator's lock.
                    cam_lock_saved = dict(webcam.LOCKED_CONTROLS)
                    # one definition, shared with the pre-flight, so the
                    # dialog shows what this lock shoots (2026-10-05)
                    webcam.set_locked(sldea_run_lock(cam_lock_saved,
                                                     cam_exp, cam_gain))
            except Exception as e:
                self._sldea_log(f"camera setup failed ({e}) — frames skipped")
                spec = None
            # --- video: the recorder takes the camera BEFORE the SG output
            # is switched on, so everything it could stall on happens at
            # 0 V. From here the stills come off its stream (latest_rgb, a
            # lock and a copy) instead of one-shot grabs that could hold
            # this thread -- the one running the watchdog and the ramp --
            # for minutes on a wedged camera. If the stream delivers
            # nothing, the run falls back to one-shot stills: a video
            # nobody got is no reason to lose the snapshots too. ---
            if vid_on and spec is None:
                self._sldea_log("⚠ video requested but there is no camera "
                                "— no recording")
                # setup.txt promised a video above; the other no-video
                # branches below say so there too (#392 review)
                try:
                    with open(os.path.join(rundir, 'setup.txt'), 'a') as sf:
                        sf.write("Video outcome: NOT recorded: camera setup "
                                 "failed\n")
                except OSError:
                    pass
            elif vid_on:
                dev = spec.get('device')
                # unique per RUN, not per run name: a reused name while the
                # last run's video is still being moved must not hand that
                # move this run's half-written file
                vid_staging = os.path.join(
                    sldea_video.staging_root(),
                    f"{os.path.basename(rundir)}_"
                    f"{started.strftime('%Y%m%d_%H%M%S_%f')}")
                try:
                    rec = sldea_video.VideoRecorder(
                        lambda: sldea_video.open_stream(spec),
                        vid_staging, fps=vid_fps, kv_at=p.kv_at,
                        log=self._sldea_log,
                        # the preview's own periodic re-stamp: gain
                        # excluded, since the DFK's auto-gain rewrites it
                        # within ~0.5 s and re-writing it only flickers
                        # (bench 2026-07-24)...
                        refresh=((lambda: webcam.apply_locked(
                            dev, exclude={'gain'})) if dev else None),
                        # ...and before EVERY still, the full lock, gain
                        # included -- what a one-shot grab stamps, so a
                        # still off the stream is exposed like one
                        restamp=((lambda: webcam.apply_locked(dev))
                                 if dev else None)
                    ).start()
                except Exception as e:
                    rec = None
                    self._sldea_log(f"⚠ video recorder did not start ({e}) "
                                    f"— snapshots only")
                if rec is not None and not rec.wait_first_frame(5.0):
                    self._sldea_log(
                        "⚠ video: the camera stream delivered nothing in "
                        "5 s — NO recording; snapshots fall back to "
                        "one-shot grabs" + (f" ({rec.error})" if rec.error
                                            else ""))
                    # registered before it is stopped: a reader that
                    # outlasts stop()'s timeout still holds the camera, and
                    # the guards that ask reader_alive() must see it
                    self._sldea_recorder = rec
                    rec.stop(timeout=5.0)
                    rec = None
                    try:
                        os.rmdir(vid_staging)        # empty: nothing written
                    except OSError:
                        pass
                # The codec at the size this stream ACTUALLY delivers, with
                # its own frame, still at 0 V (2026-10-06). The Run
                # pre-flight probes 64 x 48 only, and FFV1 on Windows
                # OpenCV 4.13 silently crops an odd size to even and has
                # thrown on the first write at some even ones. A failure
                # stops the run HERE, through the stop flag Abort uses, so
                # the SG output below is never switched on: the operator
                # asked for a lossless video, and this thread cannot ask
                # whether to go on without one (the pre-flight's own
                # codec question defaults to No for the same reason).
                # A check that hangs is given up on after
                # CODEC_CHECK_TIMEOUT_S and fails the same way (#392).
                # A stream that will not start (above) still falls back to
                # one-shot stills, as before: the owner decided it does not
                # stop the run (SLDEA_DECISIONS 2026-10-06, #392).
                if rec is not None and not self._sldea_stop:
                    ok, codec_why = rec.check_codec()
                    if ok:
                        self._sldea_log(
                            f"video: {sldea_video.VIDEO_FOURCC} checked at "
                            f"{rec.probed_size[0]} x {rec.probed_size[1]}, "
                            f"the stream's own size: lossless")
                    else:
                        vid_stop = sldea_video.codec_stop_words(codec_why, dry)
                        self._sldea_stop = True
                        self._sldea_log(vid_stop['stopped'])
                        self._sldea_recorder = rec    # as above: guards
                        rec.stop(timeout=5.0)
                        # a check given up on may still be writing in the
                        # folder, and on a hung disk rmdir would hang here
                        probing = rec.codec_check_running()
                        rec = None
                        try:
                            if not probing:
                                os.rmdir(vid_staging)  # empty: nothing written
                        except OSError:
                            pass
                if rec is not None:
                    self._sldea_recorder = rec    # the Webcam-tab guard
                    self._sldea_log(
                        f"video: recording {rec.fps:g} fps to local disk "
                        f"({vid_staging}); moved into the run folder when "
                        f"the run ends")
                # setup.txt promised a video before any of this ran; say
                # what actually happened, so a fallback run does not claim
                # a recording (and stream-taken stills) it never had
                if rec is not None:
                    outcome = ("recording started; snapshots taken off the "
                               "stream")
                elif vid_stop:
                    # ASCII, so the locale-encoded open cannot refuse it
                    outcome = ("NOT recorded: the codec check at the "
                               "camera's frame size failed ("
                               + codec_why.encode('ascii', 'replace').decode()
                               + "), so the run was stopped before any HV")
                else:
                    outcome = ("NOT recorded -- the camera stream did not "
                               "start; snapshots were one-shot grabs as "
                               "without video")
                try:
                    with open(os.path.join(rundir, 'setup.txt'), 'a') as sf:
                        sf.write("Video outcome: " + outcome + "\n")
                except OSError:
                    pass
            # Abort pressed during the camera/video startup above (up to
            # ~10 s when a stream will not start): do not switch the SG on
            # or learn a baseline for a run that is already over.
            # --- SG: DC control voltage, output ON (live only) ---
            # The stop is checked again under the SG's own I/O lock, and the
            # three writes and the mark are all made before it is let go
            # (#471), as the level writes are (#460). Continuous Logging can
            # hold that lock past window close's wait; close then finds no
            # mark, writes no zero and switches the outputs off, and writes
            # queued here used to land after that, leaving the channel ON at
            # DC 0 V. Now a stop set while this waits means no write and no
            # mark, and a close after the check queues behind these writes.
            # `sg` is the handle captured above, which the finally block
            # zeroes; on a LIVE run it is self.sg, as the SG's Reconnect is
            # refused once sldea_run has claimed the channel. Nothing under
            # the lock may hand work to the Tk thread (no _sldea_log, status
            # or root.after: a Tk callback, window close, can wait for this
            # lock); only driver writes, each re-taking this RLock, and one
            # attribute. A write that raises leaves the `with`, which lets
            # the lock go.
            if not dry and sg is not None and not self._sldea_stop:
                with _io_lock(sg):
                    if not self._sldea_stop:
                        sg.set_load_polarity(sgch, load='HZ',
                                             polarity='NOR')
                        sg.set_basic_wave(sgch, WVTP='DC', OFST=0.0)
                        # From here the channel holds the run's levels, so
                        # window close zeroes it if the run has not
                        # finished (#460)
                        self._sldea_sg_dc_ch = sgch
                        sg.set_output(sgch, True)

            # Arming the breakdown watchdog. One rule (owner decision
            # 2026-10-08, #423): a ticked LIVE run always arms, and only a
            # stop (■ Abort, or the window closed) leaves it NOT armed. With
            # a usable 0 kV baseline it trips on |I - baseline|; with no
            # usable baseline, or no scope at all, on the absolute rule
            # |I| >= trip, and the records say which. An armed tick with no
            # scope fails its read, which counts toward the 10 s CURRENT
            # MONITORING LOST alarm, and the next tick reads self.scope
            # afresh, so a scope a later Reconnect brings back is watched.
            #
            # A scope Reconnect in flight while the run arms (a LIVE
            # Reconnect confirmed in the run's first seconds, #339) is
            # waited for, at 0 V, before the run clock starts, with the SG
            # on at 0 V as above. Only a ticked LIVE run waits, only for the
            # scope's own Reconnect (_scope_reconnecting, set on the Tk
            # thread before the handle goes and cleared after the new one
            # is in place), and all its waits together last at most
            # SLDEA_SCOPE_WAIT_S from the first one's start. ■ Abort ends a
            # wait within one poll. It waits at the arming line when the
            # scope is gone there, and again when the 0 kV baseline below
            # comes up short while a Reconnect runs (the likelier case: the
            # baseline takes about 2.8 s at the bench's 0.13 s reads), then
            # takes the baseline again. Nothing in the profile, the stills,
            # the video or telemetry moves: none of them starts before the
            # run clock. No Reconnect in flight, no wait.
            waits = []                # #423: (outcome, seconds) per wait
            wait_from = [None]        # ...when the first one began

            def note(line=None, rows=()):
                """run.log and setup.txt for one step of the arming (#423),
                written here, at 0 V, before the run clock starts. ASCII
                rows: setup.txt is written in the locale encoding."""
                if line:
                    self._sldea_log(line)
                if rows:
                    try:
                        with open(os.path.join(rundir, 'setup.txt'),
                                  'a') as sf:
                            sf.write("".join(r + "\n" for r in rows))
                    except OSError:
                        pass

            def wait_for_scope(good=None):
                """Wait at 0 V while the scope's own Reconnect is in flight
                -> 'back', 'failed', 'timeout' or 'aborted' (#423). `good`
                is None at the arming line, else how many 0 kV reads the
                baseline got before this wait. One bound for all waits."""
                limit = float(self.SLDEA_SCOPE_WAIT_S)
                w0 = time.monotonic()
                if wait_from[0] is None:
                    wait_from[0] = w0
                note(sldea_profile.scope_wait_start_line(
                    limit, limit - (w0 - wait_from[0]), good))
                shown = None
                while True:
                    # The mark first, then the handle: _reconnect's done()
                    # sets the handle before it clears the mark, so with
                    # the mark read clear, the handle read next is final.
                    connecting = getattr(self, '_scope_reconnecting', False)
                    now = time.monotonic()
                    if self._sldea_stop:
                        outcome = 'aborted'
                    elif self.scope is not None:
                        outcome = 'back'
                    elif not connecting:
                        outcome = 'failed'
                    elif now - wait_from[0] >= limit:
                        outcome = 'timeout'
                    else:
                        if shown != int(now - wait_from[0]):
                            shown = int(now - wait_from[0])
                            self._sldea_set_status(
                                f"LIVE  waiting at 0 V for the scope "
                                f"Reconnect: {shown}/{limit:g} s",
                                fg=uc.TEXT_ALERT)
                        time.sleep(self.SLDEA_POLL_S)
                        continue
                    break
                waits.append((outcome, now - w0))
                note(*sldea_profile.scope_wait_lines(
                    outcome, now - w0, limit, good))
                return outcome

            def bound_left():
                """True while the one wait bound has time left (#423)."""
                return (wait_from[0] is None
                        or time.monotonic() - wait_from[0]
                        < float(self.SLDEA_SCOPE_WAIT_S))

            if (wd_on and not dry and self.scope is None
                    and not self._sldea_stop
                    and getattr(self, '_scope_reconnecting', False)):
                wait_for_scope()
            # Armed unless the run was stopped: during a wait, or before
            # this line with no scope here (an Abort or a check before the
            # HV; the SG was never switched on then). A stopped run that
            # does have its scope builds the watchdog as it always has; its
            # run loop never starts.
            stopped_unarmed = bool(
                (waits and waits[-1][0] == 'aborted')
                or (self._sldea_stop and self.scope is None))
            watchdog = (sldea_profile.BreakdownWatchdog(wd_ua, wd_s)
                        if (wd_on and not dry and not stopped_unarmed)
                        else None)
            # No scope here (a Reconnect that failed or ran out, or one
            # that failed before this line): armed on the absolute rule
            # with nothing to read yet, and no baseline to take. This
            # supersedes #406's run-on-NOT-armed for that case. Read once,
            # so the records and the baseline below agree.
            no_scope = watchdog is not None and self.scope is None
            if no_scope:
                note(*sldea_profile.absolute_no_scope_record(wd_ua))
            elif wd_on and not dry and watchdog is None:
                note(*sldea_profile.stopped_not_armed_record(
                    waits[-1][1] if waits else None))
            based = False             # a baseline was taken to a verdict
            if watchdog is not None and not no_scope \
                    and not self._sldea_stop:
                # Learn the I_Out rest level at 0 kV (SG is at 0 V here) so
                # the trip is |I − baseline|, not |I|: the whole 07-29
                # campaign sat on a stiff −16 µA instrument offset that
                # silently skewed the absolute threshold (34 µA of real
                # headroom one polarity, 66 the other). Unreadable scope →
                # no baseline → absolute behaviour, exactly as before.
                # Settle first: set_output just energized the SG path and
                # the first reads ride that transient — 0.5 s plus two
                # discarded reads keep it out of the median (review
                # 2026-08-04).
                retaken = False
                while True:
                    time.sleep(0.5)
                    base = []
                    took_from = self.scope
                    for k in range(10):
                        # Abort, or the window closing, ends the baseline
                        # at once: ten reads can take 10 x 5 s on a scope
                        # that times out (#423 HV review, 2026-10-08).
                        if self._sldea_stop:
                            break
                        try:
                            mi, _st = self.scope.measure_raw('MEAN', ich)
                        except Exception:
                            mi = None
                        if k >= 2 and mi is not None:
                            base.append(measured_ua(mi))
                        time.sleep(0.1)
                    if len(base) >= 4 or self._sldea_stop:
                        break
                    # Short, with the scope's Reconnect in flight and time
                    # left in the one bound: wait for it, then take the
                    # whole baseline again (#423).
                    if getattr(self, '_scope_reconnecting', False):
                        if bound_left() \
                                and wait_for_scope(len(base)) == 'back':
                            continue
                        break
                    # Short, and a Reconnect already put a new session in
                    # place during these reads: take the baseline once more
                    # on it, within the bound (#423 HV re-check).
                    fresh = self.scope
                    if (fresh is not None and fresh is not took_from
                            and not retaken and bound_left()):
                        retaken = True
                        note(*sldea_profile.baseline_retake_line(len(base)))
                        continue
                    break
                if self._sldea_stop:
                    pass              # the run is over: no baseline verdict
                elif len(base) >= 4:
                    based = True
                    base.sort()
                    n = len(base)
                    med = (base[n // 2] if n % 2 else
                           0.5 * (base[n // 2 - 1] + base[n // 2]))
                    # The reads' spread too, for the #219 shadow: its
                    # sigma before the run has landing reads of its own.
                    # (Not `dev`: that is the camera device above, which
                    # the recorder's restamp lambda reads when it runs.)
                    spread = sorted(abs(v - med) for v in base)
                    mad = (spread[n // 2] if n % 2 else
                           0.5 * (spread[n // 2 - 1] + spread[n // 2]))
                    # Credibility bound (sldea_profile.credible_baseline_ua):
                    # a large 'rest level' at 0 kV is a standing fault
                    # current, and anchoring the deviation trip to it would
                    # normalize the fault. The absolute rule then trips on
                    # it — the correct outcome.
                    if sldea_profile.credible_baseline_ua(med, wd_ua):
                        shadow_base = (med, 1.4826 * mad)
                        watchdog.baseline_ua = med
                        self._sldea_log(
                            f"watchdog baseline {med:.1f} µA "
                            f"(median of {n} reads at 0 kV); trip "
                            f"|I−baseline| ≥ {wd_ua:g} µA for {wd_s:g}s")
                    else:
                        shadow_refused = med
                        self._sldea_log(
                            f"⚠ watchdog baseline {med:.1f} µA is not a "
                            f"credible 0 kV rest level — keeping absolute "
                            f"trip |I| ≥ {wd_ua:g} µA")
                else:
                    based = True
                    # Too few reads, on time or after a wait: the absolute
                    # rule (owner decision 2026-10-08, #423). It reads
                    # whatever scope there is on every tick and trips as
                    # soon as one answers, and reads that keep failing
                    # raise the 10 s CURRENT MONITORING LOST alarm. It
                    # costs precision at a non-zero rest level. setup.txt
                    # says so, so it does not claim a learned baseline.
                    self._sldea_log(
                        f"watchdog baseline unavailable ({len(base)}/8 "
                        f"reads ok) — absolute trip |I| ≥ {wd_ua:g} µA "
                        f"for {wd_s:g}s")
                    note(rows=[sldea_profile.absolute_fallback_line(
                        wd_ua, len(base))])
            if waits and based:
                note(sldea_profile.scope_wait_armed_line(
                    sum(w for _o, w in waits), len(waits)))
            # #219: the N-sigma rule in SHADOW on a LIVE run whose monitor
            # reads run (the watchdog armed, or telemetry on): the same
            # wd_on and tel_on sldea_run worded its setup.txt line from,
            # so a run whose line says OFF gets no shadow and no end line.
            # It is fed only what the monitor tick below already reads and
            # acts on nothing. Not armed on a refused 0 kV baseline: a
            # deviation rule anchored to a standing fault current would
            # take the fault as normal (the reason BreakdownWatchdog
            # refuses it).
            if watchdog_shadow is not None and not dry and (wd_on or tel_on):
                if watchdog is None and tel is None:
                    shadow_end = "not run: no current reads this run"
                elif shadow_refused is not None:
                    shadow_end = (f"not armed: the 0 kV baseline "
                                  f"{shadow_refused:.1f} uA was refused "
                                  f"(a standing fault current)")
                else:
                    shadow = shadow_rule = sldea_profile.NSigmaWatchdog(
                        base_loc=shadow_base[0], base_sigma=shadow_base[1])
            self._sldea_voff_logged = False   # V_Out clip: log once per run
            self._sldea_ioff_logged = False   # I_Out clip: log once per run
            snaps = sorted(p.snapshots, key=lambda s: s['t'])
            si = 0
            t0 = time.monotonic()
            if rec is not None:
                rec.set_t0(t0)            # frames join the staircase clock
            # which still the last full restamp was requested for, and when
            stamp_for, stamp_req_t = None, None

            def stream_frame_for(i):
                """(frame, t) off the recorder for still `i`, or (None,
                None) when no acceptable frame has arrived yet: one
                captured no earlier than the still's scheduled moment and,
                when a full restamp was requested for it, no earlier than
                that restamp. One rule for the run loop and for the stills
                still pending when the staircase ends (2026-10-05)."""
                nb = snaps[i]['t']
                if stamp_for == i and rec.can_restamp:
                    rt = rec.restamp_done_t()
                    nb = (max(nb, rt) if rt is not None
                          and rt >= stamp_req_t else None)
                if nb is None:
                    return (None, None)
                return rec.latest_rgb(not_before=nb)

            last_status = -1.0
            last_kv = None
            last_mon = -1.0
            # One monitor cadence for both consumers. With the watchdog
            # armed the gate stays at 0.5 s whatever telemetry's rate: the
            # watchdog's confirm streak was designed around 0.5 s, and a
            # logging feature does not re-time it. The gate is a minimum,
            # not a period: a tick fires on the first poll pass at least
            # mon_dt after the last one, so it runs late by up to one pass
            # (SLDEA_POLL_S plus that pass's work) or by a snapshot grab.
            # LIVE runs recorded a median tick of 0.56 s and gaps up to
            # 1.45 s (#424); nobody has validated the confirm streak
            # against those numbers. With the watchdog armed, a run's
            # "telemetry:" log line gives the tick rate only when
            # telemetry runs at 2 Hz. Telemetry (capped at 2 Hz, so never
            # faster) decimates off the tick. Telemetry alone sets its own
            # period.
            mon_dt = 0.5 if watchdog is not None else (
                tel.period_s if tel is not None else 0.5)
            wd_bad_since, wd_blind = None, False
            base_stop = False         # the baseline frame ended the run
            stop_words = {}           # ...and the words for that, if so
            while not self._sldea_stop:
                el = time.monotonic() - t0
                self._sldea_elapsed = el          # feeds the preview playhead
                if el > p.total_duration_s + 0.3:
                    break
                # Monitor tick: ~2 Hz current check for the breakdown
                # watchdog (deliberately slow to trip -- sustained
                # overcurrent only, see BreakdownWatchdog) and, on the same
                # single read, the telemetry row. The read happens ONCE per
                # tick: telemetry costs no extra current round-trip, which
                # is the whole premise of #157.
                # `tel.failed` matters here: once the log has given up, a
                # telemetry-only run must stop taking scope reads for
                # nobody (three locked round-trips every tick, contending
                # with the Continuous Logging tab for the same instrument).
                if (watchdog is not None
                        or (tel is not None and not tel.failed)) \
                        and el - last_mon >= mon_dt:
                    last_mon = el
                    try:
                        mi, wst = self.scope.measure_raw('MEAN', ich)
                    except Exception as e:
                        mi, wst = None, 'error'
                        if wd_bad_since is None:
                            self._sldea_log(f"⚠ monitor scope read failed: "
                                            f"{e}")
                    ioff = wst == 'offscreen'
                    ua = measured_ua(mi) if mi is not None else None
                    if ioff and not self._sldea_ioff_logged:
                        self._sldea_ioff_logged = True
                        self._sldea_log("⚠ I_Out off-screen (9.9E37 "
                                        "sentinel) — a clipping current is "
                                        "over any trip level, counted as an "
                                        "over-trip sample")
                    # Monitoring-loss alarm (policy 2026-07-25: warn loudly,
                    # keep running). Unreadable samples used to disarm the
                    # watchdog in total silence. An OFFSCREEN current is
                    # evidence (huge current), NOT monitoring loss.
                    if ua is None and not ioff:
                        if wd_bad_since is None:
                            wd_bad_since = el
                        elif el - wd_bad_since >= 10.0 and not wd_blind:
                            wd_blind = True
                            self._sldea_log(
                                "⚠⚠ CURRENT MONITORING LOST — scope "
                                "unreadable for 10 s"
                                + (", breakdown watchdog is BLIND"
                                   if watchdog is not None else "")
                                + ". Run continues; watch the DEA and "
                                "abort manually if in doubt.")
                    else:
                        if wd_blind:
                            self._sldea_log("current monitoring recovered")
                        wd_bad_since, wd_blind = None, False
                    # Telemetry BEFORE the trip branch would delay the abort
                    # by a kV round-trip, so the watchdog decides first and
                    # the periodic row is written below (the trip writes its
                    # own event row, off the reading that tripped it).
                    if watchdog is not None \
                            and watchdog.update(el, ua, offscreen=ioff):
                        self._sldea_bd_tripped = True
                        # Branch on the NATURE of the tripping evidence,
                        # not on last_ua being unset: after any earlier
                        # readable sample, an off-screen streak tripping
                        # used to print that stale below-trip number as
                        # the alarm current (review 2026-08-04).
                        if watchdog.last_offscreen:
                            itxt = "OFF-SCREEN (clipping)" + (
                                f"; last readable "
                                f"{watchdog.last_ua:.0f} µA"
                                if watchdog.last_ua is not None else "")
                        else:
                            itxt = f"{watchdog.last_ua:.0f} µA"
                        self._sldea_log(
                            f"⚡ BREAKDOWN CONFIRMED — I={itxt}"
                            + f" sustained >{wd_s:g}s. Capturing frame, "
                            f"then aborting (its SG channel to 0 V, then "
                            f"off).")
                        # Date the trip electrically, from the very reading
                        # that tripped it — the frame capture below takes
                        # hundreds of ms and a fresh scope read, so its row
                        # is a different (later) instant.
                        #
                        # hold_flush FIRST: from here to the SG reaching
                        # 0 V the Trek is still arcing, and on a stalled
                        # share the two telemetry writes on this path
                        # measured +4 s of HV-live time (review
                        # 2026-08-05). The rows are still WRITTEN — they
                        # are the record of the event — but nothing waits
                        # on the file system until tel.close(), which the
                        # finally block runs after the SG is zeroed.
                        if tel is not None:
                            tel.hold_flush = True
                            tel.event(
                                el, datetime.now().isoformat(
                                    timespec='milliseconds'),
                                p.kv_at(el), 'BREAKDOWN CONFIRMED',
                                ua=ua, i_status=wst)
                        self._sldea_capture(
                            p, {'t': el, 'step': 99,
                                'nominal_kv': p.kv_at(el),
                                'tag': 'breakdown'},
                            si + 1, spec, framedir, writer, fh, vch, ich,
                            dry,
                            note=f"WATCHDOG: breakdown confirmed "
                                      f"(dev >{wd_ua:g}µA for {wd_s:g}s)",
                            tel=tel, t0=t0,
                            # the newest frame as it is: speed matters
                            # more than a restamp on the way to zero
                            stream=rec is not None,
                            stream_frame=(rec.latest_rgb()
                                          if rec is not None
                                          else (None, None)))
                        self._sldea_stop = True
                        break
                    # The #219 shadow, on the same read, AFTER the watchdog
                    # decided: it cannot delay a trip, and it acts on
                    # nothing. A would-trip is one telemetry event row now
                    # (no current on it, so no reader counts the read twice)
                    # and one run.log line after the SG is zeroed. Every
                    # away read, a lone one included, is only kept in the
                    # rule's memory here (capped) and written after the SG
                    # is zeroed: no file or Tk call on this loop for it. Any
                    # error stops only the shadow, never this loop.
                    if shadow is not None and not shadow.tripped:
                        try:
                            if (shadow.update(el, p.kv_at(el), ua,
                                              offscreen=ioff)
                                    and tel is not None):
                                # Written, not flushed (HV review
                                # 2026-10-08): this row is the one file
                                # write the shadow adds to this loop, and
                                # its own flush on a stalled share delayed
                                # the next tick's live trip by the stall.
                                # hold_flush keeps the row in the file's
                                # buffer; the next flush (the periodic row
                                # below, or tel.close() after the SG is
                                # zeroed) writes it out.
                                held = tel.hold_flush
                                tel.hold_flush = True
                                try:
                                    tel.event(
                                        el, datetime.now().isoformat(
                                            timespec='milliseconds'),
                                        p.kv_at(el), "SHADOW N-sigma "
                                        + shadow.outcome_text())
                                finally:
                                    tel.hold_flush = held
                        except Exception as e:
                            shadow_end = (f"stopped by an error at "
                                          f"{el:.1f} s: "
                                          f"{type(e).__name__}: {e}")
                            shadow = None
                    # Periodic telemetry row, off the current already read.
                    # V_Out costs a SECOND locked round-trip, so it is
                    # sub-sampled (>= 1 s) — nominal_kV carries the exact
                    # commanded voltage on every row regardless.
                    if tel is not None and tel.due(el):
                        kv_t, vst_t = None, None
                        if tel.kv_due(el):
                            try:
                                mv, vst_t = self.scope.measure_raw('MEAN',
                                                                   vch)
                                kv_t = (measured_kv(mv)
                                        if mv is not None else None)
                            except Exception:
                                kv_t, vst_t = None, 'error'
                        tel.sample(
                            el,
                            datetime.now().isoformat(timespec='milliseconds'),
                            p.kv_at(el), ua=ua,
                            i_status=wst, kv=kv_t, v_status=vst_t or '')
                # Never a new level once a stop is asked: the scope read
                # above can outlast window close's wait, and a level written
                # after close has zeroed the channel would stay set (#460).
                # The stop is checked again under the SG's own I/O lock,
                # which close's zero also takes, because another thread
                # (Continuous Logging reads the SG) can hold that lock past
                # the wait: whichever write gets it first, no level lands
                # after the zero. The finally block zeroes as before.
                if sg is not None and not self._sldea_stop:
                    kv = p.kv_at(el)
                    if last_kv is None or abs(kv - last_kv) > 1e-4:
                        err = None
                        with _io_lock(sg):
                            if not self._sldea_stop:
                                try:
                                    sg.set_offset(
                                        sgch,
                                        trek_sign * control_v_for_kv(kv))
                                except Exception as e:
                                    err = e
                                last_kv = kv
                        if err is not None:
                            self._sldea_log(f"SG set_offset error: {err}")
                # A video run's stills come off the stream, and must be
                # exposed like one-shot stills and taken no EARLIER than
                # scheduled (adversarial review 2026-09-23). So: ask the
                # reader for a full restamp a little ahead of each still,
                # then take only a frame captured after BOTH the restamp
                # and the scheduled moment. Until one arrives the still
                # simply waits for the next 0.1 s tick -- this loop never
                # blocks -- and after STILL_WAIT_S it is logged NO FRAME.
                if rec is not None and si < len(snaps) and stamp_for != si \
                        and el >= snaps[si]['t'] - self.SLDEA_STAMP_LEAD_S:
                    stamp_for, stamp_req_t = si, el
                    rec.request_restamp()
                while si < len(snaps) and el >= snaps[si]['t']:
                    got = (None, None)
                    if rec is not None:
                        got = stream_frame_for(si)
                        if got[0] is None and \
                                el - snaps[si]['t'] < self.SLDEA_STILL_WAIT_S:
                            break              # try again next tick
                    shot = self._sldea_capture(
                        p, snaps[si], si + 1, spec, framedir, writer, fh,
                        vch, ich, dry, tel=tel, t0=t0,
                        stream=rec is not None, stream_frame=got)
                    si += 1
                    # Baseline picture check (2026-10-02). The warm-up and
                    # baseline frames are the only ones shot with the run's
                    # real camera settings before the staircase, so a flat
                    # baseline (the 2026-10-01 run: contrast 2 gray levels,
                    # then 209 s of HV up to 3 kV for nothing) ends the run
                    # HERE, through the same stop flag Abort sets: the loop
                    # exits and the finally block zeroes the SG exactly as
                    # it does on any abort. Nothing in this block talks to
                    # an instrument. Only the check itself sits in the try:
                    # one that cannot run is logged and the run carries on
                    # unchanged, and a stop sets the stop flag before
                    # anything else is attempted.
                    #
                    # Since 2026-10-03 (decisions 12 to 14): no frame at
                    # all for the baseline stops the run the same way when
                    # the pre-flight had a camera, and the pre-flight
                    # override switches both stops off for this run. The
                    # check still runs and its verdict is still logged.
                    # The rule is sldea_profile.baseline_stop_reason.
                    #
                    # The baseline is shot in the tick in which the first
                    # ramp begins (the SG write above comes first), so the
                    # drive is not at 0 here: last_kv is what was commanded,
                    # and it goes into run.log instead of being assumed. In
                    # a video run the still is the first stream frame after
                    # its moment, up to SLDEA_STILL_WAIT_S later, so the
                    # drive can be further up the ramp by then.
                    if snaps[si - 1]['tag'] == 'baseline':
                        flat, line = False, None
                        if shot is not None:
                            try:
                                flat, line = \
                                    sldea_profile.baseline_picture_check(
                                        shot, picture_override)
                            except Exception as e:
                                flat, line = False, (
                                    f"⚠ baseline picture check could not "
                                    f"run ({e}): the run continues "
                                    f"unchanged")
                        elif cam_expected:
                            line = sldea_profile.no_baseline_frame_line(
                                picture_override, video=rec is not None)
                        why = sldea_profile.baseline_stop_reason(
                            shot is not None, flat, cam_expected,
                            picture_override)
                        if why:
                            base_stop = True
                            self._sldea_stop = True
                        if line:
                            self._sldea_log(line)
                        if base_stop:
                            stop_words = sldea_profile.baseline_stop_words(
                                why, sg is None, last_kv,
                                video=rec is not None)
                            self._sldea_log(stop_words['stopped'])
                            break
                if base_stop:
                    # straight to the shutdown below, as the breakdown
                    # branch does: no status tick, no poll sleep first
                    break
                if el - last_status >= 1.0:
                    self._sldea_set_status(
                        f"{'DRY' if dry else 'LIVE'}  t={el:.0f}/"
                        f"{p.total_duration_s:.0f}s  ~{p.kv_at(el):.2f} kV  "
                        f"frames {si}/{len(snaps)}",
                        fg=uc.TEXT_OK if dry else uc.TEXT_ALERT)
                    last_status = el
                time.sleep(self.SLDEA_POLL_S)
            # THE LAST STILL OF A VIDEO RUN (adversarial review 2026-10-05).
            # The loop above ends 0.3 s after the staircase, but a stream
            # still may wait up to STILL_WAIT_S (1.5 s) for its frame, and
            # the final pre-ramp is scheduled snap_lead_s (1 s by default)
            # before the end. A still still waiting when the loop ended
            # was dropped: no data.csv row, no NO FRAME note, and only
            # "N-1/N frames" in run.log to show it. Waiting longer would
            # hold the Trek at its last level longer, so instead every
            # still left pending on a run that reached its end gets one
            # last look at the stream and then its row, with the frame or
            # as NO FRAME, exactly as a still that timed out mid-run does.
            # An aborted or tripped run writes no extra rows, as before.
            if rec is not None and not self._sldea_stop:
                while si < len(snaps):
                    self._sldea_capture(p, snaps[si], si + 1, spec, framedir,
                                        writer, fh, vch, ich, dry,
                                        tel=tel, t0=t0, stream=True,
                                        stream_frame=stream_frame_for(si))
                    si += 1
            if getattr(self, '_sldea_bd_tripped', False):
                done = 'BREAKDOWN-ABORT'
            elif self._sldea_stop:
                done = 'aborted'
            else:
                done = 'complete'
                completed = True
            self._sldea_log(f"run {done}: {si}/{len(snaps)} frames")
            stop_box = None
            if done == 'aborted':
                stop_box = stop_words if base_stop else vid_stop
            if stop_box:
                # Say WHY in words where the operator looks: an OK-blue
                # "aborted" would read as their own Abort. The box is
                # queued on the Tk thread; this thread goes straight on to
                # the finally block and zeroes the SG without waiting.
                self._sldea_set_status(stop_box['status'], fg=uc.TEXT_ALERT)
                # (sldea_alarm: a held launch box waits for it, #429)
                try:
                    self.root.after(0, lambda: sldea_alarm(
                        self, messagebox.showwarning,
                        stop_box['title'], stop_box['box']))
                except Exception:
                    pass
            else:
                self._sldea_set_status(
                    f"{done} — {si} frames",
                    fg=uc.TEXT_ALERT if done == 'BREAKDOWN-ABORT' else uc.TEXT_OK)
            if done == 'complete' and autoproc and si > 0:
                self._sldea_log("auto-opening Edge Review…")
                self.root.after(
                    0, lambda: self._sldea_open_edge_review(rundir, auto=True))
        except Exception as e:
            self._sldea_log(f"ERROR: {e}")
            self._sldea_set_status("error", fg=uc.TEXT_ALERT)
        finally:
            # the tab is released whatever happens in here (outer finally):
            # an exception anywhere below used to be able to leave it
            # 'running' for the rest of the session (review 2026-09-23)
            try:
                # Recording ends before anything else -- a flag, it cannot
                # block: frames after the staircase would be filed under its
                # planned kV while the SG below is already at 0.
                if rec is not None:
                    try:
                        rec.end_recording()
                    except Exception:
                        pass
                # GUARANTEED HV shutdown: always zero the SG this run drove
                # (captured handle — survives a mid-run Reconnect): offset
                # to 0 V, then output off, one write each, no ramp. And NEVER
                # swallow a failure silently: the old bare `except: pass` let a
                # dead link end a run green while the Trek stayed energized
                # (audit 2026-07-25, criticals C1-C3).
                if sg is not None:
                    zeroed = False
                    # Once window close has begun (#472), each attempt takes
                    # the SG's I/O lock for both writes, and the attempt on
                    # `sg` reads the close's record as its hold begins. A
                    # close that records holds that lock from its writes
                    # until it has closed the session, so a record seen here
                    # means the channel was left as it says (0 V and off, or
                    # off), and the session closed, before this attempt
                    # began. A close that comes during or after this attempt
                    # is not seen, and the alarm below stands. With no close
                    # begun, the attempt is made as before, unlocked, and
                    # reads nothing.
                    close_zero = None
                    closing = getattr(self, '_app_closing', False)
                    for target in ([sg, self.sg] if self.sg is not sg
                                   else [sg]):
                        if target is None or zeroed:
                            continue
                        err = lock = None
                        if closing:
                            try:
                                held = _io_lock(target)
                                held.acquire()
                                lock = held
                            except Exception:
                                pass        # zero anyway, but read no record
                        try:
                            if lock is not None and target is sg:
                                close_zero = getattr(
                                    self, '_sldea_close_zeroed', None)
                            target.set_offset(sgch, 0.0)
                            target.set_output(sgch, False)
                            zeroed = True
                        except Exception as e:
                            err = e
                        finally:
                            # let go before the log, a Tk call: the close
                            # waits for this lock on the Tk thread
                            if lock is not None:
                                lock.release()
                        if err is not None:
                            self._sldea_log(
                                f"SG zeroing attempt failed: {err}")
                    # Only for the run's own handle and channel, and only
                    # when this run's zeroing failed. "Off" alone is enough
                    # only for a run that never marked its channel: the mark
                    # comes before output ON, so such a run never switched
                    # it on and never wrote a level. Every other failure
                    # keeps the alarm.
                    close_did = (close_zero[2]
                                 if (not zeroed and close_zero is not None
                                     and close_zero[0] is sg
                                     and close_zero[1] == sgch) else None)
                    never_on = getattr(self, '_sldea_sg_dc_ch', None) is None
                    if close_did is True:
                        self._sldea_log(
                            f"SG CH{sgch} is at 0 V and off: window close "
                            f"set it to 0 V and switched it off, then closed "
                            f"the SG session, so this run's own zeroing found "
                            f"the session already closed")
                    elif close_did is False and never_on:
                        self._sldea_log(
                            f"SG CH{sgch} is off: this run never switched it "
                            f"on, and window close switched it off and closed "
                            f"the SG session, so this run's own zeroing found "
                            f"the session already closed")
                    elif not zeroed:
                        self._sldea_log(
                            "⚡⚡ FAILED TO ZERO THE SG OUTPUT — the Trek may "
                            "still be energized. TURN OFF THE SG/TREK AT THE "
                            "FRONT PANEL NOW.")
                        self._sldea_set_status(
                            "⚡ NOT ZEROED — turn off SG/Trek manually!",
                            fg=uc.TEXT_ALERT)
                        # sldea_alarm: no held launch box may cover it (#429)
                        self.root.after(0, lambda: sldea_alarm(
                            self, messagebox.showerror,
                            "HV NOT ZEROED",
                            "The run ended but the signal generator could not "
                            "be zeroed (link error).\n\nThe Trek may still be "
                            "outputting high voltage.\n\n→ Turn the SG output "
                            "OFF on its front panel (or power it off) NOW, "
                            "then check the Trek."))
                if fh is not None:
                    try:
                        fh.close()
                    except Exception:
                        pass
                # Telemetry next: it is a record, not a safety device, so it
                # closes AFTER the SG is zeroed and data.csv is safe -- and
                # BEFORE the video, whose stop can take seconds: closing the
                # window gives this thread ~3 s, and a trip's held rows
                # (hold_flush) must reach the disk. #157 asks for the ACHIEVED
                # rate to be visible — a run the hardware could not keep up
                # with says so here instead of quietly leaving a sparse file.
                if tel is not None:
                    try:
                        self._sldea_log(tel.summary())
                        if tel.rate_shortfall():
                            self._sldea_log(
                                f"⚠ telemetry ran below its "
                                f"{tel.target_hz:g} Hz target — the "
                                f"scope/loop could not keep up; treat gaps "
                                f"in {sldea_profile.TELEMETRY_FILENAME} as "
                                f"unsampled, not as quiet current.")
                        if tel.failed:
                            self._sldea_log(
                                f"⚠ telemetry stopped early: {tel.last_error}")
                    except Exception:
                        pass
                    tel.close()
                # The #219 shadow's away reads, after the SG is zeroed: a
                # count line and one line per listed read, as ONE run.log
                # entry, so one file write and one Tk hand-off however many
                # there are (the rule caps the list). None at all on a run
                # that never left the bar. A record, so it never leaves
                # this block.
                if shadow_rule is not None:
                    try:
                        away = shadow_rule.away_lines()
                        if away:
                            self._sldea_log(
                                "SHADOW away reads (N-sigma, acts on "
                                "nothing): " + "\n  ".join(away))
                    except Exception:
                        pass
                # The #219 shadow's outcome, after the SG is zeroed: one
                # run.log line and one setup.txt line, whatever it saw. A
                # record like the telemetry, so it never leaves this block.
                if shadow is not None or shadow_end is not None:
                    try:
                        text = (shadow.outcome_text() if shadow is not None
                                else shadow_end)
                        self._sldea_log(f"SHADOW N-sigma (acts on "
                                        f"nothing): {text}")
                        with open(os.path.join(rundir, 'setup.txt'),
                                  'a') as sf:
                            sf.write(f"Watchdog shadow (end): {text}\n")
                    except Exception:
                        pass
                # Video after that, the same kind of record: stop() gives up
                # after its timeout, and moving the file into the run folder
                # (gigabytes, usually to the share) plus the optional
                # all-frames
                # detection run in a DETACHED program started from a thread,
                # so the tab is free the moment this block ends and closing the
                # app cannot cut them off.
                if rec is not None:
                    try:
                        rec.stop(timeout=10.0)
                        self._sldea_log(rec.summary())
                        # anything the recorder still says belongs to THIS run
                        rec.set_log(self._sldea_run_logger(rundir))
                        threading.Thread(
                            target=self._sldea_video_postrun,
                            args=(rec, vid_staging, rundir,
                                  bool(vid_detect and completed)),
                            daemon=True).start()
                    except Exception as e:
                        self._sldea_log(f"⚠ video shutdown failed ({e}) — the "
                                        f"recording is in {vid_staging}")
                # How the recording ENDED (#392). setup.txt said "recording
                # started" before the staircase, and a stream that stops
                # delivering, an unchecked size or an encoder failure ends
                # a video early. Written after stop(), so after the SG steps
                # above: nothing about the HV waits on it. A write that
                # fails goes to run.log and never out of this block.
                if rec is not None:
                    try:
                        end_line = ("Video outcome (end): "
                                    + rec.end_outcome() + "\n")
                        with open(os.path.join(rundir, 'setup.txt'),
                                  'a') as sf:
                            sf.write(end_line)
                    except Exception as e:
                        try:
                            self._sldea_log(f"⚠ video: setup.txt did not get "
                                            f"its end-of-run video line ({e})")
                        except Exception:
                            pass
                if cam_lock_saved is not None:
                    try:
                        webcam.set_locked(cam_lock_saved)
                    except Exception:
                        pass
            finally:
                self.root.after(0, self._sldea_finished)

    def _sldea_run_logger(self, rundir):
        """A log function for ONE run, used after that run has ended: it
        shows the line on the tab and appends it to that run's run.log.
        Never _sldea_log, which by then may be filing lines into the NEXT
        run's log. The tab first: a hung share must not hide the message
        from the operator as well."""
        runlog = os.path.join(rundir, 'run.log')

        def log(msg):
            line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}\n"

            def up():
                try:
                    self.sldea_log.config(state='normal')
                    self.sldea_log.insert(tk.END, line)
                    self.sldea_log.see(tk.END)
                    self.sldea_log.config(state='disabled')
                except Exception:
                    pass
            try:
                self.root.after(0, up)
            except Exception:
                pass
            try:
                with open(runlog, 'a', encoding='utf-8') as f:
                    f.write(line)
            except Exception:
                pass
        return log

    def _sldea_video_postrun(self, rec, staging, rundir, detect):
        """After a video run, on its own thread: wait for the ENCODER to
        finish (the files are closed), then hand the rest to a DETACHED
        `sldea_video.py --finalize` -- the all-frames detection on the local
        copy for a COMPLETED run when asked, then a throttled, .part-safe
        move into the run folder. Detached, so closing this app cannot cut
        a multi-gigabyte copy off half way; it logs into that run's
        run.log itself.

        Started by sldea_video.launch_finalize (#396): at below-normal
        priority on Windows, lowering itself on Linux, and reporting
        through a progress record that the job line under the run row
        follows (_sldea_job_watch)."""
        log = self._sldea_run_logger(rundir)
        if not rec.wait_finished(600.0):
            log(f"⚠ video: the encoder was still writing after 10 min — "
                f"left in {staging}. Once it has stopped growing, run "
                f"`python sldea_video.py --finalize \"{staging}\" "
                f"\"{rundir}\"`.")
            return
        if not rec.written:
            log("video: no frames were recorded")
            try:
                os.rmdir(staging)
            except OSError:
                pass
            return
        proc = None
        try:
            proc = sldea_video.launch_finalize(staging, rundir, detect)
            self._sldea_video_jobs.append(proc)
            log("video: moving the recording into the run folder"
                + (", after edge detection on every frame" if detect
                   else "")
                + " — in a separate program that survives closing this "
                  "app; its progress is in this run's run.log")
        except Exception as e:
            log(f"⚠ video: could not start the move ({e}) — the recording "
                f"is in {staging}; run `python sldea_video.py --finalize "
                f"\"{staging}\" \"{rundir}\"` by hand")
        # The job line follows it from here, a launch that failed included
        # (its record says so). Handed to the Tk thread, which owns the
        # label and the poll.
        try:
            self.root.after(0, lambda: self._sldea_job_watch(rundir, proc))
        except Exception:
            pass

    # The job line re-reads the followed run's progress record this often
    # while a job is busy: a stat of one local file, and a read of a few
    # hundred bytes only when the stat says it changed (16 us and 51 us,
    # measured 2026-10-06 on the Windows PC). The job writes it at most
    # once a second (sldea_video.PROGRESS_EVERY_S). While no job is busy
    # and the line only waits for a re-run after Save, it looks half as
    # often.
    SLDEA_JOB_POLL_MS = 1000
    SLDEA_JOB_IDLE_MS = 2000
    # How long the line goes on looking at a busy record that has stopped
    # changing (#396 review). A re-run after Save is a program nobody here
    # holds a handle on, and a step of it can write nothing for longer than
    # sldea_video.PROGRESS_STALE_S: its start-up and staleness check on a
    # stalled share, or the CSV and the figure after its last frame. The
    # line then says the job has gone quiet, but keeps looking at the idle
    # pace while the job's program is alive (sldea_video.pid_alive), so its
    # last word is still read when it comes; at most this long, because
    # Windows reuses process ids.
    SLDEA_JOB_GIVE_UP_S = 30 * 60
    # The job line's colors (ui_colors, #462): the muted gray while a job
    # works, then the OK blue or the alert brown. As text on the bench's
    # #d9d9d9 they come to 6.9:1, 5.0:1 and 4.8:1. The muted green this
    # line had before (#396 review) was 4.0:1 there, and beside the muted
    # wine it could not clear the color-blind floor with the gray. The
    # words carry the meaning, and the color only repeats it.
    SLDEA_JOB_COLORS = {'busy': MUTED, 'done': uc.TEXT_OK,
                        'warn': uc.TEXT_ALERT}

    def _sldea_job_watch(self, rundir, proc=None):
        """Follow the background video jobs of `rundir` on the job line
        (#396): the post-run job `proc` started by _sldea_video_postrun,
        then a re-run after Edge Review's Save. That one is a program the
        Edge Review window starts, announced in the same progress record,
        so it is reported here too, which matters because an --auto window
        closes after a clean Save (#363). Tk thread only. A newer run
        replaces the one followed."""
        old = getattr(self, '_sldea_job', None)
        if old is not None and old.get('after') is not None:
            try:
                self.root.after_cancel(old['after'])
            except Exception:
                pass
        self._sldea_job = {'rundir': rundir, 'proc': proc,
                           'path': sldea_video.progress_path(rundir),
                           'sig': None, 'rec': None, 'after': None}
        self._sldea_job_tick()

    def _sldea_job_resume(self):
        """Look at the followed run again, on a schedule, if the line had
        stopped: an Edge Review window just opened here may Save it."""
        job = getattr(self, '_sldea_job', None)
        if job is not None and job.get('after') is None:
            self._sldea_job_tick()

    def _sldea_job_tick(self):
        """One look at the followed run's progress record, and the next
        one scheduled while anything may still report on it: the post-run
        job still running, a record saying a job is busy (once it has gone
        quiet, sldea_video.PROGRESS_STALE_S, only while its program is
        alive and for at most SLDEA_JOB_GIVE_UP_S), or an Edge Review
        window opened from this tab, whose Save may start a re-run.
        Otherwise the poll stops, and the line keeps the last word. Tk
        thread only; never raises. The process check runs only on a quiet
        record, so a tick is still a stat and, when that changed, a read."""
        job = getattr(self, '_sldea_job', None)
        if job is None:
            return
        job['after'] = None
        try:
            # the job's exit first, its record second: a job that wrote its
            # last word and exited between the two would otherwise read as
            # one that died mid-copy
            proc = job['proc']
            code = proc.poll() if proc is not None else None
            try:
                st = os.stat(job['path'])
                sig = (st.st_ino, st.st_mtime_ns, st.st_size)
            except OSError:
                sig = None
            if sig is not None and sig != job['sig']:
                rec = sldea_video.read_progress(job['path'])
                if rec is not None:
                    job['sig'], job['rec'] = sig, rec
            rec, now = job['rec'], time.time()
            run = os.path.basename(os.path.abspath(job['rundir']))
            busy = (rec is not None and rec.get('phase')
                    not in sldea_video.PROGRESS_FINAL)
            quiet = (now - float(rec.get('t') or 0.0)) if busy else 0.0
            fresh = busy and quiet <= sldea_video.PROGRESS_STALE_S
            ended = None        # the job's program is gone without a word
            if (code is not None and busy
                    and rec.get('job') == 'finalize'):
                ended = code
            elif busy and not fresh and rec.get('pid') is not None \
                    and not sldea_video.pid_alive(rec.get('pid')):
                ended = True
            waiting = (busy and ended is None
                       and quiet <= self.SLDEA_JOB_GIVE_UP_S)
            if rec is None:
                text, level = (f"video of {run}: the post-run job gives no "
                               f"progress here; see run.log"), 'busy'
            else:
                text, level = sldea_video.progress_text(rec, now=now,
                                                        ended=ended)
            self._sldea_job_show(text, level)
            edge_open = any(p.poll() is None for p in
                            getattr(self, '_sldea_edge_procs', ()))
            running = proc is not None and code is None
            if running or waiting or edge_open:
                job['after'] = self.root.after(
                    self.SLDEA_JOB_POLL_MS if (running or fresh)
                    else self.SLDEA_JOB_IDLE_MS, self._sldea_job_tick)
        except Exception:
            pass                # a progress line is never worth a traceback

    def _sldea_job_show(self, text, level):
        """Put `text` on the job line, colored by `level` ('busy', 'done'
        or 'warn', SLDEA_JOB_COLORS). The words carry the meaning on their
        own: a warning starts with the warning sign and names run.log.
        Packed under the run row the first time."""
        lbl = getattr(self, 'sldea_job_line', None)
        if lbl is None:
            return
        colors = self.SLDEA_JOB_COLORS
        fg = colors.get(level, colors['warn'])
        try:
            if lbl.cget('text') != text or lbl.cget('fg') != fg:
                lbl.config(text=text, fg=fg)
            if not lbl.winfo_manager():
                cam = getattr(self, 'sldea_cam_line', None)
                where = ({'before': cam} if cam is not None
                         and cam.winfo_manager() == 'pack' else {})
                lbl.pack(fill='x', padx=14, pady=(0, 2), **where)
        except tk.TclError:
            pass

    def _sldea_cam_value(self, attr, default):
        try:
            return int(float(getattr(self, attr).get()))
        except Exception:
            return default

    def _sldea_cam_line_refresh(self):
        """Say on the SLDEA tab which exposure and gain a run started now
        would use, and whether the Webcam tab has locked something else
        (2026-10-02). Reads the two Webcam-tab entry boxes and the lock
        dict, makes no camera call, and never raises: it is a label."""
        try:
            # 6 and 60 are the fallbacks sldea_run itself uses when a box
            # is missing or unreadable (pinned in tests/
            # test_sldea_preflight.py so the two cannot drift apart).
            text, warn = sldea_profile.camera_line(
                self._sldea_cam_value('cam_exposure', 6),
                self._sldea_cam_value('cam_gain', 60),
                dict(webcam.LOCKED_CONTROLS),
                defaults=self._sldea_cam_defaults())
            self.sldea_cam_line.config(text=text,
                                       fg=uc.TEXT_ALERT if warn else MUTED)
        except Exception:
            pass

    def _sldea_cam_defaults(self):
        """Which of the run's two camera values have no readable box on
        the Webcam tab, so that the run falls back on a built-in number:
        a list out of 'exposure' and 'gain'. Reads Tk entries, so call
        it on the main thread only."""
        return [word for word, attr in (('exposure', 'cam_exposure'),
                                        ('gain', 'cam_gain'))
                if self._sldea_cam_value(attr, None) is None]

    def _sldea_capture(self, p, snap, index, spec, framedir, writer, fh,
                       vch, ich, dry, note='', tel=None, t0=None,
                       stream=False, stream_frame=(None, None)):
        import os
        frame = frame_t = None
        save_failed = False
        vst = ist = ''
        # Telemetry timestamp for this capture, measured at the scope read
        # below -- NOT the tick that scheduled it. The webcam grab above
        # takes hundreds of ms, so the two are not the same instant and a
        # dense trace joined on the tick time would be skewed by exactly
        # the capture duration.
        tel_t = snap['t']
        if stream:
            # a video run: the frame the loop already took off the
            # recorder's stream (a copy -- no camera round trip on this
            # thread), and the run time it was CAPTURED at, which goes into
            # the notes and the telemetry event so it can always be told
            # from the moment the row was written
            frame, frame_t = stream_frame
            if frame_t is not None:
                note = (note + '; ' if note else '') + \
                    f"video frame t={frame_t:.2f}s"
        elif spec is not None:
            for _attempt in range(2):                 # one retry
                try:
                    frame = webcam.oneshot_rgb(spec, count=3)
                except Exception as e:
                    self._sldea_log(f"capture error: {e}")
                    frame = None
                if frame is not None:
                    break
        mkv = mua = None
        if self.scope:
            try:
                if t0 is not None:
                    tel_t = time.monotonic() - t0
                # Both monitors are logged AS READ (2026-10-05). They measure
                # the Trek output, and 'Trek inverts' makes that output
                # positive by negating the control, so a correctly set box
                # reads positive with no correction. The 2026-08-04 rule
                # (D5) multiplied both by -1 when the box was ticked, which
                # turned a correct run's readings negative. Detection is
                # deviation/abs-based, so neither rule changes a verdict.
                #
                # Each reading is converted straight after its OWN read,
                # not after both: the two measure_raw calls are separate
                # lock acquisitions, so a half-dead link can answer V_Out
                # and then raise on I_Out — which used to discard the good
                # kV AND log v_status='ok' beside the blank cell it left,
                # the exact ambiguity the status column exists to remove
                # (#159, review 2026-08-05).
                mv, vst = self.scope.measure_raw('MEAN', vch)
                mkv = measured_kv(mv) if mv is not None else None
                mi, ist = self.scope.measure_raw('MEAN', ich)
                mua = measured_ua(mi) if mi is not None else None
                if vst == 'offscreen':
                    # numeric columns stay numeric: blank cell + a note,
                    # never text in the kV column
                    note = (note + '; ' if note else '') + \
                        'V_Out off-screen (clipped)'
                    if not getattr(self, '_sldea_voff_logged', True):
                        self._sldea_voff_logged = True
                        self._sldea_log(
                            "⚠ V_Out off-screen (9.9E37 sentinel) — "
                            "measured_kV logs blank from here; vertical "
                            "window too small (see setup.txt readback)")
            except Exception as e:
                self._sldea_log(f"scope read error: {e}")
                vst, ist = vst or 'error', ist or 'error'
        # Only record a filename if a frame was actually written -- otherwise
        # the CSV would name a file that does not exist.
        fname = ''
        if frame is not None:
            fname = p.frame_filename(snap['step'], snap['nominal_kv'],
                                     snap['tag'])
            # The moment the live view dates this still by. Read before the
            # save, where it was before #388, so a slow save (a stalled
            # share) cannot make the still look younger than it is.
            now, now_wall = time.monotonic(), time.time()
            try:
                import cv2
                if not cv2.imwrite(os.path.join(framedir, fname),
                                   cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)):
                    raise IOError("imwrite returned False")
            except Exception as e:
                self._sldea_log(f"frame save error: {e}")
                fname = ''
                save_failed = True
            if not stream and not save_failed:
                # The live view (#376) shows this still, once it is saved:
                # a still that could not be saved must never show as LAST
                # STILL, so the view keeps the last one that was (#388).
                # ONE reference swap of an immutable tuple. No copy, no
                # lock, no Tk, and nothing that depends on the view being
                # open; the view only reads the frame. The try keeps even
                # this from ever raising into the run. (A video run's view
                # reads the recorder's stream instead.)
                try:
                    self._sldea_live_still = sldea_liveview.LiveStill(
                        frame, snap['step'], snap['nominal_kv'],
                        snap['tag'], None if t0 is None else now - t0,
                        now, now_wall)
                except Exception:
                    pass
        writer.writerow({
            'snapshot': index, 'step': snap['step'], 'tag': snap['tag'],
            'nominal_kV': round(snap['nominal_kv'], 3),
            'control_V': round(control_v_for_kv(snap['nominal_kv']), 3),
            'measured_kV': '' if mkv is None else round(mkv, 4),
            'measured_uA': '' if mua is None else round(mua, 2),
            't_planned_s': round(snap['t'], 2),
            'timestamp': datetime.now().isoformat(timespec='milliseconds'),
            'frame_file': fname,
            'active_area_px': '', 'active_area_mm2': '', 'active_diam_mm': '',
            'notes': note,
        })
        fh.flush()
        # Mark the snapshot in the telemetry stream too, off the readings
        # just taken (no extra scope traffic). The frame filename is the
        # join key back to data.csv, so a dense current trace can be lined
        # up against the frames without matching on timestamps.
        if tel is not None:
            tel.event(tel_t,
                      datetime.now().isoformat(timespec='milliseconds'),
                      snap['nominal_kv'],
                      f"snap s{int(snap['step']):02d} {snap['tag']}"
                      + (f" {fname}" if fname else "")
                      + (f" frame_t={frame_t:.3f}" if frame_t is not None
                         else ""),
                      ua=mua, i_status=ist, kv=mkv, v_status=vst)
        # Each value formats independently ('?' for None): an off-screen
        # I_Out beside a fine V_Out is expected-by-design since the window
        # checks, and the old mkv-only guard TypeError'd on it, killing
        # the LIVE run's snapshot loop (review 2026-08-04).
        meas = sldea_profile.fmt_meas(mkv, mua)
        tail = (f"→ {fname}" if fname
                else "→ NO FRAME (it could not be saved — see above)"
                if save_failed
                else "→ NO FRAME (no stream frame after its scheduled "
                     "moment)" if stream
                else f"→ NO FRAME (the camera is not answering: a "
                     f"v4l2-ctl call on it timed out, so it is held off "
                     f"for up to {webcam.UNRESPONSIVE_HOLD_S:g} s)"
                if spec is not None and webcam.camera_unresponsive(
                    spec.get('device'))
                else "→ NO FRAME (camera busy? close the Webcam preview)")
        self._sldea_log(
            f"snap s{snap['step']:02d} {snap['nominal_kv']:.2f} kV "
            f"[{snap['tag']}]{meas}  {tail}"
            # the capture time in run.log too: Edge Review's Save rewrites
            # the notes column of every row it reviews
            + (f"  (frame t={frame_t:.2f}s)" if frame_t is not None else ""))
        # The frame as grabbed (None when the camera gave none): the
        # runner's baseline picture check reads it. The live view holds a
        # reference to this very array (the hand-over above makes no
        # copy), so nothing may modify it in place: draw or convert on a
        # copy. The live-view tests pin it byte for byte (#388).
        return frame

    def create_logging_tab(self):
        """Create the Continuous Logging tab (slug `logging`; it was "Data
        Logging" until #30)."""
        _tab = ScrollableTab(self.notebook)
        self.notebook.add(_tab, text="Continuous Logging")
        log_frame = _tab.body

        # Configuration on the left, the live table (#30) beside it in the
        # space the configuration never used, so the tab is no taller than
        # it was and the manual's capture window still holds all of it.
        top_row = ttk.Frame(log_frame)
        top_row.pack(fill='x', padx=10, pady=10)

        # Logging configuration
        config_frame = ttk.LabelFrame(top_row, text="Logging Configuration", padding=10)
        config_frame.pack(side=tk.LEFT, fill='y')

        # Log file selection
        ttk.Label(config_frame, text="Log Directory:").grid(row=0, column=0, sticky='w', pady=5)
        self.log_dir = tk.StringVar(value="./logs")
        ttk.Entry(config_frame, textvariable=self.log_dir, width=40).grid(row=0, column=1, padx=10, pady=5)
        # Browse + New folder... (#394), not locked while logging runs:
        # Start hands the worker its folder, so a change here does not move
        # the running log. The box is also the LCR sweep's default CSV
        # folder (_default_sweep_path).
        btns, self.log_browse_btn, self.log_newdir_btn = folder_buttons(
            config_frame, self.select_log_dir, self._log_new_folder,
            "Log Directory", "the CSV files of the next Start")
        btns.grid(row=0, column=2, padx=5)

        # Sample cadence (#30): ONE box plus a unit choice. The number is
        # read in the selected unit and stored in seconds
        # (continuous_log.parse_cadence); switching the unit converts the
        # box so the cadence itself never changes under the user. The hint
        # beside it echoes the same cadence in the other unit.
        ttk.Label(config_frame, text="Sample cadence:").grid(row=1, column=0, sticky='w', pady=5)
        cadence_row = ttk.Frame(config_frame)
        # pady 3, not 5: the radio buttons stand a few px taller than the
        # old Entry, and this keeps the row (and so everything under it,
        # including the manual's callout boxes) where it was
        cadence_row.grid(row=1, column=1, columnspan=2, sticky='w', padx=10, pady=3)
        self.log_interval = ttk.Entry(cadence_row, width=12)
        add_tooltip(self.log_interval,
                    "How often to sample, in the unit picked beside the "
                    "box: seconds between samples, or samples per second "
                    "(Hz). Every ticked source is read once per sample; "
                    "each gets its own timestamped CSV.")
        self.log_interval.pack(side=tk.LEFT)
        self.log_interval.insert(0, "1.0")
        self.log_cadence_unit = tk.StringVar(value=continuous_log.UNIT_S)
        self._log_cadence_unit_was = continuous_log.UNIT_S
        for unit, text in ((continuous_log.UNIT_S, "s"),
                           (continuous_log.UNIT_HZ, "Hz")):
            ttk.Radiobutton(cadence_row, text=text, value=unit,
                            variable=self.log_cadence_unit,
                            command=self._log_cadence_unit_changed
                            ).pack(side=tk.LEFT, padx=(6, 0))
        # fixed width so the row does not reflow on every keystroke
        self.log_cadence_echo = ttk.Label(cadence_row, width=26)
        self.log_cadence_echo.pack(side=tk.LEFT, padx=(10, 0))
        self.log_interval.bind('<KeyRelease>',
                               lambda _e: self._log_cadence_echo_update())
        self._log_cadence_echo_update()

        # Instrument selection
        ttk.Label(config_frame, text="Log Instruments:").grid(row=2, column=0, sticky='nw', pady=5)
        instr_frame = ttk.Frame(config_frame)
        instr_frame.grid(row=2, column=1, sticky='w', padx=10)
        
        self.log_lcr = tk.BooleanVar(value=True)
        ttk.Checkbutton(instr_frame, text="LCR Meter", variable=self.log_lcr).pack(anchor='w')
        
        # Scope channel selection
        scope_frame = ttk.LabelFrame(instr_frame, text="Oscilloscope Channels", padding=5)
        scope_frame.pack(anchor='w', pady=5)
        
        self.log_scope_channels = {}
        for ch in range(1, 5):
            var = tk.BooleanVar(value=(ch == 1))
            ttk.Checkbutton(scope_frame, text=f"CH{ch}", variable=var).pack(anchor='w')
            self.log_scope_channels[ch] = var

        # Sig-gen stimulus channels (issue #46): record what was DRIVING
        # the DUT alongside the measured response.
        sg_frame = ttk.LabelFrame(instr_frame, text="Sig Gen (stimulus)",
                                  padding=5)
        sg_frame.pack(anchor='w', pady=5)
        self.log_sg_channels = {}
        for ch in (1, 2):
            var = tk.BooleanVar(value=False)
            ttk.Checkbutton(sg_frame, text=f"CH{ch}",
                            variable=var).pack(anchor='w')
            self.log_sg_channels[ch] = var

        # DC supply channels: applied V, measured A, calculated power over time.
        psu_frame = ttk.LabelFrame(instr_frame, text="DC Supply (BK 9174B)",
                                   padding=5)
        psu_frame.pack(anchor='w', pady=5)
        self.log_psu_channels = {}
        for ch in (1, 2):
            var = tk.BooleanVar(value=False)
            ttk.Checkbutton(psu_frame, text=f"CH{ch}",
                            variable=var).pack(anchor='w')
            self.log_psu_channels[ch] = var

        # DMM: the function currently selected on the DMM tab.
        self.log_dmm = tk.BooleanVar(value=False)
        ttk.Checkbutton(instr_frame, text="DMM (BK 5493C — selected function)",
                        variable=self.log_dmm).pack(anchor='w', pady=5)

        # Control buttons
        button_frame = ttk.Frame(config_frame)
        button_frame.grid(row=3, column=0, columnspan=3, pady=20)
        
        self.log_start_btn = ttk.Button(button_frame, text="Start Logging", 
                                         command=self.start_logging)
        self.log_start_btn.pack(side=tk.LEFT, padx=5)
        
        self.log_stop_btn = ttk.Button(button_frame, text="Stop Logging", 
                                        command=self.stop_logging, state='disabled')
        self.log_stop_btn.pack(side=tk.LEFT, padx=5)

        # Live values (#30): the latest value, min and max of every logged
        # number since this run's Start. Fed by the logging worker through
        # a continuous_log.LiveStats and redrawn by a main-thread poll
        # (_log_live_poll); the worker never touches this widget. Display
        # only -- the CSVs hold every sample.
        live_frame = ttk.LabelFrame(top_row, text="Live Values (since Start)",
                                    padding=10)
        live_frame.pack(side=tk.LEFT, fill='both', expand=True, padx=(10, 0))
        cols = ('source', 'quantity', 'current', 'min', 'max')
        self.log_live_tree = ttk.Treeview(live_frame, columns=cols,
                                          show='headings', height=8,
                                          selectmode='none')
        for col, head, width, anchor in (
                ('source', 'Source', 95, 'w'),
                ('quantity', 'Quantity', 105, 'w'),
                ('current', 'Current', 100, 'e'),
                ('min', 'Min', 100, 'e'),
                ('max', 'Max', 100, 'e')):
            self.log_live_tree.heading(col, text=head, anchor=anchor)
            self.log_live_tree.column(col, width=width, minwidth=width,
                                      anchor=anchor, stretch=True)
        live_scroll = ttk.Scrollbar(live_frame, orient='vertical',
                                    command=self.log_live_tree.yview)
        self.log_live_tree.configure(yscrollcommand=live_scroll.set)
        self.log_live_tree.grid(row=0, column=0, sticky='nsew')
        live_scroll.grid(row=0, column=1, sticky='ns')
        # the table takes the configuration's full height and the width
        # beside it
        live_frame.rowconfigure(0, weight=1)
        live_frame.columnconfigure(0, weight=1)
        add_tooltip(self.log_live_tree,
                    "Latest value, and the min and max since Start, of "
                    "every number being logged. -- means the latest read "
                    "had no value (no signal, overload, LCR status error "
                    "or a failed read); such reads never count toward min "
                    "or max.")
        self.log_live_summary = ttk.Label(
            live_frame, text="No run yet: press Start Logging.")
        self.log_live_summary.grid(row=1, column=0, columnspan=2,
                                   sticky='w', pady=(5, 0))
        self._log_live_items = {}      # LiveStats row key -> Treeview iid
        self._log_stats = None         # the LiveStats on show

        # Log display
        display_frame = ttk.LabelFrame(log_frame, text="Log Status", padding=10)
        display_frame.pack(fill='both', expand=True, padx=10, pady=10)
        
        self.log_text = tk.Text(display_frame, height=12, state='disabled')
        self.log_text.pack(fill='both', expand=True)
        
        scrollbar = ttk.Scrollbar(display_frame, command=self.log_text.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.config(yscrollcommand=scrollbar.set)
        
        # Tips button at bottom
        tips_frame = ttk.Frame(log_frame)
        tips_frame.pack(side=tk.BOTTOM, fill='x', padx=10, pady=5)
        ttk.Button(tips_frame, text="📖 Show Usage Tips", 
                   command=self.show_logging_tips).pack(side=tk.RIGHT)
    
    # LCR methods
    def reconnect_lcr(self):
        self._reconnect('lcr', BK894, self.lcr_status,
                        sync=self.update_lcr_config)

    def update_lcr_config(self):
        """Read current config from instrument"""
        if not self.lcr:
            return
        def work():
            data = {'config': self.lcr.get_config()}
            # Bias / aperture / correction (issue #44) are best-effort so an
            # older firmware can't break the basic config sync.
            try:
                data['bias'] = self.lcr.get_bias()
                data['aperture'] = self.lcr.get_aperture()
                data['corr'] = self.lcr.get_correction_states()
            except Exception:
                pass
            return data

        def done(data, error):
            if error:
                self.status_bar.config(text=f"Error reading config: {error}")
                return
            config = data['config']
            if config.get('mode'):
                self.lcr_mode.set(config['mode'].upper())
                self.lcr_applied_mode = config['mode'].upper()
            if config.get('frequency') is not None:
                self._set_entry(self.lcr_freq, int(config['frequency']))
            if config.get('voltage') is not None:
                self._set_entry(self.lcr_volt, config['voltage'])
            if 'bias' in data:
                self._set_entry(self.lcr_bias_volt, data['bias']['volts'])
                self.lcr_bias_on.set(data['bias']['on'])
                speed, avg = data['aperture']
                if speed in BK894.APERTURE_SPEEDS:
                    self.lcr_speed.set(speed)
                self._set_entry(self.lcr_avg, avg)
                self.lcr_corr_label.config(
                    text=self._lcr_corr_text(data['corr']))

        self._run_bg(work, done, busy='lcr-io', quiet=True)

    @staticmethod
    def _lcr_corr_text(corr):
        return (f"Correction: open {'ON' if corr['open'] else 'off'}, "
                f"short {'ON' if corr['short'] else 'off'}")

    def lcr_run_correction(self, kind):
        """Open/short fixture correction: sweeps every test frequency, takes
        tens of seconds -- runs off the UI thread (issues #44/#40)."""
        if not self.lcr:
            messagebox.showerror("Error", "LCR meter not connected")
            return
        if getattr(self, '_sweep_holds_lcr', False):
            # Its own busy key would not stop it interleaving with the
            # sweep's samples (#495).
            messagebox.showerror(
                "LCR busy",
                "A sweep is using the meter. Stop it, and let it finish its "
                "sample, before running a correction.")
            return
        prep = {
            'open': "Remove the DUT so the fixture is OPEN "
                    "(nothing connected).",
            'short': "SHORT the fixture terminals together "
                     "(shorting bar or thick wire).",
        }[kind]
        if not messagebox.askokcancel(
                f"{kind.capitalize()} correction",
                f"{prep}\n\nThe meter sweeps every test frequency -- this "
                "takes tens of seconds and the meter is busy meanwhile. "
                "Start now?"):
            return
        self.lcr_stop_continuous()
        self.status_bar.config(text=f"Running {kind} correction sweep...")

        def work():
            self.lcr.run_correction(kind)
            return self.lcr.get_correction_states()

        def done(corr, error):
            if error:
                messagebox.showerror("Correction failed", str(error))
                self.status_bar.config(text=f"{kind} correction failed")
                return
            self.lcr_corr_label.config(text=self._lcr_corr_text(corr))
            self.status_bar.config(
                text=f"{kind.capitalize()} correction swept and applied")

        self._run_bg(work, done, busy='lcr-corr')
    
    def apply_lcr_config(self):
        if not self.lcr:
            messagebox.showerror("Error", "LCR meter not connected")
            return
        
        # Widget reads + validation on the main thread; VISA in a worker
        try:
            mode = self.lcr_mode.get()
            freq = float(self.lcr_freq.get())
            volt = float(self.lcr_volt.get())
            bias_v = float(self.lcr_bias_volt.get())
            avg = int(self.lcr_avg.get())
        except (TypeError, ValueError) as e:
            messagebox.showerror("Configuration Error", str(e))
            return
        speed = self.lcr_speed.get() or 'MED'
        bias_on = self.lcr_bias_on.get()
        autorange = self.lcr_autorange.get()

        def work():
            self.lcr.set_mode(mode)
            self.lcr.set_frequency(freq)
            self.lcr.set_voltage(volt)
            self.lcr.set_aperture(speed, avg)
            self.lcr.set_range_auto(autorange)
            self.lcr.set_bias_voltage(bias_v)
            self.lcr.set_bias_enabled(bias_on)
            time.sleep(0.3)

        def done(_result, error):
            if error:
                messagebox.showerror("Configuration Error", str(error))
                return
            self.lcr_applied_mode = mode.upper()
            bias_note = f", bias {bias_v:g} V ON" if bias_on else ""
            self.status_bar.config(
                text=f"LCR configured: {mode}, {freq} Hz, {volt} V"
                     f"{bias_note}")

        self._run_bg(work, done, busy='lcr-io')
    
    def lcr_single_measurement(self, from_continuous=False):
        if not self.lcr:
            if not from_continuous:
                messagebox.showerror("Error", "LCR meter not connected")
            return

        def done(result, error):
            if error:
                # In continuous mode this used to re-raise every 200 ms and
                # stack a modal dialog per tick (issue #38): stop polling
                # FIRST so exactly one dialog appears.
                was_continuous = self.lcr_continuous
                self.lcr_stop_continuous()
                if was_continuous:
                    self.status_bar.config(
                        text=f"Continuous LCR read stopped: {error}")
                messagebox.showerror("Measurement Error", str(error))
                return
            primary, secondary, status = result
            # Label by the mode the instrument is actually in, not whatever
            # the dropdown was flipped to since the last Apply (issue #38).
            mode = self.lcr_applied_mode or self.lcr_mode.get()
            p_str, s_str = lcr_format.format_measurement(mode, primary,
                                                         secondary)
            self.lcr_primary_label.config(text=f"Primary: {p_str}")
            self.lcr_secondary_label.config(text=f"Secondary: {s_str}")
            self.lcr_status_label.config(
                text=f"Status: {'OK' if status == 0 else 'Error'}")

        # Continuous ticks skip silently while a previous read (or an LCR
        # apply/config read) is still in flight -- natural rate limiting.
        self._run_bg(lambda: self.lcr.measure(), done, busy='lcr-io',
                     quiet=from_continuous)

    def lcr_start_continuous(self):
        self.lcr_continuous = True
        self.lcr_continuous_measurement()

    def lcr_stop_continuous(self):
        self.lcr_continuous = False

    def lcr_continuous_measurement(self):
        if self.lcr_continuous and self.lcr:
            self.lcr_single_measurement(from_continuous=True)
            self.root.after(200, self.lcr_continuous_measurement)
    
    # Scope methods
    def _scope_live_roles(self):
        """{channel: role} for the scope channels a LIVE SLDEA run reads --
        {vch: 'V_Out', ich: 'I_Out'} -- or {} when no LIVE run is on."""
        chs = getattr(self, '_sldea_scope_chs', None)
        if not chs:
            return {}
        vch, ich = chs
        if vch == ich:                    # one channel set for both
            return {vch: 'V_Out and I_Out'}
        return {vch: 'V_Out', ich: 'I_Out'}

    @staticmethod
    def _and_list(words):
        """'a', 'a and b', 'a, b and c'."""
        words = list(words)
        if len(words) < 2:
            return ''.join(words)
        return f"{', '.join(words[:-1])} and {words[-1]}"

    def _scope_live_note(self, head):
        """The loud note for a scope write a LIVE run holds back."""
        held = self._and_list(f"CH{c} ({r})"
                              for c, r in self._scope_live_roles().items())
        messagebox.showwarning(
            "Scope in use — LIVE HV run",
            f"{head}\n\n"
            f"The run reads {held}. Its breakdown watchdog, telemetry and "
            f"data.csv depend on those channels and on the timebase, trigger "
            f"and acquisition that every channel shares, so all of that stays "
            f"locked until the run ends. The other channels, Run and the "
            f"measurement reads stay available, and Reconnect asks first. "
            f"Abort the run on the SLDEA tab first if you must change them.")

    def _scope_live_locked(self, channel=None, what='This control'):
        """True (+ loud note) when a LIVE SLDEA run holds this scope setting.

        With `channel`: that channel's own settings (Enable, Apply CHx),
        which the run holds on its V_Out and I_Out channels only. Without:
        a setting every channel shares (Stop, Single, AutoSet), which the
        run always holds; `what` names it in the note. The decision of
        2026-09-24 in SLDEA_HANDOFF.md: lock what the run's reads depend
        on, leave the rest usable, loud note on every attempt."""
        roles = self._scope_live_roles()
        if not roles or (channel is not None and channel not in roles):
            return False
        if channel is not None:
            what = f"CH{channel} ({roles[channel]})"
        self._scope_live_note(f"{what} is locked while a LIVE SLDEA run is "
                              f"on.")
        return True

    def reconnect_scope(self):
        # NOT refused during a LIVE run, unlike the SG's: _reconnect asks
        # first, default No (decision 2026-09-24, revised the same day from
        # "allowed"). Reopening the scope sends *IDN? and the waveform-
        # transfer format, nothing else: the driver's VISA device clear
        # fails over USB on PyVISA-py 0.8.1 and is swallowed. That is no
        # vertical, timebase, trigger or acquisition setting, and it is how
        # monitoring comes back after a link drop: the run re-reads
        # self.scope on every sample, and its watchdog ignores unreadable
        # ones without resetting its streak.
        self._reconnect('scope', TekMSO24, self.scope_status)
    
    def toggle_channel(self, channel, enable_var):
        """Enable/disable a channel"""
        if not self.scope:
            return
        on = enable_var.get()
        # A LIVE run's monitor channel stays on: the click never reaches the
        # scope, so its tick goes back too.
        if self._scope_live_locked(channel):
            enable_var.set(not on)
            return
        self._bg_simple(
            lambda: self.scope.set_channel_enable(channel, on),
            f"CH{channel} {'enabled' if on else 'disabled'}",
            busy='scope-io')

    def apply_channel_config(self, channel):
        """Apply configuration for a specific channel"""
        if not self.scope:
            messagebox.showerror("Error", "Oscilloscope not connected")
            return
        if self._scope_live_locked(channel):   # a LIVE run's V_Out / I_Out
            return
        widgets = self.channel_widgets[channel]
        try:
            vscale = float(widgets['vscale'].get())
            position = float(widgets['position'].get())
        except (TypeError, ValueError) as e:
            messagebox.showerror("Configuration Error", str(e))
            return
        coupling = widgets['coupling'].get()
        enable = widgets['enable'].get()

        def work():
            self.scope.set_channel_enable(channel, enable)
            self.scope.set_vertical(channel, scale=vscale, position=position,
                                    coupling=coupling)

        self._bg_simple(
            work,
            f"CH{channel} configured: {vscale}V/div, {coupling} coupling",
            busy='scope-io', err_title="Configuration Error")

    # Signal generator methods
    def _sg_build_channel_panel(self, parent, ch):
        """Build one channel's form (left), preview canvas (right), and the
        Apply / Output buttons. Field rows show/hide per waveform + mode."""
        container = ttk.Frame(parent)
        container.pack(fill='x', padx=10, pady=5)

        form = ttk.Frame(container)
        form.grid(row=0, column=0, sticky='nw')

        widgets = {'rows': {}, 'applied': {}}

        # Waveform selector (always visible), with its applied readout
        wrow = ttk.Frame(form)
        wrow.pack(fill='x', pady=2)
        ttk.Label(wrow, text="Waveform:", width=16).pack(side=tk.LEFT)
        waveform = ttk.Combobox(wrow, width=10, state='readonly')
        waveform['values'] = [w for w in BK4055B.WAVEFORMS
                              if SG_ARB_ENABLED or w != 'ARB']
        waveform.set('SINE')
        waveform.pack(side=tk.LEFT, padx=4)
        waveform.bind('<<ComboboxSelected>>',
                      lambda e, c=ch: self._sg_waveform_changed(c))
        add_tooltip(waveform, "Waveform type; the fields below adapt to "
                              "it. ARB = custom waveform (design in the "
                              "Waveform Editor, deliver via flash-drive "
                              ".bin).")
        applied_wave = tk.Label(wrow, text='--', fg=MUTED, width=14, anchor='w')
        applied_wave.pack(side=tk.LEFT, padx=4)
        widgets['waveform'] = waveform
        widgets['applied']['waveform'] = applied_wave

        # Parameter rows; visibility managed by _sg_update_visibility
        widgets['arb_name_var'] = tk.StringVar(value='')
        widgets['arb_samples'] = None   # staged samples for the preview

        for key in SG_FIELD_ORDER:
            row = ttk.Frame(form)
            ttk.Label(row, text=SG_FIELD_LABELS[key], width=16).pack(side=tk.LEFT)
            if key == 'arb':
                # Button opens the waveform editor; label shows chosen arb.
                # The disabled branch survives so SG_ARB_ENABLED can gate
                # the feature off again if the bench needs it.
                if SG_ARB_ENABLED:
                    w = ttk.Button(row, text="Waveform Editor...",
                                   command=lambda c=ch: self.sg_open_arb_dialog(c))
                else:
                    w = ttk.Button(row, text="Waveform Editor (disabled)",
                                   state='disabled')
                name_lbl = tk.Label(row, textvariable=widgets['arb_name_var'],
                                    width=12, anchor='w')
                w.pack(side=tk.LEFT, padx=4)
                name_lbl.pack(side=tk.LEFT)
            elif key == 'load':
                # Editable: pick High-Z / common values or type any ohms
                w = ttk.Combobox(row, width=9)
                w['values'] = [SG_LOAD_HIGHZ, '50', '75', '600', '10000']
                w.set(SG_LOAD_HIGHZ)
                w.pack(side=tk.LEFT, padx=4)
            elif key == 'polarity':
                w = ttk.Combobox(row, width=9, state='readonly')
                w['values'] = ['NOR', 'INVT']
                w.set('NOR')
                w.pack(side=tk.LEFT, padx=4)
            else:
                w = ttk.Entry(row, width=11)
                w.insert(0, SG_FIELD_DEFAULTS[key])
                w.bind('<KeyRelease>', lambda e, c=ch: self._sg_redraw_preview(c))
                w.pack(side=tk.LEFT, padx=4)
            applied = tk.Label(row, text='--', fg=MUTED, width=14, anchor='w')
            applied.pack(side=tk.LEFT, padx=4)
            if key == 'offset':
                # Offset = Vpp/2 (#498): packed before the readout, and
                # shown or hidden with the waveform by _sg_update_visibility
                half = add_tooltip(
                    ttk.Button(row, text="Set to Vpp/2",
                               command=lambda c=ch: self.sg_offset_half_vpp(c)),
                    "Set DC Offset to half the Amplitude, so the waveform "
                    "runs from 0 V to Vpp and never goes below 0 V. Fills "
                    "the field only: Apply sends it.")
                half.pack(side=tk.LEFT, padx=4, before=applied)
                widgets['offset_half'] = half
            if key in SG_FIELD_TOOLTIPS:
                add_tooltip(w, SG_FIELD_TOOLTIPS[key])
            widgets[key] = w
            widgets['rows'][key] = row
            widgets['applied'][key] = applied

        # Waveform preview
        right = ttk.Frame(container)
        right.grid(row=0, column=1, sticky='ne', padx=(25, 0))
        ttk.Label(right, text="Preview (~3 periods)").pack(anchor='w')
        canvas = tk.Canvas(right, width=330, height=170, bg='white',
                           highlightthickness=1, highlightbackground='#999')
        canvas.pack()
        widgets['canvas'] = canvas

        # Apply pushes configuration only; Output gates the physical output
        btns = ttk.Frame(parent)
        btns.pack(fill='x', padx=10, pady=8)
        ttk.Button(btns, text=f"Apply CH{ch} Settings",
                   command=lambda c=ch: self.apply_sg_channel(c)).pack(side=tk.LEFT, padx=5)
        ttk.Button(btns, text="Read Instrument",
                   command=lambda c=ch: self.sg_read_instrument(c)).pack(side=tk.LEFT, padx=5)
        output_var = tk.BooleanVar(value=False)
        out_btn = tk.Button(btns, text="Output: OFF", width=12,
                            command=lambda c=ch: self.sg_toggle_output(c))
        out_btn.pack(side=tk.LEFT, padx=15)
        widgets['output'] = output_var
        widgets['out_btn'] = out_btn
        widgets['out_btn_bg'] = out_btn.cget('bg')

        # Burst & sync (issue #45): N-cycle shots are the HV-safe way to
        # drive the Trek amp -- bounded energy per trigger. All short
        # commands, USB-safe; pushed by Apply like everything else.
        burst = ttk.Frame(parent)
        burst.pack(fill='x', padx=10, pady=(0, 6))
        widgets['burst_on'] = tk.BooleanVar(value=False)
        add_tooltip(ttk.Checkbutton(burst, text="Burst",
                                    variable=widgets['burst_on']),
                    "Emit exactly N cycles per trigger, then idle -- "
                    "bounded energy per shot, the HV-safe way to drive "
                    "the Trek amplifier. Pushed on Apply.").pack(
            side=tk.LEFT)
        ttk.Label(burst, text="Cycles:").pack(side=tk.LEFT, padx=(8, 2))
        w = ttk.Entry(burst, width=6)
        w.insert(0, '1')
        w.pack(side=tk.LEFT)
        add_tooltip(w, "Cycles emitted per burst trigger (N >= 1).")
        widgets['burst_ncyc'] = w
        ttk.Label(burst, text="Trigger:").pack(side=tk.LEFT, padx=(8, 2))
        cb = ttk.Combobox(burst, width=5, state='readonly',
                          values=['MAN', 'INT', 'EXT'])
        cb.set('MAN')
        cb.pack(side=tk.LEFT)
        add_tooltip(cb, "Burst trigger source: MAN = the Fire button (or "
                        "front panel), INT = auto-repeat every Interval "
                        "seconds, EXT = edge on the rear Aux In.")
        widgets['burst_trsr'] = cb
        ttk.Label(burst, text="Interval (s):").pack(side=tk.LEFT, padx=(8, 2))
        w = ttk.Entry(burst, width=7)
        w.insert(0, '1.0')
        w.pack(side=tk.LEFT)
        add_tooltip(w, "Burst repeat interval in seconds (INT trigger "
                       "only).")
        widgets['burst_prd'] = w
        add_tooltip(ttk.Button(burst, text="Fire", width=5,
                               command=lambda c=ch: self.sg_fire_burst(c)),
                    "Send one manual burst trigger now (needs Burst ON, "
                    "trigger MAN, output ON).").pack(side=tk.LEFT, padx=8)
        widgets['sync_on'] = tk.BooleanVar(value=False)
        add_tooltip(ttk.Checkbutton(burst, text="Sync out",
                                    variable=widgets['sync_on']),
                    "Hardware trigger edge on the rear Sync BNC every "
                    "waveform period -- feed it to the scope's Aux In "
                    "for rock-solid triggering on slow arbs.").pack(
            side=tk.LEFT, padx=(12, 0))
        applied_burst = tk.Label(burst, text='--', fg=MUTED, anchor='w')
        applied_burst.pack(side=tk.LEFT, padx=8)
        widgets['applied']['burst'] = applied_burst

        self.sg_channel_widgets[ch] = widgets
        self._sg_update_visibility(ch)
        self._sg_redraw_preview(ch)

    def _sg_waveform_changed(self, ch):
        self._sg_update_visibility(ch)
        self._sg_redraw_preview(ch)

    def _sg_advanced_toggled(self):
        for ch in (1, 2):
            self._sg_update_visibility(ch)

    def _sg_update_visibility(self, ch):
        """Show only the fields relevant to the selected waveform and mode."""
        widgets = self.sg_channel_widgets[ch]
        wave = widgets['waveform'].get()
        advanced = self.sg_advanced.get()
        for key in SG_FIELD_ORDER:
            widgets['rows'][key].pack_forget()
        for key in SG_FIELD_ORDER:
            waves = SG_FIELD_WAVEFORMS[key]
            if waves is not None and wave not in waves:
                continue
            if key in SG_ADVANCED_FIELDS and not advanced:
                continue
            widgets['rows'][key].pack(fill='x', pady=2)
        # Set to Vpp/2 needs an amplitude: shown wherever Amplitude is, so
        # not for DC (its offset row shows alone)
        half = widgets.get('offset_half')
        if half is not None:
            if wave in SG_FIELD_WAVEFORMS['amp']:
                half.pack(side=tk.LEFT, padx=4,
                          before=widgets['applied']['offset'])
            else:
                half.pack_forget()

    def sg_offset_half_vpp(self, ch):
        """Set to Vpp/2 (#498): fill DC Offset with half the Amplitude, so
        the waveform runs from 0 V to Vpp. It edits the field only and
        sends nothing; Apply sends it like a typed value, so the LIVE-run
        lock and the Apply-then-Output rule are untouched."""
        widgets = self.sg_channel_widgets[ch]
        text = widgets['amp'].get()
        try:
            offset = unipolar_offset(text)
        except (TypeError, ValueError):
            messagebox.showerror(
                "Set to Vpp/2",
                f"CH{ch} Amplitude must be a number of volts, 0 or more, to "
                f"halve. It reads {str(text).strip() or '(blank)'!r}.")
            return
        self._set_entry(widgets['offset'], f'{offset:.12g}')
        self._sg_redraw_preview(ch)
        self.status_bar.config(
            text=f"CH{ch} DC Offset set to {offset:.12g} V: the waveform "
                 f"runs 0 V to {2 * offset:.12g} V. Press Apply CH{ch} "
                 f"Settings to send it.")

    def _sg_get_float(self, ch, key, default):
        """Float value of a channel entry, or default if unparsable."""
        try:
            return float(self.sg_channel_widgets[ch][key].get())
        except (TypeError, ValueError):
            return default

    def _sg_redraw_preview(self, ch):
        """Redraw the waveform preview canvas from the current inputs."""
        widgets = self.sg_channel_widgets[ch]
        canvas = widgets['canvas']
        wave = widgets['waveform'].get()
        freq = self._sg_get_float(ch, 'freq', 1000.0)
        amp = self._sg_get_float(ch, 'amp', 1.0)
        offset = self._sg_get_float(ch, 'offset', 0.0)
        duty = self._sg_get_float(ch, 'duty', 50.0)
        sym = self._sg_get_float(ch, 'sym', 50.0)
        phase = self._sg_get_float(ch, 'phase', 0.0)
        rise = self._sg_get_float(ch, 'rise', 0.0)
        fall = self._sg_get_float(ch, 'fall', 0.0)

        rise_frac = rise * freq if freq > 0 else 0.0
        fall_frac = fall * freq if freq > 0 else 0.0
        unit = unit_waveform(wave, n_periods=3, points_per_period=120,
                             duty_pct=duty, sym_pct=sym,
                             rise_frac=rise_frac, fall_frac=fall_frac,
                             phase_deg=phase,
                             samples=widgets.get('arb_samples'))
        volts = scale_waveform(unit, amp if wave != 'DC' else 0.0, offset)

        canvas.delete('all')
        w = int(canvas['width'])
        h = int(canvas['height'])
        pad = 8
        vmax = max(max(abs(v) for v in volts), 1e-9) * 1.15

        def ty(v):
            return h / 2.0 - (v / vmax) * (h / 2.0 - pad)

        canvas.create_line(0, ty(0), w, ty(0), fill='#bbb', dash=(3, 3))
        pts = []
        n = len(volts)
        for i, v in enumerate(volts):
            x = pad + i * (w - 2 * pad) / (n - 1)
            pts.extend((x, ty(v)))
        canvas.create_line(*pts, fill='#1565c0', width=2)

        if wave == 'DC':
            caption = f"DC  {offset:+g} V"
        elif wave == 'NOISE':
            caption = "NOISE (preview approximation)"
        else:
            caption = f"{wave}  {freq:g} Hz  {amp:g} Vpp  {offset:+g} V"
        canvas.create_text(6, h - 6, anchor='sw', text=caption,
                           fill=MUTED, font=('Arial', 8))

    @staticmethod
    def _set_entry(entry, value):
        """Replace the contents of an Entry, skipping None values."""
        if value is None:
            return
        entry.delete(0, tk.END)
        entry.insert(0, str(value))

    def _sg_load_to_wire(self, ch):
        """UI load value -> SCPI token ('HZ' or ohms). Raises on bad input."""
        ui = self.sg_channel_widgets[ch]['load'].get().strip()
        if ui.upper() in (SG_LOAD_HIGHZ.upper(), 'HZ', 'HIZ', 'HIGHZ'):
            return 'HZ'
        try:
            ohms = float(ui)
        except ValueError:
            raise ValueError(f"Load must be {SG_LOAD_HIGHZ} or a resistance "
                             f"in ohms, got {ui!r}")
        if ohms <= 0:
            raise ValueError("Load resistance must be positive")
        return f'{ohms:g}'

    def reconnect_sg(self):
        # LAN-first (arb upload is LAN-only), USB fallback -- same as startup.
        self._reconnect('sg', self._connect_sg, self.sg_status,
                        sync=self.update_sg_config)

    # The SG read paths are split into a VISA half (fetch -- worker thread)
    # and a widget half (populate/show -- main thread) so nothing blocks
    # the UI (issue #40).

    def _sg_fetch_channel(self, ch, bswv=None, outp=None):
        """VISA half: everything about one channel, from a worker thread."""
        data = {'bswv': bswv or self.sg.get_basic_wave_dict(ch),
                'outp': outp or self.sg.get_output_dict(ch),
                'burst': None, 'sync': None, 'arb': None}
        try:   # burst/sync best-effort on older firmware (issue #45)
            data['burst'] = self.sg.get_burst_dict(ch)
            data['sync'] = self.sg.get_sync(ch)
        except Exception:
            pass
        if data['bswv'].get('WVTP') == 'ARB':
            try:
                data['arb'] = self.sg.get_arb_dict(ch)['name']
            except Exception:
                pass
        return data

    def _sg_show_applied(self, ch, data):
        """Widget half of the applied readouts -- main thread only."""
        bswv, outp = data['bswv'], data['outp']
        widgets = self.sg_channel_widgets[ch]
        applied = widgets['applied']
        applied['waveform'].config(text=str(bswv.get('WVTP', '--')))
        for key, bk in SG_BSWV_KEYS.items():
            applied[key].config(text=str(bswv[bk]) if bk in bswv else '--')
        applied['arb'].config(text=data['arb'] or '--')
        applied['load'].config(text=SG_LOAD_HIGHZ if outp['load'] == 'HZ'
                               else outp['load'])
        applied['polarity'].config(text=outp['polarity'])
        widgets['output'].set(outp['state'])
        self._sg_set_output_button(ch, outp['state'])
        b = data['burst']
        if b is None:
            applied['burst'].config(text='--')
        else:
            if b.get('STATE', 'OFF').upper() == 'ON':
                ncyc = b.get('TIME')
                desc = (f"Burst ON: {ncyc:g} cyc" if isinstance(ncyc, float)
                        else "Burst ON")
                desc += f", {b.get('TRSR', '?')}"
            else:
                desc = "Burst off"
            if data['sync']:
                desc += " | Sync ON"
            applied['burst'].config(text=desc)

    def _sg_populate_inputs(self, ch, data):
        """Write fetched state into the INPUT widgets, then the readouts."""
        bswv, outp = data['bswv'], data['outp']
        widgets = self.sg_channel_widgets[ch]
        if bswv.get('WVTP') in BK4055B.WAVEFORMS:
            widgets['waveform'].set(bswv['WVTP'])
        for key, bk in SG_BSWV_KEYS.items():
            if bk in bswv:
                self._set_entry(widgets[key], bswv[bk])
        widgets['load'].set(SG_LOAD_HIGHZ if outp['load'] == 'HZ'
                            else outp['load'])
        if outp['polarity'] in widgets['polarity']['values']:
            widgets['polarity'].set(outp['polarity'])
        b = data['burst']
        if b is not None:
            widgets['burst_on'].set(b.get('STATE', 'OFF').upper() == 'ON')
            if isinstance(b.get('TIME'), float):
                self._set_entry(widgets['burst_ncyc'], int(b['TIME']))
            if b.get('TRSR') in ('MAN', 'INT', 'EXT'):
                widgets['burst_trsr'].set(b['TRSR'])
            if isinstance(b.get('PRD'), float):
                self._set_entry(widgets['burst_prd'], b['PRD'])
            widgets['sync_on'].set(bool(data['sync']))
        self._sg_update_visibility(ch)
        self._sg_redraw_preview(ch)
        self._sg_show_applied(ch, data)

    def update_sg_config(self):
        """Read both channels from the generator in the background."""
        if not self.sg:
            return

        def work():
            return {ch: self._sg_fetch_channel(ch) for ch in (1, 2)}

        def done(data, error):
            if error:
                self.status_bar.config(
                    text=f"Error reading SG config: {error}")
                return
            for ch, d in data.items():
                try:
                    self._sg_populate_inputs(ch, d)
                except Exception as e:
                    self.status_bar.config(
                        text=f"Error reading CH{ch} config: {e}")

        self._run_bg(work, done, busy='sg-io', quiet=True)

    def sg_read_instrument(self, ch):
        """Read Instrument button: sync the GUI to the box's actual state
        (use after changing settings on the front panel)."""
        if not self.sg:
            messagebox.showerror("Error", "Signal generator not connected")
            return

        def done(data, error):
            if error:
                messagebox.showerror("Read Error", str(error))
                return
            self._sg_populate_inputs(ch, data)
            self.status_bar.config(text=f"CH{ch} read from instrument")

        self._run_bg(lambda: self._sg_fetch_channel(ch), done, busy='sg-io')

    def _sg_refresh_applied(self, ch, bswv=None, outp=None):
        """Synchronous fetch+show; kept for callers already off the main
        thread's hot path (arb editor's LAN upload)."""
        if not self.sg:
            return
        self._sg_show_applied(ch, self._sg_fetch_channel(ch, bswv, outp))

    def _sg_set_output_button(self, ch, on):
        widgets = self.sg_channel_widgets[ch]
        if on:
            widgets['out_btn'].config(text="Output: ON", bg=uc.FILL_LIVE,
                                      fg=uc.TEXT_ON_FILL,
                                      activebackground=uc.FILL_LIVE_ACTIVE,
                                      activeforeground=uc.TEXT_ON_FILL)
        else:
            widgets['out_btn'].config(text="Output: OFF",
                                      bg=widgets['out_btn_bg'], fg='black',
                                      activebackground=widgets['out_btn_bg'],
                                      activeforeground='black')

    def apply_sg_channel(self, channel, _then=None):
        """Push the channel CONFIGURATION (waveform parameters + load/polarity)
        to the instrument. Does NOT touch the output on/off state.

        Widget reads + validation happen here on the main thread; the VISA
        pushes and the read-back run in a worker (issue #40). `_then` is an
        optional main-thread callback fired when this apply finishes (used
        by preset loads to chain CH2 behind CH1 under the shared busy key).
        """
        if self._sg_live_locked(channel):
            if _then:
                _then()          # keep preset chains moving past the lock
            return
        if self._sg_sweep_locked(channel):
            if _then:
                _then()
            return
        if not self.sg:
            messagebox.showerror("Error", "Signal generator not connected")
            if _then:
                _then()
            return
        widgets = self.sg_channel_widgets[channel]
        wave = widgets['waveform'].get()
        try:
            params = {'WVTP': wave}
            for key, bk in SG_BSWV_KEYS.items():
                waves = SG_FIELD_WAVEFORMS[key]
                if waves is not None and wave not in waves:
                    continue
                value = float(widgets[key].get())
                if key in ('duty', 'sym') and not (0.0 <= value <= 100.0):
                    raise ValueError(f"{SG_FIELD_LABELS[key][:-1]} must be "
                                     f"between 0 and 100, got {value:g}")
                params[bk] = value
            burst_period = float(widgets['burst_prd'].get() or 0)
            burst_ncyc = int(float(widgets['burst_ncyc'].get() or 1))
        except Exception as e:
            messagebox.showerror("Configuration Error", str(e))
            if _then:
                _then()
            return
        arb = (widgets['arb_name_var'].get().strip()
               if wave == 'ARB' and SG_ARB_ENABLED else '')
        load = self._sg_load_to_wire(channel)
        polarity = widgets['polarity'].get()
        burst_on = widgets['burst_on'].get()
        burst_trsr = widgets['burst_trsr'].get() or 'MAN'
        sync_on = widgets['sync_on'].get()

        def work():
            self.sg.set_basic_wave(channel, **params)
            if arb:
                # Select by name; the waveform must already be in the
                # instrument (recalled from a flash-drive .bin on the
                # front USB port, or uploaded over LAN)
                self.sg.select_arb(channel, arb)
            self.sg.set_load_polarity(channel, load=load, polarity=polarity)
            # Burst + sync (issue #45)
            self.sg.set_burst(channel, burst_on, ncycles=burst_ncyc,
                              trigger=burst_trsr,
                              period_s=burst_period if burst_period > 0
                              else None)
            self.sg.set_sync(channel, sync_on)
            # Read-back is best-effort: the configuration above already
            # landed, so a slow query must not be reported as a config error.
            time.sleep(0.2)
            try:
                return self._sg_fetch_channel(channel)
            except Exception:
                return None

        def done(data, error):
            try:
                if error:
                    messagebox.showerror("Configuration Error", str(error))
                    return
                if data is not None:
                    self._sg_show_applied(channel, data)
                    self.status_bar.config(
                        text=f"CH{channel} configured: {wave} (output "
                             f"{'ON' if widgets['output'].get() else 'OFF'}"
                             " - use the Output button to switch)")
                else:
                    self.status_bar.config(
                        text=f"CH{channel} configured, but read-back failed"
                             " - use Read Instrument to refresh")
            finally:
                if _then:
                    _then()

        if not self._run_bg(work, done, busy='sg-io') and _then:
            _then()

    def sg_fire_burst(self, channel):
        """Fire one manual burst (needs Burst ON, trigger MAN, output ON)."""
        # A trigger is a write to the channel like Apply or Output, and a
        # LIVE run owns its channel (2026-09-24: Fire used to skip the lock).
        if self._sg_live_locked(channel):
            return
        if self._sg_sweep_locked(channel):
            return
        if not self.sg:
            messagebox.showerror("Error", "Signal generator not connected")
            return
        self._bg_simple(lambda: self.sg.burst_trigger(channel),
                        f"CH{channel}: burst fired", busy='sg-io',
                        err_title="Burst")

    def sg_toggle_output(self, channel):
        """Flip the channel output on/off (separate from Apply)."""
        if not self.sg:
            messagebox.showerror("Error", "Signal generator not connected")
            return
        if self._sg_live_locked(channel):
            return
        # The sweep's channel: this click means Stop, and the sweep's
        # worker switches the output OFF (#65)
        if self._sg_sweep_locked(channel, stop=True):
            return
        widgets = self.sg_channel_widgets[channel]
        new_state = not widgets['output'].get()
        if new_state:
            # Turning an output ON can energize the Trek HV amplifier on
            # this bench (1 V = 1 kV) — the PSU already confirms; the SG
            # must too (audit 2026-07-25). Enter defaults to No.
            wave = widgets['waveform'].get() if 'waveform' in widgets else '?'
            try:
                off = float(widgets['offset'].get())
            except (KeyError, TypeError, ValueError):
                off = None
            detail = f"Turn CH{channel} output ON? ({wave}" + \
                (f", offset {off:g} V" if off is not None else "") + ")"
            if not messagebox.askyesno(
                    "Enable SG output",
                    detail + "\n\nIf this channel feeds the Trek, "
                    "1 V = 1 kV at the DEA.", default='no'):
                return

        def done(_result, error):
            if error:
                messagebox.showerror("Error", str(error))
                return
            widgets['output'].set(new_state)
            self._sg_set_output_button(channel, new_state)
            self.status_bar.config(
                text=f"CH{channel} output {'ON' if new_state else 'OFF'}")

        self._run_bg(lambda: self.sg.set_output(channel, new_state), done,
                     busy='sg-io')

    # ---- Signal Gen stepped sweep (#65) ------------------------------------
    # Steps one channel through a frequency axis x an amplitude axis, like
    # the LCR sweep, and writes one CSV row per point with what the box read
    # back. Through the Trek 1 V = 1 kV, so: one confirmation before the
    # start, the channel switched OFF before point 1 is set and ON only
    # after it, OFF again at the end, on Stop and on any error, and every
    # other writer of that channel refused until the sweep's last event is
    # drained (_sg_sweep_locked). The worker never touches Tk.

    def _create_sg_sweep_section(self, parent):
        """The Stepped sweep box on the Signal Gen tab."""
        frame = ttk.LabelFrame(parent,
                               text="Stepped sweep (frequency × amplitude)",
                               padding=10)
        frame.pack(fill='x', padx=10, pady=10)
        frame.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)

        self._build_sweep_axis(
            frame, axis='sgfreq', title="Frequency axis", unit='Hz',
            default_start='1', default_stop='100', default_points='5',
            default_scale='log', default_list='1, 10, 100', column=0)
        self._build_sweep_axis(
            frame, axis='sgamp', title="Amplitude axis", unit='Vpp',
            default_start='0.5', default_stop='2.5', default_points='5',
            default_scale='linear', default_list='0.5, 1.0, 1.5', column=1)

        opts = ttk.Frame(frame)
        opts.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(10, 4))
        ttk.Label(opts, text="Channel:").grid(row=0, column=0, sticky='w')
        self.sgsw_ch = ttk.Combobox(opts, width=4, state='readonly',
                                    values=['1', '2'])
        self.sgsw_ch.set('1')
        self.sgsw_ch.grid(row=0, column=1, padx=(4, 16))
        ttk.Label(opts, text="Waveform:").grid(row=0, column=2, sticky='w')
        self.sgsw_wave = ttk.Combobox(opts, width=8, state='readonly',
                                      values=list(SG_SWEEP_WAVES))
        self.sgsw_wave.set(SG_SWEEP_WAVES[0])
        self.sgsw_wave.grid(row=0, column=3, padx=(4, 16))
        self.sgsw_wave.bind('<<ComboboxSelected>>',
                            lambda e: self._sg_sweep_field_state())
        ttk.Label(opts, text="Duty (%):").grid(row=0, column=4, sticky='w')
        self.sgsw_duty = ttk.Entry(opts, width=6)
        self.sgsw_duty.insert(0, '50')
        self.sgsw_duty.grid(row=0, column=5, padx=(4, 16))
        add_tooltip(self.sgsw_duty, "SQUARE only: high time as a percentage "
                                    "of the period (0-100).")
        ttk.Label(opts, text="Order:").grid(row=0, column=6, sticky='w')
        self.sgsw_order = ttk.Combobox(opts, width=22, state='readonly',
                                       values=list(sweep_plan.SG_ORDERS))
        self.sgsw_order.set(sweep_plan.SG_ORDER_AMP_OUTER)
        self.sgsw_order.grid(row=0, column=7, padx=(4, 16))
        add_tooltip(self.sgsw_order, "Vpp outer holds each amplitude across "
                                     "every frequency. With the amplitudes "
                                     "in rising order (the default range), "
                                     "the levels only rise and the highest "
                                     "comes last.")
        ttk.Label(opts, text="Dwell (s):").grid(row=0, column=8, sticky='w')
        self.sgsw_dwell = ttk.Entry(opts, width=7)
        self.sgsw_dwell.insert(0, '2')
        self.sgsw_dwell.grid(row=0, column=9, padx=(4, 0))
        add_tooltip(self.sgsw_dwell, "Seconds each point is held, counted "
                                     "from its writes.")

        self.sgsw_unipolar = tk.BooleanVar(value=True)
        self.sgsw_unipolar_cb = add_tooltip(
            ttk.Checkbutton(opts, text="0 V to Vpp (offset = Vpp/2)",
                            variable=self.sgsw_unipolar,
                            command=self._sg_sweep_field_state),
            "Every point's offset is half its amplitude, so the waveform "
            "runs from 0 V to Vpp and never goes below 0 V. Untick to use "
            "the fixed Offset instead.")
        self.sgsw_unipolar_cb.grid(row=1, column=0, columnspan=4, sticky='w',
                                   pady=(6, 0))
        ttk.Label(opts, text="Offset (V):").grid(row=1, column=4, sticky='w',
                                                 pady=(6, 0))
        self.sgsw_offset = ttk.Entry(opts, width=6)
        self.sgsw_offset.insert(0, '0')
        self.sgsw_offset.grid(row=1, column=5, padx=(4, 16), pady=(6, 0))
        add_tooltip(self.sgsw_offset, "Fixed DC offset for every point, used "
                                      "only when 0 V to Vpp is unticked.")

        out = ttk.Frame(frame)
        out.grid(row=2, column=0, columnspan=2, sticky='ew', pady=4)
        out.columnconfigure(1, weight=1)
        ttk.Label(out, text="Output CSV:").grid(row=0, column=0, sticky='w')
        self.sgsw_output = tk.StringVar()
        self.sgsw_output_entry = ttk.Entry(out, textvariable=self.sgsw_output)
        self.sgsw_output_entry.grid(row=0, column=1, sticky='ew', padx=4)
        self.sgsw_browse_btn = ttk.Button(out, text="Browse...",
                                          command=self._browse_sg_sweep_output)
        self.sgsw_browse_btn.grid(row=0, column=2)
        ttk.Label(out, text="(blank → <log dir>/sg_sweep_<timestamp>.csv)",
                  foreground=MUTED).grid(row=1, column=1, sticky='w', padx=4)

        ctrl = ttk.Frame(frame)
        ctrl.grid(row=3, column=0, columnspan=2, sticky='ew', pady=(8, 0))
        ctrl.columnconfigure(2, weight=1)
        self.sgsw_start_btn = add_tooltip(
            ttk.Button(ctrl, text="Start Sweep", command=self.sg_start_sweep),
            "Asks first (Enter = No). Switches the channel OFF, sets point "
            "1 and reads it back, switches it ON only if it matches, steps "
            "through every point, then switches it OFF.")
        self.sgsw_start_btn.grid(row=0, column=0, padx=(0, 6))
        self.sgsw_stop_btn = add_tooltip(
            ttk.Button(ctrl, text="Stop Sweep", command=self.sg_stop_sweep,
                       state='disabled'),
            "Stops after the write or read in progress (a read can take a "
            "few seconds) and switches the channel OFF.")
        self.sgsw_stop_btn.grid(row=0, column=1, padx=(0, 12))
        self.sgsw_progress = ttk.Progressbar(ctrl, mode='determinate')
        self.sgsw_progress.grid(row=0, column=2, sticky='ew')
        self.sgsw_status = ttk.Label(frame, text="Idle.", foreground=MUTED)
        self.sgsw_status.grid(row=4, column=0, columnspan=2, sticky='w',
                              pady=(4, 0))

        self._update_sweep_mode_state('sgfreq')
        self._update_sweep_mode_state('sgamp')
        self._sg_sweep_field_state()

    def _sg_sweep_field_state(self):
        """Duty only for SQUARE, the fixed Offset only with 0 V to Vpp
        unticked; everything locked while a sweep owns a channel."""
        idle = getattr(self, '_sg_sweep_ch', None) is None
        self.sgsw_duty.configure(
            state='normal' if idle and self.sgsw_wave.get() == 'SQUARE'
            else 'disabled')
        self.sgsw_offset.configure(
            state='normal' if idle and not self.sgsw_unipolar.get()
            else 'disabled')

    def _sg_sweep_ui_state(self, running):
        """Lock the sweep's inputs while it runs, and give them back."""
        for axis in ('sgfreq', 'sgamp'):
            for w in getattr(self, f'sw_{axis}_range_widgets'):
                w.configure(state='disabled')
            getattr(self, f'sw_{axis}_list_widget').configure(
                state='disabled')
            # a Range/List click would re-enable that axis' entries mid-run
            for w in getattr(self, f'sw_{axis}_radios'):
                w.configure(state='disabled' if running else 'normal')
        for w in (self.sgsw_ch, self.sgsw_wave, self.sgsw_order):
            w.configure(state='disabled' if running else 'readonly')
        for w in (self.sgsw_dwell, self.sgsw_output_entry,
                  self.sgsw_browse_btn, self.sgsw_unipolar_cb):
            w.configure(state='disabled' if running else 'normal')
        self.sgsw_start_btn.configure(
            state='disabled' if running else 'normal')
        self.sgsw_stop_btn.configure(state='normal' if running else 'disabled')
        if not running:
            self._update_sweep_mode_state('sgfreq')
            self._update_sweep_mode_state('sgamp')
        self._sg_sweep_field_state()

    def _browse_sg_sweep_output(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile=f"sg_sweep_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                        f".csv")
        if path:
            self.sgsw_output.set(path)

    def _default_sg_sweep_path(self):
        log_dir = self.log_dir.get() if hasattr(self, 'log_dir') else './logs'
        return new_csv_path(log_dir, 'sg_sweep')

    def _sg_sweep_read_plan(self):
        """Read and check the sweep's fields -> a plan dict. Raises
        ValueError with a message for the operator."""
        ch = int(self.sgsw_ch.get())
        if ch not in (1, 2):
            raise ValueError(f"Channel must be 1 or 2, got {ch}")
        wave = self.sgsw_wave.get()
        if wave not in SG_SWEEP_WAVES:
            raise ValueError(f"Waveform must be one of {SG_SWEEP_WAVES}")
        duty = None
        if wave == 'SQUARE':
            duty = float(self.sgsw_duty.get())
            if not 0.0 <= duty <= 100.0:
                raise ValueError(f"Duty must be between 0 and 100 %, got "
                                 f"{duty:g}")
        # A huge Points field would build its list here, on the Tk thread
        for axis, name in (('sgfreq', 'Frequency'), ('sgamp', 'Amplitude')):
            if getattr(self, f'sw_{axis}_mode').get() != 'list':
                try:
                    n_axis = int(getattr(self, f'sw_{axis}_points_entry').get())
                except ValueError:
                    continue                # plan_axis says what is wrong
                if n_axis > SG_SWEEP_MAX_POINTS:
                    raise ValueError(f"{name} points must be at most "
                                     f"{SG_SWEEP_MAX_POINTS}")
        freqs = self._parse_sweep_axis('sgfreq', 0.0, math.inf, 'Frequency')
        amps = self._parse_sweep_axis('sgamp', 0.0, math.inf, 'Amplitude')
        if not all(math.isfinite(f) and f > 0 for f in freqs):
            raise ValueError("Every frequency must be above 0 Hz")
        if not all(math.isfinite(a) and a > 0 for a in amps):
            raise ValueError("Every amplitude must be above 0 Vpp")
        unipolar = bool(self.sgsw_unipolar.get())
        offset_v = 0.0
        if not unipolar:
            offset_v = float(self.sgsw_offset.get())
            if not math.isfinite(offset_v):
                raise ValueError("Offset must be a number of volts")
        dwell = float(self.sgsw_dwell.get())
        if not (math.isfinite(dwell) and dwell >= 0):
            raise ValueError("Dwell must be 0 s or more")
        order = self.sgsw_order.get()
        if len(freqs) * len(amps) > SG_SWEEP_MAX_POINTS:
            raise ValueError(f"{len(freqs)} × {len(amps)} points is more than "
                             f"the {SG_SWEEP_MAX_POINTS} a sweep may have")
        points = sweep_plan.sg_points(freqs, amps, order, unipolar, offset_v)
        # High-Z and NOR only (adversarial review, 2026-10-27). The volts
        # below are checked against the 4055B's High-Z limit; at another
        # load a box that clamps one setting of a pair can move the trough
        # below 0 V, and whether INVT also inverts the offset is unknown
        # (BENCH_TEST §T). The SLDEA run forces HZ / NOR the same way.
        load = self._sg_load_to_wire(ch)
        if load != 'HZ':
            raise ValueError(
                f"The sweep runs only with CH{ch}'s Load at {SG_LOAD_HIGHZ} "
                f"(Advanced mode, Channel {ch} tab). Its volts are checked "
                f"against the 4055B's High-Z limit; at other loads the box "
                f"can clamp one setting and move the waveform below 0 V.")
        polarity = self.sg_channel_widgets[ch]['polarity'].get()
        if polarity != 'NOR':
            raise ValueError(
                f"The sweep runs only with CH{ch}'s Polarity at NOR "
                f"(Advanced mode, Channel {ch} tab). Whether INVT also "
                f"inverts the offset is not bench-checked yet, so the volts "
                f"the sweep would state could be wrong.")
        lo, hi = sweep_plan.sg_extremes(points)
        if lo < -SG_MAX_V_HIGHZ or hi > SG_MAX_V_HIGHZ:
            raise ValueError(
                f"The sweep reaches {lo:g} V to {hi:g} V, beyond the "
                f"4055B's ±{SG_MAX_V_HIGHZ:g} V into High-Z. Lower the "
                f"amplitude or the offset.")
        return {'ch': ch, 'wave': wave, 'duty': duty, 'points': points,
                'unipolar': unipolar, 'offset_v': offset_v, 'dwell': dwell,
                'load': load, 'polarity': polarity, 'lo': lo, 'hi': hi}

    def _sg_sweep_start_refused(self, ch):
        """True (+ a note saying why) when a sweep on SG CH`ch` must not
        start now. Asked before the confirmation and again after it."""
        if not self.sg:
            messagebox.showerror("SG sweep", "Signal generator not connected")
            return True
        owner = getattr(self, '_sg_sweep_ch', None)
        if owner is not None:
            messagebox.showinfo(
                "SG sweep",
                f"The sweep on SG CH{owner} is still "
                + ("running" if self.sg_sweeping else
                   "stopping: it finishes its write and switches the "
                   "output OFF first")
                + ". One sweep at a time.")
            return True
        if self._sg_live_locked(ch):
            return True
        # The other order of the run gate's DRY refusal (owner 2026-10-27):
        # a DRY run is set to this channel, until _sldea_finished
        if getattr(self, '_sldea_dry_ch', None) == ch:
            messagebox.showwarning(
                "SG sweep",
                f"A DRY run on the SLDEA tab is set to drive the Trek with SG "
                f"CH{ch}. A sweep started now would energize that channel, "
                f"so the run would not be dry. ■ Abort the run on the SLDEA "
                f"tab (or let it finish), or sweep the other channel.")
            return True
        if (self._cam_worker_alive() and self._cam_seq_kind == 'sweep'
                and self._cam_seq_ch == ch):
            messagebox.showwarning(
                "SG sweep",
                f"The Webcam tab's stepped capture is writing SG CH{ch}. "
                f"Stop it first (Webcam tab → Stop sweep), or sweep the "
                f"other channel.")
            return True
        if 'sg-io' in self._bg_busy:
            messagebox.showinfo(
                "SG sweep",
                "A Signal Gen tab command (Apply, Output, Fire or Read "
                "Instrument) is still being sent. It finishes by itself, "
                "usually within seconds; press Start Sweep again then.")
            return True
        return False

    def sg_start_sweep(self):
        """Start Sweep: check, ask about a typed CSV that exists, ask once
        (default No), claim the channel, and hand the points to the
        worker."""
        if getattr(self, '_sg_sweep_ch', None) is not None:
            return
        try:
            plan = self._sg_sweep_read_plan()
        except ValueError as e:
            messagebox.showerror("Invalid sweep parameters", str(e))
            return
        ch = plan['ch']
        if self._sg_sweep_start_refused(ch):
            return
        # A typed file that exists is asked about before the HV question; a
        # blank field gets a new file at each Start, made just before the
        # claim and never written back into the field
        typed = self.sgsw_output.get().strip()
        if typed and not csv_overwrite_ok(typed):
            return
        n = len(plan['points'])
        est = n * (plan['dwell'] + 0.5)   # ~0.5 s of writes + read-back each
        est_txt = (f"{est / 60.0:.1f} min" if est >= 120 else f"{est:.0f} s")
        wave = plan['wave'] + (f" ({plan['duty']:g} % duty)"
                               if plan['duty'] is not None else "")
        level = ("0 V to Vpp at every point" if plan['unipolar']
                 else f"offset {plan['offset_v']:g} V at every point")
        load_ui = SG_LOAD_HIGHZ if plan['load'] == 'HZ' else \
            f"{plan['load']} Ω"
        if not messagebox.askyesno(
                "Start SG sweep",
                f"Sweep SG CH{ch}: {wave}, {n} points, {plan['dwell']:g} s "
                f"each, about {est_txt}.\n"
                f"Lowest {plan['lo']:g} V, highest {plan['hi']:g} V "
                f"({level}).\n"
                f"Load {load_ui}, polarity {plan['polarity']}.\n\n"
                f"If this channel feeds the Trek, 1 V = 1 kV at the DEA (the "
                f"SLDEA bench's Trek inverts: there it is 0 to minus kV).\n\n"
                f"The sweep switches CH{ch} OFF, sets point 1, reads it "
                f"back, switches CH{ch} ON only if it matches, and switches "
                f"it OFF at the end, on Stop Sweep or on any error.\n\n"
                f"Start the sweep?", default='no'):
            return
        # The dialog yielded to Tk: whatever it refused for may have started
        if self._sg_sweep_start_refused(ch):
            return
        try:
            out_path = typed or self._default_sg_sweep_path()
        except OSError as e:
            messagebox.showerror("SG sweep", f"Could not make the log "
                                             f"folder for the CSV: {e}")
            return

        self._sg_sweep_ch = ch
        self.sg_sweeping = True
        tok = self._sg_sweep_gen = object()
        try:
            while not self.sg_sweep_queue.empty():
                try:
                    self.sg_sweep_queue.get_nowait()
                except queue.Empty:
                    break
            self._sg_sweep_ui_state(running=True)
            self.sgsw_progress.configure(maximum=n, value=0)
            self.sgsw_status.config(
                text=f"Starting: SG CH{ch}, {n} points → {out_path}",
                foreground='black')
            self.status_bar.config(text=f"SG CH{ch} sweep running...")
            self.sg_sweep_thread = threading.Thread(
                target=self._sg_sweep_worker,
                args=(ch, plan['wave'], plan['duty'], plan['points'],
                      plan['dwell'], plan['load'], plan['polarity'],
                      out_path, tok),
                daemon=True)
            self.sg_sweep_thread.start()
        except Exception as e:
            # No worker, so no final event would ever release the channel
            # (and with it Reconnect, Restart and the SLDEA run gate)
            self._sg_sweep_ch = None
            self.sg_sweeping = False
            self._sg_sweep_ui_state(running=False)
            messagebox.showerror("SG sweep", f"The sweep could not start: "
                                             f"{e}")
            return
        self.root.after(50, self._drain_sg_sweep_queue)

    def sg_stop_sweep(self):
        """Stop Sweep: the worker finishes the write it is on, then
        switches the channel OFF."""
        if self.sg_sweeping:
            self.sg_sweeping = False
            self._sg_sweep_gen = object()   # retire the worker
            self.sgsw_status.config(
                text=f"Stop requested: switching SG CH{self._sg_sweep_ch} "
                     f"OFF...", foreground=uc.TEXT_ALERT)

    def _sg_sweep_worker(self, ch, wave, duty, points, dwell, load, polarity,
                         out_path, tok):
        """Background thread: step SG CH`ch` through `points`, a list of
        (frequency, amplitude, offset), one CSV row per point. Queue only,
        never Tk.

        The set-up and each point's writes are made holding the SG's I/O
        lock, with `alive` checked again under it (the #471/#492 pattern):
        window close sets _app_closing before its outputs-off writes, which
        take the same lock, so a close either finds the lock free and the
        worker then writes nothing, or queues its OFF behind these writes.
        Nothing under the lock hands work to the Tk thread.

        A LIVE SLDEA run on this channel is refused at its start while the
        sweep owns the channel, so `live()` should never turn true here. If
        it does, the run owns the channel: no write at all from then on,
        the output-off included.
        """
        sg = self.sg
        q = self.sg_sweep_queue

        def alive():
            return (self.sg_sweeping and self._sg_sweep_gen is tok
                    and not getattr(self, '_app_closing', False))

        def live():
            return getattr(self, '_sldea_live_ch', None) == ch

        touched = False
        done = mismatches = 0
        approved = sweep_plan.sg_extremes(points)   # what the question named
        prev = None          # the last point written in full: the box holds it
        mixed = False        # a point's writes began and did not all land
        error = None
        try:
            # The CSV first: a bad path costs no SG write
            with open(out_path, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(SG_SWEEP_CSV_HEADER)
                f.flush()
                for n, point in enumerate(points, 1):
                    if not alive() or live():
                        break
                    freq, amp, offset = point
                    with _io_lock(sg):
                        if not alive() or live():
                            break
                        touched = mixed = True
                        if prev is None:
                            # A reply left behind by an earlier query would
                            # be read as this sweep's first read-back
                            sg._drain()
                            # OFF first, then everything the output depends
                            # on, then point 1. ON waits for its read-back.
                            sg.set_output(ch, False)
                            sg.set_load_polarity(ch, load=load,
                                                 polarity=polarity)
                            sg.set_burst(ch, False)
                            shape = {'WVTP': wave}
                            if wave == 'SQUARE':
                                shape['DUTY'] = duty
                            sg.set_basic_wave(ch, **shape)
                            sg.set_basic_wave(ch, FRQ=freq, AMP=amp,
                                              OFST=offset)
                        else:
                            for params in sweep_plan.level_writes(prev,
                                                                  point):
                                sg.set_basic_wave(ch, **params)
                        mixed = False
                    written = time.monotonic()
                    first = prev is None
                    prev = point
                    # BSWV? right after a write is slow (README): settle,
                    # then read back. A read that fails, or answers for
                    # another query (check_echo), stops the sweep: a late
                    # reply would shift every later row (#495 on the LCR).
                    self._interruptible_sleep(0.2, alive=alive)
                    if not alive():
                        break
                    # Drained and asked under one hold of the lock, so a
                    # late reply to another thread's identical query cannot
                    # pass the echo check as this one's
                    with _io_lock(sg):
                        sg._drain()
                        got = sg.get_basic_wave_dict(ch, check_echo=True)
                    ok = sweep_plan.readback_matches(point, got)
                    if first:
                        # ...and the shape it was given: a refused WVTP or
                        # DUTY would leave another waveform in its place
                        ok = ok and sweep_plan.readback_shape_matches(
                            wave, duty, got)
                    # Counted before either stop below can raise, so the
                    # status never says every read-back matched beside it
                    mismatches += 0 if ok else 1

                    def row():
                        writer.writerow([
                            datetime.now().strftime(
                                '%Y-%m-%d %H:%M:%S.%f')[:-3],
                            n, ch, wave, '' if duty is None else duty,
                            freq, amp, offset,
                            offset - amp / 2.0, offset + amp / 2.0,
                            got.get('FRQ', ''), got.get('AMP', ''),
                            got.get('OFST', ''), 'yes' if ok else 'no'])
                        f.flush()
                    if first:
                        # Point 1 is read back with the output still OFF:
                        # a box that clamped or refused a setting never
                        # gets switched ON at a level nobody approved
                        if not ok:
                            row()            # the evidence, marked no
                            prev = None      # the box holds what it read
                            raise RuntimeError(
                                f"point 1 read back as {got.get('WVTP')}, "
                                f"FRQ {got.get('FRQ')}, AMP {got.get('AMP')}, "
                                f"OFST {got.get('OFST')}"
                                + (f", DUTY {got.get('DUTY')}"
                                   if duty is not None else "")
                                + f", not the {wave} {freq:g} Hz, {amp:g} Vpp, "
                                f"{offset:g} V asked; the output was never "
                                f"switched on")
                        with _io_lock(sg):
                            if not alive() or live():
                                break
                            sg.set_output(ch, True)
                        written = time.monotonic()
                        q.put(('on', ch))
                    row()
                    # A read-back that differs is counted; one whose band
                    # leaves the band the operator approved stops the sweep
                    band = sweep_plan.readback_band(got)
                    if band is not None and not (
                            band[0] >= approved[0] - SG_SWEEP_BAND_SLACK_V
                            and band[1] <= approved[1]
                            + SG_SWEEP_BAND_SLACK_V):
                        raise RuntimeError(
                            f"point {n} read back as {band[0]:g} V to "
                            f"{band[1]:g} V, outside the {approved[0]:g} V "
                            f"to {approved[1]:g} V approved")
                    done += 1
                    q.put(('point', n, len(points), point, ok))
                    remaining = dwell - (time.monotonic() - written)
                    if remaining > 0:
                        self._interruptible_sleep(remaining, alive=alive)
        except Exception as e:
            error = str(e) or type(e).__name__
        finally:
            off_ok = None                  # None: nothing to switch off
            off_sent = False               # sent, left unread only by a close
            if touched and not live():
                try:
                    sg.set_output(ch, False)
                    if getattr(self, '_app_closing', False):
                        off_sent = True    # sent; unread only for the close
                        # The close's own OFF covers the channel and its
                        # session is closing: no read to hang it, and no
                        # one left to tell
                        raise RuntimeError("window closed")
                    # A wedged 4055B accepts writes into the void (README),
                    # so OFF is believed only when the box reads it back,
                    # drained and asked under one hold of the lock
                    with _io_lock(sg):
                        sg._drain()
                        off_ok = not sg.get_output_dict(
                            ch, check_echo=True)['state']
                    if not off_ok and error is None:
                        error = "the output still reads ON after the OFF"
                except Exception as e:
                    off_ok = False
                    if error is None:
                        error = f"switching the output OFF was not " \
                                f"confirmed: {e}"
            q.put(('final', {
                'ch': ch, 'wave': wave, 'duty': duty, 'touched': touched,
                'off_ok': off_ok, 'live': touched and live(), 'done': done,
                'total': len(points), 'mismatches': mismatches,
                'last': None if mixed else prev, 'mixed': mixed,
                'error': error, 'path': out_path, 'off_sent': off_sent,
                'stopped': not alive()}))

    def _drain_sg_sweep_queue(self):
        """Main-thread poller for the sweep worker's events."""
        final = None
        try:
            while final is None:
                event = self.sg_sweep_queue.get_nowait()
                if event[0] == 'on':
                    ch = event[1]
                    self.sg_channel_widgets[ch]['output'].set(True)
                    self._sg_set_output_button(ch, True)
                elif event[0] == 'point':
                    _, n, total, (freq, amp, offset), ok = event
                    self.sgsw_progress.configure(value=n)
                    self.sgsw_status.config(
                        text=f"Point {n}/{total}: {freq:g} Hz, {amp:g} Vpp, "
                             f"offset {offset:g} V"
                             + ("" if ok else " (read-back differs)"),
                        foreground='black' if ok else uc.TEXT_ALERT)
                elif event[0] == 'final':
                    final = event[1]
        except queue.Empty:
            pass
        if final is None:
            self.root.after(50, self._drain_sg_sweep_queue)
            return
        self._sg_sweep_finished(final)

    def _sg_sweep_finished(self, r):
        """The worker's last event: release the channel, say what the
        output is, then bring the channel panel in line with the box. The
        NOT SWITCHED OFF alarm comes before anything that could fail."""
        ch = r['ch']
        self._sg_sweep_ch = None
        self.sg_sweeping = False
        widgets = self.sg_channel_widgets[ch]
        diff = (f"{r['mismatches']} read-back(s) differ"
                if r['mismatches'] else "every read-back matches")
        head = (f"SG sweep CH{ch}: {r['done']}/{r['total']} points, {diff}. "
                f"CSV: {r['path']}")
        not_off = r['touched'] and r['off_ok'] is False
        if not_off:
            # Red whatever it showed before: the ON may have landed even if
            # its confirmation never came back
            widgets['output'].set(True)
            self._sg_set_output_button(ch, True)
            msg = head + f" CH{ch} output NOT confirmed off."
            bad = True
        else:
            if r['off_ok']:
                widgets['output'].set(False)
                self._sg_set_output_button(ch, False)
            if r['live']:
                msg = (head + f" A LIVE SLDEA run took CH{ch}, so the sweep "
                              f"stopped and left the channel to it.")
            elif r['error']:
                msg = head + f" Stopped by an error: {r['error']}"
            elif r['stopped'] and r['done'] < r['total']:
                msg = head + (" Stopped; output OFF." if r['touched']
                              else " Stopped before any write.")
            else:
                msg = head + " Output OFF."
            bad = r['error'] or r['mismatches'] or r['live']
        if r['mixed']:
            msg += (f" A point's writes did not all land, so CH{ch}'s panel "
                    f"may not match the box until it is read back.")
        self._sgsw_msg = msg
        self.sgsw_status.config(text=msg,
                                foreground=uc.TEXT_ALERT if bad
                                else uc.TEXT_OK)
        self.status_bar.config(text=msg)
        # Window close (#481): an OFF that went out, unconfirmed only because
        # the close skips its read-back, gets no box. The close's wait pumps
        # Tk, a box there would hold up the close's own OFF on both channels,
        # and that OFF is no more confirmed than this one. An OFF write that
        # failed still alarms: on a dead link it is the only warning.
        closing = getattr(self, '_app_closing', False)
        quiet = closing and r.get('off_sent')
        if not_off and quiet:
            sldea_say(f"SG sweep, window closing: {msg} ({r['error']})")
        elif not_off:
            messagebox.showerror(
                f"SG CH{ch} NOT SWITCHED OFF",
                f"The sweep could not confirm SG CH{ch} is off"
                + (f" ({r['error']})" if r['error'] else "") + ".\n\n"
                f"It may still be driving its last point: {head}\n\n"
                f"Turn the output OFF on the generator's front panel now, "
                f"then press Read Instrument on the Channel {ch} tab.")
        try:
            self._sg_sweep_ui_state(running=False)
            # Output ON's confirmation quotes the panel's offset, so the
            # panel must hold what the box holds: the last point written in
            # full, then a read of the box
            if r['last'] is not None:
                freq, amp, offset = r['last']
                widgets['waveform'].set(r['wave'])
                self._set_entry(widgets['freq'], f'{freq:.12g}')
                self._set_entry(widgets['amp'], f'{amp:.12g}')
                self._set_entry(widgets['offset'], f'{offset:.12g}')
                if r['duty'] is not None:
                    self._set_entry(widgets['duty'], f"{r['duty']:.12g}")
                self._sg_update_visibility(ch)
                self._sg_redraw_preview(ch)
        except Exception as e:      # the words above are out already
            self.status_bar.config(text=f"{msg} (Updating the CH{ch} panel "
                                        f"failed: {e})")
        # Not after an unconfirmed OFF: a stale reply could read OFF and
        # turn the alarm's red button back to OFF (re-review, 2026-10-27).
        # Not inside the window's close: its session is closing (#481).
        if r['touched'] and not not_off and not closing:
            self._sg_sweep_refresh(ch)
        if r['error'] and not not_off:
            if closing:
                # no box inside the window's close either (#481)
                sldea_say(f"SG sweep, window closing: {msg}")
            else:
                messagebox.showerror("SG sweep error",
                                     f"{r['error']}\n\n{head}")

    def _sg_sweep_refresh(self, ch, tries=20):
        """After a sweep, read CH`ch` back into its panel, so Output ON's
        question quotes what the box holds. An SG command already in flight
        is waited for (every 0.5 s, `tries` times) rather than skipped; a
        read that fails, or never gets its turn, is said on the status
        line."""
        if not self.sg:
            return

        def note(why):
            self.sgsw_status.config(
                text=f"{getattr(self, '_sgsw_msg', '')} CH{ch} was not read "
                     f"back ({why}): press Read Instrument before Output ON.",
                foreground=uc.TEXT_ALERT)

        sg = self.sg

        def work():
            # Drained and echo-checked like the sweep's own reads, so a late
            # reply is refused rather than shown as the box's state
            with _io_lock(sg):
                sg._drain()
                bswv = sg.get_basic_wave_dict(ch, check_echo=True)
                outp = sg.get_output_dict(ch, check_echo=True)
            return self._sg_fetch_channel(ch, bswv=bswv, outp=outp)

        def fetched(data, error):
            if error:
                note(error)
            else:
                self._sg_populate_inputs(ch, data)

        if self._run_bg(work, fetched, busy='sg-io', quiet=True):
            return
        if tries > 0:
            self.root.after(500, self._sg_sweep_refresh, ch, tries - 1)
        else:
            note("another Signal Gen command kept it busy")

    def _sg_sweep_locked(self, channel=None, parent=None, stop=False):
        """True (+ a note) when the Signal Gen tab's sweep owns this SG
        channel (any channel when `channel` is None), from Start until the
        worker's last event is drained, so after Stop too.

        Shaped like _sg_live_locked and asked beside it by every writer of
        the channel. With `stop` (the channel's Output button) the click
        means Stop: no box, a status note, and the worker switches the
        output OFF."""
        ch = getattr(self, '_sg_sweep_ch', None)
        if ch is None or (channel is not None and channel != ch):
            return False
        if stop:
            self.sg_stop_sweep()
            self.status_bar.config(
                text=f"SG CH{ch}: the sweep is stopping and switches the "
                     f"output OFF")
            return True
        state = ("is being stepped by the sweep" if self.sg_sweeping
                 else "is still stopping its sweep")
        messagebox.showwarning(
            "Channel in use — SG sweep",
            f"SG CH{ch} {state} on the Signal Gen tab.\n\n"
            f"Nothing else may write CH{ch} until the sweep ends (the other "
            f"channel stays available). Stop Sweep, or the channel's Output "
            f"button, stops it and switches CH{ch} OFF.",
            **({} if parent is None else {'parent': parent}))
        return True

    def _sg_sweep_blocks(self, action, parent=None):
        """True (+ a warning) while the SG sweep owns a channel, so
        `action` ('restart' or 'update') must wait. A restart re-execs the
        process at once: the worker's output-off would never run, and the
        window-close outputs-off is not part of a restart."""
        ch = getattr(self, '_sg_sweep_ch', None)
        if ch is None:
            return False
        if action == 'restart':
            title = "Restart refused — SG sweep running"
            why = (f"Restarting now would end the sweep before it switches "
                   f"SG CH{ch} OFF, leaving the output on at its last "
                   f"point.")
            then = "then press Restart now again."
        else:
            title = "Update refused — SG sweep running"
            why = "Restart now would be refused until the sweep ends anyway."
            then = "then choose Tools → Update Software… again."
        messagebox.showwarning(
            title,
            f"The Signal Gen tab's sweep owns SG CH{ch}.\n\n{why}\n\n"
            f"Press Stop Sweep on the Signal Gen tab (or let it finish), "
            f"{then}",
            **({} if parent is None else {'parent': parent}))
        return True

    def _sg_collect_state(self):
        """Read both channels' widgets into a {1|2 -> ChannelState} mapping."""
        channels = {}
        for ch in (1, 2):
            widgets = self.sg_channel_widgets[ch]
            wave = widgets['waveform'].get()
            state = {
                'waveform': wave,
                'freq_hz': self._sg_get_float(ch, 'freq', 1000.0),
                'amp_vpp': self._sg_get_float(ch, 'amp', 1.0),
                'offset_v': self._sg_get_float(ch, 'offset', 0.0),
                'output': widgets['output'].get(),
                'load': self._sg_load_to_wire(ch),
                'polarity': widgets['polarity'].get(),
            }
            for key, skey in SG_STATE_KEYS.items():
                if skey in ('freq_hz', 'amp_vpp', 'offset_v'):
                    continue  # already collected above
                waves = SG_FIELD_WAVEFORMS[key]
                if waves is None or wave in waves:
                    state[skey] = self._sg_get_float(
                        ch, key, float(SG_FIELD_DEFAULTS[key]))
            if wave == 'ARB':
                arb = widgets['arb_name_var'].get().strip()
                if arb:
                    state['arb_name'] = arb
            # Burst/sync (issue #45)
            state['burst_on'] = widgets['burst_on'].get()
            state['burst_ncycles'] = int(self._sg_get_float(
                ch, 'burst_ncyc', 1))
            state['burst_trigger'] = widgets['burst_trsr'].get()
            state['burst_period_s'] = self._sg_get_float(ch, 'burst_prd', 1.0)
            state['sync_on'] = widgets['sync_on'].get()
            channels[ch] = state
        return channels

    def _sg_apply_state(self, channels):
        """Write a {1|2 -> ChannelState} mapping into the widgets and, if
        connected, push the CONFIGURATION (not the output state)."""
        for ch in (1, 2):
            state = channels.get(str(ch)) or channels.get(ch)
            if not state:
                continue
            widgets = self.sg_channel_widgets[ch]
            if state.get('waveform') in BK4055B.WAVEFORMS:
                widgets['waveform'].set(state['waveform'])
            for key, skey in SG_STATE_KEYS.items():
                if skey in state:
                    self._set_entry(widgets[key], state[skey])
            if state.get('load'):
                widgets['load'].set(SG_LOAD_HIGHZ if state['load'] == 'HZ'
                                    else state['load'])
            if state.get('polarity') in widgets['polarity']['values']:
                widgets['polarity'].set(state['polarity'])
            if 'burst_on' in state:
                widgets['burst_on'].set(bool(state['burst_on']))
            if 'burst_ncycles' in state:
                self._set_entry(widgets['burst_ncyc'],
                                int(state['burst_ncycles']))
            if state.get('burst_trigger') in ('MAN', 'INT', 'EXT'):
                widgets['burst_trsr'].set(state['burst_trigger'])
            if 'burst_period_s' in state:
                self._set_entry(widgets['burst_prd'], state['burst_period_s'])
            if 'sync_on' in state:
                widgets['sync_on'].set(bool(state['sync_on']))
            if state.get('arb_name'):
                widgets['arb_name_var'].set(state['arb_name'])
                # Stage library samples for the preview (best-effort); the
                # instrument-side select happens in apply_sg_channel and
                # assumes the arb is already in instrument memory
                try:
                    widgets['arb_samples'] = self.sg_presets.load_arb(
                        state['arb_name'])
                except Exception:
                    widgets['arb_samples'] = None
            self._sg_update_visibility(ch)
            self._sg_redraw_preview(ch)
        # The applies run in the background under one shared busy key, so
        # firing both at once would drop CH2 -- chain it behind CH1 instead.
        if self.sg:
            to_apply = [ch for ch in (1, 2)
                        if channels.get(str(ch)) or channels.get(ch)]

            def chain(idx=0):
                if idx < len(to_apply):
                    self.apply_sg_channel(to_apply[idx],
                                          _then=lambda: chain(idx + 1))
            chain()

    def sg_open_arb_dialog(self, ch):
        """Open the interactive arbitrary-waveform editor for a channel."""
        if not SG_ARB_ENABLED:
            messagebox.showinfo(
                "Arbitrary waveform unavailable",
                "Arbitrary-waveform creation/upload is temporarily disabled "
                "while the BK 4055B USB upload path is being fixed (issue #20).\n\n"
                "The standard waveforms (sine, square, ramp, pulse, noise, DC) "
                "all work normally.")
            return
        ArbWaveformEditor(self, ch)

    def sg_refresh_presets(self):
        """Reload the preset list into the combobox."""
        names = self.sg_presets.names()
        self.sg_preset_select['values'] = names
        if names and self.sg_preset_select.get() not in names:
            self.sg_preset_select.set(names[0])
        elif not names:
            self.sg_preset_select.set('')

    def sg_save_preset(self):
        """Save both channels' current settings under the entered name."""
        name = self.sg_preset_name.get().strip()
        if not name:
            messagebox.showerror("Error", "Enter a preset name first")
            return
        try:
            self.sg_presets.save(name, self._sg_collect_state())
            self.sg_refresh_presets()
            self.sg_preset_select.set(name)
            self.status_bar.config(
                text=self._preset_note(f"Preset saved: {name}"))
        except Exception as e:
            messagebox.showerror("Save Error", str(e))

    def sg_load_preset(self):
        """Load the selected preset into the widgets and push to the box."""
        name = self.sg_preset_select.get()
        if not name:
            messagebox.showerror("Error", "Select a preset to load")
            return
        try:
            record = self.sg_presets.get(name)
            self._sg_apply_state(record['channels'])
            self.status_bar.config(text=f"Preset loaded: {name}")
        except Exception as e:
            messagebox.showerror("Load Error", str(e))

    def sg_export_preset(self):
        """Browse to a file and save the CURRENT channel settings there."""
        path = filedialog.asksaveasfilename(
            title="Save signal-generator preset to file",
            defaultextension=".json", initialfile="sg_preset.json",
            filetypes=[("Preset files", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            siggen_presets.write_preset_file(path, self._sg_collect_state())
        except Exception as e:
            messagebox.showerror("Save to File", str(e))
            return
        self.status_bar.config(text=f"Preset saved to file: {path}")

    def sg_import_preset(self):
        """Browse to a preset file and apply it to both channels."""
        path = filedialog.askopenfilename(
            title="Load signal-generator preset from file",
            filetypes=[("Preset files", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            channels = siggen_presets.read_preset_file(path)
        except Exception as e:
            messagebox.showerror("Load from File", str(e))
            return
        self._sg_apply_state(channels)
        self.status_bar.config(
            text=f"Preset loaded from file: {os.path.basename(path)}")

    def sg_delete_preset(self):
        """Delete the selected preset."""
        name = self.sg_preset_select.get()
        if not name:
            messagebox.showerror("Error", "Select a preset to delete")
            return
        if not messagebox.askyesno("Delete Preset", f"Delete preset '{name}'?"):
            return
        try:
            self.sg_presets.delete(name)
            self.sg_refresh_presets()
            self.status_bar.config(text=f"Preset deleted: {name}")
        except Exception as e:
            messagebox.showerror("Delete Error", str(e))

    def apply_all_scope_config(self):
        """Apply all scope settings at once.

        During a LIVE SLDEA run it sends only the channels the run does not
        read: the run's V_Out / I_Out channels and the shared timebase and
        trigger are held back, with one note (decision 2026-09-24). A bench
        profile load pushes the scope through here, so it is held back the
        same way."""
        if not self.scope:
            messagebox.showerror("Error", "Oscilloscope not connected")
            return
        held = self._scope_live_roles()

        # Collect + validate everything on the main thread first -- only
        # what will be sent: a held-back field cannot block the rest
        try:
            channels = []
            for ch in range(1, 5):
                if ch in held:
                    continue
                widgets = self.channel_widgets[ch]
                channels.append((ch, widgets['enable'].get(),
                                 float(widgets['vscale'].get()),
                                 float(widgets['position'].get()),
                                 widgets['coupling'].get()))
            hscale = trig_level = None
            if not held:
                hscale = float(self.scope_hscale.get())
                trig_level = float(self.scope_trig_level.get())
        except (TypeError, ValueError) as e:
            messagebox.showerror("Configuration Error", str(e))
            return
        trig_source = 'CH1'
        for ch in range(1, 5):
            if self.channel_widgets[ch]['trigger'].get():
                trig_source = f'CH{ch}'
                break
        trig_slope = self.scope_trig_slope.get()
        if held:
            sent = self._and_list(f"CH{c}" for c, *_ in channels)
            self._scope_live_note(
                f"Apply All Settings sends only {sent} while a LIVE SLDEA "
                f"run is on. "
                + ', '.join(f"CH{c} ({r})" for c, r in held.items())
                + ", the timebase and the trigger are held back. Their "
                  "values stay in the fields, to send after the run.")
            ok_text = (f"{sent} applied; "
                       + ', '.join(f"CH{c}" for c in held)
                       + ", the timebase and the trigger held back for the "
                         "LIVE SLDEA run")
        else:
            ok_text = (f"All settings applied. Trigger: {trig_source} @ "
                       f"{trig_level}V")

        def work():
            for ch, enable, vscale, position, coupling in channels:
                self.scope.set_channel_enable(ch, enable)
                self.scope.set_vertical(ch, scale=vscale, position=position,
                                        coupling=coupling)
            if not held:
                self.scope.set_horizontal(scale=hscale)
                self.scope.set_trigger_edge(source=trig_source,
                                            level=trig_level,
                                            slope=trig_slope)

        self._bg_simple(work, ok_text, busy='scope-io',
                        err_title="Configuration Error")

    def scope_single(self):
        if not self.scope:
            messagebox.showerror("Error", "Oscilloscope not connected")
            return
        # Single stops after one record, and every later read -- a LIVE
        # run's watchdog included -- would come from that record (how Tek
        # measurements work; not bench-verified here).
        if self._scope_live_locked(what="Single"):
            return
        self._bg_simple(lambda: self.scope.single(),
                        "Single acquisition armed", busy='scope-io')

    def scope_run(self):
        if not self.scope:
            messagebox.showerror("Error", "Oscilloscope not connected")
            return
        # Deliberately NOT locked during a LIVE run (decision 2026-09-24):
        # it asks for continuous acquisition, the state the run's reads
        # need.
        self._bg_simple(lambda: self.scope.run(), "Scope running",
                        busy='scope-io')

    def scope_stop(self):
        if not self.scope:
            messagebox.showerror("Error", "Oscilloscope not connected")
            return
        # Stop freezes the record, so a LIVE run's watchdog would read one
        # stale current, marked ok, until the run ends (how Tek
        # measurements work; not bench-verified here).
        if self._scope_live_locked(what="Stop"):
            return
        self._bg_simple(lambda: self.scope.stop(), "Scope stopped",
                        busy='scope-io')
    
    def scope_autoset(self):
        if not self.scope:
            messagebox.showerror("Error", "Oscilloscope not connected")
            return
        # AutoSet re-picks scale, timebase and trigger (see the manual): a
        # LIVE run would read through a setup nobody chose or recorded.
        if self._scope_live_locked(what="AutoSet"):
            return
        self.status_bar.config(text="Running AutoSet...")

        def done(_result, error):
            if error:
                messagebox.showerror("Error", str(error))
                self.status_bar.config(text="AutoSet failed")
            else:
                self.status_bar.config(text="AutoSet complete")

        self._run_bg(self.scope.autoset, done, busy='scope-io')
    
    def scope_get_measurements(self, channel):
        """Get measurements for a specific channel"""
        if not self.scope:
            messagebox.showerror("Error", "Oscilloscope not connected")
            return
        
        def done(meas, error):
            if error:
                messagebox.showerror("Measurement Error", str(error))
                return
            # measurement dict key -> label widget key (they differ for
            # freq/pk2pk, which is why those never displayed before)
            label_map = {'freq': 'frequency', 'period': 'period', 'mean': 'mean',
                         'pk2pk': 'pkpk', 'rms': 'rms', 'amplitude': 'amplitude'}
            for key, value in meas.items():
                label_key = label_map.get(key)
                if label_key and label_key in self.scope_meas_labels[channel]:
                    if value is not None:
                        # Format appropriately
                        if key == 'freq':
                            if value < 1e3:
                                text = f"{value:.3f} Hz"
                            elif value < 1e6:
                                text = f"{value/1e3:.3f} kHz"
                            else:
                                text = f"{value/1e6:.3f} MHz"
                        elif key == 'period':
                            if value < 1e-6:
                                text = f"{value*1e9:.3f} ns"
                            elif value < 1e-3:
                                text = f"{value*1e6:.3f} µs"
                            else:
                                text = f"{value*1e3:.3f} ms"
                        else:
                            text = f"{value:.4f} V"
                        
                        self.scope_meas_labels[channel][label_key].config(
                            text=f"{key.capitalize()}: {text}"
                        )
                    else:
                        self.scope_meas_labels[channel][label_key].config(
                            text=f"{key.capitalize()}: No signal"
                        )

            self.status_bar.config(text=f"CH{channel} measurements updated")

        self._run_bg(lambda: self.scope.get_all_measurements(channel), done,
                     busy='scope-io')
    
    def scope_capture_waveform(self, channel):
        """Fetch a channel's sample record off the UI thread, then show it
        in a plot window -- Save CSV lives there (issues #40/#42)."""
        if not self.scope:
            messagebox.showerror("Error", "Oscilloscope not connected")
            return
        self.status_bar.config(text=f"Capturing CH{channel} waveform...")

        def done(waveform, error):
            if error:
                messagebox.showerror("Capture Error", str(error))
                self.status_bar.config(text=f"CH{channel} capture failed")
                return
            self.status_bar.config(
                text=f"CH{channel} waveform captured "
                     f"({waveform['npts']} points)")
            scope_trace.TraceWindow(self, channel, waveform)

        self._run_bg(lambda: self.scope.get_waveform(channel), done,
                     busy='scope-io')
    
    # Logging methods
    def select_log_dir(self):
        # opens at the folder in the box (#394), like the Webcam's Browse
        browse_folder(self.log_dir, parent=self.root)

    def _log_new_folder(self):
        self._new_folder_into(self.log_dir, "Log Directory")

    def _log_cadence_echo_update(self):
        """The hint beside the cadence box: the same cadence in the other
        unit, or 'not a valid cadence' while the text is not one."""
        self.log_cadence_echo.config(text=continuous_log.echo_text(
            self.log_interval.get(), self.log_cadence_unit.get()))

    def _log_cadence_unit_changed(self):
        """s <-> Hz: re-express the box in the new unit so the cadence
        stays what it was (0.5 s becomes 2 Hz, not 0.5 Hz). Text that does
        not parse is left for Start to explain."""
        new = self.log_cadence_unit.get()
        old = self._log_cadence_unit_was
        self._log_cadence_unit_was = new
        text = continuous_log.convert_text(self.log_interval.get(), old, new)
        if text != self.log_interval.get():
            self._set_entry(self.log_interval, text)
        self._log_cadence_echo_update()

    def _log_read_cadence(self):
        """The cadence box -> seconds between samples, or None after
        telling the user what is wrong with it. Main thread only."""
        try:
            return continuous_log.parse_cadence(
                self.log_interval.get(), self.log_cadence_unit.get())
        except ValueError as e:
            messagebox.showerror("Logging", f"Invalid sample cadence:\n{e}")
            return None

    def start_logging(self):
        import os

        # Validate BEFORE latching the buttons: a bad interval or an empty
        # source list used to kill the worker thread silently while the UI
        # stayed stuck in the "logging" state (issue #39). The cadence is
        # typed in s or Hz (#30) and comes back in seconds either way.
        interval = self._log_read_cadence()
        if interval is None:
            return

        selected, missing = [], []
        if self.log_lcr.get():
            (selected if self.lcr else missing).append('LCR')
        for ch in range(1, 5):
            if self.log_scope_channels[ch].get():
                (selected if self.scope else missing).append(f'Scope CH{ch}')
        for ch in (1, 2):
            if self.log_sg_channels[ch].get():
                (selected if self.sg else missing).append(f'SigGen CH{ch}')
        for ch in (1, 2):
            if self.log_psu_channels[ch].get():
                (selected if self.psu else missing).append(f'DC Supply CH{ch}')
        if self.log_dmm.get():
            (selected if self.dmm else missing).append('DMM')
        # Capture the DMM function on the main thread (the worker must not read
        # Tk widgets); used by logging_loop.
        self._log_dmm_fn = (self.dmm_function.get()
                            if hasattr(self, 'dmm_function') else 'DC Voltage')
        if missing:
            self.log_message("Skipping (not connected): " + ", ".join(missing))
        if not selected:
            messagebox.showerror(
                "Logging",
                "Nothing to log: tick at least one instrument that is "
                "connected (check the tab's connection status / Reconnect).")
            return

        log_path = self.log_dir.get()
        try:
            os.makedirs(log_path, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Logging",
                                 f"Cannot create log directory:\n{e}")
            return

        # Everything the worker needs is read HERE on the main thread (the
        # worker must not touch Tk variables — the documented Tcl-hang
        # class) and passed as plain values.
        cfg = {
            'dir': log_path,
            'lcr': bool(self.log_lcr.get()),
            'scope': {ch: bool(self.log_scope_channels[ch].get())
                      for ch in range(1, 5)},
            'sg': {ch: bool(self.log_sg_channels[ch].get())
                   for ch in (1, 2)},
            'psu': {ch: bool(self.log_psu_channels[ch].get())
                    for ch in (1, 2)},
            'dmm': bool(self.log_dmm.get()),
            'dmm_fn': self._log_dmm_fn,
            # This run's live current / min / max (#30). A fresh object
            # per Start IS the reset: a worker left over from the previous
            # run keeps writing to its own, never to the one on show.
            'stats': continuous_log.LiveStats(interval),
        }
        self.recording = True
        # Per-run generation token (audit 2026-07-25): Stop→Start within one
        # interval used to REVIVE the old sleeping worker — it kept appending
        # to the finished run's CSVs and doubled the instrument traffic.
        self._log_gen = tok = object()
        self.log_start_btn.config(state='disabled')
        self.log_stop_btn.config(state='normal')

        # Start logging thread (interval passed in -- already validated)
        self.record_thread = threading.Thread(
            target=self._logging_worker, args=(interval, cfg, tok),
            daemon=True)
        self._log_live_show(cfg['stats'])
        self.record_thread.start()
        self._log_live_poll(cfg['stats'], self.record_thread)

        self.log_message(f"Logging started ({', '.join(selected)} "
                         f"{continuous_log.describe_cadence(interval)})")

    # How often the live table is redrawn while a run is going. A redraw
    # only reads LiveStats; it never touches an instrument.
    _LOG_LIVE_MS = 500

    def _log_live_show(self, stats):
        """Put `stats` on show and clear the table (each Start)."""
        self._log_stats = stats
        for iid in self.log_live_tree.get_children():
            self.log_live_tree.delete(iid)
        self._log_live_items = {}
        self.log_live_summary.config(text="Running: waiting for the first "
                                          "sample...")

    def _log_live_render(self, stats, running):
        """Redraw the live table from `stats` (main thread). A row that
        has left `stats` leaves the table too: a source's '(read failed)'
        stand-in goes once the source reads (#389)."""
        rows, ticks, skipped = stats.snapshot()
        keys = set()
        for row in rows:
            key = (row['source'], row['quantity'], row['unit'])
            keys.add(key)
            values = (row['source'], row['quantity'],
                      continuous_log.fmt_value(row['current'], row['unit']),
                      continuous_log.fmt_value(row['min'], row['unit']),
                      continuous_log.fmt_value(row['max'], row['unit']))
            iid = self._log_live_items.get(key)
            if iid is None:
                self._log_live_items[key] = self.log_live_tree.insert(
                    '', 'end', values=values)
            else:
                self.log_live_tree.item(iid, values=values)
        for key in [k for k in self._log_live_items if k not in keys]:
            self.log_live_tree.delete(self._log_live_items.pop(key))
        self.log_live_summary.config(text=continuous_log.summary_line(
            ticks, skipped, stats.interval_s, running))

    def _log_live_poll(self, stats, thread):
        """Redraw while this run's worker is alive, then once more, so the
        table ends on the run's last sample. Stops by itself when a newer
        run has taken the table over."""
        if stats is not self._log_stats:
            return
        alive = thread.is_alive()
        self._log_live_render(stats, running=alive and self.recording)
        if alive:
            self.root.after(self._LOG_LIVE_MS, self._log_live_poll, stats,
                            thread)

    def _logging_worker(self, interval, cfg, tok):
        """Run logging_loop and never die silently: a fatal error reports to
        the log widget and resets the Start/Stop buttons (issue #39)."""
        try:
            self.logging_loop(interval, cfg, tok)
        except Exception as e:
            self.log_message(f"Logging stopped by error: {e}")
            self.root.after(0, self._logging_failed)

    def _logging_failed(self):
        if self.recording:
            self.stop_logging()
    
    def stop_logging(self):
        self.recording = False
        self._log_gen = object()      # retire the old worker unconditionally
        self.log_start_btn.config(state='normal')
        self.log_stop_btn.config(state='disabled')
        self.log_message("Logging stopped")
    
    # consecutive per-source errors before that source is dropped from a run
    _LOG_MAX_FAILS = 5

    def logging_loop(self, interval, cfg, tok):
        """Background logging thread. `interval` (s) is validated and every
        Tk value is pre-read into `cfg` by start_logging (no widget access
        from this thread); `tok` is this run's generation token.

        Every source carries a consecutive-failure counter (issue #46):
        after _LOG_MAX_FAILS misses in a row it is dropped from the run
        with a single notice instead of spamming one error per tick
        forever; when the last source dies, logging stops itself.

        Each sample also feeds cfg['stats'], this run's
        continuous_log.LiveStats (#30): the live current / min / max. A
        source whose read raises is recorded as a failure there, so it
        shows no current value and leaves min and max alone.

        Ticks sit on a fixed grid, `interval` seconds apart from the first
        one (#30), so a cadence typed as 2 Hz means two samples a second.
        Before #30 the loop slept a whole interval AFTER the reads, so the
        real spacing was the reads plus the interval. A tick whose reads
        overrun the interval skips the slots it missed rather than firing
        them back to back (continuous_log.next_tick).
        """
        import os

        log_path = cfg['dir']
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        files, writers, fails = {}, {}, {}
        stats = cfg.get('stats') or continuous_log.LiveStats(interval)

        def _open(key, filename, header):
            path = os.path.join(log_path, filename)
            files[key] = open(path, 'w', newline='')
            writers[key] = csv.writer(files[key])
            writers[key].writerow(header)
            fails[key] = 0
            self.log_message(f"{key} log: {path}")

        if cfg['lcr'] and self.lcr:
            _open('LCR', f"lcr_{stamp}.csv",
                  ['Timestamp', 'Mode', 'Frequency (Hz)', 'Primary',
                   'Secondary', 'Status'])
        for ch in range(1, 5):
            if cfg['scope'][ch] and self.scope:
                _open(f'Scope CH{ch}', f"scope_ch{ch}_{stamp}.csv",
                      ['Timestamp', 'Frequency (Hz)', 'Period (s)',
                       'Mean (V)', 'Pk-Pk (V)', 'RMS (V)', 'Amplitude (V)'])
        # Sig-gen STIMULUS channels (issue #46): what was driving the DUT,
        # in the same run as the measured response. Short queries, USB-safe.
        for ch in (1, 2):
            if cfg['sg'][ch] and self.sg:
                _open(f'SigGen CH{ch}', f"siggen_ch{ch}_{stamp}.csv",
                      ['Timestamp', 'Waveform', 'Frequency (Hz)',
                       'Amplitude (Vpp)', 'Offset (V)', 'Stdev (V)',
                       'Mean (V)', 'Output'])
        # DC supply: applied voltage, measured current, calculated power.
        for ch in (1, 2):
            if cfg['psu'][ch] and self.psu:
                _open(f'DC Supply CH{ch}', f"psu_ch{ch}_{stamp}.csv",
                      ['Timestamp', 'Set V', 'Meas V', 'Meas A', 'Power (W)'])
        if cfg['dmm'] and self.dmm:
            _open('DMM', f"dmm_{stamp}.csv",
                  ['Timestamp', 'Function', 'Value', 'Unit'])

        def _sample(key, fn):
            """One source sample; drops the source after repeated errors."""
            if key not in writers:
                return
            try:
                fn(writers[key])
                files[key].flush()
                fails[key] = 0
            except Exception as e:
                stats.record_failure(key)
                fails[key] += 1
                if fails[key] >= self._LOG_MAX_FAILS:
                    self.log_message(
                        f"{key}: {fails[key]} consecutive errors ({e}) -- "
                        "source disabled for this run")
                    files.pop(key).close()
                    writers.pop(key)
                else:
                    self.log_message(f"{key} error: {e}")

        def _lcr_row(writer):
            config = self.lcr.get_config()
            primary, secondary, status = self.lcr.measure()
            writer.writerow([now, config['mode'], config['frequency'],
                             primary, secondary, status])
            stats.record('LCR', continuous_log.lcr_quantities(
                config['mode'], config['frequency'], primary, secondary,
                status))

        t_first = time.monotonic()
        slot = 0
        overrun_noted = False
        while self.recording and self._log_gen is tok:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            _sample('LCR', _lcr_row)
            for ch in range(1, 5):
                def _scope_row(writer, c=ch):
                    meas = self.scope.get_all_measurements(c)
                    writer.writerow([now, meas.get('freq'),
                                     meas.get('period'), meas.get('mean'),
                                     meas.get('pk2pk'), meas.get('rms'),
                                     meas.get('amplitude')])
                    stats.record(f'Scope CH{c}',
                                 continuous_log.scope_quantities(meas))
                _sample(f'Scope CH{ch}', _scope_row)
            for ch in (1, 2):
                def _sg_row(writer, c=ch):
                    bswv = self.sg.get_basic_wave_dict(c)
                    outp = self.sg.get_output_dict(c)
                    writer.writerow([now, bswv.get('WVTP'), bswv.get('FRQ'),
                                     bswv.get('AMP'), bswv.get('OFST'),
                                     bswv.get('STDEV'), bswv.get('MEAN'),
                                     'ON' if outp['state'] else 'OFF'])
                    stats.record(f'SigGen CH{c}',
                                 continuous_log.sg_quantities(bswv))
                _sample(f'SigGen CH{ch}', _sg_row)
            for ch in (1, 2):
                def _psu_row(writer, c=ch):
                    with self.psu_lock:
                        r = self.psu.read_channel(c)
                    writer.writerow([now, r['set_voltage_v'],
                                     r['meas_voltage_v'], r['meas_current_a'],
                                     r['power_w']])
                    stats.record(f'DC Supply CH{c}',
                                 continuous_log.psu_quantities(r))
                _sample(f'DC Supply CH{ch}', _psu_row)

            def _dmm_row(writer):
                fn = cfg['dmm_fn']
                val = self.dmm.measure(fn)
                unit = self.dmm.unit(fn)
                writer.writerow([now, fn, '' if val is None else val, unit])
                stats.record('DMM', continuous_log.dmm_quantities(
                    fn, val, unit))
            _sample('DMM', _dmm_row)
            if not writers:
                stats.tick()
                self.log_message("All logging sources failed -- stopping")
                self.root.after(0, self._logging_failed)
                break
            # The next tick's slot on the run's grid; slots this tick's
            # reads overran are skipped and counted, never made up.
            slot, t_end, skipped = continuous_log.next_tick(
                t_first, interval, slot, time.monotonic())
            stats.tick(skipped)
            if skipped and not overrun_noted:
                overrun_noted = True
                self.log_message(
                    "Reading the ticked sources took longer than the "
                    f"cadence ({continuous_log.describe_cadence(interval)})"
                    ": missed sample slots are skipped, not made up. The "
                    "live table counts them.")
            # chunked so Stop retires this thread within ~0.3 s instead of
            # sleeping through a whole interval (the revival race window)
            while (self.recording and self._log_gen is tok
                   and time.monotonic() < t_end):
                time.sleep(min(0.3, max(0.0, t_end - time.monotonic())))

        # Close whatever survived to the end of the run
        for f in files.values():
            f.close()
    
    def log_message(self, message):
        """Thread-safe logging to text widget"""
        def update():
            self.log_text.config(state='normal')
            self.log_text.insert(tk.END, f"[{datetime.now().strftime('%H:%M:%S')}] {message}\n")
            self.log_text.see(tk.END)
            self.log_text.config(state='disabled')
        
        self.root.after(0, update)

    # ==================== Battery Data tab ====================
    def create_battery_tab(self):
        """Battery-cycler post-processing (issue #31): the lab's standalone
        BatteryProcessing tool embedded as a tab. Degrades to an install
        hint when pandas/matplotlib/openpyxl are missing (webcam pattern).
        Not an instrument -- pure file post-processing, no VISA."""
        _tab = ScrollableTab(self.notebook)
        self.notebook.add(_tab, text="Battery Data")
        import battery_process
        ok, reason = battery_process.deps_available()
        if not ok:
            tk.Label(_tab.body, text=(
                "Battery processing needs pandas, matplotlib and openpyxl.\n\n"
                f"({reason})\n\n"
                "Install on the bench, then relaunch:\n"
                "    .venv/bin/pip install pandas matplotlib openpyxl"),
                justify=tk.LEFT, fg=uc.TEXT_ALERT).pack(padx=20, pady=20,
                                                    anchor="w")
            return
        from battery_tab import BatteryPane
        BatteryPane(_tab.body).pack(fill="both", expand=True)

    # ==================== Webcam tab ====================
    def create_webcam_tab(self):
        """USB webcam: live preview, snapshot, interval + stepped capture."""
        _tab = ScrollableTab(self.notebook)
        self.notebook.add(_tab, text="Webcam")
        self._cam_tab = _tab
        tab = _tab.body

        ok, reason = webcam.deps_available()
        if not ok:
            msg = ("Webcam capture needs OpenCV, Pillow and numpy.\n\n"
                   f"({reason})\n\n"
                   "Install on the bench, then relaunch:\n"
                   "    pip install opencv-python-headless Pillow numpy\n"
                   "or use Tools > Update Software (they're in requirements.txt).")
            tk.Label(tab, text=msg, justify=tk.LEFT, padx=20, pady=20,
                     fg=uc.TEXT_ALERT).pack(anchor='w')
            return

        # --- device + preview controls ---
        top = ttk.Frame(tab, padding=8)
        top.pack(fill='x')
        ttk.Label(top, text="Camera:").pack(side=tk.LEFT)
        self.cam_index_var = tk.StringVar()
        self.cam_combo = ttk.Combobox(top, width=8, state='readonly',
                                      textvariable=self.cam_index_var)
        self.cam_combo.pack(side=tk.LEFT, padx=4)
        add_tooltip(self.cam_combo,
                    "Video device number (/dev/videoN). Industrial cameras "
                    "often expose two nodes -- the lower one is the image.")
        add_tooltip(ttk.Button(top, text="Refresh",
                               command=self.cam_refresh_devices),
                    "Rescan for cameras after plugging/unplugging."
                    ).pack(side=tk.LEFT)
        self.cam_preview_btn = ttk.Button(top, text="Start Preview",
                                          command=self.cam_toggle_preview)
        self.cam_preview_btn.pack(side=tk.LEFT, padx=8)
        add_tooltip(self.cam_preview_btn,
                    "Live view of the selected camera (~a few fps for the "
                    "industrial camera).")
        add_tooltip(ttk.Button(top, text="Snapshot",
                               command=self.cam_snapshot),
                    "Save the current preview frame as a timestamped PNG in "
                    "the folder below.").pack(side=tk.LEFT)
        self.cam_focus_var = tk.BooleanVar(value=CAM_FOCUS_DEFAULT)
        add_tooltip(ttk.Checkbutton(top, text="Show focus score",
                                    variable=self.cam_focus_var),
                    "Overlay a live sharpness number + the area-of-interest "
                    "circle. The score is weighted to that central "
                    "circle and is noise-robust: HIGHER = sharper. Turn the "
                    "lens to maximise it.").pack(side=tk.LEFT, padx=8)

        # --- camera settings: what a run uses, and Auto-set (#400) ---------
        # The DFK kept "auto adjusting" because nothing re-asserted the
        # user's values when a stream (re)opened; and stale auto-WB gains
        # (red_balance 204 vs default 64) gave the heavy colour cast. Apply
        # & Lock stores every control in webcam.LOCKED_CONTROLS, which every
        # capture path stamps onto the device before each grab/stream.
        # The main view keeps exposure and gain (a run takes them from these
        # boxes), Apply & Lock beside them, and Auto-set camera, which
        # finds and locks everything in one press; every other control
        # and the single steps sit under Advanced, collapsed until
        # opened (#400).
        sens = ttk.LabelFrame(
            tab, text="Camera settings (locked on every capture)",
            padding=8)
        sens.pack(fill='x', padx=8)
        self.camctl_rows = {}
        main = ttk.Frame(sens)
        main.pack(fill='x')
        self.camctl_main = ttk.Frame(main)
        self.camctl_main.pack(side=tk.LEFT)
        # Apply & Lock beside the boxes it locks (owner decision
        # 2026-10-08): a value typed in them and not locked would bring
        # back the boxes-versus-lock split that cost 13_backlight. The one
        # Apply & Lock on the tab; Advanced does not repeat it.
        self.cam_apply_btn = tk.Button(main, text="🔒 Apply & Lock",
                                       command=self.cam_apply_controls,
                                       font=('TkDefaultFont', 9, 'bold'))
        self.cam_apply_btn.pack(side=tk.LEFT, padx=(4, 0))
        add_tooltip(self.cam_apply_btn,
                    "Write every value to the camera (these two and every "
                    "one under Advanced), LOCK them (re-stamped before every "
                    "preview/one-shot/run capture), and save them for the "
                    "next start. Needed after typing a value by hand.")
        self.cam_autoset_btn = tk.Button(
            main, text=CAM_AUTOSET_TEXT, command=self.cam_auto_set,
            font=('TkDefaultFont', 9, 'bold'))
        self.cam_autoset_btn.pack(side=tk.LEFT, padx=(4, 0))
        add_tooltip(self.cam_autoset_btn,
                    "One press for a stable, locked picture: stops the "
                    "preview, pins gain at 0 (where the camera's own "
                    "auto-gain is clamped), finds the exposure for a "
                    "mid-gray picture, balances white on the scene in "
                    "view (gray world), then writes and locks everything "
                    "for every capture, saves it for the next start, and "
                    "starts the preview. Takes several seconds. A step "
                    "that fails leaves the previous lock as it was.")
        self.cam_sensor_status = ttk.Label(sens, text="", foreground=MUTED)
        self.cam_sensor_status.pack(fill='x', pady=(4, 0))
        self.cam_adv_btn = ttk.Button(sens, text=CAM_ADVANCED_SHOW,
                                      command=self._cam_toggle_advanced)
        self.cam_adv_btn.pack(anchor='w', pady=(4, 0))
        add_tooltip(self.cam_adv_btn,
                    "Every control the camera reports, and the single "
                    "steps Auto-set camera runs in order.")
        self.cam_adv_frame = ttk.Frame(sens)   # packed by the toggle
        self.cam_adv_shown = False
        ttk.Label(self.cam_adv_frame, foreground=MUTED, wraplength=900,
                  justify=tk.LEFT,
                  text="A value typed here changes nothing until 🔒 Apply "
                       "& Lock, above.").pack(anchor='w', pady=(4, 2))
        self.camctl_grid = ttk.Frame(self.cam_adv_frame)
        self.camctl_grid.pack(fill='x')
        btns = ttk.Frame(self.cam_adv_frame)
        btns.pack(fill='x', pady=(6, 0))
        add_tooltip(ttk.Button(btns, text="Read camera",
                               command=self.cam_read_controls),
                    "Refresh the fields from the camera's current state."
                    ).pack(side=tk.LEFT, padx=(0, 6))
        add_tooltip(ttk.Button(btns, text="Auto-expose",
                               command=self.cam_auto_expose),
                    "Try a range of exposures, keep the one giving a "
                    "mid-grey image, and fill it in above. Then Apply & "
                    "Lock.").pack(side=tk.LEFT)
        add_tooltip(ttk.Button(btns, text="Auto-WB once",
                               command=self.cam_grey_world),
                    "Grey-world calibrate red/blue balance on the scene in "
                    "view (a few seconds; it pauses the preview itself) and "
                    "fill the fields in; then Apply & Lock. Bench-tuned "
                    "2026-07-24: red 92 / blue 151.").pack(side=tk.LEFT,
                                                          padx=6)
        add_tooltip(ttk.Button(btns, text="Stabilize (pin gain 0)",
                               command=self.cam_stabilize),
                    "The camera's firmware auto-gain can't be switched off "
                    "over USB and drifts the image. This pins gain at 0 "
                    "(where the auto is clamped) and finds an EXPOSURE for a "
                    "mid-grey image — the only genuinely stable combo. Fills "
                    "the fields; then Apply & Lock.").pack(side=tk.LEFT)
        self._cam_build_control_rows()

        # --- preview image ---
        self.cam_view = tk.Label(tab, bg='black', width=80, height=24,
                                 anchor='center',
                                 text="(preview off)", fg=uc.TEXT_ON_DARK)
        self.cam_view.pack(fill='both', expand=True, padx=8, pady=4)
        # The view never shows a stopped preview as if it were live: the
        # PREVIEW OFF splash replaces the placeholder text at once, and
        # opening the tab starts the preview (#375). add='+' because the
        # SLDEA tab binds this event too, for its camera line.
        self._cam_refresh_splash()
        self.notebook.bind('<<NotebookTabChanged>>', self._cam_on_tab_changed,
                           add='+')

        # --- output folder ---
        out = ttk.Frame(tab, padding=(8, 0))
        out.pack(fill='x')
        ttk.Label(out, text="Save to:").pack(side=tk.LEFT)
        default_dir = os.path.join(os.path.expanduser('~'), 'captures')
        self.cam_dir_var = tk.StringVar(value=default_dir)
        add_tooltip(ttk.Entry(out, textvariable=self.cam_dir_var, width=44),
                    "Folder every snapshot/interval/sweep image is saved "
                    "into.").pack(side=tk.LEFT, padx=4)
        # Browse + New folder... (#394), not locked during a capture: the
        # sweep and timed captures take the folder at Start, and the
        # interval capture reads the box at every shot, as it always has.
        btns, self.cam_browse_btn, self.cam_newdir_btn = folder_buttons(
            out, self._cam_browse_dir, self._cam_new_folder, "Save to",
            "the images that follow")
        btns.pack(side=tk.LEFT)
        ttk.Label(out, text="Prefix:").pack(side=tk.LEFT, padx=(10, 0))
        self.cam_prefix_var = tk.StringVar(value='cap')
        add_tooltip(ttk.Entry(out, textvariable=self.cam_prefix_var,
                              width=12),
                    "Start of every saved filename, e.g. cap_0003_1.90V_"
                    "20260720-1030.png").pack(side=tk.LEFT, padx=4)

        # --- interval capture ---
        iv = ttk.LabelFrame(tab, text="Interval capture", padding=8)
        iv.pack(fill='x', padx=8, pady=4)
        ttk.Label(iv, text="Every").pack(side=tk.LEFT)
        self.cam_interval_var = tk.StringVar(value='5')
        add_tooltip(ttk.Entry(iv, textvariable=self.cam_interval_var,
                              width=7),
                    "Seconds between automatic snapshots.").pack(
            side=tk.LEFT, padx=4)
        ttk.Label(iv, text="s,  count (0 = until stopped):").pack(side=tk.LEFT)
        self.cam_count_var = tk.StringVar(value='0')
        add_tooltip(ttk.Entry(iv, textvariable=self.cam_count_var, width=7),
                    "Stop after this many shots; 0 keeps going until you "
                    "press Stop.").pack(side=tk.LEFT, padx=4)
        self.cam_interval_btn = ttk.Button(iv, text="Start interval",
                                           command=self.cam_toggle_interval)
        self.cam_interval_btn.pack(side=tk.LEFT, padx=8)

        # --- stepped (voltage) capture via the signal generator ---
        st = ttk.LabelFrame(
            tab, text="Stepped capture: set CH n to each voltage "
                      "\u2192 wait \u2192 photo", padding=8)
        st.pack(fill='x', padx=8, pady=4)
        ttk.Label(st, text="SG CH").grid(row=0, column=0, sticky='w')
        self.cam_sg_ch = ttk.Combobox(st, width=4, state='readonly', values=['1', '2'])
        self.cam_sg_ch.set('1')
        self.cam_sg_ch.grid(row=0, column=1, padx=2)
        add_tooltip(self.cam_sg_ch,
                    "Signal-generator channel driving the device under the "
                    "camera. Run sweep asks first (Enter = No), quoting the "
                    "output state read from the generator. When the sweep "
                    "ends, is stopped or fails, it sets the channel to 0 V "
                    "and its output OFF (Amplitude: output OFF, then the "
                    "amplitude it had before).")
        ttk.Label(st, text="param").grid(row=0, column=2, sticky='w', padx=(8, 0))
        self.cam_sg_param = ttk.Combobox(st, width=12, state='readonly',
                                         values=['DC offset (V)', 'Amplitude (Vpp)'])
        self.cam_sg_param.set('DC offset (V)')
        self.cam_sg_param.grid(row=0, column=3, padx=2)
        add_tooltip(self.cam_sg_param,
                    "Which setting each level is written to. DC offset = a "
                    "software staircase of steady voltages (most level-vs-"
                    "image experiments); Amplitude = resize the running "
                    "waveform instead.")
        ttk.Label(st, text="start").grid(row=1, column=0, sticky='w')
        self.cam_step_start = tk.StringVar(value='0')
        add_tooltip(ttk.Entry(st, textvariable=self.cam_step_start, width=7),
                    "First level in volts.").grid(row=1, column=1)
        ttk.Label(st, text="stop").grid(row=1, column=2, sticky='w', padx=(8, 0))
        self.cam_step_stop = tk.StringVar(value='5')
        add_tooltip(ttk.Entry(st, textvariable=self.cam_step_stop, width=7),
                    "Last level in volts (included when it lands on a "
                    "step).").grid(row=1, column=3)
        ttk.Label(st, text="step").grid(row=1, column=4, sticky='w', padx=(8, 0))
        self.cam_step_step = tk.StringVar(value='1')
        add_tooltip(ttk.Entry(st, textvariable=self.cam_step_step, width=7),
                    "Increment between levels, e.g. 0.2 -> 0.2, 0.4, 0.6 V. "
                    "Negative steps sweep downward.").grid(row=1, column=5)
        ttk.Label(st, text="dwell s").grid(row=1, column=6, sticky='w', padx=(8, 0))
        self.cam_step_dwell = tk.StringVar(value='1.0')
        add_tooltip(ttk.Entry(st, textvariable=self.cam_step_dwell, width=7),
                    "Settle time in seconds between setting a level and "
                    "taking the photo (0.25 = quarter second).").grid(
            row=1, column=7)
        ttk.Label(st, text="levels").grid(row=2, column=0, sticky='w')
        self.cam_step_levels = tk.StringVar(value='')
        add_tooltip(ttk.Entry(st, textvariable=self.cam_step_levels, width=30),
                    "Optional explicit voltage list, e.g. 0.2, 0.4, 0.9, 1.9 "
                    "-- overrides start/stop/step when filled. Use it for "
                    "uneven spacing or a handful of specific levels.").grid(
            row=2, column=1, columnspan=5, sticky='w', padx=2, pady=(4, 0))
        ttk.Label(st, text="(overrides start/stop/step)",
                  foreground=MUTED).grid(row=2, column=6, columnspan=2,
                                          sticky='w', pady=(4, 0))
        self.cam_seq_focus = tk.BooleanVar(value=True)
        add_tooltip(ttk.Checkbutton(st, text="log focus CSV",
                                    variable=self.cam_seq_focus),
                    "Also write <prefix>_focus.csv: one row per level with "
                    "the image file and its sharpness score.").grid(
            row=0, column=4, columnspan=2, sticky='w', padx=(8, 0))
        self.cam_seq_btn = ttk.Button(st, text="Run sweep", command=self.cam_toggle_sequence)
        self.cam_seq_btn.grid(row=0, column=6, columnspan=2, padx=8)
        add_tooltip(self.cam_seq_btn,
                    "For each level: write it to the chosen channel, wait "
                    "the dwell, save a photo (filename carries the level). "
                    "Click again to stop.")
        self.cam_seq_status = ttk.Label(st, text="", foreground=MUTED)
        self.cam_seq_status.grid(row=3, column=0, columnspan=8, sticky='w', pady=(4, 0))

        # --- waveform-synced timed capture (Approach A) ---
        # Photograph at chosen DELAYS after a t=0 trigger, while the real
        # waveform runs -- for a slow ramp/hold arb where you want the DUT
        # imaged at specific points of the cycle. The delay IS the phase
        # knob (no waveform math, so nothing to bog down the GUI).
        tm = ttk.LabelFrame(
            tab, text="Waveform-synced capture: start \u2192 photo at each "
                      "delay (for slow ramp/hold runs)", padding=8)
        tm.pack(fill='x', padx=8, pady=4)
        ttk.Label(tm, text="t=0").grid(row=0, column=0, sticky='w')
        self.cam_tm_trigger = ttk.Combobox(
            tm, width=22, state='readonly',
            values=['on Start click', 'CH1 burst trigger',
                    'CH2 burst trigger'])
        self.cam_tm_trigger.set('on Start click')
        self.cam_tm_trigger.grid(row=0, column=1, columnspan=3, sticky='w',
                                 padx=2)
        add_tooltip(self.cam_tm_trigger,
                    "How the clock starts. 'on Start click' = the timer "
                    "begins when you press Start -- start your waveform at "
                    "the same moment. 'CHn burst trigger' = the GUI fires "
                    "that channel's manual burst to define t=0 precisely "
                    "(arm the channel in Burst / MAN first).")
        ttk.Label(tm, text="delays (s)").grid(row=1, column=0, sticky='w')
        self.cam_tm_delays = tk.StringVar(value='')
        add_tooltip(ttk.Entry(tm, textvariable=self.cam_tm_delays, width=34),
                    "Explicit list of seconds after t=0 to shoot, e.g. "
                    "150, 300, 450, 600. Overrides the regular schedule "
                    "below. Great for a ramp/hold run: one delay per hold."
                    ).grid(row=1, column=1, columnspan=5, sticky='w', padx=2)
        ttk.Label(tm, text="or every").grid(row=2, column=0, sticky='w')
        self.cam_tm_interval = tk.StringVar(value='1')
        add_tooltip(ttk.Entry(tm, textvariable=self.cam_tm_interval, width=7),
                    "Interval capture: seconds between shots. Set this to "
                    "the waveform period to catch the same phase every "
                    "cycle.").grid(row=2, column=1, sticky='w')
        ttk.Label(tm, text="s,").grid(row=2, column=2, sticky='w')
        self.cam_tm_count = tk.StringVar(value='10')
        add_tooltip(ttk.Entry(tm, textvariable=self.cam_tm_count, width=6),
                    "How many shots in the interval schedule.").grid(
            row=2, column=3, sticky='w')
        ttk.Label(tm, text="shots, first at").grid(row=2, column=4, sticky='w')
        self.cam_tm_start = tk.StringVar(value='0')
        add_tooltip(ttk.Entry(tm, textvariable=self.cam_tm_start, width=6),
                    "Delay of the first shot (s) -- your phase offset into "
                    "the cycle.").grid(row=2, column=5, sticky='w')
        ttk.Label(tm, text="s  = interval capture, synced to t=0").grid(
            row=2, column=6, columnspan=2, sticky='w')
        self.cam_tm_focus = tk.BooleanVar(value=True)
        add_tooltip(ttk.Checkbutton(tm, text="log focus CSV",
                                    variable=self.cam_tm_focus),
                    "Also write <prefix>_timed_focus.csv: one row per shot "
                    "with the delay, file and sharpness score.").grid(
            row=0, column=4, columnspan=2, sticky='w', padx=(8, 0))
        self.cam_tm_btn = ttk.Button(tm, text="Start timed capture",
                                     command=self.cam_toggle_timed)
        self.cam_tm_btn.grid(row=0, column=6, columnspan=2, padx=8)
        add_tooltip(self.cam_tm_btn,
                    "Begin: (optionally fire the burst trigger,) then save a "
                    "photo at each delay. Filenames carry the delay, e.g. "
                    "cap_0002_..._300s.png. Click again to stop.")
        tk.Label(tm, fg=MUTED, justify=tk.LEFT, wraplength=560,
                 text="The ~5 ms exposure is tiny next to a slow waveform, so "
                      "each shot effectively freezes the instant at its "
                      "delay. Alignment is as good as the trigger (a few tens "
                      "of ms) -- fine for multi-second holds.").grid(
            row=3, column=0, columnspan=8, sticky='w', pady=(4, 0))
        self.cam_tm_status = ttk.Label(tm, text="", foreground=MUTED)
        self.cam_tm_status.grid(row=4, column=0, columnspan=8, sticky='w',
                                pady=(2, 0))

        self.cam_refresh_devices()

    def _cam_browse_dir(self):
        # at the folder in the box, or the nearest one above it that
        # exists; an empty box opens at '.', as before (#394)
        browse_folder(self.cam_dir_var, parent=self.root)

    def _cam_new_folder(self):
        self._new_folder_into(self.cam_dir_var, "Save to")

    def cam_refresh_devices(self):
        if 'camera-ctrl' in self._bg_busy:
            # Refused while an adjustment runs, as Read camera is (#425):
            # cam_sync_controls below reads exposure and gain off the
            # camera, which is then shooting a trial, into the boxes a run
            # takes, and a search that failed left that trial there over
            # the unchanged lock. Nothing is re-listed either; the
            # adjustment has the selected camera until it finishes.
            self._cam_status("another camera adjustment is still running; "
                             "press Refresh when it has finished", 'warn')
            return
        # Refresh is the operator asking to look at the cameras again, so
        # a camera held off after a timed-out v4l2-ctl call (see
        # webcam.UNRESPONSIVE_HOLD_S) is asked again now.
        webcam.clear_unresponsive()
        idxs = webcam.list_cameras()
        vals = [str(i) for i in idxs]
        self.cam_combo['values'] = vals
        if vals and not self.cam_index_var.get():
            self.cam_index_var.set(vals[0])
        if vals and getattr(self, '_cam_open_error', None):
            # the splash's "Camera not found" was about the last open;
            # with cameras found again it no longer says what to do
            self._cam_open_error = None
            self._cam_refresh_splash()
        self.cam_sync_controls()
        # The footer now packs before the tabs build, so status_bar exists
        # here in the app; the hasattr tolerates footer-less harnesses.
        if hasattr(self, 'status_bar'):
            self.status_bar.config(
                text=f"Found {len(vals)} camera(s)" if vals else "No cameras found")

    def _cam_open_selected(self):
        """Open (or reopen) the camera at the selected index. Returns the Camera."""
        idx_str = self.cam_index_var.get()
        if not idx_str:
            raise RuntimeError("no camera selected (click Refresh)")
        idx = int(idx_str)
        if self.cam is not None and getattr(self.cam, 'index', None) == idx \
                and self.cam.is_open:
            return self.cam
        if self.cam is not None:
            self.cam.close()
        self.cam = webcam.Camera(idx).open()
        return self.cam

    def _cam_device(self):
        """/dev/videoN for the selected camera, or None."""
        idx = self.cam_index_var.get().strip()
        if not idx.isdigit():
            return None
        device = f"/dev/video{idx}"
        return device if os.path.exists(device) else None

    def cam_sync_controls(self):
        """Read exposure/gain off the camera into the entry boxes."""
        device = self._cam_device()
        if not device or not webcam.v4l2_available():
            return
        exp = webcam.get_control(device, 'exposure_time_absolute')
        gain = webcam.get_control(device, 'gain')
        if exp is not None and hasattr(self, 'cam_exposure'):
            self._set_entry(self.cam_exposure, exp)
        if gain is not None and hasattr(self, 'cam_gain'):
            self._set_entry(self.cam_gain, gain)

    # Friendlier labels/hints for the DFK's knobs (anything unlisted still
    # gets a row -- the panel is built from what the camera reports).
    _CAM_CTRL_HINTS = {
        'exposure_time_absolute': "Exposure time, 100 µs units (20 = 2 ms).",
        'gain': "Sensor gain — amplifies noise too; prefer exposure/light.",
        'brightness': "Black-level lift (offset, not gain).",
        'red_balance': "Red channel gain (WB). Bench grey-world: 92.",
        'blue_balance': "Blue channel gain (WB). Bench grey-world: 151.",
        'white_balance_automatic': "Camera keeps re-balancing colours — "
                                   "leave OFF for stable images.",
        'auto_exposure': "Camera adjusts exposure itself — leave on Manual "
                         "for stable images.",
    }

    def _cam_build_control_rows(self):
        """(Re)build one row per V4L2 control the camera reports: exposure
        and gain in the main view, every other one under Advanced (#400)."""
        main = getattr(self, 'camctl_main', None)
        for holder in (self.camctl_grid, main):
            if holder is not None:
                for w in holder.winfo_children():
                    w.destroy()
        self.camctl_rows = {}
        device = self._cam_device() or '/dev/video0'
        ctrls = webcam.list_controls(device)
        if not ctrls:
            ttk.Label(main if main is not None else self.camctl_grid,
                      foreground=uc.TEXT_ALERT,
                      text="no camera controls detected — plug the camera "
                           "in and press Read camera (under Advanced)"
                      ).grid(sticky='w')
            return
        saved = webcam.load_camera_settings()
        col = row = 0
        for c in ctrls:
            name = c['name']
            if main is not None and name in CAM_MAIN_CONTROLS:
                # exposure first, then gain, whatever order the camera
                # reports them in
                frame = ttk.Frame(main)
                frame.grid(row=0, column=CAM_MAIN_CONTROLS.index(name),
                           sticky='w', padx=(0, 18), pady=2)
                in_main = True
            else:
                frame = ttk.Frame(self.camctl_grid)
                frame.grid(row=row, column=col, sticky='w', padx=(0, 18),
                           pady=2)
                in_main = False
            val = saved.get(name, c['value'])
            if c['type'] == 'bool':
                var = tk.BooleanVar(value=bool(val))
                wdg = ttk.Checkbutton(frame, text=name, variable=var)
                wdg.pack(side=tk.LEFT)
                self.camctl_rows[name] = ('bool', var)
            elif c['type'] == 'menu':
                ttk.Label(frame, text=f"{name}:").pack(side=tk.LEFT)
                labels = [f"{k}: {v}" for k, v in sorted(c['menu'].items())]
                cb = ttk.Combobox(frame, width=22, state='readonly',
                                  values=labels)
                cur = [s for s in labels if s.startswith(f"{val}:")]
                cb.set(cur[0] if cur else (labels[0] if labels else ''))
                cb.pack(side=tk.LEFT, padx=4)
                self.camctl_rows[name] = ('menu', cb)
                wdg = cb
            else:
                ttk.Label(frame, text=f"{name}:").pack(side=tk.LEFT)
                e = ttk.Entry(frame, width=7)
                e.insert(0, str(val if val is not None else 0))
                e.pack(side=tk.LEFT, padx=4)
                ttk.Label(frame, text=f"({c['min']}–{c['max']})",
                          foreground=MUTED).pack(side=tk.LEFT)
                self.camctl_rows[name] = ('int', e)
                wdg = e
                # keep the attributes other code reads (SLDEA, auto-expose)
                if name == 'exposure_time_absolute':
                    self.cam_exposure = e
                elif name == 'gain':
                    self.cam_gain = e
                if in_main:
                    # a value typed in the main view is not locked until
                    # Apply & Lock: say so as it is typed (#400)
                    for seq in ('<KeyRelease>', '<FocusOut>'):
                        e.bind(seq, lambda _ev: self._cam_typed_hint(),
                               add='+')
            hint = self._CAM_CTRL_HINTS.get(name)
            if hint:
                add_tooltip(wdg, hint)
            if in_main:
                continue
            col += 1
            if col == 3:
                col, row = 0, row + 1
        # apply persisted lock from the previous session
        if saved:
            webcam.set_locked(saved)
            self._cam_status(
                f"restored + locked {len(saved)} saved controls", 'busy')

    def _cam_status(self, text, kind='busy'):
        """The camera settings' status line: `kind` 'busy' (muted), 'done'
        or 'warn' (the OK blue and the alert brown). The words carry the
        state."""
        self._cam_hint_on = False
        color = {'done': CAM_STATUS_DONE, 'warn': CAM_STATUS_WARN}.get(
            kind, MUTED)
        try:
            self.cam_sensor_status.config(text=text, foreground=color)
        except (AttributeError, tk.TclError):
            pass

    def _cam_typed_hint(self):
        """Say on the status line when exposure or gain, as typed in the
        main view, differ from the lock (#400). A run takes these boxes and
        the preview the lock, so a value typed and never locked would
        split the two, as on 13_backlight; it is named as it is typed.
        Reads two
        boxes and the lock dict, never the camera; nothing locked is
        nothing to disagree with."""
        lock = dict(webcam.LOCKED_CONTROLS)
        diffs = []
        for name, label in (('exposure_time_absolute', 'exposure'),
                            ('gain', 'gain')):
            row = self.camctl_rows.get(name)
            if row is None or name not in lock:
                continue
            try:
                typed = int(float(row[1].get()))
            except (TypeError, ValueError):
                diffs.append(f"{label} is not a number")
                continue
            if typed != int(lock[name]):
                diffs.append(f"{label} {typed} (locked {int(lock[name])})")
        if diffs:
            self._cam_status("Typed, not locked: " + ", ".join(diffs)
                             + ". Press 🔒 Apply & Lock to lock it, or "
                               "Auto-set camera.", 'warn')
            self._cam_hint_on = True
        elif getattr(self, '_cam_hint_on', False):
            self._cam_status("", 'busy')

    def _cam_toggle_advanced(self):
        """Show or hide Advanced (#400): every control the camera reports
        and the single steps. Collapsed when the tab is built."""
        if self.cam_adv_shown:
            self.cam_adv_frame.pack_forget()
            self.cam_adv_btn.config(text=CAM_ADVANCED_SHOW)
        else:
            self.cam_adv_frame.pack(fill='x', after=self.cam_adv_btn)
            self.cam_adv_btn.config(text=CAM_ADVANCED_HIDE)
        self.cam_adv_shown = not self.cam_adv_shown

    def _cam_fill_rows(self, values):
        """Put `values` ({control: value}) into the panel's rows, each the
        way its kind shows it; controls the panel has no row for are left
        out."""
        for name, val in values.items():
            if name not in self.camctl_rows or val is None:
                continue
            kind, w = self.camctl_rows[name]
            if kind == 'bool':
                w.set(bool(val))
            elif kind == 'menu':
                for s in w['values']:
                    if s.startswith(f"{val}:"):
                        w.set(s)
                        break
            else:
                self._set_entry(w, val)

    def _cam_base_controls(self):
        """What an adjustment shoots its trials under (#400): the panel's
        values when every one reads as a number, else the lock."""
        try:
            return self._cam_collect_controls()
        except (TypeError, ValueError):
            return dict(webcam.LOCKED_CONTROLS)

    @staticmethod
    def _cam_lock_and_save(device, controls):
        """Lock `controls`, stamp them onto `device` and save them for the
        next start -> (stamped, saved_path, save_error). Camera and file
        work only, for a worker thread: Apply & Lock, and Auto-set camera's
        last step. Persistence never sinks the lock itself (bench
        2026-07-24: a root-owned ~/.local/share/scpi_control gave Errno 13
        here).

        A lock that set no control on the camera is no lock (#400 review):
        the previous lock goes back, nothing is saved, and it returns
        (0, None, None) for the caller to report as a failure
        (_cam_nothing_locked). It used to say "locked 0 controls; saved for
        next start", over a lock it had replaced in the app and in the file
        the next start restores."""
        previous = dict(webcam.LOCKED_CONTROLS)
        webcam.set_locked(controls)
        n = webcam.apply_locked(device)
        if not n:
            webcam.set_locked(previous)
            return 0, None, None
        try:
            saved, err = webcam.save_camera_settings(controls), None
        except OSError as e:
            saved, err = None, str(e)
        return n, saved, err

    @staticmethod
    def _cam_put_lock_back(device):
        """Stamp the lock back onto `device` once an adjustment's trials
        are over, for a worker thread: Stabilize and Auto-WB once (#425
        review). Every trial stamps its own controls (webcam.oneshot_rgb),
        and these two lock nothing, so the camera kept the last trial. A
        preview restarted afterwards stamps the lock as it opens, but with
        the preview off nothing did, and Refresh then read that trial into
        the boxes a run takes (exposure 130, gain 0 after a failed
        Stabilize, over a lock of 20 and 44). The lock is the one in place
        before the adjustment, as nothing changes it while one runs. Never
        raises, like Auto-set's put-back on failure: the adjustment's own
        result or error is what the operator sees."""
        try:
            webcam.apply_locked(device)
        except Exception:
            pass

    @staticmethod
    def _cam_nothing_locked(device, controls):
        """Why a lock set no control on the camera, for the status line."""
        if not controls:
            return ("the camera reported no controls, so there was nothing "
                    "to lock. Plug it in and press Read camera (under "
                    "Advanced)")
        return (f"none of the {len(controls)} controls reached the camera "
                f"at {device} (unplugged, or v4l2-ctl refused them?)")

    @staticmethod
    def _cam_saved_words(saved, err):
        """How a lock's save went, for the status line -> (words, kind)."""
        if saved:
            note = (" (fallback location)" if saved ==
                    webcam.CAMERA_SETTINGS_FALLBACK else "")
            return f"saved for next start{note}", 'done'
        return (f"but could NOT save for next start ({err}). Fix "
                f"ownership: mv ~/.local/share/scpi_control{{,.bak}}",
                'warn')

    def _cam_collect_controls(self):
        """Panel -> {name: int}, with the autos forced sane unless the user
        explicitly re-enabled them."""
        out = {}
        for name, (kind, w) in self.camctl_rows.items():
            if kind == 'bool':
                out[name] = 1 if w.get() else 0
            elif kind == 'menu':
                raw = (w.get() or '0').split(':')[0]
                out[name] = int(raw)
            else:
                out[name] = int(float(w.get()))
        return out

    def cam_read_controls(self):
        # guarded too: despite its name it rewrites the LOCK from what it
        # reads, and a run's recorder stamps the lock onto the camera
        # (adversarial review 2026-09-23)
        if self._cam_owned_by_sldea():
            return
        if 'camera-ctrl' in self._bg_busy:
            # ...and while an adjustment runs (#400 review): it would fill
            # the boxes a run takes with the trial values the camera is
            # shooting under, and put the saved lock back over the one Apply
            # & Lock or Auto-set is writing
            self._cam_status("another camera adjustment is still running; "
                             "press Read camera when it has finished",
                             'warn')
            return
        self._cam_build_control_rows()
        device = self._cam_device() or '/dev/video0'
        ctrls = webcam.list_controls(device)
        self._cam_fill_rows({c['name']: c['value'] for c in ctrls})
        self._cam_status("read from camera", 'busy')

    def cam_apply_controls(self):
        """Write EVERY panel value to the camera, lock them for all capture
        paths, and persist them for the next start."""
        if self._cam_owned_by_sldea():
            return
        device = self._cam_device()
        if not device:
            messagebox.showerror("Camera", "Select a camera first.")
            return
        if not webcam.v4l2_available():
            messagebox.showerror(
                "Camera", "v4l2-ctl is not installed.\n\n"
                          "sudo dnf install v4l-utils")
            return
        try:
            controls = self._cam_collect_controls()
        except (TypeError, ValueError) as e:
            messagebox.showerror("Camera", f"Control values must be "
                                           f"numbers: {e}")
            return

        def work():
            return self._cam_lock_and_save(device, controls)

        def done(result, error):
            if error:
                messagebox.showerror("Camera", str(error))
                return
            n, saved, err = result
            if not n:
                why = self._cam_nothing_locked(device, controls)
                self._cam_status(f"Nothing locked: {why}. The previous lock "
                                 "is unchanged.", 'warn')
                messagebox.showerror(
                    "Camera", f"Nothing locked: {why}.\n\nThe previous lock "
                              f"is unchanged.")
                return
            words, kind = self._cam_saved_words(saved, err)
            self._cam_status(f"🔒 locked {n} controls; {words}", kind)
            self.status_bar.config(text=f"Camera: {n} controls locked")

        self._run_bg(work, done, busy='camera-ctrl')

    def cam_auto_set(self):
        """Auto-set camera (#400): the whole setup in one press, in the
        order the steps depend on each other. Gain is pinned at its floor,
        the exposure found for a mid-gray picture at that gain, the white
        balanced on the scene in view (gray world) at that exposure, then
        everything written and locked as Apply & Lock does, saved for the
        next start, and the preview started so the operator sees the
        result, also when it was off before (owner decision 2026-10-08).

        Every trial picture is shot under its own controls, never under the
        lock (webcam.find_exposure, webcam.balance_gray_world), and the lock
        changes only at the last step: a step that fails stops the sequence,
        names the step, and leaves the previous lock and the boxes as they
        were. The boxes and the lock come out equal by construction, so the
        run (which takes the boxes) and the preview (which shows the lock)
        see the same picture. Refused while an SLDEA run holds the camera,
        like every other adjustment; a run start is refused while this
        runs ('camera-ctrl', _sldea_start_conflicts)."""
        if self._cam_owned_by_sldea():
            return
        if 'camera-ctrl' in self._bg_busy:
            # checked before the preview is stopped for nothing
            self._cam_status("another camera adjustment is still running; "
                             "press Auto-set camera when it has finished",
                             'warn')
            return
        device = self._cam_device()
        if not device or not webcam.v4l2_available():
            messagebox.showerror("Camera", "No camera / v4l2-ctl available.")
            return
        try:
            panel = self._cam_collect_controls()
        except (TypeError, ValueError) as e:
            messagebox.showerror("Camera", f"Control values must be "
                                           f"numbers: {e}")
            return
        previous = dict(webcam.LOCKED_CONTROLS)
        balance = 'red_balance' in panel and 'blue_balance' in panel
        was_previewing = self.cam_previewing
        self.cam_stop_preview()
        if self.cam is not None:
            try:
                self.cam.close()
            except Exception:
                pass
            self.cam = None
        self._cam_status("Auto-set: preview stopped, gain pinned at "
                         f"{webcam.GAIN_FLOOR}...", 'busy')

        def say(text):
            # progress from the worker, shown on the Tk thread
            try:
                self.root.after(0, lambda: self._cam_status(text, 'busy'))
            except Exception:
                pass

        def work():
            step = 'opening the camera'
            try:
                m = re.search(r'(\d+)$', device)
                spec = webcam.resolve_camera(int(m.group(1)) if m else 0)
                step = 'finding the exposure'
                say("Auto-set 1/3: finding the exposure for a mid-gray "
                    f"picture at gain {webcam.GAIN_FLOOR}...")
                found = webcam.find_exposure(spec, panel)
                if found is None:
                    raise RuntimeError("no trial exposure gave a picture "
                                       "(camera busy or unplugged?)")
                exp, mean = found
                locked = webcam.exposure_trial(panel, exp)
                gray = None
                if balance:
                    step = 'balancing the white'
                    say(f"Auto-set 2/3: exposure {exp}; balancing the "
                        "white on the scene in view...")
                    gray = webcam.balance_gray_world(
                        spec, locked, red=panel.get('red_balance'),
                        blue=panel.get('blue_balance'))
                    locked.update(red_balance=gray[1], blue_balance=gray[2])
                step = 'locking'
                say("Auto-set 3/3: writing and locking...")
                n, saved, err = self._cam_lock_and_save(device, locked)
                if not n:
                    raise RuntimeError(
                        self._cam_nothing_locked(device, locked))
            except Exception as e:
                # nothing new stays locked: the previous lock goes back in
                # the dict and onto the device
                try:
                    webcam.set_locked(previous)
                    webcam.apply_locked(device)
                except Exception:
                    pass
                raise RuntimeError(f"stopped while {step}: {e}") from e
            return {'controls': locked, 'exposure': exp, 'mean': mean,
                    'gray': gray, 'n': n, 'saved': saved, 'save_err': err}

        def done(result, error):
            try:
                if error:
                    self._cam_status(f"Auto-set {error}. The previous lock "
                                     "is unchanged.", 'warn')
                    messagebox.showerror(
                        "Auto-set camera",
                        f"Auto-set {error}.\n\nThe previous lock is "
                        f"unchanged.")
                    return
                c = result['controls']
                self._cam_fill_rows(c)
                words, kind = self._cam_saved_words(result['saved'],
                                                    result['save_err'])
                if result['gray'] is not None:
                    white = (f"red {c['red_balance']}, blue "
                             f"{c['blue_balance']}")
                else:
                    white = "white balance not set (the camera reports no "\
                            "red or blue balance)"
                self._cam_status(
                    f"🔒 locked: exposure {c['exposure_time_absolute']}, "
                    f"gain {c['gain']}, {white} (picture mean "
                    f"{result['mean']:.0f}); {words}", kind)
                self.status_bar.config(
                    text=f"Camera: auto-set, {result['n']} controls locked")
            finally:
                if error is None and not (CAM_STOP_PREVIEW_ON_TAB_LEAVE
                                          and not self._cam_tab_selected()):
                    # the result on screen, even when the preview was off
                    # before (owner decision 2026-10-08). cam_start_preview
                    # refuses while an SLDEA run holds the camera. A failed
                    # Auto-set, or one finished after the operator left the
                    # tab, restores the preview as any adjustment does.
                    self.cam_start_preview()
                else:
                    self._cam_after_adjustment(was_previewing)
                refresh = getattr(self, '_sldea_cam_line_refresh', None)
                if refresh is not None and hasattr(self, 'sldea_cam_line'):
                    try:
                        refresh()
                    except Exception:
                        pass

        self._run_bg(work, done, busy='camera-ctrl')

    def cam_stabilize(self):
        """Pin gain at its floor (defeats the firmware auto-gain) and search
        exposure for a mid-grey image -- the only combo that holds still."""
        if self._cam_owned_by_sldea():
            return
        device = self._cam_device()
        if not device or not webcam.v4l2_available():
            messagebox.showerror("Camera", "No camera / v4l2-ctl available.")
            return
        was_previewing = self.cam_previewing
        self.cam_stop_preview()
        if self.cam is not None:
            try:
                self.cam.close()
            except Exception:
                pass
            self.cam = None
        # the trials are shot under the panel's values, not the lock, so
        # the search sees the scene (#400). It is Auto-set's own search,
        # judged on the green channel (owner decision 2026-10-08: one
        # search, so the two can never pick different exposures).
        base = self._cam_base_controls()
        self._cam_status("stabilizing (pinning gain)…", 'busy')

        def work():
            m = re.search(r'(\d+)$', device)
            spec = webcam.resolve_camera(int(m.group(1)) if m else 0)
            try:
                found = webcam.find_exposure(spec, base)
            finally:
                self._cam_put_lock_back(device)
            if found is None:
                return None
            exp, mean = found
            return exp, webcam.GAIN_FLOOR, mean

        def done(best, error):
            try:
                if error or not best:
                    self._cam_status("stabilize failed", 'warn')
                    if error:
                        messagebox.showerror("Stabilize", str(error))
                    return
                exp, gain, mean = best
                for name, val in (('gain', gain),
                                  ('exposure_time_absolute', exp)):
                    if name in self.camctl_rows:
                        self._set_entry(self.camctl_rows[name][1], val)
                self._cam_status(
                    f"gain {gain} / exposure {exp} (mean {mean:.0f}); now "
                    "Apply & Lock", 'done')
            finally:
                self._cam_after_adjustment(was_previewing)

        self._run_bg(work, done, busy='camera-ctrl')

    def cam_grey_world(self):
        """One-shot grey-world WB: tune red/blue_balance on the CURRENT
        scene until the channel means match, then fill the boxes. It locks
        nothing (Apply & Lock does), and puts the lock back on the camera
        once its trials are over (#425)."""
        if self._cam_owned_by_sldea():
            return
        device = self._cam_device()
        if not device or not webcam.v4l2_available():
            messagebox.showerror("Camera", "No camera / v4l2-ctl available.")
            return
        was_previewing = self.cam_previewing
        self.cam_stop_preview()
        if self.cam is not None:
            try:
                self.cam.close()
            except Exception:
                pass
            self.cam = None
        # the trials are shot under the panel's values, not the lock, so
        # each one shows its own balance (#400)
        base = self._cam_base_controls()
        self._cam_status("grey-world balancing…", 'busy')

        def work():
            m = re.search(r'(\d+)$', device)
            spec = webcam.resolve_camera(int(m.group(1)) if m else 0)
            try:
                return webcam.balance_gray_world(
                    spec, base, red=base.get('red_balance'),
                    blue=base.get('blue_balance'))
            finally:
                self._cam_put_lock_back(device)

        def done(best, error):
            try:
                if error:
                    self._cam_status("grey-world failed", 'warn')
                    messagebox.showerror("Auto-WB", str(error))
                    return
                err, rb, bb = best
                self._cam_fill_rows({'red_balance': rb, 'blue_balance': bb,
                                     'white_balance_automatic': 0})
                self._cam_status(
                    f"grey-world: red {rb} / blue {bb} (err {err:.2f}); "
                    "now Apply & Lock", 'done')
            finally:
                self._cam_after_adjustment(was_previewing)

        self._run_bg(work, done, busy='camera-ctrl')

    def cam_auto_expose(self):
        """Search for a usable exposure (the camera's own AE stays black)."""
        if self._cam_owned_by_sldea():
            return
        device = self._cam_device()
        if not device or not webcam.v4l2_available():
            messagebox.showerror("Camera", "No camera / v4l2-ctl available.")
            return
        try:
            fourcc = webcam.bayer_format(device)
        except webcam.CameraUnresponsive as e:
            messagebox.showerror("Auto-expose", str(e))
            return
        if not fourcc:
            messagebox.showinfo(
                "Auto-expose",
                "This camera is not a raw-Bayer device, so it is driven by "
                "OpenCV and exposes its own automatic exposure.")
            return
        was_previewing = self.cam_previewing
        # The search must OWN the device. Stopping the preview tick is not
        # enough: the streaming backend keeps /dev/videoN busy, every probe
        # grab then fails with EBUSY, and the search reported "found
        # nothing" while the preview made it look like it was still looking
        # (user report 2026-07-20).
        self.cam_stop_preview()
        if self.cam is not None:
            try:
                self.cam.close()
            except Exception:
                pass
            self.cam = None
        self._cam_status("auto exposure is checking...", 'busy')

        def work():
            size = webcam.choose_size(webcam.parse_frame_sizes(
                webcam._v4l2('--list-formats-ext', device=device), fourcc))
            w, h = size or (640, 480)
            return webcam.auto_exposure(device, fourcc, w, h)

        def done(result, error):
            try:
                if error:
                    self._cam_status("auto-expose failed", 'warn')
                    messagebox.showerror("Auto-expose", str(error))
                    return
                exp, mean = result
                if exp is None:
                    self._cam_status(
                        "auto-expose could not settle -- check lens cap"
                        " / lighting, or set exposure by hand", 'warn')
                else:
                    self._set_entry(self.cam_exposure, exp)
                    self.cam_sync_controls()
                    self._cam_status(
                        f"exposure {exp} (mean level {mean:.0f})", 'busy')
            finally:
                self._cam_after_adjustment(was_previewing)

        self._run_bg(work, done, busy='camera-ctrl')

    def cam_toggle_preview(self):
        if self.cam_previewing:
            self.cam_stop_preview()
            # the operator's own Stop: nothing starts the preview again by
            # itself on this visit (#393)
            self._cam_resume_pending = False
        else:
            self.cam_start_preview()

    def cam_start_preview(self):
        """Start Preview: the button's path, and the one other code uses to
        restart a preview it paused. It explains a refusal or a failed open
        in a dialog; the tab-click start is _cam_start_preview_quiet."""
        if self._cam_owned_by_sldea():
            self._cam_refresh_splash()
            return
        # this try settles any quiet start that was owed (#393): a failed
        # open is shown in the dialog below and not tried again quietly
        self._cam_resume_pending = False
        try:
            self._cam_open_selected()
        except Exception as e:
            self._cam_open_error = str(e) or type(e).__name__
            self._cam_refresh_splash()
            messagebox.showerror("Webcam", f"Could not open camera:\n{e}")
            return
        self._cam_begin_preview()

    def _cam_start_preview_quiet(self):
        """Start the preview without ever opening a dialog (#375); True if
        it started. Used when the Webcam tab is opened, which happens far
        too often for a refusal box, and once more when whatever held that
        start off clears (#393). What would have refused it (an SLDEA run,
        a timed or stepped capture, a camera adjustment, a dialog) or why
        the camera did not open goes into the PREVIEW OFF splash instead."""
        if self.cam_previewing:
            return True
        if self._cam_autostart_blocker() is not None:
            # still owed: the reason watch starts it once this clears
            self._cam_resume_pending = True
            self._cam_refresh_splash()
            return False
        # the one try that was owed (#393): an open that fails below is not
        # tried again until the next visit or the next hold-off
        self._cam_resume_pending = False
        try:
            self._cam_open_selected()
        except Exception as e:
            self._cam_open_error = str(e) or type(e).__name__
            self._cam_refresh_splash()
            return False
        self._cam_begin_preview()
        return True

    def _cam_begin_preview(self):
        """The camera is open: start the preview tick (both start paths)."""
        if self.cam_preview_job is not None:
            # never two tick chains on one camera
            try:
                self.root.after_cancel(self.cam_preview_job)
            except Exception:
                pass
            self.cam_preview_job = None
        self._cam_open_error = None
        self._cam_good_at = time.monotonic()
        self.cam_previewing = True
        self.cam_preview_btn.config(text="Stop Preview")
        self._cam_preview_tick()

    def cam_stop_preview(self):
        was_live = self.cam_previewing
        self.cam_previewing = False
        if self.cam_preview_job is not None:
            try:
                self.root.after_cancel(self.cam_preview_job)
            except Exception:
                pass
            self.cam_preview_job = None
        if hasattr(self, 'cam_preview_btn'):
            self.cam_preview_btn.config(text="Start Preview")
        # A live preview stopped on the shown tab by whatever takes the
        # camera (a capture, an adjustment, an SLDEA run start) is owed one
        # quiet start once that ends (#393). The Stop Preview button and
        # leaving the tab cancel it.
        if was_live and self._cam_tab_selected():
            self._cam_resume_pending = True
        # A stopped preview must not look live (#375): the splash goes over
        # the last frame. Queued rather than drawn here, because every
        # caller that stops the preview to take the camera (a capture, an
        # adjustment, an SLDEA run) records that it has it only after this
        # returns, and the splash should name it.
        self._cam_queue_splash()

    def _cam_preview_tick(self):
        if not self.cam_previewing or self.cam is None:
            return
        frame = self.cam.read_rgb(timeout=CAM_PREVIEW_READ_WAIT_S)
        if frame is not None:
            self.cam_last_frame = frame
            self.cam_last_frame_at = datetime.now()
            self._cam_good_at = time.monotonic()
            self._cam_show(frame)
        elif (time.monotonic() - getattr(self, '_cam_good_at',
                                         time.monotonic())
              >= CAM_NO_FRAME_S):
            # #48's dead camera: an unplugged camera returns no frames, and
            # the view kept its last image as if it were live. Drawn once
            # (the splash key matches after that); the next frame clears it.
            self._cam_render_splash(CAM_SPLASH_NO_FRAME, CAM_NO_FRAME_REASON)
        # Re-assert the lock a few times a second: the DFK's residual
        # gain-auto creeps DURING a stream (bench: gain 44->36 over 45 s),
        # and stamping only on stream-open can't catch that. ~1 Hz is cheap
        # (one v4l2-ctl set) and pins every locked knob live.
        self._cam_relock_ctr = getattr(self, '_cam_relock_ctr', 0) + 1
        if self._cam_relock_ctr % 20 == 0:
            self._cam_relock_async()
        # ~20 fps; light enough for a lab tool
        self.cam_preview_job = self.root.after(50, self._cam_preview_tick)

    def _cam_relock_async(self):
        """The preview's re-stamp of the lock, on a daemon thread, one at a
        time. It ran on the Tk thread: two v4l2-ctl calls per control, and
        on a camera that has stopped answering each waited out its 10 s
        timeout, so the window froze for a dozen of them. Gain is skipped:
        the firmware AGC overrides it anyway and re-writing it every second
        only flickers (gain is pinned at Apply time). The stamp stops at
        the first control after the preview stops (stamp_controls'
        keep_going), so a run or capture taking the camera is not
        re-stamped behind its back."""
        if getattr(self, '_cam_relock_busy', False):
            return
        dev = self._cam_device()
        if not dev:
            return
        self._cam_relock_busy = True

        def work():
            try:
                webcam.apply_locked(
                    dev, exclude={'gain'},
                    keep_going=lambda: bool(self.cam_previewing))
            except Exception:
                pass
            finally:
                self._cam_relock_busy = False
        try:
            threading.Thread(target=work, daemon=True,
                             name='cam-preview-relock').start()
        except Exception:
            self._cam_relock_busy = False

    def _cam_show(self, rgb):
        """Render an RGB numpy frame into the preview label (with optional
        focus-score overlay)."""
        from PIL import Image, ImageTk
        img = Image.fromarray(rgb)
        # Fit the width of the view, but use a FIXED height budget: the
        # label sizes itself to whatever image we put in it, so deriving the
        # height from the label collapses the preview to a thin strip once
        # the tab became scrollable (the canvas grants no spare height).
        maxw = max(self.cam_view.winfo_width() - 4, 320)
        img.thumbnail((maxw, PREVIEW_MAX_HEIGHT))
        if self.cam_focus_var.get():
            # The circle is the central "area of interest" the focus score
            # is weighted over; the score is printed top-left (higher =
            # sharper). On by default, drawn large (#400).
            try:
                score = webcam.focus_score(rgb)
            except Exception:
                score = None
            try:
                draw_focus_overlay(img, score)
            except Exception:
                pass
        photo = ImageTk.PhotoImage(img)
        # width/height on a Label are TEXT units while it shows text but
        # PIXELS once it shows an image -- the placeholder's height=24 was
        # therefore pinning the live preview to a 24 px strip. Zero means
        # "size to the image".
        self.cam_view.config(image=photo, text='', width=0, height=0)
        self.cam_photo = photo            # keep a ref
        self.cam_splash = None            # live frames: no splash on screen
        self._cam_splash_key = None

    # ---- tab-click start + the PREVIEW OFF splash (#375) -----------------
    def _cam_tab_selected(self):
        """True while the Webcam tab is the one on screen."""
        tab = getattr(self, '_cam_tab', None)
        if tab is None:
            return False
        try:
            return self.notebook.select() == str(tab)
        except tk.TclError:
            return False

    def _cam_on_tab_changed(self, _event=None):
        """<<NotebookTabChanged>>: opening the Webcam tab starts the
        preview (quietly, after the tab has painted its splash), or, while
        something holds it off, once that clears (#393); leaving it stops
        the preview when CAM_STOP_PREVIEW_ON_TAB_LEAVE says so."""
        if self._cam_tab_selected():
            if self.cam_previewing:
                return
            if CAM_AUTOSTART_ON_TAB:
                # this visit is owed one quiet start: now, or when the
                # reason watch sees what holds it off clear
                self._cam_resume_pending = True
                self._cam_resume_if_clear()
            self._cam_refresh_splash()
            return
        job = getattr(self, '_cam_autostart_job', None)
        if job is not None:
            self._cam_autostart_job = None
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
        # a start owed to this visit goes with it; the next visit is owed
        # its own (#393)
        self._cam_resume_pending = False
        # Interval capture saves frames from the preview, so it keeps it.
        if (CAM_STOP_PREVIEW_ON_TAB_LEAVE and self.cam_previewing
                and self.cam_interval_job is None):
            self.cam_stop_preview()

    def _cam_autostart(self):
        self._cam_autostart_job = None
        if self.cam_previewing or not self._cam_tab_selected():
            return
        self._cam_start_preview_quiet()

    def _cam_resume_if_clear(self):
        """Schedule the quiet start that is owed, once nothing holds it
        off (#393). True if it was scheduled.

        A start is owed (_cam_resume_pending) when the tab is opened, when
        a quiet start finds something holding it off, and when whatever
        takes the camera stops a live preview on the shown tab: a capture,
        an adjustment, an SLDEA run start. Stop Preview, leaving the tab
        and every start that is tried clear it. So each hold-off that ends
        gets one try, an open that fails is not tried again in a loop, and
        an operator's Stop stays stopped. Called when the tab is opened
        and by the reason watch. It does nothing while
        _cam_autostart_blocker names a reason: an SLDEA run or its
        recorder, a dialog holding the grab, a capture, an adjustment."""
        if (not getattr(self, '_cam_resume_pending', False)
                or not CAM_AUTOSTART_ON_TAB or self.cam_previewing
                or getattr(self, '_cam_autostart_job', None) is not None
                or not self._cam_tab_selected()
                or self._cam_autostart_blocker() is not None):
            return False
        self._cam_resume_pending = False
        # scheduled like the tab-click start, so the splash says "Opening
        # the camera..." first; _cam_autostart checks the blocker again
        self._cam_autostart_job = self.root.after(
            CAM_AUTOSTART_DELAY_MS, self._cam_autostart)
        return True

    def _cam_after_adjustment(self, was_previewing):
        """After Auto-set camera, Stabilize, Auto-WB once or Auto-expose:
        restart the preview the adjustment paused, as before, unless the
        operator has left the tab meanwhile. There the leave-tab rule would
        have stopped it, and opening the tab starts it again."""
        if was_previewing and not (CAM_STOP_PREVIEW_ON_TAB_LEAVE
                                   and not self._cam_tab_selected()):
            self.cam_start_preview()
        else:
            self._cam_refresh_splash()

    def _cam_sldea_holds_camera(self):
        """_cam_owned_by_sldea's test, without its dialog: an SLDEA run is
        going, its start path has freed the camera for it (#393), or its
        video recorder is still letting go of the camera. Keep the two in
        step (tests/test_webcam_autostart.py checks)."""
        if (getattr(self, '_sldea_running', False)
                or getattr(self, '_sldea_starting', False)):
            return True
        rec = getattr(self, '_sldea_recorder', None)
        return rec is not None and rec.reader_alive()

    def _cam_autostart_blocker(self):
        """Why opening the tab must not start the preview now, or None.
        Reads flags only: no dialog, no camera I/O."""
        if self._cam_sldea_holds_camera():
            return CAM_OFF_SLDEA
        # A modal dialog holds the pointer grab. The SLDEA camera pre-flight
        # is one: sldea_run has already closed the preview's camera for the
        # run, and _sldea_running is not set until the operator presses
        # Start (_sldea_starting now covers that stretch as well). A grab
        # does not stop the keyboard reaching the notebook, so the tab can
        # still be opened, and an auto-start there would hand the run a
        # camera the preview holds.
        # The grab is asked for by its Tcl name. tkinter's grab_current()
        # looks the window up among the widgets tkinter made, and raises
        # KeyError for one Tk made itself (a message box or the folder
        # chooser on X11, a combobox dropdown anywhere), which killed the
        # reason watch (#393).
        try:
            if str(self.root.tk.call('grab', 'current', self.root._w)):
                return CAM_OFF_DIALOG
        except tk.TclError:
            pass
        # A timed or stepped capture's one-shot grabs need the device free;
        # its worker can still be finishing a step after Stop.
        if self.cam_seq_running or self._cam_worker_alive():
            return (CAM_OFF_SWEEP if self._cam_seq_kind == 'sweep'
                    else CAM_OFF_TIMED)
        # Auto-set camera, Stabilize, Auto-WB once and Auto-expose grab
        # one-shot frames too
        if 'camera-ctrl' in getattr(self, '_bg_busy', ()):
            return CAM_OFF_ADJUSTING
        return None

    def _cam_off_reason(self):
        """The splash's reason line for a stopped preview, from state."""
        blocker = self._cam_autostart_blocker()
        if blocker is not None:
            return blocker
        if getattr(self, '_cam_autostart_job', None) is not None:
            return CAM_OFF_OPENING
        err = getattr(self, '_cam_open_error', None)
        if err:
            return CAM_OFF_NOT_FOUND.format(err)
        return CAM_OFF_CLICK

    def _cam_queue_splash(self):
        """Draw the splash once the current Tk callback has finished."""
        if (not hasattr(self, 'cam_view')
                or getattr(self, '_cam_splash_idle', None) is not None):
            return
        try:
            self._cam_splash_idle = self.root.after_idle(
                self._cam_refresh_splash)
        except tk.TclError:
            self._cam_splash_idle = None      # the window is closing

    def _cam_refresh_splash(self):
        """While the preview is off, show PREVIEW OFF with the reason that
        holds now. Redraws only when something it shows has changed."""
        self._cam_splash_idle = None
        if not hasattr(self, 'cam_view') or self.cam_previewing:
            return
        self._cam_render_splash(CAM_SPLASH_OFF, self._cam_off_reason())
        self._cam_arm_splash_watch()

    def _cam_arm_splash_watch(self):
        """Keep the reason current while the tab shows it: an SLDEA run, a
        capture or an adjustment that ends changes it, with no event here.
        When that end clears the way, the watch also runs the quiet start
        that is owed, once (#393)."""
        if (getattr(self, '_cam_watch_job', None) is not None
                or not self._cam_tab_selected()):
            return
        try:
            self._cam_watch_job = self.root.after(CAM_SPLASH_POLL_MS,
                                                  self._cam_splash_watch)
        except tk.TclError:
            self._cam_watch_job = None

    def _cam_splash_watch(self):
        self._cam_watch_job = None
        if self.cam_previewing or not self._cam_tab_selected():
            return
        self._cam_resume_if_clear()
        self._cam_refresh_splash()            # re-arms the watch

    def _cam_view_avail(self):
        """Pixels an image may take in cam_view without the label asking
        for more room: its width less border, highlight and padding. The
        tab's body widens to whatever its children ask for (#225), so a
        splash drawn wider would grow the label on every redraw, and the
        watch redraws whenever this width changes."""
        v = self.cam_view
        w = v.winfo_width()
        if w <= 1:
            return CAM_SPLASH_W                 # not laid out yet
        inset = 0
        for opt in ('borderwidth', 'highlightthickness', 'padx'):
            try:
                inset += 2 * int(v.winfo_pixels(v.cget(opt)))
            except (tk.TclError, ValueError):
                pass
        return max(160, w - inset)

    def _cam_render_splash(self, headline, reason):
        """Draw `headline` and `reason` into cam_view the way _cam_show draws
        a frame, so its label-sizing fix holds: over the last frame, dimmed
        and stamped with the time it was taken, or on black with no frame
        yet. Skipped when the same splash is already on screen."""
        frame = self.cam_last_frame
        at = getattr(self, 'cam_last_frame_at', None)
        try:
            avail = self._cam_view_avail()
        except tk.TclError:
            return                              # the window is closing
        key = (headline, reason, id(frame) if frame is not None else None,
               at, avail)
        if key == getattr(self, '_cam_splash_key', None):
            return
        stamp = None
        try:
            from PIL import Image, ImageEnhance, ImageTk
            if frame is not None:
                img = Image.fromarray(frame).convert('RGB')
                img.thumbnail((avail, PREVIEW_MAX_HEIGHT))
                img = ImageEnhance.Brightness(img).enhance(CAM_SPLASH_DIM)
                stamp = ("Last frame taken " + at.strftime('%H:%M:%S')
                         if at is not None else "Last frame")
            else:
                w = min(CAM_SPLASH_W, avail)
                img = Image.new('RGB', (w, min(PREVIEW_MAX_HEIGHT,
                                               (w * 3 + 2) // 4)))
            img = draw_preview_splash(img, headline, reason, stamp)
            photo = ImageTk.PhotoImage(img)
            self.cam_view.config(image=photo, text='', width=0, height=0)
            self.cam_photo = photo
            self.cam_splash_img = img
        except tk.TclError:
            return                              # the window is closing
        except Exception:
            # PIL could not draw it: say the same in the label's own text
            try:
                self.cam_view.config(image='', text=f"{headline}\n{reason}",
                                     fg='white', width=0, height=0,
                                     font=('TkDefaultFont', 16, 'bold'))
            except tk.TclError:
                return
            self.cam_photo = self.cam_splash_img = None
        self.cam_splash = (headline, reason, stamp)
        self._cam_splash_key = key

    def _cam_save_frame(self, frame, value=None, unit='V',
                        folder=None, prefix=None):
        """Save a frame to the output folder; returns the path or None.

        folder/prefix may be passed in (captured on the main thread) so a
        worker thread never reads a Tk StringVar -- that raises "main thread
        is not in main loop". Main-thread callers can omit them.
        """
        import cv2
        if folder is None:
            folder = self.cam_dir_var.get().strip() or '.'
        if prefix is None:
            prefix = self.cam_prefix_var.get().strip() or 'cap'
        fname = webcam.capture_filename(prefix,
                                        self.cam_capture_index, value=value,
                                        unit=unit, ts=datetime.now())
        path = os.path.join(folder, fname)
        os.makedirs(folder, exist_ok=True)
        bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        if cv2.imwrite(path, bgr):
            self.cam_capture_index += 1
            return path
        return None

    def cam_snapshot(self):
        frame = self.cam_last_frame
        if frame is None and self.cam is not None:
            frame = self.cam.read_rgb()
        if frame is None:
            messagebox.showerror("Webcam", "No frame to save (start preview first)")
            return
        path = self._cam_save_frame(frame)
        self.status_bar.config(text=f"Saved {path}" if path else "Save failed")

    # ---- interval capture (main-thread timer, uses the preview stream) ----
    def cam_toggle_interval(self):
        if self.cam_interval_job is not None:
            self._cam_stop_interval()
        else:
            self._cam_start_interval()

    def _cam_start_interval(self):
        if self._cam_owned_by_sldea():
            return
        try:
            interval = float(self.cam_interval_var.get())
            count = int(self.cam_count_var.get())
            if interval <= 0:
                raise ValueError("interval must be > 0")
        except ValueError as e:
            messagebox.showerror("Interval capture", str(e))
            return
        if not self.cam_previewing:
            self.cam_start_preview()
        self._cam_interval_remaining = count if count > 0 else -1
        self.cam_interval_btn.config(text="Stop interval")
        self.status_bar.config(text="Interval capture running")
        self._cam_interval_tick(int(interval * 1000))

    # ---- waveform-synced timed capture (Approach A) ---------------------
    def cam_toggle_timed(self):
        if self.cam_seq_running:
            self.cam_seq_running = False
            self.cam_tm_status.config(text="Stopping\u2026", foreground=uc.TEXT_ALERT)
        else:
            self._cam_start_timed()

    def _cam_start_timed(self):
        if self._cam_owned_by_sldea():
            return
        if self.cam_seq_running:
            messagebox.showinfo("Timed capture",
                                "A capture is already running -- stop it first.")
            return
        if self._cam_worker_alive():       # one worker at a time
            messagebox.showinfo("Timed capture",
                                "The last capture is still stopping -- it "
                                "finishes the step it was on first. Try "
                                "again in a moment.")
            return
        try:
            delays = webcam.timed_delays(
                explicit=self.cam_tm_delays.get(),
                start=self.cam_tm_start.get(),
                interval=self.cam_tm_interval.get(),
                count=self.cam_tm_count.get())
        except ValueError as e:
            messagebox.showerror("Timed capture", str(e))
            return
        if not delays:
            messagebox.showerror("Timed capture", "No capture times given.")
            return

        trig = self.cam_tm_trigger.get()
        trigger_ch = None
        if trig.startswith('CH'):
            trigger_ch = int(trig[2])
            if not self.sg:
                messagebox.showerror(
                    "Timed capture",
                    "Signal generator not connected, so the burst trigger "
                    "can't fire. Pick 'on Start click' instead.")
                return
        # A burst trigger on the Signal Gen tab sweep's channel (#65)
        if trigger_ch is not None and self._sg_sweep_locked(trigger_ch):
            return
        idx = self.cam_index_var.get().strip()
        if not idx.isdigit():
            messagebox.showerror("Timed capture", "Select a camera first.")
            return
        # One-shot capture needs the device FREE (no preview stream open),
        # and gives a fresh, frame-aligned frame at each delay instead of a
        # stale one from a lazily-drained stream.
        self.cam_stop_preview()
        if self.cam is not None:
            try:
                self.cam.close()
            except Exception:
                pass
            self.cam = None
        # A camera on hold raises CameraUnresponsive here, on the Tk thread:
        # say why and stop. The preview stopped above is owed its quiet
        # start (cam_stop_preview), which the reason watch makes once the
        # box closes (#506 review: it ended in a bare traceback).
        try:
            spec = webcam.resolve_camera(int(idx))
        except webcam.CameraUnresponsive as e:
            messagebox.showerror("Timed capture", str(e))
            return

        csv_path = None
        if self.cam_tm_focus.get():
            csv_path = os.path.join(
                self.cam_dir_var.get().strip() or '.',
                f"{self.cam_prefix_var.get().strip() or 'cap'}_timed_focus.csv")

        self.cam_seq_running = True
        self._cam_seq_gen = object()   # Stop→Start must not revive old worker
        self._cam_seq_kind, self._cam_seq_ch = 'timed', None
        self._cam_active_btn = self.cam_tm_btn
        self._cam_active_idle = "Start timed capture"
        self._cam_active_status = self.cam_tm_status
        self.cam_tm_btn.config(text="Stop")
        total = delays[-1]
        self.cam_tm_status.config(
            text=f"Running: {len(delays)} shots over {total:g} s\u2026",
            foreground='black')
        while not self.cam_seq_queue.empty():
            try:
                self.cam_seq_queue.get_nowait()
            except queue.Empty:
                break
        save_dir = self.cam_dir_var.get().strip() or '.'
        save_prefix = self.cam_prefix_var.get().strip() or 'cap'
        self.cam_seq_thread = threading.Thread(
            target=self._cam_timed_worker,
            args=(trigger_ch, delays, csv_path, save_dir, save_prefix, spec),
            daemon=True)
        self.cam_seq_thread.start()
        self.root.after(50, self._drain_cam_queue)

    def _cam_timed_worker(self, trigger_ch, delays, csv_path,
                          save_dir, save_prefix, spec):
        """Fire the camera at each delay after a t=0 trigger. No waveform
        math -- the delay list is the phase schedule (Approach A)."""
        tok = getattr(self, '_cam_seq_gen', None)
        alive = lambda: self.cam_seq_running and self._cam_seq_gen is tok
        rows = []
        try:
            if trigger_ch is not None:
                # the stepped sweep's rule: never write a LIVE run's channel
                if getattr(self, '_sldea_live_ch', None) == trigger_ch:
                    self.cam_seq_queue.put((
                        'error', f"SG CH{trigger_ch} is driving the Trek in "
                                 f"a LIVE SLDEA run — burst trigger not "
                                 f"fired"))
                    return
                self.sg.burst_trigger(trigger_ch)
            t0 = time.monotonic()
            for n, d in enumerate(delays):
                target = t0 + d
                # sleep in small slices so Stop stays responsive over a long
                # run (delays can be many minutes apart)
                while alive() and time.monotonic() < target:
                    time.sleep(min(0.05, max(0, target - time.monotonic())))
                if not alive():
                    break
                frame = webcam.oneshot_rgb(spec)
                path, score = None, None
                if frame is not None:
                    path = self._cam_save_frame(
                        frame, value=d, unit='s',
                        folder=save_dir, prefix=save_prefix)
                    if csv_path is not None:
                        try:
                            score = webcam.focus_score(frame)
                        except Exception:
                            score = None
                        rows.append((d, os.path.basename(path or ''), score))
                self.cam_seq_queue.put(
                    ('step', n + 1, len(delays), f"t={d:g} s", path, score))
        except Exception as e:
            self.cam_seq_queue.put(('error', str(e)))
            return
        if csv_path and rows:
            try:
                with open(csv_path, 'w', newline='') as f:
                    w = csv.writer(f)
                    w.writerow(['delay_s', 'file', 'focus_score'])
                    w.writerows(rows)
            except Exception:
                pass
        self.cam_seq_queue.put(('done', len(delays), csv_path))

    def _cam_stop_interval(self):
        if self.cam_interval_job is not None:
            try:
                self.root.after_cancel(self.cam_interval_job)
            except Exception:
                pass
            self.cam_interval_job = None
        if hasattr(self, 'cam_interval_btn'):
            self.cam_interval_btn.config(text="Start interval")
        # Interval capture was the one thing keeping the preview running
        # off the tab (#375): once it ends there, apply the leave-tab rule.
        if (CAM_STOP_PREVIEW_ON_TAB_LEAVE and self.cam_previewing
                and hasattr(self, 'cam_view')
                and not self._cam_tab_selected()):
            self.cam_stop_preview()

    def _cam_interval_tick(self, period_ms):
        # Stop when the preview is gone: SLDEA runs / stepped captures stop
        # the preview behind the user's back, and this tick used to keep
        # saving the SAME frozen frame with fresh timestamps for the whole
        # run (audit 2026-07-25).
        if not self.cam_previewing or self.cam is None:
            self._cam_stop_interval()
            self.status_bar.config(
                text="Interval capture stopped (preview is off)")
            return
        frame = self.cam_last_frame
        if frame is not None:
            path = self._cam_save_frame(frame)
            if path:
                self.status_bar.config(text=f"Interval saved {os.path.basename(path)}")
            if self._cam_interval_remaining > 0:
                self._cam_interval_remaining -= 1
                if self._cam_interval_remaining == 0:
                    self._cam_stop_interval()
                    self.status_bar.config(text="Interval capture complete")
                    return
        self.cam_interval_job = self.root.after(
            period_ms, self._cam_interval_tick, period_ms)

    # ---- stepped capture: step a sig-gen param, capture at each value ----
    def cam_toggle_sequence(self):
        if self.cam_seq_running:
            self.cam_seq_running = False
            self.cam_seq_status.config(text="Stopping… then zeroing the SG channel",
                                       foreground=uc.TEXT_ALERT)
        else:
            self._cam_start_sequence()

    def _cam_start_sequence(self):
        if self._cam_owned_by_sldea():
            return
        if not self.sg:
            messagebox.showerror("Stepped capture", "Signal generator not connected")
            return
        # The Signal Gen tab's sweep owns its channel (#65); asked before
        # the preview is stopped, so a refusal leaves the camera alone
        if self._sg_sweep_locked(int(self.cam_sg_ch.get())):
            return
        if self._cam_worker_alive():       # one worker at a time
            messagebox.showinfo("Stepped capture",
                                "The last capture is still stopping -- it "
                                "finishes the step it was on first. Try "
                                "again in a moment.")
            return
        try:
            values = webcam.parse_level_list(self.cam_step_levels.get())
            if values is None:
                values = webcam.frange(self.cam_step_start.get(),
                                       self.cam_step_stop.get(),
                                       self.cam_step_step.get())
            dwell = float(self.cam_step_dwell.get())
            if dwell < 0:
                raise ValueError("dwell must be >= 0")
            if not all(math.isfinite(v) for v in values):
                raise ValueError("Levels must be finite numbers")
        except ValueError as e:
            messagebox.showerror("Stepped capture", str(e))
            return
        idx = self.cam_index_var.get().strip()
        if not idx.isdigit():
            messagebox.showerror("Stepped capture", "Select a camera first.")
            return
        ch = int(self.cam_sg_ch.get())
        key = 'OFST' if self.cam_sg_param.get().startswith('DC') else 'AMP'
        # Ask before the camera or the SG is touched (#521): the defaults
        # step SG CH1, which drives the Trek at 1 V = 1 kV, and the levels
        # land on whatever output state the channel is in. The box quotes
        # the output state and the waveform read from the generator just
        # now, not the Signal Gen tab's widgets. Enter = No.
        # A Signal Gen tab command in flight (an Output ON, say) could land
        # right after the read below, so the box would quote a state that
        # is already gone (#521 review): held off, as the #65 sweep is.
        if 'sg-io' in self._bg_busy:
            messagebox.showinfo(
                "Stepped capture",
                "A Signal Gen tab command (Apply, Output, Fire or Read "
                "Instrument) is still being sent. The box would quote the "
                "channel from before it lands. It finishes by itself, "
                "usually within seconds; press Run sweep again then.")
            return
        sg = self.sg
        outp, bswv, err = cam_step_read(sg, ch)
        if not messagebox.askyesno(
                CAM_STEP_Q, cam_step_text(ch, key, values, outp, bswv, err),
                default='no', icon='warning'):
            self.cam_seq_status.config(
                text=f"Not started: nothing written to SG CH{ch}",
                foreground='black')
            return
        # Tk kept running under the box: check again what was checked
        # before it. A close in progress starts nothing.
        if getattr(self, '_app_closing', False):
            return
        if self._cam_owned_by_sldea():
            return
        if not self.sg or self.sg is not sg:
            messagebox.showwarning(
                CAM_STEP_Q,
                "The signal generator was reconnected or disconnected while "
                "the box was open. Nothing was written; press Run sweep "
                "again.")
            return
        if self._sg_sweep_locked(ch):
            return
        if 'sg-io' in self._bg_busy:
            messagebox.showinfo(
                "Stepped capture",
                "A Signal Gen tab command (Apply, Output, Fire or Read "
                "Instrument) is still being sent. The box would quote the "
                "channel from before it lands. It finishes by itself, "
                "usually within seconds; press Run sweep again then.")
            return
        if self._cam_worker_alive():
            messagebox.showinfo("Stepped capture",
                                "The last capture is still stopping -- it "
                                "finishes the step it was on first. Try "
                                "again in a moment.")
            return
        # Free the device for one-shot grabs (fresh frame per step, not a
        # stale one from a lazily-drained preview stream).
        self.cam_stop_preview()
        if self.cam is not None:
            try:
                self.cam.close()
            except Exception:
                pass
            self.cam = None
        # a camera on hold: say why and stop, as Timed capture does
        try:
            spec = webcam.resolve_camera(int(idx))
        except webcam.CameraUnresponsive as e:
            messagebox.showerror("Stepped capture", str(e))
            return
        csv_path = None
        if self.cam_seq_focus.get():
            csv_path = os.path.join(self.cam_dir_var.get().strip() or '.',
                                    f"{self.cam_prefix_var.get().strip() or 'cap'}"
                                    f"_focus.csv")
        if key == 'OFST':
            # for the window close's zero (#521)
            chs = getattr(self, '_cam_seq_ofst_chs', None)
            if chs is None:
                chs = self._cam_seq_ofst_chs = set()
            chs.add(ch)
        self.cam_seq_running = True
        self._cam_seq_gen = object()   # Stop→Start must not revive old worker
        self._cam_seq_kind, self._cam_seq_ch = 'sweep', ch
        self._cam_active_btn = self.cam_seq_btn
        self._cam_active_idle = "Run sweep"
        self._cam_active_status = self.cam_seq_status
        self.cam_seq_btn.config(text="Stop sweep")
        self.cam_seq_status.config(text=f"Sweeping {len(values)} steps…",
                                   foreground='black')
        while not self.cam_seq_queue.empty():
            try:
                self.cam_seq_queue.get_nowait()
            except queue.Empty:
                break
        save_dir = self.cam_dir_var.get().strip() or '.'
        save_prefix = self.cam_prefix_var.get().strip() or 'cap'
        # the amplitude the box quoted, set back when an amplitude sweep ends
        pre_amp = _cam_step_num(bswv, 'AMP') if key == 'AMP' else None
        # Signal Gen commands started so far: cam_step_panel leaves the
        # panel to any started after this
        self._cam_seq_sg_starts = getattr(self, '_sg_io_starts', 0)
        self.cam_seq_thread = threading.Thread(
            target=self._cam_seq_worker,
            args=(ch, key, values, dwell, csv_path, save_dir, save_prefix,
                  spec),
            kwargs={'pre_amp': pre_amp},
            daemon=True)
        self.cam_seq_thread.start()
        self.root.after(50, self._drain_cam_queue)

    def _cam_seq_worker(self, ch, key, values, dwell, csv_path,
                        save_dir, save_prefix, spec, pre_amp=None):
        """Background: set the sig-gen param, dwell, capture, optional focus.

        Once it has tried to write a level, it ends by zeroing CH`ch`, done,
        Stop or error alike (#521): 0 V, then output OFF, the two writes
        ■ Abort makes, then OFF read back, under one hold of the SG's I/O
        lock. An amplitude sweep gets no 0 V (its offset is the operator's,
        and the level it stepped is the amplitude): output OFF, OFF read
        back, then `pre_amp`, the amplitude the box read, set back with the
        same BSWV AMP write each level made (owner's decision on the PR
        #544 review), so the next Output ON does not bring the last, usually
        largest, amplitude back. Before #521 it left the last level on the
        channel (5 kV by default with the output ON), and a staged level
        behind an OFF output came back at the next Output ON. A channel a
        LIVE SLDEA run has claimed is never written, the zero included: the
        run owns it and zeroes it when it ends."""
        tok = getattr(self, '_cam_seq_gen', None)
        alive = lambda: self.cam_seq_running and self._cam_seq_gen is tok
        rows = []
        wrote = stopped = False
        last_level = None               # the last level tried, for the note
        failed = None
        shots = 0
        try:
            for n, v in enumerate(values):
                if not alive():
                    stopped = True
                    break
                # Checked before EVERY write (2026-09-23): a LIVE SLDEA run
                # owns its SG channel, and its loop re-sends the offset only
                # when the commanded kV changes, so one level written here
                # could hold the Trek at the wrong voltage for a whole
                # landing. The Run interlock refuses to start beside a
                # sweep on its channel; this covers a sweep started after.
                if getattr(self, '_sldea_live_ch', None) == ch:
                    self.cam_seq_queue.put((
                        'error', f"SG CH{ch} is driving the Trek in a LIVE "
                                 f"SLDEA run — sweep stopped before writing "
                                 f"{v:g}"))
                    return
                wrote = True
                last_level = float(v)
                self.sg.set_basic_wave(ch, **{key: float(v)})
                # dwell in small chunks so Stop stays responsive
                end = time.monotonic() + dwell
                while alive() and time.monotonic() < end:
                    time.sleep(min(0.05, max(0, end - time.monotonic())))
                if not alive():
                    stopped = True
                    break
                frame = webcam.oneshot_rgb(spec)
                path, score = None, None
                if frame is not None:
                    path = self._cam_save_frame(
                        frame, value=v, folder=save_dir, prefix=save_prefix)
                    if csv_path is not None:
                        try:
                            score = webcam.focus_score(frame)
                        except Exception:
                            score = None
                        rows.append((v, os.path.basename(path or ''), score))
                shots = n + 1
                self.cam_seq_queue.put(
                    ('step', n + 1, len(values), f"{v:g} V", path, score))
        except Exception as e:
            failed = str(e)
        # off: True = OFF read back, False = the zero was tried and OFF is
        # not confirmed, None = the zero never touched the output
        note, ok, off = '', True, None
        if wrote:
            sg = self.sg
            if sg is None:
                note, ok = cam_step_zero_note(
                    ch, key, ["the generator is disconnected"])
                off = False
            elif getattr(self, '_sldea_live_ch', None) == ch:
                note = (f"SG CH{ch} left to the LIVE SLDEA run that now "
                        f"drives it")
            else:
                errors = []
                staged = None
                amp_sent = False
                try:
                    lock = _io_lock(sg)
                    lock.acquire()
                except Exception:
                    lock = None             # zero anyway, unlocked
                try:
                    if key == 'OFST':
                        try:
                            sg.set_offset(ch, 0.0)
                        except Exception as e:
                            errors.append(f"0 V: {e}")
                    try:
                        sg.set_output(ch, False)
                    except Exception as e:
                        errors.append(f"output OFF: {e}")
                    if not errors:
                        # OFF is believed only when it is read back, as
                        # the #65 sweep does (a wedged 4055B can take a
                        # write and do nothing): the OUTP? every connect
                        # makes, echo-checked. No drain first (PR #544
                        # review): it is not bench-verified on the 4055B.
                        # Asked twice, and OFF believed only when both
                        # replies say so: a late reply to the box's own
                        # timed-out OUTP? passes the echo check, and the
                        # second read gets the first one's own reply
                        # (adversarial pass on 810826c)
                        try:
                            for _ in range(2):
                                got = sg.get_output_dict(ch, check_echo=True)
                                if got.get('state'):
                                    errors.append("output still reads ON")
                                    break
                                if not cam_step_reads_off(got):
                                    # PR #538's token: not exactly OFF
                                    errors.append(
                                        f"output reads neither ON nor OFF "
                                        f"({str(got.get('token'))[:20]!r})")
                                    break
                        except Exception as e:
                            errors.append(f"OFF not read back: {e}")
                    off = not errors
                    if key == 'AMP' and off:
                        # Only onto an output read back OFF: the amplitude
                        # before the sweep can be larger than its last
                        # level, so it never goes to an output that may
                        # still be ON
                        if pre_amp is None:
                            staged = (last_level, "its amplitude before "
                                                  "the sweep could not be "
                                                  "read", True)
                        else:
                            try:
                                sg.set_basic_wave(ch, AMP=float(pre_amp))
                                amp_sent = True
                            except Exception as e:
                                staged = (last_level, f"setting {pre_amp:g} "
                                                      f"Vpp back failed: {e}",
                                          False)
                finally:
                    if lock is not None:
                        lock.release()
                if amp_sent:
                    # Believed only when read back, as OFF is: a swallowed
                    # write would leave the last level staged under a
                    # status that says otherwise. BSWV? right after a write
                    # is slow (README): settle outside the lock, then read
                    # under it, as the #65 sweep does, so a LIVE run on the
                    # other channel and the window close do not wait the
                    # settle out (adversarial pass on 0922994). The output
                    # is already read back OFF; a Signal Gen Apply landing
                    # in the gap only reads as "may still be staged".
                    time.sleep(0.2)
                    try:
                        with _io_lock(sg):
                            got = _cam_step_num(sg.get_basic_wave_dict(
                                ch, check_echo=True), 'AMP')
                        if got is None or not math.isclose(
                                got, pre_amp, rel_tol=1e-3, abs_tol=1e-3):
                            staged = (last_level, (
                                f"{pre_amp:g} Vpp was sent back but the "
                                f"generator reads "
                                + (f"{got:g} Vpp" if got is not None
                                   else "no amplitude")), False)
                    except Exception as e:
                        staged = (last_level, f"{pre_amp:g} Vpp was sent "
                                              f"back but not read back: {e}",
                                  False)
                note, ok = cam_step_zero_note(ch, key, errors, amp=pre_amp,
                                              staged=staged)
        if failed is not None:
            self.cam_seq_queue.put(
                ('error', f"{failed}. {note}" if note else failed, ok, off))
            return
        if csv_path and rows:
            try:
                with open(csv_path, 'w', newline='') as f:
                    w = csv.writer(f)
                    w.writerow(['value', 'file', 'focus_score'])
                    w.writerows(rows)
            except Exception:
                pass
        if stopped:
            self.cam_seq_queue.put(('stopped', shots, len(values), note, ok,
                                    off))
            return
        self.cam_seq_queue.put(('done', len(values), csv_path, note, ok,
                                off))

    def _cam_worker_alive(self):
        """True while the stepped/timed capture worker is still running --
        including after Stop, while it finishes the step it was on.

        One worker at a time (2026-09-23): the SLDEA Run gate judges the
        Webcam tab by `cam_seq_thread` alone, so a new capture must never
        displace a worker that is still finishing. Its last SG write can
        be waiting on the instrument lock, and once displaced it would be
        invisible to the gate (adversarial review of the Run interlock)."""
        t = self.cam_seq_thread
        return t is not None and t.is_alive()

    def _drain_cam_queue(self):
        # Shared by the voltage sweep and the timed capture; the active
        # button + its idle label + the status widget are set at start.
        btn = getattr(self, '_cam_active_btn', self.cam_seq_btn)
        idle = getattr(self, '_cam_active_idle', "Run sweep")
        status = getattr(self, '_cam_active_status', self.cam_seq_status)
        final = False
        not_zeroed = None
        # A stepped capture zeroes its channel after Stop as well (#521), so
        # its last event is waited for while its worker lives. Read BEFORE
        # the queue: a worker seen alive here may still post; one seen gone
        # has posted all it will, and the queue below holds it.
        sweep_alive = (self._cam_seq_kind == 'sweep'
                       and self._cam_worker_alive())
        try:
            while True:
                evt = self.cam_seq_queue.get_nowait()
                kind = evt[0]
                if kind == 'step':
                    _, i, total, label, path, score = evt
                    extra = f", focus {score:.0f}" if score is not None else ""
                    status.config(
                        text=f"{i}/{total}: {label} -> "
                             f"{os.path.basename(path) if path else 'no frame'}{extra}",
                        foreground='black')
                elif kind == 'done':
                    # the timed capture posts (done, total, csv); the
                    # stepped capture adds its zero (note, ok, off)
                    total, csv_path = evt[1], evt[2]
                    note, ok = (evt[3], evt[4]) if len(evt) > 4 else ('', True)
                    if len(evt) > 5:
                        cam_step_panel(self, self._cam_seq_ch, evt[5])
                    self.cam_seq_running = False
                    btn.config(text=idle)
                    msg = f"Capture complete: {total} shots"
                    if csv_path:
                        msg += f"; focus -> {os.path.basename(csv_path)}"
                    if note:
                        msg += f"; {note}"
                    status.config(text=msg, foreground=(
                        uc.TEXT_OK if ok is True else uc.TEXT_ALERT))
                    self.status_bar.config(text=msg)
                    final = True
                    if ok is False:
                        not_zeroed = note
                elif kind == 'stopped':
                    _, shots, total, note, ok, off = evt
                    cam_step_panel(self, self._cam_seq_ch, off)
                    self.cam_seq_running = False
                    btn.config(text=idle)
                    msg = f"Capture stopped after {shots} of {total} shots"
                    if note:
                        msg += f"; {note}"
                    status.config(text=msg, foreground=uc.TEXT_ALERT)
                    self.status_bar.config(text=msg)
                    final = True
                    if ok is False:
                        not_zeroed = note
                elif kind == 'error':
                    self.cam_seq_running = False
                    btn.config(text=idle)
                    status.config(text=f"Capture failed: {evt[1]}",
                                  foreground=uc.TEXT_ALERT)
                    final = True
                    if len(evt) > 3:
                        cam_step_panel(self, self._cam_seq_ch, evt[3])
                    if len(evt) > 2 and evt[2] is False:
                        not_zeroed = evt[1]
        except queue.Empty:
            pass
        if not_zeroed and not getattr(self, '_app_closing', False):
            messagebox.showerror(
                CAM_STEP_NOT_ZEROED,
                f"The stepped capture could not zero its channel:\n\n"
                f"{not_zeroed}.\n\nIf that channel feeds the Trek, treat the "
                f"DEA as live until the generator shows 0 V and the output "
                f"OFF.")
        if not final and (self.cam_seq_running or sweep_alive):
            self.root.after(50, self._drain_cam_queue)
        elif not final:
            btn.config(text=idle)
            status.config(text="Capture stopped", foreground=uc.TEXT_ALERT)



def _startup_failed(exc):
    """Show a startup crash instead of vanishing.

    The desktop entry runs with Terminal=false and the launchers discard
    stdout, so a startup exception used to look exactly like 'the splash
    disappeared and nothing happened' with no way to find out why (bench
    report 2026-07-25)."""
    import traceback
    detail = ''.join(traceback.format_exception(
        type(exc), exc, exc.__traceback__))
    print(detail, file=sys.stderr)          # still lands in launch.log
    try:
        err = tk.Tk()
        err.title("SCPI Control failed to start")
        tk.Label(err, fg=uc.TEXT_ALERT, justify='left', padx=14, pady=(12, 4),
                 font=('TkDefaultFont', 11, 'bold'),
                 text="The app could not start.").pack(anchor='w')
        tk.Label(err, justify='left', padx=14, wraplength=760,
                 text=f"{type(exc).__name__}: {exc}\n\nFull details are in "
                      f"the launch log:\n"
                      f"{os.path.expanduser('~/.cache/scpi_control/launch.log')}"
                 ).pack(anchor='w')
        box = scrolledtext.ScrolledText(err, wrap='word', width=100,
                                        height=18, font='TkFixedFont')
        box.pack(fill='both', expand=True, padx=14, pady=10)
        box.insert('1.0', detail)
        box.configure(state='disabled')
        tk.Button(err, text="Close", command=err.destroy).pack(pady=(0, 12))
        err.mainloop()
    except Exception:
        pass                                 # no display: the log is enough


if __name__ == "__main__":
    root = tk.Tk()
    import tk_stall                        # log each freeze, locally (#397)
    tk_stall.watch(root, 'main window')
    # Show a splash immediately: building the tabs takes a couple of seconds
    # and the desktop icon gives no feedback of its own.
    root.withdraw()
    try:
        splash = SplashScreen(root, version_string())
    except tk.TclError:
        splash = None
    try:
        app = InstrumentControlGUI(
            root, progress=splash.set_status if splash else None)
        if splash:
            splash.close()
        root.deiconify()
    except BaseException as e:               # includes KeyboardInterrupt
        try:
            if splash:
                splash.close()
            root.destroy()
        except Exception:
            pass
        _startup_failed(e)
        sys.exit(1)
    root.mainloop()