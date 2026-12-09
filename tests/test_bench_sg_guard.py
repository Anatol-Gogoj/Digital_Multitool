#!/usr/bin/env python3
"""Headless tests for the SG bench-script HV guard (#525, no hardware).

On the SLDEA bench SG CH1 feeds the Trek (1 V at the SG = 1 kV at the
fixture). These pin, with a fake BK4055B that records every call, that
bench/test_siggen_scope.py, bench/test_arb_scope_lan.py,
bench/test_arb_chained.py and bench/test_arb_scope.py:

- exit with a usage error when --sg is missing (no default channel);
- take the SG resource from --resource or SCPI_SG_LAN, never a constant;
- send nothing to the SG before the operator types ``yes``, and never
  switch an output ON before it;
- after a pass, a failure, an exception, Ctrl+C and SIGTERM, end with
  offset 0 V and then output OFF on the --sg channel;
- still offer --list with no hardware (test_siggen_scope.py).

And the shared helpers in bench/sg_bench_guard.py: the prompt text, the
peak-volts arithmetic and the zeroing order.

Run: .venv/bin/python tests/test_bench_sg_guard.py
"""
import builtins
import contextlib
import importlib.util
import io
import math
import os
import signal
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH = os.path.join(ROOT, 'bench')
sys.path.insert(0, ROOT)
sys.path.insert(1, BENCH)

import sg_bench_guard as guard          # noqa: E402
from instruments import BK4055B as _RealBK4055B   # noqa: E402


