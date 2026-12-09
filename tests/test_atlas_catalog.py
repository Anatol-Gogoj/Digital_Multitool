#!/usr/bin/env python3
"""The ATLAS task catalog, its search and its item states (#514).

What these pin down:

  * atlas_tasks.json loads, has the 13 cards, and every rule of the schema
    is checked: a broken copy per rule raises CatalogError naming the
    item and the field (T-CAT);
  * titles are verb-first sentence case, "Does:" rows start with a verb
    ending in s and "Does not:" rows with a base verb, so each row reads
    as true English with its prefix (T-CASE);
  * the card wording a reviewer signed off (the card table) cannot change
    without this test changing;
  * the tab slugs and manual section ids match gui.py and the manual
    builder, read from their source (importing gui would pull in the
    instrument drivers);
  * search: normalization, stopwords, the weak-word cap, the description
    fallback, AND then OR, the pinned "Something is wrong" row, the empty
    result, and the scan pre-check, whose message never holds the typed
    text (T-SYN);
  * item states: bench-only cards on a desk, and no HV item opens unless
    SCPI Control's HV gate flag is on, for every combination of flags
    (T-STATE, T-GATE); the flags cannot be changed from outside (T-FEAT).

Headless: no Tk.

Run: .venv/bin/python tests/test_atlas_catalog.py
"""
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(
    _os.path.abspath(__file__))))

import ast
import copy
import importlib
import itertools
import json
import os
import tempfile

import atlas_catalog as ac

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAT = ac.load()
with open(ac.CATALOG_PATH, encoding='utf-8') as _fh:
    RAW = json.load(_fh)


def _raises(data, *fragments):
    """validate(data) raises CatalogError whose text holds every fragment."""
    try:
        ac.validate(data)
    except ac.CatalogError as exc:
        text = str(exc)
        for frag in fragments:
            assert frag in text, (frag, text)
        return text
    raise AssertionError(f'no CatalogError, wanted {fragments}')


def _card(data, cid):
    return next(c for c in data['cards'] if c['id'] == cid)


def _opt(data, cid, oid):
    return next(o for o in _card(data, cid)['target']['options']
                if o['id'] == oid)


# ---------------------------------------------------------------- catalog

def test_the_catalog_loads_with_13_cards():
    assert len(CAT.cards) == 13, len(CAT.cards)
    assert CAT.card_ids() == [
        'practice', 'sldea_run', 'siggen_trek', 'lv_device', 'take_photo',
        'webcam_stepped', 'board_measure', 'instrument_by_hand',
        'capacitance', 'logging', 'review_run', 'battery', 'samples']


def test_each_section_lists_its_cards_by_rank():
    got = {s: [c['id'] for c in CAT.section_cards(s)] for s in ac.SECTION_IDS}
    assert got == {
        'acquisition': ['take_photo', 'webcam_stepped', 'board_measure',
                        'instrument_by_hand', 'capacitance', 'logging'],
        'testing': ['practice', 'sldea_run', 'siggen_trek', 'lv_device',
                    'webcam_stepped', 'board_measure'],
        'logging_samples': ['logging', 'review_run', 'battery', 'samples'],
    }, got


