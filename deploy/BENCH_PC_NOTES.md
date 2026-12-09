# Bench PC operational notes (RHEL 9 box `hc18kx2`)

Notes for whoever maintains the lab machine. Application code is documented
in the top-level README; this file covers the **desktop/OS side**: how the
app gets launched, why start-up takes as long as it does, and the shared
kiosk-account behaviour.

## Launch chain

Desktop icon / app-grid entry → `/usr/local/bin/scpi-launch.sh` (installed by
`~/install_lab_launchers.sh`) which tries, in order:

1. **The share** — `/mnt/shareDrive/_software/launch_gui.sh`. Probed by
   *reading a byte* (`head -c 1`), not `test -r`: on 2026-07-20 `test -r`
   succeeded against a dead NAS and the launch then died with "Host is down"
   without ever reaching a fallback.
2. **GitHub** — if the share is down but the internet is up, pull the latest
   code and run it locally (`/usr/local/bin/scpi-from-github.sh`; canonical
   copy `deploy/scpi_from_github.sh`). Gated on a quick `git ls-remote` so a
   full internet outage falls through fast. This is the share-outage backup:
   GitHub is over the internet, not the LAN share host, so it works when the
   Win11 share box is down. Clones to `~/.cache/scpi_control_git` (local
   disk — git corrupts packfiles on CIFS), reuses the existing
   `~/.cache/scpi_control/pylibs` for deps (or builds a local venv if there
   is none), and runs with cwd on the local presets root so presets persist.
   Anyone can run it by hand any time: `bash ~/scpi_from_github.sh`.
3. **This user's local cache** — `~/.cache/scpi_control`, kept up to date by
   the share launcher (can be stale — hence GitHub is tried first). Run with
   the working directory at `~/.local/share/scpi_control`, so `presets/`
   resolves to the same folder the app itself falls back to (see
   `presets_path.py`) and work done during an outage is not lost.
4. **A developer clone** at `~/projects/SCPI_Control`, if one exists.
5. Otherwise a visible zenity/notify error — never a silent nothing.

`launch_gui.sh` itself (share-only file; reference copy: `launch_gui.sh.reference`)
mirrors the app to the local cache **only when `version.py`'s stamp changed**,
then runs Python from local disk while keeping the working directory on the
share so presets stay shared between users.

**Restart now goes back through the launcher (2026-09-24).** `Tools → Update
Software…` deploys to the share, not to anyone's cache, and only `launch_gui.sh`
refreshes the cache. Restart now used to re-exec the app's own command line,
which is the *cached* `gui.py` with the cached `PYTHONPATH`, so it came back as
the version that was already running. This was reproduced against the reference
copy on 2026-09-24. The bench check is pending: see *Bench check for Restart
now* at the end of this section.

Now, when the app runs from `${SCPI_CACHE:-$HOME/.cache/scpi_control}/SCPI_Control`,
Restart runs what a click on the icon runs, `bash /usr/local/bin/scpi-launch.sh`
(`relaunch.py`). It is on local disk and probes the share with a timed read. On a
working share it runs `launch_gui.sh`, which re-syncs the cache (about 25 s, under
the launcher's update window) and starts the new version. On a dead share it falls
back as the icon does and says so. A PC without that desktop launcher runs
`bash /mnt/shareDrive/_software/launch_gui.sh` directly, but only if a byte of it
can be read. The Tk thread never touches the share when the desktop launcher is
there.

This also covers the desktop launcher's own share-down session (step 3 above:
the cache run with `~/.local/share/scpi_control` as the working directory). The
update in that session needed the share, so the restart finds the share up again
and goes back to the normal path, with presets shared again. If the share has
died again, the fallbacks show a note and bring back the cached copy.

A launcher can name itself for Restart by exporting `SCPI_LAUNCHER=<its own
path>`. None does yet. The GitHub fallback could do it in the installer's
heredoc.

