#!/usr/bin/env python3
"""The ATLAS home screen, built in Tk (#514, D1 7 and 8.2).

What these pin down, on a real Tk window:

  * the regions sit where D1 7.2 puts them at 1920 x 1080 (header,
    notices, question row, fast paths, headings, three card columns,
    status line, strip at the bottom), read with winfo_* calls;
  * every title, row and chip fits its row with the real font, on the
    home screen, in search results for many queries, and in every chooser;
  * every card has its class chip with words; HV and Some HV chips are the
    orange fill with a 2 px black outline and a drawn bolt;
  * the Tab order is D1 7.5's, arrows, Home and End move as it says, a
    printable key on a card types into the search box, Enter in the search
    box does nothing (scanners send Enter), Esc clears;
  * a desk grays exactly the bench-only cards and keeps them focusable;
    the narrow layout at 1097 x 617 is one column with nothing cut off;
  * no box has a default button or a Return binding on a button; a
    printable key in a chooser disarms Return; every window has the strip;
  * an item that is not open never "opens"; building the screen and
    opening every item starts no process and opens no socket;
  * a scanned label is cleared from the box and never shown;
  * a broken catalog shows one message, not a traceback.

Skipped, and counted as skipped, when there is no display.

Run: .venv/bin/python tests/test_atlas_gui.py
"""
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(
    _os.path.abspath(__file__))))

import os
import socket
import subprocess
import tempfile
import tkinter as tk
import webbrowser

import atlas
import atlas_catalog as ac
import ui_colors as uc


class _Skip(Exception):
    """The test could not run here (no display): reported, not passed."""


class _Event:
    def __init__(self, char='', state=0, widget=None):
        self.char, self.state, self.widget = char, state, widget
        self.keysym = char