# Each card's rows and chip, as a reviewer reads them. A change to any
# string here is a wording change for review (D1 2.2 plus the purposes the
# integration check added to the board, capacitance and logging cards).
CARD_TABLE = {
    'practice': ('Runs a test that sends nothing to the generator.',
                 'Switch off what was left on. Check the Trek.', None,
                 'practice'),
    'sldea_run': ('Steps the voltage up and photographs the disc.',
                  'Switch the Trek on. You do that at its panel.', None,
                  'hv'),
    'siggen_trek': ('Sends your generator wave to the Trek: 1 V is 1 kV.',
                    'Stop on a breakdown. Only the standard test does.',
                    None, 'hv'),
    'lv_device': ('Runs low-voltage work on SG CH2, with Trek HV off.',
                  'Use SG CH1. That one drives the Trek.',
                  'Never connect a device to the Trek\'s HV lead.',
                  'low_voltage'),
    'take_photo': ('Shows the live camera. Snapshot saves a photo.',
                   'Change any voltage.', None, 'none'),
    'webcam_stepped': ('Sets SG CH1 to each level and takes a photo.',
                       'Stop on a breakdown. Only the standard test does.',
                       None, 'hv'),
    'board_measure': ('Reads force, current and chain voltage.',
                      'Make HV. The Trek chain row is HV, from SG CH1.', None,
                      'mixed'),
    'instrument_by_hand': ('Opens the scope, DMM, LCR or DC supply tab.',
                           'Switch the DC supply off when the app closes.',
                           None, 'mixed'),
    'capacitance': ('Measures C on the LCR meter at a set frequency.',
                    'Unplug the film from the Trek for you.',
                    'Unplug the film from the Trek\'s HV lead first.',
                    'mixed'),
    'logging': ('Writes instrument readings to a CSV at set times.',
                'Set up the instruments. Do that on their tabs.',
                'Pick your own Log folder: the default can be wiped.',
                'measures_only'),
    'review_run': ('Finds your run, then plots it or checks its edges.',
                   'Change a run unless you press Save in Edge Review.',
                   None, 'none'),
    'battery': ('Turns a cycler export into tables and plots.',
                'Talk to the cycler. It reads the export only.', None,
                'none'),
    'samples': ('Opens the lab inventory: IDs, labels and moves.',
                'Work off the lab Wi-Fi.', None, 'none'),
}


def test_the_card_wording_is_the_reviewed_table():
    for cid, (does, does_not, warning, hv) in CARD_TABLE.items():
        card = CAT.item(cid)
        got = (card['does'], card['does_not'], card.get('warning'),
               card['hv'])
        assert got == (does, does_not, warning, hv), (cid, got)


def test_every_hv_item_has_a_note_and_waits_for_the_dm_gate():
    for card in CAT.cards:
        for item in [card] + ac.options_of(card):
            if item['hv'] in ac.NEEDS_NOTE:
                assert item.get('hv_note'), item['id']
            if item['hv'] == 'hv' and ac.options_of(item) == []:
                assert 'dm_hv_gate' in item['features'], item['id']


def test_tab_slugs_match_gui_manual_tabs():
    tree = ast.parse(open(os.path.join(REPO, 'gui.py'),
                          encoding='utf-8').read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, 'id', '') == 'MANUAL_TABS' for t in node.targets):
            slugs = tuple(e.elts[0].value for e in node.value.elts)
            break
    else:
        raise AssertionError('MANUAL_TABS not found in gui.py')
    assert slugs == ac.TAB_SLUGS, (slugs, ac.TAB_SLUGS)


def test_manual_section_ids_match_the_manual_builder():
    path = os.path.join(REPO, 'docs', 'manual-src', 'build_manual.py')
    tree = ast.parse(open(path, encoding='utf-8').read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, 'id', '') == 'NAV' for t in node.targets):
            ids = tuple(e.elts[0].value for e in node.value.elts)
            break
    else:
        raise AssertionError('NAV not found in build_manual.py')
    assert ids == ac.MANUAL_SECTION_IDS, (ids, ac.MANUAL_SECTION_IDS)


def test_chooser_cards_compute_class_platforms_and_needs():
    assert CAT.item('board_measure')['hv'] == 'mixed'
    assert CAT.item('board_measure')['needs'] == ['lab.board_tool']
    assert CAT.item('capacitance')['platforms'] == ['bench']
    assert CAT.item('practice')['platforms'] == ['bench', 'desk']
    assert CAT.item('practice')['needs'] == []
    assert ac._computed_class([{'hv': 'low_voltage'}, {'hv': 'none'}]) == \
        'low_voltage'
    assert ac._computed_class([{'hv': 'hv'}, {'hv': 'hv'}]) == 'hv'


def test_fast_paths_name_real_cards_and_options():
    run, plot = CAT.fast_paths
    assert (run['key'], run['card']) == ('r', 'sldea_run')
    assert (plot['key'], plot['card'], plot['option'],
            plot['fallback_option']) == ('p', 'review_run', 'find_run',
                                         'plot')
    assert CAT.fast_path('p') is plot and CAT.fast_path('x') is None