Everywhere else, Restart re-execs as before:
- a dev clone;
- the GitHub fallback's `~/.cache/scpi_control_git`;
- the share copy, when the launcher's sync failed.

For the two clones, that reloads code the update did not touch, so start the app
again from the icon instead.

What to know about the restart:
- **The app is gone for about half a minute after an update** (before, about
  3 s). Outputs stay as they are, as the owner decided for Restart. If the new
  version then fails to start, the app does not come back until someone starts
  it. Switch outputs off first if they must not be left unattended.
- **Close Edge Review, the tuner and plot windows before restarting.** They run
  from the cache, which the re-sync rewrites under them (`rsync --delete`), so a
  later lazy import could load files from the other version. Any start from the
  icon after a deploy does the same.
- **The new launcher runs inside the old one**, which is still waiting on the
  same process, and each restart adds one more level. If the restarted app then
  exits with an error, the "failed to start" dialog appears once per level:
  twice after one restart. `launch.log.prev` holds the session before the
  restart, followed by a copy of the restarted one. `PYTHONPATH` repeats the
  cache pylibs once per level, which is harmless.
- **The re-sync has no lock.** A second click on the icon during it starts a
  second copy, as it always could after a deploy.

`tests/test_relaunch.py` pins the desktop launcher, the cache path and the share
path against the repo copies of the launch chain. On POSIX it also runs the
reference launchers end to end, including a share that dies between the update
and the restart. The live copies can still drift from the repo copies.

**Line endings trap (found 2026-09-24).** A Windows checkout (`core.autocrlf`)
has CRLF endings in `deploy/*.sh` and `*.reference`, and bash rejects those
files (`set: pipefail\r: invalid option name`). The share is hosted on a Windows
PC, so never copy a launcher onto it from a Windows checkout without converting
the endings to LF.

**How the launchers actually reach `/usr/local/bin` (corrected 2026-08-05).**
Both `scpi-launch.sh` and `scpi-from-github.sh` are *generated* by
`install_lab_launchers.sh` (repo copy: `deploy/install_lab_launchers.sh`),
which writes each from an inline heredoc — so `deploy/scpi_from_github.sh` is
**not** what lands on disk, despite what step 2 above says, and the live file
has drifted from it (condensed formatting, different `say` strings). Edit the
installer, not the repo copy: re-running the installer to provision a PC or
repair desktop icons silently overwrites both launchers and reverts any hand
edit. Reconciling the two copies is tracked in issue #206. Related trap: the
GitHub fallback's runtime clone `~/.cache/scpi_control_git` stores its **own**
`origin`, and `REPO` is only consulted on the *first* clone — so changing the
URL in the scripts does nothing on a machine that already has that cache.
Repoint it (`git -C ~/.cache/scpi_control_git remote set-url origin <url>`) or
delete the directory and let it re-clone.

### Bench check for Restart now (pending since 2026-09-24)

