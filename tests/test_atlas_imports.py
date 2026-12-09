#!/usr/bin/env python3
"""ATLAS imports no instrument code and starts nothing (#514, D1 8.1).

  * A fresh interpreter that imports atlas has none of the instrument,
    camera, plotting or DM modules loaded (T-IMP).
  * The ATLAS modules import only the standard library and a short list of
    repo modules, and never write the string IDN (no instrument query).
  * This layout slice starts nothing: no subprocess, socket, os.system,
    os.startfile or webbrowser in the ATLAS modules. When launching lands,
    the launcher never kills, waits on or pipes a child (T-DETACH), and
    that check is already here.
  * The X11 Tcl_Obj trap (#449): no int(), float() or round() directly
    around a cget() or a ['width'] read.

Headless: the import check needs tkinter importable, not a display.

Run: .venv/bin/python tests/test_atlas_imports.py
"""
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(
    _os.path.abspath(__file__))))

import ast
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = ('atlas.py', 'atlas_catalog.py')
REPO_ALLOWED = {'atlas_catalog', 'ui_colors', 'tk_fontfix', 'tk_stall',
                'version'}
FORBIDDEN_LOADED = ('instruments', 'pyvisa', 'pyvisa_py', 'usb', 'serial',
                    'numpy', 'cv2', 'PIL', 'matplotlib', 'pandas', 'gui',
                    'webcam', 'sldea_profile', 'sldea_edge', 'battery_tab',
                    'siggen_presets', 'socket', 'webbrowser')
NOT_IN_THIS_SLICE = ('subprocess', 'socket', 'webbrowser', 'os.system',
                     'os.startfile', 'os.popen', 'Popen', 'os.exec',
                     'os.spawn')
DETACH_BANNED = ('.kill(', '.terminate(', '.send_signal(', 'os.kill',
                 '.wait(', 'stdout=PIPE', 'communicate(')


def _src(name):
    return open(os.path.join(REPO, name), encoding='utf-8').read()


def test_importing_atlas_loads_no_instrument_module():
    code = ('import sys; import atlas; '
            'print("\\n".join(sorted(sys.modules)))')
    out = subprocess.run([sys.executable, '-B', '-c', code], cwd=REPO,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    loaded = set(out.stdout.split())
    assert 'atlas' in loaded and 'atlas_catalog' in loaded, 'import failed'
    bad = [m for m in FORBIDDEN_LOADED if m in loaded]
    assert not bad, bad


def test_atlas_modules_import_stdlib_and_listed_repo_modules_only():
    std = set(sys.stdlib_module_names)
    bad = []
    for name in MODULES:
        for node in ast.walk(ast.parse(_src(name))):
            if isinstance(node, ast.Import):
                mods = [a.name.split('.')[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [(node.module or '').split('.')[0]]
            else:
                continue
            for m in mods:
                if m not in std and m not in REPO_ALLOWED:
                    bad.append((name, m))
    assert not bad, bad


def test_no_idn_query_and_nothing_started_in_this_slice():
    for name in MODULES:
        src = _src(name)
        assert 'IDN' not in src, name
        code = '\n'.join(line.split('#', 1)[0] for line in src.splitlines())
        for word in NOT_IN_THIS_SLICE + DETACH_BANNED:
            assert word not in code, (name, word)


def test_no_int_around_cget():
    pat = re.compile(r"\b(int|float|round)\(\s*[\w\.\[\]'\"]*"
                     r"(\.cget\(|\[\s*['\"]width['\"]\s*\])")
    for name in MODULES:
        for i, line in enumerate(_src(name).splitlines(), 1):
            assert not pat.search(line), (name, i, line)
    assert pat.search("w = int(self.canvas.cget('width'))")
    assert pat.search("w = int(c['width'])")


def _run():
    import traceback
    names = [n for n in sorted(globals()) if n.startswith('test_')]
    failed = []
    for n in names:
        try:
            globals()[n]()
        except Exception:
            failed.append((n, traceback.format_exc()))
            print('FAIL', n)
            continue
        print('ok ', n)
    print(f'{len(names)} of {len(names)} tests ran')
    if not failed:
        return 0
    head = f'{len(failed)} of {len(names)} tests failed'
    print(f'\n{head}')
    for name, tb in failed:
        print(f'===== FAIL {name} =====')
        print(tb.rstrip('\n'))
    print(f'===== end {head} =====')
    return 1


if __name__ == '__main__':
    raise SystemExit(_run())
