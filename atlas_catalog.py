#!/usr/bin/env python3
"""ATLAS task catalog: load, validate and search atlas_tasks.json (#514).

This is the deciding half of the ATLAS home screen. It has no Tk, so its
tests run anywhere, including WSL without tkinter (the pattern of
relaunch.py and launch_check.py).

What it holds:
  * load(path) reads atlas_tasks.json (schema 2) and validates every field.
    A broken catalog raises CatalogError naming the item and the field;
    atlas.py shows that message in place of the cards, never a traceback.
  * item_state(item, ctx) says whether an item opens on this PC. In this
    first slice it knows two things only: the platform (bench or desk)
    and the FEATURES flags below. The lab settings, the equipment registry
    and the bench record come in later PRs; none of them can ever make an
    item open that FEATURES keeps shut.
  * search(catalog, text) ranks the cards for what someone typed or
    scanned: a scan pre-check first, so a scanned label is never shown or
    tokenized, then normalization, scores, AND then OR, and one pinned
    "Something is wrong" row.

Stubs: three modules this file will import do not exist yet. Each stand-in
is marked "STUB(<module>)" so the PR that adds the module replaces it:
  * lab_ids (sample ID parser, #510)
  * app_args (TAB_SLUGS, #513)
  * atlas_registry (purpose names, #511)

Stdlib only. Nothing here opens a file other than the catalog, starts a
process, or talks to an instrument.
"""

import json
import os
import re
import types
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(HERE, 'atlas_tasks.json')

SCHEMA = 2
SECTION_IDS = ('acquisition', 'testing', 'logging_samples')

# The HV class of an item. 'info' marks an option that only explains why
# something is not offered; it never opens and never counts toward its
# card's class.
HV_CLASSES = ('hv', 'mixed', 'low_voltage', 'measures_only', 'practice',
              'none')
OPTION_HV_CLASSES = HV_CLASSES + ('info',)
# Highest first: a chooser card takes the highest class of its options.
HV_ORDER = ('hv', 'low_voltage', 'measures_only', 'practice', 'none')
NEEDS_NOTE = ('hv', 'mixed', 'low_voltage')
NULL_PURPOSE_OK = ('none', 'measures_only', 'practice', 'info')

PLATFORMS = ('bench', 'desk')
NEEDS = ('lab.board_tool', 'lab.inventory_base', 'lab.sldea_root')
TARGET_KINDS = ('dm_tab', 'script', 'board', 'web', 'runs', 'chooser',
                'card', 'info', 'box', 'manual')
SAVES_KINDS = ('sldea_dir', 'path', 'box', 'asks', 'server',
               'board_run_dir', 'run_folder', 'practice_dir', 'none')
BOXES = ('something_wrong', 'bench_status', 'end_session')
RUN_FILTERS = ('mine', 'today', 'all')
MANUAL_DOCS = ('dm', 'quickstart')

# The ids of the user manual's chapters (docs/manual-src/build_manual.py
# NAV). A catalog anchor is one of these or an "atlas" sub-anchor, which
# the manual chapter PR adds. tests/test_atlas_catalog.py pins this tuple
# to NAV.
MANUAL_SECTION_IDS = ('start', 'lcr', 'scope', 'siggen', 'arb', 'psu', 'dmm',
                      'logging', 'battery', 'webcam', 'sldea', 'tools')

# STUB(app_args, #513): the tab slugs of gui.MANUAL_TABS, in order. The
# app_args module owns this list once it lands; tests pin the two together
# by reading gui.py's source (importing gui would pull in instruments).
TAB_SLUGS = ('lcr', 'scope', 'siggen', 'psu', 'dmm', 'logging', 'battery',
             'webcam', 'sldea')

# STUB(atlas_registry, #511): the checkout purpose kinds. The registry PR
# replaces this with a check against deploy/atlas_registry.example.json.
PURPOSES = ('standard_sldea', 'trek_waveform', 'stepped_capture',
            'trek_board', 'lcr_then_hv', 'lcr_only', 'lcr_board', 'lv_ch2',
            'lv_two_channel', 'unattended_logging', 'analysis', 'custom')

# What each later PR switches on, in the same diff that ships it. A code
# constant on purpose: no environment variable, lab setting or argument can
# change it (read-only mapping). Every HV item lists dm_hv_gate, so no HV
# item opens from ATLAS until SCPI Control refuses HV writes without its
# own gate.
FEATURES = types.MappingProxyType({
    'dm_hv_gate': False,      # SCPI Control's own HV gate (#516)
    'checkout': False,        # equipment checkout (#515)
    'hv_gate_flow': False,    # the launcher's HV gate step (#516)
    'end_session': False,     # End session button and checklist (#516)
    'bench_status': False,    # "Is the bench ready?" (#515)
    'runs_view': False,       # the run list in this window
    'dm_practice': False,     # practice copy of the standard test
    'practice_runs': False,   # made-up runs to plot
})

# Template tokens allowed in catalog strings.
TOKENS = ('contact', 'practice_dir', 'sldea_root')
TOKEN_DEFAULTS = {'contact': 'a trained person in the lab',
                  'practice_dir': '<this PC\'s practice folder>',
                  'sldea_root': '<the SLDEA data folder>'}

# ---- title and sentence rules (D1 2.1, 2.5) -------------------------------
TITLE_MAX = 36
TITLE_WORDS_MAX = 6
TITLE_FIRST_WORDS = ('Practice', 'Run', 'Drive', 'Take', 'Measure', 'Use',
                     'Log', 'Plot', 'Process', 'Make', 'Check', 'Read',
                     'End', 'Find', 'Is')