The restart fix above was reproduced and tested only against the repo copies
of the launchers. Neither check has been run on hc18kx2 yet, and the fix
merges after them (owner's decision, 2026-09-24).

**Check A: confirm the bug and the live launchers.** About 2 min; it deploys
nothing.
1. Run `grep -nE 'gui\.py|^CACHE=|^RUN_APP=' /mnt/shareDrive/_software/launch_gui.sh`.
   It must show `RUN_APP="$CACHE/SCPI_Control"`, and `"$PY" "$RUN_APP/gui.py"`
   as the command that starts the app.
2. Run `grep -n 'launch_gui' /usr/local/bin/scpi-launch.sh`. The desktop
   launcher must run `bash "$SHARE/launch_gui.sh"`.
3. With the app open, `ps -o args= -C python3.11` must show
   `~/.cache/scpi_control/SCPI_Control/gui.py`.
4. If this PC's footer is behind `main`, run Update Software → Restart now.
   On a version without the fix, the bug shows as a footer that did not change,
   while `grep -m1 __version__ /mnt/shareDrive/_software/SCPI_Control/version.py`
   shows the new stamp.

**Check B: verify the fix.** About 5 min. Between steps 1 and 3, everyone who
starts the app gets the fix branch, which is `main` plus the fix.
1. Run `rm -rf /tmp/restart-fix && git clone -q --depth 1 -b claude/restart-through-launcher https://github.com/Anatol-Gogoj/Digital_Multitool /tmp/restart-fix && SCPI_SRC=/tmp/restart-fix bash /mnt/shareDrive/_software/update_software.sh`.
2. Close the app and start it from the icon. The footer shows
   `+<branch hash>`.
3. Tools → Update Software…, which deploys `main` again, then Restart now.
   The launcher's "updating" window appears, then the app comes back with
   `main`'s hash in the footer, the same as the share's stamp.
   `launch.log.prev` shows the restart.

**The update that first installs the fix on a PC is restarted by the OLD
code**, so that one restart still shows the old version. Start the app from
the icon once after that update.

## Bench marker (#523)

The app drives instruments only where `/etc/digital-multitool/bench.conf`
exists, owned by root and writable by nobody else (0644). Without it, on any
Windows copy, under WSL, or on a Linux PC that is not an instrument bench, it
runs view-only. The marker also holds the signal generator's LAN VISA
resource, so no address is in the repo:

    # written by install_lab_launchers.sh
    SG LAN resource: TCPIP0::<sg-address>::INSTR
    HV bench: yes

`HV bench` is written only with `--hv-bench` and nothing reads it yet. The app
reads the marker once at start-up, so restart it after a change.

**Rollout order: mark every bench, then merge, then update once.** Update
Software deploys to the shared `_software` copy that every bench launches
from, and the GitHub fallback launcher runs `main` HEAD. So the first update
after the merge, or a share outage, puts the new build on EVERY bench at its
next launch, and a bench without its marker then opens view-only. An older
build ignores the marker, so marking ahead of the merge is harmless.

1. On every instrument bench, copy `deploy/install_lab_launchers.sh` from a
   checkout that has the marker change (before the merge, the #523 PR
   branch) to `~/` with LF endings (see the line-endings trap above). An
   older copy ignores the new options, writes no marker and still exits 0.
2. On each, `sudo bash ~/install_lab_launchers.sh --sg-resource TCPIP0::<sg-address>::INSTR`
   and check that it prints `M) wrote the bench marker`.
3. Merge only once every instrument bench is marked.
4. Tools -> Update Software once, from any bench. A bench missed in step 2
   shows "Not a bench PC: view/edit" until it is marked and the app
   restarted.

A bench added later gets step 2 before its first launch.

Other options: `--bench` marks a bench with the SG over USB only (no arb
upload), `--no-sg-lan` (with `--bench`) drops the LAN resource,
`--hv-bench yes|no` (with `--bench` or `--sg-resource`) records the HV flag,
and `--unmark-bench` removes the marker. A marking run keeps the existing
values it is not given; a run with no options leaves the marker alone. The
installer refuses to mark a WSL install.

`SCPI_SG_LAN` still overrides the SG resource for testing on a marked bench
(empty disables the LAN attempt), and the footer shows "SG from SCPI_SG_LAN"
while it is set. It does not unlock a machine without the marker. A resource
that is not `TCPIP...::INSTR` is ignored (USB only), and the footer says so.
Any account on a marked bench can set it, so the marker's root ownership
guards which PCs are benches, not which SG a bench opens.

The marker raises the bar for an accidental second writer to the SG. It does
not stop a deliberate one: network isolation of the instrument subnet and the
Trek front panel stay the controls.

## Start-up time — where it actually goes

Measured on the bench PC:

| Phase | Cold | Warm |
|---|---|---|
| Python imports | 0.02 s | 0.02 s |
| Building the six tabs | 2.6 s | 0.8 s |
| Cache re-sync (only after a deploy) | ~25 s | – |
| Instrument auto-connect | background, non-blocking | – |

So: a normal launch is a couple of seconds; the *first* launch after a deploy
pays the sync. Both now report themselves — the app shows a splash with a live
phase line, and the launcher raises a desktop notification before a re-sync.

Historical note: before the local-cache design, a cold launch straight off the
CIFS share took **72 s**, nearly all of it `pyvisa` import I/O over SMB.

## Shared "kiosk" account (`robotincubator`)

**Auto-login at boot** is configured in `/etc/gdm/custom.conf`:

```
[daemon]
AutomaticLoginEnable=True
AutomaticLogin=robotincubator
```

**Known behaviour:** this applies *only at boot*. Every logout, "Switch User",
or screen-lock returns to the GDM greeter, which prompts for a password
normally. That is GDM working as designed, not a broken configuration — so
"I have to type the password again every time I switch users" is expected
unless the greeter itself is told otherwise.

### Making the switch password-free (operator decision)

If the lab wants that account selectable from the greeter without a password,
the mechanism is a PAM rule in the **graphical login stack only**
(`/etc/pam.d/gdm-password`) that succeeds immediately for that one username,
placed directly after the existing `pam_selinux_permit.so` line so it is
evaluated before the password substack:

```
auth     [success=done ignore=ignore default=bad] pam_succeed_if.so user = robotincubator quiet_success
```

Understand the trade-off before doing it:

- It covers the GDM greeter **and the GNOME unlock screen** for that account.
- It does **not** touch `ssh`, `sudo`, `su`, or `xrdp`, and no other account
  is affected.
- It does mean anyone at the keyboard can enter that account freely. On a
  machine that already auto-logs into it at boot the practical change is
  small, but it is a real one: do not use it for an account that owns
  anything sensitive.

Practical safety when editing PAM: **keep a root shell open on another VT**,
back the file up first, verify the file still contains its
`substack password-auth` line afterwards, and test "Switch User" *before*
logging out of everything. A broken `gdm-password` locks every account out of
the desktop; recovery is restoring the backup from a text console.

### Camera missing after switching users (2026-11-03)

If the DFK is gone for the new user (no `/dev/video0`, and `lsusb` hangs
instead of listing it), look for a `v4l2-ctl` the other session left
behind: `ps -eo user,pid,cmd | grep v4l2-ctl`. A frozen app killed before
the 2026-11-03 fix left its stream running, and that holds the camera for
every user, not just its own. `sudo kill <pid>`, then unplug and replug the
camera. README "Known instrument quirks" has the details. Builds since the
fix start every `v4l2-ctl` so that it dies with the app.

## Desktop icons and the "plugin to the panel" error

An **untrusted** `.desktop` file is *opened* rather than executed. The only
handler registered for `application/x-desktop` here was xfce4-panel's
`panel-desktop-handler.desktop` (`Exec=xfce4-panel --add=launcher %u`), which
fails in a GNOME session with

```
Failed to add a plugin to the panel
GDBus.Error:org.freedesktop.DBus.Error.ServiceUnknown: The name is not activatable
```

Two mitigations, both installed by `~/install_lab_launchers.sh`:

1. The login helper keeps each user's desktop icon marked
   `metadata::trusted true`, and now only re-copies the file when its content
   differs — a plain `cp -f` every login silently dropped that flag.
2. `/etc/xdg/mimeapps.list` removes the association. It **must** be the
   generic file: GIO warns and ignores `[Removed Associations]` in
   `gnome-mimeapps.list` ("only the non-desktop-specific mimeapps.list file
   may add or remove associations"), so the change cannot be scoped per
   desktop.

Escape hatch that never needs trust: **Activities → type "SCPI" → Enter.**

## Verifying GUI changes without a seat

`xorg-x11-server-Xvfb` is installed. For screenshots or timing runs when no
desktop session is reachable:

```
Xvfb :99 -screen 0 1400x900x24 &
DISPLAY=:99 .venv/bin/python gui.py
```