def test_template_tokens_fill_with_defaults_or_lab_values():
    assert ac.fill('ask {contact}.') == 'ask a trained person in the lab.'
    assert ac.fill('ask {contact}.', {'contact': 'Dana'}) == 'ask Dana.'
    assert ac.fill('ask {contact}.', {'contact': ''}) == \
        'ask a trained person in the lab.'


def test_a_bad_file_gives_one_catalog_error_not_a_traceback():
    d = tempfile.mkdtemp()
    try:
        bad = os.path.join(d, 'atlas_tasks.json')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write('{"schema": 2,')
        try:
            ac.load(bad)
        except ac.CatalogError as exc:
            assert 'not valid JSON' in str(exc), exc
        else:
            raise AssertionError('loaded broken JSON')
        try:
            ac.load(os.path.join(d, 'missing.json'))
        except ac.CatalogError as exc:
            assert 'cannot read' in str(exc), exc
        else:
            raise AssertionError('loaded a missing file')
    finally:
        for name in os.listdir(d):
            os.remove(os.path.join(d, name))
        os.rmdir(d)


# One broken copy per rule: (what to break, fragments the error names).
def _break(fn):
    data = copy.deepcopy(RAW)
    fn(data)
    return data


BROKEN = [
    (lambda d: d.update(schema=1), ('schema',)),
    (lambda d: d.update(header_line='x' * 101), ('header_line',)),
    (lambda d: d['sections'].reverse(), ('sections',)),
    (lambda d: d['fast_paths'].pop(), ('fast_paths', 'exactly two')),
    (lambda d: d['fast_paths'][0].update(card='nope'), ('fast path',
                                                        'card')),
    (lambda d: d['fast_paths'][1].update(option='edge_x'), ('option',)),
    (lambda d: d['fast_paths'][1].update(key='r'), ('key',)),
    (lambda d: _card(d, 'battery').update(id='practice'), ('used twice',)),
    (lambda d: _card(d, 'battery').update(id='Battery'), ('bad id',)),
    (lambda d: _card(d, 'battery').update(title='Battery cycler files'),
     ('card battery', 'title', 'verb')),
    (lambda d: _card(d, 'battery').update(title='Process A battery file'),
     ('sentence case',)),
    (lambda d: _card(d, 'battery').update(
        title='Process a cycler file for me now'), ('words',)),
    (lambda d: _card(d, 'battery').update(title='Process a battery file.'),
     ('period',)),
    (lambda d: _card(d, 'battery').update(title='Run the SLDEA plot'),
     ('not used in titles',)),
    (lambda d: _card(d, 'battery').update(
        title='Process a very long battery name'), ()),
    (lambda d: _card(d, 'battery').update(does='Turn a cycler export.'),
     ('does', 'Opens')),
    (lambda d: _card(d, 'battery').update(does='Turns a cycler export'),
     ('does', 'period')),
    (lambda d: _card(d, 'battery').update(does='Turns ' + 'x' * 60 + '.'),
     ('does', 'at most 52')),
    (lambda d: _card(d, 'battery').update(does_not='Talks to the cycler.'),
     ('does_not', 'base verb')),
    (lambda d: _card(d, 'battery').update(does_not='Never the cycler.'),
     ('does_not',)),
    (lambda d: _card(d, 'battery').update(sections=['nowhere']),
     ('sections', 'nowhere')),
    (lambda d: _card(d, 'battery').update(sections=[]), ('sections',)),
    (lambda d: _card(d, 'battery').update(rank='70'), ('rank',)),
    (lambda d: _card(d, 'battery').update(hv='maybe'), ('hv',)),
    (lambda d: _card(d, 'battery').update(hv='hv'), ('purpose',)),
    (lambda d: _card(d, 'sldea_run').pop('hv_note'), ('hv_note',)),
    (lambda d: _card(d, 'sldea_run').update(hv_note='x' * 161),
     ('hv_note', '160')),
    (lambda d: _card(d, 'sldea_run').update(purpose='trek_party'),
     ('unknown purpose',)),
    (lambda d: _card(d, 'sldea_run').update(features=['magic']),
     ('features', 'magic')),
    (lambda d: _card(d, 'sldea_run').pop('not_ready'), ('not_ready',)),
    (lambda d: _card(d, 'battery').update(platforms=['laptop']),
     ('platforms',)),
    (lambda d: _card(d, 'battery').update(needs=['lab.coffee']), ('needs',)),
    (lambda d: _card(d, 'battery')['target'].update(tab='nope'), ('tab',)),
    (lambda d: _card(d, 'battery')['target'].update(kind='teleport'),
     ('kind',)),
    (lambda d: _card(d, 'battery')['target'].update(before='nope'),
     ('step box',)),
    (lambda d: _opt(d, 'review_run', 'edge')['target'].update(
        script='not_here.py'), ('not in the repo',)),
    (lambda d: _opt(d, 'review_run', 'edge')['target'].update(
        one_per='lab'), ('one_per',)),
    (lambda d: _opt(d, 'samples', 'sample_new')['target'].update(
        path='samples/new'), ('path',)),
    (lambda d: _opt(d, 'review_run', 'find_run')['target'].update(
        filter='week'), ('filter',)),
    (lambda d: _opt(d, 'instrument_by_hand', 'hand_sg')['target'].update(
        card='nope'), ('card',)),
    (lambda d: _opt(d, 'capacitance', 'cap_board_step').update(hv='none'),
     ('info',)),
    (lambda d: _opt(d, 'capacitance', 'cap_lcr').update(purpose=None),
     ('cap_lcr', 'needs a checkout purpose')),
    (lambda d: _card(d, 'board_measure').update(hv='measures_only'),
     ('its options make it',)),
    (lambda d: _card(d, 'practice').update(platforms=['bench']),
     ('platforms', 'union')),
    (lambda d: _card(d, 'samples').update(needs=[]), ('needs',)),
    (lambda d: _card(d, 'review_run').update(purpose='analysis'),
     ('chooser card has purpose null',)),
    (lambda d: _card(d, 'battery')['saves_to'].update(short='x' * 41),
     ('short',)),
    (lambda d: _card(d, 'battery')['saves_to'].update(kind='cloud'),
     ('kind',)),
    (lambda d: _card(d, 'battery')['manual'].update(anchor='nowhere'),
     ('anchor',)),
    (lambda d: _card(d, 'battery')['manual'].update(doc='wiki'), ('doc',)),
    (lambda d: _card(d, 'battery')['synonyms'][0].update(reason='No dot'),
     ('reason', 'period')),
    (lambda d: _card(d, 'battery')['synonyms'][0].update(terms=[]),
     ('terms',)),
    (lambda d: _card(d, 'battery').update(warning='w' * 61 + '.'),
     ('warning',)),
    (lambda d: _card(d, 'battery').update(does_not='Talk to {who}.'),
     ('unknown template token',)),
    (lambda d: _card(d, 'battery').update(does_not='Talk to the cycl\u00e9r.'),
     ('ASCII',)),
    (lambda d: d['extras'][1].update(title='Bench is it ready'),
     ('extra bench_status', 'verb')),
    (lambda d: d['extras'][0]['target'].update(box='lunch'), ('box',)),
    (lambda d: d['step_boxes']['lcr_unplug'].pop('go'), ('go',)),
]


