#!/usr/bin/env python3
"""Shared HV guard for the bench scripts that drive a BK 4055B channel (#525).

On the SLDEA bench, SG CH1 feeds the Trek amplifier's control input, and
the Trek turns 1 V into 1 kV. A bench self-test that switches a channel on
can therefore put kilovolts on whatever sits in the fixture. Every bench
script that writes to an SG channel uses these helpers so that:

- the channel comes only from a required ``--sg`` (no default);
- the SG resource comes from ``--resource`` or the ``SCPI_SG_LAN``
  environment variable, never a constant in the script; with neither,
  the driver's USB discovery is used. (The app reads the same variable
  but falls back to its own LAN address and then USB; these scripts do
  not fall back: an exported SCPI_SG_LAN is the only resource tried.)
- no write reaches the SG until the operator has read the channel, the
  plan's peak volts and the Trek warning, and typed ``yes`` (opening the
  instrument and ``*IDN?`` queries come before; they change no output);
- once anything has been written, every exit path (pass, failure,
  exception, Ctrl+C, SIGTERM, a closed terminal's SIGHUP, Ctrl+Z, Ctrl+Break
  on Windows) sends offset 0 V and then output OFF for the channel. The
  writes are not read back. A SIGKILL, Ctrl+\\ (SIGQUIT, left untrapped as
  the way out of a hung zeroing), a power cut or a crash of the
  interpreter cannot be caught: the SG then keeps its last state.

Use: ``restore = guard.arm(sg, ch)`` right before the first write, and in
the ``finally`` of the same ``try``:
``zeroed = guard.disarm(sg, ch, restore)`` when ``restore`` is not None.
Run the script as ``sys.exit(guard.run_main(main))``: it zeroes the
channel if the stop lands in the ``finally`` before ``disarm`` runs.

The exit writes are the same two the app's Abort and window-close paths
send, in the same order (``set_offset(ch, 0.0)`` then
``set_output(ch, False)``, gui.py ``_on_app_close`` and the SLDEA
zeroing). No new SCPI is introduced here.

This module is imported by the scripts beside it in bench/ (a script's
own folder is on sys.path when it is run directly) and by
tests/test_bench_sg_guard.py.
"""
import os
import signal
import traceback

SG_ENV = 'SCPI_SG_LAN'

# Exit codes shared by the guarded scripts (2 stays argparse's usage error).
EXIT_NOT_CONFIRMED = 4     # operator did not type yes: nothing was sent
EXIT_NOT_ZEROED = 5        # the offset-0/OFF writes did not both land
EXIT_CTRL_C = 130

TREK_LINE = "If this channel feeds the Trek, 1 V = 1 kV."
MOVE_LINE = ("Move the BNC off the Trek control input first, or switch the "
             "Trek HV off at its front panel.")


def add_sg_arguments(ap, purpose):
    """Add ``--sg`` (no default) and ``--resource`` to an ArgumentParser.

    ``--sg`` is deliberately NOT ``required=True`` at the argparse level so
    a script can still offer a hardware-free ``--list``; call
    ``require_sg`` once the arguments are parsed.
    purpose: what the channel is wired to, for the help text.
    """
    ap.add_argument('--sg', type=int, choices=(1, 2), default=None,
                    help=f"BK4055B output channel {purpose} (1 or 2). "
                         f"Required, no default: on the SLDEA bench CH1 "
                         f"drives the Trek (1 V = 1 kV).")
    ap.add_argument('--resource', default=None,
                    help=f"SG VISA resource, e.g. TCPIP0::<sg-address>::INSTR. "
                         f"Default: the {SG_ENV} environment variable, else "
                         f"USB discovery.")


def require_sg(ap, args):
    """Exit with a usage error (argparse status 2) when --sg is missing."""
    if args.sg is None:
        ap.error("--sg is required (1 or 2): pick the channel that is "
                 "actually wired. On the SLDEA bench CH1 drives the Trek.")


def resolve_resource(cli_value, environ=None):
    """The SG resource to open and where it came from.

    Order: ``--resource``, then a non-empty ``SCPI_SG_LAN``, then None
    (the driver's USB discovery). Returns (resource_or_None, source).
    """
    env = os.environ if environ is None else environ
    if cli_value and cli_value.strip():
        return cli_value.strip(), '--resource'
    value = (env.get(SG_ENV) or '').strip()
    if value:
        return value, SG_ENV
    return None, 'USB discovery'


def peak_volts(cases):
    """Highest |V| a plan can put on the output: Vpp/2 + |offset|.

    cases: iterable of (amp_vpp, offset_v) pairs.
    """
    return max((abs(amp) / 2.0 + abs(off) for amp, off in cases), default=0.0)


