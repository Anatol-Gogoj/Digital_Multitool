#!/usr/bin/env python3
"""Headless tests for the #522 review: an OUTP? reply that does not carry
a load or a polarity gives None from BK4055B.get_output_dict (no guessed
HZ / NOR), and the Signal Gen tab's two readers handle that None (no
hardware, no Tk).

* _sg_show_applied shows an unread load or polarity as '--', never as
  'None' and never as the last value shown.
* _sg_populate_inputs blanks the Load field for an unread load, so Apply,
  a sweep and a preset save refuse (_sg_load_to_wire) until a load is
  chosen, and leaves the Polarity field as it was for an unread polarity.
* A read load and polarity still land as before.

Run: .venv/bin/python tests/test_sg_outp_unread.py
"""
import os as _os
import sys as _sys
import types as _types

_sys.path.insert(0, _os.path.dirname(_os.path.dirname(
    _os.path.abspath(__file__))))

import gui  # noqa: E402

G = gui.InstrumentControlGUI


class _Label:
    def __init__(self, text='old'):
        self.text = text

    def config(self, text=None, **_kw):
        # tkinter drops a None option, so a None text keeps the old one;
        # the fake does the same, which is what the readers must avoid
        if text is not None:
            self.text = text


class _Var:
    def __init__(self, value='', values=()):
        self.value = value
        self.values = list(values)
        self.sets = []

    def set(self, value):
        self.sets.append(value)
        self.value = value

    def get(self):
        return self.value

    def __getitem__(self, key):
        assert key == 'values', key
        return self.values


class _Entry:
    def __init__(self, value=''):
        self.value = value

    def delete(self, *_a):
        self.value = ''

    def insert(self, _i, text):
        self.value = text

    def get(self):
        return self.value


def _app(load='50', polarity='INVT'):
    applied = {k: _Label() for k in
               ('waveform', 'arb', 'load', 'polarity', 'burst',
                *gui.SG_BSWV_KEYS)}
    widgets = {'applied': applied,
               'waveform': _Var('SINE'),
               'load': _Var(load),
               'polarity': _Var(polarity, ('NOR', 'INVT')),
               'output': _Var(False),
               'burst_on': _Var(False), 'burst_trsr': _Var('MAN'),
               'burst_ncyc': _Entry('1')}
    for key in gui.SG_BSWV_KEYS:
        widgets[key] = _Entry('')
    app = _types.SimpleNamespace(sg_channel_widgets={1: widgets},
                                 buttons=[])
    app._sg_set_output_button = lambda ch, on: app.buttons.append((ch, on))
    app._sg_update_visibility = lambda ch: None
    app._sg_redraw_preview = lambda ch: None
    app._set_entry = G._set_entry
    app._sg_show_applied = lambda ch, data: G._sg_show_applied(app, ch, data)
    app._sg_load_to_wire = lambda ch: G._sg_load_to_wire(app, ch)
    return app, widgets


def _data(load, polarity, state=False):
    return {'bswv': {'WVTP': 'DC', 'OFST': 0.5},
            'outp': {'state': state, 'load': load, 'polarity': polarity,
                     'token': 'ON' if state else 'OFF'},
            'burst': None, 'sync': None, 'arb': None}


def test_show_applied_shows_an_unread_load_and_polarity_as_not_read():
    app, widgets = _app()
    G._sg_show_applied(app, 1, _data(None, None))
    applied = widgets['applied']
    assert applied['load'].text == '--', applied['load'].text
    assert applied['polarity'].text == '--', applied['polarity'].text


def test_show_applied_shows_a_read_load_and_polarity():
    app, widgets = _app()
    G._sg_show_applied(app, 1, _data('HZ', 'NOR'))
    assert widgets['applied']['load'].text == gui.SG_LOAD_HIGHZ
    assert widgets['applied']['polarity'].text == 'NOR'
    G._sg_show_applied(app, 1, _data('50', 'INVT'))
    assert widgets['applied']['load'].text == '50'
    assert widgets['applied']['polarity'].text == 'INVT'