# Words that keep their capitals inside a sentence-case title.
TITLE_CAPS = frozenset(
    'SLDEA Trek SG LCR DMM DC HV ID IDs QR CSV CH1 CH2 CH3 kV Wi-Fi ATLAS '
    'DRY LED DEA BK MSO24 5493C 894 9174B 4055B Edge Review PC C'.split())
BANNED_TITLE_WORDS = ('sldea', 'arb', 'watchdog', 'scpi', 'dut', 'energize')
DOES_MAX, DOES_OPTION_MAX, DOES_EXTRA_MAX = 52, 64, 64
DOES_NOT_MAX = 52
DOES_NOT_BAD_FIRST = ('Not', 'Never', 'No', 'Nothing', 'Closing')
WARNING_MAX = 60
HV_NOTE_MAX = 160
SAVES_SHORT_MAX = 40
REASON_MAX = 72
HEADER_LINE_MAX = 100
ID_RE = re.compile(r'[a-z][a-z0-9_]*\Z')
TOKEN_RE = re.compile(r'\{([^{}]*)\}')


class CatalogError(ValueError):
    """atlas_tasks.json broke a rule. The message names the item and field."""


# =========================================================================
# Loading and validation
# =========================================================================

class Catalog:
    """A validated catalog with lookups. Holds the parsed JSON as is."""

    def __init__(self, data):
        self.data = data
        self.header_line = data['header_line']
        self.sections = data['sections']
        self.fast_paths = data['fast_paths']
        self.cards = data['cards']
        self.extras = data['extras']
        self.step_boxes = data['step_boxes']
        self._by_id = {}
        self._parent = {}
        for card in self.cards:
            self._by_id[card['id']] = card
            for opt in options_of(card):
                self._by_id[opt['id']] = opt
                self._parent[opt['id']] = card
        for extra in self.extras:
            self._by_id[extra['id']] = extra

    def item(self, item_id):
        return self._by_id[item_id]

    def parent_of(self, option_id):
        """The card an option belongs to, or None for a card or extra."""
        return self._parent.get(option_id)

    def card_ids(self):
        return [c['id'] for c in self.cards]

    def section_cards(self, section_id):
        """The cards listed under a section, in rank order."""
        cards = [c for c in self.cards if section_id in c['sections']]
        return sorted(cards, key=lambda c: c['rank'])

    def fast_path(self, key):
        for fp in self.fast_paths:
            if fp['key'] == key:
                return fp
        return None


def options_of(item):
    """A chooser's options, else an empty list."""
    target = item.get('target') or {}
    if target.get('kind') == 'chooser':
        return target.get('options') or []
    return []


def load(path=None):
    """Read and validate the catalog. Raises CatalogError on any problem."""
    path = path or CATALOG_PATH
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
    except OSError as exc:
        raise CatalogError(f'cannot read {os.path.basename(path)}: '
                           f'{exc.strerror or exc}') from None
    except ValueError as exc:
        raise CatalogError(f'{os.path.basename(path)} is not valid JSON: '
                           f'{exc}') from None
    validate(data)
    return Catalog(data)


def _fail(where, field, problem):
    raise CatalogError(f'{where}: {field}: {problem}')


def _need(obj, where, field, kind, optional=False):
    """obj[field], checked for type; None when optional and absent."""
    if not isinstance(obj, dict):
        _fail(where, field, 'the item is not an object')
    if field not in obj:
        if optional:
            return None
        _fail(where, field, 'missing')
    value = obj[field]
    if kind is str and not isinstance(value, str):
        _fail(where, field, 'must be text')
    if kind is int and (not isinstance(value, int) or isinstance(value, bool)):
        _fail(where, field, 'must be a whole number')
    if kind is bool and not isinstance(value, bool):
        _fail(where, field, 'must be true or false')
    if kind is list and not isinstance(value, list):
        _fail(where, field, 'must be a list')
    if kind is dict and not isinstance(value, dict):
        _fail(where, field, 'must be an object')
    return value


def _str_list(obj, where, field, allowed=None, optional=False, nonempty=False):
    value = _need(obj, where, field, list, optional)
    if value is None:
        return None
    for v in value:
        if not isinstance(v, str):
            _fail(where, field, 'every entry must be text')
        if allowed is not None and v not in allowed:
            _fail(where, field, f'unknown value "{v}"')
    if nonempty and not value:
        _fail(where, field, 'must not be empty')
    if len(set(value)) != len(value):
        _fail(where, field, 'lists a value twice')
    return value


def _words(text):
    return [w.strip('()[],;:?') for w in text.split()]


def _check_title(where, title, verb_first, max_words):
    if not title:
        _fail(where, 'title', 'empty')
    if len(title) > TITLE_MAX:
        _fail(where, 'title', f'{len(title)} characters, at most {TITLE_MAX}')
    if title.endswith('.'):
        _fail(where, 'title', 'ends with a period')
    words = _words(title)
    if max_words and len(words) > max_words:
        _fail(where, 'title', f'{len(words)} words, at most {max_words}')
    if verb_first and words[0] not in TITLE_FIRST_WORDS:
        _fail(where, 'title', f'must start with a verb, not "{words[0]}"')
    if not title[0].isupper():
        _fail(where, 'title', 'must start with a capital')
    for w in words[1:]:
        if w and w[0].isupper() and w not in TITLE_CAPS:
            _fail(where, 'title', f'sentence case: "{w}" is capitalized')
    for w in words:
        if w.lower() in BANNED_TITLE_WORDS:
            _fail(where, 'title', f'"{w}" is not used in titles')