def test_every_rule_refuses_a_broken_copy():
    ac.validate(copy.deepcopy(RAW))          # the real one passes
    for i, (fn, fragments) in enumerate(BROKEN):
        if not fragments:
            continue
        try:
            _raises(_break(fn), *fragments)
        except AssertionError as exc:
            raise AssertionError(f'BROKEN[{i}] {fragments}: {exc}')


def test_a_script_that_waits_for_a_feature_may_be_missing():
    # practice_plot's sldea_practice.py ships with its own PR; until then the
    # option is not_ready and the file may be absent. Switch the flag on and
    # the same catalog must refuse the missing script.
    assert not os.path.exists(os.path.join(REPO, 'sldea_practice.py'))
    ac.validate(copy.deepcopy(RAW))
    saved = ac.FEATURES
    try:
        ac.FEATURES = dict(saved, practice_runs=True)
        _raises(copy.deepcopy(RAW), 'sldea_practice.py', 'not in the repo')
    finally:
        ac.FEATURES = saved


# ---------------------------------------------------------------- search

def _ids(query, **kw):
    return ac.search(CAT, query, **kw).ids


# D1 3.4, with three rows the integration check's purposes add: the
# capacitance card's "Measure C, then actuate on the Trek" option and the
# board card's "Board with the LCR" option. "drive" also finds the
# instrument card through its option "SG CH1 (drives the Trek)".
PINNED = [
    ('kV', 'and', ['sldea_run', 'siggen_trek', 'webcam_stepped',
                   'board_measure']),
    ('high voltage', 'and', ['sldea_run', 'siggen_trek', 'webcam_stepped',
                             'board_measure']),
    ('trek', 'and', ['sldea_run', 'siggen_trek', 'webcam_stepped',
                     'board_measure', 'instrument_by_hand', 'capacitance']),
    ('10kV', 'and', ['sldea_run', 'siggen_trek', 'webcam_stepped',
                     'board_measure']),
    ('sine', 'and', ['siggen_trek', 'lv_device']),
    ('burst', 'and', ['siggen_trek', 'lv_device']),
    ('actuate', 'and', ['sldea_run', 'webcam_stepped', 'capacitance']),
    ('piezo', 'and', ['lv_device']),
    ('I need to test a piezo', 'and', ['lv_device']),
    ('test', 'and', ['practice', 'sldea_run', 'lv_device', 'samples']),
    ('drive', 'and', ['siggen_trek', 'lv_device', 'board_measure',
                      'instrument_by_hand']),
    ('photo', 'and', ['take_photo', 'webcam_stepped']),
    ('plot', 'and', ['review_run', 'practice']),
    ('label', 'and', ['samples']),
    ('QR', 'and', ['samples']),
    ('capacitance', 'and', ['capacitance']),
    ('log lcr', 'and', ['logging']),
    ('lcr force', 'and', ['board_measure']),
    ('trek beeping', 'or', ['something_wrong', 'sldea_run', 'siggen_trek',
                            'webcam_stepped', 'board_measure',
                            'instrument_by_hand', 'capacitance']),
    ('alarm', 'and', ['something_wrong']),
    ('smoke', 'and', ['something_wrong']),
    ('emergency', 'and', ['something_wrong']),
    ('capacitence', 'and', ['capacitance']),
]