class _App:
    """A built AtlasApp in its own root, destroyed on exit."""

    def __init__(self, **kw):
        self.kw = kw

    def __enter__(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise _Skip(f'no display: {exc}')
        size = self.kw.pop('size', None)
        self.app = atlas.AtlasApp(self.root, **self.kw)
        if size:
            self.root.geometry(f'{size[0]}x{size[1]}+0+0')
        self.root.update()
        return self.app

    def __exit__(self, *exc):
        try:
            self.app.shutdown()
        except tk.TclError:
            pass
        return False


def _bench(**kw):
    kw.setdefault('platform', 'bench')
    kw.setdefault('layout', 'wide')
    return _App(**kw)


def _rel(widget, root):
    return (widget.winfo_rootx() - root.winfo_rootx(),
            widget.winfo_rooty() - root.winfo_rooty(),
            widget.winfo_width(), widget.winfo_height())


def _near(got, want, tol=2):
    return all(abs(g - w) <= tol for g, w in zip(got, want))


def _close_boxes(app):
    for box in list(app.boxes):
        box.close()
    app.root.update()


def _all_items(app):
    for card in app.catalog.cards:
        yield card
        yield from ac.options_of(card)
    yield from app.catalog.extras


# ---------------------------------------------------------------- layout

def test_regions_sit_where_d1_puts_them():
    with _bench() as app:
        root = app.root
        assert (root.winfo_width(), root.winfo_height()) == (1920, 1080), \
            (root.winfo_width(), root.winfo_height())
        y = 0
        for name, h in (('header', 56), ('notices', 30), ('question', 64),
                        ('fast', 92), ('headings', 32)):
            got = _rel(root.nametowidget(name), root)
            assert _near(got, (0, y, 1920, h)), (name, got)
            y += h
        strip = root.nametowidget('strip')
        sx, sy, sw, sh = _rel(strip, root)
        assert (sy + sh, sw) == (1080, 1920) and sh >= 40, (sy, sh)
        status = _rel(root.nametowidget('status'), root)
        assert _near(status, (0, sy - 48, 1920, 48)), status
        entry = _rel(root.nametowidget('question.entry_holder'), root)
        assert _near(entry, (520, 56 + 30 + 10, 800, 44)), entry
        for key, text, bx, bw in atlas.BUTTONS:
            b = _rel(app.buttons[key], root)
            assert _near(b, (bx, 96, bw, 44)), (key, b)
        for i, t in enumerate(app.fast_tiles):
            got = _rel(t, root)
            assert _near(got, (atlas.FAST_X[i], 150 + 6, 900, 80)), got
        top = 56 + 30 + 64 + 92 + 32
        for c, col in enumerate(app.columns):
            for r, tile in enumerate(col):
                got = _rel(tile, root)
                assert _near(got, (atlas.COL_X[c], top + r * 100, 600, 92)), \
                    (tile.item['id'], got)
        assert [len(c) for c in app.columns] == [6, 6, 4]
        # Six cards fit with no scrolling at 1080 px.
        assert not app.vbar.winfo_ismapped()


def test_every_text_fits_its_row():
    queries = ('trek', 'test', 'plot', 'trek beeping', 'piezo', 'label',
               'zzzz', 'capacitance', 'end', 'manual', 'drive', 'photo')
    feats = {k: True for k in ac.FEATURES}
    for kw in ({}, {'features': feats}, {'platform': 'desk'}):
        with _bench(**kw) as app:
            tiles = app.cards + app.fast_tiles
            bad = [(t.kind, getattr(t, 'item', {}).get('id'), t.overflow)
                   for t in tiles if t.overflow]
            for q in queries:
                app.entry_var.set(q)
                app.run_search()
                app.root.update()
                bad += [(q, t.item['id'], t.overflow)
                        for t in app.result_tiles if t.overflow]
            app.clear_search()
            for card in app.catalog.cards:
                if ac.options_of(card) and app.state_of(card) == ac.OPEN:
                    box = app.open_item(card)
                    app.root.update()
                    bad += [(card['id'], r.option['id'], r.overflow)
                            for r in box.rows if r.overflow]
                    _close_boxes(app)
            assert not bad, (kw.keys(), bad)


def test_every_card_has_a_worded_class_chip_and_hv_chips_their_cue():
    with _bench() as app:
        for tile in app.cards + app.fast_tiles:
            item = tile.item if hasattr(tile, 'item') else \
                app.catalog.item(tile.fast['card'])
            hv = item['hv']
            rects = tile.find_withtag(f'chip:{hv}')
            assert len(rects) == 1, (item['id'], hv)
            words = [tile.itemcget(i, 'text') for i in
                     tile.find_withtag('chiptext')]
            assert atlas.CLASS_CHIPS[hv][0] in words, (item['id'], words)
            r = rects[0]
            if hv in ('hv', 'mixed'):
                assert tile.itemcget(r, 'fill').upper() == uc.ROW_LIVE
                assert tile.itemcget(r, 'outline').upper() == uc.TEXT
                assert float(tile.itemcget(r, 'width')) == 2.0
                assert tile.find_withtag('icon:bolt'), item['id']
            else:
                assert tile.itemcget(r, 'fill').upper() == uc.ROW_DRY
                assert not tile.find_withtag('icon:bolt'), item['id']


def test_cards_show_does_and_does_not_or_their_state():
    with _bench() as app:
        for tile in app.cards:
            item, state = tile.item, app.state_of(tile.item)
            texts = {tile.itemcget(i, 'text') for i in tile.find_all()
                     if tile.type(i) == 'text'}
            assert 'Does:' in texts and item['does'] in texts, item['id']
            if state == ac.OPEN:
                assert item['does_not'] in texts, item['id']
            else:
                assert tile.find_withtag(f'state:{state}'), item['id']
                assert atlas.NOT_READY_REASON in texts, item['id']
            if item.get('warning'):
                assert 'Warning: ' + item['warning'] in texts
                assert tile.find_withtag('icon:warn')
        # With every flag on, every bench card reads Does not.
    feats = {k: True for k in ac.FEATURES}
    with _bench(features=feats) as app:
        for tile in app.cards:
            texts = {tile.itemcget(i, 'text') for i in tile.find_all()
                     if tile.type(i) == 'text'}
            assert tile.item['does_not'] in texts, tile.item['id']


# ---------------------------------------------------------------- keys

def test_tab_order_is_d1s():
    with _bench() as app:
        want = [app.entry] + [app.buttons[k] for k, *_ in atlas.BUTTONS]
        want += app.fast_tiles
        for sec in ac.SECTION_IDS:
            want += [t for t in app.cards if t.section == sec]
        assert app.chain == want
        ids = [t.item['id'] for t in app.cards]
        assert ids[:6] == ['take_photo', 'webcam_stepped', 'board_measure',
                           'instrument_by_hand', 'capacitance', 'logging']
        assert ids[6:12] == ['practice', 'sldea_run', 'siggen_trek',
                             'lv_device', 'webcam_stepped', 'board_measure']
        assert app.next_in_chain(app.cards[-1], 1) is app.entry
        assert app.next_in_chain(app.entry, -1) is app.cards[-1]
        assert app.next_in_chain(app.entry, 1) is app.buttons['clear']
        for t in app.cards + app.fast_tiles:
            assert str(t.cget('takefocus')) == '1'


def test_arrows_home_and_end():
    with _bench() as app:
        cols = app.columns
        at = app.arrow_target
        assert at(cols[0][0], 'down') is cols[0][1]
        assert at(cols[0][5], 'down') is cols[0][5]
        assert at(cols[0][0], 'up') is app.fast_tiles[0]
        assert at(cols[2][0], 'up') is app.fast_tiles[1]
        assert at(cols[0][3], 'right') is cols[1][3]
        assert at(cols[1][5], 'right') is cols[2][3]    # its last card
        assert at(cols[2][1], 'left') is cols[1][1]
        assert at(cols[0][1], 'left') is None
        assert at(cols[1][2], 'home') is app.cards[0]
        assert at(cols[1][2], 'end') is app.cards[-1]
        assert at(app.fast_tiles[0], 'down') is cols[0][0]
        assert at(app.fast_tiles[0], 'up') is app.entry
        assert at(app.fast_tiles[0], 'right') is app.fast_tiles[1]


def test_a_printable_key_on_a_card_types_into_the_search_box():
    with _bench() as app:
        card = app.cards[3]
        assert app._type_to_search(_Event('p', widget=card)) == 'break'
        assert app._type_to_search(_Event('l', widget=card)) == 'break'
        assert app.entry_var.get() == 'pl'
        app._type_to_search(_Event('/', widget=card))     # focus only
        assert app.entry_var.get() == 'pl'
        assert app._type_to_search(_Event(' ', widget=card)) is None
        assert app._type_to_search(_Event('f', state=4)) is None  # Ctrl+F


def test_enter_in_the_search_box_does_nothing_and_esc_clears():
    with _bench() as app:
        assert app.entry.bind('<Return>'), 'Return is not bound on the entry'
        app.entry_var.set('trek')
        app.run_search()
        app.root.update()
        app.root.focus_force()
        app.entry.focus_force()
        app.root.update()
        if app.root.focus_get() is app.entry:
            app.entry.event_generate('<KeyPress-Return>')
            app.root.update()
        assert app.opened == [] and app.boxes == []
        assert app.mode == 'search' and app.entry_var.get() == 'trek'
        assert [t.item['id'] for t in app.result_tiles][:3] == [
            'sldea_run', 'siggen_trek', 'webcam_stepped']
        app._entry_escape(None)
        app.root.update()
        assert app.entry_var.get() == '' and app.mode == 'sections'
        assert app.result_tiles == [] and len(app.cards) == 16


def test_search_mode_and_the_empty_view():
    with _bench() as app:
        app.entry_var.set('zzzz')
        app.run_search()
        app.root.update()
        assert app.mode == 'search' and app.result_tiles == []
        words = [b.cget('text') for b in app.suggest_buttons]
        assert words[:4] == list(ac.EMPTY_SUGGESTIONS), words
        assert 'trek' not in words
        app.suggest_buttons[0].invoke()
        app.run_search()
        app.root.update()
        assert app.entry_var.get() == 'plot'
        assert app.result_tiles[0].item['id'] == 'review_run'
        # The OR line shows above the rows.
        app.entry_var.set('trek beeping')
        app.run_search()
        app.root.update()
        msg = app.inner.nametowidget('message')
        assert msg.cget('text') == ac.OR_LINE
        assert app.result_tiles[0].item['id'] == 'something_wrong'


def test_a_scanned_label_is_cleared_and_never_shown():
    host = 'labhost.example'
    with _bench() as app:
        app.entry_var.set(f'https://{host}/s/20261022-007-5')
        app.run_search()
        app.root.update()
        assert app.entry_var.get() == ''
        shown = [w.cget('text') for w in app.inner.winfo_children()
                 if isinstance(w, tk.Label)]
        assert shown and shown[0].startswith('Sample 20261022-007-5.')
        assert not any(host in s for s in shown), shown
        app.entry_var.set(f'{host}/garbage')
        app.run_search()
        app.root.update()
        shown = [w.cget('text') for w in app.inner.winfo_children()
                 if isinstance(w, tk.Label)]
        assert shown == [ac.LABEL_MESSAGE], shown


# ---------------------------------------------------------------- platforms

def test_a_desk_grays_exactly_the_bench_only_cards():
    with _App(platform='desk', layout='wide') as app:
        for t in app.cards:
            bench_only = 'desk' not in t.item['platforms']
            assert bool(t.find_withtag('state:not_on_this_pc')) == \
                bench_only, t.item['id']
            assert t in app.chain
        header = app.root.nametowidget('header.right.platform')
        assert header.cget('text') == 'Desk PC: no instrument control here'
        # A desk shows one muted line, not the black strip.
        strip = app.root.nametowidget('strip')
        assert str(strip.cget('bg')).upper() != '#000000'


def test_the_narrow_layout_is_one_column_with_nothing_cut_off():
    with _App(platform='desk', layout='narrow', size=(1097, 617)) as app:
        root = app.root
        assert (root.winfo_width(), root.winfo_height()) == (1097, 617)
        assert len(app.cards) == 16 and len(app.columns) == 3
        xs = {t.winfo_rootx() - root.winfo_rootx() for t in app.cards}
        assert xs == {40}, xs
        for t in app.cards + app.fast_tiles:
            assert t.overflow == [], (t.kind, t.overflow)
            assert t.winfo_rootx() - root.winfo_rootx() + t.winfo_width() \
                <= 1097 - 16
        assert app.vbar.winfo_ismapped()
        for key, *_ in atlas.BUTTONS:
            b = app.buttons[key]
            assert 0 <= b.winfo_rootx() - root.winfo_rootx()
            assert b.winfo_rootx() - root.winfo_rootx() + b.winfo_width() \
                <= 1097
        holder = root.nametowidget('question.entry_holder')
        assert _rel(holder, root)[2] == 1097 - 80
        assert app.arrow_target(app.fast_tiles[0], 'down') is \
            app.fast_tiles[1]
        assert app.arrow_target(app.cards[0], 'up') is app.fast_tiles[1]


# ---------------------------------------------------------------- boxes

def _buttons(widget):
    out = []
    for w in widget.winfo_children():
        if isinstance(w, tk.Button):
            out.append(w)
        out += _buttons(w)
    return out


def test_boxes_have_no_default_and_no_return_on_buttons_and_carry_the_strip():
    with _bench() as app:
        cat = app.catalog
        opened = [
            app.open_item(cat.item('sldea_run')),          # not ready, HV
            app.open_item(cat.item('review_run')),         # chooser
            app.open_item(cat.item('cap_board_step')),     # info
            app.open_item(cat.item('cap_lcr')),            # step box
            app.open_something_wrong(),
            app.open_item(cat.item('bench_status')),       # not ready extra
        ]
        kinds = [type(b).__name__ for b in opened]
        assert kinds == ['NotReadyBox', 'ChooserBox', 'InfoBox', 'StepBox',
                         'SomethingWrongBox', 'NotReadyBox'], kinds
        for box in opened:
            assert box.nametowidget('strip').winfo_exists()
            assert not box.bind('<Return>'), type(box).__name__
            for b in _buttons(box):
                assert str(b.cget('default')) != 'active', b.cget('text')
                assert not b.bind('<Return>'), b.cget('text')
                assert not b.bind('<KP_Enter>'), b.cget('text')
        texts = [b.cget('text') for b in _buttons(opened[0])]
        assert texts == [atlas.PRACTICE_BUTTON, 'Close (Esc)'], texts
        texts = [b.cget('text') for b in _buttons(opened[3])]
        assert texts == ['Back', 'Done, open the LCR tab'], texts
        _close_boxes(app)
    with _App(platform='desk', layout='wide') as app:
        box = app.open_item(app.catalog.item('sldea_run'))
        assert type(box).__name__ == 'NotOnThisPcBox'
        assert [b.cget('text') for b in _buttons(box)] == ['Close (Esc)']
        _close_boxes(app)
        box = app.open_item(app.catalog.item('take_photo'))
        assert [b.cget('text') for b in _buttons(box)] == [
            atlas.EDIT_ONLY_BUTTON, 'Close (Esc)']


def test_a_typed_key_in_a_chooser_disarms_return():
    with _bench() as app:
        box = app.open_item(app.catalog.item('review_run'))
        app.root.update()
        assert box.armed()
        assert box._on_key(_Event('a')) == 'break'
        assert not box.armed()
        assert box.typing.cget('text') == atlas.TYPING_LINE
        assert box._enter(box.rows[1]) == 'break'
        assert box in app.boxes and app.opened == []
        assert box._on_key(_Event(' ')) is None           # Space is not typing


def test_chooser_focus_starts_on_an_open_non_hv_row():
    with _bench() as app:
        box = app.open_item(app.catalog.item('capacitance'))
        app.root.update()
        first = next(r for r in box.rows if app.state_of(r.option) == ac.OPEN
                     and r.option['hv'] != 'hv')
        assert first.option['id'] == 'cap_lcr'


def test_opening_starts_nothing_and_only_open_items_reach_not_wired():
    calls = []

    def spy(name):
        def f(*a, **k):
            calls.append(name)
            raise AssertionError(f'{name} called')
        return f

    saved = (subprocess.Popen, socket.socket, webbrowser.open,
             getattr(os, 'startfile', None), os.system)
    subprocess.Popen = spy('Popen')
    socket.socket = spy('socket')
    webbrowser.open = spy('webbrowser.open')
    os.system = spy('os.system')
    if saved[3] is not None:
        os.startfile = spy('startfile')
    try:
        for platform in ('bench', 'desk'):
            with _App(platform=platform, layout='wide') as app:
                for item in _all_items(app):
                    before = list(app.opened)
                    state = app.state_of(item)
                    app.open_item(item)
                    app.root.update()
                    leaf = not ac.options_of(item) and \
                        item['target']['kind'] not in (
                            'info', 'box', 'card') and \
                        not item['target'].get('before')
                    if state != ac.OPEN or not leaf:
                        assert app.opened == before, (platform, item['id'])
                    else:
                        assert app.opened == before + [item['id']], \
                            item['id']
                        assert app.status_text.startswith('Not wired yet')
                    _close_boxes(app)
                for fp in app.catalog.fast_paths:
                    app.open_fast(fp)
                    _close_boxes(app)
    finally:
        (subprocess.Popen, socket.socket, webbrowser.open, _sf,
         os.system) = saved
        if _sf is not None:
            os.startfile = _sf
    assert calls == [], calls


def test_the_fast_paths():
    with _bench() as app:
        box = app.open_fast(app.catalog.fast_paths[0])
        assert type(box).__name__ == 'NotReadyBox'     # HV not ready yet
        _close_boxes(app)
        app.open_fast(app.catalog.fast_paths[1])       # run list not built
        assert app.opened == ['plot'], app.opened
        assert app.status_text == 'Not wired yet: would open SLDEA plot ' \
            'window.'


def test_a_broken_catalog_shows_one_message():
    d = tempfile.mkdtemp()
    path = os.path.join(d, 'atlas_tasks.json')
    try:
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('{"schema": 3}')
        with _App(platform='bench', layout='wide', catalog_path=path) as app:
            msg = app.root.nametowidget('load_error').cget('text')
            assert msg.startswith('ATLAS could not read its task list: ')
            assert msg.endswith('Use the SCPI Control icon instead.')
            assert app.root.nametowidget('strip').winfo_exists()
    finally:
        os.remove(path)
        os.rmdir(d)


def _run():
    import traceback
    names = [n for n in sorted(globals()) if n.startswith('test_')]
    ran = skipped = 0
    failed = []
    for n in names:
        try:
            globals()[n]()
        except _Skip as why:
            skipped += 1
            print('skip', n, f'({why})')
            continue
        except Exception:
            ran += 1
            failed.append((n, traceback.format_exc()))
            print('FAIL', n)
            continue
        ran += 1
        print('ok ', n)
    tail = f'{ran} of {len(names)} tests ran'
    if skipped:
        tail += f' ({skipped} skipped, no display)'
    print(tail)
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
