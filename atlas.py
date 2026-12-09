#!/usr/bin/env python3
"""ATLAS home screen: "What do you want to do?" (#514, layout slice).

A task-first front door for the lab's tools. It shows 13 task cards under
three section headings (Acquisition, Testing, Logging and samples), two
fast-path buttons, a search box, a status line and the emergency strip.
Each card says what it does and what it does not do, and carries a class
chip: HV, Some HV, Low voltage, Measures only, Practice or No HV. The HV
chips are Tol orange with a 2 px black outline, a drawn bolt and the word,
so the color is never the only cue.

THIS SLICE OPENS NOTHING. Enter on a card shows the box it will show, or a
status line "Not wired yet: would open <tool>". It starts no process,
reads no share or lab settings, and does no instrument I/O. Launching,
the lab settings, the equipment checkout and the HV gate come in later
PRs (#514 L-514a, #515, #516), and every HV card stays "Not ready yet"
until SCPI Control has its own HV gate (atlas_catalog.FEATURES).

Layout: a fixed 1920 x 1080 bench screen, sizes in pixels and fonts in
negative Tk sizes, so Tk scaling cannot move anything. Desks under
1400 x 900 get one scrolled column (the narrow layout). Sizes are read
with winfo_* calls, never int(cget(...)) (the X11 Tcl_Obj trap, #449).

Stubs, each marked "STUB(<module>)" for the PR that replaces it:
  * atlas_strip (the emergency strip and its lines, #516)
  * atlas_env (platform and launch source, #514 L-514a)
  * manual_links (opening the manual at a section, #513)

Run:  python atlas.py [--preview-platform bench|desk] [--layout wide|narrow]
"""

import argparse
import math
import sys
import time

import tk_fontfix                      # must precede tkinter: colour
tk_fontfix.apply()                     # emoji fonts crash Tk on X11

import tkinter as tk                   # noqa: E402
from tkinter import font as tkfont     # noqa: E402

import atlas_catalog as ac             # noqa: E402
import ui_colors as uc                 # noqa: E402
import version                         # noqa: E402

# ---- colors ---------------------------------------------------------------
# Card fill. Moves to ui_colors.CARD_BG in the wiring PR (it is a new
# token there); white is in Tol's high-contrast scheme.
CARD_BG = '#FFFFFF'
STRIP_BG = '#000000'          # emergency strip (ui_colors.BANNER_EMERGENCY)

# ---- sizes (pixels) ---------------------------------------------------------
FONT_PX = {'header': 28, 'question': 24, 'fast': 22, 'card_title': 20,
           'body': 16, 'small': 14}
SCREEN_W, SCREEN_H = 1920, 1080
# A desk below either gets the narrow layout. D1 7.1 says 1400 x 900, but
# the third column ends at x = 1880, so anything under 1920 would cut it.
NARROW_W, NARROW_H = SCREEN_W, 1000
MARGIN = 40
COL_X = (40, 660, 1280)
CARD_W, CARD_H, CARD_GAP = 600, 92, 8
FAST_W, FAST_H = 900, 80
FAST_X = (40, 980)
HEADER_H, NOTICE_H, QUESTION_H, FAST_ROW_H, HEADINGS_H = 56, 30, 64, 92, 32
STATUS_H = 48
ENTRY_X, ENTRY_W, ENTRY_H = 520, 800, 44
BUTTONS = (('clear', 'Clear (Esc)', 1336, 130),
           ('manual', 'Manual (F1)', 1482, 150),
           ('wrong', 'Something wrong?', 1652, 228))
ROW_W, ROW_H = 1840, 76                 # search result rows
CHIP_H, STATE_CHIP_H = 24, 20
SEARCH_DELAY_MS = 120
DISARM_S = 1.0

PLACEHOLDER = 'Type a word (plot, trek, label) or scan a sample label'
QUESTION = 'What do you want to do?'
KEY_HINT = 'Tab moves, Enter or Space opens, F1 manual, Esc clears'
LAB_LINE = 'Lab settings: not read in this preview'
PREVIEW_NOTICE = 'Layout preview: no card opens a tool yet.'
TYPING_LINE = 'Typing detected: use Space or the mouse.'
NOT_WIRED = 'Not wired yet: would open {what}.'
RESULTS_HEADING = 'Matching tasks, best first'
ANYTHING_ELSE = ('For anything other than a run, press its own Stop, then '
                 'Output OFF on the Signal Gen tab.')
CLOSE_NOT_A_STOP = ('Closing the instrument app ("Lab Instrument Control") '
                    'also tries to switch both SG outputs off. Do not count '
                    'on it.')
BENCH_ONLY_REASON = 'Instrument control runs on the bench PC.'
NOT_READY_REASON = 'Press Enter to see why.'
NO_CHECKOUT = 'No checkout is open on this bench.'
PRACTICE_BUTTON = 'Practice (sends nothing to the generator)'
EDIT_ONLY_BUTTON = 'Open the tab to edit settings only'
LOAD_FAILED = ('ATLAS could not read its task list: {msg}. Use the SCPI '
               'Control icon instead.')

# Class chips (D1 7.4): words, fill, border width and color, icon.
CLASS_CHIPS = {
    'hv': ('HV', uc.ROW_LIVE, 2, uc.TEXT, 'bolt', True),
    'mixed': ('Some HV', uc.ROW_LIVE, 2, uc.TEXT, 'bolt', True),
    'low_voltage': ('Low voltage', uc.ROW_DRY, 1, uc.TEXT_MUTED, 'sine',
                    False),
    'measures_only': ('Measures only', uc.ROW_DRY, 1, uc.TEXT_MUTED, 'dial',
                      False),
    'practice': ('Practice', uc.ROW_DRY, 1, uc.TEXT_MUTED, None, False),
    'none': ('No HV', uc.ROW_DRY, 1, uc.TEXT_MUTED, None, False),
}
# State chips: words, border color, icon. Words are TEXT_MUTED on CARD_BG.
STATE_CHIPS = {
    ac.NOT_ON_THIS_PC: ('Bench PC only', 'monitor'),
    ac.NOT_READY: ('Not ready yet', None),
    'info': ('Not available', None),
}


# ---- stubs ------------------------------------------------------------------

def platform_key():
    """STUB(atlas_env): 'bench' on Linux, else 'desk' (gui.py's rule)."""
    return 'bench' if sys.platform.startswith('linux') else 'desk'


def strip_lines(lab=None):
    """STUB(atlas_strip): the strip's lines, Trek first (D3 5.1).

    The real module fills the lab's own words from the lab settings. Until
    then the physical steps use their fallback text and the call line says
    the lab has not filled it in.
    """
    return [
        '1. Trek #1 HV OFF: switch the Trek\'s HV off at its front panel.',
        '2. Signal generator: both outputs OFF on its front panel.',
        '3. Call: not filled in by the lab.',
        'In the instrument app (window "Lab Instrument Control"): Abort stops '
        'an SLDEA run only. Closing that window switches both SG outputs off '
        '(best effort); it does not touch the Trek or the DC supply.',
    ]


def manual_target(doc, anchor):
    """STUB(manual_links): what opening the manual would show."""
    if doc == 'quickstart':
        return 'the SLDEA quickstart'
    return f'the manual at "{anchor or "start"}"'


# ---- drawing helpers ------------------------------------------------------

