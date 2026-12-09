# Digital Multitool

Python tool for SCPI-based control of bench-top lab instruments (repo historically named SCPI_Control). Targets a USB-TMC + USB-serial bench currently consisting of:

| Instrument | VID:PID | Class | Transport |
|---|---|---|---|
| B&K Precision 894 LCR meter | `0x0471:0x2827` | `BK894` | USB-TMC |
| Tektronix MSO24 oscilloscope | `0x0699:0x0105` | `TekMSO24` | USB-TMC |
| B&K Precision 4055B signal generator | `0xf4ec:0xee38` | `BK4055B` | USB-TMC |
| B&K Precision 9174B DC power supply behind CP2102 USB-UART | `0x10c4:0xea60` | `BK9174B` | USB-serial (`/dev/ttyUSB0`) |

A B&K Precision 5493C bench multimeter is also on the bench; its USB never enumerates (known hardware issue), so it is driven over the lab network by the `BK5493C` class instead (LAN-only, port 45454).

**New student at the bench?** Follow [`docs/SLDEA_QUICKSTART.md`](docs/SLDEA_QUICKSTART.md): one page from an unpowered rig to an exported plot.

## Architecture

USB-TMC instruments are accessed through `pyvisa.ResourceManager('@py')` (the pyvisa-py backend, which talks libusb via pyusb). The kernel `usbtmc` driver is **blacklisted** so libusb can claim the devices without driver contention. Instrument classes auto-discover by VID/PID via PyVISA's resource list -- callers do not pass device paths:

```python
from instruments import BK894, TekMSO24, BK4055B

lcr   = BK894()
scope = TekMSO24()
sg    = BK4055B()
```

Pass an explicit resource string only to disambiguate when multiple units of the same model are connected:

```python
lcr = BK894(resource='USB0::1137::10279::ABCDEF::0::INSTR')
```

The CP2102-connected DC supply is reached over `/dev/ttyUSB0` via pyserial (lazily imported by `instruments.BK9174B`; `pyserial` is in `requirements.txt`).

## Setup

### System-level (Linux, root)

1. Blacklist the kernel `usbtmc` driver so pyvisa-py can claim USB-TMC devices via libusb:

   ```
   echo 'blacklist usbtmc' | sudo tee /etc/modprobe.d/blacklist-usbtmc.conf
   sudo modprobe -r usbtmc 2>/dev/null || true
   ```

2. Grant non-root access to the USB devices. Example `/etc/udev/rules.d/99-usbtmc.rules`:

   ```
   # B&K Precision 894 LCR (Philips/NXP-assigned VID)
   SUBSYSTEM=="usb", ATTR{idVendor}=="0471", MODE="0666"

   # Tektronix MSO24
   SUBSYSTEM=="usb", ATTR{idVendor}=="0699", MODE="0666"

   # B&K Precision 4055B sig gen (Siglent OEM VID)
   SUBSYSTEM=="usb", ATTR{idVendor}=="f4ec", MODE="0666"

   # CP2102 USB-UART (DC supply)
   SUBSYSTEM=="tty", ATTRS{idVendor}=="10c4", ATTRS{idProduct}=="ea60", MODE="0666"
   ```

   **NOTE:** udev rules do not support inline trailing `#` comments. Keep `#` only at the start of a line.

   Reload and re-enumerate:

   ```
   sudo udevadm control --reload
   # Replug each instrument so the new rules apply (an `add` event re-evaluates MODE).
   ```

### Python environment

