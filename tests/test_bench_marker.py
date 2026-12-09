#!/usr/bin/env python3
"""Bench marker gate (#523): who may drive the instruments, and the SG's
LAN resource.

Before #523, `INSTRUMENTS_SUPPORTED` was `sys.platform.startswith('linux')`
and the SG's LAN address was hard-coded in gui.py, so any Linux or WSL copy
with a LAN route connected to the signal generator first, as a second
writer that none of the in-process interlocks could see. Now instrument
control needs the bench marker that deploy/install_lab_launchers.sh writes,
and the marker supplies the SG resource.

The gui-level cases import gui in a child process with
`bench_marker.resolve` pointed at a temp marker and a fake kernel string,
because gui reads the marker once at import. No instrument is opened:
`_connect_sg` runs against a stub BK4055B and a stub `_lan_reachable`.
The addresses below are documentation placeholders (RFC 5737), not lab
ones.

Run: .venv/bin/python tests/test_bench_marker.py
"""
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(
    _os.path.abspath(__file__))))

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import bench_marker as bm

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SG_RES = 'TCPIP0::192.0.2.10::INSTR'          # RFC 5737 placeholder
ENV_RES = 'TCPIP0::198.51.100.7::INSTR'       # RFC 5737 placeholder
WSL1 = '4.4.0-19041-Microsoft\n'
WSL2 = '5.15.153.1-microsoft-standard-WSL2\n'
RHEL9 = '5.14.0-427.13.1.el9_4.x86_64\n'


class _Tmp:
    """A temp folder holding an osrelease file and, optionally, a
    marker. Removed on exit."""

    def __init__(self, release=RHEL9, marker=None):
        self.release, self.marker_text = release, marker

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix='bench_marker_')
        self.osrelease = os.path.join(self.dir, 'osrelease')
        with open(self.osrelease, 'w', encoding='utf-8') as f:
            f.write(self.release)
        self.marker = os.path.join(self.dir, 'bench.conf')
        self.interop = os.path.join(self.dir, 'WSLInterop')   # absent
        if self.marker_text is not None:
            with open(self.marker, 'w', encoding='utf-8') as f:
                f.write(self.marker_text)
        return self

    def resolve(self, platform='linux', env=None, owner_check=False):
        # owner_check off by default: a temp file is never root-owned
        return bm.resolve(platform=platform, osrelease_path=self.osrelease,
                          marker_path=self.marker,
                          env={} if env is None else env,
                          interop_path=self.interop,
                          owner_check=owner_check)

    def __exit__(self, *exc):
        shutil.rmtree(self.dir, ignore_errors=True)


def _marker(resource=SG_RES, hv=None):
    lines = ['# Digital Multitool bench marker (#523), test copy']
    if resource is not None:
        lines.append(f'SG LAN resource: {resource}')
    if hv is not None:
        lines.append(f'HV bench: {hv}')
    return '\n'.join(lines) + '\n'


# The child imports gui with resolve() pinned to the temp files, then
# reports what gui made of them and what _connect_sg opened.
_CHILD = r'''
import json, os, sys
sys.path.insert(0, sys.argv[1])
import bench_marker
_orig = bench_marker.resolve
env = json.loads(sys.argv[4])
bench_marker.resolve = lambda: _orig(platform='linux',
                                     osrelease_path=sys.argv[2],
                                     marker_path=sys.argv[3], env=env,
                                     interop_path=sys.argv[5],
                                     owner_check=False)
import gui
opened, probed = [], []
class FakeSG:
    def __init__(self, resource=None):
        opened.append(resource)
gui.BK4055B = FakeSG
def fake_reachable(resource, timeout=2.0):
    probed.append(resource)
    return True
gui._lan_reachable = fake_reachable
try:
    gui.InstrumentControlGUI._connect_sg()
    refused = ''
except RuntimeError as e:
    refused = str(e)
print('RESULT ' + json.dumps({
    'supported': gui.INSTRUMENTS_SUPPORTED,
    'sg_resource': gui.SG_LAN_RESOURCE,
    'short': gui.NOT_LINUX_SHORT,
    'note': gui.NOT_LINUX_NOTE,
    'status': gui.NOT_SUPPORTED_STATUS,
    'update': gui.UPDATE_SUPPORTED,
    'opened': opened, 'probed': probed, 'refused': refused}))
'''