def test_the_pinned_queries_give_their_rows_in_order():
    bad = []
    for query, mode, want in PINNED:
        r = ac.search(CAT, query)
        if (r.mode, r.ids) != (mode, want):
            bad.append((query, r.mode, r.ids))
    assert not bad, bad


def test_reason_lines():
    r = ac.search(CAT, 'trek')
    reasons = {row.item_id: row.reason for row in r.rows}
    assert reasons['board_measure'] == \
        'The board only measures. In its Trek chain row, SG CH1 drives the Trek.'
    assert reasons['instrument_by_hand'] == \
        'One of its choices: SG CH1 (drives the Trek).'
    r = ac.search(CAT, 'drive')
    assert r.rows[2].reason == ('The board\'s Drive tab is a simulation. '
                                'The board makes no HV.'), r.rows[2].reason
    r = ac.search(CAT, 'photographs')       # a description word only
    assert r.ids == ['sldea_run'], r.ids
    assert r.rows[0].reason == 'Its description matches "photographs".'
    r = ac.search(CAT, 'drawn')             # an option's description only
    assert r.ids == ['review_run'], r.ids
    assert r.rows[0].reason == 'One of its choices: Video review.'


def test_normalization():
    nw = ac.normalize_words
    assert nw('10kV') == ['10', 'kv']
    assert nw('5V') == ['5', 'v']
    assert nw('High-Voltage') == ['high', 'voltage']
    assert nw('uF') == ['uf']
    assert nw('\u00b5F') == ['uf']            # micro sign
    assert nw('\u03bcA') == ['ua']            # Greek mu
    assert nw('ch2') == ['ch2']
    assert nw('Caf\u00e9') == ['cafe']
    assert ac.query_tokens('I want to plot my run') == ['plot', 'run']


def test_a_stopword_only_query_shows_every_card():
    assert ac.search(CAT, 'the').mode == 'all'
    assert ac.search(CAT, '   ').mode == 'all'
    assert ac.search(CAT, '').mode == 'all'


def test_weak_words_score_at_most_40():
    for row in ac.search(CAT, 'test').rows:
        assert row.score <= ac.WEAK_CAP, row
    piezo = ac.search(CAT, 'test a piezo').rows[0]
    assert piezo.score == ac.WEAK_CAP + ac.S_TERM, piezo


