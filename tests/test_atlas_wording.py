#!/usr/bin/env python3
"""Words ATLAS may not say (#514, D1 2.5).

Every string a student can read on the ATLAS screen is checked: the task
catalog (titles, rows, warnings, HV notes, boxes, search reasons) and the
string constants in atlas.py and atlas_catalog.py (an AST walk). Search
terms are not checked: they are words a student might type, never shown.

  * No promise words: "safe", "protect", "guarantee", "verified",
    "locked" and the like (whole words, any case). Allowed: the
    negations "not a safety device", "not the safety chain", "not
    verified", "cannot verify".
  * Practice never claims "no voltage" or "nothing turns on": it sends
    nothing to the generator, and what was left on stays on. "makes no
    HV" is said only of the board, on the board card.
  * In-house words stay out: "watchdog" (say "breakdown stop"),
    "preset", "lease".
  * ASCII only, no "--" used as a dash, no exclamation marks (the "!"
    drawn inside a warning triangle is a shape, not a sentence).

Headless: no Tk.

Run: .venv/bin/python tests/test_atlas_wording.py
"""
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(
    _os.path.abspath(__file__))))

import ast
import json
import os
import re

import atlas_catalog as ac

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = ('atlas.py', 'atlas_catalog.py')

BANNED = ('safe', 'safely', 'safety interlock', 'protect', 'protected',
          'protects', 'guarantee', 'verified', 'locked', 'unlock',
          'watchdog', 'preset', 'lease', 'no voltage', 'nothing turns on',
          'turns nothing on', 'makes no hv')
ALLOWED = ('not a safety device', 'not the safety chain', 'not verified',
           'cannot verify')
# (item id, phrase): a banned phrase that is true where it stands.
ALLOWED_BY_ID = {('board_measure', 'makes no hv')}

# Module constants that hold the rules themselves, not shown text.
RULE_NAMES = {'BANNED_TITLE_WORDS', 'DOES_NOT_BAD_FIRST', 'STOPWORDS',
              'WEAK_WORDS', 'TITLE_CAPS', 'TITLE_FIRST_WORDS', 'TOKENS',
              'SECTION_IDS', 'HV_CLASSES', 'OPTION_HV_CLASSES', 'HV_ORDER',
              'NEEDS_NOTE', 'NULL_PURPOSE_OK', 'PLATFORMS', 'NEEDS',
              'TARGET_KINDS', 'SAVES_KINDS', 'BOXES', 'RUN_FILTERS',
              'MANUAL_DOCS', 'MANUAL_SECTION_IDS', 'TAB_SLUGS', 'PURPOSES',
              'SCAN_PROBLEMS', 'STATE_ORDER', 'EMPTY_SUGGESTIONS'}


def _catalog_strings():
    """(where, item id, text) for every shown string in the catalog."""
    with open(ac.CATALOG_PATH, encoding='utf-8') as fh:
        data = json.load(fh)
    out = []

    def walk(obj, path, owner):
        if isinstance(obj, dict):
            owner = obj.get('id', owner) if isinstance(obj.get('id'),
                                                       str) else owner
            for k, v in obj.items():
                if k in ('terms', 'id', 'kind', 'tab', 'script', 'args',
                         'path', 'anchor', 'doc', 'features', 'platforms',
                         'needs', 'sections', 'purpose', 'hv',
                         'hv_from_registry', 'preselect', 'box', 'filter',
                         'one_per', 'before', 'card', 'option',
                         'fallback_option', 'key'):
                    continue
                walk(v, f'{path}.{k}', owner)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f'{path}[{i}]', owner)
        elif isinstance(obj, str):
            out.append((path, owner, obj))

    walk(data, 'catalog', None)
    return out


def _module_strings(name):
    """(where, None, text) for the string constants a module can show."""
    src = open(os.path.join(REPO, name), encoding='utf-8').read()
    tree = ast.parse(src)
    skip = set()
    for node in ast.walk(tree):
        # docstrings
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(
                    getattr(body[0], 'value', None), ast.Constant):
                skip.add(id(body[0].value))
        # rule constants
        if isinstance(node, ast.Assign) and any(
                getattr(t, 'id', '') in RULE_NAMES for t in node.targets):
            for sub in ast.walk(node.value):
                skip.add(id(sub))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and id(node) not in skip:
            out.append((f'{name}:{node.lineno}', None, node.value))
    return out


def _all_strings():
    out = _catalog_strings()
    for name in MODULES:
        out += _module_strings(name)
    return out


def _hits(text):
    low = text.lower()
    for ok in ALLOWED:
        low = low.replace(ok, ' ')
    found = []
    for word in BANNED:
        if re.search(r'(?<![a-z])' + re.escape(word) + r'(?![a-z])', low):
            found.append(word)
    return found


def test_no_banned_words_in_anything_shown():
    bad = []
    for where, owner, text in _all_strings():
        for word in _hits(text):
            if (owner, word) not in ALLOWED_BY_ID:
                bad.append((where, word, text[:70]))
    assert not bad, bad


def test_the_check_finds_what_it_looks_for():
    assert _hits('This is safe.') == ['safe']
    assert _hits('Protected by the watchdog') == ['protected', 'watchdog']
    assert _hits('ATLAS is not a safety device.') == []
    assert _hits('Practice: no voltage at all') == ['no voltage']
    assert _hits('The board makes no HV.') == ['makes no hv']
    assert _hits('safety') == [] and _hits('please') == []
    assert any('watchdog' in t for _, _, t in
               [('x', None, 'the watchdog')])


def test_practice_never_claims_nothing_is_live():
    for where, owner, text in _all_strings():
        low = text.lower()
        if 'practice' in low or (owner or '').startswith('practice'):
            for bad in ('no voltage', 'nothing turns on', 'no hv',
                        'hv off', 'turns nothing on'):
                assert bad not in low, (where, text)


def test_board_card_alone_says_the_board_makes_no_hv():
    owners = {owner for where, owner, text in _all_strings()
              if 'makes no hv' in text.lower()}
    assert owners == {'board_measure'}, owners


def test_ascii_no_double_dash_no_exclamation():
    bad = []
    for where, owner, text in _all_strings():
        if not text.isascii():
            bad.append((where, 'not ASCII'))
        if '--' in text and not re.search(r'(^|\s)--[a-z]', text):
            bad.append((where, 'double dash', text[:60]))
        if '!' in text and text != '!':
            bad.append((where, 'exclamation', text[:60]))
    assert not bad, bad


def test_the_module_walk_reads_real_strings():
    texts = [t for _, _, t in _module_strings('atlas.py')]
    assert 'What do you want to do?' in texts
    assert any(t.startswith('Not wired yet') for t in texts)
    rules = [t for _, _, t in _module_strings('atlas_catalog.py')]
    assert 'watchdog' not in rules          # the rule list is skipped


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