def _check_sentence(where, field, text, limit):
    if not text:
        _fail(where, field, 'empty')
    if len(text) > limit:
        _fail(where, field, f'{len(text)} characters, at most {limit}')
    if not text.endswith('.'):
        _fail(where, field, 'must end with a period')


def _check_does(where, text, limit, third_person):
    _check_sentence(where, 'does', text, limit)
    first = text.split()[0]
    if third_person and not first.endswith('s'):
        _fail(where, 'does', f'must start with a verb like "Opens", not '
                             f'"{first}" (it completes "Does:")')


def _check_does_not(where, text):
    _check_sentence(where, 'does_not', text, DOES_NOT_MAX)
    first = text.split()[0].strip(',.')
    if first.endswith('s') or first in DOES_NOT_BAD_FIRST:
        _fail(where, 'does_not', f'must start with a base verb like '
                                 f'"Change", not "{first}" (it completes '
                                 f'"Does not:")')


def _check_synonyms(where, obj):
    groups = _need(obj, where, 'synonyms', list)
    for i, group in enumerate(groups):
        gw = f'{where} synonyms[{i}]'
        terms = _str_list(group, gw, 'terms', nonempty=True)
        for t in terms:
            if not normalize_words(t):
                _fail(gw, 'terms', f'"{t}" is empty once normalized')
        reason = _need(group, gw, 'reason', str)
        _check_sentence(gw, 'reason', reason, REASON_MAX)
        _need(group, gw, 'weak', bool, optional=True)


def _check_not_ready(where, item):
    features = _str_list(item, where, 'features', allowed=FEATURES)
    nr = _need(item, where, 'not_ready', dict, optional=True)
    if features and nr is None:
        _fail(where, 'not_ready', 'required when features is not empty')
    if nr is not None:
        _need(nr, where + ' not_ready', 'title', str)
        lines = _str_list(nr, where + ' not_ready', 'lines', nonempty=True)
        if not lines:
            _fail(where, 'not_ready', 'needs at least one line')


def _unbuilt(item):
    """True when the item waits for a feature that is not shipped yet."""
    return any(not FEATURES.get(f, False) for f in item.get('features', ()))


def _check_target(where, item, step_boxes, card_ids):
    target = _need(item, where, 'target', dict)
    tw = where + ' target'
    kind = _need(target, tw, 'kind', str)
    if kind not in TARGET_KINDS:
        _fail(tw, 'kind', f'unknown kind "{kind}"')
    if kind == 'dm_tab':
        tab = _need(target, tw, 'tab', str)
        if tab not in TAB_SLUGS:
            _fail(tw, 'tab', f'"{tab}" is not a SCPI Control tab')
        _need(target, tw, 'practice', bool, optional=True)
        before = _need(target, tw, 'before', str, optional=True)
        if before is not None and before not in step_boxes:
            _fail(tw, 'before', f'no step box "{before}"')
    elif kind == 'script':
        script = _need(target, tw, 'script', str)
        if os.path.basename(script) != script or not script.endswith('.py'):
            _fail(tw, 'script', 'must be a .py file in the repo root')
        if not _unbuilt(item) and not os.path.isfile(
                os.path.join(HERE, script)):
            _fail(tw, 'script', f'{script} is not in the repo')
        _str_list(target, tw, 'args')
        _need(target, tw, 'ask_run', bool)
        if _need(target, tw, 'one_per', str) not in ('tool', 'run'):
            _fail(tw, 'one_per', 'must be "tool" or "run"')
        _need(target, tw, 'then_plot', bool, optional=True)
    elif kind == 'board':
        _str_list(target, tw, 'args')
    elif kind == 'web':
        if not _need(target, tw, 'path', str).startswith('/'):
            _fail(tw, 'path', 'must start with /')
    elif kind == 'runs':
        if _need(target, tw, 'filter', str) not in RUN_FILTERS:
            _fail(tw, 'filter', f'must be one of {", ".join(RUN_FILTERS)}')
    elif kind == 'card':
        ref = _need(target, tw, 'card', str)
        if ref not in card_ids:
            _fail(tw, 'card', f'no card "{ref}"')
    elif kind == 'info':
        _need(target, tw, 'title', str)
        _str_list(target, tw, 'lines', nonempty=True)
    elif kind == 'box':
        if _need(target, tw, 'box', str) not in BOXES:
            _fail(tw, 'box', f'must be one of {", ".join(BOXES)}')
    elif kind == 'manual':
        _check_manual_ref(tw, target)
    return kind


def _check_manual_ref(where, ref):
    doc = _need(ref, where, 'doc', str)
    anchor = _need(ref, where, 'anchor', str)
    if doc not in MANUAL_DOCS:
        _fail(where, 'doc', f'must be one of {", ".join(MANUAL_DOCS)}')
    if doc == 'dm' and anchor not in MANUAL_SECTION_IDS and not (
            anchor == 'atlas' or anchor.startswith('atlas-')):
        _fail(where, 'anchor', f'"{anchor}" is not a manual section')


def _check_saves_to(where, item, optional):
    st = _need(item, where, 'saves_to', dict, optional)
    if st is None:
        return
    sw = where + ' saves_to'
    if _need(st, sw, 'kind', str) not in SAVES_KINDS:
        _fail(sw, 'kind', 'unknown kind')
    short = _need(st, sw, 'short', str)
    if len(short) > SAVES_SHORT_MAX:
        _fail(sw, 'short', f'{len(short)} characters, at most '
                           f'{SAVES_SHORT_MAX}')
    _need(st, sw, 'long', str)
    _need(st, sw, 'path', str, optional=True)