class Fonts:
    """The one size table (D1 7.1). Negative sizes are pixels."""

    def __init__(self, root):
        family = tkfont.nametofont('TkDefaultFont', root=root).actual(
            'family')
        self.family = family

        def make(px, bold=False, underline=False):
            return tkfont.Font(root=root, family=family, size=-px,
                               weight='bold' if bold else 'normal',
                               underline=underline)

        self.header = make(FONT_PX['header'], True)
        self.question = make(FONT_PX['question'], True)
        self.fast = make(FONT_PX['fast'], True)
        self.fast_u = make(FONT_PX['fast'], True, True)
        self.title = make(FONT_PX['card_title'], True)
        self.body = make(FONT_PX['body'])
        self.body_b = make(FONT_PX['body'], True)
        self.small = make(FONT_PX['small'])
        self.small_b = make(FONT_PX['small'], True)
        self.small_u = make(FONT_PX['small'], False, True)
        self.entry = make(20)


def draw_icon(canvas, kind, x, y, color=uc.TEXT, tags=()):
    """A 16 x 16 drawn icon with its top-left at (x, y)."""
    tags = tuple(tags) + (f'icon:{kind}',)
    if kind == 'bolt':
        pts = (9, 0, 2, 9, 7, 9, 5, 16, 14, 6, 9, 6, 11, 0)
        canvas.create_polygon([p + (x if i % 2 == 0 else y)
                               for i, p in enumerate(pts)],
                              fill=color, outline=color, tags=tags)
    elif kind == 'sine':
        pts = []
        for i in range(17):
            pts += [x + i, y + 8 - 5 * math.sin(i / 16 * 2 * math.pi)]
        canvas.create_line(pts, fill=color, width=2, smooth=True, tags=tags)
    elif kind == 'dial':
        canvas.create_arc(x, y + 2, x + 16, y + 18, start=0, extent=180,
                          style='arc', outline=color, width=2, tags=tags)
        canvas.create_line(x + 8, y + 10, x + 13, y + 4, fill=color,
                           width=2, tags=tags)
    elif kind == 'monitor':
        canvas.create_rectangle(x + 1, y + 1, x + 15, y + 11, outline=color,
                                width=2, tags=tags)
        canvas.create_line(x + 8, y + 11, x + 8, y + 15, fill=color, width=2,
                           tags=tags)
        canvas.create_line(x + 4, y + 15, x + 12, y + 15, fill=color,
                           width=2, tags=tags)
    elif kind == 'warn':
        canvas.create_polygon(x + 8, y, x + 16, y + 15, x, y + 15,
                              fill=uc.TEXT_ALERT, outline=uc.TEXT_ALERT,
                              tags=tags)
        canvas.create_text(x + 8, y + 9, text='!', fill=uc.TEXT_ON_FILL,
                           font=('Helvetica', -11, 'bold'), tags=tags)
    elif kind == 'person':
        canvas.create_oval(x + 5, y, x + 11, y + 6, outline=color, width=2,
                           tags=tags)
        canvas.create_arc(x + 1, y + 8, x + 15, y + 22, start=0, extent=180,
                          style='arc', outline=color, width=2, tags=tags)


def chip_width(fonts, words, icon, bold):
    font = fonts.small_b if bold else fonts.small
    return 8 + (16 + 6 if icon else 0) + font.measure(words) + 8


def draw_class_chip(canvas, fonts, hv, right, top, height=CHIP_H, tags=()):
    """The class chip with its right edge at `right`. Returns its left x."""
    words, fill, bw, border, icon, bold = CLASS_CHIPS[hv]
    width = chip_width(fonts, words, icon, bold)
    left = right - width
    inset = bw / 2
    canvas.create_rectangle(left + inset, top + inset, right - inset,
                            top + height - inset, fill=fill, outline=border,
                            width=bw, tags=tags + ('chip', f'chip:{hv}'))
    x = left + 8
    if icon:
        draw_icon(canvas, icon, x, top + (height - 16) / 2, uc.TEXT, tags)
        x += 22
    canvas.create_text(x, top + height / 2, text=words, anchor='w',
                       fill=uc.TEXT, font=fonts.small_b if bold else
                       fonts.small, tags=tags + ('chiptext',))
    return left


def draw_state_chip(canvas, fonts, state, left, top, height=STATE_CHIP_H,
                    tags=()):
    """A state chip with its left edge at `left`. Returns its right x."""
    words, icon = STATE_CHIPS[state]
    width = chip_width(fonts, words, icon, False)
    canvas.create_rectangle(left + 0.5, top + 0.5, left + width - 0.5,
                            top + height - 0.5, fill=CARD_BG,
                            outline=uc.TEXT_MUTED, width=1,
                            tags=tags + ('chip', f'state:{state}'))
    x = left + 8
    if icon:
        draw_icon(canvas, icon, x, top + (height - 16) / 2, uc.TEXT_MUTED,
                  tags)
        x += 22
    canvas.create_text(x, top + height / 2, text=words, anchor='w',
                       fill=uc.TEXT_MUTED, font=fonts.small,
                       tags=tags + ('chiptext',))
    return left + width


# ---- the emergency strip (STUB(atlas_strip).attach) ---------------------------

def attach_strip(win, app, width=SCREEN_W):
    """Pack the strip at the bottom of `win`. Returns the frame.

    `width` is the window's width; the words wrap to it, never clip.

    Bench: black, white words, a bordered EMERGENCY box and a pale yellow
    triangle, Trek line first (D3 5.2). A desk shows one muted line instead,
    because no HV can be driven there (D3 5.3).
    """
    if app.platform != 'bench':
        frame = tk.Frame(win, name='strip')
        tk.Label(frame, text=BENCH_ONLY_REASON, fg=uc.TEXT_MUTED,
                 font=app.fonts.small, anchor='w').pack(
            side='left', padx=MARGIN, pady=4)
        frame.pack(side='bottom', fill='x')
        return frame
    frame = tk.Frame(win, bg=STRIP_BG, name='strip')
    mark = tk.Canvas(frame, bg=STRIP_BG, highlightthickness=0, width=150,
                     height=30)
    mark.create_polygon(4, 26, 16, 4, 28, 26, fill=uc.TOOLTIP_BG,
                        outline=uc.TOOLTIP_BG)
    mark.create_text(16, 18, text='!', fill=STRIP_BG,
                     font=app.fonts.small_b)
    mark.create_rectangle(36, 3, 146, 27, outline=uc.TEXT_ON_FILL, width=2)
    mark.create_text(91, 15, text='EMERGENCY', fill=uc.TEXT_ON_FILL,
                     font=app.fonts.small_b)
    mark.pack(side='left', padx=(MARGIN - 4, 8), pady=4, anchor='n')
    lines = strip_lines()
    text = '  '.join(lines[:3]) + '\n' + lines[3]
    tk.Label(frame, text=text, bg=STRIP_BG, fg=uc.TEXT_ON_FILL,
             font=app.fonts.body, justify='left', anchor='w',
             wraplength=width - 240).pack(side='left', fill='x', pady=4)
    frame.pack(side='bottom', fill='x')
    return frame


# ---- cards, fast paths and result rows ---------------------------------------

class _Tile(tk.Canvas):
    """A focusable canvas: a card, a fast path or a search result."""

    kind = 'tile'

    def __init__(self, master, app, width, height, border=1):
        super().__init__(master, width=width, height=height, bg=CARD_BG,
                         highlightthickness=0, bd=0, takefocus=1,
                         cursor='hand2')
        self.app = app
        self.w, self.h = width, height
        self.border = border
        self.overflow = []
        self.bind('<FocusIn>', lambda e: self.redraw())
        self.bind('<FocusOut>', lambda e: self.redraw())
        self.bind('<Button-1>', lambda e: (self.focus_set(),
                                            self.app.activate(self)))

    def focused(self):
        try:
            return self.focus_get() is self
        except (KeyError, tk.TclError):
            return False

    def frame_and_focus(self, title_y):
        if self.focused():
            self.create_rectangle(1.5, 1.5, self.w - 1.5, self.h - 1.5,
                                  outline=uc.TEXT, width=3, tags='ring')
            self.create_polygon(4, title_y - 6, 14, title_y, 4, title_y + 6,
                                fill=uc.TEXT, outline=uc.TEXT,
                                tags='focusmark')
        else:
            inset = self.border / 2
            self.create_rectangle(inset, inset, self.w - inset,
                                  self.h - inset, width=self.border,
                                  outline=(uc.TEXT if self.border > 1
                                           else uc.TEXT_MUTED),
                                  tags='frame')

    def fit(self, what, x0, x1, font, text):
        """Record an overflow when `text` does not fit between x0 and x1."""
        need = font.measure(text)
        if x0 + need > x1:
            self.overflow.append((what, need, x1 - x0))

    def redraw(self):
        raise NotImplementedError