```
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

PyVISA `1.16+` requires Python `3.10+`, which is why this project uses Python 3.11 rather than RHEL9's default 3.9.

## Run

```
.venv/bin/python gui.py
```

The Tk GUI auto-connects on launch and exposes per-instrument tabs. Re-enumeration is one click per instrument.

For a headless smoke test of the transport stack:

```
.venv/bin/python instruments.py
```

This lists all PyVISA-visible USB-TMC resources, then instantiates each known class and prints its `*IDN?` response.

### When a window freezes

The main window, Edge Review and the plot window log every freeze longer than 0.3 s to a local file, `tk_stall.log`, beside the launcher's own log: on Linux in the same folder as `launch.log` (`~/.cache/scpi_control`, or `$SCPI_CACHE` when that is set), on Windows in `%LOCALAPPDATA%\scpi_control`. Each `STALL` record names the window, how long it froze, the code it was stuck in, and the CPU time its Tk thread used meanwhile: close to the freeze's length means the window was computing; close to zero means it waited on a file, an instrument or a lock, or the PC was too busy (Linux records carry the load average). With any freeze report, send `tk_stall.log` and, if there is one, `tk_stall.log.1`: after a busy day the freeze may already have moved there. `SCPI_STALL_LOG=0` switches the logger off, and `SCPI_STALL_LOG=<file>` writes somewhere else; a bare file name lands in that same folder, never in the folder the app was started from (`tk_stall.py`).

### When a program from the SLDEA tab does not open

Edge Review, the Edge tuner, the plot window and the video review each run as a program of their own. The status bar says "<program> starting on <run>…" until the program has run for 2 s, then "<program> opened on <run>". A program that stops with an error before then is said on the status bar and in a box with its exit code and the last lines it printed; during an SLDEA run only the status line says it at once, and the box waits until the run has ended, so it never stands in front of ■ Abort. A program closed normally in that time reads "<program> closed on <run>". The app keeps watching after "opened", up to 30 s from the start: on some Windows PCs a Python start is held about 5 s, so a window can read "opened" while it is still starting (#473). A program that stops with an error in that time is said the same way, as "<program> stopped on <run> within N s of starting", with the same box held the same way; one closed normally then is not said. A program that stops later than that is not said. Everything such a program prints goes to a log file of its own, one per start, in `launch_logs` in the same local folder as `tk_stall.log` (`~/.cache/scpi_control/launch_logs` or `$SCPI_CACHE/launch_logs` on Linux, `%LOCALAPPDATA%\scpi_control\launch_logs` on Windows); the box names the file. Logs older than a week are removed at the next start. Until #429 that output went to the app's own output, which is `launch.log` on the lab PCs (`launch_check.py`).

## Running on Windows

Instrument control is **Linux-only** (the pyvisa-py/libusb/udev stack lives on the bench box), but the app itself is cross-platform: on Windows the instrument tabs are view/edit-only (a note says so; presets and bench profiles can still be prepared and are shared via the ShareDrive), while **Battery Data** and **Webcam** are fully functional.

Windows lab PCs with the ShareDrive mapped launch via **`_software\Launch_SCPI_Control_Windows.bat`** (double-click; reference copy in `deploy/`). First run needs Python 3.10+ installed and internet — it creates a local venv and installs the requirements (the share's `pylibs` are Linux binaries); later runs sync only when the version stamp changes, exactly like the Linux local-cache launcher.

### SLDEA tuning session on Windows

The edge tuner (`sldea_tuner.py`) is a standalone Tk program rather than a tab, and it touches no instruments — so any Windows PC holding a copy of the run data is a fine place to tune. Double-click **`_software\Tune_SLDEA_Windows.bat`** (reference copy in `deploy/`), or drag a run folder onto it. It reuses the main launcher's venv when one exists, otherwise builds a small one with just `numpy`, `opencv-python-headless` and `matplotlib` — the tuner's only real dependencies.

From a checkout, the same thing by hand:

```
py -3 -m venv .venv
.venv\Scripts\pip install numpy opencv-python-headless matplotlib
.venv\Scripts\python sldea_tuner.py "C:\SLDEA\SLDEA_20260721_1430"
```

Python must have been installed with the **"tcl/tk and IDLE"** option ticked. Check the whole stack without needing a window first — this renders headless and prints the areas it found:

```
.venv\Scripts\python sldea_tuner.py --selftest tuner_selftest.png
```

A run directory is what the SLDEA tab writes: `data.csv` (needs the `frame_file`, `tag` and `nominal_kV` columns) plus `frames\`, and optionally `setup.txt`, `run.log` and `telemetry.csv`. `telemetry.csv` is the continuous monitor log — one row per watchdog sample (~2 Hz), with `t_s`, `nominal_kV`, `measured_kV`, `measured_uA` and a status column per monitor, plus event rows marking each snapshot and any breakdown trip. It is a **sidecar**: nothing reads it to measure anything, `data.csv` is still the run, and a run recorded before this existed (or with the telemetry box unticked) is complete without it. The CSV may also be named `data1.csv`, `data2.csv` and so on — Excel refuses to open two workbooks with the same filename, so renaming copies is normal, and every reader here accepts it (an exact `data.csv` wins if both are present). Copy the folder to local disk before tuning — **Save writes the tuned values into that run's `setup.txt`**, and every slider drag re-reads the frames, which is slow over SMB.

The three bench runs under `Recordings\SLDEA_data` are hardcoded as shortcuts `1`, `2` and `3` (`sldea_edge.BENCH_RUNS`) — `sldea_diag.py 1`, `sldea_tuner.py 2`, or `.\deploy\Tune_SLDEA_Windows.bat /diag 3` — so the long OneDrive path never has to be typed. The shortcut root is picked from the machines the OneDrive folder is synced to (bench PC and analysis PC); entries whose path does not exist are ignored, so the shortcuts are inert anywhere else. Detection itself, its decision history, and what the confidence number does and does not certify are documented in `SLDEA_HANDOFF.md`.

Pass the run folder explicitly and the tuner opens on exactly that run; a path that does not resolve stays a hard error (exit 2) rather than quietly opening something else, so the SLDEA tab's button and the launchers can never land on the wrong run. With **no** argument it opens on the newest run under `%SCPI_SLDEA_DIR%` (the Linux share path when that is unset) and the window's **Run:** box lists the others with **Browse…** for anywhere else — so an empty or wrongly-pointed `SCPI_SLDEA_DIR` now opens the picker instead of exiting. Setting it once — `setx SCPI_SLDEA_DIR "C:\SLDEA"`, new shell required — makes the no-argument form and the SLDEA tab's **🎚 Tune params…** button resolve the newest run under it. Autodiscovery treats any sub-folder holding a run CSV as a run, whatever it is called — bench names like `P3_1_2.5mL_20260728` included. When the directory itself holds no runs, the run list looks exactly one level down, into the sub-folder holding the most — a campaign that arrives as one wrapper folder is the normal case, not a special one.

One data trap worth knowing: the first loadable panel is used as the difference baseline, so if the run's baseline frame is missing or unreadable the mid-run frame silently becomes the reference and every outline is wrong. Check that the panel labelled `baseline` really shows the 0 kV image.

Saved settings live in the run's `setup.txt`, so the review pass uses exactly what was tuned:

```
.venv\Scripts\python sldea_edge_gui.py "C:\SLDEA\SLDEA_20260721_1430" --auto
```

### When a run will not tune

Sliders cannot fix a run whose signal is not where the detector is looking. Before spending another session dragging them, measure it:

```
python sldea_diag.py "C:\SLDEA\SLDEA_20260721_1430"
```

or `deploy\Tune_SLDEA_Windows.bat /diag`, which uses the same environment (from PowerShell, prefix it: `.\deploy\Tune_SLDEA_Windows.bat /diag` — PowerShell will not run a bare script name from the current directory). The diagnostic opens no window, so unlike the tuner it does not need a Python built with tkinter. It writes `sldea_diag.txt` / `.json` / `.png` into the run folder, changes nothing, and reports:

- **repeatability** — the run's own control experiment, needing no new data: two snapshots at the same nominal kV, seconds apart, hold the same scene in the same state, so whatever separates them is the instrument rather than the device. When that floor is as large as the difference against the baseline, no threshold anywhere can work and the fix belongs at capture time.
- **photometry** — the mean ROI difference as it stands, after the scalar `norm_bg` gain the detector applies, and after a gain+offset fit on matched quantiles. When the last is far below the first, the difference was mostly an exposure mismatch and never measured the device — every threshold is then set on a pedestal many σ tall. The lowest-voltage frame is the control: nothing has activated there, so whatever it differs by is the artifact.
- **drift** — phase correlation baseline→frame, and how much of the difference energy disappears once that shift is undone. `candidates()` normalises brightness but never registers geometry, so rig or camera movement rings every hard edge in the scene and reads as change. A large shift that registration cannot cash in is reported as what it is — an unconstrained estimate, not drift.
- **which map separates** — the same ROI scored as a raw difference, a registered difference, and a dense wrinkle map (local Laplacian energy vs the baseline). 0 means one noise population, where no threshold exists that splits active from inactive; 1 means two clean ones. Whichever wins is what the detector *should* be segmenting — the number that matters when the DEA wrinkles without expanding, because difference-imaging then has nothing to find.
- **threshold transfer** — the per-frame Otsu value across the run. All three candidate tiers are multiples of it, so when it swings, a setting tuned on one frame is a different cut on the next.
- **step behaviour** — area swept against threshold, showing where the 21×21 merge close bridges patches and the area jumps.
- **the gate** — ROI diff p99 against `min_diff` per frame, and every threshold restated in units of the sensor's own σ, since a gray-level constant does not transfer between runs, cameras or exposures.

`python sldea_diag.py --selftest out.png` runs it against synthetic runs — one that expands, one that only wrinkles, one that drifts — without needing any data.

In `sldea_diag.png` the top row's three maps run from pale (the map's lowest value) to dark (its highest), and each has a color bar in its own units: gray levels for the two differences, the texture ratio for the wrinkle map. On the wrinkle map 1.0 means as textured as the baseline and below 1.0 smoother, so its pale end means no more texture than the baseline, or smoother; the bar shows where 1.0 falls. A map with no variation at all, as from a frozen camera, draws pale. An older sheet in a run folder may read differently: before v1.4.6 the maps were magma, where bright meant more, and v1.4.6's sheets have dark = more but no color bar.

### Plotting runs against each other

`sldea_plot.py` puts one or several runs on one figure — active area vs kV (`--mode area`, the default), or current or power, which work on raw unreviewed runs too. Every export writes three files off one stem: the figure, the tidy per-snapshot CSV that is the figure's evidence, and a `.figspec.json` sidecar that re-renders it later (`--from-spec`). The figure is a PNG at `--dpi` (300 by default; 50–1200, refused outside it rather than clamped) or an SVG with `--format svg`; the CSV and the sidecar are written for both. The window greys its dpi box under SVG — a vector file has no dots per inch to set — and the figspec records format and dpi, so a re-render is the same file and not merely the same picture.

It is no longer command-line-only: **📊 Plot runs…** on the SLDEA tab opens the same tool as a window (`sldea_plot_gui.py`, or `sldea_plot.py --gui`) — pick the runs, tick what to draw, watch it redraw, then Export. The preview draws only; nothing reaches disk until Export, which names the files it wrote and the format, resolution and size it wrote them at. Exporting inside a checkout, keep the default `sldea_plot` stem: a custom `--stem` is not covered by `.gitignore`.

## Repository layout & tests

- Repo root: the application modules — the Tk app and its tabs (`gui.py`, `battery_tab.py`, `webcam.py`, `ui_widgets.py`, `tk_fontfix.py`), the instrument drivers (`instruments.py`), the arb/export/format/profile libraries, and the SLDEA measurement chain (`sldea_*.py` — capture profile, edge detection, Edge Review, tuner, diagnostic, plotter, trace), plus `version.py`.
- `tests/` — **headless** test suites plus their fixture files; no instrument needed. Run them all with:

  ```
  .venv/bin/python run_tests.py
  ```

  or any single suite directly (`.venv/bin/python tests/test_arb_bin.py`).
- `bench/` — hardware-in-the-loop and manual scripts (scope/sig-gen loop tests, the arb editor demo). These need instruments connected and are run deliberately, one at a time; see `BENCH_TEST.md`. Historical bring-up and wedge-isolation probes live in `bench/archive/` — **`bench/archive/test_arb_usb_probe.py` intentionally wedges the 4055B** (front-panel power cycle to recover).
- `presets/` — shared instrument presets, arb library, bench profiles and SLDEA run presets. **Not part of the repo**: it is `.gitignore`d and created at runtime under the working directory, which the launchers set to the ShareDrive so bench users share one copy. When the share is unreachable a write lands in a per-user local copy instead and the status bar says so (`presets_path.py`) — so a checkout never has a `presets/` to commit.

## Webcam tab

The **Webcam** tab provides live preview plus snapshot, interval, and stepped capture for a USB (UVC/V4L2) camera:

- **Live preview** at ~20 fps with an optional variance-of-Laplacian focus score overlay.
- **Snapshot** saves the current frame (timestamped) to the chosen folder.
- **Interval capture** saves a frame every *N* seconds (optionally for a fixed count).
- **Stepped capture** steps a signal-generator parameter (CH1/CH2 DC offset or amplitude) from start→stop by a step, dwells, and captures a frame at each value — useful for characterizing something optical vs. drive level. It can also log a `*_focus.csv` of the focus score per step. (The sweep drives the signal generator; the BK 9174B supply has its own tab and is not part of stepped capture.) **A sweep and an SLDEA run never write the same SG channel:** the SLDEA tab's ▶ Run refuses to start while a sweep is writing its channel (or while a timed capture or camera adjustment is running), and only asks when the sweep is on the other channel. A sweep also stops, rather than write, when it reaches a level on the channel a LIVE run owns.

Capture needs `opencv-python-headless`, `Pillow`, and `numpy` (in `requirements.txt`); the tab degrades to an install hint if they're missing. Capture logic lives in `webcam.py` (device probing, focus metric, filename/step planning are pure and headless-tested in `tests/test_webcam.py`); the Tk tab is in `gui.py`.

## Battery Data tab

Post-processes battery-cycler exports (`.xls`/`.xlsx` from the Chinese-language tester) — **not an instrument tab**, pure file processing. Adapted from the lab's standalone tool ([Pingwinos40/BatteryProcessing](https://github.com/Pingwinos40/BatteryProcessing)) with identical output (parity verified byte-for-byte against the original on a real 60k-row export):

- **Load** skips the Info/Cycle sheets, concatenates the Detail sheets, and translates Mandarin headers + status labels (both proper UTF-8 and GBK-garbled forms).
- **Export Processed CSV**, **Batch Plot** (per-cycle V-t and V-Q PNGs at 300 dpi), and **Custom Plot** (any axes, cycle filter, line/scatter, color-by-status, embedded preview).

Processing lives in `battery_process.py` (pure, headless-tested in `tests/test_battery_process.py`); the tab is `battery_tab.py`. Needs `pandas`, `matplotlib`, `openpyxl` (in `requirements.txt`); the tab degrades to an install hint without them.

## Adding a new instrument

1. Look up its USB VID/PID (`lsusb` or `dmesg`).
2. Subclass `VisaInstrument`, set `VID`, `PID`, and (optionally) `TIMEOUT_MS`.
3. Add SCPI method wrappers as needed.
4. Add a corresponding line to the udev rules file (per VID) and reload udev.
5. Replug the instrument so udev re-applies the MODE.

## Known instrument quirks

- **BK 894 USB serial-number descriptor is malformed.** The meter reports non-ASCII garbage as its USB SerialNumber string descriptor; PyVISA passes it through verbatim, so resources show up with binary cruft in the serial field of the resource string. The true serial is reported correctly via `*IDN?`. `BK894.__init__` ignores the descriptor serial and addresses by VID/PID under the hood, so this is cosmetic only.
- **BK 894 AC test-level command is plain `:VOLT`.** Set with `:VOLT <v>` and read with `:VOLT?` (bench-verified 2026-06-16). Both `:LEV:VOLT` and the E4980A-style `:VOLTage:LEVel` (`:VOLT:LEV`) are **silently rejected** on this unit — the level just stays put. The meter clamps the level at **2.0 V** (so the valid range is 0.01–2.0 V) and the frequency at **500 kHz**.
- **BK 4055B SCPI uses Siglent SDG dialect.** B&K rebadged this from the Siglent SDG2000X series. Commands like `C1:BSWV WVTP,SINE` follow the Siglent SDG programming manual. Most commands match, but the BK-specific manual should be the authoritative reference for production work.
- **BK 4055B mis-parses decimal-suffixed numeric parameters.** `C1:BSWV DUTY,50.0` lands as **5%** duty (bench-verified 2026-06-11; the firmware appears to read the digits in 0.01% units). Always send plain decimals with no trailing `.0` and no scientific exponent — `BK4055B._fmt_param` does this for every numeric parameter; route new SCPI through it.
- **BK 4055B is slow to answer queries right after a multi-parameter write.** A `BSWV?` immediately after a chained `BSWV` set can exceed a 2 s VISA timeout (`VI_ERROR_TMO`). The driver uses a 5 s timeout and the GUI waits 0.2 s before read-back.
- **BK 4055B USB commands are hard-capped at 52 bytes (firmware 1.01.01.33R3).** Bench-verified 2026-07-02, three ways: (1) any USBTMC Bulk-OUT transfer spanning more than one 64-byte USB packet — even a whitespace-padded pure-ASCII `*IDN?` — **hard-wedges the firmware**: writes are accepted into the void, every read times out, and only a **front-panel power cycle** recovers it (USBTMC `INITIATE_CLEAR`, `*RST`, USB reset, and a VBUS hub-port power-cycle all fail; the instrument is self-powered). This is why EasyWaveX freezes the box. (2) Chaining a command across multiple single-packet USBTMC messages (EOM only on the last) does **not** wedge but does **not reassemble** either — the first message is processed as the whole command and the continuations are silently dropped (`WVDT?` readback showed a 2 KB upload stored as its first 24 data bytes; the waveform *name* registers, which makes truncation easy to miss). (3) Bulk-IN is unaffected — multi-KB query responses read back fine. Net: every USB command must fit 52 bytes (64-byte packet minus the 12-byte USBTMC header), newline included. The driver enforces this: `BK4055B.write` raises on oversized commands instead of wedging the box, and `set_basic_wave` auto-splits long `BSWV` chains (a full `WVTP,SQUARE,...,DUTY,50,PHSE,0` chain is 56 bytes — over the cap).
- **BK 4055B arbitrary waveforms: LAN only, minimal `WVDT` header, TrueArb.** Because of the 52-byte USB cap, `upload_arb` **refuses over USB** — connect the box via Ethernet and open it as `BK4055B(resource='TCPIP0::<ip>::INSTR')` (the tinylabs SDG2000X library demonstrates WVDT works over LAN). The 4055B also **silently rejects** the official Siglent 16-bit-arb app-note header (`FREQ,<f>,TYPE,8,AMPL,<a>,OFST,<o>,PHASE,<p>`) — alive but nothing stored (bench-verified 2026-07-02). Only the **minimal form** stores: `C<n>:WVDT WVNM,<name>,WAVEDATA,<int16 LE>` — sample bytes follow `WAVEDATA,` directly (not an IEEE block), no `LENGTH`, no trailing terminator. Set level/offset afterwards via `BSWV` and play short custom arbs via **TrueArb** (`C<n>:SRATE MODE,TARB,VALUE,<Sa/s>`), where output frequency = sample_rate ÷ num_points. `BK4055B.upload_arb` defaults to a **1024-point (~2 KB) buffer**. Self-tests: `bench/test_arb_chained.py --sg <1|2> --resource 'TCPIP0::<ip>::INSTR'` (upload + `WVDT?` readback byte-compare + TrueArb round-trip; readback is the *only* proof of storage), `bench/test_arb_scope.py --sg <1|2>` (sig gen → scope; needs `--resource` or `SCPI_SG_LAN` for the upload), `bench/archive/test_arb_upload_only.py` / `bench/archive/test_arb_usb_probe.py` (historical wedge isolation — the probe deliberately wedges the box), and headless `tests/test_arb_transport.py`.
- **No LAN? Export a .bin straight to a flash drive (preferred).** The 4055B recalls arb waveforms from a FAT flash drive in its **front USB port** (Store/Recall). The file format is headerless — **exactly 16,384 little-endian int16 samples, full scale ±32767, 32,768 bytes, no metadata** (reverse-engineered 2026-07-06 from a known-good lab file, committed as `tests/arb_bin_reference_9step.bin`; `tests/test_arb_bin.py` rebuilds it byte-identically). The file carries the *shape only* — set frequency/amplitude/offset on the front panel after recalling. The arb editor's **"Export .bin for 4055B flash drive…"** button writes it (`arb_bin.py`) and tells you the front-panel settings that reproduce the editor view. The dialog live-detects a stick mounted on this PC (`/run/media/<user>/…`) and offers one-click **"Save to flash drive"** (fsync'd; eject before pulling). This bypasses EasyWaveX entirely.
- **No LAN? Use the EasyWaveX flash-drive workflow.** The arb editor's **"Export for EasyWaveX (flash drive)…"** button writes the waveform in the exact CSV template EasyWaveX requires (`easywave_export.py`; byte-verified against the lab's template, kept as `tests/easywavex_template.csv`): CRLF line endings, `data length,16384` + `frequency`/`amp`/`offset`/`phase` header, 7 blank lines, `xpos,value`, exactly 16,384 1-based rows. Defaults follow the lab rules — frequency = 1/T_total, amp = highest voltage value (**1 V in the file = 1 kV at the Trek output**), offset = amp/2, phase 0. Nothing is sent to the instrument: copy the CSV to a flash drive and import it in EasyWaveX manually. Headless self-test `tests/test_easywave_export.py` rebuilds the lab template byte-identically.
- **Tektronix MSO24 frequency measurement needs `FREQUENCY`, not `FREQ`.** The `MEASUREMENT:IMMED:TYPE` token must be `FREQUENCY`; `FREQ` is accepted without error but returns a garbage ~2 Hz value (bench-verified 2026-06-16). The amplitude/mean/period/pk2pk tokens are fine. `TekMSO24.get_all_measurements` uses the correct token. Run `bench/test_siggen_scope.py --sg <1|2>` (sig gen → scope BNC) to self-test the measurement path. **HV warning:** on the SLDEA bench SG CH1 feeds the Trek, where 1 V at the SG is 1 kV at the fixture, and this plan reaches 1.5 V peak. Move the BNC off the Trek control input first, or switch the Trek HV off at its front panel. Every bench script that writes to the SG (`test_siggen_scope.py`, `test_arb_scope.py`, `test_arb_scope_lan.py`, `test_arb_chained.py`) has no default channel. It takes the SG resource from `--resource`, else `SCPI_SG_LAN`, else USB discovery. It shows the channel (and, for the ones that switch the output on, the peak volts) and waits for a typed `yes` before any write to the SG. On every exit after that, including Ctrl+C, Ctrl+Z, SIGTERM and a closed terminal, it sends offset 0 V and then output OFF for the channel (#525). It does not read them back: check the SG front panel. A killed (SIGKILL), Ctrl+\ (SIGQUIT) or crashed script cannot do that: switch the Trek HV off.
- **DFK 37BUX250: a camera that stops answering can be held by a leftover `v4l2-ctl`, and then `lsusb` hangs** (bench 2026-11-03). After USB protocol errors (`uvcvideo ... Non-zero status (-71)` in `journalctl -k`) the stream goes silent without `v4l2-ctl` exiting. Before the fix in the 2026-11-03 `SLDEA_DECISIONS.md` entry, the Webcam preview froze the window on that silent stream, and an app killed then left its `v4l2-ctl` behind under the user's `systemd --user`. A disconnect then hangs in the kernel (`uvc_disconnect` in a hung-task trace) until that process goes, `/dev/video0` disappears, `lsusb` blocks reading the camera's `product` string, and **every** user has no camera. That is a leftover process, not one account "taking" the camera. Recovery: `ps -eo user,pid,cmd | grep v4l2-ctl`, kill it (`sudo kill <pid>` when another user owns it), then unplug and replug the camera, because a reboot does not power-cycle it and its -71 state survives one. Every `v4l2-ctl` the app starts now runs under `setpriv --pdeathsig KILL`, so a killed app takes its stream with it.
- **DFK 37BUX250: the stream's `--set-fmt-video` resets the frame rate `--set-parm` set** (measured 2026-11-03). `V4L2BayerCamera.open` sets the rate in a separate call (see the magenta-checkerboard note in `webcam.py`), and the streaming call's format set then puts the camera back at its 1920 × 1080 maximum: about 160-170 fps raw (330 MB/s through the pipe), whatever `fps` asked for. The readers keep only the newest frame, so nothing is recorded wrong, but the requested rate does not take effect.
