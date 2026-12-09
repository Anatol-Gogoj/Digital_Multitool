#!/usr/bin/env python3
"""Which machines may drive the instruments, and where the SG is on the LAN.

Instrument control needs a bench marker file (`MARKER_PATH`), which the lab
installer `deploy/install_lab_launchers.sh` writes on each instrument bench
(issue #523). The marker also supplies the signal generator's LAN VISA
resource, so no instrument address lives in the code. A machine without the
marker runs view-only, as Windows always has: any Windows or macOS copy, a
WSL copy (WSL reports `linux` and reaches the LAN, so the old platform test
let it drive the SG), and a Linux PC that is not an instrument bench.

The marker is plain text in the repo's `Key: value` convention, one key per
line, `#` starts a comment line:

    # Digital Multitool bench marker
    SG LAN resource: TCPIP0::<sg-address>::INSTR
    HV bench: yes

- `SG LAN resource`: the 4055B's VXI-11 resource. Absent or empty means
  USB only. A value that is not a VXI-11 `INSTR` resource is ignored (USB
  only) and the footer says so: a raw `SOCKET` port would make the
  reachability probe occupy the single-session command port.
- `HV bench`: recorded by the installer when given. Nothing reads it yet;
  the HV checkout and HV gate issues (#515, #516) will.
Keys match without regard to case or repeated spaces, and a UTF-8 byte
order mark from a hand edit is dropped.

On Linux the marker must be owned by root and writable by nobody else, or
the machine stays view-only: the marker is what turns instrument control on,
so an account that could write it could make any Linux PC a bench. Root
ownership does not guard WHICH signal generator a bench opens: any account
on a marked bench can point the app elsewhere with `SCPI_SG_LAN` below.

`SCPI_SG_LAN` stays as a test override of the SG resource on a marked bench
(empty disables the LAN attempt). It never unlocks instrument control on its
own, and the footer says when it is in effect.

This raises the bar for an ACCIDENTAL second writer. It does not stop a
deliberate one: anyone with root can write the marker, and anyone on the
instrument subnet can talk VXI-11 without this app. Network isolation and the
Trek front panel stay the controls.

Pure functions, no Tk, so gui.py and the bench/ scripts share one reading.
"""
import glob
import os
import re
import stat
import sys
from typing import NamedTuple, Optional

# Root-owned and not writable by others (the installer writes it 0644 under
# a 0755 directory, and resolve() checks both on Linux).
MARKER_PATH = '/etc/digital-multitool/bench.conf'
OSRELEASE_PATH = '/proc/sys/kernel/osrelease'
# A glob prefix: systemd-enabled WSL registers `WSLInterop-late` instead
WSL_INTEROP_PATH = '/proc/sys/fs/binfmt_misc/WSLInterop'
WSL_ENV_VARS = ('WSL_DISTRO_NAME', 'WSL_INTEROP')

SG_LAN_KEY = 'SG LAN resource'
HV_BENCH_KEY = 'HV bench'
ENV_SG_LAN = 'SCPI_SG_LAN'

# VXI-11 only (the LAN path verified 2026-07-22). The installer checks the
# same pattern (deploy/install_lab_launchers.sh, SG_RES_RE); keep in step.
SG_RES_PATTERN = r'^TCPIP[0-9]*::[A-Za-z0-9._-]+(::inst[0-9]+)?::INSTR$'
_SG_RES_RE = re.compile(SG_RES_PATTERN)

# Why a machine is view-only. 'ok' means instrument control is on.
REASON_OK = 'ok'
REASON_PLATFORM = 'platform'      # not Linux at all (Windows, macOS)
REASON_WSL = 'wsl'                # WSL kernel, interop or environment
REASON_NO_MARKER = 'no-marker'    # Linux, but no bench marker file
REASON_UNREADABLE = 'unreadable'  # the marker exists and cannot be read
REASON_UNSAFE = 'unsafe'          # not root-owned, or writable by others

SOURCE_ENV = 'env'
SOURCE_MARKER = 'marker'
SOURCE_NONE = ''


class BenchConfig(NamedTuple):
    supported: bool            # instrument control allowed on this machine
    reason: str                # one of the REASON_* values
    sg_resource: str           # SG LAN VISA resource, '' = USB only
    sg_source: str             # SOURCE_ENV, SOURCE_MARKER or SOURCE_NONE
    marker: Optional[dict]     # parsed marker, None when there is none
    marker_path: str
    detail: str                # why: OS error, ownership, bad resource


def _norm_key(key):
    return ' '.join(key.split()).casefold()