def confirm(sg_ch, action, peak_v=None, out=print, ask=None):
    """Show what is about to happen on SG CH<sg_ch> and wait for ``yes``.

    action: one plain sentence on what the script will do to the channel.
    peak_v: the plan's highest output level in volts (an upper bound where
    the exact level is not known), or None for a script that never
    switches the output on.
    ask: the prompt function (default ``input``), looked up at call time so
    tests can replace builtins.input.
    Returns True only for a typed ``yes`` (case and surrounding spaces
    ignored). End of input counts as no.
    """
    if ask is None:
        import builtins
        ask = builtins.input
    out("")
    out(f"=== SG CH{sg_ch}: {action}")
    if peak_v is not None:
        out(f"    Highest level in this plan: {peak_v:.2f} V peak at the "
            f"SG output.")
        out(f"    {TREK_LINE} That is {peak_v:.2f} kV here.")
    else:
        out(f"    {TREK_LINE}")
    out(f"    {MOVE_LINE}")
    out(f"    With channel coupling or tracking on at the SG, the other "
        f"channel follows this one.")
    try:
        answer = ask(f"Type yes to drive SG CH{sg_ch} (anything else stops "
                     f"with nothing sent to the SG): ")
    except EOFError:
        answer = ''
    if (answer or '').strip().lower() == 'yes':
        return True
    out(f"Not confirmed. Nothing was sent to SG CH{sg_ch}.")
    return False


# Signals that end a run. While a script is armed each raises one
# KeyboardInterrupt (as Ctrl+C does), so its finally zeroes the SG; after
# that first one, and while the zeroing writes go out, all are ignored.
# SIGTSTP is here so Ctrl+Z on the Linux bench stops and zeroes instead of
# suspending the run with the output on. SIGQUIT (Ctrl+\) is left alone on
# purpose: it is the operator's way out if the zeroing itself hangs.
_STOP_SIGNALS = ('SIGINT', 'SIGTERM', 'SIGHUP', 'SIGBREAK', 'SIGTSTP')


def _signals(names):
    """The named signals this platform has."""
    return [s for s in (getattr(signal, n, None) for n in names)
            if s is not None]


def _current(names):
    """[(signum, handler)] for the named signals, without changing any."""
    saved = []
    for sig in _signals(names):
        try:
            saved.append((sig, signal.getsignal(sig)))
        except (ValueError, OSError, RuntimeError):
            pass
    return saved


def _swap_handlers(names, handler):
    """Install handler for each named signal this platform has; returns
    [(signum, previous)] for the ones that took (main thread only)."""
    saved = []
    for sig in _signals(names):
        try:
            saved.append((sig, signal.signal(sig, handler)))
        except (ValueError, OSError, RuntimeError):
            pass
    return saved


def _put_back(saved):
    for sig, old in reversed(saved):
        if old is None:     # set outside Python: the default is closest
            old = (signal.default_int_handler if sig == signal.SIGINT
                   else signal.SIG_DFL)
        try:
            signal.signal(sig, old)
        except (ValueError, OSError, RuntimeError):
            pass


def _raise_interrupt(signum, frame):
    """The armed handler. The first stop signal ignores every stop signal
    from then on (until disarm puts the old handlers back) and raises
    KeyboardInterrupt once. A held Ctrl+C or a second kill therefore
    cannot raise again inside the script's except or finally and skip
    the zeroing."""
    _swap_handlers(_STOP_SIGNALS, signal.SIG_IGN)
    raise KeyboardInterrupt


# (sg, sg_ch, restore) from arm() until a zeroing has gone out; run_main()
# zeroes the channel if a script ends with it still set.
_pending = None
# The result of the last zeroing (None before any), so run_main() can exit
# with EXIT_NOT_ZEROED even when an exception or a late stop ends main().
_last_zeroed = None


def arm(sg=None, sg_ch=None):
    """Call right before the first SG write. Each stop signal (Ctrl+C,
    SIGTERM, SIGHUP, SIGBREAK, SIGTSTP) then raises KeyboardInterrupt once
    (see _raise_interrupt), so a killed job or a closed terminal runs the
    script's finally (and its zeroing) instead of dying with the output on.
    Returns the restore callable ``disarm`` needs. sg and sg_ch let
    run_main() zero the channel if the stop skips the script's disarm().
    A stop that lands inside arm() itself puts every handler back and
    re-raises: nothing has been written yet."""
    global _pending, _last_zeroed
    saved = _current(_STOP_SIGNALS)
    _last_zeroed = None

    def restore():
        _put_back(saved)
    try:
        _pending = None
        _swap_handlers(_STOP_SIGNALS, _raise_interrupt)
        if sg is not None and sg_ch is not None:
            _pending = (sg, sg_ch, restore)
    except KeyboardInterrupt:
        _pending = None
        restore()
        raise
    return restore


def armed(sg):
    """True while sg has a channel armed and not yet zeroed."""
    return _pending is not None and _pending[0] is sg