class CardTile(_Tile):
    """A 600 x 92 task card (D1 7.3)."""

    kind = 'card'

    def __init__(self, master, app, item, section, col, row, width=CARD_W):
        self.item = item
        self.section, self.col, self.row = section, col, row
        super().__init__(master, app, width, CARD_H)
        self.redraw()

    def redraw(self):
        self.delete('all')
        self.overflow = []
        f = self.app.fonts
        item = self.item
        state = self.app.state_of(item)
        self.frame_and_focus(17)
        right = self.w - 12
        chip_left = draw_class_chip(self, f, item['hv'], right, 5)
        self.create_text(20, 17, text=item['title'], anchor='w',
                         fill=uc.TEXT, font=f.title, tags='title')
        self.fit('title', 20, chip_left - 8, f.title, item['title'])
        # Row 2: Does.
        x = 20
        self.create_text(x, 40, text='Does:', anchor='w', fill=uc.TEXT,
                         font=f.body_b, tags='does_label')
        x += f.body_b.measure('Does: ')
        self.create_text(x, 40, text=item['does'], anchor='w', fill=uc.TEXT,
                         font=f.body, tags='does')
        self.fit('does', x, right, f.body, item['does'])
        # Row 3: Does not, or the state chip and its reason.
        if state == ac.OPEN:
            x = 20
            self.create_text(x, 61, text='Does not:', anchor='w',
                             fill=uc.TEXT, font=f.body_b,
                             tags='does_not_label')
            x += f.body_b.measure('Does not: ')
            self.create_text(x, 61, text=item['does_not'], anchor='w',
                             fill=uc.TEXT, font=f.body, tags='does_not')
            self.fit('does_not', x, right, f.body, item['does_not'])
        else:
            x = draw_state_chip(self, f, state, 20, 51) + 8
            reason = (BENCH_ONLY_REASON if state == ac.NOT_ON_THIS_PC
                      else NOT_READY_REASON)
            self.create_text(x, 61, text=reason, anchor='w', fill=uc.TEXT,
                             font=f.body, tags='state_reason')
            self.fit('state_reason', x, right, f.body, reason)
        # Row 4: warning or saves-to, and the manual link.
        link = 'First time? (F1)'
        self.create_text(right, 81, text=link, anchor='e', fill=uc.TEXT_OK,
                         font=f.small_u, tags='link')
        self.tag_bind('link', '<Button-1>',
                      lambda e: self.app.open_manual(self.item))
        link_left = right - f.small_u.measure(link) - 12
        if item.get('warning'):
            draw_icon(self, 'warn', 20, 73, tags=('warn_icon',))
            text = 'Warning: ' + item['warning']
            self.create_text(42, 81, text=text, anchor='w',
                             fill=uc.TEXT_ALERT, font=f.small, tags='row4')
            self.fit('warning', 42, link_left, f.small, text)
        else:
            text = 'Saves to: ' + item['saves_to']['short']
            self.create_text(20, 81, text=text, anchor='w',
                             fill=uc.TEXT_MUTED, font=f.small, tags='row4')
            self.fit('saves_to', 20, link_left, f.small, text)


class FastTile(_Tile):
    """One of the two fast-path buttons (D1 2.4, 7.2)."""

    kind = 'fast'

    def __init__(self, master, app, fast, index):
        self.fast = fast
        self.index = index
        super().__init__(master, app, FAST_W, FAST_H, border=2)
        self.redraw()

    def redraw(self):
        self.delete('all')
        self.overflow = []
        f = self.app.fonts
        card = self.app.catalog.item(self.fast['card'])
        state = self.app.fast_state(self.fast)
        self.frame_and_focus(26)
        title = self.fast['title']
        k = title.lower().index(self.fast['key'])
        x = 20
        for part, font in ((title[:k], f.fast), (title[k], f.fast_u),
                           (title[k + 1:], f.fast)):
            if part:
                self.create_text(x, 26, text=part, anchor='w', fill=uc.TEXT,
                                 font=font, tags='title')
                x += font.measure(part)
        right = self.w - 14
        chip_left = draw_class_chip(self, f, card['hv'], right, 14)
        self.fit('title', 20, chip_left - 8, f.fast, title)
        if state != ac.OPEN:
            words, icon = STATE_CHIPS[state]
            w = chip_width(f, words, icon, False)
            draw_state_chip(self, f, state, right - w, 46)
            line_right = right - w - 8
        else:
            line_right = right
        self.create_text(20, 58, text=self.fast['line'], anchor='w',
                         fill=uc.TEXT, font=f.body, tags='line')
        self.fit('line', 20, line_right, f.body, self.fast['line'])


class ResultTile(_Tile):
    """One search result row, 1840 x 76 (D1 7.6)."""

    kind = 'result'

    def __init__(self, master, app, row, index, width=ROW_W):
        self.result = row
        self.index = index
        self.item = app.catalog.item(row.item_id)
        super().__init__(master, app, width, ROW_H)
        self.redraw()

    def redraw(self):
        self.delete('all')
        self.overflow = []
        f = self.app.fonts
        item = self.item
        state = self.app.state_of(item)
        self.frame_and_focus(16)
        self.create_text(20, 16, text=item['title'], anchor='w',
                         fill=uc.TEXT, font=f.title, tags='title')
        x = 20 + f.title.measure(item['title']) + 16
        if 'hv' in item:
            words, *_ = CLASS_CHIPS[item['hv']]
            w = chip_width(f, words, CLASS_CHIPS[item['hv']][4],
                           CLASS_CHIPS[item['hv']][5])
            draw_class_chip(self, f, item['hv'], x + w, 4)
            x += w + 8
        if state != ac.OPEN:
            draw_state_chip(self, f, state, x, 6)
        self.create_text(20, 39, text='Why:', anchor='w', fill=uc.TEXT,
                         font=f.body_b, tags='why_label')
        wx = 20 + f.body_b.measure('Why: ')
        self.create_text(wx, 39, text=self.result.reason, anchor='w',
                         fill=uc.TEXT, font=f.body, tags='why')
        self.fit('why', wx, self.w - 12, f.body, self.result.reason)
        if state == ac.OPEN:
            line, color = item['does'], uc.TEXT_MUTED
        else:
            line = (BENCH_ONLY_REASON if state == ac.NOT_ON_THIS_PC
                    else NOT_READY_REASON)
            color = uc.TEXT
        self.create_text(20, 61, text=line, anchor='w', fill=color,
                         font=f.body, tags='line3')


# ---- boxes (D1 7.7 to 7.10, 7.12) ---------------------------------------------