def test_populate_blanks_the_load_field_for_an_unread_load():
    app, widgets = _app(load='50', polarity='INVT')
    G._sg_populate_inputs(app, 1, _data(None, None))
    assert widgets['load'].get() == '', widgets['load'].sets
    assert None not in widgets['load'].sets, widgets['load'].sets
    assert 'None' not in widgets['load'].sets, widgets['load'].sets
    # an unread polarity leaves the field as it was
    assert widgets['polarity'].get() == 'INVT', widgets['polarity'].sets
    assert widgets['polarity'].sets == [], widgets['polarity'].sets
    # and the blank load is refused by every writer that reads the field
    try:
        G._sg_load_to_wire(app, 1)
    except ValueError as e:
        assert "CH1's Load is blank" in str(e), e
    else:
        raise AssertionError("an unread load reached the wire")


def test_apply_on_a_blank_load_shows_a_box_writes_nothing_and_chains_on():
    """Review of #522: _sg_load_to_wire sat after Apply's try, so a blank
    Load raised out of the Tk callback: no box, and a preset chain's
    `_then` never ran."""
    app, widgets = _app(load='')
    widgets['arb_name_var'] = _Var('')
    widgets['sync_on'] = _Var(False)
    widgets['burst_prd'] = _Entry('')
    widgets['waveform'] = _Var('DC')
    for key in gui.SG_BSWV_KEYS:
        widgets[key] = _Entry('0')
    app._sg_live_locked = lambda ch: False
    app._sg_sweep_locked = lambda ch: False
    writes = []
    app.sg = _types.SimpleNamespace(
        set_basic_wave=lambda *a, **k: writes.append(('bswv', a, k)),
        set_load_polarity=lambda *a, **k: writes.append(('load', a, k)))
    app._run_bg = lambda *a, **k: writes.append(('run_bg', a, k))
    boxes, chained = [], []
    real = gui.messagebox.showerror
    gui.messagebox.showerror = lambda title, text, **k: boxes.append(
        (title, text))
    try:
        G.apply_sg_channel(app, 1, _then=lambda: chained.append(1))
    finally:
        gui.messagebox.showerror = real
    assert boxes and boxes[0][0] == "Configuration Error", boxes
    assert "CH1's Load is blank" in boxes[0][1], boxes
    assert chained == [1], chained
    assert writes == [], writes


def test_populate_sets_a_read_load_and_polarity():
    app, widgets = _app(load='', polarity='NOR')
    G._sg_populate_inputs(app, 1, _data('HZ', 'INVT'))
    assert widgets['load'].get() == gui.SG_LOAD_HIGHZ
    assert widgets['polarity'].get() == 'INVT'
    assert G._sg_load_to_wire(app, 1) == 'HZ'
    G._sg_populate_inputs(app, 1, _data('50', 'NOR'))
    assert widgets['load'].get() == '50'
    assert G._sg_load_to_wire(app, 1) == '50'


def test_the_driver_gives_none_on_a_state_only_reply():
    """End to end: the real parse on a reply with no LOAD / PLRT feeds the
    readers None, and neither shows nor writes a value for it."""
    import instruments
    sg = instruments.BK4055B.__new__(instruments.BK4055B)
    sg.ask = lambda cmd: 'C1:OUTP OFF'
    outp = sg.get_output_dict(1, check_echo=True)
    assert (outp['load'], outp['polarity']) == (None, None), outp
    app, widgets = _app(load='50', polarity='INVT')
    data = {'bswv': {'WVTP': 'DC'}, 'outp': outp, 'burst': None,
            'sync': None, 'arb': None}
    G._sg_populate_inputs(app, 1, data)
    assert widgets['load'].get() == ''
    assert widgets['applied']['load'].text == '--'
    assert widgets['applied']['polarity'].text == '--'


def _run():
    import traceback
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    failed = []
    for t in tests:
        try:
            t()
        except Exception:
            failed.append((t.__name__, traceback.format_exc()))
            print(f"FAIL {t.__name__}")
            continue
        print(f"PASS {t.__name__}")
    if not failed:
        print(f"\n{len(tests)} tests passed")
        return 0
    head = f"{len(failed)} of {len(tests)} tests failed"
    print(f"\n{head}")
    for name, tb in failed:
        print(f"===== FAIL {name} =====")
        print(tb.rstrip('\n'))
    print(f"===== end {head} =====")
    return 1


if __name__ == '__main__':
    raise SystemExit(_run())
