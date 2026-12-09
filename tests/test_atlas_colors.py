#!/usr/bin/env python3
"""ATLAS colors read, and no mark is color alone (#514, D1 7.4).

The pairs ATLAS puts words or marks on, measured with the repo's own
helpers (tests/test_ui_colors.py contrast, tests/test_sldea_preview.py
Machado-2009 CVD simulation and its CIEDE2000 floor of 18):

  * words reach WCAG 2.1 SC 1.4.3's 4.5:1 on what they sit on: black on
    the HV chip's orange and the other chips' pale blue, muted, alert and
    link words on the white card, alert notices on the bench's #d9d9d9,
    white on the strip's black and on the warning triangle's brown;
  * marks that carry no words reach WCAG 2.1 SC 1.4.11's 3:1: the HV
    chip's black outline on the card and the strip's pale yellow
    triangle on black;
  * the orange HV fill alone is only about 2.5:1 on white, so the outline,
    the bolt and the word carry the cue; this is measured, so it can fail;
  * the HV orange and the no-HV pale blue stay 18 or more apart under
    normal, deutan, protan and tritan vision;
  * every class chip has its word, every HV chip its bolt and its 2 px
    black outline, and no muted word is ever written on the orange;
  * every color literal in atlas.py is a Tol color.

Headless: no Tk.

Run: .venv/bin/python tests/test_atlas_colors.py
"""
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(
    _os.path.abspath(__file__))))
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))

import ast
import os
import re

import test_sldea_preview as cvd
import test_ui_colors as tuc
import ui_colors as uc

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WHITE, BLACK, BENCH_BG = '#FFFFFF', '#000000', tuc.BENCH_BG


def _atlas_constants():
    """atlas.py's module constants, read from source (atlas imports Tk)."""
    tree = ast.parse(open(os.path.join(REPO, 'atlas.py'),
                          encoding='utf-8').read())
    env = {'uc': uc}
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and \
                isinstance(node.targets[0], ast.Name) and \
                node.targets[0].id in ('CARD_BG', 'STRIP_BG', 'CLASS_CHIPS'):
            out[node.targets[0].id] = eval(compile(  # noqa: S307
                ast.Expression(node.value), 'atlas.py', 'eval'), env)
    return out


ATLAS = _atlas_constants()

TEXT_PAIRS = [   # (words, background, why)
    (uc.TEXT, uc.ROW_LIVE, 'HV chip word'),
    (uc.TEXT, uc.ROW_DRY, 'no-HV chip word'),
    (uc.TEXT, ATLAS['CARD_BG'], 'card text'),
    (uc.TEXT_MUTED, ATLAS['CARD_BG'], 'Saves to, state chips'),
    (uc.TEXT_ALERT, ATLAS['CARD_BG'], 'card warning row'),
    (uc.TEXT_OK, ATLAS['CARD_BG'], 'First time? link'),
    (uc.TEXT_ALERT, BENCH_BG, 'notice line'),
    (uc.TEXT_MUTED, BENCH_BG, 'header line, key hint'),
    (uc.TEXT_ON_FILL, ATLAS['STRIP_BG'], 'strip words'),
    (uc.TEXT_ON_FILL, uc.TEXT_ALERT, '"!" in the warning triangle'),
    (ATLAS['STRIP_BG'], uc.TOOLTIP_BG, '"!" in the strip triangle'),
]
MARK_PAIRS = [   # (mark, background, why): non-text, 3:1
    (BLACK, ATLAS['CARD_BG'], 'HV chip outline on the card'),
    (BLACK, BENCH_BG, 'fast path outline on the bench gray'),
    (uc.TOOLTIP_BG, ATLAS['STRIP_BG'], 'strip triangle'),
    (uc.TEXT_ALERT, ATLAS['CARD_BG'], 'warning triangle'),
]


def test_words_reach_4_5():
    bad = [(why, round(tuc._contrast(a, b), 2)) for a, b, why in TEXT_PAIRS
           if tuc._contrast(a, b) < 4.5]
    assert not bad, bad


def test_marks_reach_3():
    bad = [(why, round(tuc._contrast(a, b), 2)) for a, b, why in MARK_PAIRS
           if tuc._contrast(a, b) < 3.0]
    assert not bad, bad


def test_the_orange_fill_alone_would_fail_so_the_outline_carries_it():
    assert tuc._contrast(uc.ROW_LIVE, WHITE) < 3.0
    assert tuc._contrast(uc.ROW_LIVE, BENCH_BG) < 3.0
    assert round(tuc._contrast(BLACK, uc.ROW_LIVE), 2) == 8.35
    assert round(tuc._contrast(uc.TEXT_MUTED, uc.ROW_LIVE), 2) < 4.5


def test_hv_and_no_hv_chips_survive_color_blindness():
    de = cvd._worst_de(uc.ROW_LIVE, uc.ROW_DRY)
    assert de >= cvd.CVD_FLOOR, de


def test_every_chip_has_its_word_and_hv_chips_their_bolt_and_outline():
    chips = ATLAS['CLASS_CHIPS']
    assert set(chips) == {'hv', 'mixed', 'low_voltage', 'measures_only',
                          'practice', 'none'}, set(chips)
    for cls, (words, fill, bw, border, icon, bold) in chips.items():
        assert words.strip(), cls
        if cls in ('hv', 'mixed'):
            assert 'HV' in words.split(), (cls, words)
            assert (fill, bw, border, icon, bold) == (
                uc.ROW_LIVE, 2, uc.TEXT, 'bolt', True), cls
        else:
            assert fill == uc.ROW_DRY and icon != 'bolt', cls
            assert 'HV' not in words.split() or words == 'No HV', cls


def test_no_muted_word_on_the_orange():
    src = open(os.path.join(REPO, 'atlas.py'), encoding='utf-8').read()
    # chip words are drawn in uc.TEXT whatever the fill
    m = re.search(r"def draw_class_chip.*?\n(?=def )", src, re.S)
    assert m and 'fill=uc.TEXT,' in m.group(0)
    assert 'TEXT_MUTED' not in m.group(0).split('create_text', 1)[1]


def test_every_color_literal_in_atlas_is_tol():
    src = open(os.path.join(REPO, 'atlas.py'), encoding='utf-8').read()
    found = set(c.upper() for c in re.findall(r"'(#[0-9A-Fa-f]{6})'", src))
    assert found, 'no literals found: the scan is broken'
    assert found <= tuc.TOL, found - tuc.TOL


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