def parse_marker(text):
    """{key: value} from marker text, keys normalized (casefolded, single
    spaces; look them up with marker_value). Blank lines and `#` lines
    are skipped; a line without a colon is ignored; the first colon
    splits, so a VISA resource's `::` stays in the value. A repeated key
    keeps its last value, as the installer's `tail -n 1` does. A leading
    byte order mark is dropped."""
    out = {}
    for raw in (text or '').lstrip('\ufeff').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or ':' not in line:
            continue
        key, _, value = line.partition(':')
        key = _norm_key(key)
        if key:
            out[key] = value.strip()
    return out


def marker_value(marker, key):
    """The marker's value for `key`, matched without regard to case or
    repeated spaces; '' when absent."""
    return (marker or {}).get(_norm_key(key), '')


def valid_sg_resource(resource):
    """True for a VXI-11 INSTR resource: TCPIP[n]::host[::instN]::INSTR."""
    return bool(_SG_RES_RE.match(resource or ''))


def read_marker(path=MARKER_PATH):
    """(marker dict, '') when the file is there and readable, (None, '')
    when it does not exist, (None, error text) when it exists and cannot
    be read. A marker that cannot be read leaves the machine view-only."""
    try:
        with open(path, 'r', encoding='utf-8-sig', errors='replace') as f:
            return parse_marker(f.read()), ''
    except FileNotFoundError:
        return None, ''
    except OSError as e:
        return None, str(e)


def marker_unsafe(st):
    """'' when an lstat result is a root-owned regular file or directory
    that group and others cannot write, else the reason in words."""
    if stat.S_ISLNK(st.st_mode):
        return "a symbolic link"
    if st.st_uid != 0:
        return f"owned by uid {st.st_uid}, not root"
    if st.st_mode & 0o022:
        return f"writable by group or others (mode {st.st_mode & 0o777:o})"
    return ''


def is_wsl(osrelease_path=OSRELEASE_PATH, interop_path=WSL_INTEROP_PATH,
           env=None):
    """True under WSL. The kernel release names Microsoft on the stock
    kernels (WSL1 `4.4.0-19041-Microsoft`, WSL2
    `5.15.x-microsoft-standard-WSL2`); a custom kernel can drop that, so
    the interop binfmt entry and WSL's own environment variables count
    too. A missing file is not WSL."""
    env = os.environ if env is None else env
    try:
        with open(osrelease_path, 'r', encoding='utf-8',
                  errors='replace') as f:
            if 'microsoft' in f.read().lower():
                return True
    except OSError:
        pass
    if interop_path and glob.glob(glob.escape(interop_path) + '*'):
        return True
    return any(env.get(v) for v in WSL_ENV_VARS)


def resolve(platform=None, osrelease_path=OSRELEASE_PATH,
            marker_path=MARKER_PATH, env=None,
            interop_path=WSL_INTEROP_PATH, owner_check=None):
    """This machine's BenchConfig. Every input is a parameter so tests can
    feed a fake platform, kernel string, marker file and environment.

    Order: not Linux, then WSL (treated as no marker even when a marker
    file is present), then the marker: missing, unreadable, or not
    root-owned and private (checked when `owner_check`, by default on
    POSIX). Only a supported machine gets an SG resource; `SCPI_SG_LAN` in
    the environment wins over the marker's resource there, and either is
    used only when it is a VXI-11 INSTR resource."""
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    if owner_check is None:
        owner_check = os.name == 'posix'

    def view_only(reason, marker=None, detail=''):
        return BenchConfig(False, reason, '', SOURCE_NONE, marker,
                           marker_path, detail)

    if not platform.startswith('linux'):
        return view_only(REASON_PLATFORM)
    if is_wsl(osrelease_path, interop_path, env):
        return view_only(REASON_WSL)
    marker, err = read_marker(marker_path)
    if err:
        return view_only(REASON_UNREADABLE, detail=err)
    if marker is None:
        return view_only(REASON_NO_MARKER)
    if owner_check:
        # the file itself (not a link's target) and its directory: a
        # writable directory would let anyone swap the file
        folder = os.path.dirname(os.path.abspath(marker_path))
        try:
            why = marker_unsafe(os.lstat(marker_path))
            dir_why = marker_unsafe(os.stat(folder))
        except OSError as e:
            return view_only(REASON_UNREADABLE, detail=str(e))
        if not why and dir_why:
            why = f"in a folder that is {dir_why}"
        if why:
            return view_only(REASON_UNSAFE, detail=why)
    if ENV_SG_LAN in env:
        resource, source = env[ENV_SG_LAN].strip(), SOURCE_ENV
    else:
        resource = marker_value(marker, SG_LAN_KEY).strip()
        source = SOURCE_MARKER if resource else SOURCE_NONE
    detail = ''
    if resource and not valid_sg_resource(resource):
        name = ENV_SG_LAN if source == SOURCE_ENV else f"'{SG_LAN_KEY}'"
        detail = (f"{name} is not a VXI-11 INSTR resource "
                  f"({resource!r}); SG over USB only")
        resource = ''
    return BenchConfig(True, REASON_OK, resource, source, marker,
                       marker_path, detail)