def disarm(sg, sg_ch, restore, out=print, attempts=5):
    """Zero SG CH<sg_ch> (see safe_stop), then put the signal handlers back.

    A stop that lands before safe_stop shields itself is retried. If one
    escapes this function before any safe_stop has returned, the handlers
    and the pending record are left as they are, so run_main() still
    zeroes the channel. Stop signals stay ignored from the zeroing until
    the old handlers are back. restore may be None when the script never
    got its copy from arm(); the pending record's is used then. Returns
    True when the offset-0 and OFF writes both went out without an error
    (they are not read back).
    """
    global _pending, _last_zeroed
    if restore is None and armed(sg):
        restore = _pending[2]
    zeroed = None
    for _ in range(attempts):
        try:
            zeroed = safe_stop(sg, sg_ch, out=out, keep_ignored=True)
            break
        except KeyboardInterrupt:
            continue
    if zeroed is None:
        _last_zeroed = False
        return False
    _last_zeroed = zeroed
    _pending = None
    if restore is not None:
        restore()
    else:
        _put_back(_ignored_by_stop)
    return zeroed


def stopped_text(sg_ch, armed):
    """The line a script prints when a stop signal ends its run."""
    if not armed:
        return "\nStopped (Ctrl+C or a stop signal). Nothing was sent to the SG."
    return (f"\nStopped (Ctrl+C or a stop signal). Zeroing SG CH{sg_ch} now; "
            f"further stop keys are ignored until that is done.")


def _zero_left(rc):
    sg, sg_ch, restore = _pending
    _say(print, stopped_text(sg_ch, True))
    return rc if disarm(sg, sg_ch, restore) else EXIT_NOT_ZEROED


def run_main(main, argv=None):
    """Run a guarded script's main() as its entry point.

    The armed handler raises one KeyboardInterrupt. If that lands in the
    script's finally before its disarm() has sent the zeroing (a stop
    pressed just as a run ends), it escapes main() with the channel not
    zeroed; every stop signal is ignored by then, so this zeroes it here.
    The same backstop runs whenever main() ends, by return or by any
    exception, with a channel still pending.
    """
    global _last_zeroed
    _last_zeroed = None
    try:
        rc = main(argv)
    except KeyboardInterrupt:
        if _pending is not None:
            return _zero_left(EXIT_CTRL_C)
        if _last_zeroed is False:
            return EXIT_NOT_ZEROED
        raise
    except BaseException:
        if _pending is not None:
            _zero_left(None)
        if _last_zeroed is False:
            try:
                traceback.print_exc()
            except Exception:
                pass
            return EXIT_NOT_ZEROED
        raise
    if _pending is not None:
        return _zero_left(rc)
    return rc


def _say(out, text):
    """Print, but never let a dead terminal stop the zeroing."""
    try:
        out(text)
    except Exception:
        pass


# The handlers the last safe_stop(keep_ignored=True) left on SIG_IGN.
_ignored_by_stop = []


def safe_stop(sg, sg_ch, out=print, keep_ignored=False):
    """Offset 0 V, then output OFF, on SG CH<sg_ch>; True when both writes
    went out without an error (they are not read back).

    The same two writes, in the same order, as the app's Abort and
    window-close paths. Each is tried on its own, so a failed offset write
    still leaves the OFF attempt. Ctrl+C, SIGTERM, SIGHUP, SIGBREAK and
    SIGTSTP are ignored while they are sent, so a second press cannot cut
    the zeroing short. The previous handlers are put back afterwards,
    unless keep_ignored (disarm's case: it puts the pre-arm handlers back
    itself). Nothing is printed until both writes have been tried.
    """
    global _ignored_by_stop
    saved = _swap_handlers(_STOP_SIGNALS, signal.SIG_IGN)
    offset_err = off_err = None
    try:
        try:
            sg.set_offset(sg_ch, 0.0)
        except Exception as e:
            offset_err = e
        try:
            sg.set_output(sg_ch, False)
        except Exception as e:
            off_err = e
    finally:
        if keep_ignored:
            _ignored_by_stop = saved
        else:
            _put_back(saved)
    if offset_err is not None:
        _say(out, f"SG CH{sg_ch}: setting the offset to 0 V failed: "
                  f"{offset_err}")
    if off_err is not None:
        _say(out, f"SG CH{sg_ch}: switching the output OFF failed: {off_err}")
    if offset_err is None and off_err is None:
        # Sent, not read back: a wedged 4055B can accept writes and not act.
        _say(out, f"SG CH{sg_ch}: offset 0 V and output OFF sent (not read "
                  f"back; check the front panel).")
        return True
    _say(out, f"!!! SG CH{sg_ch} NOT CONFIRMED ZEROED. Switch the Trek HV off "
              f"at its front panel and turn CH{sg_ch} off on the SG front "
              f"panel.")
    return False