def _check_leaf_hv(where, item, classes):
    hv = _need(item, where, 'hv', str)
    if hv not in classes:
        _fail(where, 'hv', f'unknown class "{hv}"')
    purpose = item.get('purpose', 'missing')
    if purpose == 'missing':
        _fail(where, 'purpose', 'missing (use null for none)')
    if purpose is None and hv not in NULL_PURPOSE_OK:
        _fail(where, 'purpose', f'a {hv} item needs a checkout purpose')
    if purpose is not None and purpose not in PURPOSES:
        _fail(where, 'purpose', f'unknown purpose "{purpose}"')
    note = _need(item, where, 'hv_note', str, optional=True)
    if hv in NEEDS_NOTE and not note:
        _fail(where, 'hv_note', f'required for a {hv} item: name the path '
                                f'and the quantity')
    if note is not None and len(note) > HV_NOTE_MAX:
        _fail(where, 'hv_note', f'{len(note)} characters, at most '
                                f'{HV_NOTE_MAX}')
    _need(item, where, 'hv_from_registry', str, optional=True)
    return hv


def _computed_class(options):
    classes = [o['hv'] for o in options if o['hv'] != 'info']
    if 'hv' in classes and any(c != 'hv' for c in classes):
        return 'mixed'
    for c in HV_ORDER:
        if c in classes:
            return c
    return 'none'


def _check_option(where, opt, step_boxes, card_ids):
    _check_title(where, _need(opt, where, 'title', str), False, 0)
    _check_does(where, _need(opt, where, 'does', str), DOES_OPTION_MAX, False)
    hv = _check_leaf_hv(where, opt, OPTION_HV_CLASSES)
    _check_not_ready(where, opt)
    _str_list(opt, where, 'platforms', allowed=PLATFORMS, nonempty=True)
    _str_list(opt, where, 'needs', allowed=NEEDS)
    kind = _check_target(where, opt, step_boxes, card_ids)
    if (hv == 'info') != (kind == 'info'):
        _fail(where, 'target', 'an info option has an info target, and '
                               'only an info option does')
    if kind == 'chooser':
        _fail(where, 'target', 'an option cannot be a chooser')
    if hv != 'info':
        _need(opt, where, 'opens', str)
    manual = _need(opt, where, 'manual', dict, optional=True)
    if manual is not None:
        _check_manual_ref(where + ' manual', manual)
    _check_saves_to(where, opt, optional=True)
    warning = _need(opt, where, 'warning', str, optional=True)
    if warning is not None and len(warning) > WARNING_MAX:
        _fail(where, 'warning', f'at most {WARNING_MAX} characters')
    _str_list(opt, where, 'preselect', optional=True)


def _check_card(card, step_boxes, card_ids):
    cid = card.get('id', '?') if isinstance(card, dict) else '?'
    where = f'card {cid}'
    _check_title(where, _need(card, where, 'title', str), True,
                 TITLE_WORDS_MAX)
    _check_does(where, _need(card, where, 'does', str), DOES_MAX, True)
    _check_does_not(where, _need(card, where, 'does_not', str))
    warning = _need(card, where, 'warning', str, optional=True)
    if warning is not None:
        _check_sentence(where, 'warning', warning, WARNING_MAX)
    _need(card, where, 'opens', str)
    secs = _str_list(card, where, 'sections', allowed=SECTION_IDS,
                     nonempty=True)
    if len(secs) > 2:
        _fail(where, 'sections', 'one or two sections')
    _need(card, where, 'rank', int)
    _need(card, where, 'where', str, optional=True)
    platforms = _str_list(card, where, 'platforms', allowed=PLATFORMS,
                          nonempty=True)
    needs = _str_list(card, where, 'needs', allowed=NEEDS)
    _check_not_ready(where, card)
    kind = _check_target(where, card, step_boxes, card_ids)
    if kind in ('info', 'box', 'manual'):
        _fail(where, 'target', f'a card cannot have a {kind} target')
    if kind == 'chooser':
        hv = _need(card, where, 'hv', str)
        if hv not in HV_CLASSES:
            _fail(where, 'hv', f'unknown class "{hv}"')
        opts = _need(card['target'], where + ' target', 'options', list)
        if not opts:
            _fail(where, 'target', 'a chooser needs options')
        for opt in opts:
            oid = opt.get('id', '?') if isinstance(opt, dict) else '?'
            _check_option(f'{where} option {oid}', opt, step_boxes, card_ids)
        real = [o for o in opts if o['hv'] != 'info']
        if not real:
            _fail(where, 'target', 'every option is info only')
        want_hv = _computed_class(real)
        if hv != want_hv:
            _fail(where, 'hv', f'is "{hv}", its options make it "{want_hv}"')
        want_pf = sorted({p for o in real for p in o['platforms']},
                         key=PLATFORMS.index)
        if sorted(platforms, key=PLATFORMS.index) != want_pf:
            _fail(where, 'platforms', f'must be the union of its options\', '
                                      f'{want_pf}')
        want_needs = set(real[0]['needs'])
        for o in real[1:]:
            want_needs &= set(o['needs'])
        if set(needs) != want_needs:
            _fail(where, 'needs', f'must be what every option needs, '
                                  f'{sorted(want_needs)}')
        if card.get('purpose', 'missing') is not None:
            _fail(where, 'purpose', 'a chooser card has purpose null; its '
                                    'options carry the purposes')
        note = _need(card, where, 'hv_note', str, optional=True)
        if hv in NEEDS_NOTE and not note:
            _fail(where, 'hv_note', f'required for a {hv} card')
        if note is not None and len(note) > HV_NOTE_MAX:
            _fail(where, 'hv_note', f'at most {HV_NOTE_MAX} characters')
    else:
        _check_leaf_hv(where, card, HV_CLASSES)
    _check_saves_to(where, card, optional=False)
    _check_manual_ref(where + ' manual', _need(card, where, 'manual', dict))
    _check_synonyms(where, card)