class SgLanUnavailable(RuntimeError):
    """No SG LAN resource for a bench script; str() is the reason."""


def require_sg_lan(cfg=None):
    """The SG LAN resource for a bench script, or SgLanUnavailable with
    the reason: a view-only machine, or a bench with no usable LAN
    resource. `cfg` defaults to this machine's resolve(). A script ends
    on it with `except bench_marker.SgLanUnavailable as e` and its own
    exit; this module never ends the process (the app imports it, and
    tests/test_update_restart_guard.py accounts for every process ender
    in the app's modules)."""
    cfg = resolve() if cfg is None else cfg
    if not cfg.supported:
        raise SgLanUnavailable(view_only_note(cfg))
    if not cfg.sg_resource:
        if cfg.detail:
            raise SgLanUnavailable(cfg.detail)
        if cfg.sg_source == SOURCE_ENV:
            raise SgLanUnavailable(
                f"No SG LAN resource: {ENV_SG_LAN} is set empty, which "
                f"turns the LAN attempt off.")
        raise SgLanUnavailable(
            f"No SG LAN resource: the bench marker {cfg.marker_path} has "
            f"no '{SG_LAN_KEY}' line and {ENV_SG_LAN} is not set.")
    return cfg.sg_resource


def view_only_short(cfg):
    """The brown line on every instrument tab's connection label."""
    if cfg.reason == REASON_PLATFORM:
        # Word for word what the manual's Windows screenshots annotate
        # (docs/manual-src/annotate.py); keep the two in step.
        return "Linux bench only -- view/edit (presets OK)"
    if cfg.reason == REASON_WSL:
        return "WSL, not a bench PC: view/edit (presets OK)"
    if cfg.reason in (REASON_UNREADABLE, REASON_UNSAFE):
        return "Bench marker not usable: view/edit (presets OK)"
    return "Not a bench PC: view/edit (presets OK)"


def view_only_status(cfg):
    """The status-bar line at start-up on a view-only machine."""
    if cfg.reason == REASON_PLATFORM:
        # annotate.py matches "Non-Linux platform" on the Windows shots
        return ("Non-Linux platform: instrument tabs are view/edit only; "
                "Battery Data and Webcam are fully available")
    if cfg.reason == REASON_WSL:
        return ("WSL: instrument tabs are view/edit only; only the lab's "
                "bench PCs drive instruments")
    if cfg.reason in (REASON_UNREADABLE, REASON_UNSAFE):
        return (f"Bench marker {cfg.marker_path} not usable "
                f"({cfg.detail}): instrument tabs are view/edit only")
    return (f"No bench marker ({cfg.marker_path}): instrument tabs are "
            f"view/edit only")


def view_only_note(cfg, platform=None):
    """The paragraph a refused Connect, Reconnect or LIVE run shows."""
    platform = sys.platform if platform is None else platform
    keep = ("Battery Data and Webcam work here, and instrument settings "
            "can still be edited and saved as presets/profiles.")
    install = ("On an instrument bench, an administrator writes the marker "
               "with deploy/install_lab_launchers.sh (--sg-resource with "
               "the signal generator's LAN address, or --bench for USB "
               "only), then restarts the app.")
    if cfg.reason == REASON_PLATFORM:
        return ("Instrument control needs the Linux bench PC "
                f"(this is {platform}). " + keep)
    if cfg.reason == REASON_WSL:
        return ("Instrument control is off under WSL (Windows Subsystem "
                "for Linux): only the lab's bench PCs drive instruments, "
                "and a WSL copy on a lab desk reaches the same LAN. " + keep)
    if cfg.reason == REASON_UNREADABLE:
        return (f"The bench marker {cfg.marker_path} exists but cannot be "
                f"read ({cfg.detail}), so instrument control is off. "
                f"It should be readable by every account (mode 0644). "
                + keep)
    if cfg.reason == REASON_UNSAFE:
        return (f"The bench marker {cfg.marker_path} is {cfg.detail}, so "
                f"instrument control is off: only root may mark a PC as "
                f"an instrument bench. It must be owned by root with mode "
                f"0644, in a folder only root can write; re-running the "
                f"installer writes it that way. " + keep)
    return (f"Instrument control needs the bench marker {cfg.marker_path}, "
            f"and this machine has none, so it is not treated as an "
            f"instrument bench. " + install + " " + keep)


def sg_footer_note(cfg):
    """Footer text, else '': the SCPI_SG_LAN test override while it is in
    effect, or a marker/override resource that was ignored as invalid."""
    if not cfg.supported:
        return ''
    if cfg.detail:
        return "SG LAN resource invalid: USB only"
    if cfg.sg_source == SOURCE_ENV:
        return f"SG from {ENV_SG_LAN}"
    return ''