def test_description_words_count_only_without_a_strong_match():
    # lv_device says "Trek" in its Does not row, but "trek" has strong
    # matches elsewhere, so the description does not pull it in.
    assert 'lv_device' not in _ids('trek')
    # A weak word never matches a description: lv_device's Does not row
    # starts "Use SG CH1", yet "use" finds only titles: the instrument
    # card, and the manual ("user").
    assert _ids('use') == ['instrument_by_hand', 'manual'], _ids('use')
    # A plain word does: "change" is in two Does not rows (and one edit
    # from the battery card's "charge", which scores higher).
    r = ac.search(CAT, 'change')
    assert r.ids == ['battery', 'take_photo', 'review_run'], r.ids
    assert r.rows[1].reason == 'Its description matches "change".'


def test_and_first_then_or_ranked_by_matched_words():
    r = ac.search(CAT, 'photo trek piezo')
    assert r.mode == 'or' and r.message == ac.OR_LINE, r
    assert r.ids[0] == 'webcam_stepped', r.ids    # two words, not one
    r = ac.search(CAT, 'photo trek')
    assert (r.mode, r.ids) == ('and', ['webcam_stepped']), r


def test_a_digits_only_word_is_optional():
    assert _ids('10 kv') == _ids('10kV') == _ids('kv')
    assert _ids('894') == ['instrument_by_hand', 'capacitance']


def test_the_pinned_extra_leads_in_both_modes_and_never_by_typo():
    assert _ids('stop')[0] == 'something_wrong'
    assert _ids('trek smoke')[0] == 'something_wrong'
    # "burst" is one edit from "burnt": a typo never pins the row.
    assert 'something_wrong' not in _ids('burst')
    # Other extras rank after the cards.
    r = ac.search(CAT, 'manual')
    assert r.ids == ['manual'], r.ids


def test_the_empty_result_offers_plain_words_and_the_trek_first():
    r = ac.search(CAT, 'zzzz qqqq')
    assert r.mode == 'empty' and not r.rows
    assert ac.EMPTY_SUGGESTIONS == ('plot', 'practice', 'label',
                                    'capacitance')
    assert 'trek' not in ac.EMPTY_SUGGESTIONS
    assert 'Trek\'s HV off at its front panel' in r.message


def test_the_scan_precheck_never_shows_the_typed_text():
    host = 'labhost.example'
    url = f'https://{host}/s/20261022-007-5'
    seen = []

    def fake_parse(text):
        seen.append(text)
        if text.endswith('20261022-007-5'):
            return '20261022-007-5', ''
        if text == '20261022-007':
            return '', 'nocheck'
        return '', 'format'

    def fake_message(problem):
        return f'problem {problem}'

    for raw, mode in ((url, 'scan_id'), ('20261022-007', 'scan_problem'),
                      (f'http://{host}/x', 'scan_label'),
                      (f'{host}:8080', 'scan_label')):
        r = ac.search(CAT, raw, parse_sample_id=fake_parse,
                      sample_id_message=fake_message)
        assert r.mode == mode, (raw, r)
        assert r.clear_entry and not r.rows
        assert host not in r.message and raw not in r.message, r.message
    assert seen[0] == url                      # the raw text, first
    r = ac.search(CAT, url, parse_sample_id=fake_parse)
    assert r.sample_id == '20261022-007-5'
    assert r.message.startswith('Sample 20261022-007-5.')


def test_the_stub_sample_id_parser_follows_d5():
    p = ac._stub_parse_sample_id
    assert p('20261022-007-5') == ('20261022-007-5', '')
    assert p(' 20261022-007-5\r\n') == ('20261022-007-5', '')
    assert p('https://x.example/s/20261022-007-5') == ('20261022-007-5', '')
    assert p('20261022-007-4') == ('', 'check')
    assert p('20261022-007') == ('', 'nocheck')
    assert p('202610220075') == ('', 'nohyphen')
    assert p('20261022_007_5') == ('', 'separator')
    assert p('20261322-007-5') == ('', 'date')
    assert p('20261022-000-0')[1] in ('counter',)
    assert p('007') == ('', 'short')
    assert p('') == ('', 'blank')
    assert p('trek') == ('', 'format')
    assert p(None) == ('', 'format')
    for problem in ('nocheck', 'check', 'date'):
        assert ac._stub_sample_id_message(problem) == \
            ac.SAMPLE_ID_MESSAGES[problem]