def _check_extra(extra, card_ids, step_boxes):
    eid = extra.get('id', '?') if isinstance(extra, dict) else '?'
    where = f'extra {eid}'
    pinned = _need(extra, where, 'pin', bool, optional=True)
    _check_title(where, _need(extra, where, 'title', str), not pinned,
                 TITLE_WORDS_MAX)
    _check_does(where, _need(extra, where, 'does', str), DOES_EXTRA_MAX, True)
    _need(extra, where, 'rank', int)
    _check_not_ready(where, extra)
    kind = _check_target(where, extra, step_boxes, card_ids)
    if kind not in ('box', 'manual'):
        _fail(where, 'target', 'an extra opens a box or the manual')
    _check_synonyms(where, extra)


def _walk_strings(obj, path=''):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_strings(v, f'{path}.{k}' if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_strings(v, f'{path}[{i}]')


def validate(data):
    """Raise CatalogError at the first broken rule (D1 2.1)."""
    if not isinstance(data, dict):
        _fail('catalog', 'top level', 'must be an object')
    if data.get('schema') != SCHEMA:
        _fail('catalog', 'schema', f'must be {SCHEMA}')
    for path, text in _walk_strings(data):
        if not text.isascii():
            _fail('catalog', path, 'must be ASCII')
        for tok in TOKEN_RE.findall(text):
            if tok not in TOKENS:
                _fail('catalog', path, f'unknown template token {{{tok}}}')
    header = _need(data, 'catalog', 'header_line', str)
    if len(header) > HEADER_LINE_MAX:
        _fail('catalog', 'header_line', f'at most {HEADER_LINE_MAX} '
                                        f'characters')
    sections = _need(data, 'catalog', 'sections', list)
    ids = [s.get('id') if isinstance(s, dict) else None for s in sections]
    if tuple(ids) != SECTION_IDS:
        _fail('catalog', 'sections', f'must be {", ".join(SECTION_IDS)}, '
                                     f'in that order')
    for s in sections:
        _need(s, f'section {s["id"]}', 'title', str)
    step_boxes = _need(data, 'catalog', 'step_boxes', dict)
    for key, box in step_boxes.items():
        bw = f'step box {key}'
        _need(box, bw, 'title', str)
        _str_list(box, bw, 'lines', nonempty=True)
        _need(box, bw, 'go', str)
        _need(box, bw, 'back', str)
    cards = _need(data, 'catalog', 'cards', list)
    extras = _need(data, 'catalog', 'extras', list)
    seen = set()
    for item in cards + extras + [o for c in cards if isinstance(c, dict)
                                  for o in options_of(c)]:
        iid = item.get('id') if isinstance(item, dict) else None
        if not isinstance(iid, str) or not ID_RE.match(iid):
            _fail('catalog', 'id', f'bad id {iid!r}')
        if iid in seen:
            _fail('catalog', 'id', f'"{iid}" is used twice')
        seen.add(iid)
    card_ids = {c['id'] for c in cards}
    for card in cards:
        _check_card(card, step_boxes, card_ids)
    for extra in extras:
        _check_extra(extra, card_ids, step_boxes)
    for sec in SECTION_IDS:
        if not any(sec in c['sections'] for c in cards):
            _fail('catalog', 'sections', f'no card under {sec}')
    fast = _need(data, 'catalog', 'fast_paths', list)
    if len(fast) != 2:
        _fail('catalog', 'fast_paths', 'exactly two')
    keys = set()
    by_card = {c['id']: c for c in cards}
    for fp in fast:
        fw = f'fast path {fp.get("id", "?") if isinstance(fp, dict) else "?"}'
        _need(fp, fw, 'id', str)
        _check_title(fw, _need(fp, fw, 'title', str), True, 0)
        key = _need(fp, fw, 'key', str)
        if len(key) != 1 or not key.islower() or key in keys:
            _fail(fw, 'key', 'one lower-case letter, not used twice')
        keys.add(key)
        if key not in fp['title'].lower():
            _fail(fw, 'key', 'the letter must appear in the title')
        card = by_card.get(_need(fp, fw, 'card', str))
        if card is None:
            _fail(fw, 'card', f'no card "{fp["card"]}"')
        _need(fp, fw, 'line', str)
        _need(fp, fw, 'line_no_root', str, optional=True)
        opt_ids = {o['id'] for o in options_of(card)}
        for field in ('option', 'fallback_option'):
            oid = _need(fp, fw, field, str, optional=True)
            if oid is not None and oid not in opt_ids:
                _fail(fw, field, f'"{oid}" is not an option of {card["id"]}')


def fill(text, values=None):
    """Replace {contact} and friends with lab values or their defaults."""
    vals = dict(TOKEN_DEFAULTS)
    vals.update({k: v for k, v in (values or {}).items() if v})
    return TOKEN_RE.sub(lambda m: vals.get(m.group(1), m.group(0)), text)


# =========================================================================
# Item state (D1 4.3, the platform and feature rules only)
# =========================================================================

OPEN = 'open'
NOT_ON_THIS_PC = 'not_on_this_pc'
NOT_READY = 'not_ready'
# The rest of D1 4.3 (not_set_up, needs_lab_hv_rules, bench_not_ready,
# in_use, open_test_config) arrives with the lab settings, the registry and
# the bench record.
STATE_ORDER = (NOT_ON_THIS_PC, NOT_READY, OPEN)


def item_state(item, ctx):
    """open, not_on_this_pc or not_ready for a card, option or extra.

    ctx: {'platform': 'bench' or 'desk', 'features': mapping (optional;
    only for tests, which pass a copy of FEATURES with flags flipped)}.
    A chooser opens when any of its options opens (D1 2.1). A card target
    takes the state of the card it names.
    """
    platform = ctx.get('platform')
    features = ctx.get('features', FEATURES)
    if 'platforms' in item and platform not in item['platforms']:
        return NOT_ON_THIS_PC
    if any(not features.get(f, False) for f in item.get('features', ())):
        return NOT_READY
    opts = [o for o in options_of(item) if o.get('hv') != 'info']
    if opts:
        states = [item_state(o, ctx) for o in opts]
        if OPEN in states:
            return OPEN
        return min(states, key=STATE_ORDER.index)
    return OPEN


# =========================================================================
# Search (D1 3)
# =========================================================================

STOPWORDS = frozenset(
    'a an the i im want to my me do how of on with for and please can some '
    'need would like just is it this that what where get'.split())
WEAK_WORDS = frozenset('test run measure drive check use make look try'.split())
WEAK_CAP = 40
S_PHRASE, S_TERM, S_TITLE, S_PREFIX, S_FUZZY, S_DESC = 100, 90, 60, 40, 25, 15

OR_LINE = 'No task matches every word. These match some of them.'
LABEL_MESSAGE = ('That looks like a web address or a label. Scan the label '
                 'again, or type the sample ID.')
SCAN_ID_MESSAGE = ('Sample {sid}. The run list is not built yet: use Plot or '
                   'review a finished run.')
EMPTY_SUGGESTIONS = ('plot', 'practice', 'label', 'capacitance')
EMPTY_LINES = ('Try one plain word, like plot, practice, label or '
               'capacitance.',
               'Something wrong at the bench? Switch the Trek\'s HV off at '
               'its front panel first.',
               'Press Esc to see every task, or F1 for the manual.')

# The micro sign and Greek mu both read as u (uF, uA).
MICRO_SIGN, GREEK_MU = chr(0xB5), chr(0x3BC)
_DIGIT_LETTER = re.compile(r'(?<=[0-9])(?=[a-z])')


def normalize_words(text):
    """D1 3.1 steps 2 to 6: the words of a text, before stopwords."""
    text = text.replace(MICRO_SIGN, 'u').replace(GREEK_MU, 'u')
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = text.replace(GREEK_MU, 'u').lower()
    text = ''.join(c if c.isalnum() and c.isascii() else ' ' for c in text)
    text = _DIGIT_LETTER.sub(' ', text)
    return text.split()


def query_tokens(text):
    """The words of a query, without stopwords (D1 3.1 step 7)."""
    return [w for w in normalize_words(text) if w not in STOPWORDS]


def _term_words(term):
    return tuple(w for w in normalize_words(term) if w not in STOPWORDS)


def _one_edit(a, b):
    """True when a and b are one Damerau-Levenshtein edit apart."""
    if a == b:
        return False
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diff = [i for i in range(la) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (len(diff) == 2 and diff[1] == diff[0] + 1
                and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    if la > lb:
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


class _Group:
    def __init__(self, index, group):
        self.index = index
        self.reason = group['reason']
        self.weak = bool(group.get('weak'))
        terms = [t for t in (_term_words(t) for t in group['terms']) if t]
        self.singles = {t[0] for t in terms if len(t) == 1}
        self.phrases = sorted((t for t in terms if len(t) > 1),
                              key=len, reverse=True)
        self.words = {w for t in terms for w in t}


class _Candidate:
    """One searchable row: a card with its options, or an extra."""

    def __init__(self, item, kind, options=()):
        self.item = item
        self.kind = kind
        self.id = item['id']
        self.rank = item['rank']
        self.pinned = bool(item.get('pin'))
        self.groups = [_Group(i, g) for i, g in
                       enumerate(item.get('synonyms', ()))]
        # (words, option or None) for titles and for descriptions
        self.titles = [(set(_term_words(item['title'])), None)]
        desc = item.get('does', '') + ' ' + item.get('does_not', '')
        self.descs = [(set(_term_words(desc)), None)]
        for opt in options:
            if opt.get('hv') == 'info':
                continue
            self.titles.append((set(_term_words(opt['title'])), opt))
            self.descs.append((set(_term_words(opt.get('does', ''))), opt))


def _candidates(catalog):
    cands = [_Candidate(c, 'card', options_of(c)) for c in catalog.cards]
    cands += [_Candidate(e, 'extra') for e in catalog.extras]
    return cands


def _score_token(cand, tok):
    """(score, source) for one token, without the description rule."""
    best = (0, None)
    weak_tok = tok in WEAK_WORDS

    def offer(score, source):
        nonlocal best
        if weak_tok:
            score = min(score, WEAK_CAP)
        if score > best[0]:
            best = (score, source)

    for g in cand.groups:
        cap = WEAK_CAP if g.weak else S_PHRASE
        if tok in g.singles:
            offer(min(S_TERM, cap), ('group', g))
    for words, opt in cand.titles:
        if tok in words:
            offer(S_TITLE, ('option', opt) if opt else ('title', tok))
    if len(tok) >= 3:
        for g in cand.groups:
            cap = WEAK_CAP if g.weak else S_PHRASE
            if any(w.startswith(tok) for w in g.words):
                offer(min(S_PREFIX, cap), ('group', g))
        for words, opt in cand.titles:
            if any(w.startswith(tok) for w in words):
                offer(S_PREFIX, ('option', opt) if opt else ('title', tok))
    # No fuzzy match for the pinned row: "burst" is one edit from "burnt",
    # and a typo must never put "Something is wrong" first.
    if len(tok) >= 5 and not cand.pinned:
        for g in cand.groups:
            cap = WEAK_CAP if g.weak else S_PHRASE
            if any(_one_edit(tok, w) for w in g.words):
                offer(min(S_FUZZY, cap), ('group', g))
        for words, opt in cand.titles:
            if any(_one_edit(tok, w) for w in words):
                offer(S_FUZZY, ('option', opt) if opt else ('title', tok))
    return best


def _score(cand, tokens):
    """Per-token (score, source) for a candidate; phrases consume tokens."""
    result = [(0, None)] * len(tokens)
    used = [False] * len(tokens)
    phrases = [(p, g) for g in cand.groups for p in g.phrases]
    phrases.sort(key=lambda pg: len(pg[0]), reverse=True)
    for phrase, g in phrases:
        n = len(phrase)
        for i in range(len(tokens) - n + 1):
            if tuple(tokens[i:i + n]) == phrase and not any(used[i:i + n]):
                score = WEAK_CAP if g.weak else S_PHRASE
                result[i] = (score, ('group', g))
                for j in range(i + 1, i + n):
                    result[j] = (0, ('phrase', g))
                for j in range(i, i + n):
                    used[j] = True
    for i, tok in enumerate(tokens):
        if not used[i]:
            result[i] = _score_token(cand, tok)
    return result


class SearchRow:
    """One result row: a card or an extra, with its reason line."""

    def __init__(self, item_id, kind, score, matched, reason, pinned):
        self.item_id = item_id
        self.kind = kind
        self.score = score
        self.matched = matched
        self.reason = reason
        self.pinned = pinned

    def __repr__(self):
        return (f'SearchRow({self.item_id!r}, score={self.score}, '
                f'reason={self.reason!r})')


class SearchResult:
    """What the home screen shows for a query.

    mode: 'all' (show the sections), 'and', 'or', 'empty', 'scan_id',
    'scan_problem' or 'scan_label'. In the scan modes the entry is cleared
    and `message` is the only text shown; it never holds the typed text.
    """

    def __init__(self, mode, rows=(), message='', clear_entry=False,
                 sample_id=''):
        self.mode = mode
        self.rows = list(rows)
        self.message = message
        self.clear_entry = clear_entry
        self.sample_id = sample_id

    @property
    def ids(self):
        return [r.item_id for r in self.rows]

    def __repr__(self):
        return f'SearchResult({self.mode!r}, {self.ids})'


def _reason(per_token, tokens):
    """D1 3.3: the best synonym group's reason, else title, else words."""
    best_group = None
    for score, src in per_token:
        if src and src[0] == 'group' and score > 0:
            if best_group is None or score > best_group[0]:
                best_group = (score, src[1])
    if best_group:
        return best_group[1].reason
    ranked = sorted(((s, i) for i, (s, src) in enumerate(per_token)
                     if s > 0 and src), key=lambda si: -si[0])
    for score, i in ranked:
        kind, what = per_token[i][1]
        if kind == 'option':
            return f'One of its choices: {what["title"]}.'
        if kind == 'title':
            return f'The title matches "{tokens[i]}".'
        if kind == 'desc' and what is not None:
            return f'One of its choices: {what["title"]}.'
        if kind == 'desc':
            return f'Its description matches "{tokens[i]}".'
    return ''


# STUB(lab_ids, #510): the bench's sample ID parser, D5 1.2 in miniature.
# lab_ids.parse_sample_id replaces it; the problem names and the messages
# below are D5's, so callers do not change.
_DAMM = ((0, 3, 1, 7, 5, 9, 8, 6, 4, 2), (7, 0, 9, 2, 1, 5, 4, 8, 6, 3),
         (4, 2, 0, 6, 8, 7, 1, 3, 5, 9), (1, 7, 5, 0, 9, 8, 3, 4, 2, 6),
         (6, 1, 2, 3, 0, 4, 5, 9, 7, 8), (3, 6, 7, 4, 2, 0, 9, 5, 8, 1),
         (5, 8, 6, 9, 7, 2, 0, 1, 3, 4), (8, 9, 4, 5, 3, 6, 2, 0, 1, 7),
         (9, 4, 3, 8, 6, 1, 7, 2, 0, 5), (2, 5, 8, 1, 4, 3, 6, 7, 9, 0))
SAMPLE_ID_MESSAGES = {
    'format': ('That is not a sample ID. A sample ID looks like '
               '20261022-007-5: the date, the day\'s number, and a last '
               'digit that catches typos.'),
    'short': ('Short forms like 007 or 1022-007 are not used on the bench, '
              'because they can match more than one day. Scan the label, '
              'or type the full ID.'),
    'nocheck': ('The ID is missing its last digit. Scan the label, or copy '
                'all 12 digits from it.'),
    'nohyphen': ('Type the ID with its hyphens, as printed on the label: '
                 '20261022-007-5.'),
    'separator': 'Use hyphens between the parts: 20261022-007-5.',
    'date': 'The first 8 digits must be a real date (YYYYMMDD).',
    'counter': 'The middle part runs from 001 to 999. 000 is never issued.',
    'check': ('The last digit does not match the rest. Two digits are '
              'probably mistyped or swapped. Scan the label again or retype '
              'it.'),
}


def _stub_parse_sample_id(value):
    """STUB(lab_ids): (sample_id, problem) per D5 1.2."""
    import datetime
    if not isinstance(value, str):
        return '', 'format'
    text = value.strip()
    if not text:
        return '', 'blank'
    if '/' in text:
        text = text.rsplit('/', 1)[1]
        if not text:
            return '', 'format'
    if any(c in text for c in '\\?#%:@') or not text.isascii():
        return '', 'format'
    if re.fullmatch(r'[0-9]{1,3}|[0-9]{4}-[0-9]{1,3}', text):
        return '', 'short'
    if re.fullmatch(r'[0-9]{8}-[0-9]{3}', text):
        return '', 'nocheck'
    if re.fullmatch(r'[0-9]{12}', text):
        return '', 'nohyphen'
    m = re.fullmatch(r'([0-9]{8})-([0-9]{3})-([0-9])', text)
    if not m:
        if re.fullmatch(r'[0-9]{8}[^0-9][0-9]{3}[^0-9][0-9]', text):
            return '', 'separator'
        return '', 'format'
    day, counter, check = m.groups()
    try:
        datetime.date(int(day[:4]), int(day[4:6]), int(day[6:]))
    except ValueError:
        return '', 'date'
    if counter == '000':
        return '', 'counter'
    interim = 0
    for ch in day + counter + check:
        interim = _DAMM[interim][int(ch)]
    if interim != 0:
        return '', 'check'
    return f'{day}-{counter}-{check}', ''


def _stub_sample_id_message(problem):
    """STUB(lab_ids): the sentence a refused ID shows; never the input."""
    return SAMPLE_ID_MESSAGES.get(problem, SAMPLE_ID_MESSAGES['format'])


# Problems that only an ID-shaped text can have. 'short' is left out on
# purpose: "894" (the LCR meter) and "10" are searches, not short IDs, and a
# scanner never sends a short form. 'format' means "not an ID at all".
SCAN_PROBLEMS = ('nocheck', 'nohyphen', 'separator', 'date', 'counter',
                 'check')


def scan_precheck(raw, parse_sample_id=None, sample_id_message=None):
    """D1 3.1 step 1. A SearchResult when the text is a scan, else None.

    Runs on the raw text before anything else, so a label's web address
    is never tokenized, shown or logged.
    """
    parse = parse_sample_id or _stub_parse_sample_id
    message = sample_id_message or _stub_sample_id_message
    sid, problem = parse(raw)
    if sid and not problem:
        return SearchResult('scan_id', message=SCAN_ID_MESSAGE.format(sid=sid),
                            clear_entry=True, sample_id=sid)
    if problem in SCAN_PROBLEMS:
        return SearchResult('scan_problem', message=message(problem),
                            clear_entry=True)
    if '/' in raw or ':' in raw:
        return SearchResult('scan_label', message=LABEL_MESSAGE,
                            clear_entry=True)
    return None


def search(catalog, raw, parse_sample_id=None, sample_id_message=None):
    """Rank the catalog for a query (D1 3). Returns a SearchResult."""
    scan = scan_precheck(raw, parse_sample_id, sample_id_message)
    if scan is not None:
        return scan
    tokens = query_tokens(raw)
    if not tokens:
        return SearchResult('all')
    optional = [t.isdigit() for t in tokens]
    cands = _candidates(catalog)
    scores = {c.id: _score(c, tokens) for c in cands}
    # The description rule: 15 for a token no candidate scored 40 on.
    for i, tok in enumerate(tokens):
        if tok in WEAK_WORDS:
            continue
        if max(scores[c.id][i][0] for c in cands) >= S_PREFIX:
            continue
        for c in cands:
            if scores[c.id][i][0] == 0 and (scores[c.id][i][1] or (0,))[0] \
                    != 'phrase':
                for words, opt in c.descs:
                    if tok in words:
                        scores[c.id][i] = (S_DESC, ('desc', opt))
                        break

    def summary(c):
        per = scores[c.id]
        hit = [s > 0 or bool(src and src[0] == 'phrase') for s, src in per]
        need = [h for h, opt in zip(hit, optional) if not opt]
        total = sum(s for s, _ in per)
        pinned = c.pinned and any(src and src[0] == 'group' and s > 0
                                  for s, src in per)
        return hit, need, total, pinned

    rows_and, rows_or, pinned_row = [], [], None
    for c in cands:
        hit, need, total, pinned = summary(c)
        if not any(hit):
            continue
        row = SearchRow(c.id, c.kind, total, sum(need),
                        _reason(scores[c.id], tokens), pinned)
        if pinned:
            pinned_row = row
            continue
        if all(need):
            rows_and.append((c, row))
        if any(need) or not need:
            rows_or.append((c, row))

    def order(pairs, count_first):
        def key(pair):
            c, row = pair
            return ((-row.matched,) if count_first else ()) + (
                c.kind != 'card', -row.score, c.rank)
        return [row for _, row in sorted(pairs, key=key)]

    head = [pinned_row] if pinned_row else []
    if rows_and:
        return SearchResult('and', head + order(rows_and, False))
    if rows_or:
        return SearchResult('or', head + order(rows_or, True),
                            message=OR_LINE)
    if head:
        return SearchResult('and', head)
    return SearchResult('empty', message='\n'.join(EMPTY_LINES))