def _gui_child(tmp, env=None):
    """What gui.py sets up on a Linux box with `tmp`'s kernel string and
    marker, and what `_connect_sg` opens there."""
    out = subprocess.run(
        [sys.executable, '-c', _CHILD, REPO, tmp.osrelease, tmp.marker,
         json.dumps(env or {}), tmp.interop],
        capture_output=True, text=True, timeout=120, cwd=REPO)
    for line in out.stdout.splitlines():
        if line.startswith('RESULT '):
            return json.loads(line[len('RESULT '):])
    raise AssertionError(f"child failed (rc {out.returncode}):\n"
                         f"{out.stdout}\n{out.stderr}")


# --- the Done-when cases, end to end through gui.py ----------------------

def test_gui_no_marker_is_view_only_on_linux():
    with _Tmp(marker=None) as t:
        r = _gui_child(t)
    assert r['supported'] is False, r
    assert r['sg_resource'] == '', r
    assert r['opened'] == [] and r['probed'] == [], r   # never touched
    assert r['refused'], r
    assert 'Not a bench PC' in r['short'], r
    assert bm.MARKER_PATH in r['note'] or t.marker in r['note'], r
    assert 'install_lab_launchers.sh' in r['note'], r
    # Update Software keeps its platform gate (not instrument control):
    # the child's real platform decides it, not the marker
    assert r['update'] is sys.platform.startswith('linux'), r


def test_gui_wsl_is_view_only_even_with_a_marker():
    for release in (WSL1, WSL2):
        with _Tmp(release=release, marker=_marker()) as t:
            r = _gui_child(t)
        assert r['supported'] is False, (release, r)
        assert r['sg_resource'] == '', (release, r)
        assert r['opened'] == [] and r['probed'] == [], (release, r)
        assert 'WSL' in r['short'] and 'WSL' in r['note'], (release, r)


def test_gui_marker_resource_is_what_connect_sg_opens():
    with _Tmp(marker=_marker(SG_RES)) as t:
        r = _gui_child(t)
    assert r['supported'] is True, r
    assert r['sg_resource'] == SG_RES, r
    assert r['probed'] == [SG_RES], r
    assert r['opened'] == [SG_RES], r
    assert r['refused'] == '', r


def test_gui_marker_without_resource_is_usb_only():
    with _Tmp(marker=_marker(resource=None)) as t:
        r = _gui_child(t)
    assert r['supported'] is True, r
    assert r['sg_resource'] == '', r
    assert r['probed'] == [], r            # no LAN attempt at all
    assert r['opened'] == [None], r        # BK4055B() = USB auto-discover


def test_gui_env_override_wins_on_a_marked_bench():
    with _Tmp(marker=_marker(SG_RES)) as t:
        r = _gui_child(t, env={'SCPI_SG_LAN': ENV_RES})
    assert r['supported'] is True, r
    assert r['opened'] == [ENV_RES], r


def test_gui_env_override_does_not_unlock_a_machine_without_marker():
    with _Tmp(marker=None) as t:
        r = _gui_child(t, env={'SCPI_SG_LAN': ENV_RES})
    assert r['supported'] is False, r
    assert r['opened'] == [] and r['probed'] == [], r


def test_hard_coded_sg_address_left_gui():
    """The issue's 'the hard-coded address leaves the code': no literal
    TCPIP resource with a numeric host in gui.py or bench_marker.py."""
    pat = re.compile(r'TCPIP\d*::\d{1,3}(\.\d{1,3}){3}')
    for name in ('gui.py', 'bench_marker.py'):
        with open(os.path.join(REPO, name), encoding='utf-8') as f:
            hits = pat.findall(f.read())
        assert not hits, (name, hits)


# --- resolve() ------------------------------------------------------------

def test_resolve_not_linux_is_platform_reason():
    with _Tmp(marker=_marker()) as t:
        for plat in ('win32', 'darwin', 'cygwin'):
            c = t.resolve(platform=plat)
            assert not c.supported and c.reason == bm.REASON_PLATFORM, c
            assert c.sg_resource == '', c