def _load(name):
    """A bench script, imported by path (bench/ is not a package)."""
    path = os.path.join(BENCH, name + '.py')
    spec = importlib.util.spec_from_file_location('bench_' + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # No real waiting in the fakes' world.
    mod.time = types.SimpleNamespace(sleep=lambda s: None, time=lambda: 0.0)
    return mod


siggen = _load('test_siggen_scope')
lan = _load('test_arb_scope_lan')
chained = _load('test_arb_chained')
arbscope = _load('test_arb_scope')

LAN_RES = 'TCPIP0::<sg-address>::INSTR'


# -- fakes ---------------------------------------------------------------

class Log(list):
    """Every SG write and every prompt, in order."""

    def sg_writes(self):
        return [e for e in self if e[0] == 'sg']

    def prompt_index(self):
        idx = [i for i, e in enumerate(self) if e[0] == 'prompt']
        return idx[0] if idx else None


class FakeInst:
    def __init__(self, owner):
        self.owner = owner
        self.timeout = 5000

    def read_raw(self):
        return self.owner.wvdt_reply


class FakeSG:
    """Records every call that can change the instrument; queries are free."""
    log = None              # set per test
    fail = {}               # method name -> exception to raise
    instances = []
    uploaded = {}           # arb name -> samples
    current = None          # samples of the arb last selected

    _resample = staticmethod(_RealBK4055B._resample)
    samples_to_int16 = staticmethod(_RealBK4055B.samples_to_int16)
    ARB_DEFAULT_POINTS = _RealBK4055B.ARB_DEFAULT_POINTS

    def __init__(self, resource=None):
        self.resource = resource if resource else 'USB0::FAKE::INSTR'
        self.opened_with = resource
        self.idn = 'B&K Precision,4055B,FAKE,1.0'
        self.inst = FakeInst(self)
        self.wvdt_reply = b''
        self.closed = False
        FakeSG.instances.append(self)

    def _rec(self, name, *args):
        if self.closed:
            FakeSG.log.append(('sg', name + '!closed') + args)
            raise RuntimeError(f"{name} on a closed SG session")
        exc = FakeSG.fail.get(name)
        if exc is not None:
            if callable(exc) and not isinstance(exc, BaseException):
                exc = exc(args)
            if exc is not None:
                FakeSG.log.append(('sg', name + '!') + args)
                raise exc
        FakeSG.log.append(('sg', name) + args)

    # writes
    def set_output(self, ch, on):
        self._rec('set_output', ch, bool(on))

    def set_offset(self, ch, v):
        self._rec('set_offset', ch, v)

    def set_basic_wave(self, ch, **params):
        self._rec('set_basic_wave', ch, tuple(sorted(params.items())))

    def set_load_polarity(self, ch, load=None, polarity=None):
        self._rec('set_load_polarity', ch, load, polarity)

    def upload_arb(self, ch, name, samples, **kw):
        self._rec('upload_arb', ch, name)
        clean = name
        FakeSG.uploaded[clean] = list(samples)
        self.last_payload = self.samples_to_int16(
            self._resample(samples, kw.get('points') or len(samples)))
        self.wvdt_reply = b'C1:WVDT WVNM,' + clean.encode() + b',WAVEDATA,' \
            + self.last_payload
        return clean

    def select_arb(self, ch, name):
        self._rec('select_arb', ch, name)
        FakeSG.current = FakeSG.uploaded.get(name)

    def read_raw(self):
        return self.wvdt_reply

    def set_sample_rate(self, ch, mode=None, value=None):
        self._rec('set_sample_rate', ch, mode, value)

    def write(self, cmd):
        self._rec('write', cmd)

    # queries
    def ask(self, cmd):
        if cmd == 'STL? USER':
            return 'STL CHNK8,CHNK256,CHNK1024'
        return f'{cmd[:-1]} ok'

    def close(self):
        self.closed = True


class FakeScope:
    """A scope that reads back exactly what the SG case asked for."""
    meas = None             # callable(n) -> dict, n = measurement call count
    interrupt_at = None     # raise KeyboardInterrupt on this measurement call

    def __init__(self, *a, **k):
        self.idn = 'TEKTRONIX,MSO24,FAKE'
        self.calls = 0
        self.closed = False

    def set_vertical(self, *a, **k):
        pass

    def set_horizontal(self, *a, **k):
        pass

    def set_trigger_edge(self, *a, **k):
        pass

    def set_channel_enable(self, *a, **k):
        pass

    def run(self):
        pass

    def write(self, cmd):
        pass

    def ask(self, cmd):
        return '10000'

    def get_all_measurements(self, ch):
        self.calls += 1
        if FakeScope.interrupt_at == self.calls:
            raise KeyboardInterrupt
        return FakeScope.meas(self.calls) if FakeScope.meas else {}

    def get_waveform(self, ch):
        """Four periods of the arb the SG is playing (1 kHz), so a shape
        check on it passes; a plain sine when no arb was selected."""
        src = FakeSG.current
        if src:
            v = list(src) * 4
            dt = 1e-3 / len(src)
        else:
            dt = 1e-6
            v = [math.sin(2 * math.pi * 1000.0 * i * dt) for i in range(2000)]
        n = len(v)
        return {'t': [i * dt for i in range(n)], 'v': v, 'dt': dt, 'npts': n}

    def close(self):
        self.closed = True


def _siggen_meas_follow_plan():
    """Measurements that pass every case of the siggen plan, in order."""
    seq = []
    for _l, wave, freq, amp, offset in siggen.TESTS:
        if wave == 'DC':
            seq.append({'pk2pk': 0.01, 'mean': offset})
        else:
            seq.append({'freq': freq, 'amplitude': amp, 'pk2pk': amp,
                        'mean': offset})
    return lambda n: seq[min(n, len(seq)) - 1]


@contextlib.contextmanager
def rig(mod, answer='yes', env=None, fail=None, meas=None, interrupt_at=None):
    """Swap the fakes into a bench module; yields the shared log."""
    log = Log()
    FakeSG.log = log
    FakeSG.fail = dict(fail or {})
    FakeSG.instances = []
    FakeSG.uploaded = {}
    FakeSG.current = None
    FakeScope.meas = meas
    FakeScope.interrupt_at = interrupt_at
    saved = {k: getattr(mod, k) for k in ('BK4055B', 'TekMSO24')
             if hasattr(mod, k)}
    mod.BK4055B = FakeSG
    if 'TekMSO24' in saved:
        mod.TekMSO24 = FakeScope

    def fake_input(prompt=''):
        log.append(('prompt', prompt))
        if isinstance(answer, BaseException) or (
                isinstance(answer, type) and issubclass(answer, BaseException)):
            raise answer
        return answer

    old_input = builtins.input
    old_env = os.environ.get(guard.SG_ENV)
    builtins.input = fake_input
    if env is None:
        os.environ.pop(guard.SG_ENV, None)
    else:
        os.environ[guard.SG_ENV] = env
    old_sigint = signal.getsignal(signal.SIGINT)
    old_sigterm = signal.getsignal(signal.SIGTERM)
    old_stop = guard._current(guard._STOP_SIGNALS)
    try:
        yield log
    finally:
        builtins.input = old_input
        for k, v in saved.items():
            setattr(mod, k, v)
        if old_env is None:
            os.environ.pop(guard.SG_ENV, None)
        else:
            os.environ[guard.SG_ENV] = old_env
        try:
            assert signal.getsignal(signal.SIGINT) == old_sigint, \
                "the guard left SIGINT changed"
            assert signal.getsignal(signal.SIGTERM) == old_sigterm, \
                "the guard left SIGTERM changed"
            assert guard._current(guard._STOP_SIGNALS) == old_stop, \
                "the guard left a stop handler changed"
            assert guard._pending is None, "the guard left a channel armed"
        finally:
            guard._pending = None
            guard._put_back(old_stop)


def _quiet(fn, *a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            rc = fn(*a, **k)
        except SystemExit as e:
            rc = ('exit', e.code)
    return rc, buf.getvalue()


def _assert_safe_order(log, ch):
    """No output ON before the prompt; the last two SG writes are offset
    0 V then output OFF on the --sg channel; nothing touched the other
    channel."""
    p = log.prompt_index()
    assert p is not None, "the operator was never asked"
    before = [e for e in log[:p] if e[0] == 'sg']
    assert before == [], f"SG writes before the prompt: {before}"
    writes = log.sg_writes()
    assert writes[-2:] == [('sg', 'set_offset', ch, 0.0),
                           ('sg', 'set_output', ch, False)], writes[-3:]
    other = 2 if ch == 1 else 1
    touched = [w for w in writes if len(w) > 2 and w[2] == other]
    assert touched == [], f"the other channel was written: {touched}"


def _assert_off_before_each_upload(log, ch):
    """Each arb upload comes right after an output OFF on the channel, so
    a stop that cuts a transfer short never leaves the last arb playing."""
    writes = log.sg_writes()
    ups = [i for i, w in enumerate(writes) if w[1] == 'upload_arb']
    assert len(ups) > 1, writes
    for i in ups:
        assert writes[i - 1] == ('sg', 'set_output', ch, False), writes[i - 1]


def _assert_nothing_sent(log):
    assert log.sg_writes() == [], log.sg_writes()


def _ons(log):
    return [i for i, e in enumerate(log)
            if e[:2] == ('sg', 'set_output') and e[3] is True]


# -- the shared guard -----------------------------------------------------

def test_resolve_resource_order():
    assert guard.resolve_resource('X::INSTR', {guard.SG_ENV: 'Y'}) == \
        ('X::INSTR', '--resource')
    assert guard.resolve_resource(None, {guard.SG_ENV: ' Y::INSTR '}) == \
        ('Y::INSTR', guard.SG_ENV)
    # An empty SCPI_SG_LAN means "no LAN", as in the app.
    assert guard.resolve_resource(None, {guard.SG_ENV: '  '}) == \
        (None, 'USB discovery')
    assert guard.resolve_resource('', {}) == (None, 'USB discovery')


def test_peak_volts():
    assert guard.peak_volts([(2.0, 0.0)]) == 1.0
    assert guard.peak_volts([(2.0, 0.5), (0.0, 1.0)]) == 1.5
    assert guard.peak_volts([(0.0, -1.2)]) == 1.2
    assert guard.peak_volts([]) == 0.0
    assert siggen.plan_peak() == 1.5


def test_confirm_needs_typed_yes():
    for typed, want in (('yes', True), (' YES ', True), ('Yes\n', True),
                        ('y', False), ('', False), ('yes please', False),
                        ('no', False)):
        lines = []
        got = guard.confirm(1, 'x.', peak_v=1.5, out=lines.append,
                            ask=lambda _p, t=typed: t)
        assert got is want, (typed, got)

    def eof(_p):
        raise EOFError
    assert guard.confirm(1, 'x.', out=lambda s: None, ask=eof) is False


def test_confirm_shows_channel_peak_and_trek_warning():
    lines = []
    prompts = []

    def ask(p):
        prompts.append(p)
        return 'no'
    guard.confirm(1, 'this self-test switches the output ON.', peak_v=1.5,
                  out=lines.append, ask=ask)
    text = ' '.join(lines + prompts)
    assert 'SG CH1' in text
    assert '1.50 V peak' in text
    assert 'If this channel feeds the Trek, 1 V = 1 kV' in text
    assert '1.50 kV' in text
    assert guard.MOVE_LINE in text
    assert 'Nothing was sent to SG CH1' in text


def test_safe_stop_order_and_failure():
    log = Log()
    FakeSG.log = log
    FakeSG.fail = {}
    sg = FakeSG()
    assert guard.safe_stop(sg, 2, out=lambda s: None) is True
    assert log.sg_writes() == [('sg', 'set_offset', 2, 0.0),
                               ('sg', 'set_output', 2, False)]
    # A failed offset write still leaves the OFF attempt, and is reported.
    log.clear()
    FakeSG.fail = {'set_offset': OSError('link down')}
    lines = []
    assert guard.safe_stop(sg, 1, out=lines.append) is False
    assert log.sg_writes()[-1] == ('sg', 'set_output', 1, False)
    assert any('NOT CONFIRMED ZEROED' in s for s in lines)
    FakeSG.fail = {}


def test_safe_stop_ignores_ctrl_c_then_restores():
    seen = []

    class Probe(FakeSG):
        def set_offset(self, ch, v):
            seen.append(signal.getsignal(signal.SIGINT))
            super().set_offset(ch, v)

    FakeSG.log = Log()
    FakeSG.fail = {}
    before = signal.getsignal(signal.SIGINT)
    guard.safe_stop(Probe(), 1, out=lambda s: None)
    assert seen == [signal.SIG_IGN]
    assert signal.getsignal(signal.SIGINT) == before


# -- bench/test_siggen_scope.py ------------------------------------------

def test_siggen_requires_sg():
    with rig(siggen) as log:
        rc, out = _quiet(siggen.main, ['--scope', '1'])
    assert rc == ('exit', 2), rc
    assert '--sg is required' in out
    assert FakeSG.instances == [] and log == []


def test_siggen_list_runs_without_hardware():
    class Boom:
        def __init__(self, *a, **k):
            raise AssertionError("--list opened an instrument")
    old = siggen.BK4055B, siggen.TekMSO24
    siggen.BK4055B = siggen.TekMSO24 = Boom
    try:
        rc, out = _quiet(siggen.main, ['--list'])
        assert rc == 0 and '1.50 V peak' in out, out
        rc, out = _quiet(siggen.main, ['--list', '--sg', '2'])
        assert rc == 0 and 'CH2' in out, out
    finally:
        siggen.BK4055B, siggen.TekMSO24 = old


def test_siggen_declined_sends_nothing():
    for answer in ('no', '', 'y'):
        with rig(siggen, answer=answer) as log:
            rc, out = _quiet(siggen.main, ['--sg', '1'])
        assert rc == guard.EXIT_NOT_CONFIRMED, rc
        _assert_nothing_sent(log)
        assert FakeSG.instances[0].closed


def test_siggen_ctrl_c_at_prompt_sends_nothing():
    with rig(siggen, answer=KeyboardInterrupt) as log:
        rc, out = _quiet(siggen.main, ['--sg', '1'])
    assert rc == guard.EXIT_CTRL_C, rc
    _assert_nothing_sent(log)
    assert 'Nothing was sent' in out


def test_siggen_pass_zeroes_after():
    with rig(siggen, meas=_siggen_meas_follow_plan()) as log:
        rc, out = _quiet(siggen.main, ['--sg', '1', '--scope', '1'])
    assert rc == 0, out
    assert f'{len(siggen.TESTS)}/{len(siggen.TESTS)} passed' in out
    _assert_safe_order(log, 1)
    assert _ons(log) and min(_ons(log)) > log.prompt_index()
    assert 'If this channel feeds the Trek, 1 V = 1 kV' in out
    assert '1.50 V peak' in out


def test_siggen_failure_zeroes_after():
    with rig(siggen, meas=lambda n: {}) as log:
        rc, out = _quiet(siggen.main, ['--sg', '2'])
    assert rc == 1, out
    _assert_safe_order(log, 2)


def test_siggen_exception_zeroes_after():
    with rig(siggen, fail={'set_basic_wave': ValueError('wedge')}) as log:
        try:
            _quiet(siggen.main, ['--sg', '1'])
        except ValueError:
            pass
        else:
            raise AssertionError("the error was swallowed")
    _assert_safe_order(log, 1)


def test_siggen_ctrl_c_mid_run_zeroes_after():
    with rig(siggen, meas=_siggen_meas_follow_plan(), interrupt_at=3) as log:
        rc, out = _quiet(siggen.main, ['--sg', '1'])
    assert rc == guard.EXIT_CTRL_C, rc
    _assert_safe_order(log, 1)
    assert _ons(log), "the run never got as far as an output ON"


def test_siggen_not_zeroed_is_its_own_exit():
    with rig(siggen, meas=_siggen_meas_follow_plan(),
             fail={'set_offset': OSError('gone')}) as log:
        rc, out = _quiet(siggen.main, ['--sg', '1'])
    assert rc == guard.EXIT_NOT_ZEROED, rc
    assert 'NOT CONFIRMED ZEROED' in out
    assert log.sg_writes()[-1] == ('sg', 'set_output', 1, False)


def test_siggen_resource_from_env_or_usb():
    with rig(siggen, env=LAN_RES, meas=_siggen_meas_follow_plan()):
        _quiet(siggen.main, ['--sg', '1'])
    assert FakeSG.instances[0].opened_with == LAN_RES
    with rig(siggen, meas=_siggen_meas_follow_plan()):
        _quiet(siggen.main, ['--sg', '1'])
    assert FakeSG.instances[0].opened_with is None     # USB discovery
    with rig(siggen, env=LAN_RES, meas=_siggen_meas_follow_plan()):
        _quiet(siggen.main, ['--sg', '1', '--resource', 'CLI::INSTR'])
    assert FakeSG.instances[0].opened_with == 'CLI::INSTR'


# -- bench/test_arb_scope_lan.py -----------------------------------------

def test_lan_requires_sg_and_a_resource():
    with rig(lan, env=LAN_RES) as log:
        rc, out = _quiet(lan.main, [])
    assert rc == ('exit', 2) and '--sg is required' in out, (rc, out)
    with rig(lan) as log:
        rc, out = _quiet(lan.main, ['--sg', '2'])
    assert rc == ('exit', 2) and guard.SG_ENV in out, (rc, out)
    assert FakeSG.instances == [] and log == []


def test_lan_has_no_resource_constant():
    with open(os.path.join(BENCH, 'test_arb_scope_lan.py'),
              encoding='utf-8') as f:
        src = f.read()
    assert 'SG_RES' not in src
    assert '192.168.' not in src


def test_lan_declined_sends_nothing():
    with rig(lan, env=LAN_RES, answer='nope') as log:
        rc, out = _quiet(lan.main, ['--sg', '2'])
    assert rc == guard.EXIT_NOT_CONFIRMED, rc
    _assert_nothing_sent(log)


def test_lan_pass_zeroes_after():
    with tempfile.TemporaryDirectory() as d:
        png = os.path.join(d, 'plot.png')
        with rig(lan, env=LAN_RES,
                 meas=lambda n: {'freq': 1000.0, 'pk2pk': 2.0}) as log:
            rc, out = _quiet(lan.main, ['--sg', '1', '--out', png])
        assert rc == 0, out
        assert 'OVERALL: PASS' in out
        assert os.path.exists(png)
    _assert_safe_order(log, 1)
    assert min(_ons(log)) > log.prompt_index()
    assert FakeSG.instances[0].opened_with == LAN_RES
    # The bound, not AMP/2: arb scaling on the 4055B is not bench-verified.
    assert '2.00 V peak' in out
    _assert_off_before_each_upload(log, 1)


def test_lan_ctrl_c_at_prompt_sends_nothing():
    with rig(lan, env=LAN_RES, answer=KeyboardInterrupt) as log:
        rc, out = _quiet(lan.main, ['--sg', '1'])
    assert rc == guard.EXIT_CTRL_C, rc
    _assert_nothing_sent(log)


def test_lan_exception_zeroes_after():
    with rig(lan, env=LAN_RES,
             fail={'upload_arb': RuntimeError('USB refuses')}) as log:
        try:
            _quiet(lan.main, ['--sg', '2'])
        except RuntimeError:
            pass
        else:
            raise AssertionError("the error was swallowed")
    _assert_safe_order(log, 2)


def test_lan_not_zeroed_is_its_own_exit():
    with tempfile.TemporaryDirectory() as d:
        png = os.path.join(d, 'plot.png')
        with rig(lan, env=LAN_RES, fail={'set_offset': OSError('gone')},
                 meas=lambda n: {'freq': 1000.0, 'pk2pk': 2.0}) as log:
            rc, out = _quiet(lan.main, ['--sg', '1', '--out', png])
    assert rc == guard.EXIT_NOT_ZEROED, rc
    assert 'NOT CONFIRMED ZEROED' in out
    assert log.sg_writes()[-1] == ('sg', 'set_output', 1, False)


def test_lan_ctrl_c_mid_run_zeroes_after():
    with rig(lan, env=LAN_RES, meas=lambda n: {}, interrupt_at=2) as log:
        rc, out = _quiet(lan.main, ['--sg', '2'])
    assert rc == guard.EXIT_CTRL_C, rc
    _assert_safe_order(log, 2)
    assert _ons(log)


# -- bench/test_arb_chained.py -------------------------------------------

def test_chained_requires_sg():
    with rig(chained) as log:
        rc, out = _quiet(chained.main, ['--resource', LAN_RES])
    assert rc == ('exit', 2) and '--sg is required' in out, (rc, out)
    assert FakeSG.instances == [] and log == []


def test_chained_declined_sends_nothing():
    with rig(chained, env=LAN_RES, answer='') as log:
        rc, out = _quiet(chained.main, ['--sg', '1'])
    assert rc == guard.EXIT_NOT_CONFIRMED, rc
    _assert_nothing_sent(log)


def test_chained_pass_never_switches_on_and_zeroes_after():
    with rig(chained, env=LAN_RES) as log:
        rc, out = _quiet(chained.main, ['--sg', '1'])
    assert rc == 0, out
    assert 'FULL PIPELINE VERIFIED' in out
    _assert_safe_order(log, 1)
    assert _ons(log) == []
    # OFF goes out before the first upload.
    writes = log.sg_writes()
    assert writes[0] == ('sg', 'set_output', 1, False), writes[:2]


def test_chained_usb_refusal_zeroes_after():
    with rig(chained, fail={'upload_arb': RuntimeError('USB cap')}) as log:
        rc, out = _quiet(chained.main, ['--sg', '2'])
    assert rc == 3, out                  # the script's own "refused" code
    assert 'upload_arb refused' in out
    assert FakeSG.instances[0].opened_with is None
    _assert_safe_order(log, 2)


def test_chained_ctrl_c_at_prompt_sends_nothing():
    with rig(chained, env=LAN_RES, answer=KeyboardInterrupt) as log:
        rc, out = _quiet(chained.main, ['--sg', '2'])
    assert rc == guard.EXIT_CTRL_C, rc
    _assert_nothing_sent(log)


def test_chained_not_zeroed_is_its_own_exit():
    with rig(chained, env=LAN_RES, fail={'set_offset': OSError('gone')}) as log:
        rc, out = _quiet(chained.main, ['--sg', '2'])
    assert rc == guard.EXIT_NOT_ZEROED, rc
    assert 'NOT CONFIRMED ZEROED' in out
    assert log.sg_writes()[-1] == ('sg', 'set_output', 2, False)


def test_chained_ctrl_c_zeroes_after():
    with rig(chained, env=LAN_RES,
             fail={'select_arb': KeyboardInterrupt()}) as log:
        rc, out = _quiet(chained.main, ['--sg', '1'])
    assert rc == guard.EXIT_CTRL_C, rc
    _assert_safe_order(log, 1)


# -- bench/test_arb_scope.py ---------------------------------------------

ARB_MEAS = {'amplitude': 2.0, 'pk2pk': 2.0, 'mean': 0.0, 'freq': 1000.0}


def test_arbscope_requires_sg():
    with rig(arbscope) as log:
        rc, out = _quiet(arbscope.main, ['--scope', '1'])
    assert rc == ('exit', 2) and '--sg is required' in out, (rc, out)
    assert FakeSG.instances == [] and log == []


def test_arbscope_declined_sends_nothing():
    for extra in ([], ['--readback']):
        with rig(arbscope, env=LAN_RES, answer='no') as log:
            rc, out = _quiet(arbscope.main, ['--sg', '2'] + extra)
        assert rc == guard.EXIT_NOT_CONFIRMED, (extra, rc)
        _assert_nothing_sent(log)


def test_arbscope_pass_zeroes_after():
    with rig(arbscope, env=LAN_RES, meas=lambda n: dict(ARB_MEAS)) as log:
        rc, out = _quiet(arbscope.main, ['--sg', '1', '--scope', '1'])
    assert rc == 0, out
    _assert_safe_order(log, 1)
    assert min(_ons(log)) > log.prompt_index()
    assert '2.00 V peak' in out
    _assert_off_before_each_upload(log, 1)


def test_arbscope_usb_refusal_zeroes_after():
    with rig(arbscope, fail={'upload_arb': RuntimeError('USB cap')}) as log:
        try:
            _quiet(arbscope.main, ['--sg', '2'])
        except RuntimeError:
            pass
        else:
            raise AssertionError("the error was swallowed")
    assert FakeSG.instances[0].opened_with is None
    _assert_safe_order(log, 2)
    assert _ons(log) == []


def test_arbscope_ctrl_c_mid_run_zeroes_after():
    with rig(arbscope, env=LAN_RES, meas=lambda n: dict(ARB_MEAS),
             interrupt_at=1) as log:
        rc, out = _quiet(arbscope.main, ['--sg', '2'])
    assert rc == guard.EXIT_CTRL_C, rc
    _assert_safe_order(log, 2)
    assert _ons(log)


def test_arbscope_not_zeroed_is_its_own_exit():
    for extra in ([], ['--readback']):
        with rig(arbscope, env=LAN_RES, meas=lambda n: dict(ARB_MEAS),
                 fail={'set_offset': OSError('gone')}) as log:
            rc, out = _quiet(arbscope.main, ['--sg', '1'] + extra)
        assert rc == guard.EXIT_NOT_ZEROED, (extra, rc)
        assert 'NOT CONFIRMED ZEROED' in out
        assert log.sg_writes()[-1] == ('sg', 'set_output', 1, False)


def test_arbscope_readback_never_switches_on_and_zeroes_after():
    with rig(arbscope, env=LAN_RES) as log:
        rc, out = _quiet(arbscope.main, ['--sg', '1', '--readback'])
    assert rc == 0, out
    assert 'DATA INTACT' in out
    _assert_safe_order(log, 1)
    assert _ons(log) == []
    assert log.sg_writes()[0] == ('sg', 'set_output', 1, False)


# -- real signals, the retry and a dead terminal ---------------------------

def test_real_sigint_during_zeroing_is_ignored():
    """A Ctrl+C raised for real inside each zeroing write neither escapes
    nor stops the other write."""
    class Probe(FakeSG):
        def set_offset(self, ch, v):
            signal.raise_signal(signal.SIGINT)
            super().set_offset(ch, v)

        def set_output(self, ch, on):
            signal.raise_signal(signal.SIGINT)
            super().set_output(ch, on)

    FakeSG.log = Log()
    FakeSG.fail = {}
    before = signal.getsignal(signal.SIGINT)
    assert guard.safe_stop(Probe(), 2, out=lambda s: None) is True
    assert FakeSG.log.sg_writes() == [('sg', 'set_offset', 2, 0.0),
                                      ('sg', 'set_output', 2, False)]
    assert signal.getsignal(signal.SIGINT) == before


def test_real_sigterm_while_armed_zeroes():
    """SIGTERM mid-run (a killed job; SIGHUP is trapped the same way on
    Linux) ends the run through the zeroing, not with the output on."""
    class TermScope(FakeScope):
        def get_all_measurements(self, ch):
            signal.raise_signal(signal.SIGTERM)
            return {}

    old = siggen.TekMSO24
    with rig(siggen) as log:
        siggen.TekMSO24 = TermScope
        try:
            rc, out = _quiet(siggen.main, ['--sg', '1'])
        finally:
            siggen.TekMSO24 = old
    assert rc == guard.EXIT_CTRL_C, rc
    assert _ons(log), "the run never got as far as an output ON"
    _assert_safe_order(log, 1)


def test_arm_traps_and_disarm_restores():
    before = signal.getsignal(signal.SIGTERM)
    before_int = signal.getsignal(signal.SIGINT)
    restore = guard.arm()
    try:
        assert signal.getsignal(signal.SIGTERM) is guard._raise_interrupt
        assert signal.getsignal(signal.SIGINT) is guard._raise_interrupt
    finally:
        FakeSG.log = Log()
        FakeSG.fail = {}
        guard.disarm(FakeSG(), 1, restore, out=lambda s: None)
    assert signal.getsignal(signal.SIGTERM) == before
    assert signal.getsignal(signal.SIGINT) == before_int


def test_armed_handler_raises_once_then_ignores():
    """A held Ctrl+C or a second kill: the first stop signal raises one
    KeyboardInterrupt, every later one is ignored until disarm, so none
    can escape the script's except or finally before the zeroing."""
    before = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    FakeSG.log = Log()
    FakeSG.fail = {}
    sg = FakeSG()
    restore = guard.arm(sg, 2)
    try:
        assert guard._pending is not None
        try:
            signal.raise_signal(signal.SIGINT)
        except KeyboardInterrupt:
            pass
        else:
            raise AssertionError("the first Ctrl+C did not stop the run")
        assert signal.getsignal(signal.SIGINT) == signal.SIG_IGN
        assert signal.getsignal(signal.SIGTERM) == signal.SIG_IGN
        # The second and third stop signals do nothing.
        signal.raise_signal(signal.SIGINT)
        signal.raise_signal(signal.SIGTERM)
    finally:
        zeroed = guard.disarm(sg, 2, restore, out=lambda s: None)
    assert zeroed is True
    assert FakeSG.log.sg_writes() == [('sg', 'set_offset', 2, 0.0),
                                      ('sg', 'set_output', 2, False)]
    assert guard._pending is None
    for sig, old in before.items():
        assert signal.getsignal(sig) == old, sig


def test_run_main_zeroes_when_the_stop_lands_before_disarm():
    """A real Ctrl+C that arrives in the script's finally before disarm()
    is entered (a stop pressed as a pass ends) escapes main(); run_main
    zeroes the channel. The second Ctrl+C, raised as run_main's own
    disarm starts, is ignored."""
    real = guard.disarm
    calls = []

    def late(sg, ch, restore, out=print, attempts=5):
        calls.append(ch)
        signal.raise_signal(signal.SIGINT)   # 1st raises, 2nd is ignored
        return real(sg, ch, restore, out=out, attempts=attempts)

    with rig(siggen, meas=_siggen_meas_follow_plan()) as log:
        guard.disarm = late
        try:
            rc, out = _quiet(guard.run_main, siggen.main, ['--sg', '1'])
        finally:
            guard.disarm = real
    assert rc == guard.EXIT_CTRL_C, (rc, out)
    assert len(calls) == 2, calls
    assert _ons(log), "the run never got as far as an output ON"
    _assert_safe_order(log, 1)
    assert 'Stopped' in out


def test_run_main_passes_through():
    assert guard.run_main(lambda argv: 7) == 7

    def unarmed(argv):
        raise KeyboardInterrupt
    try:
        guard.run_main(unarmed)
    except KeyboardInterrupt:
        pass
    else:
        raise AssertionError("an unarmed Ctrl+C was swallowed")


def test_disarm_retries_an_interrupted_stop():
    real = guard.safe_stop
    calls = []

    def flaky(sg, ch, out=print, **kw):
        calls.append(ch)
        if len(calls) == 1:
            raise KeyboardInterrupt      # landed before the shield
        return real(sg, ch, out=out, **kw)

    FakeSG.log = Log()
    FakeSG.fail = {}
    guard.safe_stop = flaky
    try:
        assert guard.disarm(FakeSG(), 2, None, out=lambda s: None) is True
    finally:
        guard.safe_stop = real
    assert len(calls) == 2
    assert FakeSG.log.sg_writes() == [('sg', 'set_offset', 2, 0.0),
                                      ('sg', 'set_output', 2, False)]


def test_disarm_that_never_zeroed_leaves_the_channel_pending():
    """When every attempt is cut short, disarm() reports not zeroed and
    keeps the record and the handlers, so run_main() can still zero."""
    real = guard.safe_stop

    def cut(sg, ch, out=print, **kw):
        raise KeyboardInterrupt

    before = guard._current(guard._STOP_SIGNALS)
    FakeSG.log = Log()
    FakeSG.fail = {}
    sg = FakeSG()
    restore = guard.arm(sg, 2)
    guard.safe_stop = cut
    try:
        assert guard.disarm(sg, 2, restore, out=lambda s: None) is False
        assert guard._pending is not None
        assert signal.getsignal(signal.SIGINT) is guard._raise_interrupt
    finally:
        guard.safe_stop = real
    try:
        assert _quiet(guard.run_main, lambda argv: 0)[0] == 0
        assert FakeSG.log.sg_writes() == [('sg', 'set_offset', 2, 0.0),
                                          ('sg', 'set_output', 2, False)]
        assert guard._current(guard._STOP_SIGNALS) == before
    finally:
        guard._pending = None
        guard._put_back(before)


def test_stop_while_disarm_restores_is_ignored():
    """Between the zeroing and the old handlers coming back, a stop is
    still ignored: it cannot escape disarm() and change the exit."""
    before = guard._current(guard._STOP_SIGNALS)
    FakeSG.log = Log()
    FakeSG.fail = {}
    sg = FakeSG()
    real_restore = guard.arm(sg, 1)

    def restore():
        signal.raise_signal(signal.SIGINT)
        real_restore()

    try:
        assert guard.disarm(sg, 1, restore, out=lambda s: None) is True
    finally:
        guard._pending = None
        guard._put_back(before)
    assert guard._current(guard._STOP_SIGNALS) == before


def test_dead_terminal_cannot_stop_the_zeroing():
    def dead(_text):
        raise OSError(5, 'Input/output error')   # a closed terminal

    FakeSG.log = Log()
    FakeSG.fail = {'set_offset': OSError('link down')}
    try:
        assert guard.safe_stop(FakeSG(), 1, out=dead) is False
    finally:
        FakeSG.fail = {}
    assert FakeSG.log.sg_writes()[-1] == ('sg', 'set_output', 1, False)


# -- stops that land in the exit path, for every script ----------------------

GUARDED = [
    ('siggen', siggen, ['--sg', '1'], 1, None, lambda: _siggen_meas_follow_plan()),
    ('lan', lan, ['--sg', '2'], 2, LAN_RES, lambda: (lambda n: {})),
    ('chained', chained, ['--sg', '1'], 1, LAN_RES, lambda: None),
    ('arbscope', arbscope, ['--sg', '2'], 2, LAN_RES,
     lambda: (lambda n: dict(ARB_MEAS))),
    ('arbscope --readback', arbscope, ['--sg', '1', '--readback'], 1, LAN_RES,
     lambda: None),
]


def test_every_script_runs_through_run_main():
    for name in ('test_siggen_scope', 'test_arb_scope', 'test_arb_scope_lan',
                 'test_arb_chained'):
        with open(os.path.join(BENCH, name + '.py'), encoding='utf-8') as f:
            src = f.read()
        tail = src[src.index("if __name__ == '__main__':"):]
        assert 'sys.exit(guard.run_main(main))' in tail, name


def test_stop_at_disarm_start_is_zeroed_by_run_main_for_every_script():
    """A real Ctrl+C that lands in disarm() after its entry but before
    safe_stop shields itself (the reviewer's probe: right after the
    range() call) escapes main(); run_main still zeroes the channel."""
    for label, mod, argv, ch, env, meas in GUARDED:
        fired = []

        def sneaky_range(n):
            if not fired:
                fired.append(n)
                signal.raise_signal(signal.SIGINT)
            return builtins.range(n)

        with rig(mod, env=env, meas=meas()) as log:
            guard.range = sneaky_range
            try:
                rc, out = _quiet(guard.run_main, mod.main, argv)
            finally:
                del guard.range
        assert fired, label
        assert rc == guard.EXIT_CTRL_C, (label, rc, out)
        _assert_safe_order(log, ch)
        assert 'Zeroing SG CH' in out, label


def test_stop_inside_arm_puts_everything_back():
    """A stop that lands while arm() installs its handlers re-raises with
    every handler back and nothing pending (no SG write has gone out)."""
    before = guard._current(guard._STOP_SIGNALS)
    real = guard._swap_handlers

    def interrupted(names, handler):
        saved = real(names, handler)
        if handler is guard._raise_interrupt:
            signal.raise_signal(signal.SIGINT)
        return saved

    FakeSG.log = Log()
    FakeSG.fail = {}
    guard._swap_handlers = interrupted
    try:
        try:
            guard.arm(FakeSG(), 1)
        except KeyboardInterrupt:
            pass
        else:
            raise AssertionError("the stop inside arm() was swallowed")
    finally:
        guard._swap_handlers = real
    assert guard._pending is None
    assert guard._current(guard._STOP_SIGNALS) == before
    assert FakeSG.log.sg_writes() == []


def test_run_main_zeroes_a_channel_left_pending_on_return():
    """If disarm() never got a zeroing out, run_main still sends it, and the
    exit says not zeroed only when that fails too."""
    FakeSG.log = Log()
    FakeSG.fail = {}
    sg = FakeSG()

    def main(argv):
        guard.arm(sg, 2)
        return 0                     # as if every disarm attempt was cut short

    assert _quiet(guard.run_main, main)[0] == 0
    assert FakeSG.log.sg_writes() == [('sg', 'set_offset', 2, 0.0),
                                      ('sg', 'set_output', 2, False)]
    assert guard._pending is None

    def boom(argv):
        guard.arm(sg, 1)
        raise RuntimeError('driver error')

    FakeSG.log = Log()
    try:
        _quiet(guard.run_main, boom)
    except RuntimeError:
        pass
    else:
        raise AssertionError("the error was swallowed")
    assert FakeSG.log.sg_writes() == [('sg', 'set_offset', 1, 0.0),
                                      ('sg', 'set_output', 1, False)]
    assert guard._pending is None


def test_stop_signal_set():
    """SIGHUP and SIGTSTP do not exist on Windows, so the tuple itself is
    checked here; the POSIX test below drives them on the bench PC."""
    assert guard._STOP_SIGNALS == ('SIGINT', 'SIGTERM', 'SIGHUP', 'SIGBREAK',
                                   'SIGTSTP'), guard._STOP_SIGNALS
    assert 'SIGQUIT' not in guard._STOP_SIGNALS     # the way out of a hang


def test_posix_sighup_and_sigtstp_while_armed_zero():
    """A closed terminal (SIGHUP) or Ctrl+Z (SIGTSTP) mid-run ends the run
    through the zeroing. Runs only where the signals exist (Linux)."""
    for name in ('SIGHUP', 'SIGTSTP'):
        sig = getattr(signal, name, None)
        if sig is None:
            continue

        class SigScope(FakeScope):
            def get_all_measurements(self, ch, _sig=sig):
                signal.raise_signal(_sig)
                return {}

        old = siggen.TekMSO24
        with rig(siggen) as log:
            siggen.TekMSO24 = SigScope
            try:
                rc, out = _quiet(siggen.main, ['--sg', '1'])
            finally:
                siggen.TekMSO24 = old
        assert rc == guard.EXIT_CTRL_C, (name, rc)
        assert _ons(log), name
        _assert_safe_order(log, 1)


def test_stop_between_arm_and_restore_assignment_still_zeroes():
    """A stop that lands after arm() returns but before the script stores
    its restore: the script's finally sees the SG armed and zeroes it
    while the session is still open."""
    real = guard.arm

    def arm_then_stop(sg, ch):
        real(sg, ch)
        raise KeyboardInterrupt

    with rig(siggen, meas=_siggen_meas_follow_plan()) as log:
        guard.arm = arm_then_stop
        try:
            rc, out = _quiet(guard.run_main, siggen.main, ['--sg', '1'])
        finally:
            guard.arm = real
    assert rc == guard.EXIT_CTRL_C, (rc, out)
    assert log.sg_writes() == [('sg', 'set_offset', 1, 0.0),
                               ('sg', 'set_output', 1, False)], log.sg_writes()
    assert 'NOT CONFIRMED' not in out


def test_run_main_exits_not_zeroed_when_an_error_ends_the_run():
    """An exception ends the run and the zeroing fails too: the traceback
    still prints, and the exit says not zeroed (5), not 1."""
    with rig(siggen, fail={'set_basic_wave': RuntimeError('wedged'),
                           'set_offset': OSError('gone')}) as log:
        rc, out = _quiet(guard.run_main, siggen.main, ['--sg', '1'])
    assert rc == guard.EXIT_NOT_ZEROED, (rc, out)
    assert 'NOT CONFIRMED ZEROED' in out
    assert 'wedged' in out                   # the traceback was printed
    assert log.sg_writes()[-1] == ('sg', 'set_output', 1, False)


def test_zeroing_happens_before_the_sg_is_closed():
    """Every script zeroes while its SG session is open (the fake refuses
    writes after close())."""
    for label, mod, argv, ch, env, meas in GUARDED:
        with tempfile.TemporaryDirectory() as d:
            if mod is lan:
                argv = argv + ['--out', os.path.join(d, 'plot.png')]
            with rig(mod, env=env, meas=meas()) as log:
                rc, out = _quiet(guard.run_main, mod.main, argv)
        assert rc in (0, 1), (label, rc, out)
        assert not [w for w in log.sg_writes() if w[1].endswith('!closed')], \
            (label, log.sg_writes()[-3:])
        _assert_safe_order(log, ch)
        assert FakeSG.instances[0].closed, label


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
        except (Exception, KeyboardInterrupt):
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
