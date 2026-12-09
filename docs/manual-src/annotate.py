"""Draw numbered circle+arrow callouts onto the captured screenshots.

Reads manual/shots/widgets.json for exact widget bboxes, draws capsule
outlines + numbered badges + arrows with PIL, writes manual/annotated/*.png
and manual/annotated/legends.json for the HTML builder.
"""
import json
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

# Spec strings carry the buttons' emoji (📏, 💾). On a real Windows console
# they print fine, but with stdout REDIRECTED (a pipe, a CI log) Python falls
# back to the ANSI codepage with a strict encoder — and the miss report below
# would then crash before reaching its sys.exit(1). Escape what the stream
# cannot carry instead of dying on it.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="backslashreplace")

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(_HERE)))
from version import __version__  # noqa: E402  (repo root version.py)

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build")
SHOTS = os.path.join(BASE, "shots")
OUT = os.path.join(BASE, "annotated")
os.makedirs(OUT, exist_ok=True)

RED = (217, 48, 37)
WHITE = (255, 255, 255)
FONT = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 17)

manifest = json.load(open(os.path.join(SHOTS, "widgets.json"), encoding="utf-8"))
images = {img["name"]: img for img in manifest["images"]}

# Every (image, spec text) that matched no widget. The build FAILS on these
# at the end instead of shipping without them: a miss means the on-screen
# text= drifted from the spec (or the shots are stale), and the cost of
# ignoring it is a manual quietly missing a capsule and its legend row.
MISSES = []


def find(img, text):
    """Match a widget by text: exact -> ci -> startswith -> contains."""
    ws = img["widgets"]
    for match_fn in (
        lambda w: w["text"].strip() == text,
        lambda w: w["text"].strip().lower() == text.lower(),
        lambda w: w["text"].strip().startswith(text),
        lambda w: text in w["text"],
    ):
        hits = [w for w in ws if match_fn(w)]
        if hits:
            hits.sort(key=lambda w: (w["y"], w["x"]))
            return hits[0]
    return None


def client(img, x, y):
    """A fixed `rect` / `badge_at` point -> image pixels.

    Fixed coordinates are written relative to the window's CLIENT area
    (Tk's own layout, which capture.py pins to 96 dpi), not to the shot.
    The shot also holds the title bar and, on the main window, the menu
    bar, and Windows draws both at the display scale: 52 px tall on a
    100 % display, 86 px on a 175 % one. Image-relative numbers moved
    with the display that captured them (2026-10-05)."""
    ox, oy = img.get("client_offset", [0, 0])
    return x + ox, y + oy


FIELD_CLASSES = ("TEntry", "Entry", "TCombobox", "TSpinbox", "Spinbox")


def field_of(img, label):
    """The entry or combobox a label names: the nearest field widget to
    its right whose box spans the label's middle row. None if none.

    Fields carry no text= to match on, so a capsule reached them with a
    hand-measured extend_right, and those numbers drifted from the
    fields: the capsules round LCR Mode, DC Supply Current Limit and DMM
    Function ended inside their fields in the v1.4.6 build (#477)."""
    cy = label["y"] + label["h"] / 2
    right = label["x"] + label["w"]
    hits = [w for w in img["widgets"]
            if w["class"] in FIELD_CLASSES and w["x"] >= right - 2
            and w["y"] <= cy <= w["y"] + w["h"]]
    return min(hits, key=lambda w: w["x"]) if hits else None


