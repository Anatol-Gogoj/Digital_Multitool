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
  exception, Ctrl+C, SIGTERM, a closed terminal's SIGHUP, Ctrl+Break on
  Windows) sets the channel's offset to 0 V and then switches its output
  OFF. A SIGKILL, a power cut or a crash of the interpreter cannot be
  caught: the SG then keeps its last state.

Use: ``restore = guard.arm()`` right before the first write, and in the
``finally`` of the same ``try``: ``zeroed = guard.disarm(sg, ch, restore)``
when ``restore`` is not None.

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


# Signals that end a run. While a script is armed the termination ones
# raise KeyboardInterrupt (as Ctrl+C does), so its finally zeroes the SG;
# while the zeroing writes go out all of them are ignored.
_STOP_SIGNALS = ('SIGINT', 'SIGTERM', 'SIGHUP', 'SIGBREAK')
_TRAP_SIGNALS = ('SIGTERM', 'SIGHUP', 'SIGBREAK')


def _swap_handlers(names, handler):
    """Install handler for each named signal this platform has; returns
    [(signum, previous)] for the ones that took (main thread only)."""
    saved = []
    for name in names:
        sig = getattr(signal, name, None)
        if sig is None:
            continue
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
    raise KeyboardInterrupt


def arm():
    """Call right before the first SG write. SIGTERM, SIGHUP and SIGBREAK
    then raise KeyboardInterrupt, so a killed job or a closed terminal
    runs the script's finally (and its zeroing) instead of dying with the
    output on. Returns the restore callable ``disarm`` needs."""
    saved = _swap_handlers(_TRAP_SIGNALS, _raise_interrupt)
    return lambda: _put_back(saved)


def disarm(sg, sg_ch, restore, out=print, attempts=5):
    """Zero SG CH<sg_ch> (see safe_stop), then put the signal handlers back.

    A Ctrl+C that lands in the few bytecodes before safe_stop shields
    itself would skip the zeroing, so an interrupted attempt is retried.
    Returns True when the offset-0 and OFF writes both landed.
    """
    zeroed = False
    try:
        for _ in range(attempts):
            try:
                zeroed = safe_stop(sg, sg_ch, out=out)
                break
            except KeyboardInterrupt:
                continue
    finally:
        if restore is not None:
            restore()
    return zeroed


def _say(out, text):
    """Print, but never let a dead terminal stop the zeroing."""
    try:
        out(text)
    except Exception:
        pass


def safe_stop(sg, sg_ch, out=print):
    """Offset 0 V, then output OFF, on SG CH<sg_ch>; True when both landed.

    The same two writes, in the same order, as the app's Abort and
    window-close paths. Each is tried on its own, so a failed offset write
    still leaves the OFF attempt. Ctrl+C, SIGTERM, SIGHUP and SIGBREAK are
    ignored while they are sent, so a second press cannot cut the zeroing
    short; the previous handlers are put back afterwards. Nothing is
    printed until both writes have been tried.
    """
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
        _put_back(saved)
    if offset_err is not None:
        _say(out, f"SG CH{sg_ch}: setting the offset to 0 V failed: "
                  f"{offset_err}")
    if off_err is not None:
        _say(out, f"SG CH{sg_ch}: switching the output OFF failed: {off_err}")
    if offset_err is None and off_err is None:
        _say(out, f"SG CH{sg_ch}: offset 0 V, output OFF.")
        return True
    _say(out, f"!!! SG CH{sg_ch} NOT CONFIRMED ZEROED. Switch the Trek HV off "
              f"at its front panel and turn CH{sg_ch} off on the SG front "
              f"panel.")
    return False