def test_short_numbers_are_searches_not_scans():
    # "894" is the LCR meter and "10" a voltage, not short sample IDs.
    assert ac.search(CAT, '894').mode == 'and'
    assert ac.search(CAT, '10').mode in ('and', 'or', 'empty')


# ---------------------------------------------------------------- states

def _all_items():
    for card in CAT.cards:
        yield card
        yield from ac.options_of(card)
    yield from CAT.extras


def test_a_desk_shows_bench_only_cards_as_not_on_this_pc():
    desk = {'platform': 'desk'}
    off = [c['id'] for c in CAT.cards
           if ac.item_state(c, desk) == ac.NOT_ON_THIS_PC]
    assert off == [c['id'] for c in CAT.cards
                   if 'desk' not in c['platforms']], off
    assert off == ['sldea_run', 'siggen_trek', 'lv_device', 'take_photo',
                   'webcam_stepped', 'instrument_by_hand', 'capacitance',
                   'logging'], off


def test_on_the_bench_today_every_hv_card_is_not_ready():
    bench = {'platform': 'bench'}
    states = {c['id']: ac.item_state(c, bench) for c in CAT.cards}
    for cid in ('sldea_run', 'siggen_trek', 'webcam_stepped', 'lv_device'):
        assert states[cid] == ac.NOT_READY, (cid, states[cid])
    for cid in ('take_photo', 'battery', 'review_run', 'practice',
                'board_measure', 'instrument_by_hand', 'capacitance'):
        assert states[cid] == ac.OPEN, (cid, states[cid])


def test_no_hv_item_opens_without_the_dm_gate_flag():
    """T-GATE for this slice: every flag combination, both platforms."""
    names = sorted(ac.FEATURES)
    hv_items = [i for i in _all_items() if i.get('hv') == 'hv']
    assert len(hv_items) == 7, [i['id'] for i in hv_items]
    for n in range(len(names) + 1):
        for on in itertools.combinations(names, n):
            feats = {k: (k in on) for k in names}
            for platform in ac.PLATFORMS:
                ctx = {'platform': platform, 'features': feats}
                for item in hv_items:
                    state = ac.item_state(item, ctx)
                    if state == ac.OPEN:
                        assert feats['dm_hv_gate'], (item['id'], on)
                        assert platform in item['platforms']


def test_a_chooser_opens_when_one_option_opens():
    bench = {'platform': 'bench'}
    card = CAT.item('capacitance')
    assert ac.item_state(CAT.item('cap_then_hv'), bench) == ac.NOT_READY
    assert ac.item_state(CAT.item('cap_lcr'), bench) == ac.OPEN
    assert ac.item_state(card, bench) == ac.OPEN
    feats = {k: False for k in ac.FEATURES}
    lv = CAT.item('lv_device')
    assert ac.item_state(lv, {'platform': 'bench', 'features': feats}) == \
        ac.NOT_READY


def test_features_cannot_be_changed_from_outside():
    try:
        ac.FEATURES['dm_hv_gate'] = True
    except TypeError:
        pass
    else:
        raise AssertionError('FEATURES accepted an assignment')
    old = dict(os.environ)
    try:
        for name in ac.FEATURES:
            os.environ[name] = '1'
            os.environ[name.upper()] = '1'
            os.environ['ATLAS_' + name.upper()] = '1'
        fresh = importlib.reload(ac)
        assert not any(fresh.FEATURES.values()), dict(fresh.FEATURES)
    finally:
        os.environ.clear()
        os.environ.update(old)
        importlib.reload(ac)
    src = open(os.path.join(REPO, 'atlas_catalog.py'), encoding='utf-8').read()
    assert 'os.environ' not in src and 'sys.argv' not in src
    atlas_src = open(os.path.join(REPO, 'atlas.py'), encoding='utf-8').read()
    assert 'FEATURES[' not in atlas_src and 'features=' not in \
        atlas_src.split('def main', 1)[1]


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