def test_resolve_no_marker_and_wsl_reasons():
    with _Tmp(marker=None) as t:
        c = t.resolve()
        assert not c.supported and c.reason == bm.REASON_NO_MARKER, c
    with _Tmp(release=WSL2, marker=_marker()) as t:
        c = t.resolve()
        assert not c.supported and c.reason == bm.REASON_WSL, c


def test_resolve_marker_supplies_resource():
    with _Tmp(marker=_marker(SG_RES, hv='yes')) as t:
        c = t.resolve()
    assert c.supported and c.reason == bm.REASON_OK, c
    assert c.sg_resource == SG_RES and c.sg_source == bm.SOURCE_MARKER, c
    # carried, not used
    assert bm.marker_value(c.marker, bm.HV_BENCH_KEY) == 'yes', c


def test_resolve_env_override_and_empty_env_disables_lan():
    with _Tmp(marker=_marker(SG_RES)) as t:
        c = t.resolve(env={'SCPI_SG_LAN': ENV_RES})
        assert c.sg_resource == ENV_RES and c.sg_source == bm.SOURCE_ENV, c
        c = t.resolve(env={'SCPI_SG_LAN': ''})
        assert c.supported and c.sg_resource == '', c
        assert c.sg_source == bm.SOURCE_ENV, c
        assert bm.sg_footer_note(c) == 'SG from SCPI_SG_LAN', c
        c = t.resolve(env={})
        assert bm.sg_footer_note(c) == '', c


def test_resolve_unreadable_marker_is_view_only():
    """A marker path that exists but cannot be read (here a directory,
    which open() refuses on Linux and Windows alike) is not a bench."""
    with _Tmp(marker=None) as t:
        os.mkdir(t.marker)
        c = t.resolve()
    assert not c.supported and c.reason == bm.REASON_UNREADABLE, c
    assert c.detail, c
    assert 'not usable' in bm.view_only_short(c), c


def test_is_wsl_missing_file_is_not_wsl():
    # interop and environment off, so a WSL test runner gives the same answer
    assert bm.is_wsl(os.path.join(tempfile.gettempdir(),
                                  'no_such_osrelease_523'),
                     interop_path=None, env={}) is False


def test_resolve_invalid_resource_falls_back_to_usb_and_says_so():
    """A raw SOCKET resource would make the probe occupy the 4055B's
    single-session command port; anything not VXI-11 INSTR is ignored."""
    for bad in ('TCPIP0::192.0.2.10::5025::SOCKET', 'USB0::0xF4EC::INSTR',
                'TCPIP0::a b::INSTR'):
        with _Tmp(marker=_marker(bad)) as t:
            c = t.resolve()
        assert c.supported and c.sg_resource == '', (bad, c)
        assert 'VXI-11' in c.detail, (bad, c)
        assert bm.sg_footer_note(c) == 'SG LAN resource invalid: USB only'
        with _Tmp(marker=_marker(SG_RES)) as t:
            c = t.resolve(env={'SCPI_SG_LAN': bad})
        assert c.supported and c.sg_resource == '', (bad, c)
        assert 'SCPI_SG_LAN' in c.detail, (bad, c)
    for good in (SG_RES, 'TCPIP::sg-host.example::inst0::INSTR'):
        assert bm.valid_sg_resource(good), good


def test_resolve_marker_must_be_root_owned_and_private():
    class St:
        def __init__(self, uid, mode):
            self.st_uid, self.st_mode = uid, mode
    assert bm.marker_unsafe(St(0, 0o100644)) == ''
    assert bm.marker_unsafe(St(0, 0o100600)) == ''
    assert 'not root' in bm.marker_unsafe(St(1000, 0o100644))
    assert 'symbolic link' in bm.marker_unsafe(St(0, 0o120777))
    assert bm.marker_unsafe(St(0, 0o040755)) == ''   # a 0755 root folder
    assert 'writable' in bm.marker_unsafe(St(0, 0o100664))
    assert 'writable' in bm.marker_unsafe(St(0, 0o100646))
    # a temp file is user-owned on Linux and world-writable as Windows
    # reports it, so the real check refuses it on both (not when the
    # suite runs as root, where the temp file is root's own)
    if getattr(os, 'geteuid', lambda: 1)() == 0:
        return
    with _Tmp(marker=_marker()) as t:
        c = t.resolve(owner_check=True)
        assert not c.supported and c.reason == bm.REASON_UNSAFE, c
        assert c.sg_resource == '' and c.detail, c
        assert 'not usable' in bm.view_only_short(c), c
        assert 'root' in bm.view_only_note(c), c