def resolve(img, spec):
    """Spec -> pixel rect [x, y, w, h] or None."""
    if "rect" in spec:
        x, y, w, h = spec["rect"]
        return [*client(img, x, y), w, h]
    texts = spec["union"] if "union" in spec else [spec["match"]]
    boxes = []
    for t in texts:
        w = find(img, t)
        if w is None:
            print(f"  !! no match for {t!r} in {img['name']}")
            MISSES.append((img["name"], t))
            continue
        boxes.append((w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"]))
        if spec.get("with_field"):
            # the capsule takes in the field this label names, measured
            # from widgets.json rather than an extend_right guess
            f = field_of(img, w)
            if f is None:
                print(f"  !! no field right of {t!r} in {img['name']}")
                MISSES.append((img["name"], f"{t} (with_field)"))
                continue
            boxes.append((f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"]))
    if not boxes:
        return None
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    x1 += spec.get("extend_right", 0)
    return [x0, y0, x1 - x0, y1 - y0]


# ---------------------------------------------------------------- specs
#
# TWO DIFFERENT NAMESPACES live in this table, and only one of them was ever
# tied to the running app:
#   * the S[...] KEYS are shot names -- for tabs, "tab_<slug>", where the
#     slug is the tab's stable id from gui.MANUAL_TABS. They used to be
#     "06_Data_Logging"-style names built at capture time from the tab's
#     DISPLAY LABEL and its POSITION, so a rename or a reorder silently
#     renamed every file this table keys on.
#   * every "match"/"union" string is the literal on-screen `text=` of a
#     widget, matched through find() against widgets.json. Those are NOT
#     slugs and must never be "tidied" to look like one: a control that
#     gets reworded needs its new literal here, and until it does the build
#     fails at the MISSES report below.
# A key naming no captured shot is caught at the top of annotate().
S = {}

S["overview"] = {
    "source": "tab_lcr",
    "callouts": [
        {"match": "__tabstrip__", "label": "One tab per instrument or job — click to switch"},
        {"match": "Tools", "label": "Tools menu — bench profiles & software update"},
        {"match": "Linux bench only -- view/edit (presets OK)",
         "label": "Connection status — blue once the instrument answers (brown on Windows)"},
        {"match": "Reconnect", "label": "Re-detects this one instrument after power-on or replug"},
        {"match": "Non-Linux platform", "badge_side": "top",
         "label": "Status bar — confirmations and warnings appear here"},
        {"match": f"v{__version__}", "label": "Exact version — quote it when reporting a problem"},
    ],
}

S["tab_lcr"] = {
    "callouts": [
        {"match": "Mode:", "with_field": True, "label": "Measurement pair — CPD = capacitance + dissipation"},
        {"union": ["Frequency (Hz):", "Voltage (V):"], "extend_right": 160,
         "label": "AC test signal — 20 Hz–500 kHz, 0.01–2.0 V; outside, Apply stops"},
        {"union": ["Open Correction...", "Short Correction..."],
         "label": "Fixture zeroing — redo both after changing fixture or leads"},
        {"match": "Apply Configuration", "label": "Nothing reaches the meter until you click this"},
        {"union": ["Single Measurement", "Start Continuous"],
         "label": "One reading now, or live readings every 0.2 s"},
        {"match": "Sweep (freq × voltage × dwell)",
         "label": "Automated frequency × voltage sweep — define both axes here"},
        {"match": "Start Sweep", "label": "Runs the sweep in the background → CSV file"},
    ],
}

S["tab_scope"] = {
    "callouts": [
        {"rect": [21, 127, 246, 26], "badge_side": "right",
         "label": "Per-channel setup — one inner tab per channel (CH1–CH4)"},
        {"match": "Use as trigger:", "extend_right": 60, "badge_side": "right",
         "label": "Tick the channel that should trigger acquisition"},
        {"match": "Apply CH1 Config", "label": "Sends this channel only — does not touch the trigger"},
        {"match": "Apply All Settings", "label": "The only button that sends trigger source, level and slope"},
        # badge in the gap right of "RMS: --", above the button: at
        # [145, 619] it sat on the button's word "Measurements" (v1.4.4
        # and v1.4.5 shots).
        {"match": "Get CH1 Measurements", "badge_at": [129, 597],
         "label": "Readouts are snapshots — click to refresh"},
        {"match": "Capture CH1 Waveform", "label": "Pulls the trace into a plot window with Save CSV"},
        {"match": "Acquisition Control", "label": "Run / Stop / Single / AutoSet"},
    ],
}

S["tab_siggen"] = {
    "callouts": [
        {"match": "Waveform:", "extend_right": 150, "badge_side": "right",
         "label": "Waveform type — the fields below adapt to it"},
        {"match": "Set to Vpp/2", "label": "Offset = half the amplitude: the drive runs 0 V to Vpp"},
        {"match": "Preview (~3 periods)", "label": "Drawing of your typed settings — not a measurement"},
        {"match": "Apply CH1 Settings", "label": "Pushes settings; never switches the output"},
        {"match": "Read Instrument", "label": "Pull the front-panel state back into the fields"},
        {"match": "Output: OFF", "label": "The real output switch — asks first, red while ON"},
        {"union": ["Burst", "Fire"], "label": "Burst mode — exactly N cycles per trigger; Fire sends one"},
        # v1.4.8 (#65): the tab is 52 px taller than the 1000 px capture
        # window, so capture.py also takes tab_siggen_bottom; it adds only
        # Show Usage Tips, so the manual does not show it and every
        # callout is here.
        {"match": "Stepped sweep (frequency × amplitude)",
         "label": "Stepped sweep — one channel through frequency × amplitude"},
        {"match": "0 V to Vpp (offset = Vpp/2)", "label": "Every point runs 0 V to its Vpp (the default)"},
        {"match": "Start Sweep", "label": "Asks once; OFF at the end, on Stop and on any error"},
        # Inside the frame, right of Delete Preset: placed automatically it
        # fell on the status bar's text below the frame (v1.4.8 build).
        {"match": "Presets", "badge_at": [600, 876],
         "label": "Named presets store both channels; files travel by USB"},
        {"match": "Advanced mode", "label": "Reveals phase, pulse edges, load and polarity"},
    ],
}

S["tab_psu"] = {
    "callouts": [
        {"union": ["Set Voltage (V):", "Current Limit (A):"], "with_field": True,
         "label": "Stage voltage and current ceiling (CC — not a fuse)"},
        {"match": "Apply V / I limit", "label": "Sends values — output stays untouched"},
        {"match": "Protection", "label": "OVP / OCP hardware trips — set these first"},
        {"match": "Output: OFF", "label": "Energizes the terminals — confirms first, red while ON"},
        {"match": "Live readout", "label": "Polls measured V, A and W every 0.5 s"},
        {"match": "Dual-range:", "label": "Allowed envelope: 3 A up to 35 V, 1.5 A above"},
    ],
}

S["tab_dmm"] = {
    "callouts": [
        {"match": "IP:", "extend_right": 95, "label": "The meter's LAN address — this unit is Ethernet-only"},
        {"match": "Reconnect", "label": "Connect / retry at this IP"},
        {"match": "Function:", "with_field": True, "label": "What to measure — V, A, Ω, Hz, F (auto-ranged)"},
        {"match": "Live reading", "badge_at": [300, 92],
         "label": "Continuous display, ~2 readings per second"},
        {"match": "Read once", "label": "Single measurement"},
        {"match": "—", "label": "Reading appears here — brown OVLD on overload"},
    ],
}

S["tab_logging"] = {
    "callouts": [
        # badge left: the default top badge sat on the tab strip's
        # "Oscilloscope (MSO24)" label (v1.4.4 build). extend_right 272,
        # not 260: at 260 the capsule's red line ran at x 376-378, inside
        # the entry's border at 382-383 (#477 review). 272 ends it at 390,
        # clear of Browse at 399. That entry is not in widgets.json, so
        # with_field cannot reach it.
        {"match": "Log Directory:", "extend_right": 272, "badge_side": "left",
         "label": "All CSV files land here (default ./logs)"},
        # extend_right reaches past the "= 1 Hz" hint, which the capsule's
        # edge used to cut through.
        {"match": "Sample cadence:", "extend_right": 220,
         "label": "Seconds between samples, or pick Hz for samples per second"},
        # Measured from the v1.4.4 capture's widgets.json (client area): the
        # "Log Instruments:" label at y=135 down to the DMM box's bottom at
        # y=462, clear of Start/Stop Logging at y=487. #30's scripted value
        # ran its bottom edge through those two buttons.
        {"rect": [27, 126, 338, 342], "badge_side": "right",
         "label": "Tick every source to record — one CSV per source"},
        {"match": "Start Logging", "label": "Opens fresh timestamped CSVs and starts sampling"},
        {"match": "Stop Logging", "label": "Closes the files and ends the run"},
        {"match": "Live Values (since Start)",
         "label": "Latest value, min and max of every logged number since Start"},
        {"match": "Log Status", "label": "File paths, errors, and dropped sources appear here"},
    ],
}

S["tab_battery"] = {
    "callouts": [
        {"match": "Load File…", "badge_at": [17, 174], "label": "Open the raw cycler .xls/.xlsx export"},
        {"match": "No file loaded", "label": "Shows filename + rows × columns when processed"},
        {"match": "Export Processed CSV…", "label": "Translated, merged table → CSV"},
        {"union": ["Plot style:", "Time unit:"], "extend_right": 85,
         "label": "Batch options — line/scatter, time in s/min/h"},
        {"match": "Generate All Cycle Plots", "label": "Two 300-dpi PNGs per cycle (V–t and V–Q)"},
    ],
}

S["tab_webcam"] = {
    "callouts": [
        # No extend_right: the union already spans the camera box between
        # the two, and the 40 px it had ran the capsule's edge through
        # "Start Preview" (v1.4.4 shot).
        # Badges 1 to 3 sit under the Camera settings box, each below its
        # own button, with no arrow (badge_below). Their fixed badge_at
        # points put them there too, but the arrows up to the buttons cut
        # through the box's title and its "no camera controls detected"
        # line in the v1.4.4 and v1.4.5 shots, and nowhere around the top
        # row is free of text (the tab strip above, the box below). Badge 1
        # goes under Refresh, the capsule's right end: at its centre it
        # sat right under the Advanced toggle and read as that toggle's.
        {"union": ["Camera:", "Refresh"],
         "badge_below": "Camera settings (locked on every capture)",
         "badge_align": "right",
         "label": "Pick the camera; Refresh rescans devices"},
        {"match": "Start Preview",
         "badge_below": "Camera settings (locked on every capture)",
         "label": "Live view — the same button stops it"},
        {"match": "Snapshot",
         "badge_below": "Camera settings (locked on every capture)",
         "label": "Save one timestamped PNG"},
        {"match": "Show focus score", "label": "Sharpness number — turn the lens until it peaks"},
        # #400: one button replaces the four-press sequence, and Apply &
        # Lock sits beside the boxes it locks (owner decision 2026-10-08).
        # The single steps sit under Advanced, closed in the shot, so no
        # callout may name them.
        {"match": "🔒 Apply & Lock", "label": "Locks what the boxes say, for every capture"},
        {"match": "Auto-set camera", "label": "One press: gain 0, exposure for mid-gray, white balance, then locks it all"},
        # badge right of the toggle, on the empty status row: under it,
        # it would sit on badge 1 (v1.4.5 shot).
        {"match": "▸ Advanced camera settings", "badge_side": "right",
         "label": "Every camera control, and the single steps (Stabilize, Auto-WB once...)"},
    ],
}

# v1.4.4: the PREVIEW OFF splash (#385) made the tab taller than the capture
# window, so its capture rows are annotated on the scrolled shot. With
# Advanced camera settings closed (#400) it still is: the tab body is
# 1087 px against the 925 px view of the 990 px capture window (measured
# 2026-10-08, Tk at 96 dpi), and Start timed capture sits below the fold.
S["tab_webcam_bottom"] = {
    "callouts": [
        {"union": ["Save to:", "New folder…"],
         "label": "Where photos are saved; New folder… makes a fresh one inside it"},
        {"match": "Start interval", "badge_side": "right", "label": "Automatic photo every N seconds"},
        {"match": "Run sweep", "label": "Steps a sig-gen voltage, one photo per level"},
        {"match": "Start timed capture", "label": "Photos at chosen delays after t=0"},
    ],
}

S["tab_sldea"] = {
    "callouts": [
        # ONE SHOT again (#403, 2026-10-08). The tab was taller than the
        # 1000 px capture window from v1.4.1 (the video row, #359) until
        # the two-column layout, so its lower half had a scrolled shot of
        # its own, tab_sldea_bottom, annotated separately. The tab is now
        # 883 px at 96 dpi with #402's folder line (925 px view, measured
        # 2026-10-08), and capture.py takes that second shot only when
        # the body is taller than the view, so every callout is here, in
        # screen order: the presets across the top, the left column top
        # to bottom, then the run row. Badge numbers follow this order.
        {"match": "Run configuration presets",
         "label": "Start here: load a saved setup, or save this tab under a name. Never the run name, and never the LIVE state"},
        # badge on the capsule's bottom-right corner: the automatic one on
        # its right covered the preview's "10 kV" axis label (v1.4.5 shot).
        {"match": "Test Profile (voltages in kV", "badge_side": "br",
         "label": "The voltage staircase — start/end/step, ramp and landing times (the 0 kV reference photo is always taken)"},
        # #402 (v1.4.5): the run folder line under Run name. Its text
        # changes with the boxes ("Saves to: ...", a warning on its second
        # line, "Writing to: ..." during a run), so the match is its stable
        # start. On a build PC with no SCPI_SLDEA_DIR the built-in Output
        # dir is a Linux path under the share, and the line then warns
        # "The share is not mounted": capture with SCPI_SLDEA_DIR set to
        # an empty local folder (README.md, the notes on capture.py).
        {"match": "Saves to:",
         "label": "Where this run will save; a warning here means ▶ Run will refuse (a used name, an unmounted share)"},
        # `#292`: ONE capsule over the rows that define the device. They
        # were two separate callouts (diam, and concentration numbered
        # last and eleven badges away) for fields the operator fills in as
        # one flow, the same reading-order argument `#290` used to move the
        # Trek checkbutton off this block (gui.py: "those define the DEVICE
        # and read as one flow ... this is a DRIVE setting and comes
        # after"). Trek inverts therefore stays OUT of the union. Film
        # thickness (#398) joined the device rows under Concentration.
        # The px-to-mm warning stays inline: it is the one field here that
        # can silently corrupt every area in the run. with_field, not an
        # extend_right: 175 ended 6 px inside the Electrode dropdown in the
        # v1.4.6 shots (#477).
        {"union": ["DEA active area diam (mm):", "Electrode:",
                   "Concentration (mL):", "Film thickness (µm):"],
         "with_field": True,
         "label": "Defines the device: active-area diameter (sets the px→mm "
                  "scale — a wrong value corrupts every area), electrode "
                  "material, ink concentration (greyed for non-inks), film "
                  "thickness (mounted and prestretched)"},
        # #406 (v1.4.5): ticked by default, and Energize HV? names its state.
        {"match": "⚡ Breakdown watchdog (LIVE runs)",
         "label": "Stops a LIVE run on sustained overcurrent; Energize HV? says whether it is on. Leave Enabled"},
        {"match": "📈 Scope kV/µA log", "label": "Logs kV/µA continuously to telemetry.csv — the current between photos"},
        {"match": "🎥 Video beside the snapshots (lossless)",
         "label": "Optional lossless video beside the snapshots (1–2 fps). "
                  "NOT bench-verified yet — leave Record off on important "
                  "runs; off = snapshots only"},
        # The run row's badges go under the "Camera for this run" line
        # (#348), which sits between this row and the Run log: a plain
        # bottom badge covered its words (v1.4.3, see badge_below).
        {"match": "DRY RUN (sends nothing to the SG)", "badge_below": "Camera for this run",
         "label": "Safety toggle — untick only for a live HV run"},
        {"match": "▶ Run (DRY)", "badge_below": "Camera for this run",
         "label": "Starts the run — the label shows the mode"},
        {"match": "■ Abort", "badge_below": "Camera for this run",
         "label": "Live run: its SG channel to 0 V, then off"},
        {"match": "🔍 Edge Review…", "badge_below": "Camera for this run",
         "label": "Open Edge Review on a finished run — see the Edge Review section"},
        {"match": "🎚 Tune params…", "badge_below": "Camera for this run",
         "label": "Advanced — confirmation-gated; Save rewrites the run's detection settings"},
        # `#223`. Added WITH the button rather than at the next release,
        # so a capture that predates it fails the build on this miss
        # (`#248`) instead of shipping without the callout.
        {"match": "📊 Plot runs…", "badge_below": "Camera for this run",
         "label": "Several finished runs on one figure — Export writes the PNG and its tidy CSV together"},
        # v1.4.4: the run row's right end (#386 Live view, #417 Video
        # review). Grey here: the shot is taken with no video run ended.
        {"match": "🎞 Video review…", "badge_below": "Camera for this run",
         "label": "Video review of the last run that ended with a recording"},
        {"match": "Live view…", "badge_below": "Camera for this run",
         "label": "The camera during a run; it never opens the camera itself"},
    ],
}

S["20_arb_editor"] = {
    "callouts": [
        # badge in the empty title bar above the capsule (negative client
        # y): the automatic top-right corner covered the Full-scale value
        # "10" (v1.4.4 and v1.4.5 shots), and there is no free room beside
        # or below this row. Above the capsule's right end, not its middle:
        # Windows draws the title at the display scale, and at 175 % it
        # runs to about x 355, so x 299 sat on its "-" (v1.4.6, #477).
        # At x 418 the badge's edge clears it by about 48 px.
        {"union": ["Points:", "Full-scale ±V:"], "extend_right": 45,
         "badge_at": [418, -12],
         "label": "Resolution (samples) and the volt scale (max ±10 V)"},
        {"rect": [16, 62, 226, 270], "badge_at": [200, 262],
         # in the table's own empty rows: "br" met the Segment badge
         "label": "Breakpoint table — double-click a cell for exact values"},
        {"rect": [258, 41, 622, 468], "label": "Click to add a point, drag dots, right-click deletes"},
        {"match": "Segment after point", "badge_side": "tr",
         "label": "Shape to the next point: LINE, HOLD, SINE, EXP…"},
        {"match": "Save to Library", "label": "Store the waveform for reuse"},
        {"match": "Export .bin for 4055B flash drive...", "label": "Preferred delivery: file for the 4055B's front USB port"},
        {"match": "Export for EasyWaveX (flash drive)...", "label": "Fallback: CSV template for the EasyWaveX PC"},
        {"match": "Upload & Select", "label": "Direct upload — works over LAN only"},
    ],
}

S["40_edge_review"] = {
    "callouts": [
        {"match": "Run:", "extend_right": 310, "badge_at": [268, 26],
         # on the combobox's own blank end: below it is the Run health
         # text, above it the window title
         "label": "Pick the run — ✓ marks already-processed runs"},
        {"match": "▶ Detect Edges",
         "label": "Traces every frame — picks/rejects from earlier passes reset"},
        {"rect": [6, 57, 1397, 83], "badge_side": "bottom",
         # a Text widget: no text= to match on. Its width follows the
         # window's: 1290 until v1.4.1, 1397 since the Video review button
         # (#366) widened the toolbar (widgets.json, class Text)
         "label": "Run health — what the run's own files say went wrong at capture; advice only"},
        {"match": "Candidates",
         "label": "Machine outlines — colors match the A/B/C tags on the image"},
        {"union": ["✔ Accept (Enter)", "✘ Reject (R)"],
         "label": "Keys: 1/2/3 pick a candidate, Enter accepts, R rejects, D traces by hand"},
        {"match": "Next unreviewed", "label": "Jump to the next frame needing a human"},
        {"match": "review queue", "label": "Frames still waiting for a decision"},
        {"match": "📏 Calibrate / re-anchor…",
         "label": "Set or re-anchor the mm-per-px scale — verify the automatic disc fit"},
        {"match": "🎞 Video review…", "badge_side": "top",
         # on top like 2 and 8: the automatic right lands on the progress bar
         "label": "Walk the video frames that disagree with the stills — grayed out until the run has a video"},
        {"match": "💾 Save to data.csv…", "badge_at": [1418, 70],
         # not the automatic left: the `#237` detect/session clock sits
         # left of Save. Not "bottom" either: since `#346` the Run health
         # text is there, so the badge sits on that strip's scrollbar.
         # A FIXED x, so it follows the window width: the Video review
         # button (#366) widened the window by 107 px and moved it from
         # 1313 (v1.4.1), where it would now cover Run health text
         "label": "Writes accepted areas back (keeps a .bak) — confirms first"},
        {"match": "❓ How to use…", "badge_side": "left",
         "label": "The review loop in one short read — start here"},
    ],
}

S["21_arb_bin_export"] = {
    "callouts": [
        {"match": "Save to flash drive", "label": "One click straight onto a detected USB stick"},
        {"match": "Save .bin...", "label": "…or choose any folder yourself"},
    ],
}

S["22_arb_easywavex_export"] = {
    "callouts": [
        # extend_right 92, not 100: the capsule then ends at the entries'
        # right edge, and no longer clips the first letter of the hints
        # beside them ("highest ...", "leave 0"; v1.4.4 and v1.4.5 shots).
        {"union": ["Frequency (Hz):", "Phase (deg):"], "extend_right": 92,
         "badge_side": "tr",
         "label": "Header values — lab defaults pre-filled (1 V = 1 kV at the Trek)"},
        {"match": "Save CSV...", "label": "Writes the exact template EasyWaveX expects"},
    ],
}

# ------------------------------------------------------------ drawing


EDGE_MARGIN = 3     # px of canvas kept beyond a capsule that ran off the shot


def edge_pads(rects, img_w, img_h, margin=EDGE_MARGIN):
    """(left, top, right, bottom) px to add round the shot so every
    capsule rect [x, y, w, h] lies inside it, with `margin` to spare on a
    side that needed any. All 0 when every capsule already fits: PIL
    draws a capsule's outline inside its rect, so a rect inside the image
    is drawn whole."""
    if not rects:
        return (0, 0, 0, 0)
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[0] + r[2] for r in rects)
    y1 = max(r[1] + r[3] for r in rects)
    return tuple(int(math.ceil(p)) for p in (
        -x0 + margin if x0 < 0 else 0,
        -y0 + margin if y0 < 0 else 0,
        x1 - (img_w - 1) + margin if x1 > img_w - 1 else 0,
        y1 - (img_h - 1) + margin if y1 > img_h - 1 else 0))


def rects_overlap(a, b, pad=2):
    return not (a[0] + a[2] + pad < b[0] or b[0] + b[2] + pad < a[0]
                or a[1] + a[3] + pad < b[1] or b[1] + b[3] + pad < a[1])


def place_badge(rect, occupied, img_w, img_h, soft=(), r=16, side=None):
    x, y, w, h = rect
    cx, cy = x + w / 2, y + h / 2
    if side:
        forced = {"left": (x - 30, cy), "right": (x + w + 30, cy),
                  "top": (cx, y - 30), "bottom": (cx, y + h + 30),
                  "tl": (x + 26, y), "tr": (x + w - 26, y),
                  "bl": (x + 26, y + h), "br": (x + w - 26, y + h)}[side]
        return (min(max(forced[0], r + 3), img_w - r - 3),
                min(max(forced[1], r + 3), img_h - r - 3))
    wide = w > img_w * 0.55
    on_border = [(x + w - 26, y), (x + 26, y + h),
                 (x + w - 26, y + h), (x + 26, y)]
    around = [
        (x - 30, cy), (x + w + 30, cy), (cx, y - 30), (cx, y + h + 30),
        (x - 30, y - 24), (x + w + 30, y - 24),
        (x - 30, y + h + 24), (x + w + 30, y + h + 24),
        (x - 48, cy), (x + w + 48, cy), (cx, y - 48), (cx, y + h + 48),
    ]
    cands = (on_border + around) if wide else (around + on_border)

    def ok(bx, by, check_soft):
        bb = [bx - r, by - r, 2 * r, 2 * r]
        if bb[0] < 3 or bb[1] < 3 or bb[0] + bb[2] > img_w - 3 \
                or bb[1] + bb[3] > img_h - 3:
            return False
        if any(rects_overlap(bb, o) for o in occupied):
            return False
        if check_soft and any(rects_overlap(bb, s) for s in soft):
            return False
        return True

    for bx, by in cands:
        if ok(bx, by, True):
            return bx, by
    for bx, by in cands:
        if ok(bx, by, False):
            return bx, by
    return max(3 + r, x - 30), max(3 + r, cy)


def badge_below(img, rect, text, img_w, img_h, r=16, align="center"):
    """A badge under the widget named by `text`, at the capsule's centre x
    (align="right": inside the capsule's right end instead, for a capsule
    whose centre sits under another callout's widget).

    For a row with a full-width line right under it (v1.4.3: the SLDEA
    tab's "Camera for this run" line, #348). place_badge's soft list leaves
    out widgets wider than 70 % of the shot, or nothing on a full-width row
    could ever be badged, so a plain "bottom" badge landed ON that line and
    hid its words. Anchored to the line itself rather than to fixed
    coordinates, so it follows the line when the tab grows. A line that is
    gone is a miss, like any other spec text. annotate() draws no arrow
    from such a badge, because the arrow would cross the line."""
    x, y, w, h = rect
    line = find(img, text)
    if line is None:
        print(f"  !! no match for {text!r} in {img['name']} (badge_below)")
        MISSES.append((img["name"], text))
        return x + w / 2, y + h + 30
    by = line["y"] + line["h"] + r + 2
    bx = x + w - r if align == "right" else x + w / 2
    return (min(max(bx, r + 3), img_w - r - 3),
            min(max(by, r + 3), img_h - r - 3))


def covered_text(img, badge, own, r=16, slack=3):
    """Texts of the widgets a badge sits on, other than its own capsule's.

    Advice for whoever runs the build, printed and never fatal: some
    badges sit on a capsule border on purpose. Before v1.4.3 nothing
    reported a badge that hid text at all, and one hid a whole line."""
    bx, by = badge
    bb = [bx - r + slack, by - r + slack, 2 * (r - slack), 2 * (r - slack)]
    hits = []
    for w in img["widgets"]:
        t = w["text"].strip()
        if not t or t == "__tabstrip__" or w["class"] in ("TLabelframe",
                                                         "Labelframe"):
            continue
        box = [w["x"], w["y"], w["w"], w["h"]]
        if rects_overlap(bb, box, pad=0) and not rects_overlap(box, own,
                                                               pad=-6):
            hits.append(t)
    return hits


def annotate(name, spec):
    want = spec.get("source", name)
    if want not in images:
        # Loud, with the list, rather than a bare KeyError: this is what a
        # half-finished tab rename looks like from here -- the spec keys on
        # a shot slug capture.py no longer writes.
        sys.exit(
            f"annotate.py FAILED -- spec {name!r} wants shot {want!r}, which "
            "is not in widgets.json.\n"
            f"  Captured: {', '.join(sorted(images))}\n"
            "  Tab shots are named tab_<slug> from gui.py MANUAL_TABS. Fix "
            "the S[...] key, or re-run the capture stage (README.md).")
    src = images[want]
    im = Image.open(os.path.join(
        SHOTS, os.path.basename(src["file"]))).convert("RGB")
    d = ImageDraw.Draw(im)
    img_w, img_h = im.size

    resolved = []
    for c in spec["callouts"]:
        rect = resolve(src, c)
        if rect is None:
            continue
        rect = [rect[0] - 5, rect[1] - 5, rect[2] + 10, rect[3] + 10]
        resolved.append((rect, c["label"], c))

    # A capsule round a widget on the window's edge ran off the shot and
    # lost its outline there: the overview's status bar and version label
    # (5 and 6) were cut by the image's bottom edge (v1.4.6, #477). The
    # canvas grows instead, transparent, so the page shows through and
    # the screenshot itself is untouched. Every coordinate shifts with it.
    pads = edge_pads([r for r, _, _ in resolved], img_w, img_h)
    if any(pads):
        pad_l, pad_t, pad_r, pad_b = pads
        canvas = Image.new("RGBA", (img_w + pad_l + pad_r,
                                    img_h + pad_t + pad_b), (0, 0, 0, 0))
        canvas.paste(im, (pad_l, pad_t))
        im = canvas
        d = ImageDraw.Draw(im)
        img_w, img_h = im.size
        ox, oy = src.get("client_offset", [0, 0])
        src = dict(src, client_offset=[ox + pad_l, oy + pad_t],
                   widgets=[dict(w, x=w["x"] + pad_l, y=w["y"] + pad_t)
                            for w in src["widgets"]])
        resolved = [([r[0] + pad_l, r[1] + pad_t, r[2], r[3]], lab, c)
                    for r, lab, c in resolved]
        print(f"  {name}: canvas grown by {pads} (left, top, right, "
              "bottom) for capsules on the window's edge")

    occupied = [r for r, _, _ in resolved]
    soft = [[w["x"], w["y"], w["w"], w["h"]] for w in src["widgets"]
            if w["text"].strip() and w["w"] < img_w * 0.7]
    legend = []
    placed = []
    for i, (rect, label, cspec) in enumerate(resolved, 1):
        x, y, w, h = rect
        radius = min(18, h // 2 + 6)
        # white halo then red capsule
        d.rounded_rectangle([x, y, x + w, y + h], radius=radius,
                            outline=WHITE, width=6)
        d.rounded_rectangle([x, y, x + w, y + h], radius=radius,
                            outline=RED, width=3)
        others = [o for o in occupied if o is not rect]
        if "badge_at" in cspec:
            bx, by = client(src, *cspec["badge_at"])
        elif "badge_below" in cspec:
            bx, by = badge_below(src, rect, cspec["badge_below"], img_w,
                                 img_h, align=cspec.get("badge_align",
                                                        "center"))
        else:
            bx, by = place_badge(rect, others + placed, img_w, img_h, soft,
                                 side=cspec.get("badge_side"))
        placed.append([bx - 16, by - 16, 32, 32])
        for t in covered_text(src, (bx, by), rect):
            print(f"  ?? {name} badge {i} covers {t[:60]!r}")
        # arrow from badge edge to capsule edge
        tx = min(max(bx, x), x + w)
        ty = min(max(by, y), y + h)
        dx, dy = tx - bx, ty - by
        dist = math.hypot(dx, dy)
        # No arrow from a badge_below badge: it would cross the line the
        # badge was moved under, and its white halo erased a letter at
        # each crossing. The badge sits straight under its own capsule.
        if dist > 24 and "badge_below" not in cspec:
            ux, uy = dx / dist, dy / dist
            sx, sy = bx + ux * 18, by + uy * 18
            ex, ey = tx - ux * 2, ty - uy * 2
            d.line([sx, sy, ex, ey], fill=WHITE, width=6)
            d.line([sx, sy, ex, ey], fill=RED, width=3)
            # arrowhead
            for base, color in ((11, WHITE), (9, RED)):
                px, py = -uy, ux
                pts = [(ex, ey),
                       (ex - ux * base + px * base * 0.55,
                        ey - uy * base + py * base * 0.55),
                       (ex - ux * base - px * base * 0.55,
                        ey - uy * base - py * base * 0.55)]
                d.polygon(pts, fill=color)
        d.ellipse([bx - 17, by - 17, bx + 17, by + 17], fill=WHITE)
        d.ellipse([bx - 15, by - 15, bx + 15, by + 15], fill=RED)
        tb = d.textbbox((0, 0), str(i), font=FONT)
        d.text((bx - (tb[2] - tb[0]) / 2, by - (tb[3] - tb[1]) / 2 - tb[1]),
               str(i), font=FONT, fill=WHITE)
        legend.append({"n": i, "label": label})

    out = os.path.join(OUT, name + ".png")
    im.save(out, optimize=True)
    print(f"annotated {name}: {len(legend)} callouts")
    return {"file": out, "legend": legend}


legends = {}
for name, spec in S.items():
    legends[name] = annotate(name, spec)

LEGENDS_PATH = os.path.join(OUT, "legends.json")
if MISSES:
    # FAIL CLOSED (2026-08-07). An unmatched callout used to cost only the
    # "!! no match" line above: the capsule and its legend row vanished from
    # the shipped manual and the build still said DONE — the 📏 Calibrate…
    # callout was lost exactly that way when the button grew " / re-anchor"
    # (`#215`). And a legends.json from a PREVIOUS run must not survive the
    # failure either, or a chained build_manual.py would assemble the manual
    # from stale legends as if nothing were wrong — so it is removed, which
    # stops build_manual.py at its own front door.
    if os.path.exists(LEGENDS_PATH):
        os.remove(LEGENDS_PATH)
    print(f"\nFAILED — {len(MISSES)} callout string(s) matched no widget; "
          f"legends.json removed so build_manual.py cannot run:")
    for img_name, t in MISSES:
        print(f"  - {img_name}: {t!r}")
    print("Renamed control → give its spec in the S[...] tables the literal "
          "on-screen text=. Stale screenshots → re-run the capture stage "
          "first (README.md).")
    sys.exit(1)

with open(LEGENDS_PATH, "w", encoding="utf-8") as f:
    json.dump(legends, f, indent=1, ensure_ascii=False)
print("DONE")