class Box(tk.Toplevel):
    """A transient box with the strip at its bottom.

    No button is a default and Return is never bound on a button: Space
    presses the focused one. A printable key (a scanner's burst) disarms
    Return on the chooser rows for a second and says so.
    """

    def __init__(self, app, title, width=760):
        super().__init__(app.root)
        self.app = app
        self.title(title)
        self.transient(app.root)
        self.resizable(False, False)
        self.configure(width=width)
        self.width = width
        self.disarmed_until = 0.0
        self._typing_job = None
        self.body = tk.Frame(self, padx=24, pady=16)
        self.typing = tk.Label(self, text='', fg=uc.TEXT_ALERT,
                               font=app.fonts.small)
        self.buttons = tk.Frame(self, padx=24, pady=12)
        attach_strip(self, app, width)
        self.buttons.pack(side='bottom', fill='x')
        self.typing.pack(side='bottom', fill='x', padx=24)
        self.body.pack(side='top', fill='both', expand=True)
        self.bind('<Escape>', lambda e: self.close())
        self.bind('<Key>', self._on_key, add='+')
        self.protocol('WM_DELETE_WINDOW', self.close)
        app.boxes.append(self)

    def heading(self, text):
        tk.Label(self.body, text=text, font=self.app.fonts.title,
                 anchor='w', justify='left').pack(fill='x', pady=(0, 8))

    def line(self, text, color=uc.TEXT, font=None, icon=False):
        row = tk.Frame(self.body)
        if icon:
            c = tk.Canvas(row, width=18, height=18, highlightthickness=0)
            draw_icon(c, 'warn', 1, 1)
            c.pack(side='left', anchor='n', padx=(0, 6), pady=2)
        tk.Label(row, text=text, fg=color, font=font or self.app.fonts.body,
                 anchor='w', justify='left',
                 wraplength=self.width - 80).pack(side='left', fill='x')
        row.pack(fill='x', pady=2)

    def button(self, text, command):
        b = tk.Button(self.buttons, text=text, font=self.app.fonts.body,
                      command=command, padx=12, pady=4)
        b.pack(side='left', padx=(0, 12))
        return b

    def _on_key(self, event):
        ch = event.char
        if ch and len(ch) == 1 and ch.isprintable() and ch != ' ':
            self.disarmed_until = time.monotonic() + DISARM_S
            self.typing.configure(text=TYPING_LINE)
            if self._typing_job is not None:
                self.after_cancel(self._typing_job)
            self._typing_job = self.after(int(DISARM_S * 1000),
                                          self._typing_done)
            return 'break'
        return None

    def _typing_done(self):
        self._typing_job = None
        self.typing.configure(text='')

    def armed(self):
        return time.monotonic() >= self.disarmed_until

    def show(self, focus=None):
        self.update_idletasks()
        root = self.app.root
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = root.winfo_rootx() + (root.winfo_width() - w) // 2
        y = root.winfo_rooty() + max(0, (root.winfo_height() - h) // 2)
        self.geometry(f'+{max(0, x)}+{max(0, y)}')
        try:
            self.grab_set()
        except tk.TclError:
            pass
        (focus or self).focus_set()
        return self

    def close(self):
        if self._typing_job is not None:
            self.after_cancel(self._typing_job)
            self._typing_job = None
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if self in self.app.boxes:
            self.app.boxes.remove(self)
        self.destroy()
        self.app.restore_focus()


class OptionTile(_Tile):
    """One chooser row, laid out like a card (D1 7.7); grows to fit."""

    kind = 'option'

    def __init__(self, master, app, box, option, width):
        self.option = option
        self.box = box
        f = app.fonts
        self.lines = []
        # The HV note names the path and the quantity, so it leads; the
        # warning shows when there is no note.
        note = option.get('hv_note') or option.get('warning')
        wrap = width - 40
        self.note = ac.fill(note) if note else ''
        self.note_lines = self._wrap(f.small, self.note, wrap)
        height = max(CARD_H, 78 + 18 * len(self.note_lines))
        super().__init__(master, app, width, height)
        self.redraw()

    @staticmethod
    def _wrap(font, text, width):
        out, line = [], ''
        for word in text.split():
            trial = f'{line} {word}'.strip()
            if line and font.measure(trial) > width:
                out.append(line)
                line = word
            else:
                line = trial
        if line:
            out.append(line)
        return out

    def redraw(self):
        self.delete('all')
        self.overflow = []
        f = self.app.fonts
        opt = self.option
        hv = opt['hv']
        state = self.app.state_of(opt)
        self.frame_and_focus(17)
        right = self.w - 12
        if hv == 'info':
            words, icon = STATE_CHIPS['info']
            left = right - chip_width(f, words, icon, False)
            draw_state_chip(self, f, 'info', left, 7)
        else:
            left = draw_class_chip(self, f, hv, right, 5)
            if state != ac.OPEN:
                words, icon = STATE_CHIPS[state]
                w = chip_width(f, words, icon, False)
                draw_state_chip(self, f, state, left - 8 - w, 7)
                left -= 8 + w
        self.create_text(20, 17, text=opt['title'], anchor='w', fill=uc.TEXT,
                         font=f.title, tags='title')
        self.fit('title', 20, left - 8, f.title, opt['title'])
        self.create_text(20, 40, text=opt['does'], anchor='w', fill=uc.TEXT,
                         font=f.body, tags='does')
        self.fit('does', 20, right, f.body, opt['does'])
        if opt.get('opens'):
            text = 'Opens: ' + opt['opens']
            self.create_text(20, 61, text=text, anchor='w',
                             fill=uc.TEXT_MUTED, font=f.body, tags='opens')
            self.fit('opens', 20, right, f.body, text)
        y = 80
        for i, line in enumerate(self.note_lines):
            if i == 0:
                draw_icon(self, 'warn', 20, y - 8, tags=('warn_icon',))
            self.create_text(42, y, text=line, anchor='w',
                             fill=uc.TEXT_ALERT, font=f.small, tags='note')
            y += 18


# ---- the application ---------------------------------------------------------

class AtlasApp:
    """The ATLAS home screen in `root`.

    platform: 'bench' or 'desk' (default: this PC's). layout: 'wide' or
    'narrow' (default: from the screen size). features: test-only override
    of atlas_catalog.FEATURES; the program itself never passes one.
    """

    def __init__(self, root, catalog=None, platform=None, layout=None,
                 features=None, catalog_path=None):
        self.root = root
        self.platform = platform or platform_key()
        self.features = features if features is not None else ac.FEATURES
        self.fonts = Fonts(root)
        self.boxes = []
        self.opened = []          # what an open would have started (tests)
        self.status_text = ''
        self.mode = 'sections'
        self._search_job = None
        self._last_focus = None
        self.last_result = None
        self.error = None
        self.cards = []           # CardTile, in focus order
        self.columns = []         # per column, the CardTiles top to bottom
        self.fast_tiles = []
        self.result_tiles = []
        self.chain_head = []
        root.title('ATLAS')
        self.layout = layout or self._pick_layout()
        try:
            self.catalog = catalog or ac.load(catalog_path)
        except ac.CatalogError as exc:
            self.catalog = None
            self.error = str(exc)
        self._build()

    # ---- state ------------------------------------------------------------
    def ctx(self):
        return {'platform': self.platform, 'features': self.features}

    def state_of(self, item):
        if item.get('hv') == 'info':
            return 'info'
        return ac.item_state(item, self.ctx())

    def fast_state(self, fast):
        card = self.catalog.item(fast['card'])
        if fast.get('option'):
            opt = self.catalog.item(fast['option'])
            if self.state_of(opt) == ac.OPEN:
                return ac.OPEN
            fb = fast.get('fallback_option')
            if fb:
                return self.state_of(self.catalog.item(fb))
            return self.state_of(opt)
        return self.state_of(card)

    def _pick_layout(self):
        if self.platform == 'bench':
            return 'wide'
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        return 'narrow' if sw < NARROW_W or sh < NARROW_H else 'wide'

    # ---- build ------------------------------------------------------------
    def _build(self):
        root = self.root
        if self.layout == 'wide':
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            w, h = min(SCREEN_W, sw), min(SCREEN_H, sh)
            root.geometry(f'{w}x{h}+0+0')
            if self.platform == 'bench':
                try:
                    root.attributes('-zoomed', True)
                except tk.TclError:
                    pass
        self.width = SCREEN_W if self.layout == 'wide' else None
        self._build_header()
        if self.catalog is None:
            self.strip = attach_strip(root, self)
            tk.Label(root, text=LOAD_FAILED.format(msg=self.error),
                     font=self.fonts.question, fg=uc.TEXT_ALERT,
                     wraplength=1600, justify='left', name='load_error').pack(
                side='top', anchor='w', padx=MARGIN, pady=40)
            return
        self._build_notices()
        self._build_question()
        if self.layout == 'wide':
            self._build_fast(root)
            self._build_headings()
        self.strip = attach_strip(root, self)
        self._build_status()
        self._build_card_area()
        self.show_sections()
        self._bind_keys()
        self.entry.focus_set()

    def _band(self, name, height):
        frame = tk.Frame(self.root, height=height, name=name)
        frame.pack(side='top', fill='x')
        frame.pack_propagate(False)
        return frame

    def _build_header(self):
        band = self._band('header', HEADER_H)
        f = self.fonts
        tk.Label(band, text='ATLAS', font=f.header, name='atlas').place(
            x=MARGIN, y=0)
        right = tk.Frame(band, name='right')
        word = ('Bench PC' if self.platform == 'bench'
                else 'Desk PC: no instrument control here')
        tk.Label(right, text=word, font=f.body, name='platform').pack(
            side='left', padx=(0, 12))
        tk.Label(right, text=f'v{version.__version__}, layout preview',
                 font=f.body, fg=uc.TEXT_MUTED, bd=1, relief='solid',
                 padx=6, name='version').pack(side='left')
        right.place(relx=1.0, x=-MARGIN, y=6, anchor='ne')
        line = self.catalog.header_line if self.catalog else ''
        tk.Label(band, text=line, font=f.body, fg=uc.TEXT_MUTED,
                 name='header_line').place(x=MARGIN, y=34)

    def _build_notices(self):
        notices = [PREVIEW_NOTICE]
        band = self._band('notices', NOTICE_H * min(2, len(notices)))
        for i, text in enumerate(notices[:2]):
            row = tk.Frame(band)
            c = tk.Canvas(row, width=18, height=18, highlightthickness=0)
            draw_icon(c, 'warn', 1, 1)
            c.pack(side='left', padx=(0, 8))
            tk.Label(row, text=text, fg=uc.TEXT_ALERT, font=self.fonts.body,
                     name='text').pack(side='left')
            row.place(x=MARGIN, y=i * NOTICE_H + 4)
        self.notices = notices

    def _build_question(self):
        f = self.fonts
        narrow = self.layout == 'narrow'
        band = self._band('question', QUESTION_H + (52 if narrow else 0))
        tk.Label(band, text=QUESTION, font=f.question, name='q').place(
            x=MARGIN, y=QUESTION_H // 2, anchor='w')
        holder = tk.Frame(band, width=ENTRY_W, height=ENTRY_H,
                          name='entry_holder')
        self.entry_var = tk.StringVar()
        self.entry = tk.Entry(holder, textvariable=self.entry_var,
                              font=f.entry, relief='flat', bd=0,
                              highlightthickness=2,
                              highlightbackground=uc.TEXT_MUTED,
                              highlightcolor=uc.TEXT, bg=CARD_BG,
                              name='search')
        self.entry.place(x=0, y=0, relwidth=1, relheight=1)
        self.placeholder = tk.Label(holder, text=PLACEHOLDER,
                                    fg=uc.TEXT_MUTED, bg=CARD_BG,
                                    font=f.body, name='placeholder')
        self.placeholder.place(x=10, rely=0.5, anchor='w')
        self.placeholder.bind('<Button-1>', lambda e: self.entry.focus_set())
        self.entry.bind('<FocusIn>', lambda e: self.entry.configure(
            highlightthickness=3))
        self.entry.bind('<FocusOut>', lambda e: self.entry.configure(
            highlightthickness=2))
        self.entry_var.trace_add('write', lambda *a: self._on_text())
        self.buttons = {}
        commands = {'clear': self.clear_search, 'manual': self.open_manual,
                    'wrong': self.open_something_wrong}
        if narrow:
            holder.place(x=MARGIN, y=QUESTION_H + 2, relwidth=1.0,
                         width=-2 * MARGIN, height=ENTRY_H)
            x = None
        for key, text, bx, bw in BUTTONS:
            b = tk.Button(band, text=text, font=f.body, command=commands[key],
                          name=f'btn_{key}')
            self.buttons[key] = b
            if narrow:
                continue
            b.place(x=bx, y=(QUESTION_H - ENTRY_H) // 2, width=bw,
                    height=ENTRY_H)
        if narrow:
            x = -MARGIN
            for key, text, bx, bw in reversed(BUTTONS):
                self.buttons[key].place(relx=1.0, x=x, y=(QUESTION_H -
                                        ENTRY_H) // 2, width=bw,
                                        height=ENTRY_H, anchor='ne')
                x -= bw + 16
        else:
            holder.place(x=ENTRY_X, y=(QUESTION_H - ENTRY_H) // 2)

    def _build_fast(self, parent, stacked=False):
        self.fast_tiles = []
        if stacked:
            for i, fp in enumerate(self.catalog.fast_paths):
                t = FastTile(parent, self, fp, i)
                t.pack(side='top', anchor='w', padx=MARGIN,
                       pady=(0 if i else 8, 12))
                self.fast_tiles.append(t)
            return
        band = self._band('fast', FAST_ROW_H)
        for i, fp in enumerate(self.catalog.fast_paths):
            t = FastTile(band, self, fp, i)
            t.place(x=FAST_X[i], y=(FAST_ROW_H - FAST_H) // 2)
            self.fast_tiles.append(t)

    def _heading(self, parent, title, x=None):
        frame = tk.Frame(parent, width=CARD_W, height=HEADINGS_H)
        frame.pack_propagate(False)
        tk.Label(frame, text=title, font=self.fonts.fast, anchor='w',
                 name='title').place(x=0, y=-2)
        tk.Frame(frame, height=2, bg=uc.TEXT_MUTED, name='rule').place(
            x=0, rely=1.0, y=-2, relwidth=1.0, height=2)
        return frame

    def _build_headings(self):
        band = self._band('headings', HEADINGS_H)
        self.heading_frames = []
        for i, sec in enumerate(self.catalog.sections):
            h = self._heading(band, sec['title'])
            h.place(x=COL_X[i], y=0)
            self.heading_frames.append(h)
        # Search mode replaces the three columns with one list (D1 7.6).
        self.results_heading = tk.Label(band, text=RESULTS_HEADING,
                                        font=self.fonts.fast, anchor='w',
                                        name='results')

    def _show_headings(self, sections):
        if self.layout != 'wide':
            return
        for i, h in enumerate(self.heading_frames):
            if sections:
                h.place(x=COL_X[i], y=0)
            else:
                h.place_forget()
        if sections:
            self.results_heading.place_forget()
        else:
            self.results_heading.place(x=MARGIN, y=-2)

    def _build_status(self):
        band = tk.Frame(self.root, height=STATUS_H, name='status')
        band.pack(side='bottom', fill='x')
        band.pack_propagate(False)
        self.status_label = tk.Label(band, text=KEY_HINT,
                                     font=self.fonts.small,
                                     fg=uc.TEXT_MUTED, anchor='w',
                                     name='message')
        self.status_label.place(x=MARGIN, rely=0.5, anchor='w')
        tk.Label(band, text=LAB_LINE, font=self.fonts.small,
                 fg=uc.TEXT_MUTED, name='lab').place(
            relx=1.0, x=-MARGIN, rely=0.5, anchor='e')

    def _build_card_area(self):
        area = tk.Frame(self.root, name='cards')
        area.pack(side='top', fill='both', expand=True)
        self.canvas = tk.Canvas(area, highlightthickness=0, bd=0,
                                name='canvas')
        self.vbar = tk.Scrollbar(area, orient='vertical',
                                 command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.inner = None
        self._inner_id = None
        self.canvas.bind('<Configure>', lambda e: self._sync_scroll())
        for seq in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self.root.bind_all(seq, self._on_wheel, add='+')

    def _new_inner(self):
        if self.inner is not None:
            self.inner.destroy()
        self.inner = tk.Frame(self.canvas, name='inner')
        self.canvas.delete('all')
        self._inner_id = self.canvas.create_window(0, 0, window=self.inner,
                                                   anchor='nw')
        self.inner.bind('<Configure>', lambda e: self._sync_scroll())
        self.canvas.yview_moveto(0)
        return self.inner

    def _sync_scroll(self):
        if self.inner is None:
            return
        self.canvas.configure(scrollregion=(0, 0, self.inner.winfo_reqwidth(),
                                            self.inner.winfo_reqheight()))
        need = self.inner.winfo_reqheight() > self.canvas.winfo_height() + 1
        shown = bool(self.vbar.winfo_ismapped())
        if need and not shown:
            self.vbar.pack(side='right', fill='y', before=self.canvas)
        elif not need and shown:
            self.vbar.pack_forget()

    def _on_wheel(self, event):
        if self.inner is None or not self.vbar.winfo_ismapped():
            return
        if str(event.widget.winfo_toplevel()) != str(self.root):
            return
        step = -1 if (getattr(event, 'num', 0) == 4 or event.delta > 0) else 1
        self.canvas.yview_scroll(step * 3, 'units')

    def see(self, widget):
        """Scroll the card area so `widget` is visible."""
        if self.inner is None or not self.vbar.winfo_ismapped():
            return
        try:
            top = widget.winfo_rooty() - self.inner.winfo_rooty()
        except tk.TclError:
            return
        total = max(1, self.inner.winfo_reqheight())
        view_h = self.canvas.winfo_height()
        y0, y1 = (v * total for v in self.canvas.yview())
        if top < y0:
            self.canvas.yview_moveto(top / total)
        elif top + widget.winfo_height() > y1:
            self.canvas.yview_moveto((top + widget.winfo_height() - view_h)
                                     / total)

    # ---- views ------------------------------------------------------------
    def show_sections(self):
        self.mode = 'sections'
        self._show_headings(True)
        inner = self._new_inner()
        self.cards, self.columns, self.result_tiles = [], [], []
        if self.layout == 'wide':
            inner.configure(width=SCREEN_W)
            height = 0
            for i, sec in enumerate(self.catalog.sections):
                col = tk.Frame(inner, name=f'col{i}')
                tiles = []
                for r, card in enumerate(self.catalog.section_cards(sec['id'])):
                    t = CardTile(col, self, card, sec['id'], i, r)
                    t.pack(side='top', pady=(0, CARD_GAP))
                    tiles.append(t)
                col.place(x=COL_X[i], y=0)
                self.columns.append(tiles)
                height = max(height, len(tiles) * (CARD_H + CARD_GAP))
            inner.configure(height=height)
        else:
            self._build_fast(inner, stacked=True)
            for i, sec in enumerate(self.catalog.sections):
                h = self._heading(inner, sec['title'])
                h.pack(side='top', anchor='w', padx=MARGIN, pady=(8, 8))
                tiles = []
                for r, card in enumerate(self.catalog.section_cards(sec['id'])):
                    t = CardTile(inner, self, card, sec['id'], 0, r)
                    t.pack(side='top', anchor='w', padx=MARGIN,
                           pady=(0, CARD_GAP))
                    tiles.append(t)
                self.columns.append(tiles)
            tk.Frame(inner, height=8).pack(side='top')
        self.cards = [t for col in self.columns for t in col]
        self._rebuild_chain()
        self._sync_scroll()

    def show_results(self, result):
        self.mode = 'search'
        self._show_headings(False)
        inner = self._new_inner()
        self.cards, self.columns, self.result_tiles = [], [], []
        width = ROW_W if self.layout == 'wide' else max(
            600, self.root.winfo_width() - 2 * MARGIN - 20)
        f = self.fonts
        if result.message and result.mode in ('or', 'scan_id', 'scan_problem',
                                              'scan_label'):
            tk.Label(inner, text=result.message, font=f.body_b if
                     result.mode == 'or' else f.title, anchor='w',
                     justify='left', wraplength=width,
                     name='message').pack(side='top', anchor='w',
                                          padx=MARGIN, pady=(0, 8))
        if result.mode == 'empty':
            self._build_empty(inner, width)
        for i, row in enumerate(result.rows):
            t = ResultTile(inner, self, row, i, width)
            t.pack(side='top', anchor='w', padx=MARGIN, pady=(0, CARD_GAP))
            self.result_tiles.append(t)
        self._rebuild_chain()
        self._sync_scroll()

    def _build_empty(self, inner, width):
        f = self.fonts
        query = ac.query_tokens(self.entry_var.get())
        shown = ' '.join(query)
        tk.Label(inner, text=f'Nothing matches "{shown}".', font=f.title,
                 anchor='w', name='empty_title').pack(
            side='top', anchor='w', padx=MARGIN, pady=(0, 6))
        lines = ac.EMPTY_LINES
        tk.Label(inner, text=lines[0], font=f.body, anchor='w').pack(
            side='top', anchor='w', padx=MARGIN)
        row = tk.Frame(inner, name='suggest')
        self.suggest_buttons = []
        for word in ac.EMPTY_SUGGESTIONS:
            b = tk.Button(row, text=word, font=f.body,
                          command=lambda w=word: self.entry_var.set(w))
            b.pack(side='left', padx=(0, 8))
            self.suggest_buttons.append(b)
        row.pack(side='top', anchor='w', padx=MARGIN, pady=8)
        wrong = tk.Frame(inner)
        c = tk.Canvas(wrong, width=18, height=18, highlightthickness=0)
        draw_icon(c, 'warn', 1, 1)
        c.pack(side='left', padx=(0, 6))
        tk.Label(wrong, text=lines[1], font=f.body, fg=uc.TEXT_ALERT).pack(
            side='left')
        b = tk.Button(wrong, text='Something is wrong', font=f.body,
                      command=self.open_something_wrong)
        b.pack(side='left', padx=12)
        self.suggest_buttons.append(b)
        wrong.pack(side='top', anchor='w', padx=MARGIN, pady=4)
        tk.Label(inner, text=lines[2], font=f.body, fg=uc.TEXT_MUTED).pack(
            side='top', anchor='w', padx=MARGIN, pady=4)

    # ---- focus chain (D1 7.5) -----------------------------------------------
    def _rebuild_chain(self):
        head = [self.entry] + [self.buttons[k] for k, *_ in BUTTONS]
        if self.mode == 'sections':
            body = self.fast_tiles + self.cards
        elif self.result_tiles:
            body = list(self.result_tiles)
        else:
            body = list(getattr(self, 'suggest_buttons', []))
        self.chain = head + body
        for w in self.chain:
            self._bind_chain_keys(w)

    def _bind_chain_keys(self, w):
        if getattr(w, '_atlas_bound', False):
            return
        w._atlas_bound = True
        w.bind('<Tab>', lambda e: self._step(e.widget, 1))
        for seq in ('<Shift-Tab>', '<ISO_Left_Tab>'):
            try:
                w.bind(seq, lambda e: self._step(e.widget, -1))
            except tk.TclError:
                pass
        if w is self.entry:
            return
        w.bind('<Return>', lambda e: self.activate(e.widget))
        w.bind('<KP_Enter>', lambda e: self.activate(e.widget))
        w.bind('<space>', lambda e: self.activate(e.widget))
        w.bind('<Key>', self._type_to_search, add='+')
        w.bind('<FocusIn>', lambda e: self._remember(e.widget), add='+')
        if isinstance(w, _Tile):
            for key, d in (('<Up>', 'up'), ('<Down>', 'down'),
                           ('<Left>', 'left'), ('<Right>', 'right'),
                           ('<Home>', 'home'), ('<End>', 'end')):
                w.bind(key, lambda e, d=d: self._arrow(e.widget, d))

    def _remember(self, widget):
        self._last_focus = widget
        if isinstance(widget, _Tile):
            self.see(widget)

    def next_in_chain(self, widget, delta):
        """The Tab (+1) or Shift+Tab (-1) stop after `widget` (D1 7.5)."""
        chain = [w for w in self.chain if w.winfo_exists()]
        if widget in chain:
            return chain[(chain.index(widget) + delta) % len(chain)]
        return chain[0]

    def _step(self, widget, delta):
        self.next_in_chain(widget, delta).focus_set()
        return 'break'

    def _type_to_search(self, event):
        ch = event.char
        if not ch or len(ch) != 1 or not ch.isprintable() or ch == ' ':
            return None
        if event.state & 0x0004:            # Control
            return None
        self.entry.focus_set()
        if ch != '/':
            self.entry.insert('end', ch)
        self.entry.icursor('end')
        return 'break'

    def arrow_target(self, widget, direction):
        """Where an arrow, Home or End moves from `widget` (D1 7.5), or None.

        Cards: Up and Down stay in the column, Up from the top goes to the
        fast path above it; Left and Right go to the same row of the next
        column, or its last card; Home and End go to the first and last
        card of the grid. The narrow layout is one column.
        """
        if self.mode == 'search':
            tiles = self.result_tiles
            if widget not in tiles:
                return None
            i = tiles.index(widget)
            if direction == 'home':
                return tiles[0]
            if direction == 'end':
                return tiles[-1]
            if direction in ('up', 'left'):
                return tiles[i - 1] if i else self.entry
            return tiles[min(i + 1, len(tiles) - 1)]
        if not self.cards:
            return None
        if direction == 'home':
            return self.cards[0]
        if direction == 'end':
            return self.cards[-1]
        wide = self.layout == 'wide'
        if isinstance(widget, FastTile):
            if direction == 'up':
                if not wide and widget.index == 1:
                    return self.fast_tiles[0]
                return self.entry
            if direction == 'down':
                if not wide:
                    return (self.fast_tiles[1] if widget.index == 0
                            else self.cards[0])
                return self.columns[2 if widget.index == 1 else 0][0]
            if wide:
                return self.fast_tiles[1 - widget.index]
            return None
        if not isinstance(widget, CardTile):
            return None
        if not wide:
            i = self.cards.index(widget)
            if direction in ('down', 'right'):
                return self.cards[min(i + 1, len(self.cards) - 1)]
            return self.cards[i - 1] if i else self.fast_tiles[-1]
        col = self.columns[widget.col]
        r = col.index(widget)
        if direction == 'down':
            return col[min(r + 1, len(col) - 1)]
        if direction == 'up':
            if r:
                return col[r - 1]
            return self.fast_tiles[1 if widget.col == 2 else 0]
        c = widget.col + (1 if direction == 'right' else -1)
        if 0 <= c < len(self.columns):
            other = self.columns[c]
            return other[min(r, len(other) - 1)]
        return None

    def _arrow(self, widget, direction):
        target = self.arrow_target(widget, direction)
        if target is not None:
            target.focus_set()
        return 'break'

    def restore_focus(self):
        w = self._last_focus
        try:
            if w is not None and w.winfo_exists():
                w.focus_set()
                return
        except tk.TclError:
            pass
        self.entry.focus_set()

    # ---- keys ---------------------------------------------------------------
    def _bind_keys(self):
        root, e = self.root, self.entry
        e.bind('<Return>', lambda ev: 'break')      # scanners send Enter
        e.bind('<KP_Enter>', lambda ev: 'break')
        e.bind('<Down>', self._entry_down)
        e.bind('<Escape>', self._entry_escape)
        root.bind('<Escape>', lambda ev: self._focus_entry())
        root.bind('<Control-f>', lambda ev: self._focus_entry())
        root.bind('<F1>', self._on_f1)
        for key, fp in (('r', 0), ('p', 1)):
            for seq in (f'<Alt-{key}>', f'<Alt-{key.upper()}>'):
                root.bind(seq, lambda ev, i=fp: self._fast(i))
        for seq in ('<Alt-b>', '<Alt-B>'):
            root.bind(seq, lambda ev: self.open_item(
                self.catalog.item('bench_status')))
        root.bind('<Control-q>', lambda ev: self.set_status(NO_CHECKOUT))
        root.protocol('WM_DELETE_WINDOW', self.shutdown)

    def shutdown(self):
        """Close ATLAS. Tools it started would keep running (D1 7.10)."""
        if self._search_job is not None:
            self.root.after_cancel(self._search_job)
            self._search_job = None
        for box in list(self.boxes):
            if box._typing_job is not None:
                box.after_cancel(box._typing_job)
                box._typing_job = None
        self.root.destroy()

    def _focus_entry(self):
        if self.root.focus_get() is not self.entry:
            self.entry.focus_set()
        return 'break'

    def _entry_down(self, event):
        if self.mode == 'search' and self.result_tiles:
            self.result_tiles[0].focus_set()
        elif self.mode == 'sections' and self.fast_tiles:
            self.fast_tiles[0].focus_set()
        return 'break'

    def _entry_escape(self, event):
        if self.entry_var.get():
            self.clear_search()
        return 'break'

    def _on_f1(self, event):
        w = self.root.focus_get()
        item = getattr(w, 'item', None)
        if isinstance(w, FastTile):
            item = self.catalog.item(w.fast['card'])
        self.open_manual(item)
        return 'break'

    def _fast(self, index):
        tile = self.fast_tiles[index]
        tile.focus_set()
        self.activate(tile)
        return 'break'

    # ---- search ---------------------------------------------------------------
    def _on_text(self):
        text = self.entry_var.get()
        if text:
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=10, rely=0.5, anchor='w')
        if self._search_job is not None:
            self.root.after_cancel(self._search_job)
        self._search_job = self.root.after(SEARCH_DELAY_MS, self.run_search)

    def run_search(self):
        if self._search_job is not None:
            self.root.after_cancel(self._search_job)
            self._search_job = None
        text = self.entry_var.get()
        result = ac.search(self.catalog, text)
        self.last_result = result
        if result.clear_entry:
            # A scan: its text is never shown. Clear first, then show the
            # message, so nothing of it stays on screen.
            self.entry_var.set('')
            if self._search_job is not None:
                self.root.after_cancel(self._search_job)
                self._search_job = None
            self.show_results(result)
            return result
        if result.mode == 'all':
            if self.mode != 'sections':
                self.show_sections()
            return result
        self.show_results(result)
        return result

    def clear_search(self):
        self.entry_var.set('')
        if self._search_job is not None:
            self.root.after_cancel(self._search_job)
            self._search_job = None
        if self.mode != 'sections':
            self.show_sections()
        self.entry.focus_set()

    # ---- opening (this slice: boxes and status lines only) ---------------------
    def set_status(self, text):
        self.status_text = text
        self.status_label.configure(text=text or KEY_HINT,
                                    font=self.fonts.body if text else
                                    self.fonts.small,
                                    fg=uc.TEXT if text else uc.TEXT_MUTED)
        return 'break'

    def activate(self, widget):
        """Enter, Space or a click on a tile or a home-screen button."""
        if isinstance(widget, OptionTile):
            return widget.box.pick(widget)
        if isinstance(widget, FastTile):
            self.open_fast(widget.fast)
        elif isinstance(widget, (CardTile, ResultTile)):
            self.open_item(widget.item)
        elif isinstance(widget, tk.Button):
            widget.invoke()
        return 'break'

    def open_fast(self, fast):
        if fast.get('option'):
            opt = self.catalog.item(fast['option'])
            if self.state_of(opt) != ac.OPEN and fast.get('fallback_option'):
                opt = self.catalog.item(fast['fallback_option'])
            return self.open_item(opt)
        return self.open_item(self.catalog.item(fast['card']))

    def open_item(self, item):
        state = self.state_of(item)
        target = item['target']
        kind = target['kind']
        if state == ac.NOT_ON_THIS_PC:
            return NotOnThisPcBox(self, item)
        if kind == 'info':
            return InfoBox(self, item)
        if kind == 'chooser':
            return ChooserBox(self, item)
        if state == ac.NOT_READY:
            return NotReadyBox(self, item)
        if kind == 'card':
            return self.open_item(self.catalog.item(target['card']))
        if kind == 'box' and target['box'] == 'something_wrong':
            return self.open_something_wrong()
        if kind == 'manual':
            return self.not_wired(item, manual_target(target['doc'],
                                                      target['anchor']))
        if kind == 'dm_tab' and target.get('before'):
            return StepBox(self, item)
        return self.not_wired(item)

    def not_wired(self, item, what=None):
        what = what or item.get('opens') or item['title']
        self.opened.append(item['id'])
        return self.set_status(NOT_WIRED.format(what=what))

    def open_manual(self, item=None):
        if item is not None and item.get('manual'):
            m = item['manual']
            what = manual_target(m['doc'], m['anchor'])
        else:
            what = manual_target('dm', 'atlas')
        return self.set_status(NOT_WIRED.format(what=what))

    def open_something_wrong(self):
        return SomethingWrongBox(self)

    def open_practice(self):
        practice = self.catalog.item('practice_sldea')
        if self.state_of(practice) == ac.OPEN:
            return self.open_item(practice)
        return self.open_item(self.catalog.item('practice'))


class NotReadyBox(Box):
    """State 3: the item's own not_ready text (D1 4.3)."""

    def __init__(self, app, item):
        nr = item.get('not_ready') or {
            'title': 'Not ready yet', 'lines': ['This is not built yet.']}
        super().__init__(app, nr['title'])
        self.heading(nr['title'])
        if item.get('hv_note'):
            self.line(f'{item["title"]}: {item["hv_note"]}',
                      color=uc.TEXT_ALERT, icon=True)
        for line in nr['lines']:
            self.line(ac.fill(line))
        first = None
        if item.get('hv') == 'hv':
            first = self.button(PRACTICE_BUTTON, self._practice)
        close = self.button('Close (Esc)', self.close)
        self.show(close)
        self.first = first

    def _practice(self):
        self.close()
        self.app.open_practice()


class NotOnThisPcBox(Box):
    """State 1: instrument control runs on the bench PC."""

    def __init__(self, app, item):
        super().__init__(app, 'Bench PC only')
        self.heading(item['title'])
        self.line(BENCH_ONLY_REASON)
        target = item.get('target', {})
        if target.get('kind') == 'dm_tab' and item.get('hv') not in (
                'hv', 'mixed'):
            self.button(EDIT_ONLY_BUTTON, lambda: (
                self.close(), app.not_wired(
                    item, f'{item["opens"]}, to edit settings only')))
        close = self.button('Close (Esc)', self.close)
        self.show(close)


class InfoBox(Box):
    """An info option: it explains and never opens anything."""

    def __init__(self, app, item):
        target = item['target']
        super().__init__(app, target['title'])
        self.heading(target['title'])
        for line in target['lines']:
            self.line(ac.fill(line))
        self.show(self.button('Close (Esc)', self.close))


class StepBox(Box):
    """A step before a target opens, such as unplugging the film (7.9)."""

    def __init__(self, app, item):
        step = app.catalog.step_boxes[item['target']['before']]
        super().__init__(app, step['title'])
        self.item = item
        self.heading(step['title'])
        for line in step['lines']:
            self.line(line)
        back = self.button(step['back'], self.close)
        self.button(step['go'], self._go)
        self.show(back)

    def _go(self):
        self.close()
        self.app.not_wired(self.item)


class SomethingWrongBox(Box):
    """What to do first, in order, Trek first (D1 7.10)."""

    def __init__(self, app):
        title = app.catalog.item('something_wrong')['title']
        super().__init__(app, title)
        self.heading(title)
        for line in strip_lines():
            self.line(line)
        self.line(ANYTHING_ELSE)
        self.line(CLOSE_NOT_A_STOP, color=uc.TEXT_ALERT, icon=True)
        self.show(self.button('Close (Esc)', self.close))


class ChooserBox(Box):
    """One row per option, like a card (D1 7.7). No default row."""

    def __init__(self, app, item):
        super().__init__(app, item['title'])
        self.item = item
        self.heading(item['title'])
        self.rows = []
        for opt in ac.options_of(item):
            t = OptionTile(self.body, app, self, opt, self.width - 48)
            t.pack(side='top', anchor='w', pady=(0, CARD_GAP))
            t.bind('<Return>', lambda e: self._enter(e.widget))
            t.bind('<KP_Enter>', lambda e: self._enter(e.widget))
            t.bind('<space>', lambda e: self.pick(e.widget))
            t.bind('<Up>', lambda e: self._move(e.widget, -1))
            t.bind('<Down>', lambda e: self._move(e.widget, 1))
            t.bind('<Button-1>', lambda e: (e.widget.focus_set(),
                                            self.pick(e.widget)))
            self.rows.append(t)
        self.button('Close (Esc)', self.close)
        first = next((r for r in self.rows
                      if app.state_of(r.option) == ac.OPEN
                      and r.option['hv'] != 'hv'), self.rows[0])
        self.show(first)

    def _move(self, widget, delta):
        i = self.rows.index(widget) + delta
        if 0 <= i < len(self.rows):
            self.rows[i].focus_set()
        return 'break'

    def _enter(self, widget):
        if not self.armed():
            return 'break'
        return self.pick(widget)

    def pick(self, widget):
        opt = widget.option
        self.close()
        self.app.open_item(opt)
        return 'break'


# ---- entry point ----------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='atlas.py', description='ATLAS home screen (layout preview).')
    parser.add_argument('--preview-platform', choices=('bench', 'desk'),
                        help='draw the screen as on a bench or a desk PC')
    parser.add_argument('--layout', choices=('wide', 'narrow'),
                        help='force the wide or the narrow layout')
    args = parser.parse_args(argv)
    root = tk.Tk()
    try:
        import tk_stall                    # log each freeze, locally (#397)
        tk_stall.watch(root, 'ATLAS')
    except Exception:                      # never let the logger stop ATLAS
        pass
    AtlasApp(root, platform=args.preview_platform, layout=args.layout)
    root.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