def test_resolve_marker_in_a_writable_folder_is_unsafe():
    """A safe file in a folder others can write is refused: whoever can
    write the folder can swap the file. The temp marker always fails the
    file check first, so lstat and stat are faked here."""
    class St:
        def __init__(self, uid, mode):
            self.st_uid, self.st_mode = uid, mode
    real_lstat, real_stat = os.lstat, os.stat
    with _Tmp(marker=_marker()) as t:
        folder = os.path.dirname(os.path.abspath(t.marker))
        cases = ((St(0, 0o040777), 'writable'),
                 (St(1000, 0o040755), 'not root'),
                 (St(0, 0o040755), None))
        for dir_st, want in cases:
            def fake_lstat(path, *a, **k):
                if path == t.marker:
                    return St(0, 0o100644)
                return real_lstat(path, *a, **k)

            def fake_stat(path, *a, **k):
                if isinstance(path, str) and \
                        os.path.abspath(path) == folder:
                    return dir_st
                return real_stat(path, *a, **k)
            os.lstat, os.stat = fake_lstat, fake_stat
            try:
                c = t.resolve(owner_check=True)
            finally:
                os.lstat, os.stat = real_lstat, real_stat
            if want is None:
                assert c.supported and c.sg_resource == SG_RES, c
                continue
            assert not c.supported and c.reason == bm.REASON_UNSAFE, c
            assert c.detail.startswith('in a folder that is'), c
            assert want in c.detail, (want, c)
            assert 'only root may mark' in bm.view_only_note(c), c


def test_wsl_detected_by_interop_and_environment():
    with _Tmp(marker=_marker()) as t:
        assert t.resolve().supported            # plain RHEL kernel string
        for var in bm.WSL_ENV_VARS:
            c = t.resolve(env={var: 'x'})
            assert not c.supported and c.reason == bm.REASON_WSL, (var, c)
        for name in ('WSLInterop', 'WSLInterop-late'):
            path = os.path.join(t.dir, name)
            with open(path, 'w') as f:
                f.write('enabled\n')
            c = t.resolve()
            assert not c.supported and c.reason == bm.REASON_WSL, (name, c)
            os.remove(path)


def test_require_sg_lan_for_bench_scripts():
    with _Tmp(marker=_marker(SG_RES)) as t:
        assert bm.require_sg_lan(t.resolve()) == SG_RES
    cases = [(m, {}) for m in (None, _marker(resource=None),
                               _marker('TCPIP0::192.0.2.10::5025::SOCKET'))]
    cases.append((_marker(SG_RES), {'SCPI_SG_LAN': ''}))
    for marker, env in cases:
        with _Tmp(marker=marker) as t:
            cfg = t.resolve(env=env)
        try:
            bm.require_sg_lan(cfg)
        except bm.SgLanUnavailable as e:
            assert str(e), cfg
            if env:
                assert 'set empty' in str(e), e
        else:
            raise AssertionError(f"no exit for {cfg}")


# --- parse_marker ---------------------------------------------------------

def test_parse_marker_keeps_visa_double_colons_and_skips_junk():
    text = ('# comment: with a colon\n'
            '\n'
            'SG LAN resource:  TCPIP0::192.0.2.10::inst0::INSTR  \n'
            'no colon here\n'
            ':empty key\n'
            'HV bench: no\n'
            'HV bench: yes\n')
    m = bm.parse_marker(text)
    assert bm.marker_value(m, bm.SG_LAN_KEY) == \
        'TCPIP0::192.0.2.10::inst0::INSTR', m
    assert bm.marker_value(m, bm.HV_BENCH_KEY) == 'yes', m
    assert len(m) == 2, m
    # the last line wins across case variants too, as in the installer
    m = bm.parse_marker('sg lan resource: A\nSG LAN resource: B\n'
                        'sg  LAN Resource: C\n')
    assert bm.marker_value(m, bm.SG_LAN_KEY) == 'C', m
    # a byte order mark on the text itself (not only through utf-8-sig)
    m = bm.parse_marker('\ufeffSG LAN resource: ' + SG_RES + '\n')
    assert bm.marker_value(m, bm.SG_LAN_KEY) == SG_RES, m
    assert bm.parse_marker('') == {} and bm.parse_marker(None) == {}


def test_hand_edited_marker_bom_crlf_and_key_case():
    """A marker saved by a Windows editor (BOM, CRLF) or typed with
    other casing or spacing still supplies the resource."""
    text = ('\ufeffsg lan RESOURCE :  ' + SG_RES + '\r\n'
            'HV   Bench: yes\r\n')
    with _Tmp(marker=None) as t:
        with open(t.marker, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
        c = t.resolve()
    assert c.supported and c.sg_resource == SG_RES, c
    assert bm.marker_value(c.marker, bm.HV_BENCH_KEY) == 'yes', c


def test_empty_marker_file_still_marks_a_bench():
    with _Tmp(marker='') as t:
        c = t.resolve()
    assert c.supported and c.sg_resource == '', c


# --- texts the manual and the installer depend on -------------------------

def test_windows_texts_match_the_manual_annotations():
    """docs/manual-src/annotate.py finds these on the Windows shots; a
    rewording here would silently drop two callouts from the manual."""
    c = bm.resolve(platform='win32')
    with open(os.path.join(REPO, 'docs', 'manual-src', 'annotate.py'),
              encoding='utf-8') as f:
        annotate = f.read()
    assert f'"{bm.view_only_short(c)}"' in annotate, bm.view_only_short(c)
    assert bm.view_only_status(c).startswith('Non-Linux platform'), c
    assert '"Non-Linux platform"' in annotate


def test_installer_writes_what_the_app_reads():
    """deploy/install_lab_launchers.sh and bench_marker.py name the same
    file and keys, and the installer carries no SG address."""
    with open(os.path.join(REPO, 'deploy', 'install_lab_launchers.sh'),
              encoding='utf-8', newline='') as f:
        sh = f.read()
    d, base = os.path.split(bm.MARKER_PATH)
    assert f'MARKER_DIR={d}\n' in sh.replace('\r\n', '\n'), d
    assert f'MARKER="$MARKER_DIR/{base}"' in sh, base
    assert f'echo "{bm.SG_LAN_KEY}: $SG_RES"' in sh
    assert f'echo "{bm.HV_BENCH_KEY}: $HV_BENCH"' in sh
    assert f"SG_RES_RE='{bm.SG_RES_PATTERN}'" in sh
    # --hv-bench and --no-sg-lan never mark a PC on their own (#523
    # review): the HV flag is not a reason to drive the SG
    assert 'die_usage "--hv-bench needs --bench or --sg-resource"' in sh
    assert 'die_usage "--no-sg-lan needs --bench"' in sh
    hv_arm = sh.replace('\r\n', '\n').split('--hv-bench)')[1].split(';;')[0]
    assert 'MARK_BENCH' not in hv_arm, hv_arm
    assert not re.search(r'TCPIP\d*::\d{1,3}(\.\d{1,3}){3}', sh)


def test_footer_shows_the_env_override():
    """With SCPI_SG_LAN in effect the footer says so, and the version
    readout is still packed first (#27)."""
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError as e:
        print(f"   (skipped: no display for Tk: {e})")
        return
    import gui
    saved = gui.BENCH
    try:
        with _Tmp(marker=_marker(SG_RES)) as t:
            gui.BENCH = t.resolve(env={'SCPI_SG_LAN': ENV_RES})
        app = object.__new__(gui.InstrumentControlGUI)
        footer = app.build_footer(root)
        order = footer.pack_slaves()
        # same two slaves in the same order as tests/test_gui_footer.py pins
        assert order == [app.version_label, app.status_bar], order
        text = app.version_label.cget('text')
        assert text.startswith('SG from SCPI_SG_LAN  |  v'), text
        assert app.version_label.cget('fg') == gui.uc.TEXT_ALERT
        with _Tmp(marker=_marker(SG_RES)) as t:
            gui.BENCH = t.resolve()
        app2 = object.__new__(gui.InstrumentControlGUI)
        app2.build_footer(tk.Frame(root))
        assert 'SG from' not in app2.version_label.cget('text')
    finally:
        gui.BENCH = saved
        root.destroy()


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
