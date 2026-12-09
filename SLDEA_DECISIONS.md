# SLDEA detection — handoff

State as of 2026-08-01, all merged to `main` and verified: **the code
side is complete.** Candidate-D tracing (#171–#173), singleton aux
windows (#176), the review-card fixes #178/#179, one settings path
(the Tune button removed — operator decision), calibration rounds 1–4
(47 operator labels, both campaigns), `accept_conf = 0.75` (FINAL for
this label set, validated in every stratum), the resting-refit, and
the research-facing error budget (`SLDEA_MEASUREMENT.md`, every term
measured, the 16 mm anchor closed by the laser-cut mask) are all
done. That was true of the DETECTION side and still is; the live
capture side has moved since (breakdown detection 2026-08-04, the
telemetry sidecar 2026-08-05). **`PROJECT_HANDOFF.md` holds the current
docket** — read it, not this line, for what is queued.

## The SLDEA tab records the film thickness, and the plot can put the nominal electric field on its x axis (2026-10-06)

**TL;DR:** the SLDEA tab has a "Film thickness (µm)" box under
Concentration, and a run writes it into setup.txt as `Film thickness: 50
um`. The plot window and the CLI gain a third x axis, `--x field`: the
nominal field E = V / t0 in V/µm, so devices on films of different
thickness can share one figure. A run with no thickness recorded is left
off the field axis by name, with how to add the line by hand, and each
figure's thicknesses are kept in its figspec (`#398`).

**Observation.**

- The plot's x axis was nominal kV or elapsed time. At one voltage, films
  of different thickness see different fields, so a kV figure cannot
  compare devices made on them. No run recorded a film thickness
  anywhere.
- Owner decisions (2026-10-06, in the issue): the thickness is measured
  with the film mounted and prestretched, so the entered value is t0 and
  no prestretch is asked for; one value per run, with no ± field; the
  nominal field only, the true field deferred; the axis unit is V/µm.
- The runner writes setup.txt with the locale codec, and every reader
  opens it as UTF-8 with errors='replace'. A micro sign in that file
  round-trips only under a UTF-8 locale. On a cp1252 Windows PC it is
  written as byte 0xB5 and read back as U+FFFD (checked here with the
  real worker, in a dry run), and Edge Review's Save then rewrites the
  file with the U+FFFD in it. On a cp932, cp936 or cp949 PC the write
  raises UnicodeEncodeError and the run stops before it starts. The file
  already writes `uA` rather than the micro-amp sign, and the runner's
  comments ask for ASCII so that this open cannot refuse a line.
- Films of different thickness DO share field levels, wherever
  V1/t1 = V2/t2: 0 V/µm for every pair, and every 20 V/µm for 25 and
  50 µm films on 0.5 kV steps. The first version of this entry said they
  shared none and refused exact pooling on that ground. The adversarial
  review of 2026-10-07 caught it before merge.
- The box took whatever Python's float() takes, which was more than the
  reader read back: `1_000`, fullwidth and Arabic-Indic digits, and `50.`.
  Such a value passed at Run and was then left off the field axis as
  unreadable (same review).
- On a kV or time figure nothing moves. Fifteen option sets (each mode on
  the kV and the time axis, pre/post with the mean, the aggregate exact
  and interpolated, groups with the runs hidden, strain %, log axes, the
  area x axis, merged legs, one panel) drew PNGs byte-identical to main
  `f69eade`'s engine, read out of git, and tidy CSVs identical apart from
  the two new columns, which are blank there. Measured again after the
  review fixes. The suite's own byte-identity test reads an older commit
  that this PC's clone does not have, so it skipped here.
- The plot window's x-axis row now asks for 304 px (219 before) at Tk's
  96 dpi. The controls column stays 407 px wide, because the run picker
  is still its widest member, so the window floor stays 767 x 420.

**Decision (this PR; Anatol merges).**

- **The SLDEA tab.** The box sits on row 5 under Concentration, blank by
  default and never greyed; "Trek inverts" moves down to row 6, after
  the device fields. Its tooltip says to measure the film mounted and
  prestretched. At Run it is checked the way the concentration is, in
  the same place, before the worker exists and so before anything drives
  the HV: a positive number, or a blank after a yes/no question whose
  default is No. The number must match the reader's own pattern
  (`_THICKNESS_NUMBER_RE`: ASCII digits, an optional point and an
  exponent), so whatever the plot could not read back is refused, with
  nothing started.
- **The usual range, 5 to 2000 µm.** A number outside it asks before the
  run starts, default No. Prestretched elastomer films are tens to
  hundreds of µm thick, inside it with room at both ends. The range spans
  a factor of 400, under 1000, so any thickness inside it typed in mm by
  mistake (0.05 for 50 µm) falls below 5, and any typed in nm falls above
  2000. A question and not a refusal: an unusual film is the operator's
  to run.
- **setup.txt.** The line goes in the device block, after the electrode
  and the concentration lines, in the concentration's three states: the
  value as typed with `um`, `(not specified)` when the operator declined,
  and no line at all from a caller that predates the box. `um` in ASCII
  departs from the issue's text, which wrote the micro sign, for the
  locale reasons above (owner decision 2026-10-07); the tab's label and
  the plot keep µm. Nothing else in the file moves.
- **Presets** store it as `thick_um`, a raw string like every box. A
  preset saved before the box existed loads it BLANK and says nothing.
  That is the one exception to the `#231` rule, under which an absent key
  leaves its box alone and is reported: a box left alone would carry the
  last film's thickness into a run on another film, and the run-start
  question never fires on a box that is filled in.
- **One reader,** `sldea_edge.film_thickness_of`, beside `electrode_of`
  and `ink_concentration_of` and with their three states.
  `sldea_profile.film_thickness_um` turns a recorded value into t0, with
  the box's number pattern. It reads `um`, and in a hand-edited line the
  micro sign, the Greek mu, the U+FFFD above and a bare number; it
  returns None for any other unit, never a guess.
- **The field axis is the kV axis rescaled per run.** A run's t0 is one
  number, so its field is its kV times 1000 / t0 (`run['x_scale']`).
  Pre/post, the mean line, an up/down run's legs, the breakdown X marks
  (they land at the breakdown field) and the aggregate's grid and cap all
  work on it through that factor. On the kV axis the factor is exactly
  1.0, which is why kV figures are unchanged to the byte. Power is still
  kV times the current; the field only moves points along x. `--vs-area`
  is refused beside it, as beside the time axis.
- **When t0 is read.** A figure takes each run's t0 from its options'
  `film_thickness` when that names the run, and from setup.txt otherwise,
  at every render. Export stores the t0 of every drawn run in the
  figspec, so `--from-spec` draws the same figure, to the byte, after a
  setup.txt edit, and says which number it drew when setup.txt now
  disagrees. A stored thickness that is not a positive number, or is too
  large for a float, is refused with the command line's error. The window
  keeps a spec's thicknesses only for a window opened from that spec, and
  never remembers them between sessions.
- **No thickness, no field.** A run with none is left off, and one
  warning names each such run with its reason (no line, declined, or a
  value that is not a thickness) and says to add `Film thickness: 50 um`
  to its setup.txt by hand. The plot tools never write setup.txt.
- **Aggregates.** Interpolated pooling works on the field grid and stops
  at the lowest breakdown field, quoted in V/µm. Exact-key pooling pools
  exact levels as it does on the kV axis, n per level, and is never
  refused (owner decision 2026-10-07). Where a pool mixes films of
  different thickness, a warning and a caption line say that two films
  share a field level only where V1/t1 = V2/t2, and how many of the
  pool's levels hold more than one thickness. On the suite's runs (0.5 kV
  steps, a breakdown at 3.5 kV) that is 4 of 7 for 25 and 50 µm films and
  1 of 13 for 47 and 50 µm. At the other levels n counts one film's runs,
  which n alone does not show. The count rather than "most levels": for films in a small integer
  ratio most levels can be shared.
- **Caption.** A field figure says that the field is nominal, V / t0,
  with t0 measured mounted and prestretched, and that it does not follow
  the film thinning as it expands. It names t0 when every run shares one.
  The kV figure's sentence is unchanged.
- **Tidy CSV.** Two columns after `elapsed_s`: `film_thickness_um` and
  `field_V_per_um`, filled on a field figure from the t0 it drew with and
  blank on every other figure, which reads no thickness.
- **Console.** On a field figure each run's line adds its t0, where the
  t0 came from, and the field of its first current-confirmed breakdown,
  E_b = V_b / t0.

**Not done here.** The true field (`#398` item 4): `FIELD_AXES` is where
a second field axis would go, but it varies with A / A0 at every snapshot,
so it cannot ride the per-run factor and needs its own branch. A
Thickness column in the run picker is left for later, since `#390`
reworks that table now. None of this is bench-verified yet: the box, the
questions and the setup.txt line on the Linux bench are a `#369` check.

**Corrected before merge, after the adversarial review (2026-10-07).**
Exact pooling across films is drawn and counted instead of refused; the
box and the reader share one number pattern; setup.txt writes `um`; the
range question is new; and a figspec thickness too large for a float is
refused instead of raising OverflowError.

## The plot caption is wrapped to the figure's width, so its first line stops running off the right edge (2026-10-06)

**TL;DR:** the first line of the area figure's caption was wider than the
figure, so every exported PNG lost its end: the band widths at 300 dpi,
and at 90 dpi part of the sentence saying the two area conventions differ
by 5.5 % and are never averaged. Every caption line is now wrapped at its
measured width, with indented continuation rows, and the caption strip
grows to hold them. A figure whose caption already fit, such as the
default current and power figures, is unchanged to the byte.

**Observation (main `0ffd1da`, the test suite's synthetic run).** The
first line is fixed text, the same on every run, so the synthetic run
shows what every figure showed. Right edge of the first line as a
fraction of the figure width, measured in pixels:

| Figure | First line | 90 dpi | 96 dpi | 300 dpi |
|---|---|---|---|---|
| default area | 280 characters | 1.24 | 1.16 | 1.12 |
| `--prepost` | 300 | 1.31 | 1.23 | 1.19 |
| `--aggregate`, or `--no-bands` | 248 | 1.09 | 1.02 | 0.98 |
| default current or power | 111 | 0.70 | 0.66 | 0.64 |

What the edge cut from the default figure's line:

- 300 dpi, the export default: the line ends "…never averaged), ban" and
  loses "ds ±2% machine / ±1% traced." (28 characters). The 2026-08-10
  entry saw the same cut on the corpus.
- 100 dpi, the plot window's figure: it ends "…never averaged" and loses
  "), bands ±2% machine / ±1% traced." (34 characters).
- 90 dpi: it ends "…differ +5.5% ar" and loses "ea, never averaged)" as
  well as the band widths (52 characters).

The 248-character line, which the 2026-08-10 entry took as the width that
fits and made `CAPTION_LINE_MAX`, fits only at 300 dpi. It lost "ged)." at
96 dpi and "ea, never averaged)." at 90.

The strain figure's second line (242 characters, carrying the "Strain
bands" sentence) ended at 0.991 of the width at 100 dpi and 1.002 at 96.
That is why `test_the_strain_caption_states_the_band_that_is_drawn`
failed on main: its 0.99 limit caught the same overflow, one line down.

**Decision (this PR; Anatol merges).**

- Every caption line wider than `CAPTION_FIT_FRAC` = 0.88 of the figure
  width is wrapped at spaces (`_place_caption`, `_wrap`). Widths come from
  the font's own metrics (`TextToPath`), so the wrap is the same in the
  window, in a PNG and in an SVG. Continuation rows are indented four
  spaces. Every word is kept; only a single word wider than a whole row is
  broken inside the word.
- 0.88, not the 0.90 the `#373` branch uses. Hinting draws a row wider
  than its metrics by a factor that depends on the dpi. Measured at every
  dpi from 50 to 159 and every 10th to 1200 (matplotlib 3.11.1): 0.989 at
  300, 1.014 at 100, 1.025 at 96, 1.094 at 90, and at worst 1.121 at 57
  and 1.119 at 88. At 0.90 a row of real caption text ended at 1.002 of the
  width at 88 dpi. At 0.88, over every row that the default, `--prepost`,
  `--no-bands`, strain, aggregate, time-axis, power and two grouped
  figures wrap to at 12.6, 9 and 6 in wide, no row ends past 0.998 at any
  of those dpis, past 0.978 from 72 dpi up, or past 0.959 from 90 up.
- A caption whose every line fits keeps the strip it had: 5 % of the
  height, or the per-line allowance under the aggregate, the time axis or
  a leg split. A wrapped caption takes the larger of that allowance
  counted on its rows and its measured top plus 0.012, capped at 0.85.
  The default area caption goes from 2 lines to 3 rows and its strip from
  0.05 to 0.10, so the panels lose 0.05 of the figure height (0.27 in of
  5.4 in).
- The window re-wraps on resize. `relayout` redoes the wrap and the strip
  at the new width and lands exactly where a full redraw lands: same rows,
  same layout rect, same axes positions. An engine test checks this, and
  the window's resize test now exercises it.

**The byte-identity claims, restated on purpose.** Two tests compare the
default figures with older engines read from git, byte for byte. Current
and power still match outright. The area figure cannot, because its axes
move with the strip. Its claim is now: the old engine's figure, with its
caption rows replaced by the new engine's wrapped rows and its layout
re-run above the new strip, matches the new PNG byte for byte, and the old
caption equals the new one's text before wrapping. So the words did not
change, only where the rows break and how much room they get.

**Not changed.** The caption's wording.

**Merged with `#373`'s grouping (#382), 2026-10-06.** That branch wrapped
the grouped lines with the same `_wrap` instead of cutting them at
`CAPTION_LINE_MAX`. The merge keeps one `_wrap` (the code was identical),
keeps 0.88, and folds `_place_group_caption` into `_place_caption`: a
grouped caption is held as a function of the width test, composes itself
for the width it finds, and always measures its strip. So a grouped
figure's first caption lines, which that branch left unwrapped, now wrap
too. `CAPTION_LINE_MAX` now cuts only a grouped line composed without a
width test.

### Follow-up (2026-10-07): the same caption rows from a faster wrap, a window-only cut, and the run legend out of the data (#391)

**TL;DR:** the six-group seeded figure now draws in 208 ms instead of 363
and re-lays out at a new width in 117 to 129 ms instead of 209 to 237,
and every caption row is the row it was before. In the plot window only,
a caption that would take more than 0.30 of the figure's height is cut,
and its last row says how many more rows the export carries. A run
legend that covers data moves below the panels when they can spare the
height, which costs a second layout pass; a legend that covers nothing
stays where it was, to the byte.

**Observation** (main `f69eade`, Gogojster, matplotlib 3.11.1; the
#380/#382 reviewer's seed of 12 runs in six concentration groups; every
trial a fresh process, so the width cache starts cold; medians of 5
trials with their ranges, measured while other test suites ran on the
same desktop).

- A grouped relayout at a width not seen before took 209 to 237 ms
  (medians at 10, 8, 7 and 6 in; single trials 199 to 318), and the draw
  363 ms (344 to 387). In one relayout at 8 in, 234 of 771 width lookups
  missed the cache, and the misses cost 153 ms of the 207 ms. By caller,
  in a second run at 8 in: 69 ms in the Members search's probes, 62 ms
  in the other grouped lines, 16 ms in the first Members wrap and 9 ms
  in the ungrouped lines. `_wrap` measured a row again after every word:
  13 to 29 exact measurements of a growing string a row (23 on average
  at 12.6 in, 18 at 8 in).
- In a small window the measured caption strip squeezed the panels. On
  the suite's synthetic runs the aggregate figure's strip took 0.50 of
  the height at 4.5 x 3.0 in and its panels 0.19; at 3.6 x 2.5 in the
  strip reached 0.84, tight_layout gave up and the axes overprinted the
  caption. The default figure's panels kept 0.44 and 0.23.
- On the reviewer's five-run seed (P3 at 2.5 and 1.5 mL, Invisicon 3900,
  carbon black and a run with no electrode line, one run per group), the
  run legend at `FIGSIZE` covered curves and markers of the left panel.
  So did the legends of the twelve-run seed (18 entries, 1.30 times the
  panel's height, over 0.75 of its area), of the same runs grouped by
  material (16 entries, 1.10, 0.67), of the seed under `--aggregate-only`
  (6 entries, 0.41, 0.32) and of the twelve runs as one ungrouped
  aggregate (13 entries, 0.66, 0.28). The legends of the default,
  `--prepost`, two-run aggregate and two-group figures the suite draws
  cover nothing.
- Seeded names carry ", ", so "A, 2.5 mL, B has one run" read as three
  groups.

**Decision** (owner, 2026-10-06: keep the pixels identical; cut the
caption in the window only; change only figures whose legend covers
data).

- **The wrap is steered by an estimate and decided by measurement.**
  `_caption_fitter` adds `fits.reach`: how many more words fit on the
  row, from each word's cached width plus one typical word gap. `_wrap`
  measures the row with that many words added in one exact test and
  takes them when it passes; a guess that fails is shortened one word at
  a time. Appending text never makes a row narrower, so the rows are
  exactly the word-by-word loop's. On the fixture the guess landed on
  every row's end, and a row costs about 2.5 exact tests.
- **The Members search keeps its bisection and its probes,** so it cuts
  where it always cut. Each probe is still answered by the exact width
  test, through the steered wrap, which stops counting once a row past
  `MEMBERS_MAX_ROWS` begins (`_wrap(limit=)`). A search that skipped or
  moved probes on an estimate could land elsewhere: a cut that ends on a
  comma is narrower than one that ends on "…", so whether a cut fits is
  not guaranteed to be monotone in its length.
- Tests compare the new wrap with a copy of the old one on every caption
  line of a default, an aggregate and a five-group seeded figure plus
  hand-made hard cases, and the new Members search with a copy of the
  old one over three sets of names (the twelve-run seed, forty long
  folder names in one group, and run names carrying ", " and "; ", a
  double space and a name too long for a row), at 13 widths from 3.1 to
  13.1 in, and again with an estimate that is wrong on purpose. A wrap
  that trusts the estimate fails them.
- Result, with the legend rule below switched off to isolate this: a
  grouped relayout at a new width takes 96 to 113 ms (medians) and the
  draw 152 ms; the twelve-run ungrouped aggregate 49 to 64 ms at a new
  width, against 52 to 97 ms on main.
- **The width cache's key holds the font,** the configured family and
  the font file it resolves to, as well as the text and the size. No
  pixel changes.
- **In the plot window only** (`window_figure`), a caption strip past
  `WINDOW_CAPTION_MAX` = 0.30 is cut: the window keeps the first rows and
  ends with "[Caption cut in this window: N more rows in the export.]".
  0.30 is the most the per-row allowance ever reserved before #380. The
  aggregate figure's panels then keep 0.40 of the height at 4.5 x 3.0 in
  and 0.33 at 3.6 x 2.5 in, with the caption clear of the axes. Exports
  draw into a figure of their own and are never cut; a test checks an
  export is byte-identical with the window's figure cut in the same
  process, and with the cap set to 0.05.
- **A run legend that covers data moves below the panels.** "Covers"
  means its frame, as laid out, overlaps a drawn line, a marker (by its
  radius), a band or a text on its axes. It then stands below the panels
  as a figure legend with as many columns as fit in 0.87 of the width
  (the caption's budget, for the same hinting reason: at 0.98 a legend
  ended at 1.02 of the width at 96 dpi), clear of the axes above and the
  caption below at every dpi from 50 to 158. It moves only when its strip
  is at most half its panel's height (`LEGEND_BELOW_MAX`). Without that
  limit, the 13-entry legend moved out of a 7 x 3.5 in window left the
  panels 0.15 of the height (0.45 with it in), and out of an export of
  that size it made tight_layout give up, so the axes overprinted the
  legend and the caption. In the window, once the caption had to be cut,
  the legend stays in its panel. A legend that covers nothing is only
  measured. With the legend below, the reviewer's seed keeps 0.35 of the
  height for its panels at `FIGSIZE`, and the twelve-run seed 0.23,
  where its legend had covered 0.75 of the left panel.
- The lone-run sentence joins its names with "; ".
- Run and group names are drawn with every "$" escaped, so matplotlib
  never reads a pair as mathtext and a wrap cannot split one. The tidy
  CSV and the figspec keep the names as recorded; a name with no "$"
  draws as before.

**Byte identity, checked.** Nineteen figures exported as 300 and 120 dpi
PNG and as SVG (57 files) match main `f69eade`'s engine byte for byte,
with the legend rule switched off, except the two whose caption lists
two or more lone-run groups; their caption text differs only in ", "
changed to "; ". With the rule on, the five figures whose legend moves
differ as well. The suite's byte-identity tests against older engines
pass; the default-figure one ran against `7e45ac1a`, because the base
it pins was renamed by a history rewrite (#399 re-pins it).

**What the legend rule costs.** A second tight_layout on every draw and
relayout of a figure whose legend moves, and a candidate legend built and
measured wherever a legend covers data but cannot move. The twelve-run
seed's relayout at a new width takes 117 to 129 ms with it (96 to 113
without) and 111 ms at a size already seen (67 without, 59 on main). The
twelve-run ungrouped aggregate, whose legend now moves too, re-lays out
SLOWER than on main: 86 to 100 ms at a new width, against 52 to 97 (49
to 64 with the rule off). A legend that covers nothing costs one overlap
test: 0.3 ms on the default figure (10 lines on the panel), 0.7 ms on
the two-run aggregate (22 lines), more as lines are added.

**Not changed.** Current and power figures keep their legend upper left
even where it covers the trace, as it does on the suite's own current
figure, whose byte-identity test must not move. The per-row allowance
and the three-row Members cap are unchanged; their alternatives are
measured in the pull request.

## Group by material: setup.txt seeds the plot groups, and a group mean's line style is its electrode material (2026-10-06)

**TL;DR:** the plot window can now fill its groups from each selected
run's `Compliant electrode:` line in one click, and split them further by
`Ink concentration:` with a second, indented button. Each group mean draws
in its material's line style, so the subgroups of one material share a
dash pattern and differ by color. The group palette grows from four Tol
colors to seven, and no two means on a figure ever share both color and
style. Figures with no recorded materials and four groups or fewer keep
the colors and styles they had (`#373`).

**Observation.**

- With the aggregate on, the window drew one mean over every selected run
  unless the operator typed each group by hand (`#313`). Comparing P3
  against Invisicon 3900 against Invisicon 3500 took one Assign per
  material.
- `Electrode family:` cannot be the key: `electrode_family()` puts
  P3-SWNT and both Invisicon inks in `cnt`, which is the one series this
  request asked to split. The material string is the key.
- `GROUP_COLORS` held four colors and the six-group concentration split
  (P3 at 2.5, 2.3 and 1.5 mL, Invisicon 3900, Invisicon 3500, carbon
  black) needs six. Past four, the old rule repeated a color with another
  line style, which would have put two P3 volumes in one color and given
  line style no meaning.
- Two group-caption lines and the Members line ran off the right edge
  once the group names became whole material names. Rendered at 100 dpi,
  a 248-character Members line ended at 1.04 of the figure width and lost
  its pointer to the tidy CSV. Group-caption text runs about 4 % wider
  per character than the anchor line `CAPTION_LINE_MAX` was measured on.
  Cutting the lines to fit was tried first and dropped real content: on
  the six-group concentration split the "AGGREGATE BY GROUP" and
  "Support" lines ended in "Carbon Solutions P3-S…" and lost the later
  groups.
- Hinting makes 7 pt caption text wider on screen than its font metrics,
  by an amount that depends on the dpi. Measured on the grouped lines at
  every dpi from 50 to 1200: drawn / measured = 0.987 at 300 dpi, 1.03 at
  96, 1.07 at 110, and 1.096 at worst (90 dpi).

**Decision** (owner, 2026-10-06, for the scope; the measurements are this
entry's).

- **The key** is the `Compliant electrode:` value, compared
  case-insensitively with whitespace collapsed. A group is named by the
  spelling most of its runs recorded; on a tie the dropdown spelling wins,
  then the first in sorted order. Free text stays free text. Two spellings
  of one material (`Invisicon 3900` against `nano-c Invisicon 3900`) stay
  apart until the operator moves runs between groups.
- **No material is kept, not dropped.** A run with no such line goes to
  `(no electrode recorded)`, a recorded `(not specified)` (or a blank
  value) to `(not specified)`. The two stay separate, per the 2026-08-12
  comment on `#268`.
- **The concentration split is a child button, and concentration is not
  part of the plain material key.** Each material splits by its
  normalized `Ink concentration:` value (`2.5 mL`, `2.5mL` and `2.50 mL`
  are one, labeled `<material>, 2.5 mL`). Materials whose line the runner
  omits by design (`concentration_applies()`: carbon black, eGaIn, the
  sprayed Invisicon inks) stay one group. An ink run with no line becomes
  `<material>, (no concentration recorded)`. Runs with no material,
  `(no electrode recorded)` and `(not specified)`, are never split by
  concentration, whatever volumes they carry (owner, 2026-10-06; pinned
  by a test).
- **A seed, not a mode.** Both buttons act on the selection only and
  produce ordinary groups. Assign, Ungroup selected and Clear all work on
  top, and the `#313` rule holds: the operator's grouping wins.
- **The material is fixed when a group is formed** (a seed, an Assign
  that creates the group, or a `--group` on the command line) and stored
  as `group_materials` in the options and the figspec. Nothing reads
  setup.txt at draw time, so `--from-spec` reproduces a figure byte for
  byte even after a run's setup.txt is edited (tested). Runs moved into an
  existing group take that group's material. That is what lets a move
  merge two spellings into one series (`#374`) instead of turning the
  group "mixed".
- **Line styles.** Every group whose runs share one material draws that
  material's style: solid, dashed, dash-dot, dotted, dash-dot-dot, then a
  long dash (`GROUP_STYLES`). A group with no single material takes a
  style no other group has. Colors go one per group in drawing order. A
  repeated color is moved to the next color still free on that style, so
  no two groups share both color and style. Each case past the palette
  prints a console note. With no materials, groups get styles in order,
  so four groups or fewer draw exactly the `#313` figure.
- **Palette.** `GROUP_COLORS` keeps the four Tol high-contrast colors in
  place and adds `#6699CC` (Tol medium-contrast), `#117733` and `#882255`
  (Tol muted). They were the best extension a search found over Tol's
  other qualitative schemes. No candidate was a `TOL_BRIGHT` run color,
  and each had at least 3:1 contrast on white (WCAG 2.1 SC 1.4.11). Worst
  pairwise CIEDE2000 over normal and Machado-2009 deutan / protan /
  tritan, measured with the repo's simulator (linear RGB,
  `tests/test_sldea_preview.py`), over the first N colors:

  | N | floor | worst pair |
  |---|---|---|
  | 2 | 31.54 | `#000000` / `#BB5566`, protan |
  | 3 | 26.02 | `#BB5566` / `#004488`, protan |
  | 4 | 21.22 | `#BB5566` / `#DDAA33`, tritan |
  | 5 | 21.22 | (unchanged) |
  | 6 | 11.61 | `#BB5566` / `#117733`, deutan |
  | 7 | 11.36 | `#004488` / `#882255`, protan |

  For comparison, `TOL_BRIGHT`'s own worst pair over its seven colors is
  8.62 by the same method. On a seeded figure the pairs near 11 are also
  two different dash patterns. The group-to-run separation stays a shape
  argument, as `#313` decided.
- **Legend.** On a grouped figure the handles are 5.5 em (44 pt) long and
  drawn at the mean's 2.2 pt width. The longest pattern period is 29.0 pt
  (dash-dot-dot), and a 16 pt default handle could not tell dash-dot from
  dash-dot-dot. An ungrouped figure keeps the default layout.
- **The band edge carries no dash.** The SEM band stays a borderless fill.
  The band rule is unchanged: SEM at n ≥ 2; at n = 1, no band and a
  caption. A dashed edge would add two thin patterned curves per group
  (twelve on the six-group figure), and an edge at band width reads as a
  run curve.
- **Captions are wrapped, never cut** (owner, 2026-10-06). The grouped
  caption gains one line saying what line style means whenever a drawn
  group carries a material. Every grouped line is wrapped at its measured
  width and keeps every word: rows end by `CAPTION_FIT_FRAC` = 0.90 of
  the figure by font metrics, so the worst measured dpi still ends by
  0.99, and continuation rows are indented. (0.88 since the caption-wrap
  entry above, which found a row fitted to 0.90 ending at 1.002 of the
  width at 88 dpi.) The caption strip grows to
  hold the rows, measured rather than capped at the old 0.30, so no row
  sits under the axes. The six-group campaign figure (twelve runs) wraps
  to 11 caption rows and takes 0.30 of the height; longer names or more
  groups now grow the strip instead of running under the axes. A resize
  in the window re-wraps and re-measures it (`relayout`). Members
  is the one line that may stop short: past three rows it ends with "…
  (full membership in the tidy CSV's group column)", and otherwise it
  ends by pointing at the same column. Tested at 90, 96, 110, 150 and
  300 dpi: no grouped text lost, nothing past the right edge, nothing
  over an axes. Ungrouped figures are untouched. `GROUP_NAME_MAX` goes
  from 40 to 64, because
  `Carbon Solutions P3-SWNT, (no concentration recorded)` is 55
  characters.
- **The CVD standard is linear RGB** (owner, 2026-10-06, on this source).
  The Machado matrices are applied to linear RGB, after decoding sRGB:
  - The model is built that way. Machado, Oliveira & Fernandes, "A
    Physiologically-based Model for Simulation of Color Vision
    Deficiency", IEEE TVCG 15(6):1291-1298, 2009, sec. 4.1, Eq. 8,
    obtains the RGB-to-opponent matrix by "projecting the spectral power
    distributions" of the RGB primaries onto the opponent-channel basis
    functions. That is linear in light. The paper does not name an
    encoding in words.
  - The reference implementations do it. colorspacious,
    `colorspacious/conversion.py`: `_CVD_forward` is registered on the
    edge `"sRGB1-linear+CVD"` ↔ `"sRGB1-linear"`, reached from
    `"sRGB1+CVD"` through `sRGB1_to_sRGB1_linear`. DaltonLens-Python,
    `daltonlens/simulate.py`: `Simulator.simulate_cvd` calls
    `convert.linearRGB_from_sRGB` before
    `Simulator_Machado2009._simulate_cvd_linear_rgb`.
  - The DaltonLens review (daltonlens.org, "Review of Open Source Color
    Blindness Simulations") notes the authors' own code may not have
    decoded sRGB when they tuned the model. That is about their
    implementation, not the model, and changes nothing here.

  `tests/test_sldea_preview.py` already measures this way. The `#313`
  palette table (29.23 / 22.05 / 18.70, and `TOL_BRIGHT`'s adjacent-pair
  floor of 18.00) was measured in gamma-encoded sRGB, which reproduces it
  to the last digit. The two disagree by up to about 19 % on one pair
  (26.02 linear against 22.05 gamma for `#BB5566` / `#004488`). By the
  linear standard `TOL_BRIGHT`'s adjacent-pair floor is 15.35. So
  `test_sldea_preview.py`'s asserted floor of 18 is stricter than its
  stated rationale. The threshold is kept, and only its docstring's
  citation is corrected.

**Found while measuring, not changed.** The first line of the ungrouped
caption ("Points = per-level pre/post snapshot pair…") runs off the right
edge on origin/main exactly as on this branch, measured on the same
runs. The 280-character default line ends at 1.12 to 1.24 of the figure
width (300 to 90 dpi). The 248-character line under the aggregate ends
at 0.98 to 1.09, inside only at 300 dpi. This is the defect the `#313`
entry recorded, now measured across dpi. It is left alone, because
ungrouped figures are out of scope here and a byte-identity test guards
them. (Fixed by the caption-wrap entry above, #380.)
`sldea_preview.py`'s module docstring said `sldea_plot.py` measures
`TOL_BRIGHT`'s adjacent-pair floor "the same way at 18.0", which is
false under the linear standard. #381 corrected it.

**Not verified.** Whether the NanoC (Invisicon) runs carry
`Compliant electrode:`. Checked read-only on 2026-10-06 from the analysis
PC, `Z:\robot_incubator\SLDEA_data` holds 21 run folders. None is an
Invisicon run. Only `13_backlight`, `13_backlight_2` (P3-SWNT, 0.5 mL) and
`SLDEA_20261001_151016` (`Meijo 1`) carry the line. That copy is **not**
the 2026-08-12 backfilled corpus: `P3_2_2.5mL_20260728` has no electrode
line and no `.bak-20260812-pre-electrode-backfill` sidecar. The seed was
exercised on synthetic runs and on scratch copies only. A bench check on
the real corpus is owed.

## The video is reviewed by exception: Save re-runs stale video edges, the accepted stills flag the frames, and a window walks them (2026-10-06)

**TL;DR:** the video pass used to run once, minutes after the run, before
anyone calibrated, and nothing ever read its output again. Now Edge
Review's Save re-runs it whenever its edges are out of date. Each frame is
checked against the run's accepted stills, which are frames of the same
stream. A new 🎞 **Video review…** window walks only the frames the
detector doubts or that disagree with the stills, and records accept /
reject decisions in `video_review.csv`. `data.csv` is never touched by it.

**Observation (13_backlight_2, 2026-10-05).**

- The post-run job finished the video pass at 20:47:29 and the operator
  saved the scale anchor at 20:51:20. The pass therefore ran with no scale
  and the baseline fit as it was then (refused): `video_edges.csv` has 438
  rows, every one flagged for review, none with an area.
- Nothing re-ran it, and no tool read `video_edges.csv`. The only way to
  look at a frame was `ffplay` and a guess at which ones mattered.

**Decision.**

- **Provenance.** The pass writes `video_edges.json` beside the CSV: the
  detection settings, the baseline fit, the area method, the scale anchor,
  stride and limit. `edges_stale` compares that record with the run as it
  is now and names each input that changed. The CSV is written to a
  `.part` file and renamed into place, so a failed pass leaves the old one
  whole.
- **Re-run after Save.** `save()` calls `sldea_video.after_save` after
  data.csv, the anchor and the stamp are written, since all three are
  inputs. When the edges are stale, a detached, low-priority
  `sldea_video.py RUN --after-save` measures every frame again and logs
  into `run.log`. A video still in local staging is not in the folder yet,
  and the post-run job detects before it moves the files, so the re-run
  cannot race it. Closing Edge Review does not stop the re-run.
- **Checkpoints.** Every data.csv row with an area is an accepted still.
  Its time is that of the stream frame it came from, read from `run.log`
  ("(frame t=…s)"), with the planned time as the fallback.
- **Flags** (`review_flags`). A frame is sent to a human when:
  - the detector doubts it (`needs_review`), or found no edge;
  - inside a landing bracketed by accepted stills, it reads more than
    `REVIEW_BAND_PCT` = 2 % outside their range. That is the top of the
    ±1–2 % budget in SLDEA_MEASUREMENT.md §1.1;
  - outside any landing, it is a one-frame spike, or the frame where a step
    of more than `REVIEW_JUMP_PCT` = 2 % lands. Per-frame repeatability is
    0.08–0.26 % SD (§2.1).

  Both the detector's confidence and agreement with the stills are needed
  to pass a frame.
- **Run-wide offset.** The video pass fits the baseline on the recorder's
  cvtColor decode, the stills on the PNG decode. On a low-contrast disc the
  two fits differ. `still_offset` measures the median video/still ratio at
  the stills' own times. The bands are scaled by it, and it is said in
  `run.log` and in the window. When it exceeds the band itself, the window
  warns to check the anchor and the baseline.
- **The window** (`sldea_video_review.py`, also runnable as
  `python sldea_video_review.py RUN`):
  - **Figure:** the area-against-time figure, with every series given its
    own marker shape as well as a Tol colour.
  - **Frame view:** the frame from `video.mkv`, cropped to the tracker's
    search window, with the detector's outline re-detected on demand. The
    re-detection uses the previous frame's method, so it reproduces the
    pass's own choice. It runs on a worker thread that holds no Tk object.
  - **Keys:** A / R / C, stretches with Shift, N / P between flagged
    frames.
  - **Decisions** go to `video_review.csv` with the area they judged. A
    decision about an area the detector no longer reports is dropped, and
    the drop is counted.
  - **On close,** `video_edges.png` is redrawn with the decisions.
- **Format unchanged: FFV1, lossless, full frame, 1 fps default.**
  Measured on real frames (decoded the way the recorder decodes them,
  OpenCV 4.13, this machine):

  | format | MB/frame, 13_backlight_2 | MB/frame, P3_2 | worst area error vs lossless (13_bl_2 / P3_2) |
  |---|---|---|---|
  | FFV1 (today) | 0.641 | 0.516 | 0 / 0 (bit-exact) |
  | FFV1, cropped to the search window, baseline outside | 0.459 | 0.380 | 0 % / **93 %** (the seam reads as edges) |
  | VP9 | 0.175 | 0.119 | 0.8 % / **11.8 %** |
  | MJPG | 0.067 | 0.055 | 0.8 % / **27.7 %** |
  | MPEG-4 part 2 | 0.025 | 0.020 | 1.3 % / **40.6 %** |

  - The real 13_backlight_2 recording is 280.4 MB for 438 frames, i.e.
    0.64 MB/frame, or about 2.3 GB an hour at 1 fps.
  - The zeroth-order entropy of the LOCO-I residual (sensor noise 1.7–2.1
    gray) is 0.58–0.69 MB/frame. FFV1's context model already beats it, so
    no lossless coder will do much better.
  - FFV1's `coder`/`context` options changed nothing through OpenCV.
  - This build has no H.264 (OpenH264 missing). AV1 took about 90 s for
    two frames.
  - The lossy formats look harmless at the median (0.13–0.52 %), but their
    worst frames on the wrinkle-mode P3 run are 12–41 % wrong. That
    confirms the 2026-09-23 reason for lossless.

**Evidence.**

- **Tests:**
  - `tests/test_sldea_video.py`: flags, checkpoints, the offset, the stamp
    and staleness, whole-or-nothing writes, the after-Save launcher and
    job, decisions, and the figure's series.
  - `tests/test_sldea_video_review.py` (new): navigation, decisions and
    reopen, stretches, the off-thread outline, a clean close, and the
    stale banner with its re-run.
  - `tests/test_sldea_edge_gui.py`: the button and the Save hook.
- **End to end** on a copy of 13_backlight_2:
  - **Setup:** a 438-frame FFV1 video built from its stills on the real
    `video_frames.csv` timing (281 MB, the original is 280.4 MB). The 60
    stills were detected and accepted as a Save would write them, with the
    baseline-fit retry of #365 merged locally.
  - **Staleness:** `edges_stale` said "the automatic baseline fit changed
    (none -> 405.2 px)".
  - **Re-run:** `--after-save` measured all 438 frames in 72–77 s, with
    2 frames flagged (frames 0 and 1, the detector's own doubt at 0 kV).
    The video read −1.19 % against the stills (p10 −1.54, p90 −0.80).
  - **Window:** opens in 0.9 s; outlines arrive in 0.4–0.6 s per frame.
- **Found on the way and fixed in #365:** the retry's fill rule read 59 %
  on the PNG and 51 % on the video decode of the same baseline. The
  retry's fill is now the ring's 25th percentile.

**Open.**

- On a backlit run like 13_backlight_2, the video pass measures only with
  #365 merged. Without it the baseline fit refuses, and every frame is
  flagged by the detector, as before.
- `test_sldea_video`'s FFV1 writer fails intermittently on Gogojster
  (Windows, OpenCV 4.13). About one process in five sees "Unknown C++
  exception" from `VideoWriter.write`, after which every write in that
  process fails, so a suite skips or fails in a cascade. It is the same on
  origin/main and has not been seen on the bench.
- BENCH_TEST §Q16 (re-run after Save) and §Q17 (the window) are owed, with
  §Q itself.

## The run video stays full-frame: a geometric crop changes what the edge detector measures (2026-10-06)

**TL;DR:** #377 proposed cropping the recorded video to one fixed box
around the device to cut storage. It is not adopted. The detector's
working scale, search window, foil mask and tracker reach are all defined
relative to the frame, so a cropped video is measured by a different
detector: on the real 13_backlight_2 recording the default 1080 x 1080 box
makes the baseline fit refuse, and every frame loses its area. A crop that
keeps detection exact would need a detector rework first and would save
at most 12-28 %.

**Observation (13_backlight_2 and P3_2, measured 2026-10-06, OpenCV 4.13,
Gogojster).**

- **Data.** 13_backlight_2: the real `video.mkv`, 438 frames. P3_2 has no
  video, so its 81 real stills stand in for one, decoded the way the
  recorder decodes video frames (`video_gray`, cvtColor). Detection
  follows `detect_video`: `candidates` against the run's own baseline
  still, the previous frame's method carried, `needs_review` per frame.
  A "true crop" cuts the baseline and the frame to the same box.
- **What the detector reads relative to the frame** (`sldea_edge.py` at
  0ffd1da):
  - Working scale: `DETECT_MAX_W` = 640, so detection runs at 1/3 on a
    1920-wide frame and at 0.593 on a 1080-wide crop. Every kernel fixed
    in working pixels changes physical size with it (the 3/7/21 px
    morphology and the area-under-80 cut in `_region_candidate`, the
    15 px rings, the texture erosion).
  - `roi_frac`: the central fraction of the frame. At 0.85 the window is
    x 144-1776, y 81-999 in full-frame pixels, 276 px wider on each side
    than a centered 1080 x 1080 box. It is a per-run setting, and the
    tuner can raise it to 1.0 (the whole frame) after the run.
  - `foil_mask`: thresholds texture energy at its 92nd percentile over
    the frame (floor 2.0) and keeps only components covering 0.5 % of the
    frame with at least 30 px of inscribed depth.
  - `_ratio_small`: its regularizer `c0` is the median baseline texture
    energy over the whole frame.
  - `baseline_disc`: the paper level is the window's median, the rays run
    0.55 x the window, the size gate is 0.06-0.85 x the window, and the
    retry seeds at the window center.
  - `_disc_rays`: rays run to `RAY_REACH` = 1.8 r0, and a ray that leaves
    the frame counts as blocked. On P3_2 (r0 = 289 px, center at y 567)
    that reach spans y 47-1087, the whole frame height.
- **Size and encode time** (13_backlight_2's real video re-encoded FFV1
  8-bit gray; the full re-encode matches the original's 0.64 MB/frame).
  Bytes per pixel are 0.305-0.309 in every box, so the file shrinks in
  proportion to the pixels kept: the background compresses like the
  device. The cropped files decode as bit-exact crops of the original.

  | box | pixels kept | MB/frame | of full | encode, ms/frame median (p90) |
  |---|---|---|---|---|
  | full 1920 x 1080 | 100 % | 0.641 | 100 % | 27.1 (30.5) |
  | 1080 x 1080, centered | 56.2 % | 0.356 | 55.4 % | 15.5 (17.5) |
  | 1632 x 920, the `roi_frac` 0.85 window (920, not 918: see the side observation) | 72.4 % | 0.459 | 71.6 % | 19.7 (22.1) |
  | 800 x 800 around the disc | 30.9 % | 0.196 | 30.6 % | 8.2 (9.7) |

  `BYTES_PER_PIXEL_EST` (0.47, from synthetic sigma 2.5 noise on
  2026-09-23) is 1.5 times the 0.31 this real scene needs.
- **Detection, 13_backlight_2** (full frame: baseline fit 405.2 px by the
  center-seeded retry, 156 ms/frame):
  - 1080 x 1080 true crop, at `roi_frac` 0.85 or 1.0: the baseline fit
    refuses (residual 7.6 % and 8.6 % of r, limit 6 %). All 438 frames
    lose their area and go to review; on the full frame 432 of them are
    confident.
  - Cause, verified: the foil mask. In the full frame the two strips form
    components 118 and 53 px deep. Inside the box their pieces are 27-28
    px deep, under the 30 px gate, so the crop's foil mask is empty (the
    full frame's covers 10.7 % of the frame). The threshold is at the 2.0
    floor in both, so the percentile is not the cause. Handed the
    full-frame mask, the crop fit succeeds at 408.0 px.
  - The same box gives the photometric fit no paper mask at all: with
    neither foil nor disc found, `_paper_mask` returns None and the fit
    runs on the plain window with the disc inside it, the condition the
    2026-07-28 Q1 restriction removed. The full frame has 1.199 Mpx of
    paper.
  - 1632 x 918 true crop (the window itself, `roi_frac` 1.0 on the crop):
    0 of 438 frames bit-exact, median +1.05 %, worst 1.83 %, 7 review
    verdicts flipped.
- **Detection, P3_2** (full frame: baseline fit 577.9 px, 167 ms/frame):
  - 1080 x 1080 true crop, `roi_frac` 0.85: 0 of 81 frames bit-exact,
    median |d| 0.22 %, p90 1.13 %, worst -54.75 % (5.00 kV post-ramp).
    4 frames are more than 2 % off and 14 review verdicts flip. Among the
    58 frames both passes call confident the worst is +3.30 % (4.50 kV
    post-ramp), outside `REVIEW_BAND_PCT`.
  - The same box at `roi_frac` 1.0: worst -68.5 %; 1632 x 918 at 1.0:
    worst -91.9 %; 1680 x 1080: worst 2.13 %, median |d| 0.50 %, still
    0 of 81 exact.
  - Paper for the photometric fit drops from 0.950 Mpx to 0.451 Mpx in
    the 1080 box at `roi_frac` 0.85 (0.734 Mpx at 1.0).
- **Proxy for a detector that keeps the full frame's geometry:** the box
  pasted into the baseline at full size, so the working scale, the window
  and every baseline statistic are the full frame's, and only the frame's
  pixels outside the box differ. This is the #366 reconstruction:
  - 1080 x 1080 box: worst -92.9 % on P3_2 (51 of 81 frames over 2 %),
    which reproduces #366's 93 %; worst 0.88 % on 13_backlight_2.
  - 1680 x 966 (the window plus 24 px): 438 of 438 exact on
    13_backlight_2, but only 6 of 81 on P3_2 (4 over 2 %, worst
    -41.5 %), because the tracker's rays reach past it.
  - 1680 x 1080: 81 of 81 exact on P3_2.

  So at default settings a box must hold at least the window, 72 % of
  the frame; on P3_2 it must also span the full height the rays reach,
  87.5 % of the frame. The region grows with the device and with
  `roi_frac`, and neither is known before the run.

**Decision.**

- Full-frame FFV1 stays: lossless, 8-bit gray, 1 fps default. The
  recorder, the stills and every reader are unchanged. #377 is closed as
  measured.
- A crop is a measurement-chain change, not a storage setting. A future
  one needs the detector reworked first, so it keeps the full frame's
  geometry on a cropped picture: working scale from the full width, the
  window in full-frame pixels, the foil mask and `c0` from the
  full-frame baseline still, rays stopped by the box instead of the
  frame. Even then the box must hold the window and the tracker's reach,
  at least 72 % of the frame and 87.5 % on P3_2, so it saves at most
  28 %, and 12.5 % on P3_2. It is chosen before the run, while
  `roi_frac` can be raised after it.
- The pasted-baseline reconstruction is exact only while everything the
  detector reads lies inside the box. A larger device or a later
  `roi_frac` change brings back #366's seam failure without warning. Not
  adopted either.
- Sensor-side windowing (v4l2 selection on the DFK) was out of scope and
  is unmeasured. It too would hand the detector a smaller frame.

**Side observation: FFV1 frame sizes on Windows (OpenCV 4.13, Gogojster).
NOT verified on the bench's Linux OpenCV.**

- At some even sizes, `VideoWriter.write` throws "Unknown C++ exception"
  on the first frame, every time: 1632 x 918 (3 of 3 processes),
  1632 x 916 and 1664 x 918. Nearby sizes work: 1632 x 920, 1630 x 918,
  1600 x 918, 1536 x 918, 1080 x 918, 1680 x 966.
- Odd sizes (1081 x 1080, 1083 x 1080, 1080 x 1081) write without error
  but do not read back lossless.
- `codec_available` probes 64 x 48 only, so it would catch neither. Today
  the recorder writes the camera's 1920 x 1080, which works on both
  counts. Any change of the recorded size needs the probe run at that
  exact size before HV starts.
- Whether this is related to the intermittent writer failure in
  `test_sldea_video` (#366, Open) is not known.

**Evidence.** Scratch scripts on copies of the two run folders, not kept:
run data never enters the repo. The re-encode wrote all four boxes from
one decode of `video.mkv` and timed each `write`. The detection loop
called `candidates` and `needs_review` exactly as `detect_video` does, on
the full frame and on each box in the same pass.

## The video codec is checked at the camera's own frame size before any HV, and frames reach FFmpeg laid out so it cannot read past them (2026-10-06)

**TL;DR:** the recorder's FFV1 check used a 64 x 48 frame, which passed
sizes the recorder cannot write. A video run now writes and reads back
a frame from the camera's own stream, at its real size, before the SG
output is switched on, and stops the run there if that fails. The "Unknown C++
exception" behind it, and behind `test_sldea_video`'s one-in-five
failure, is FFmpeg 4.4 reading 1 KB past the end of every gray frame.
Frames are now laid out so that read stays inside our own buffer.

**Observation (Gogojster, Windows, OpenCV 4.13.0 with its bundled FFmpeg
4.4, avcodec 58.134.100).** That is the `cv413` install pinned for the
SLDEA review and put on `PYTHONPATH` for the suites. The repo venv's own
OpenCV 5.0.0 (avcodec 61.19.100) does not reproduce the throw.

- Each size was written in a fresh process, 3 processes per size, with
  noise, flat and ramp frames:
  - 1632 x 918, 1632 x 916 and 1664 x 918 threw "Unknown C++ exception
    from OpenCV code" on the first write, 3 of 3. The file then held no
    frames (593 B).
  - 1632 x 920, 1630 x 918, 1600 x 918, 1080 x 1080 and 1920 x 1080 were
    bit-exact.
  - 1081 x 1080, 1083 x 1080, 1080 x 1081, 65 x 48 and 64 x 49 wrote
    without error but read back one column or row short, as 1080 x 1080,
    1082 x 1080, 1080 x 1080, 64 x 48 and 64 x 48.
- **The odd sizes are OpenCV's doing.** `cap_ffmpeg_impl.hpp` at tag 4.13.0
  says "we allow frames of odd width or height, but in this case we
  truncate the rightmost column/the bottom row", then `width &= -2;
  height &= -2;`.
- **The throw is a read past the frame.** A 1920 x 1080 gray frame was
  placed in front of an inaccessible page, with `slack` readable bytes
  between its last pixel and that page:

  | slack (B) | 0-32 | 33-1023 | 1024 and more |
  |---|---|---|---|
  | first write | ok | throws | ok |

  At 100 B of slack, widths that are multiples of 32 threw (64, 96, 128,
  1088, 1600, 1632, 1920) and the others did not (112, 1080, 1630).
- The sources explain the table:
  - OpenCV 4.13 copies a frame into its own buffer only when the row step
    is not a multiple of 32, or when the end lies within 32 B of a page
    boundary. Its comment reads "FFmpeg contains SIMD optimizations which
    can sometimes read data past the supplied input buffer". Otherwise it
    hands FFmpeg the caller's memory (`av_image_fill_arrays` on the
    frame). For FFV1 the codec format is the input's, so no conversion
    copies it first.
  - FFmpeg 4.4 flags GRAY8 as `FF_PSEUDOPAL`. `av_image_fill_pointers`
    puts the palette pointer width x height bytes after the first pixel,
    which is the end of a contiguous frame, and `av_image_copy` then
    copies `4*256` bytes from it. `avcodec_send_frame` reaches that
    copy through `av_frame_ref`, which duplicates a non-refcounted frame.
  - The read is 1024 B, OpenCV guards 32 B, and its own copy keeps only
    32 B spare. FFmpeg 5.0's `pixdesc.c` no longer has `FF_PSEUDOPAL`.
- **The flake is the same read.** `test_sldea_video` ran 25 times, five at
  a time, with `VideoWriter.write` wrapped. Before each write the wrapper
  predicted a fault from the frame's address and the readability of the
  page after it (`VirtualQuery`). 12 of 25 processes saw an exception.
  The test's frames are 64 x 48, 128 x 96 and 320 x 240, all multiples of
  32 wide, so they go in place:

  | write | ok | threw |
  |---|---|---|
  | in place, fault predicted | 0 | 115 |
  | in place, no fault predicted | 4407 | 0 |
  | copied by OpenCV first | 90 | 26 |

  Copied frames fault inside OpenCV's own buffer, which Python cannot
  see. The cascade of skips after the first exception was the same unlucky
  heap block coming back for the next 64 x 48 probe, not a poisoned
  process: 375 later writes in those processes were fine.
- The camera's 1920 x 1080 frame has always been written without error.
  A `cv2.cvtColor` gray frame of that size, allocated as the reader
  allocates it, ended 3008 B before a page boundary in 200 of 200
  allocations, clear of the 1024 B read. That is where the allocator
  happens to put it, not a property of the code.

**Decision.**

- **Check at the real size, with the real frame.** Once the stream has
  delivered a frame, and before the SG output is switched on,
  `VideoRecorder.check_codec` writes and reads back the newest one, plus
  a noise frame of its size, through `codec_available(frame=...)`. It
  adds no camera I/O, and it writes in the staging folder, on the disk
  the recording will use. A frame that throws or does not come back
  bit-exact, shape included, stops the run through the Abort flag. Then:
  - the SG is never switched on, and it is zeroed on the way out as
    always;
  - `run.log` and `setup.txt` (`Video outcome: NOT recorded: the codec
    check ... failed (...)`), the red status line and a box say why;
  - the words say "the video check failed" and give the reason, since a
    full staging disk fails it too, not only a size;
  - the box says to untick Record to run with snapshots only.

  The worker cannot ask whether to go on without the video, and the Run
  pre-flight's own codec question defaults to No, so the check stops the
  run rather than quietly dropping the video. A passing check logs `video:
  FFV1 checked at W x H, the stream's own size: lossless`. After that the
  writer records that size only. A stream reopened at another size in
  between is not recorded; the error is logged and the stills go on. The
  Run pre-flight's 64 x 48 probe stays: it is the question "is there an
  encoder at all", asked before anything starts.
- **Lay frames out so FFmpeg cannot fault.** `ffmpeg_safe` copies each
  frame into a reused buffer with a row stride that is a multiple of 32,
  and places the end of its last row mid-page with more than a page of
  buffer behind it. OpenCV therefore passes it in place, and the 1024 B
  read lands in our buffer. Pixels and decode are unchanged. The
  recorder, the probe and the test suite's own writer all use it. The
  copy is one memcpy per recorded frame, 2 MB at 1 fps.

**Verified (Gogojster, same build).**

- With the layout, 1632 x 918, 1632 x 916 and 1664 x 918 pass the probe
  (3 of 3 processes each), and the odd sizes are still refused, with the
  read-back size named. The probe takes 0.42-0.45 s at 1920 x 1080.
- Without the layout (the first commit alone), the probe refuses all
  three even sizes with the exception named. Either way none reaches HV.
- A child process puts an inaccessible page right behind the buffer: a
  raw frame throws, and the same frame through `ffmpeg_safe` writes and
  decodes bit-exactly (`test_a_frame_through_ffmpeg_safe_survives_where_a_raw_one_faults`).
  Under the repo venv's OpenCV 5.0 the raw frame does not fault, and the
  test reports a skip.
- `test_sldea_video` with the wrapped writer, 25 processes, five at a
  time: 0 of 7833 writes threw, against 141 before, and no test was
  skipped. That exposed a second, older flake. Three runs failed
  `test_the_last_still_gets_its_row_even_when_its_frame_never_comes`
  with WinError 145 "The directory is not empty". Its temporary folder
  was deleted while the detached post-run job was still moving the video
  in, and it had already failed 2 of 14 times on origin/main. The worker
  tests' driver now waits for the post-run job and its detached move
  before a test deletes its folder. The final code passed 25 of 25 runs
  at 45 of 45 tests, with 0 of 7809 writes throwing.

**Open.**

- **The bench is Linux, and there a read into an unmapped page is SIGSEGV,
  not an exception.** If the bench wheel's FFmpeg is 4.x, an unlucky frame
  would have killed the app mid-run with the SG output on, since closing
  the app does not switch it off. `ffmpeg_safe` removes that case. Which
  FFmpeg the bench wheel bundles is unchecked: `python sldea_video.py
  --selftest` now prints it (#369).
- Whether the bench's OpenCV crops odd sizes the same way is unverified.
  The source is shared, so it is expected to.
- **Owner question: should the other no-video starts stop too?** A run
  with no camera, or whose stream delivers nothing in 5 s, still goes on
  to HV without video and with one-shot stills, as before. Only a failed
  codec check stops the run. The reason given above (the worker cannot
  ask) applies to those two as well. The difference is the owner's
  request for this case only, not a measured one.

**Evidence.** Scratch scripts, not kept in the repo:
`ffv1_sizes.py` (sizes, fresh processes), `ffv1_guard.py` (slack sweep
and widths against a guard page), `ffv1_strided.py` (a row-strided view
reaches FFmpeg in place), `flake_probe.py` with `flake_tally2.py` (the
wrapped suite), `cam_slack.py` (where a 1080p frame ends). Sources read:
OpenCV `modules/videoio/src/cap_ffmpeg_impl.hpp` at 4.13.0; FFmpeg n4.4
`libavutil/imgutils.c`, `pixdesc.c`, `frame.c` and `libavcodec/encode.c`;
FFmpeg n5.0 `libavutil/pixdesc.c`.

### Follow-up (2026-10-06): setup.txt says how the video ended, the codec check gives up after 15 s, and a dead stream still does not stop the run (#392)

**TL;DR:** setup.txt said "recording started" even when the video then
stopped early or recorded nothing. A video run now ends setup.txt with a
`Video outcome (end):` line: the frames recorded, or NOT recorded, and
why the video stopped. The codec check gives up after 15 s and stops the
run before any HV, and the owner decided that a missing camera or a dead
stream at run start still does not stop the run.

**Observation.**

- `Video outcome:` was written once, before the staircase. A stream that
  stopped delivering mid-run, a stream reopened at a size the codec was
  not checked at, and an encoder that failed mid-run all ended the video
  early, and only `run.log` said so. An unplugged camera does not even
  set the recorder's error: the reader only tries to reopen the stream.
  A rule keyed on `rec.error` alone would miss that case.
- `check_codec` had no time limit. It runs at 0 V, before the SG output
  is switched on, so a hang there cannot leave HV on, but the tab would
  stay "running" with Abort waiting on it.
- How long the check takes (Gogojster, Core Ultra 9 285H, the pinned
  OpenCV 4.13.0 with avcodec 58.134.100; 3 fresh processes x 4 checks
  per size, the first check in each process included): 0.23-0.25 s at
  1920 x 1080, 0.54-0.58 s at 2448 x 2048 (the DFK's full sensor) and
  0.89-0.92 s at 3840 x 2160. The #379 work measured 0.31-0.45 s at
  1920 x 1080 and 1.2-1.3 s at 3840 x 2160 with the same build.
- A staging folder the probe cannot write in (missing, or a file) makes
  `VideoWriter.isOpened()` false, as a missing encoder does, and the
  reason said "this OpenCV build has no FFV1 encoder".
- The guard-page test counted any failed child as the fault (`rc != 0 or
  ...`). The real guard child, started from a folder without
  `sldea_video`, dies of a ModuleNotFoundError and passed that rule.

**Decision.**

- **The end line.** After `rec.stop()` in the worker's finally block, so
  after the SG is zeroed, setup.txt gets one line from
  `VideoRecorder.end_outcome()`:
  - `Video outcome (end): recorded N frames, a to b s on the run's
    clock` for a clean recording;
  - that line followed by `, then stopped: <why>` when the recorder's
    error or a dead stream ended the video early. A stream counts as
    dead when its newest frame was more than `STILL_MAX_AGE_S` (2 s) old
    as the recorder was stopped; the reader reads until then, so a live
    one never is;
  - `Video outcome (end): NOT recorded: <why>` when nothing was recorded;
  - the count so far, saying so, when `stop()` gave up on an encoder
    that was still writing. Dropped frames are counted;
  - `; the reader was inside a camera control call for N s at the end`
    instead of a dead stream, when `stop()` found the reader inside a
    control call that began while the stream was still live (review,
    2026-10-07). The reader runs those calls itself and reads no frame
    meanwhile: the 5 s refresh and each still's restamp,
    `webcam.apply_locked`, two `v4l2-ctl` runs per control with 10 s
    timeouts. The run.log summary gives the longest one, which BENCH_TEST
    Q18 reads off the DFK;
  - `; the camera stream dropped out for ~2 s or more and came back Nx`
    when a reopen was followed by frames (review, 2026-10-07). A reopen
    alone does not count: on the Bayer path it starts `v4l2-ctl` even
    with no camera attached, so `reopens` counts attempts.

  A clean recording gets its line too. Without it, no line would mean
  either "recorded well" or "the run never got this far" (the app closed
  during the shutdown), and no run before this change has one. The line
  is one line of ASCII, appended through the same locale-encoded open as
  the start line. A failure to write it goes to `run.log`, never out of
  the finally block.
- **The codec check gives up after 15 s** (`CODEC_CHECK_TIMEOUT_S`). The
  probe runs on a daemon thread, and a check given up on is a failed
  check: the run stops before HV through the existing codec-stop words,
  with the reason "was still running after 15 s, so it was given up on".
  15 s is 11 times the slowest 3840 x 2160 figure above and 33 times the
  slowest 1920 x 1080 one, and the bench's Bayer stream is at most 1920
  wide (`webcam.choose_size`). A false stop costs a re-run; the limit
  costs only the wait on a hang, at 0 V.
- **The thread that cannot be killed** holds no camera: the check probes
  a frame the reader already holds, and the worker stops the recorder as
  on any failed check, which closes the stream. It writes only its probe
  file in this run's staging folder, whose name no other run uses. The
  worker leaves that folder in place while the probe runs, because on a
  hung disk `rmdir` would hang the worker too. While the probe runs, the
  next run's check refuses at once and says to restart the app, instead
  of starting a second probe that could get stuck behind the first on a
  lock inside FFmpeg. The refusal ends when the probe returns.
- **Run's own pre-flight asks first** (review, 2026-10-07). It runs on
  the Tk thread before any worker exists, and its 64 x 48 probe and the
  `disk_usage` of the staging disk did not look at a stuck probe, so a
  second Run after a hang could freeze the whole window. Both now ask
  `codec_check_stuck()`. While a given-up probe still runs, the
  pre-flight skips both probes and asks the existing "Video unavailable
  ... Run WITHOUT video (snapshots only)?" question in the refusal's
  words. "Restart the app" may not clear a hung disk either: on Linux,
  Restart re-execs the process (`os.execv`), and an exec cannot finish
  while a thread is stuck in uninterruptible disk I/O. Not tried.
- **A writer that will not open** is now "could not open the FFV1 writer
  (encoder or disk)".
- **The guard-page test** counts only the fault: "Unknown C++ exception"
  from the write, or the child killed by SIGSEGV (returncode -11) or by
  STATUS_ACCESS_VIOLATION (0xC0000005), and only after the child printed
  that it was writing. Both codes were measured with a NULL read in a
  child (`faulthandler._read_null`): -11 under WSL Debian and 0xC0000005
  on Windows 11.
- **Owner decision (2026-10-06), answering the question above:** a dead
  stream or a missing camera at run start does NOT stop the run. The
  stills are the measurement, and setup.txt records the video outcome.
  Each case now has its line (corrected in review, 2026-10-07):
  - no camera attached: `webcam.resolve_camera` still returns a spec,
    the stream fails to open, and the existing branch writes its `Video
    outcome: NOT recorded` line saying the camera stream did not start;
  - a stream that delivers nothing in 5 s: the same line;
  - a camera setup that raised, leaving no spec: `Video outcome: NOT
    recorded: camera setup failed`, new here;
  - a run whose recorder started: the end line above.

  What stops a run at its baseline is separate (#348,
  `sldea_profile.baseline_stop_reason`): a flat baseline still, or no
  baseline frame at all when the pre-flight got one. The pre-flight
  override switches both off. The decision as passed on also said that a
  missing camera is stopped at the pre-flight baseline; that holds only
  when the pre-flight got a frame and no override was taken.

**Not verified.** Desk only (Gogojster, Windows 11). Neither the timeout
nor the pre-flight refusal has met a real hang, and the control-call
rule has not met a slow `v4l2-ctl`: the tests stand in fakes that block.
The bench lines are BENCH_TEST Q5, Q12, Q12b and Q18 (#369).

## The baseline disc fit retries from the window centre when it refuses, and judges that retry against the ring around the disc (2026-10-05)

**TL;DR:** on backlit run `13_backlight_2` the automatic baseline fit
refused, so no other frame of the run could be measured: the tracker needs
that fit, and the hand anchor only supplies the scale and the baseline's
A0. When the original fit refuses, a second trace now starts at the centre
of the search window and compares the disc with the ring just outside it
instead of the frame-wide median. Every fit the original trace made is
unchanged.

**Observation (13_backlight_2 baseline, measured 2026-10-05, OpenCV 4.13).**

- Rim step, outside minus inside: median 5.8 gray (2.7 %); 2.9-4.6 on the
  right half, about 10 on the left. Rise 10-90 % in 17 px: sharp, but
  shallow. Sensor noise about 2 gray, so noise is not the limit.
- Backlight across the search window: about 212 (dim right side) to 226
  (upper left). Frame-wide median 216; disc interior 213-215; the ring just
  outside the disc 219-220. The median sits between the disc and its own
  surround.
- The seed class (paper - 5 = 211) took 0 % of the disc, so the seed
  landed on the dim right side and 11 of 360 rays were usable (needs 40).
- Seeded on the disc instead, the ray stage traces it: 160 edge points,
  260° of arc, residual 1.5 % of r, circularity 0.96. The fill gate then
  fails at 6 % against paper - 4, and passes at 59 % against the ring's
  median - 4.
- Flat-fielding the frame first (subtracting a 488-648 px closing) does not
  rescue it: the disc stays about 4 levels below its surround, and 18 % of
  it reaches the seed class.
- Consequence: all 59 other rows were rejected "no reliable edge" (the
  diff and texture channels see nothing; the disc moves about 1 px in
  radius below 3 kV), and all 438 video frames were flagged.

**Decision.**

- `_baseline_disc_uncached` runs the original trace unchanged. Only when it
  refuses does a retry run, seeded at the window centre, with the fill
  judged against the ring from 1.15 r to 1.5 r around the fitted circle
  (foil and glint excluded): the share of the interior darker than that
  ring's 25th percentile. Every other gate is shared.
- Why a percentile and not a margin under the ring's median (2026-10-06,
  found by the video review's end-to-end check): with a fixed 4-level
  margin the fill read 59 % on the baseline PNG and 51 % on the video
  pass's cvtColor decode of the same file, which differ by at most one gray
  level (0.5 on average). That is either side of the 55 % gate, so the
  video pass refused the baseline the stills fitted. The ring's own
  percentile moves with the picture: 0.90-0.96 on both decodes of both
  0 kV frames. A circle with no darker disc under it reads about 25 % by
  construction.
- The result's `seed` key says which trace produced it
  (`DISC_SEED_DARK` / `DISC_SEED_CENTRE`); `paper_lum` is the surround
  level (the ring's median on the retry), so the calibration display
  stretches between the disc and the surround the fit used.
- A refusal always states the original trace's reason. The retry starts at
  a fixed point whatever the frame holds, so its own refusal describes
  that point: on a blank frame it read "covers only 40° of arc" where the
  original's "nothing dark enough to seed on" is the useful sentence.
- Not seeded from the hand anchor's centre: the calibration dialog runs the
  fit before any anchor exists, and threading the anchor through every
  caller of the cached fit would let two callers see different reference
  discs.
- The arc gate's sentence now states the 130° it applies (13 of 36
  ten-degree sectors), not 120°. On `SLDEA_20260806_151857` it read
  "covers only 120° (needs ≥ 120°)". The gate itself is unchanged.

**Evidence (local corpus copy on Gogojster: 14 runs, plus `13_backlight`,
`13_backlight_2` and Wonjin's run 13; Edge Review's pipeline replayed before
and after by `sldea_batch_eval.py`).**

- The 10 baselines the original trace fits are identical: diameter, centre,
  conf, fill, arc, residual, edge count and paper level.
- Two new fits, both checked by eye on the frame: `13_backlight_2` at
  407 px, and `P3_7_2.3mL_20260729` at 541 px (refused before, 18 rays).
- The other 7 still refuse, including the blank 2026-10-01 frame and the
  saturated 2026-08-05 frames: the retry does not invent a disc on them.
- Frame by frame, 17 runs replay identically (status, method, area, conf).
  `13_backlight_2`: 60 rejected became 60 auto-accepted (tracker conf
  0.81-0.86). `P3_7`: 48 rejected and 33 review became 31 auto and 50
  review. Its outlines follow the visible edge on the frames checked; its
  3.0 kV landing loses 8 % of area between the two snapshots, about 57 s
  apart at constant voltage, which is visible in the frames rather than a
  tracking artefact. The local copy holds no reviewed P3_7 areas: compare
  against the campaign scorecard on big-electronic-box before using them.
- Synthetic backlit scene (`_backlit_scene` in the tests): the original
  trace refuses (1-4 rays usable on origin/main), the retry fits 199.3 px
  against a true 200 px, and the same scene with no disc still refuses.
  Rounded down, up, or shifted half a level either way (the two decodes'
  difference), it still fits within a pixel; the fixed-margin rule fails
  that test at fill 0.65.
- The percentile rule changes no corpus decision: the 10 original fits
  are bit-identical, the same two runs newly fit at the same diameters,
  and the per-frame replay of both is identical frame for frame.
- `test_electrode_mask_255_only_costs_a_flat_synthetic_strip` documented
  the bright painted strip as a refusal. The retry now fits it at 199.8 px
  against a true 200 px. Its invariant, never a wrong diameter, is kept and
  is now asserted as the correct diameter.

**Open.**

- On `13_backlight_2` the automatic fit (407 px) is 4.3 % smaller than the
  hand anchor (425 px): the hand circle sits at the outer foot of the
  17 px rim ramp, the fit at its steepest point. The anchor guard will
  flag it. Recalibrating in verify mode puts the scale, A0 and every frame
  on one edge definition.
- The disc's contrast on that frame is still small (about 6 gray levels,
  3-5 on its right half). The fit now passes with room (fill 0.92, conf
  0.78), but a more uniform backlight is the capture-side fix.
- The video pass ran before calibration, so `13_backlight_2`'s
  `video_edges.csv` is empty. Since the video review entry above, the
  next Save of that run in Edge Review re-runs it with this fit.

## A run records the camera state it was shot under, and the camera adjustments search the scene instead of the lock (2026-10-07)

**TL;DR:** setup.txt now records the camera state a run stamps: every
locked control with its value, the red and blue balance, the device, its
pixel format and the picture size. The Webcam tab's new Auto-set camera
runs gain, exposure, white balance and lock in one press. It, Stabilize and
Auto-WB once now shoot each trial picture under the trial's own values;
they used to shoot every trial under the lock, so with a lock in place
their searches said nothing about the scene.

**Observation (2026-10-07, from the code; the model numbers are from
`tests/test_webcam_autoset.py` and `tests/test_camera_controls.py`).**

- The camera block of setup.txt was one line, "exposure N, gain N, WB off
  (manual)". It named neither the red and blue balance the run stamps nor
  any other locked control (brightness among them), and it read the same
  when exposure and gain were the built-in fallbacks 6 and 60.
- `webcam.oneshot_rgb` stamps the lock onto the camera before every grab.
  Stabilize wrote a trial exposure and gain 0, then grabbed, and the grab
  put the locked exposure and gain back; Auto-WB once did the same with the
  red and blue balance. A lock is restored at every start, so on the bench
  every trial picture was the locked one. The quickstart already told
  operators to skip Stabilize for this reason.
- The exposure search judged the mean of all three channels, which the red
  and blue balance change. In the camera model with the bench's stale
  balance (red 204, blue 104; the bench read red 204 on 2026-07-24), the
  search stopped at exposure 64 with a mean of 167, and balancing the white
  afterwards left that picture at a mean of 128, well under mid-gray.

**Decision (owner, 2026-10-07: Auto-set redoes the white balance every
time, and setup.txt records as much as possible).**

1. **Auto-set camera** pins gain at its floor (0), finds the exposure for a
   mid-gray picture, balances the white by gray world on the scene in view,
   then locks and saves everything, in that order, because each step
   depends on the one before. A step that fails stops the sequence, names
   the step, and leaves the previous lock and the boxes as they were. The
   boxes and the lock come out equal, so the run (which takes the boxes)
   and the preview (which shows the lock) see the same picture. 🔒 Apply
   & Lock sits beside the exposure and gain boxes (owner, 2026-10-08),
   because a value typed there and left unlocked splits the boxes from
   the lock again.
2. **Every trial picture is shot under its own controls**
   (`oneshot_rgb(..., controls=...)`), and the lock changes only at the
   last step. Stabilize and Auto-WB once use the same two searches
   (`webcam.find_exposure`, `webcam.balance_gray_world`): one exposure
   search with one target for Stabilize and Auto-set (owner,
   2026-10-08), so the two can never pick different exposures.
3. **The exposure search judges the green channel**, which red and blue
   balance do not touch. The exposure it finds holds once the white is
   balanced, when the three means are equal: in the model, exposure 80 with
   or without the stale balance.
4. **setup.txt's camera block** keeps its summary as the line under
   `--- Camera ---`, because Edge Review's run health quotes that line,
   and adds `Camera device:`, `Camera pixel format:`, `Camera frame size:`
   and `Camera controls:` lines (every control of the run's lock, as
   `name=value`). It is built on the Tk thread from what the app already
   holds: the lock the run stamps (`sldea_run_lock`) and the camera the
   pre-flight resolved. There is no camera I/O on the run path. A run
   whose pre-flight did not run writes "(not known: ...)", never an earlier
   run's camera, and fallback values are named as built-in defaults.

**Not verified on the bench.** How long Auto-set takes on the DFK, whether
its three steps converge on a real backlit scene, and whether the green
channel picks the exposures the whole mean picked on the gray scenes on
file. The checks are listed in #369.

## No camera call waits without a limit, and a killed app takes its v4l2-ctl with it (2026-11-03)

**TL;DR:** when the DFK stops sending frames, the app no longer freezes:
the Webcam preview shows NO FRAME, the SLDEA video recorder reopens the
stream, and no camera call can hang a window. Before, the preview hung
the window until someone killed it, and the `v4l2-ctl` left behind kept
the camera from every user. Every `v4l2-ctl` now dies with the app that
started it.

**Observation (bench, 2026-11-03).**

- An SLDEA run (`38disk_Breakdown_10kV_0p25kVstep`, robotincubator) lost
  the scope at 2 kV (`[Errno 19]` from 15:38:45) and the camera by its
  end (`NO FRAME` at 15:43:11). Its run.log stops after the shadow line,
  and the PC was rebooted at about 15:47.
- After the reboot the DFK logged `uvcvideo 2-4.3:1.4: Non-zero status
  (-71) in video completion handler` from 15:47:36. A reboot does not
  power-cycle the camera.
- robotincubator's `tk_stall.log` names the freezes: 25.8 s and 20.8 s
  at startup in `_v4l2 -> subprocess.run` (each call waited out its
  10 s), then a freeze that never ended (STALLING, no STALL after it) in
  `_cam_preview_tick -> read_rgb -> V4L2BayerCamera.read ->
  _read_exactly -> stdout.read`. `select()` had seen part of a frame,
  and the read then waited for the rest, which the camera never sent.
- The app was killed. Its `v4l2-ctl ... --stream-to=-` lived on under
  robotincubator's `systemd --user`. When the camera dropped at 15:56:22,
  the kernel's disconnect hung in `uvc_disconnect -> uvc_queue_release`
  waiting on it (hung-task traces every 2 min), `/dev/video0` went away,
  and `lsusb` blocked reading the camera's `product`. The camera came back
  the moment that process was killed (16:12:18).
- CPython's `subprocess.run(timeout=)` kills the child at the timeout and
  then calls `process.wait()` with no limit, so a "10 s" call against a
  child stuck in the kernel never returns.

**Decision.**

- `V4L2BayerCamera.read(timeout)` waits at most `READ_WAIT_S` (0.5 s)
  for bytes, plus `DRAIN_MAX_S` (0.05 s) to finish a frame that has started
  arriving, keeps a partial frame buffered for the next read so the stream
  never shifts, and once the stream has been silent for `STALL_S` (2 s)
  stops waiting for bytes that are not there. The preview tick reads with `CAM_PREVIEW_READ_WAIT_S` (0.03 s).
  `close()` is bounded at ~1.5 s (SIGTERM, SIGKILL, then a reaper thread).
- Every `v4l2-ctl` call goes through `_run_bounded`: kill-and-wait is
  bounded, and a device whose call timed out is held off for
  `UNRESPONSIVE_HOLD_S` (30 s). In that time its control calls and one-shot
  grabs fail at once instead of each waiting 10-45 s. The Webcam tab's
  Refresh lifts the hold. A held camera raises `CameraUnresponsive` from
  `bayer_format`/`resolve_camera` instead of reading as "not Bayer", so a
  run started during a hold stops at its camera pre-flight rather than
  resolving the DFK as an OpenCV webcam that cannot open it. A run's
  one-shot NO FRAME line says the camera is not answering.
- The preview's once-a-second re-stamp of the lock runs on a daemon
  thread, one at a time, and stops before its next control once the
  preview stops (`stamp_controls(keep_going=)`). Control writes take one
  lock (`_CONTROL_LOCK`), so a capture or run that stamps its own values
  after the preview stops always has the last write.
- Every `v4l2-ctl` runs under `setpriv --pdeathsig KILL` (Linux, when
  setpriv exists), so it dies with the thread that started it.

**What it changes in a run.** A recorder whose stream goes silent without
EOF now reopens it. Before, its reader waited in the read until `stop()`,
so the video ended there. Bench, same SIGSTOP 3 s into a recording: old
code never reopened in 15 s, recorded nothing after 2.0 s, and `stop()`
took 5.06 s; new code reopened after 5.0 s, kept recording, and `stop()`
took 0.01 s. Once one control call on the camera has timed out, a
one-shot still logs NO FRAME at once for up to 30 s instead of holding
the run thread up to 45 s. Nothing on the SG, Trek, scope or watchdog
path changed.

**Evidence (bench, DFK 37BUX250, 2026-11-03).** `bench/test_webcam_stall.py`
passed every check (BENCH_TEST §U). A silent stream's reads give up by
0.551 s, then return at once. Frames resume after SIGCONT, still aligned
(correlation 0.979 with the frame before the stall). A stopped stream
closes in under 0.01 s. A parent killed with SIGKILL takes its stream with
it. Through the real Webcam tab code (Xvfb, no instruments), a stopped
stream gave NO FRAME with the longest Tk update at 42 ms, and killing that
process left no `v4l2-ctl`. A preview read costs the Tk thread 8 ms on
average, old and new. `tests/test_webcam_bounded_io.py` covers the bounds
with no camera, including a child that cannot die, a stream that comes
back by itself after 3 s (no reopen), and a held camera.

**Adversarial review (2026-11-03, before the PR).** It confirmed two
defects in the first version, both fixed above and covered by tests. (1)
A held camera read as "not Bayer", which resolved the DFK as an OpenCV
webcam. (2) A resumed stream's frame was assembled one pipe-full per read,
which counted failures until the recorder force-reopened a stream that had
come back on its own (any dropout over ~2.4 s). It also flagged that the
background re-stamp could land one stale write after a capture's stamp
(now serialized) and two stale comments in `sldea_video.py`.

**PR review (2026-11-03).** Timed and Stepped capture resolve the camera
on the Tk thread with no handler, so on a held camera the new
`CameraUnresponsive` stopped the preview and ended the click in a
traceback with no message. Both now show the reason in a box, start no
worker, and the preview comes back once (`tests/test_webcam_autostart.py`).
The stream-read cases in `tests/test_webcam_bounded_io.py` skip on
Windows, where `select()` takes sockets only; they run on Linux.

**Residuals and follow-ups.**

- Opening the preview still makes its `v4l2-ctl` calls on the Tk thread.
  On a dead camera the first one costs up to 10 s; the hold makes the rest
  return at once. Moving the open to a worker would end that, and would let
  Start Preview reopen a stream that is alive but silent (today it keeps
  that stream; a replug ends it, and the next start reopens).
- setpriv arms the death signal just before it execs `v4l2-ctl`. An app
  that dies in that sub-millisecond window still leaves an orphan.
- The streaming call's `--set-fmt-video` puts the DFK back at about
  160-170 fps whatever `--set-parm` asked for (README quirks). It is not
  wrong, but it is not the rate the code asks for.
- Why the scope and then the camera dropped off USB during a 10 kV
  breakdown run, on different hubs, is unknown. The PC's journal is not
  persistent, so the kernel log of that boot is gone.

## The camera pre-flight shoots under the run's own lock, and says when the Webcam tab's fields and lock disagree (2026-10-05)

**TL;DR:** on run `13_backlight` the pre-flight picture looked fine and
every run frame came out blown out. The pre-flight was shot at the Webcam
tab's locked exposure, the run at the panel's exposure field, and the two
differed. The pre-flight now shoots under exactly the lock the run holds,
and names the difference when the fields and the lock disagree. A stale
settings file could also bring an old exposure back into the panel; the
newer of the two settings files now wins.

**Observation (run `13_backlight`, 2026-10-05, measured from its files).**

- `setup.txt`: exposure 20 (2 ms), gain 0, the same values as front-lit
  run 13 two hours earlier.
- All 60 frames, from the warm-up on, are 57-66 % saturated (mean
  226-227). The exposure was wrong from the first grab, not drifting.
- The operator saw a reasonable picture in the Webcam preview and in the
  pre-flight dialog.
- In the code: `_sldea_worker` overrides the tab's lock with the panel's
  `cam_exposure`/`cam_gain` for every grab, while `_sldea_preflight`
  wrote those values and then grabbed through `oneshot_rgb`, which
  re-stamps the tab's LOCK before the shutter. The preview runs on the
  lock as well. A good pre-flight and a blown-out run at exposure 20
  therefore mean the lock held a different exposure from the field.
- How the field and the lock came apart on the bench is not established.
  One mechanism the code allows: `save_camera_settings` writes the
  fallback file when the primary is unwritable, but
  `load_camera_settings` read the primary first, so a stale primary
  refilled the panel (and the restored lock) on every rebuild.

**Decision.**

- One definition, `sldea_run_lock`, builds the lock both the pre-flight
  and the run hold. The pre-flight's grab happens under it, and the tab's
  own lock is restored afterwards (also when the grab raises).
- `sldea_lock_mismatch` names a field-vs-lock difference in the dialog
  and in run.log. The run keeps using the fields, as before; the change
  is that the pre-flight now shows what that looks like.
- `load_camera_settings` reads the newer of the two files first.
- Not new camera I/O: the pre-flight writes the same four controls the
  run writes seconds later, through the same `apply_locked`. Still to be
  seen on the bench: with fields and lock different, the dialog's picture
  matches the run's frames.

## A run can record lossless video beside its snapshots, and detect edges on every frame afterwards (2026-09-23) — NOT bench-verified yet (BENCH_TEST §Q)

**TL;DR:** tick 🎥 **Record** on the SLDEA tab and the run also records a
lossless grey video (`video.mkv`, FFV1, 1–2 fps suggested, ~1 MB a
frame). Each frame's time and commanded kV go in `video_frames.csv`. The
snapshots are still taken on schedule, so `data.csv` and every tool that
reads it are unchanged. Afterwards, `sldea_video.py RUN` (or the tab's
checkbox) runs Edge Review's own detector on every frame. **Desk-tested
only; it must pass BENCH_TEST §Q before it merges.**

**Rebased onto main 2026-10-05** (written 2026-09-23, never pushed until
then, so it sits above newer entries). Three things changed in the
merge, none of them in the recording itself:

- `#354` made readings logged as read, with "Trek inverts" flipping the
  control only, and removed `_sldea_capture`'s `vsign`. The branch passed
  `vsign=trek_sign`; that argument is gone, so the video run logs kV and
  µA the way every other run now does.
- `#334`'s start gate runs before the video pre-flight; both still come
  before any HV question.
- The two items `#334` left owed for this merge are now in the gate: with
  Record ticked, an other-channel Webcam sweep is **refused** rather than
  asked about (the recording holds the camera for the whole run, so it
  would be the recording that fails), and a previous run's recorder that
  is still closing holds off the next ▶ Run, as it already held off the
  Webcam tab. Both pinned in `tests/test_sldea_interlock.py`.
- The adversarial review of the rebase found the last still of a video
  run could be **dropped**: the loop ends 0.3 s after the staircase while
  a stream still waits up to 1.5 s for its frame, so a final pre-ramp
  with no frame in time got no `data.csv` row at all. Every still left
  pending on a run that reached its end now gets one last look at the
  stream and then its row, with the frame or as NO FRAME. The Trek is not
  held at its last level any longer for it; the cost is one scope read
  per pending still before the zeroing. Pinned in
  `tests/test_sldea_video.py`, which fails without it ("3/4 frames").

**Observation → decision.**

- *Asked for* (operator): video instead of, or beside, the snapshots, and
  edge detection on all its frames. *Decided with the operator:* video
  **beside** the snapshots, since the stills survive a recorder failure
  and every downstream tool keeps working. The video is **lossless at
  1–2 fps** because it is for measurement: compression smears the fine
  texture the wrinkle channel reads.
- *Measured* (this machine, OpenCV 5.0; the bench's 4.13 is §Q1):
  - FFV1 8-bit grey is 0.97 MB per 1080p frame at the sensor's σ ≈ 2.5,
    40–50 ms to encode, and **bit-exact** on decode. So ~2.5 GB for a
    43-minute run at 1 fps.
  - HuffYUV was larger and **not** bit-exact through OpenCV; MJPG is 14×
    smaller but lossy. Both were rejected.
- *Observed, and fixed on the way:* every still was a one-shot grab on
  the thread that runs the watchdog and the ramp. Each grab re-stamped
  every locked control through `v4l2-ctl` (two calls per control, 10 s
  timeouts) and then streamed with a 45 s timeout, once retried. A
  wedged camera could therefore hold the HV loop, and Abort, for
  minutes.
  - In a video run, the recorder's own threads own the camera, and the
    loop only takes a copy of the newest frame (lock + copy). That
    includes the breakdown frame on a watchdog trip.
  - A stills-only run is unchanged. Moving it onto the same stream is
    the obvious next step, but it changes the stills path for every run
    and wants its own bench check.
- *Decided:*
  - **Before any HV:** the recorder starts before the SG output goes on.
    If the stream delivers nothing in 5 s, the run falls back to
    one-shot stills rather than losing them.
  - **At the end:** the recorder stops (bounded) only after the SG is
    zeroed and `data.csv` is closed.
  - **Staging:** the file is written to local disk during the run (the
    share has measured multi-second stalls) and moved into the run
    folder by a separate thread afterwards. The move logs straight into
    that run's `run.log`, because a new run may already own
    `_sldea_log`.
  - **Before HV is offered:** the tab refuses to start a video run
    without an FFV1 encoder or local disk space for the estimate. It
    offers a snapshots-only run instead, before any HV question.
- *Decided:* all-frames detection runs **after** the run, as a separate
  program, never during it: ~0.2 s a frame would contend with the HV
  loop.
  - It runs the stills' own path: `se.candidates` against the run's
    baseline still, with the saved settings and the frame-to-frame
    method bonus in time order.
  - Scale comes from the saved anchor, else the baseline-disc fit.
  - There is no review queue at thousands of frames. Every row carries
    `conf` and `needs_review` instead, in `video_edges.csv`, and never in
    `data.csv`.
  - *Measured:* `imread`'s grey decode and `cvtColor` round differently
    (up to 1 level on half the pixels). The baseline still is therefore
    converted the way the video frames are, so reference and frames
    share one conversion.
- *Observed, and fixed:* nothing stopped the Webcam tab from opening the
  camera, or rewriting its locked exposure, in the middle of a run. A
  preview made the run's stills log NO FRAME, and Apply & Lock changed
  exposure mid-run. Refused now during any SLDEA run, with the reason,
  like a LIVE-owned SG channel.
- *Adversarial review* (required for the HV runner, CLAUDE.md), same
  day. **Verdict:** no path where the SG is zeroed later or not at all.
  The zeroing is untouched and still first, and a video run removes
  camera waits from the HV thread. It found five things to fix before a
  bench visit, all fixed and each pinned by a test:
  - **F1** A stream that dies mid-run was never reopened, so every
    remaining still was lost. It is now reopened with backoff.
  - **F2** Stills off the stream missed the per-still gain stamp
    one-shot grabs get. A full restamp is now requested ~0.6 s before
    each still, on the reader thread, and the frame read straight after
    any stamp stall is discarded, since it may have been buffered during
    it.
  - **F3** A still could come from a frame captured up to 2 s *before*
    its scheduled moment. It now takes only a frame captured after both
    the stamp and the schedule. It retries on later ticks, never
    blocking, and logs NO FRAME after 1.5 s. The frame's own time goes
    into the notes, the telemetry event and run.log.
  - **F4** The encoder could wait forever when its stop signal was
    dropped behind a stalled disk. It now exits by itself.
  - **F7** Telemetry now closes before the video's up-to-10 s stop, and
    the tab release is in an outer `finally`.
- *Also fixed from the review:*
  - Frames after the staircase are no longer recorded under its planned
    kV (**F5**).
  - An Abort during camera startup no longer switches the SG on (**F8**).
  - A slow open finishing after `stop()` no longer orphans the stream
    (**F9**).
  - `setup.txt` records the video *outcome* (**F11**).
  - The move copies to `.part` then renames, is throttled, and runs as a
    detached `sldea_video.py --finalize` that survives closing the app.
    Detection runs on the local copy first (**F6/F12**).
  - A LIVE start asks while a previous run's video is still copying to
    the share (**F6**).
  - "Read camera", which rewrites the lock, is guarded too (**P2**).
- *Filed, not fixed here:*
  - **P1** A stepped sweep started before a run keeps driving the SG
    mid-run. This is pre-existing and has its own task.
  - **F16 (design note)** An hour of native FFmpeg encoding and
    debayering now runs in the process that supervises the HV, so a
    native crash would leave the SG at its last offset with no watchdog.
    That is the same exposure the live preview's debayer always had, but
    for longer. Moving capture into a child process is the fix if the
    bench ever shows a crash.
- *Open:*
  - BENCH_TEST §Q, the whole of it, now including the LIVE step with
    the Trek HV disabled (**Q14**), which a DRY run cannot exercise.
  - The long-stream gain check (**Q13**).
  - Whether the bench's OpenCV wheel has FFV1 at all (**Q1**).
  - Whether `--set-parm` actually sets the stream rate (**Q11**,
    review F15).

## Up/down runs are drawn leg by leg, and the plot gains an elapsed-time axis (2026-09-23)

**TL;DR:** in the plot window an "Up/down (hysteresis)" run was averaged
into one point per kV, so the loop it was recorded to show disappeared —
and "pre/post separately" kept only the falling leg. Such runs are now
drawn leg by leg by default (▲ rising, ▼ falling, small arrows in the
direction of travel), and a new x axis, elapsed time, unrolls any run.
Single-sweep figures are byte-identical to before; `--merge-legs
--no-arrows` restores the old up/down figure exactly.

**Rebased onto main 2026-10-05** (written 2026-09-23, never pushed until
then, so it sits above newer entries). Main had since fixed the strain-%
band (2026-10-02 entry): `_series` takes the panel's units. The leg and
time-axis paths written here now pass them too; without that, a strain-%
up/down plot drew a zero-width band at rest, which
`test_updown_legs_and_the_time_axis_draw_the_strain_band_in_strain_points`
pins. The `--strain-pct` flag registration in this branch's first commit
had already reached main another way, so only its double-click fix and its
flag source-scan test remain.

**Observation → decision.**

- *Observed* (operator report, then read in the code): `levels()` keyed
  every row by `round(kV, 3)`. A level's rising and falling visits were
  therefore averaged into its `mean`, and `--prepost`'s `post`/`pre`
  slots were simply overwritten by whichever leg came last — the rising
  leg never reached the figure. Current/power already drew in CSV order,
  but retraced the way up in one colour with nothing to tell the legs
  apart.
- The data carries no direction field and needs none: CSV order is time
  order. `sweep_legs` derives, per row, the **landing** (a landing's
  post-/pre-ramp pair share one), the **leg** (direction of the ramp INTO
  the landing; a same-kV landing where two up/down cycles meet takes the
  ramp OUT of it) and the **cycle**.
- *Decision* (operator's choice): leg split and arrows ON by default. Only
  a run whose voltage ever FELL (`multi_leg`) is affected, so every
  existing single-sweep figure is unchanged — proven byte for byte in all
  three modes against `78315cc`, the commit this was cut from, and
  `--merge-legs --no-arrows` reproduces the old up/down figure byte for
  byte too.
- *Decision:* the cross-run aggregate takes an up/down run's **first
  rising leg**, and the caption and a warning say so. Averaging a device's
  rising and falling visits is the blending this entry removes; the first
  rise is the leg every single-sweep run in the pool also has.
- Arrows are never drawn on a line sorted by kV (every arrow would point
  right whatever the data did) — only on leg-split paths, a few per leg,
  placed in the axis' own scaled space so they sit on the line on a log
  axis too.
- The x axis stays **nominal kV by default** (the 2026-08-04 decision
  above stands). `--x time` is an option: minutes since the run started,
  from `t_planned_s` (the run's own monotonic clock) or else the
  wall-clock timestamps — never both within one run. It refuses
  `--prepost`/`--mean`/`--aggregate` (they pool by kV) and `--vs-area`
  (the other x switch); the window greys and neutralises them instead.
- The tidy CSV gains three DATA columns for every figure: `elapsed_s`,
  `leg`, `cycle`.
- Found in passing and fixed: `sldea_plot.py RUN --strain-pct` was
  rejected by the parser (never registered in `_BOOL_FLAGS`); on the
  strain-% panel a double-click resolved against A/A₀ coordinates and
  opened the wrong frame.
- Found in passing, **not** changed here: Edge Review's `reconcile_pairs`
  still pools same-kV frames across legs and repeats, with a tolerance
  that grows with the visit count (filed as its own task). And the plot
  suite's byte-identity test pins `_BASE_SHA = d11b01ad…`, which is not in
  `main`'s history — on an ordinary clone it prints "skipped" and counts
  as a pass, so that guard has not been running; the new leg tests pin
  `78315cc` instead, which every clone has.

## The N-sigma breakdown rule runs in shadow on every LIVE run, beside the fixed watchdog (2026-10-08)

**TL;DR:** A second breakdown rule now runs on every LIVE run whose
monitor reads run. It trips, in its own record only, when the current sits
5 sigma or 20 µA (whichever is larger) from where this run's current has
been, for 2 reads in a row (`#219`). It acts on nothing: the 100 µA / 3 s
watchdog still stops runs. Replayed on the 18 single-layer runs with
current on file, it made no false trip, let the three self-clearing
transients pass, and caught two of the three breakdowns, one that the
fixed rule missed and one 44 s sooner. None of those breakdowns has
telemetry, so the rule has not yet met one at its live read rate. Every
away read, a lone one included, is listed in run.log once the SG is
zeroed, so the owner can decide later whether a single away read is a
breakdown. It stays in shadow until the §N1 probe and a bench campaign
say it should act. A run whose watchdog was not armed counts as
evidence only through its would-trips (HV review, decision 10).

**Observation** (replay on the 18 single-layer runs with current copied
from the lab share, 2026-10-08: data.csv, telemetry.csv, setup.txt and
run.log only).

- 6 runs have telemetry.csv (about 2 Hz). 12 are snapshot-only, two reads
  per landing seconds to a minute apart; they were replayed as settled
  landing reads, which understates what the live rule sees. The two
  2026-08-05 runs recorded no current. Three more runs in the same share
  folder are multilayer devices filed there by mistake; they are not
  evidence here.
- Labels were set from the samples themselves:
  - 3 breakdowns, all snapshot-only: `SLDEA_20260723_152205`,
    `SLDEA_20260723_155425` and `SLDEA_20260723_233451`.
  - 3 self-clearing transients: `SLDEA_20260729_104531`'s -153 µA
    snapshot, `P3_7_2.3mL_20260729`'s -64 µA snapshot, and one -24 µA read
    on a ramp in an operator run.
  - 1 borderline: `SLDEA_20260806_151857`'s two reads 14.5 µA off its
    -16 µA level.
  - 11 healthy.
- Today's rule missed 152205 and 155425, caught 233451 52 s after its
  onset, and made no false trip.
- The N-sigma rule (N 5, floor 20 µA, 2 in a row, window 40) made no false
  trip and tripped on no transient. It caught 152205 (+7 s) and 233451
  (+8 s). It missed 155425, whose event is the run's last snapshot, where
  no two-in-a-row rule can see it. It did not trip on the 08-06 dip.
- The floor decides, not N. From N 3 to 8 nothing in the sweep changes,
  because sigma stays at its 0.5 µA floor on MEAN reads. A 10 µA floor
  false-trips healthy P3_5 (an 11.1 µA wobble), 12.5 µA trips the 08-06
  dip, 15 to 25 µA does neither, and 30 µA misses 152205.
- What the single-layer runs cannot show. None of their three
  breakdowns has telemetry, so the rule has been replayed on a real
  breakdown only at snapshot spacing, never at 2 Hz. None shows a
  slow-onset fault, which the rule's window would follow by design (the
  suite pins it: 20 µA of creep over 400 reads is never away). Both rest
  on the rule's design and on synthetic reads, not on runs.
- The desk prototype of the same morning judged reads before it had a
  location. On a run without a 0 kV baseline its window never filled and it
  could not trip, so its first real-run sweep was vacuous.

**Decision (owner, 2026-10-08, "shadow mode now"; `#219`).**

1. `sldea_profile.NSigmaWatchdog`, with `NSIGMA_DEFAULTS`: N 5, floor
   20 µA, 2 reads in a row, window 40 quiet landing reads, bar doubled on
   ramps and in a landing's first second, off-screen counted as away. 20 µA
   is the middle of the zero-false range and the after-the-fact detector's
   own `breakdown_dev_ua`, so the live and post-hoc verdicts draw one line.
   No single-read spike tier.
2. It runs in shadow on every LIVE run whose monitor reads run (the
   watchdog armed, or telemetry on). It reads only what the monitor tick
   already reads, after the fixed watchdog has decided. No new instrument
   I/O.
3. It acts on nothing. A would-trip writes one telemetry.csv event row,
   with no current on it so no reader counts that read twice. After the SG
   is zeroed, one run.log line and setup.txt's `Watchdog shadow (end):`
   line give its outcome. Any exception inside it disables only the
   shadow.
4. setup.txt's `Watchdog shadow:` line, under `#406`'s watchdog line, names
   the rule and its parameters. DRY runs and runs with no current reads say
   OFF and run no shadow.
5. It is not armed on a refused 0 kV baseline, by the fixed watchdog's own
   bound (`credible_baseline_ua`).
6. The fixed rule stays beside it as the backstop. The N-sigma window
   follows slow drift, so a fault that grows slowly enough would be taken
   as normal; the fixed rule's 0 kV baseline does not move. No
   single-layer run on file shows that case: the backstop rests on the
   design and on the owner's decision.
7. Every away read is logged, a lone one included (owner, 2026-10-08),
   so the owner can judge single-read excursions before any spike rule
   is decided. The rule keeps each away read in memory: its time, kV and
   reading, the location it was judged against, the deviation, the bar,
   whether it fell on a ramp, a settling landing or a landing, and how
   many in a row. It counts all of them and keeps the first 100
   (`NSIGMA_AWAY_LOG_MAX`). After the SG is zeroed, run.log gets one
   entry: a count line, then one line per kept read. A run with no away
   read gets no entry. Nothing about it is written from the run loop: a
   file write or a Tk hand-off there per away read could hold up the
   loop that services ■ Abort and the ramp to zero (`#405`). For the same
   reason telemetry.csv gets no row per away read; its periodic rows
   already carry the current at the telemetry rate.

**HV review, same day (2026-10-08).** An adversarial review of the
shadow's place on the HV path, on the real worker over the scope-lock
suite's fakes. The rule itself held against every attack (exceptions,
the `finally` block, the readers of its telemetry row and run.log lines).

*Observation.*

- Nothing pinned that the shadow runs after the fixed watchdog has
  decided. With the shadow's block moved above the trip branch and a
  would-trip made to cost 2 s, every suite still passed: the run-level
  test checked only that the run tripped in the end, not when.
- The would-trip's telemetry row is the one file write the shadow adds to
  the HV loop, once per run. Model: 10 µA, then 40 µA (a would-trip under
  the 100 µA trip), then 160 µA a second later, confirm 3 s. A 3 s stall
  on that row's own flush moved the 160 µA onset to the SG zero from
  3.06 s to 5.67 s. With every flush of a stalled share stalling instead,
  the shadow made no difference, because the periodic row pays the same
  stall (the review's 5.15 s with and without it, at 2 Hz).
- On a run whose watchdog is not armed (the box unticked with telemetry
  on, or a scope lost before the arming line), the shadow has no 0 kV
  baseline. It seeds its window from settled landing reads, so a fault
  present from the first landing is learned as normal, and no fixed rule
  runs beside it: in the review's run whose watchdog never armed, 120 µA
  from the ramp on gave "no trip". The class docstring said the fixed
  rule "still catches" that case; on this path there is none.

*Decision (2026-10-08).*

8. A test pins the order in a real worker run: on every read the shadow
   is fed, the call just before it is the fixed watchdog's decision on
   that same read, and a would-trip's telemetry row comes after both
   decisions of its tick. The review's mutant fails it.
9. The would-trip row is written with the telemetry log's `hold_flush`
   set, and the hold is put back after it. The row issues no flush of
   its own; the next flush writes it out (the periodic row in the same
   tick at 2 Hz, or the log's close after the SG is zeroed), so it is
   kept. In the model above, the stall on that row's flush now costs
   nothing: 3.07 s, against 3.06 s with no stall. Not covered: a write
   that reaches the disk because the file's buffer is full, which only a
   long slow-mode flush window can cause, and which the periodic rows
   meet the same way. Taking every row off this thread is the queue
   TelemetryLog's docstring already names as a follow-up.
10. Evidence from a run whose watchdog was not armed (the box unticked,
    or `Breakdown watchdog (start): NOT armed` in its setup.txt) counts
    only through its would-trips. Its "no trip" means nothing, because a
    fault there from the first landing looks normal to the rule. The
    docstring says so.

**Before it may act.** The §N1 probe's quiet-rig sigma per measurement
token; a bench campaign of LIVE runs in shadow with no false would-trip and
every confirmed event caught (a "no trip" counting only from runs whose
watchdog was armed, decision 10), which would also be the first real
breakdowns it sees at its live read rate; the owner's call on whether a
self-clearing excursion (one read far off, or a short burst past the
scope's screen) should stop a run; and a peak token (`#189`) if
millisecond arcs are to be seen at all. Letting it act changes breakdown
semantics and gets a dated entry of its own.

## Edge Review's area plot marks each frame kind as the SLDEA tab's preview does (2026-10-21)

**TL;DR:** `area_vs_voltage.png`, the plot Edge Review's Save writes, now
draws the camera warm-up frame as an open circle, the 0 kV baseline as a
red diamond, post-ramp as a blue triangle and pre-ramp as a yellow square:
the shapes, colors and legend words of the SLDEA tab's preview. Before, its
baseline was a black triangle, its post-ramp a circle and the warm-up not
drawn at all, so someone who learned the preview read it wrong. The marks
are no longer see-through (`#478`).

**Observation.**

- After `#456` and `#464` (both 2026-10-19), the two plots that mark frame
  kinds disagreed:

  | Frame kind | SLDEA tab preview | Area plot before |
  |---|---|---|
  | warm-up | open circle (white face) | not plotted |
  | baseline | diamond, Tol high-contrast red `#BB5566` | triangle, black |
  | post-ramp | triangle, Tol bright blue `#4477AA` | circle, blue |
  | pre-ramp | square, Tol bright yellow `#CCBB44` | square, yellow |

  The area plot's circle meant post-ramp, the preview's warm-up; its
  triangle meant baseline, the preview's post-ramp. Color still told them
  apart, but shape is the cue that has to work without color.
- The area plot drew at alpha 0.8, so its marks were tints over the white
  face, not Tol's colors: `#6992BB`, `#D6C969`, and a `#333333` edge.
- `_save_plot`'s comment gave black to the baseline because the preview's
  gray was 16.02 from the yellow. `#464` had replaced that gray with the
  red, so the reason no longer held.
- No other figure marks frame kinds. The plot window (`sldea_plot.py`)
  colors by run, shapes by sweep leg (triangle up rising, down falling),
  draws an open diamond for an advisory and an X for a breakdown, and
  tells pre from post only by line style under `--prepost`. The video
  figure (`sldea_video.py`) marks review states; its yellow square is any
  accepted still. The diagnostic's markers tell methods and sweeps apart,
  and the live view names the tag in words.

**Decision.**

- **The area plot takes the preview's mapping.** The preview is what an
  operator learns first, and `#464` validated its colors beside the
  staircase and the warm-up ring.
- **One source.** `sldea_preview.MARKERS` holds each tag's shape, fill and
  legend text. `sldea_preview.mpl_style(tag)` turns that into matplotlib
  keywords (`MPL_MARKERS`: circle `o`, square `s`, diamond `D`, triangle
  `^`) with the black edge, and `_save_plot` draws every tag through it.
  The legend reads "baseline 0 kV", as on the tab.
- **The accepted warm-up frame is plotted** (the owner's decision,
  2026-10-21), as the preview's open circle: `mpl_style('warmup')`, a Tol
  white face on the black edge, with "warm-up" first in the legend as in
  the preview's `LEGEND_ORDER`. Edge Review reviews the warm-up frame like
  any other, and the plot draws exactly the warm-up rows that hold an
  accepted area, as it does for every tag; a run with no warm-up frame, or
  with it rejected, draws none. Only the PNG changes: nothing measured or
  written to data.csv does. A watchdog `breakdown` row stays off the plot,
  as before, and the 07-23 era's `post`/`pre` still count as post-ramp and
  pre-ramp.
- **Opaque, as on the canvas**, because the red and the blue fail the floor
  as tints (below). An opaque mark hides what is under it, so marks that
  share a point are stacked largest first: the warm-up circle at the
  bottom, then the baseline diamond, then pre-ramp's square, and
  post-ramp's triangle on top.
- **The warm-up circle is larger than the rest and rings the baseline.** A
  warm-up and a baseline that measure the same area are the expected case,
  since both are the membrane at rest two seconds apart, so they land on
  one point. At the other marks' size the circle fits exactly inside the
  diamond (6 pt across, against 8.5 pt point to point, touching all four
  sides): drawn over the diamond, its white face covered the red and left
  only the diamond's black points; drawn under it, the diamond hid it
  entirely. The first draft of this change drew it over; review decided,
  within the owner's call to show the warm-up, to draw it first and
  larger. At
  `MPL_WARMUP_SIZE`, 13 pt, the circle's black edge starts 6.00 pt from
  the centre and the diamond's mitred black tips end at 4.95 pt, so at
  Save's 110 dpi 1.60 px of white face separates them (measured from the
  drawn paths; 12 pt would leave 0.84 px, 14 pt 2.37 px). In the PNG the
  red diamond shows inside a complete black ring.
- **One marker size for the other three**, 6 pt (`MPL_SIZE`,
  matplotlib's default written out): at one size the triangle fits inside
  the square, so equal areas at a landing show a blue triangle in a
  square with yellow corners. Drawn the other way, the square covered all
  of the triangle but a speck of edge at its apex. matplotlib's `^` is as
  wide as it is tall, where the preview's triangle is equilateral; both
  read as a triangle with its apex up.

**Evidence.** Measured with the simulator in `tests/test_sldea_preview.py`
(worst-case CIEDE2000 over normal and Machado-2009 deutan, protan and tritan
vision, applied in linear RGB; house floor 18):

- The fills as drawn now: baseline vs post-ramp 21.36 (the worst pair),
  baseline vs pre-ramp 25.60, post-ramp vs pre-ramp 43.18. The warm-up's
  white: 36.05 from the red, 39.99 from the blue, 22.74 from the yellow.
  Against the black edge: red 31.54, blue 39.20, yellow 65.52, white
  100.00.
- The old set cleared the floor too: as drawn at alpha 0.8 (`#333333`,
  `#6992BB`, `#D6C969`) its worst pair was 36.35, black vs blue, and 39.20
  opaque. The fault was the shapes, not the colors.
- The new fills at the old alpha 0.8 on white: red `#C97785` and blue
  `#6992BB` come to 16.45, under the floor.
- Contrast on the white face (WCAG 2.1 SC 1.4.11 asks 3:1 of graphics): red
  4.56, blue 4.70, yellow 1.95:1, and the warm-up's white face 1:1. Yellow
  and white are carried by their black edge, as on the canvas: 21:1 on
  white and 16.98:1 on the grid's light gray (`#B0B0B0` at alpha 0.3,
  `#E7E7E7` on white).
- `tests/test_sldea_preview.py` reads both plots as drawn: the canvas items
  and the artists of the figure `_save_plot` writes, each outline named by
  its geometry, and requires the same shape, fill, edge and legend words
  per tag. It also reads the saved PNG of a warm-up and a baseline of one
  area: red pixels inside the diamond, and on every ray from the shared
  point, 5 degrees apart, the ring's white face and then its black edge.
  `tests/test_sldea_tol_colors.py` measures the figure's own colors,
  opacity and edges.

**Left as it is.** In the plot window a triangle means a sweep leg and an
open diamond an advisory. That figure keys both in its own legend, and
nothing there marks a frame kind, so this entry leaves it alone.

## The calibration dialog and the hand tracer draw in Tol white, and the tracer's context outlines in Tol black and indigo (2026-10-19)

**TL;DR:** the calibration dialog's circle, cross, handles and markers are
white instead of bright green. In the hand tracer your own trace is white,
the previous frame's outline is indigo and the resting disc is black. Every
line keeps its width, dash and halo, because a wider line moves where people
place points (`#215`). Nobody has checked yet whether the new colors move
hand placement; that is a bench check (`#454`, listed in `#369`).

**Observation.**

- Both windows drew in Material colors, against the house rule that UIs and
  plots use Paul Tol's colorblind-safe schemes. The calibration dialog used
  `#00e676` for everything bright in all three modes. The tracer used
  `#00e676` for the trace and its vertex rings (face `#003322`), `#80cbc4`
  for the rubber band to the pointer, `#b39ddb` for the previous frame's
  outline and `#888888` for the resting disc.
- Measured with the simulator in `tests/test_sldea_preview.py`
  (worst-case CIEDE2000 over normal and Machado-2009 deutan, protan and
  tritan vision; house floor 18): the tracer's own colors were 8.04 apart at
  worst (trace green vs rubber-band teal, tritanopia).
- The frame in the manual's Edge Review shot (run P3_6_2.5mL_20260729)
  sits at gray 147 (median of the frame area; 5th to 95th percentile 106 to
  167, foil and dish rim included). At gray 147 the tracer's colors
  reached 1.84 (trace), 1.65 (rubber band), 1.28 (previous outline) and
  1.15:1 (resting disc), under the 3:1 WCAG minimum for graphics. The
  resting disc, which the tracer shows by default, was all but invisible.
- The calibration display is contrast-stretched (`cal_stretch_window`). On
  a P3 baseline (disc 166, paper 186, the docstring's example) the disc
  shows at gray 60 and the paper at gray 195. The green stood off the disc
  at 6.61:1 and off the paper at 1.06:1. On the paper side the black
  halo or companion ring carries the line (11.91:1).
- In Tol's schemes only white and the darkest colors reach 3:1 on gray 147:
  white 3.07, `#004488` 3.13, `#663333` 3.28, `#332288` 3.96, `#222255`
  4.79, black 6.84. Cyan, blue and yellow, the colors #450 gives the
  candidates A, B and C, reach 1.5 to 1.7:1.
- `#215` (SLDEA_MEASUREMENT.md §2.1a): the circle mode's 3 px solid stroke
  on a 5 px halo put the hand-fit diameter +2.07 % from the automatic fit,
  the 1 px dashed stroke +0.77 %. Those numbers measure stroke width. Every
  arm was drawn in the green.

**Decision.**

- **Calibration** (`CAL_INK`, `CAL_HALO`): Tol high-contrast white where the
  green was, Tol black where black already was. No width, dash, halo or
  companion ring changes. White stands off the stretched disc at 11.03:1
  and off raw gray 147 at 3.07:1. The dialog shows one color plus black, so
  there is no pair to keep apart under color blindness, and white looks the
  same under all of them.
- **Tracer** (`TRACE_INK`, `TRACE_FACE`, `TRACE_PREV`, `TRACE_REST`): the
  trace, its dashed closing segment, the rubber band and the vertex rings
  are Tol white; the ring face is Tol black; the previous outline is Tol
  muted indigo `#332288`; the resting disc is Tol black. White matches the
  manual trace's candidate D on the review card (#450). An exhaustive
  search over Tol's eight schemes (the 2021 tech note's, as
  `tests/test_sldea_tol_colors.py` lists them) for these three, beside A,
  B and C's Tol colors, found the best sets with all three at 3:1 on gray
  147 at 19.14 (white vs A's cyan, protanopia), each of them white plus
  two dark colors; three dark colors reach 16.96 at best. Re-run in review
  with Tol's 16 August 2026 page, which adds a dark and a pale scheme: the
  same best set at 19.14, and three dark colors at 16.16. Beside the Material A,
  B and C still on main before #450, the worst pair is 21.33 (indigo vs
  black, tritanopia).
- **Contrast is 3:1 at the median, not everywhere.** At gray 147: white
  3.07, indigo 3.96, black 6.84. At the frame's 95th percentile (gray 167)
  white falls to 2.41 (the green: 1.44); at its 5th (gray 106) indigo falls
  to 2.25 (the lavender: 2.26) and black to 3.88. Over that whole range
  only black holds 3:1, and a halo is not allowed here.
- **Candidate overlays in the tracer** wrap over A, B and C's colors only.
  They used to wrap over all four, so a fourth detector candidate would
  have been drawn in D's color, which is the trace's white once #450 lands.
  `se.candidates` returns at most three, so none ever was; the wrap is a
  guard.
- **Nothing in the tracer gets a halo**, because a halo widens the line. The
  dash pattern stays the second cue: the trace is solid with a ring at each
  vertex, candidates dash (2, 4), the previous outline (6, 3), the resting
  disc (4, 4). The rubber band now shares the trace's white. It differs
  from the closing segment by its dash, (2, 4) against (3, 4), and by
  following the pointer.
- **One saved field is new: `palette`** (review fix, 2026-10-20). Each
  trace label in edge_labels.json and each calibration round-set (its
  record, and the end of its scale_calibration_log.txt line) names the
  colors it was drawn in, `tol-454`. A record without it was drawn in the
  Material colors. Its date cannot tell the two apart, because a lab PC
  runs whatever build it last updated to, and the `#369` comparison and
  any later analysis of the labels need that distinction. The log line
  adds the field last, and only when the record names it, so every older
  field keeps its place.

**Not measured, and owed.**

- Whether white instead of green moves hand placement in the circle and
  two-point modes, or the verify-mode judgement. The A/B/A′ figures stay
  the numbers to quote, as measured on the green dialog; a hand calibration
  made from now on is made on the white one.
- Whether the brighter context outlines in the tracer pull traced points
  toward them. The resting disc goes from 1.15:1 to 6.84:1 on the membrane
  and is on by default. The previous outline goes from 1.28:1 to 3.96:1 and
  is off by default.
- Bench check: on a real run, trace one frame twice with the resting disc
  on and off, and run one hand calibration in the circle mode at 1 px
  dashed; compare the circle's diameter with the automatic fit as §2.1a
  did. On the bench checklist, `#369`.

## Calibration questions name their buttons and open over the calibration window (2026-10-05)

**TL;DR:** the questions that follow a hand calibration (mostly met when
the disc fit refuses a poor baseline frame) were long native Yes/No boxes,
and they could open behind the calibration window. They are now short
boxes whose buttons say what they do ("Use unchecked scale" / "Cancel"),
owned by the calibration window so they always open on top of it. The
gates, their order, their defaults and what each answer records are
unchanged.

**Observation (operator, 2026-10-05).** On a run whose baseline frame the
automatic fit refused, the operator measured by hand and met "Anchor NOT
cross-checked": 646 characters before the rescale note was appended
(rendered at n = 3), ending "Use this UNCHECKED anchor anyway?" and then
"No = cancel (...)". The new box is 304 characters with the same n. It was not clear whether Yes or No
was the safe answer without reading the whole box. The boxes also opened
behind the calibration window, which had to be dragged aside to find
them. The cause of that is in the code: every gate called
`messagebox.askyesno` / `askyesnocancel` with no `parent=`, so the box was
owned by the main window, while the calibration window is a transient of
the main window that holds the grab. On Windows the calibration window
could stay above the box.

**Decision.**

- The five gate questions (range cap, unjudgeable round count, rounds
  disagree, not cross-checked, anchor sanity check) go through
  `cal_choice` in `sldea_edge_gui.py`: a bold one-line headline, a few
  short lines of detail, and buttons named for the action. The answer
  keys and the True/False/None contract are the old ones, so `finish()`
  branches exactly as before.
- The box is transient to the calibration window, centred over it, lifted
  and focused, and it hands the calibration window's grab back when it
  closes (a Tk grab is not a stack).
- Enter, Escape and the close box all answer the default, which is still
  the declining button on every gate; Enter is bound on each button so a
  tabbed focus cannot turn it into an accept. The 2026-08-06 review rule
  (no key press can accept an anchor) stands.
- Percentages only on the range-cap and rounds-disagree boxes, as before:
  a refit is one of their answers.
- What came off the boxes: the P3_2 list of systematic errors and the
  "REPEATABLE, not right" paragraph shrank to one sentence; the rescale
  note is one sentence with its number. The record (`setup.txt`, the
  calibration log, `sldea_diag`) is unchanged.
- The in-window warnings (untouched circle, implausible size, fit gone)
  now pass `parent=` the calibration window, and the calibration window
  and the flat-frame notice lift and take focus when they open.

Verified on the GUI suite with a display (`tests/test_sldea_edge_gui.py`);
the new case opens the real box and checks the labels, the transient
owner, Enter/Escape/close declining, and the grab hand-back. Not yet seen
by an operator on the bench PC.

### Same day, follow-up: the re-anchor confirmation gets named buttons too

**TL;DR:** owner request after #355. The re-anchor question on a saved run
now has "Write data.csv now" / "Keep for next Save" / "Cancel" instead of
Yes / No / Cancel. Same three outcomes, same Cancel default, same evidence
table.

- It goes through `cal_choice`, owned by the main window (the calibration
  window has closed by then). The labels live in one list,
  `REANCHOR_BUTTONS`, which `_reanchor_msg` also quotes, so the scope
  lines ("\"Write data.csv now\" WRITES data.csv NOW — SCALE ONLY: ...")
  cannot drift from the buttons.
- The evidence table (anchor before and after, multiplier, rows re-derived
  and blanked, resting area against π·(d/2)²) is unchanged. It is shown in
  TkFixedFont at a wider wrap, so its columns line up; the native box drew
  it in a proportional font.

## "Trek inverts" negates the control only, and starts ticked (2026-10-05)

**TL;DR:** owner decision. The box is ticked by default, and ticking it now
changes one thing: the control voltage sent to the signal generator is
negated. The monitor check frames V_Out from 0 to +kV either way, and V_Out
and I_Out are logged as read. This reverses the 2026-08-04 rule (D5) that a
ticked box also framed V_Out 0..-need and multiplied both readings by -1.

**Evidence.** All 14 runs on file with monitor readings read negative kV at
a positive commanded voltage, with the box unticked and no INVERTED line in
setup.txt (P3_6_2.5mL_20260729: -4.07 kV measured at 4.00 kV commanded, and
the readings stop above 4.00 kV because the window was framed for the
positive side). So on this bench the V_Out monitor reads the opposite sign
to the control.

**Why D5 was wrong for this bench.** D5 assumed the monitors follow the sign
of the control. They measure the Trek output. Negating the control flips
the output and both monitors together, so with the box ticked they read
positive. Under D5 a ticked run framed the window for negative readings
(the readings then sat above it) and multiplied them by -1 (logged
negative): the same failure as the unticked runs on file, with no setting
of the box that gave a positive, on-screen reading.

**What changed.** `gui.py`: `trek_sign` drives `sg.set_offset` only; the
monitor check passes `v_sign=1.0`; `_sldea_capture` lost its `vsign`
argument; telemetry rows carry the readings as read; setup.txt says
"monitor readings logged as read". `sldea_edge.run_health`: the `kv_sign`
note is suppressed only for the older "sign-corrected in log" line, so a
ticked run that still reads negative (a Trek that does not invert) is
reported, naming the ticked box. Pinned by `tests/test_trek_polarity.py`.

**Bench check.** First LIVE landing with the box ticked: `meas` positive and
close to the commanded kV, and V_Out on screen for the whole ramp. Decision
23 (detect the sign at the first landing) still stands for the case where
this fails.

## A run name used before is refused, and the SLDEA tab shows where a run will write (2026-10-08)

**TL;DR:** typing a run name a second time made the next run write over
the first one: the worker opens setup.txt and data.csv with mode 'w' in a
folder made with `exist_ok=True`. ▶ Run now refuses a run folder that
already holds setup.txt or data.csv, with no "start anyway", before any
HV question. It also refuses a run folder on the share while the share
is not mounted. A line under Run name shows the folder as the operator
types and warns when Run would refuse it.

**Observation.** Read in the code (`#402`), not met on the bench yet.
`_sldea_worker` built `rundir = os.path.join(outdir, runname or
p.run_dirname(started))`, called `os.makedirs(framedir, exist_ok=True)`,
then opened `setup.txt` and `data.csv` with mode `'w'` and appended to
`run.log`. A typed name that matched an earlier run's folder truncated
that run's setup.txt and data.csv, overwrote every frame whose step, kV
and tag repeated, and mixed the two runs in one run.log. Edge Review's
Save writes the areas into data.csv, so a reviewed run lost its review
too. Nothing asked first, and nothing on the tab showed the folder.

**Decision.**

- **Refuse, do not ask.** An earlier run's data.csv may be the only copy,
  and an overwrite cannot be undone. A blank name is never refused over a
  run already there: its folder is named from the start time.
- **A typed name follows New folder's rules** (`output_folder.name_problem`,
  `#394`): one folder inside the Output dir, a name Windows and the share
  accept, plain ASCII, because OpenCV on the lab's Windows PCs cannot open
  frames in a folder named otherwise (measured in `#394`'s review).
- **A folder that does not answer is refused too.** The two stats run on a
  thread and Run waits for them at most `RUN_FOLDER_CHECK_S`, 3 s: a run
  already there cannot be ruled out, and a share that hangs would stall
  the run's own writes as well. On a local disk the check costs 0.15 ms
  (median of 200, Windows VM).
- **Where it sits.** Right after the start gate, which asks a question
  only when a stepped sweep is still running, and before the video
  pre-flight, every HV question and the camera pre-flight, so an operator
  is never asked about the HV and then refused over a name. `sldea_run`
  reads both boxes there, once, and hands those values to the worker, so
  the folder checked is the folder written.
- **One join.** The worker makes its folder through
  `sldea_profile.run_folder`, which the tab's line uses too; it gives the
  old expression's result to the byte.

**Review, same day.** Observations, read in the code and reproduced in
tests:

- A share that is not mounted passed the check. Unmounted, a stat under
  `/mnt/shareDrive` finds nothing at once, so the line said a plain
  "Saves to:" and Run went on, to fail at `makedirs` after "Energize
  HV?", or, with a writable mount point, to write the run to the bench
  PC's own disk. That is what `#394`'s New folder... already refuses.
- `os.path.exists` reads every failed stat as "absent", so EIO, ESTALE or
  EACCES on a share that had just dropped passed the check as "no run
  here".
- The check and the worker's first write are minutes apart (every dialog
  and the camera pre-flight), so a run started in the same folder
  meanwhile, from another PC on the share, was still overwritten.
- The line had no fixed height: a warning took it to two lines and the
  u-for-µ hint to three, and ▶ Run moved 15 to 30 px after each typing
  pause (999, 1014 and 1029 px, measured on the tab).

Decisions:

- **A run folder under the share's mount point while nothing is mounted
  there is refused**, named or blank, with New folder's own test
  (`output_folder.share_unmounted`, the mount read off `SLDEA_SHARE_DIR`).
  It runs on the check's thread, since `os.path.ismount` stats the mount
  point. A blank name on the share is therefore checked for the mount,
  and refused when that check does not answer, like a typed one. An
  Output dir off the share is not touched by it.
- **Only a missing file means "absent".** The stats use `os.stat`;
  `FileNotFoundError` and `NotADirectoryError` mean no run there, and any
  other failure refuses ("could not be checked").
- **The worker opens setup.txt and data.csv with mode 'x'** for a typed
  name. setup.txt is its first write, right after `makedirs`, and data.csv
  follows; both come before the camera and the first SG write, so a lost
  race takes the `makedirs` failure's path: "ERROR:" in the run log, and
  the finally zeroes the SG. A blank name keeps 'w'. When it is data.csv
  that fails, this run has already written its setup.txt in that folder
  and appended its log lines to the run.log there, so its message says
  that, not that it left the folder as it was (final HV review,
  2026-10-08).
- **The line is always two lines high**: "Saves to:" and the folder, cut
  from the left to the line's width so the run folder's name shows, then
  a warning or nothing. While a run is on it says "Writing to:" and that
  run's folder, and checks nothing.

**What changed.** `sldea_profile.py`: `run_folder`, `run_name_problem`,
`holds_run`, `run_folder_look`, `run_folder_look_within`,
`run_folder_refusal`, `open_run_file`, `run_folder_line`,
`run_folder_writing_line`. `output_folder.py`: `on_share`,
`share_unmounted`, which `parent_problem` now calls. `gui.py`: the line
under Run name (row 2 of the Output & Measurement box; the device rows
below it moved down one), its check on a thread, the refusal in
`sldea_run`, the worker's folder and its two 'x' opens, and a look again
from `_sldea_finished`. Pinned by `tests/test_sldea_run_folder.py`.

**Bench check (#369).** On a lab PC, type the name of a run that exists:
the line warns and ▶ Run refuses. On the Linux bench, unmount the share
with Output dir on it: the line says the share is not mounted, for a
typed name and a blank one, and ▶ Run refuses with "The share is not
mounted at /mnt/shareDrive" before any other dialog.

## A run cannot start, or carry on, on a picture with nothing in it (2026-10-02)

**TL;DR:** on 2026-10-01 a LIVE run went out with the camera at exposure
3: every frame a flat dark gray, and 25 of 26 frames rejected after 209 s
of HV up to 3 kV. The pre-flight could not have stopped it, because a
flat frame read "exposure OK" and Return pressed a default "Looks good"
button. Now a flat frame is refused like a blown-out one, Return starts a
run only from a clean pre-flight, every pre-flight is logged, and the run
stops itself right after its own baseline frame if that frame is flat.
Update 2026-10-03: a deliberate "Start anyway (no picture)" at the
pre-flight now carries into the run and switches that stop off, written
to run.log and setup.txt; and a baseline the camera gives no frame for
stops the run the way a flat one does.

### Update 2026-10-03: the override carries into the run; no frame stops it (owner decisions 12, 13 and 14)

**Observation.** Two gaps in the 2026-10-02 design, from the owner's
review of the branch. (a) The flat gate had no way through for a faint
device: Yes to "Start the run anyway?" bought nothing, because the run's
own baseline was flat too and stopped the run three seconds later, so
a low-contrast device (the section P fiducial-ring candidates, a dark
electrode under weak light) could only be run with more light or a
change to `FLAT_CONTRAST_GRAY`. (b) A run with no baseline frame at all
(busy device, pulled plug; listed as a risk below) ran its whole
staircase with `NO FRAME` on every snap line.

**Decision.** One mechanism for 12 and 14, the same abort path for 13.

- **Yes at the flat gate is the override, and nothing else is.** The
  question now says what Yes does (the run will NOT stop itself on a
  flat baseline; setup.txt records it; faint devices reviewed by hand
  only). The clipped gate's Yes, an unchecked-picture start and a
  warning start are not overrides. The pre-flight leaves
  `_sldea_preflight_seen = {'frame', 'override'}`; `sldea_run` resets
  it before the pre-flight and hands it to the worker as `cam_expected`
  and `picture_override`, so nothing stale reaches a run and a skipped
  pre-flight hands over the old behaviour.
- **The record.** Before any frame, the worker writes one plain
  `Key: value` line, `Pre-flight override: no picture (...)`, on its own
  after the `--- Snapshots ---` block of setup.txt (ASCII;
  `se.load_settings` is unmoved by it, pinned), and a `pre-flight
  override` line in run.log. `baseline_picture_check(frame, override)`
  still runs and returns the same verdict; a flat baseline then logs
  `... so the run CARRIES ON. Review this run by hand.` instead of
  `STOPPING NOW.`
- **No frame stops the run when the pre-flight had a camera.**
  `sldea_profile.baseline_stop_reason(frame_taken, flat, cam_expected,
  override)` is the whole rule: `''` with the override; `'no frame'`
  when the grab and its one retry gave nothing and `cam_expected`;
  `'flat'` as before; `''` for no frame with no camera at the pre-flight
  (the "No camera frame available" question keeps its behaviour). The
  worker sets the stop flag first, logs, and breaks to the same
  `finally` block; the words for both stops live in
  `baseline_stop_words`, Tk-free.
- **Nothing else moved.** No instrument or camera call was added, moved
  or reordered; the baseline is still shot one loop tick into the first
  ramp (decision 15 is the separate bench PR for that).

**Risks.** The override is a way to run on no picture, on purpose, and
a LIVE override run goes to full voltage on a picture nothing can
measure automatically (decision 14); the record is what separates a
faint-device run from a repeat of 10-01. Edge Review does not read the
setup.txt line yet (a card note is a follow-up). The no-frame stop leans
on `webcam.oneshot_rgb` returning None for a held or pulled camera,
which is not bench-verified for a pulled plug; BENCH_TEST S7 asks for
both ways. Nothing here is bench-verified: section S (S3, S4 and the
new S7) is the merge gate.

**Verification.** `tests/test_sldea_preflight.py` 43 to 51 tests (the
stop rule as a table; the record; the words; a flat baseline with the
override running to the end DRY and LIVE with the ordinary zeroing pair;
a no-frame baseline stopping DRY and LIVE with the zeroing pair as the
only writes after the grab; the override covering no frame; what each
pre-flight path leaves; the deaf-log test for both stops).
`tests/test_sldea_interlock.py` 26 to 28: the real `sldea_run` hands the
two keywords to the worker with stale state reset, and end to end (real
start path, real worker, DRY and LIVE) the override runs a flat camera
to the end with the record written while no frame aborts with the
zeroing pair last. 17 scratch-copy mutants of the rule, the worker, the
pre-flight and the start path: 16 killed, 1 survived (the inner-loop
`break` after the stop line; the stop flag and the outer `break` end
the loop in the same tick, and no SG write sits in that loop, so it is
equivalent for safety). Three in-memory mutants of the rule (no stop,
override ignored, record not written) are each killed by the end-to-end
test alone. 51 of 51 with the corpus (50 of 51 without); interlock 28
of 28; the other 22 suites that import gui, sldea_profile or sldea_edge
as before (the known plot_gui resize failure on this PC excepted).

**Observation (measured 2026-10-02 on the code at `1eb85b2` and the 16
runs held locally, 899 frames).**

- **The dark tier cannot fire.** `exposure_verdict` calls a frame dark
  below mean 40. The bench camera's black level sits near 64 gray
  (inferred from frame minima; nobody has shot a capped frame), and the
  lowest frame mean in the corpus is 66.68. All 26 frames of
  `SLDEA_20261001_151016` read mean 66.7 to 67.7 with 0 % saturated, and
  all 26 come out `exposure OK`. No frame in the corpus reaches `dark`.
- **Contrast separates that run from everything else.** Contrast here is
  p95 minus p5 of the central 85 % window (`sldea_edge.image_content`).
  It reads 2.3 gray levels or less on those 26 frames and 30.0 or more on
  the other 873 (lowest: the P3_7 baseline), whichever of the code's two
  gray conversions is used. It does not move with the black level.
- **The dialog made the wrong answer the easy one.** The start button
  read "Looks good", held the focus, and Return pressed it, whatever the
  verdict. `dark` and `bright` were plain text beside it. Only `clipped`
  asked twice and only `clipped` reached `run.log`: the 10-01 `run.log`
  has no pre-flight line at all.
- **The pre-flight frame is not always the run's picture.** The
  pre-flight writes the Webcam tab's exposure and gain entries, then
  `webcam.oneshot_rgb` re-stamps `webcam.LOCKED_CONTROLS` just before the
  shutter, so the frame is exposed with the lock. The run overlays the
  entries on the lock. When entry and lock differ (the startup sync from
  a power-cycled camera, Read camera, Auto-expose, or a typed value
  without Apply & Lock) the operator approves one exposure and records
  another. Whether that happened on 10-01 cannot be proven from the run
  folder: a lock that itself held 3 fits the data equally. Nothing on the
  SLDEA tab showed the camera settings either way.
- **The baseline is the first frame taken the way the run takes them.**
  The warm-up and baseline frames are the only ones shot with the run's
  own lock before the staircase. The baseline is shot in the same loop
  tick in which the first ramp begins: the 10-01 `data.csv` reads
  -0.0014 kV at the warm-up and -0.0066 kV at the baseline, and a replay
  of that profile through the real runner with a fake signal generator
  wrote 0.012 kV before the baseline grab.
- **The resting-disc fit refuses 6 of the 16 baselines.** They include a
  device that is not a disc, the 08-06 dark-disc run that was reviewed by
  hand, and the two 08-05 runs the clipped gate already stops. The whole
  pre-flight report, fit included, takes 0.09 to 0.15 s per baseline on
  this PC.

**Decision.**

1. **A `flat` verdict, treated exactly like `clipped`.**
   `exposure_verdict(mean, sat_pct, content)` returns `flat` when
   `image_content` says so: contrast under 20 gray levels, which is 8.6
   times the worst 10-01 frame and two thirds of the lowest other frame.
   The dialog shows it in bold red with the words `NO PICTURE: the frame
   is flat (contrast N gray levels). The disc is not visible.` and one
   instruction that follows the frame's level: raise the exposure below
   mean 100, lower it above 215, otherwise check that the device is under
   the camera and that the disc is at least a third of the picture's
   height across. Starting needs a second Yes (default No) and leaves a
   `run.log` line. `clipped` is judged first, because a white frame is
   flat too and "lower the exposure" is what fixes it. `flat` is judged
   before `dark`, so a black frame on a camera whose black level is low
   meets this gate and not the one-click `dark` warning. The two-argument
   call answers as before, and the `dark` tier stays for a dim frame that
   still holds a picture, which only such a camera can produce.
2. **Return starts a run only from a clean pre-flight.** The start button
   is focused and bound to Return only when the verdict is `ok`, the
   picture check really ran, and the preview matches the run's settings.
   Otherwise the button reads "Start anyway (reason)", the focus sits on
   Adjust, and Return is bound to nothing.
3. **Every pre-flight is logged:** mean, saturated percent, contrast,
   focus score and verdict in one line, then the disc line and the camera
   settings. A pre-flight with no frame, or one whose check failed, logs
   the question and the answer. Starting past a warning that is not a
   gate logs the button that was pressed.
4. **The disc line is advice, not a gate.** It reads `Disc found: D px
   across, fit quality Q`, or the fit's own refusal sentence followed by
   "Edge Review will not be able to measure this run automatically." A
   gate here would refuse every device that is not a disc. If OpenCV is
   missing or the fit raises, the line is simply absent.
5. **The camera settings are on screen.** The SLDEA tab and the dialog
   both read `Camera for this run: exposure E, gain G, set on the Webcam
   tab`. The tab line is re-read when a tab is selected and when the
   pointer comes onto the tab, because the Webcam tab fills its boxes
   from the camera in the background at startup. When the lock holds
   another value for any of the four controls the run stamps, the tab
   line says so in amber, with a warning sign and in words, and the
   dialog says in bold `This preview was NOT taken with the run's
   settings`, names both values, and loses its default button.
   The advice is to check the boxes first and then press Apply & Lock,
   because Apply & Lock locks whatever the boxes hold. A value with no
   readable box is called a built-in default in both places. A camera
   with no device path gets no warning: neither the pre-flight nor the
   run stamps anything on it, so the preview is the run's picture. No
   camera call was added, moved or reordered. Making the pre-flight use
   the run's control set is camera I/O and waits for a bench session;
   BENCH_TEST §S carries the exact change.
6. **The run checks its own baseline.** After the baseline snapshot is
   saved, `_sldea_worker` runs `image_content` on it. A flat one sets the
   stop flag that ■ Abort sets and logs a loud line, so the loop exits
   and the existing `finally` block zeroes the signal generator and
   switches its output off. A second line records what the drive had been
   commanded to. DRY runs do the same, so the check can be rehearsed
   without HV. If the check raises, that is logged and the run carries on
   unchanged. No frame means no check. The status line then reads
   `STOPPED: NO PICTURE in the baseline frame` in red, and a box says
   what to do next.

**What the stop does and does not claim.**

- **It stops right after the baseline frame, not at 0 kV, and it says
  so.** The loop writes the signal generator before it shoots, and the
  baseline is due at the instant the first ramp starts, so the drive is
  one loop tick into that ramp on every run, stopped or not. In the
  replay it was 12 V (0.125 kV/s for one tick), held for the 0.46 s the
  grab and the check took, against 3 kV for 209 s on 10-01. `run.log`
  prints the number (`the drive had been commanded to 0.012 kV when the
  run stopped`) instead of assuming zero.
- **With a ramp time of 0 that tick is the whole first step.**
  `kv_at` returns the first landing at once, so such a run has always
  shot its baseline with the first level already commanded (0.25 kV on
  the default step), and a flat stop there logs `commanded to 0.250 kV`.
  The stop cannot undo that tick. Shooting the baseline before the first
  ramp write would fix both, but it changes the order of the HV loop and
  is not part of this change. It is an open item.
- **A pre-flight override does not carry into the run** (superseded
  2026-10-03, see the update above: it now does). An operator who
  answers Yes to "Start the run anyway?" on a flat pre-flight still gets
  a run that stops itself if its own baseline is flat too, and the
  question says so. That is deliberate: the override exists for the case
  where the preview and the run differ, not to run on no picture.

**Not done, on purpose.**

- **A pedestal-aware signal floor** (window median minus a stored black
  level). The black level follows the brightness control (35 or less on
  07-23, about 64 since) and no capped frame exists, so a stored value
  goes stale. Contrast needs no pedestal.
- **A gate on the disc fit's refusal, a focus threshold, and reading the
  controls back after stamping.** The fit refuses legitimate runs; the
  focus score has one negative (0.19 on 10-01 against 6.9 or more
  elsewhere); UVC read-back echoes the command, and the firmware rewrites
  gain within half a second.
- **Moving the pre-flight ahead of "Energize HV?" and relabelling
  Adjust.** Both are worth doing; neither is needed for this gate.

**Risks.**

- The threshold rests on one flat run. The nearest usable frame (the
  P3_7 baseline, 30.0 to 30.7) is 1.5 times the threshold, so a dimmer
  low-contrast device would be stopped, and the only way through is to
  light it better or to change `FLAT_CONTRAST_GRAY`.
- The check does not see a small disc on an even background, and the
  run's own stop has no override. p5 and p95 ignore a dark disc that
  covers under 5 % of the central window. Synthetic 1920x1080 frames
  (paper 170 with noise sigma 2, disc 110): a disc 310 px across reads
  contrast 63, one 308 px across reads 10, so `flat`. The log and the box
  then say "The disc is not visible" over a disc that is in the picture,
  and on a 300 px disc the dialog's own disc line reads `Disc found: 300
  px across, fit quality 0.97` right under it. A 16 mm disc framed under
  about 310 px across on even paper is therefore stopped at its
  baseline, and the way through is tighter framing: the mid-level advice
  asks for a disc at least a third of the picture's height across
  (360 px of 1080). Not seen on the bench so far. The 10 baselines with
  a disc fit run 361 to 774 px across (the smallest covers 6.8 % of the
  window), and with the disc masked out their backgrounds alone span
  37.7 gray levels or more. The helper's text is shared with sibling
  branches, so its percentiles were left alone and the limit is pinned
  by a test instead.
- The baseline check costs 43 ms (median of 30 on a 1920x1080 frame, max
  48 ms) on the runner thread, once per run, at the baseline tick.
- (Closed 2026-10-03, see the update above: it is stopped now when the
  pre-flight had a camera.) A run with no baseline frame at all (camera busy or unplugged) is not
  stopped by this check. It carries on as it always did, with `NO FRAME`
  in the log.
- Three `run.log` appends sit between a flat baseline and the zeroing
  writes, where an operator's abort has one. On a stalled share that is
  time with the drive still at its first-tick value. The breakdown path
  already logs before it zeroes, at real HV.
- Nothing here is bench-verified: BENCH_TEST §S has not been run. The
  independent adversarial review that HV-path changes get before their
  PR opens was run on 2026-10-02, after the first commit, and returned
  "ready" with two should-fix items. Both are in: the order `flat`
  before `dark` is pinned by a test, and the small-disc limit above is
  measured, written down and pinned.
- The baseline stop also ends DRY runs and electrical-only runs whose
  camera sees nothing (lamp off, lens cap on). BENCH_TEST §M, §O and §R
  now say what the camera must see. The only other way through is no
  camera frame at all, behind the existing default-No question (and,
  since 2026-10-03, the logged override, see the update above).

**Verification.**

- **Tests:** `tests/test_sldea_preflight.py` has 43 tests, with fakes
  for the camera, the signal generator and Tk. They cover the helper, the
  verdict tiers (on the real corpus baselines when `SLDEA_CORPUS_DIR`
  names them, on synthetic frames always), the default-button rule as a
  table and on the real dialog, the settings warning, and the real
  `_sldea_worker`: a flat baseline ends a DRY and a LIVE run with the
  same writes as ■ Abort, a normal one changes nothing, a check that
  raises does not stop the run, and a log call that raises at the stop
  still ends in the zeroing writes. Two came out of the review: `flat`
  is judged before `dark` (a black frame at mean 20 meets the gate), and
  a small disc on even paper reads flat at the measured size, with the
  framing advice in the message. One test each joins
  `tests/test_sldea_profile.py`, `tests/test_sldea_edge.py` and
  `tests/test_gui_tabs.py`.
- **Corpus:** of 899 frames the new verdict calls 26 flat (all of 10-01),
  20 clipped (as before) and 853 ok; the old verdict called 879 ok.
- **Mutation:** 40 mutants, each removing or weakening one guard: the
  flat tier and its place before `dark`, each non-default button rule,
  the second question, each log line, the worker's stop and the order of
  its stop flag, its exception handling, the frame hand-back, the drive
  it reports, the threshold, the window, the percentiles and the framing
  advice. All 40 fail at least one test. One further mutant from the
  review survives and is harmless: without the outer `if flat_stop:
  break` the loop makes one status tick and one 0.1 s poll sleep before
  the same zeroing writes.
- **Bench gate:** BENCH_TEST §S (flat frame refused, flat baseline stops
  a DRY run and a LIVE run with the Trek's HV disabled, a normal frame
  starts normally, the settings warning, Cancel leaves the camera alone)
  has to pass before this merges.

**Merged with #361 (2026-10-06).** This entry was written when the
pre-flight's frame was exposed with the Webcam tab's lock. #361 (the
camera pre-flight shoots under the run's own lock) changed that: the
frame is now taken under `sldea_run_lock`, the tab's lock with the
run's four controls on top, and the tab's lock is put back afterwards.
The merge keeps both PRs and resolves the overlap:

- The picture check is handed the lock the frame was taken under (the
  run's). That lock is built from the run's own values, so its bold *This
  preview was NOT taken with the run's settings* can no longer fire from
  the dialog. It stays in the Tk-free report for a caller that hands it
  another lock.
- The Webcam tab's live preview running on a different lock is said by
  #361's sentence, only for a camera with a device path (no other camera
  is stamped by anything). Like every warning, it costs the start button
  its default: `preflight_start_button(tab_mismatch=True)` gives
  `PREFLIGHT_START_LOCK_DIFFERS`, so Return starts only a clean
  pre-flight, as above.
- **Found in the merge review:** a camera value that is a built-in
  default (no readable box on the Webcam tab) showed a warning sign, but
  Return still started the run. `preflight_start_button(fallback=True)`
  now takes the default away from it too.
- The SLDEA tab's camera line now says the tab's *live preview* will not
  show what the run records (the pre-flight does), instead of the
  pre-flight preview. The pre-flight's log line tells a camera with no
  device path ("neither the pre-flight nor the run stamps them on it")
  apart from a lock that agrees.
- The baseline picture check reads the frame `_sldea_capture` returns,
  which in a video run is the stream frame (#359). The call no longer
  passes `vsign`, which #354 removed. In a video run a missing baseline
  frame is blamed on the stream, not on the Webcam preview: the run holds
  the camera.
- **Tests:**
  - #359's video worker tests start with the override, because their
    synthetic frames are flat by construction.
  - Two new tests run a LIVE video run without it: a flat stream stops at
    the baseline, with the SG zeroed and switched off before the recorder
    stops; a stream showing a disc runs to the end.
- **BENCH_TEST §S** is rewritten where the merge made it invalid. The
  flat baseline without the override is now a *covered start*: cover the
  lens right after starting from a good pre-flight. S5 checks #361's
  sentence and the new start label.
- An adversarial review of the merge found no blocker. It exercised the
  HV stop on the merged worker: a flat stream stops and zeroes the SG; a
  stream that dies before the baseline stops; a textured stream completes.


## Hand calibration: an untouched circle is not a fit, the hand view is contrast-stretched, and a frame with no picture says so first (2026-10-02)

**TL;DR:** on run `SLDEA_20261001_151016` the automatic disc fit refused,
the hand dialog showed a flat grey picture, and three circles the size of
its random starting circle were accepted as the px→mm anchor, 1.61x too
large. The hand modes now show a contrast-stretched view, refuse a circle
that was never moved, and open a frame with no usable picture on a "repeat
the test" notice with Cancel as the default. Since 2026-10-03 (owner
decision 19, sub-entry below) hand rounds more than 5 percent apart are
refused outright, with no override.

**Observation (run `SLDEA_20261001_151016`, re-measured 2026-10-02).**

- Capture was at exposure 3, gain 0 (`setup.txt`). The baseline spans
  **2 gray levels** in the central search window (p5 66, p95 68), and all
  26 frames of the run read 1 to 2. The other 873 frames in the corpus
  (15 runs) read 30 or more; the lowest is P3_7 at 30.
- The automatic fit refused: "no central dark region big enough to seed on
  (the paper reads 67 gray and nothing below it covers 0.2% of the search
  window)". So the dialog opened on the circle mode.
- The circle mode showed the **raw** frame. The display stretch was
  applied in the verify mode only, and its window rule refuses a step
  under 6 gray levels anyway. The disc is a step of about 1 gray level, so
  the picture was a flat grey field with a random circle on it.
- The log line:
  `mode=circle n=3 sigma=13.63% se=7.87% area_se=15.74% gate=0.40%
  verdict=OVER-GATE range=23.07% mean=623.73px
  diams=612.85,557.21,701.14px ... auto=none outcome=accepted-override`.
- The dialog spawns each round's circle at a random radius of 0.30 to 0.40
  of the search window's short side. At 1080p with `roi_frac` 0.85 that is
  a diameter of **550.8 to 734.4 px**. All three logged diameters sit
  inside that band. The disc is about 387 px (the science review's fit:
  386.6 px, its refuter's: 386.8 px), which is outside it. This is what
  three untouched spawns look like; it cannot be proved, because no centre
  or gesture was logged.
- Mean/true = 623.73 / 386.8 = 1.61, so every mm² would have been x0.385.
  Nothing was saved from the run (no anchor block, no areas), and A/A0
  would not have moved, since a scale cancels in a ratio.
- Why nothing stopped it. The size gate accepts 0.06 to 0.85 of the short
  side, and the spawn band is inside it by construction (the constants'
  own comment said "a raw spawn is always an acceptable (if wrong) fit").
  Enter banks rounds 1 to n-1. The SE gate and the missing cross-check
  both asked, defaulting to decline, and both were answered with the
  accept button. Nothing said "this picture is unusable".
- After acceptance the status line said `OVER GATE` and `NOT
  cross-checked`. The detection readout replaced it seconds later with a
  bare warning sign after the SE, and Save's line ("saved in ... data.csv
  updated") carried no warning at all. In `setup.txt` the anchor block
  held `se_pct` and the `NOT CROSS-CHECKED` guard note; the words
  OVER-GATE were only in `scale_calibration_log.txt`.

**Decision.** Four changes, all in the Edge Review calibration dialog.

1. **The hand modes show a contrast-stretched view.** With an automatic
   fit on the frame, the window is the verify mode's own, so the picture
   does not change when the operator switches method. With no fit (or a
   fit whose step is under the verify rule's 6 gray levels) it comes from
   the frame itself: p5 to p95 of the central search window, padded by
   0.45 of that spread on each side (`cal_content_window`). On the 16
   corpus baselines that is 9 fit windows and 7 percentile windows:

   | Baseline | Contrast | Hand view window (gray) | From |
   |---|---|---|---|
   | P3_2 | 44 | 161.1 to 181.9 | fit |
   | P3_6 | 33 | 123.8 to 137.2 | fit |
   | DOT_P3_1 | 41 | 119.5 to 138.5 | fit |
   | P3_5 | 44 | 126.2 to 209.8 | percentiles (fit step is 5 gray) |
   | P3_7 | 30 | 100.5 to 157.5 | percentiles (fit refused) |
   | 0806_151857 | 107 | 36.9 to 240.2 | percentiles (fit refused) |
   | 1001_151016 | 2 | 65.1 to 68.9 | percentiles (fit refused) |

   On the 2026-10-01 frame that window makes the disc visible: grainy, a
   coarse edge, but there.
2. **A circle round is refused while its circle is exactly where it was
   spawned** (`cal_untouched`): "Move the circle onto the edge of the disc
   first." By the button and by Enter. Exact equality, so one arrow nudge
   clears it; it tells "did something" from "did nothing" and judges
   nothing else. The two-point mode spawns nothing, so its untouched round
   is the one with fewer than two clicks, which was already refused; its
   message now reads "Click the two opposite edges of the disc first."
3. **A flat frame opens on a statement, not on a circle.** When
   `se.image_content` calls the frame flat (central-window p95 - p5 under
   20 gray levels, the shared rule) and there is no fit to verify, a
   notice comes first: "This frame shows no visible disc (contrast 2 gray
   levels). Calibrating by hand here would be a guess. Check the camera
   exposure and repeat the test." Cancel is the default; Enter, Esc and
   the close box all cancel, and Enter cancels even with the focus on the
   other button. "Look at the frame anyway" is a second, named button
   (a click, or Space with the focus on it) that opens the hand tools,
   with the statement kept on screen.
   A frame that is one single gray level (a lens cap, a saturated frame)
   has no window to stretch, so the hand tools show it as it is; the
   notice and the dialog then say "the plain picture" and do not promise
   a stretched view (`flat_view_text`).
   Cancel changes nothing, and the status strip then says which scale
   still stands (`flat_cancel_text`): `No new scale set; the earlier
   anchor (N px) is still in use` when the session holds one, `... the
   anchor recorded for this run (N px) is unchanged` when only `setup.txt`
   does, and `No scale set` only when there is neither. A plain calibrate
   never clears the session's anchor, so with the 623.73 px guess in place
   "No scale set" would have been false: the next Save still applies it.
   A re-anchor cancelled at the notice keeps the same sentence after its
   own `re-anchor cancelled` line.
4. **The record and the strip say what was accepted over.** The
   `guard:` field in `setup.txt` now adds, in words, `OVER-GATE: SE x% of
   diameter against the 0.4% gate - accepted anyway by operator`, `FLAT
   FRAME: contrast N gray levels, no visible disc`, and the display window
   the rounds were fitted on. The detection readout says `OVER GATE`
   instead of a bare sign. Save's status line (also the one shown when
   the plot or the overlays fail), the reuse line and the re-anchor line
   carry a caveat rebuilt from the anchor's own record (`anchor_caveat`),
   placed before the routine detail because the strip is one unwrapped
   line. It has two leads:

   | Lead | Said when | 2026-10-01 anchor |
   |---|---|---|
   | `SCALE NOT VERIFIED:` | nothing independent agreed with the anchor: `NOT cross-checked`, `cross-check OVERRIDDEN`, or a flat frame | yes: `hand rounds OVER GATE (SE 7.87% of diameter, limit 0.4%), NOT cross-checked (no automatic disc fit)` |
   | `SCALE CAVEAT:` | the cross-check was clear and the only flag is the SE gate | no |

   The quiet lead exists because three honest rounds are over the SE gate
   about 7 times in 10 (28.9 % of 100 000 simulated sets pass at sigma
   1.05 %, through `calibration_stats` and `se_ok`). "NOT VERIFIED" on an
   anchor whose cross-check passed would be false, and saying it on most
   honest anchors would wear the words out for the run that needs them.

**What did not change.** The SE gate (0.4 %), the anchor guard (1 %),
their order, their prompts, their defaults, and the override. The size
gate. The spawn band. The verify mode and its window rule
(`cal_stretch_window`). The blindness of the rounds: nothing about an
earlier round or the fit's diameter is shown. `scale_calibration_log.txt`
keeps its format. The stretch is a lookup table on the throwaway display
crop; a diameter is circle geometry or two click positions in image px.

**Limits.**

- The stretch changes what a person sees, so it can change where they put
  the mark. Every hand-repeatability number on record (sigma about 1.05 %
  circle, 2.09 % two-point, 2026-08-06) was measured on the RAW view. No
  person has been measured on the new one. The window is written into the
  `guard:` note so the two eras can be told apart.
- How far the picture's edge moves was measured by proxy: the half-height
  of the median radial profile, on the raw luminance and on the displayed
  one, for the 10 baselines that have a fit to take a centre from.
  The **percentile window** keeps the half-height within 0.3 % of diameter
  of the raw one on all 10. The **fit window** does not: it is narrow and
  clips the paper, and on DOT_P3_1, P3_2, P3_6 and 0729_104531 the
  displayed half-height sits 0.9, 1.7, 2.2 and 2.8 % of diameter INSIDE
  the raw one (the other four discs: under 0.6 %). Against the automatic
  fit neither view is closer: the mean offset over the 8 disc baselines is
  0.64 % with the fit window, 0.85 % raw, 0.92 % with the percentile
  window. The fit window is only used where a fit exists, so the
  cross-check prompt still stands behind those rounds; the no-fit
  fallback, which is the path this entry is about, gets the percentile
  window.
- The untouched check stops a round nobody fitted. It does not stop a
  careless one: nudge each circle one px and the rounds bank. The SE gate
  and the cross-check prompt are still what stands behind that.
- A flat frame can still be calibrated through three deliberate steps
  (the notice, then both prompts). That is on purpose: the owner has to be
  able to inspect such a frame, and removing the override is not this
  entry's decision (next section).
- The percentile window is per channel, like the verify mode's, so a
  colour cast is possible on a colour frame.

**Owner decisions, not taken here.**

- *Should an anchor that is both over the SE gate and not cross-checked be
  refused outright?* It would have stopped 2026-10-01. But three honest
  rounds at the measured hand sigma of 1.05 % have SE 0.61 %, which is
  also over the 0.4 % gate, and a 3-round set passes that gate about 29 %
  of the time (science review S42). On a refused-fit run there is no
  cross-check either, so the rule would refuse about 7 in 10 honest
  3-round anchors on exactly the runs that need a hand anchor.
  *Answered 2026-10-03 (decision 19): refuse on the range, not on the
  SE. See the sub-entry below.*
- *Which window should the hand modes use when a fit exists?* Shipped:
  the verify mode's, so the picture is the same in all three methods. The
  percentile window would not move the half-height (previous section),
  at the cost of a picture that changes when the method does.
- The notice says "no visible disc". On the stretched view the 2026-10-01
  disc is visible. The sentence is true of the raw frame and of the
  recommendation (repeat the test); whether it should say "too dark to
  measure" instead is a wording call.

**Verification.** `tests/test_sldea_calibration.py` (69, 7 new, headless)
pins the arithmetic: the flat rule, the percentile window, the untouched
test against every gesture's smallest step, the statement and what it
says the view is, the Cancel wording, the caveat and its two leads.
`tests/test_sldea_edge_gui.py` (63, 9 new, needs a display) drives the
dialog: the refusal by button, by Enter, on the last round's Finish and
after Back, with a different scripted spawn for every round so that a
dialog remembering only its first spawn fails; the two-point refusal;
the notice with Enter cancelling from either button and with the window
grab refused, then the second step through both prompts to a record that
says OVER-GATE, FLAT FRAME and the window; a single-gray frame shown
plain and said to be;
Cancel at the notice with a session anchor, with only a recorded one and
on the re-anchor route; no notice on a faint frame the fit still found a
disc on (step 15 gray); the Save strip, with the plot failing and with an
honest over-gate anchor; a committed re-anchor's strip; and the same
gestures recording byte-identical diameters with the stretch on and off,
in both hand modes. That last case runs on a frame with a bright band
beside the disc, where the fit window (153.75 to 201.25) and the
percentile window (133.5 to 255) are different numbers, so it also shows
which of the two the hand modes take when a fit exists. Each new
behaviour was also switched off in a scratch copy to confirm its case
fails (31 of 31 mutations caught). On a copy of the real 2026-10-01 run
the dialog opened on the notice, three Continue presses on the spawns
banked nothing, and Cancel with the 623.73 px guess in the session left
it in place and said so. Run on Windows (OpenCV 4.13) only; the
Linux-Tk keyboard and messagebox behaviour is not bench-verified yet
(follow-up checks in #347).

### The range cap: hand rounds more than 5 percent apart are refused outright (2026-10-03, owner decision 19)

**TL;DR:** the 2026-10-01 set (three circles 23 percent apart) could
still be accepted through the two prompts. Hand rounds that differ by more
than 5 percent of their mean are now refused outright: the only choices
are "measure again" or cancel. Sets under the cap meet the same SE gate,
anchor guard, prompts and overrides as before.

**Observation.**

- The 2026-10-01 rounds were 612.85, 557.21 and 701.14 px: range 143.93 px
  on a mean of 623.73 px, 23.08 percent. The SE gate asked ("Rounds
  disagree", SE 7.87 percent against 0.4) and was answered "accept as
  measured"; the missing cross-check asked and was answered "use anyway".
  Both are decisions the dialog lets the operator take, and the 2026-10-02
  entry kept them on purpose.
- What separates that set from an honest one is the range, not the SE.
  Through `calibration_stats` and `se_ok` on 200,000 simulated sets per
  cell (2026-10-03, not in the repo): at the circle mode's
  measured per-fit sigma of 1.05 percent, an honest 3-round set has a
  range over 5 percent 0.18 percent of the time (5 rounds 0.68, 8 rounds
  1.76). Three untouched spawns at 1080p land under 5 percent only 8.3
  percent of the time (five spawns, 0.4).
- The SE gate never lets a range over 5 percent through on its own: the
  largest range that passes it is 0.4 x d2(n) x sqrt(n), 1.17 percent at
  n = 3 and 3.22 percent at n = 8. So every set the cap refuses was
  already over the SE gate. The cap takes the override away from those
  sets and touches nothing else.
- The cost sits in the two-point mode. Its one measured sigma is 2.09
  percent (SLDEA_MEASUREMENT 2.1a, one session), so the expected 5-round
  range is d2(5) x 2.09 = 4.86 percent, just under the cap: 44 percent of
  honest 5-round two-point sets at that sigma are refused (3 rounds 21, 8
  rounds 69). In the circle mode the cost is under 2 percent of sets at
  any round count in the table.

**Decision (owner, 2026-10-03, decision 19).** One new constant,
`se.CAL_RANGE_CAP_PCT = 5.0`, and one new step in `finish()`.

1. Before the SE gate: when the recorded range (`spread_pct`, 100 x (max
   - min) / mean, the number the log already writes as `range=`) is
   strictly more than 5, the dialog says "The three rounds differ by 23.1
   percent; more than 5 percent cannot be trusted. Measure again, or
   cancel." Yes = measure again, which starts the set over blind, the
   same as a mode change. No = cancel, the default; Enter cannot reach the
   dialog underneath (the same `ask` helper as every prompt). No answer
   accepts. The SE gate's "accept as measured" and the cross-check's "use
   anyway" are never shown for such a set, because the set never reaches
   them. The count is in words ("three", "five"); past ten it is digits.
2. The prompt and the dialog behind it quote the range as a percentage
   only, no diameter and no mean, so a refit stays blind. Same rule as the
   SE gate's prompt.
3. The log line records the verdict: `verdict=OVER-CAP
   outcome=refused-cap`, in the same fields and order as every other
   line, and the log header says what the word means. The verdict word
   now comes from one function, `se.cal_verdict`, used by the dialog's log
   line and by the re-anchor record, so the two cannot drift. A re-anchor
   record built from a stored anchor whose range is over 5 percent reads
   OVER-CAP too: that is what its rounds were, and `outcome=` says what
   was done with it.
4. After cancel the status strip says which scale still stands, in the
   flat notice's own words (`scale_stands_text`, lifted out of
   `flat_cancel_text` unchanged), then the refusal without its choices
   (`cap_refused_text`). The Detect route does not overwrite it with the
   generic "gated" line, and the re-anchor route keeps it after its own
   "re-anchor cancelled" line.
5. Strictly more than 5: a set at exactly 5.00 percent is not refused. A
   range that would print as "5.0" is printed to two decimals so the
   sentence can never read "5.0 percent; more than 5 percent".
6. The cap needs no d2 factor, so a round count outside the table (nine
   rounds, say) is still capped; such a set under the cap stays
   UNJUDGEABLE, as before.
7. The untouched-circle rule of the 2026-10-02 entry stays as it is (the
   "plus" in decision 19).

**What did not change.** For every set with a range of 5 percent or
less: the SE gate (0.4 percent), the anchor guard (1 percent), the
cross-check, their order, their prompts, their defaults and their
overrides. A 4 percent set reaches "Rounds disagree" and then the guard
exactly as before, with the same answers. The verify mode has no rounds
and is not capped. The spawn band, the size gate, the hand view, the
`setup.txt` fields and the log line format.

**Limits.**

- The cap judges plausibility, not precision. A careless set that stays
  within 5 percent still reaches the SE gate and can still be accepted
  over it, with the record saying so, as before.
- The two-point cost above. Shipped as one number for both hand modes;
  whether the two-point mode should get its own cap is an owner call.
- Anchors recorded before 2026-10-03 with a range over 5 percent keep
  their record and their `se_pct`; `sldea_diag` reads them as before. Only
  a new re-anchor record on such a run will carry OVER-CAP.
- No person has measured the two-point mode since 2026-08-06, so the 44
  percent figure rests on one session's sigma.

**Verification.** `tests/test_sldea_calibration.py` (73, 4 new,
headless) pins: the cap verdict on the incident set and not on a 4
percent set; the strict inequality at 5.00 and 5.01; nine rounds capped
without a d2 factor; the proof that the SE gate's largest passing range
is under the cap for every n in the d2 table; the wording, that it is
ASCII and carries no diameter; the log line in the usual field order, the
header, and the re-anchor record; and the strip's cancel sentence with a
session anchor, with only a recorded one, and with neither.
`tests/test_sldea_edge_gui.py` (64, 1 new, needs a display) drives the
real dialog with the incident set scaled to the fixture (122.57, 111.44,
140.23 px, range 23.08 percent): the old override script (No, Yes) in the
circle mode with a fit, where only the refusal is asked and the log line
says OVER-CAP; the circle mode with no fit, through "measure again" (the
set restarts on round 1 with nothing banked), a second refusal and
cancel; the two-point mode with five chords; a 4 percent set reaching
"Rounds disagree" and the guard with the same answers; the Detect route;
and the re-anchor route on a saved run, data.csv and the anchor block
untouched. The existing dialog cases that used sets 14 to 35 percent
apart to reach the SE gate now use sets 3.8 to 4.4 percent apart, so
they still reach it. The two-point part runs at random rotations, so
its range is pinned as "between 20 and 27 percent, and the same number
the log line records", not as one value. Each behaviour was switched off
in a scratch copy, 16 of 16 caught by a named test: no cap; cap at 25
percent; inclusive at 5.00; verdict left OVER-GATE; the mean quoted on
the prompt; Yes accepting the mean; default Yes; cap after the SE gate;
refused set unlogged; strip not written; Detect overwriting the strip;
re-anchor dropping the reason; measure again keeping the banked rounds;
count in digits; two-point sets uncapped; re-anchor record ignoring the
cap. The incident was replayed on a scratch copy of the real run with its
three logged diameters scripted as the fits and the old answers (No, Yes)
queued: the notice, then the dialog, then one question, no anchor, one
`verdict=OVER-CAP outcome=refused-cap` line, setup.txt and data.csv byte
for byte as they were. The batch harness over the 16-run corpus (899
frames) matches main's baseline exactly, as it should: the cap lives in
the dialog and the harness never opens it. Run on Windows (OpenCV 4.13)
only; the Linux-Tk keyboard and messagebox behaviour is not
bench-verified yet (follow-up checks in #347).

## Edge Review's candidates are Tol cyan, blue, yellow and white, each outline on a black halo 1 px wider on each side (2026-10-19)

**TL;DR:** the review card's candidates A, B, C and D are now Tol cyan,
blue, yellow and white, replacing Material colors whose B and D were nearly
the same color under color blindness. Every outline on the card is drawn
over a black line 1 px wider on each side, so an outline now covers 4 px
(5 px selected) instead of 2 px (3 px). Nobody has checked yet whether the
wider outlines change which candidate an operator picks; that is a bench
look (`#450`, listed in `#369`).

**Observation.**

- With the simulator in `tests/test_sldea_preview.py` (worst-case
  CIEDE2000 over normal and Machado-2009 deutan, protan and tritan vision;
  house floor 18), the Material set's B `#2196f3` and D `#e040fb` were
  3.05 apart (deuteranopia).
- The frame in the manual's Edge Review shot (run P3_6_2.5mL_20260729)
  sits near gray 147 (median of the frame area). Alone on gray 147, Tol
  cyan, blue and yellow reach 1.67, 1.53 and 1.57:1, under the 3:1 WCAG
  minimum for graphics. Black reaches 6.84:1 there, and each of the four
  colors stands off black by 4.46:1 (blue) or more.
- Drawn outline by outline, a later outline's halo blacks out an earlier
  one's color wherever two candidates run within a few px, as A and C do
  on one arc in the manual's shot. At 2 px apart the per-line version lost
  553 px of A's line.

**Decision.**

- `CAND_COLORS` (sldea_edge_gui.py): A `#66CCEE`, B `#4477AA`, C
  `#CCBB44` (Tol bright), D `#FFFFFF` (Tol high-contrast). Worst pair: A
  vs D, 19.14 (protanopia).
- The card draws in three passes: every halo (`CAND_HALO`, black, line
  width + 2), then every colored line, then the letter tags. Line widths
  are unchanged: 3 px selected, 2 px others, 1 px for a staged D beside a
  committed one.
- Each swatch in the Candidates list has a 1 px black border. Its letter
  is black, except on B's blue, where black is 4.46:1 and white 4.70:1
  against the 4.5:1 text minimum, so B's letter is white (`CAND_LETTERS`;
  review fix, 2026-10-20).
- The hand tracer takes the new colors but no halo. It is where points are
  placed on the edge, the case `#215` measured: a 3 px stroke along a soft
  edge moved hand-placed calibration points by +2.07 % in diameter. Its
  dashed overlays stay under 3:1 on gray 147 (1.53 to 1.67:1), each above
  the color it replaces (1.02 to 1.37:1).
- Only drawing changes. Nothing Edge Review measures or saves does.

**Not measured yet (bench look in `#369`, section 1).**

- Whether the wider outlines change which candidate an operator picks.
  `#215` measured hand placement, not the choice between candidates.
- The swatch row on the Linux bench fonts. On Windows at 96 dpi the border
  takes 2 px of the row's 17 px slack.

## Edge Review says what went wrong at capture before the review starts, and Save keeps the runner's notes (2026-10-02)

**TL;DR:** picking a run in Edge Review now shows a "Run health" strip
that says in plain sentences whether the pictures are usable and what went
wrong at capture; it is advice and blocks nothing. Save no longer erases
the notes the runner wrote at capture. Since 2026-10-03 the auto-process
does not press Detect on a STOP run, a watchdog stop is a confirmed
breakdown unless its reading was the off-screen sentinel, and the monitor
log adds advisory notes.

### 2026-10-03: `--auto` holds on a STOP, the watchdog's trip row confirms, the monitor log advises (decisions 16 and 17)

**TL;DR:** when the SLDEA tab's auto-process opens Edge Review on a STOP
run, Detect is no longer pressed for you; the canvas says why and the
button still works by hand. A run the live watchdog stopped is a confirmed
breakdown at its trip row, unless the reading that tripped it was the
scope's off-screen sentinel. Streaks in the monitor log (`telemetry.csv`)
become advisory notes that never mark a breakdown or rename a frame.

**Observation (code read and corpus measured 2026-10-03).**

- The runner writes the reading that tripped the watchdog to `run.log`
  (`BREAKDOWN CONFIRMED — I=-240 µA sustained >3s`, or `I=OFF-SCREEN
  (clipping); ...`) and to a `telemetry.csv` event row (`i_status` `ok` or
  `offscreen`). The `data.csv` trip row (tag `breakdown`, `WATCHDOG` note)
  holds a fresh read taken with the frame hundreds of ms later (`gui.py`,
  trip branch of `_sldea_worker`; `sldea_profile.TelemetryLog.event`).
- In the Assctuator replay the current stays off-screen 9.5 s past a 3 s
  trip, so a blank trip-row cell is the expected shape of a hard short. The
  sentinel alone is not proof of a large current: both 2026-08-05 runs
  returned it at 0 kV.
- `breakdown_flags` read only `measured_uA`, so a trip on a clipped
  current left no flag; Assctuator and Assctuator2, the corpus's two
  destroyed devices, got none. No corpus run holds a trip row (0 of 16).
- The monitor log at `breakdown_dev_ua` = 20 µA, rest = the median of the
  0 kV samples (-16.0 µA on four runs, -1.05 µA on 1001_151016), holds
  these streaks and none in the 3829 samples of the two healthy logs:

| Run | samples | streaks at 20 µA from rest | note lands on |
|---|---|---|---|
| Assctuator | 90 | 2 samples at 1.5 s, 0.15 to 0.20 kV, 112 µA from rest; 24 off-screen samples from 36.6 s for 12.9 s, 0.66 to 1.00 kV, to the end of the log | rows 1 (0.5 kV) and 3 (1.0 kV, the torn frame) |
| Assctuator2 | 461 | 4 off-screen samples from 248.4 s, 1.7 s, 4.42 to 4.50 kV | row 17 (4.5 kV, the destroyed frame) |
| SquareStack-1 | 649 | 636 samples from 7.2 s to the end, 267 off-screen, up to 800 µA from rest | row 1 (0.5 kV) |
| 0806_151857 | 3456 | none | none |
| 1001_151016 | 373 | none | none |

**Decision.**

1. **Decision 16: `--auto` holds its Detect press on a STOP.** The 300 ms
   press is not scheduled when `run_health` holds a `stop`, because on the
   2026-10-01 run it opened the modal scale dialog over the strip. The
   canvas and the status line say "Automatic detection was NOT started" and
   "Auto-process held". No button is locked, and a run with no STOP, or one
   opened by hand, behaves as before.
2. **Decision 17, the trip row.** `breakdown_flags(..., rundir=None)` takes
   the run folder (Edge Review and `sldea_plot` both pass it, so they
   agree). A trip row (`is_trip_row`) is CONFIRMED, reason `breakdown?
   watchdog trip (I -240uA, telemetry.csv)`, with the reading taken from
   `telemetry.csv` first and `run.log` second (`trip_verdict`). The one
   exclusion is the off-screen sentinel: the row gets an advisory saying so
   and nothing is marked from the trip alone, because a mis-ranged current
   channel would otherwise become a confirmed breakdown. A trip whose
   reading is on record nowhere (a run from 2026-07-24 to 2026-08-03,
   before either sidecar existed, or a damaged folder) confirms on the
   watchdog's note, `(reading not on file)`. Every other row keeps the current-confirmed semantics and the
   area-only fallback under 5 readings (decision 18).
3. **Decision 17, the monitor log, advisory only.** A sample is away when
   it is off-screen or at least `breakdown_dev_ua` from rest; a streak is at
   least `TELEMETRY_STREAK_MIN = 2` consecutive away samples (one sample is
   about 0.5 s at 2 Hz). Each streak's note (`monitor log: current
   off-screen for 12.9 s from 36.6 s into the run (0.66 to 1.00 kV, 24
   samples, to the end of the log)`) goes on the first row whose picture was
   taken at or after the streak began. It rides the annotation channel at
   Save, never renames a frame and never confirms.
4. **The strip and the plot say what the flags do.** The `watchdog_trip`
   sentence uses the same `trip_verdict`; `sldea_plot` draws the trip row
   as confirmed and the streaks as advisory diamonds (the table above).
5. **The review card shows a note whole or says it is cut (2026-10-04).**
   The info panel is a fixed 5-line box (`INFO_LINES`, #179) with two lines
   left for a note; three of the four corpus notes needed six (596 to 836 px
   of text at a 306 px wrap). `se.short_note` gives the card the same facts
   in the order time, kV, current, counts (`monitor log: 36.6 s to the end
   (12.9 s), 0.66 to 1.00 kV, off-screen, 24 samples`); `fit_lines` cuts
   with an ellipsis and the panel's tooltip holds the full text. Save still
   writes the long form. All four short notes (424 to 568 px, budget about
   580 px) fit whole on the Windows font.

**Verification.**

- Decision 16: `tests/test_sldea_edge_gui.py` holds the press on a STOP run and lets a press on the real Detect widget through.
- Trip row: `tests/test_sldea_edge.py` covers a reading on file, the sentinel, nothing on file and under 5 readings; 9 mutants, all killed.
- Monitor log: on the 16 runs, the same 32 confirmed flags with and without the folder, plus the 4 notes above and no new flag.
- Strip and plot: the strip sentence and the rename plan are checked in every trip case; the new plot diamonds were not looked at in a figure.
- Card: every corpus note drawn on the real card fits `INFO_LINES`; `wrap_lines` matches the real label on 400 random strings.

**Open questions (Anatol's call).**

- `TELEMETRY_STREAK_MIN = 2` is chosen, not measured. At 2, Assctuator's
  2-sample excursion at 0.15 to 0.20 kV becomes a note on its 0.5 kV row.
- A trip with nothing on file confirms, as decision 17 is worded. The
  conservative reading (not confirmed, with a note) is one branch in
  `trip_verdict`.

### 2026-10-02: the strip, and the runner's notes through Save

**Observation (the 16-run corpus, 899 frames, measured 2026-10-02).**

- The 2026-10-01 run was calibrated by hand on a blank picture and
  reviewed to an empty queue. Every fact that should have stopped that was
  on disk and none was on screen: `setup.txt` says `exposure 3`, `data.csv`
  has 26 rows and 8 `V_Out off-screen (clipped)` notes, `run.log` says
  `run aborted: 26/34 frames`, and `telemetry.csv` has `v_status =
  offscreen` on 66 of 205 voltage samples. Edge Review read none of them.
- Its frames span 1 to 2 gray levels (p95 minus p5 of the central search
  window); every other corpus frame spans 30 or more (lowest P3_7, 30).
- The two 2026-08-05 baselines have 77.0 % and 72.8 % of the window at or
  above 250 gray; the other fourteen have 4.0 % or less.
- `apply_results` rebuilt the notes cell of every reviewed row, so Save
  erased the runner's note: 117 rows in six runs carry one, and 0 of 117
  survived two reviewed Saves.

**Decision.**

1. **`se.image_content` and `FLAT_CONTRAST_GRAY = 20`:** p95 minus p5 of
   the central window, one number for "is there a picture", set in the
   empty gap between 2 and 30.
2. **`se.run_health(rundir, run=None)`**, pure and headless, returns
   `stop`, `warn` and `info` items, `stop` first, each a sentence a
   first-year student can act on. `stop`: `no_run_csv`, `baseline_missing`,
   `baseline_unreadable`, `image_flat`. `warn`: `image_saturated` (25 % or
   more at or above 250, in the gap between 4.0 and 72.8 %),
   `disc_fit_refused` (suppressed under `image_flat`), `kv_missing`,
   `ua_missing`, `ended_early`, `watchdog_trip`, `frames_missing`,
   `frames_renamed`, `frames_not_taken`, `telemetry_i_offscreen`. `info`:
   `dry_run`, `kv_sign`, `telemetry_v_offscreen`, `setup_missing`.
   `kv_sign` says not to change any HV setting, because ticking "Trek
   inverts" flips the live polarity. `ua_missing` says that under 5 current
   readings (`HEALTH_MIN_UA_ROWS`) an area collapse alone confirms and
   renames, as on both 2026-08-05 runs and Assctuator.
3. **The strip.** Under the toolbar, five lines with its own scrollbar, so
   only its content changes between runs. Each item opens with a symbol and
   a word (`✘ STOP`, `⚠ WARNING`, `(i) NOTE`, `✔ OK`); the Paul Tol color
   only repeats it. `stop` sentences also lead the empty canvas and the
   scale dialog's banner, whose hand line then says to press Cancel if the
   STOP says not to measure. Detect and Save are not gated.
   - The modal dialog (1020 x 826) covers 910 of the strip's 1290 px; the
     added banner (66 against 36 px) comes off the picture, so the dialog
     keeps its size and Cancel stays on screen.
   - The window grows by the strip's 85 px (760 to 845), so the canvas
     stays 983 x 648 at the default width instead of 983 x 563. On a short
     screen the strip drops to 4 or 3 lines (`_fit_short_screen`) and the
     image shrinks rather than being cut. With the screen height forced on
     Windows: 583 against 648 px of image at 900, 562 against 632 at 864,
     505 against 560 at 768, all whole; at 720 the cut below the fold goes
     from 35 px to 0, at 600 from 155 to 50.
4. **The runner's notes survive Save.** `RUNNER_NOTE_PREFIXES =
   ('WATCHDOG', 'V_Out ', 'I_Out ')` whitelists the runner's tokens, kept
   in front of the rebuilt part of a reviewed row. A whitelist, because
   keeping everything but `edge:` would keep stale `area dip` and `pair
   mismatch` notes. A row nothing was added to keeps its cell byte for byte
   (899 rows: 0 changed), which the scale-only re-anchor relies on.

**What the checks say on the 16 runs** (0.04 to 0.14 s per run). The
2026-10-01 run is the only `stop`; seven runs fit the strip's five lines.

| Run | stop | warn | info |
|---|---|---|---|
| DOT_P3_1, P3_2, P3_3, P3_5, P3_6, 0729_104531 | none | `kv_missing` (48 of 80, readings stop above 4.00 kV) | `kv_sign` |
| P3_7 | none | `disc_fit_refused`, `kv_missing` | `kv_sign` |
| 0723_152205 | none | `kv_missing` (41 of 48, stop at 1.00 kV) | `kv_sign` |
| 0723_233451 | none | `kv_missing` (67 of 76), `ended_early` (77 of 101, no run.log) | `kv_sign` |
| 0805_102417 | none | `image_saturated` (77 %), `disc_fit_refused`, `kv_missing` (all 21), `ua_missing` (all 22), `ended_early` (22 of 61) | none |
| 0805_103546 | none | `image_saturated` (73 %), `disc_fit_refused`, `kv_missing` (all 50), `ua_missing` (all 51), `ended_early` (51 of 61) | none |
| 0806_151857 | none | `disc_fit_refused`, `kv_missing` (27 of 59), `ended_early` (60 of 61) | `kv_sign`, `telemetry_v_offscreen` (808 of 1773) |
| 1001_151016 | `image_flat` (contrast 2) | `kv_missing` (8 of 24, stop above 2.00 kV), `ended_early` (26 of 34, Abort) | `kv_sign`, `telemetry_v_offscreen` (66 of 205) |
| Assctuator | none | `disc_fit_refused`, `ua_missing` (1 of 4), `ended_early` (4 of 41), `telemetry_i_offscreen` (24 of 90, from 37 s, 0.66 kV) | `kv_sign` |
| Assctuator2 | none | `kv_missing` (1 of 17), `ended_early` (18 of 41), `telemetry_i_offscreen` (4 of 461, from 248 s, 4.42 kV) | `kv_sign`, `telemetry_v_offscreen` (12 of 243) |
| SquareStack-1 | none | `kv_missing` (8 of 24), `ua_missing` (9 of 25), `telemetry_i_offscreen` (267 of 649) | `kv_sign`, `telemetry_v_offscreen` (115 of 343) |

**Verification.**

- Health checks: each on a synthetic run folder in `tests/test_sldea_edge.py` (99 pass), the current sentences held against `breakdown_flags` on both sides of 5 readings.
- Strip: `tests/test_sldea_edge_gui.py` (62 pass) on a real window at 864, 768 and 720 px, and the scale dialog on blank and refused-fit runs.
- Runner notes: two Saves through the real Save button; 117 of 117 corpus notes kept; 70 mutants of this part's code, all caught.
- No bench gate (analysis side only, no instrument I/O, no capture or HV code). The strip layout and the Tk dialogs were exercised on Windows with OpenCV 4.13; the four lab-PC looks listed in #346 are follow-ups, not gates.

**Open questions (Anatol's call).**

- `FLAT_CONTRAST_GRAY = 20` is not tuned: noise-free synthetic discs 10 to
  19 gray levels below their paper are called blank while `baseline_disc`
  still fits them. No real frame is in that band.
- Under 5 current readings the legacy area-only rule still confirms and
  renames frames (three corpus runs); whether such a run should rename at
  all is not decided.
- Measured against commanded voltage is not checked (Assctuator's 1.00 kV
  frame reads 0.17 kV), but 13 of 16 readings in the two 07-23 runs miss
  0.12 kV + 3 % from scope faults, so a tolerance must scale with V/div.
- `data.csv.bak` is overwritten by every Save, and hand-typed notes on a
  reviewed row are still dropped. Lab display heights are not recorded.

## The tracker follows the disc to the shoulder, a clean tracker beside a patch mate is spared, and a Save stamps the window (2026-10-03)

**TL;DR:** the boundary tracker now searches out to 1.70 times the resting
radius and accepts fits up to 1.75 (it was 1.38 and 1.3), so the flat
shoulder frames just before buckling get a real edge instead of only patch
tiers, and no already-accepted campaign value moves more than 0.21 %. A
clean tracked frame is no longer sent to review only because the other
snapshot of its landing is a patch; the patch stays queued. Every Save
writes the two limits into `setup.txt` and the tidy CSV, once per run.

**Observation.** The review copy's 16 run folders (899 frames), OpenCV
4.13, detection replayed as Edge Review runs it on the 2026-10-02 estimator.

- *The window* (science review finding S51). `_disc_fit_candidate` refused
  an ellipse above 1.3 r0 (1.69x area) and `_disc_rays` searched only to
  1.38 r0, under a comment that called 1.25x area the full ramp; the
  campaign discs reach 2.25 to 2.34x. Thirteen shoulder frames on DOT_P3_1,
  P3_2, P3_3 and P3_6 (4.5 to 6.5 kV) were refused by the gate alone and
  sat in the queue with only patch tiers at 0.01 to 1.5x A0. On wrinkled
  frames whose edge had left the window, the argmax took an inner step.
- *The pair cap* (findings S37/S40). Tracked frames with a clean audit sat
  in review only because the other snapshot of their landing was won by a
  patch tier (`tex-ratio` or a `diff-*` region).
- *The record.* The window and gate are constants, not settings (owner
  decision 11), and they moved under the same `area_estimator: 2`. On the
  wrinkled queue frames P3_2 r38, r39 and P3_6 r39 to r43 the two windows
  read +8 to +16 % apart, so a row accepted from the queue could not say
  which window measured it.

**Decision.**

- *`DISC_FIT_R_MAX = 1.75`, `RAY_WIN_HI = 1.70`, `RAY_REACH = 1.8`
  (unchanged)*, module constants with the measured facts beside them. A ray
  that meets foil or leaves the frame anywhere inside 1.8 r0 is not read at
  all, so the window can never put a strip edge under the fit. Not taken: a
  window anchored to the last accepted landing (the refuter measured it
  shifting ten accepted DOT frames by +7 to +10 % with no ground truth).
- *A pair mismatch spares a tracked member with a recorded audit verdict
  that tripped neither gate and no review-only tag, when every mate is a
  patch tier.* It keeps its own confidence (no bonus) and is tagged
  `pair_mate_patch`; the patch member stays capped, so the landing still
  reaches the queue. The rule relies on nothing else and does not know why
  the snapshots disagree. A tracker with no verdict (fewer than 12 open
  audit rays) or with a review-only tag (`ray_one_sided`, `ray_trim_share`,
  owner decisions 2 and 9; the exemption reads `REVIEW_ONLY_TAGS`, as the
  agreement branch does) is capped as before, as are both-tracker and
  tracker-versus-resting pairs. Not taken: agreement within one method
  family, which would let SquareStack-1 L6 pre (a 0.23x A0 tex patch beside
  a bias-tripped tracker) auto-accept.
- *Every Save stamps the two limits, per run (owner decision 6).*
  `ray_win_hi: 1.7` and `disc_fit_r_max: 1.75` join `STAMP_KEYS`
  (`TRACKER_LIMIT_KEYS`, from `tracker_limits()`, the constants the
  tracker in this process reads) as plain `key: value` lines between the
  baseline provenance and the library versions; `load_settings` never
  returns them and a trace-only Save keeps the recorded ones. The tidy CSV
  carries both after `numpy_version` wherever `area_estimator` is filled
  (a `disc-fit` row with an area). No caption line. `area_estimator: 2`
  with no limit lines means the 1.38 / 1.3 window: the 2026-10-02
  estimator is the only code that wrote version 2 without them.

**Evidence.** Corpus auto / review / reject: 472 / 328 / 99 on `main`,
451 / 349 / 99 with the 2026-10-02 estimator, 458 / 342 / 99 with this
entry. Against the estimator, 15 frames change status:

- 11 review -> auto, each outline checked on the ink edge at 1:1 on six
  azimuths: DOT_P3_1 r49 (6.25 kV post, 1.701x A0, conf 0.88); P3_2 r35
  (1.665; its mate r36 is now tracked, so the pair confirms); P3_3 r37 to
  r40 (4.75 and 5.0 kV, 1.659 to 1.727, conf 0.99); P3_6 r31, r50 and
  233451 r37 (audit no-step now under its 15 % gate); P3_3 r46 and P3_5
  r46 (the pair exemption).
- 4 auto -> review: P3_6 r32 and r48 (audit no-step 16.1 % and 15.4 %);
  233451 r43 (8 rays jump from 0.91 to 1.52 r0, ratio 1.248 -> 1.261,
  audit no-step 21.3 %); SquareStack-1 r21 (a 0.17x A0 tex patch, now
  beside a tracker at 1.305, a 154 % mismatch).
- Already-accepted values, 447 frames auto on both sides: median move
  0.00 %, 90th percentile 0.02 %, none above 1 %, maximum 0.21 % on a
  campaign run (P3_6 r74) and 0.95 % on retired 152205 (r30). The baseline
  rays are unchanged ray for ray on every campaign run and on 152205,
  233451 and 104531 (360 rays, maximum difference 0.000 px); the movement
  is on the frame side, where a stronger step beyond 1.38 r0 takes a few
  rays that the sustained-step test or the 2.5 sigma trim then drops.
- The pair exemption fires twice, both one-sided mid-hold collapses (P3_3
  L23, P3_5 L23): the post-ramp r45 is a buckled membrane only a tex-ratio
  patch outlines (1.84x and 1.55x A0), the pre-ramp r46 a smooth collapsed
  disc the tracker reads at 1.217 (conf 0.80, no-step 2.1 %, bias 0.1 px)
  and 1.242 (conf 0.91, 4.4 %, 1.3 px), consistent with the next landing's
  1.204 and 1.229. The review-only condition reaches no corpus frame (the
  replay is identical field for field with and without it).
- Decision 9 still sends two shoulder frames this window reaches to a
  human, the tracker as candidate A: P3_2 r36 (1.723x A0, trim share
  0.2021) and P3_5 r32 (1.472, 0.2405).
- Auto-accepted peaks, estimator -> this entry: DOT_P3_1 1.557 -> 1.701,
  P3_2 1.575 -> 1.665, P3_3 1.584 -> 1.727, P3_5 1.281 unchanged, P3_6
  1.532 -> 1.510.

**Limits.**

- The window stamp is per run and cannot say which window measured a kept
  review-queue row. A Save rewrites only the rows decided in that session,
  so a queue row kept from an earlier pass keeps that pass's px under the
  later stamp, and `stale_estimator_rows` keys on the version alone. If
  the window moves again, a re-saved run's kept rows must be re-reviewed;
  a per-row tag is the follow-up if a third window lands.
- The reviewed peaks (2.25 to 2.34x) are still not tracked: the buckled
  frames above the shoulder audit no-step at 38 to 55 % and stay in review.
- 1.75 and 1.70 were chosen on this corpus. The audit's 15 % no-step gate
  decides four P3_6 frames either way, all within 1.1 points of it.
- The pair exemption cannot tell a collapse from a definition mismatch (a
  diff blob inside the tracked disc) and would fire on either; the capped
  patch member is what keeps a human in the loop.
- DOT_P3_1 r51 (6.5 kV post) is tracked at 1.882 (conf 0.70) but drops off
  the three-candidate list behind three diff patches at 0.01 to 0.02x A0;
  keeping a slot for the tracker is owner decision 10, a follow-up.
- Numbers are OpenCV 4.13. Nothing on the lab share was reprocessed.

**Verification.**

- `tests/test_sldea_edge.py` 103 pass: constants, pair exemption, stamp.
- `tests/test_sldea_edge_gui.py` 57 pass: the Save stamp and trace-only Save.
- `tests/test_sldea_plot.py` 91 pass: the two tidy columns.
- `tests/test_sldea_diag.py` 19 pass: the stamp built from the report.
- Corpus replay of the 899 frames against `main` and the estimator: above.

## A and A0 become one measurement: the disc-fit area is a common-ray ratio, and gated frames are measured (2026-10-02)

**TL;DR:** the resting area A0 was a circle, but every measured row was an
ellipse that guessed its way across the sectors hidden by the leads, and on
the same 0 kV photo the two disagreed by up to 7.4 %, so each curve jumped
where "resting" rows handed over to measured ones. Now the same rays are
measured on the baseline photo and on every frame and the area is A0 times
how much those rays grew, so a quiet frame reads 1.000 to within 0.1 to
0.3 % and the jump is gone. Old and new areas are not comparable: reprocess
saved runs through Edge Review, which stamps the method into `setup.txt`
and empties, never keeps, an old automatic area; until then the plot
refuses an unstamped run from area axes, as it refuses the old scale era.

### 2026-10-03: the owner's decisions 2, 9 and 29 applied (review-only tags, version stamps)

**TL;DR:** a tracker reading whose rays sit on one side of the disc, or
whose trim dropped more than a fifth of the rays, now stays on the card
for the reviewer but can never auto-accept. Every Save also records the
OpenCV and numpy versions that wrote the areas, and Edge Review says in
one line when it runs off the pinned OpenCV. On the corpus, 21 rows that
used to auto-accept now go to a human, and no accepted area moved.

- *Observed (decision 2).* The one-sidedness limit of 2026-10-02 refused
  outright, so on the 14 corpus frames where the tracker had reached a
  candidate on `main` and was one-sided past 0.6 (P3_2 row 40, P3_3 rows
  41 to 44, retired 233451 rows 29 to 33 and 47 to 50) the reviewer was left
  with a patch tier or a texture blob and no tracker outline at all. (The
  "31 frames" the 2026-10-02 entry counts came from the offline ray
  statistics with every gate lifted; 17 of those 31 never get a tracker
  candidate in `candidates()` on any version, because the ellipse gates
  refuse them first, and they sit in review on `main`, at `59e506a` and
  now.)
- *Decision 2: review only, never refused.* `_common_ray_ratio` no longer
  refuses on one-sidedness. `_apply_ray_gates` (beside `_apply_audit_gates`)
  tags the tracker candidate `ray_one_sided` with the value, caps its conf
  just below `accept_conf` after every bonus (hysteresis, agreement), and
  `needs_review` is True for any frame holding such a candidate among A to
  C, wherever it ranks. `reconcile_pairs` keeps it capped when its pair
  agrees (`REVIEW_ONLY_TAGS`, the audit tags' rule). On the gated path the
  tagged measurement is capped like an audit-dirty one, the `resting` claim
  keeps the top slot, and the frame still goes to a human. Measured: the 14
  frames hold their tracker again, all 14 tagged (one-sidedness 0.6001 to
  0.794), all 14 in review, none auto, none rejected; the harness overlay
  sheets draw the outline on every one of them because the tagged tracker
  is candidate A there. The limit itself (0.6) is unchanged.
  *Observed (review, 2026-10-04):* the candidate carried its one-sidedness
  and trim share rounded to 3 decimals and the gate compared the rounded
  figure, so the rule in force was "at least 0.6005": 233451 row 47
  measures 0.60012, was stored as 0.600 and was not tagged (it sat in
  review only because `audit_nostep` happened to cap it). *Decision:* the
  candidate carries both figures as measured and the gate reads those; the
  card prints a tripped figure with as many decimals as it takes to read
  past the limit ("one-sided 0.6001 (limit 0.6)", never "0.60 (limit
  0.6)"). Row 47 is now tagged; its status, conf and area are unchanged,
  and no other corpus frame holds a figure between a limit and its
  3-decimal rounding (a trim share is k/N with N at most 360, so it cannot
  land in [0.2, 0.2005)).
- *Decision 9: the trim share is a review-only limit too.* The share is
  `n_trimmed / (n_common + n_trimmed)`, the share of the rays measured on
  both frames that the trim dropped; at the limit 0.2 it routes 21
  auto-accepted corpus rows to review. The alternative reading
  `n_trimmed / n_common` would route 40 at 0.2 (median 0.118, 90th
  percentile 0.197 on the 450 auto rows at `59e506a`, against 0.106 /
  0.164 for the share). Settled 2026-10-05 at merge: the share, as
  built. It rides on every
  tracker candidate as `trim_share` and on the card beside the trimmed
  count ("33 more trimmed, 14% of the rays"); above `RAY_MAX_TRIM_SHARE =
  0.2` the candidate is tagged `ray_trim_share` and treated exactly as
  above. Measured: 31 frames carry the tag, 21 of them auto before (DOT_P3_1
  rows 63 to 67 and 69 to 75, 8 to 9.5 kV; P3_5 rows 28 to 31, 33 and 34,
  3.5 to 4.25 kV; 152205 rows 1, 4 and 6, 0.25 to 0.75 kV, where the
  tagged measurement is candidate B under the `resting` claim) and 10
  already in review (DOT_P3_1 rows 62, 68, 76, 77; P3_2 rows 39, 40, 45;
  P3_5 rows 32, 35; 233451 row 64). P3_5's auto peak therefore moves from
  1.579 (row 34, 4.25 kV) to 1.281 (row 27, 3.5 kV): the top of that ramp
  is now a human's call, which is what the trim table asked for. DOT_P3_1's
  auto peak (1.557 at 6.0 kV) is untouched.
- *Decision 29: the versions that wrote the numbers.* `STAMP_KEYS` gained
  `opencv_version` and `numpy_version` (`STAMP_TEXT_KEYS`, the one kind of
  `key: text` line `_edge_block` reads, under those keys only);
  `estimator_stamp` fills them from `library_versions()` so Edge Review's
  Save writes them through the same path as `area_estimator`, a settings
  save carries them over, `load_settings` never returns them, and a
  trace-only Save keeps the recorded ones. The tidy CSV gained the two
  columns right after `area_estimator`, filled on every machine-measured
  row (`half-height` convention), blank on hand traces and on runs saved
  before today; columns rather than a header line so the file stays a plain
  CSV. Edge Review reads the pin from `requirements.txt` at import
  (`OPENCV_PIN`, fallback `OPENCV_PIN_FALLBACK = '4.13.0'`) and shows one
  amber line with a warning glyph at the bottom left when `cv2.__version__`
  differs on its first three fields: "OpenCV 4.12.0 is running; the detector
  was checked with 4.13.0 (requirements.txt). Areas may differ slightly;
  nothing is blocked." It blocks nothing.
- *Everything else that moved, and why.* Corpus 471 auto / 329 review / 99
  reject → 451 / 349 / 99. Besides the 21 rows above, exactly one frame
  changed status: retired 233451 row 34 (3.4 kV pre-ramp) went from review
  to auto. Its own tracker is clean (one-sidedness 0.51, 1.159 × A0, conf
  0.84 before any bonus); it was in review only as a pair mismatch against
  row 33's patch tier (82467 px), and row 33's best candidate is now its
  tagged tracker (118286 px), which agrees. The tagged member stays capped;
  its clean partner is judged on its own, as with an audit-tagged partner.
  No accepted area changed (450 frames auto on both sides, 0 moved). On the
  20 other frames that differ only in which candidate is A (the 14 above,
  plus hysteresis neighbours on P3_2 and 233451) the status is review on
  both sides.
- *Not changed.* `RAY_MAX_ONE_SIDED` stays 0.6; the trim rule (2.5 robust
  sigma) is untouched; the numbers of every accepted frame are byte for byte
  those at `59e506a`. The harness (`sldea_batch_eval.py`) does not
  know the new tags, so its `reason` column reads `low_conf` for a tagged A
  and is blank for the three 152205 frames whose tag sits on B; the per-frame
  list with the tags is in #344's PR body.

**Tests (2026-10-03, extended 2026-10-04).** `tests/test_sldea_edge.py` 98
(+5): one-sided rays return a number with its one-sidedness instead of
refusing; the trim share is reported; a tagged tracker keeps its number and
outline, is capped, is not lifted by hysteresis or pair agreement, and sends
the frame to review from any slot; exactly at a limit is not over it and
0.6001 is (the candidate carries the figures unrounded); the gated path
(claim on top, frame in review, the baseline frame never tagged); the pin,
the fallback, the one-line warning, and the version stamps as text that
never become settings. GUI 57 (+1): the card wording (a tripped figure
prints past the limit), the panel height for the longest text
(`TRACKER_LINES` 8 → 10), and the version warning (absent on the pin, one
footer line otherwise, Detect and Save unaffected). Plot 83 (+1): the
two tidy columns. Diag 19 and tuner 26 follow the `PROVENANCE_KEYS` split;
calibration 62, reanchor 22, trace 17, plot GUI 52 + 2 skipped + the known
`test_resize_the_figure_follows_the_window`.

**Observation → decision.** Measured on the 16 run folders of the review
copy (899 frames), pinned OpenCV 4.13, replaying detection as Edge Review
runs it; "old" is `main` at `1eb85b2`. The method tables (ellipse/circle
per run, quiet-frame repeatability, the one-sidedness bins, the result and
independent-series tables, the trim, the fixed centre, the spread's
coverage) are in `SLDEA_MEASUREMENT.md` §2.1b, the sections they correct.

- *Observed* (science review of 2026-10-02, reproduced here). A0, the
  baseline row and every `resting` row, was the `baseline_disc` circle;
  every `disc-fit` row was π·a·b of a robust ellipse fitted to the
  foil-free rays and extrapolated across the blocked ones. On the baseline
  frame itself the ellipse over the circle read 1.074 (DOT_P3_1), 1.030,
  1.031, 1.006, 1.022, 0.9965 on the six campaign runs (1.147 on retired
  152205), and the curves stepped +3.8 to +8.8 points of A/A0 at the
  resting-to-measured hand-over. The edge points were never the problem
  (0.998 to 1.008 r0 on quiet frames); the shape model was.
- *Decision: the area is a ratio of like to like.* `_disc_rays` (the
  tracker's ray code, split out unchanged) measures the ink-edge radius on
  360 rays from the resting centre, on the baseline frame differenced with
  itself (`_baseline_rays`, memoized) and on every frame, and
  `area_px = π·r0² · Σ r_k(frame)² / Σ r_k(baseline)²` over the rays
  measured on both (`_common_ray_ratio`), after a 2.5 robust-sigma (MAD)
  trim of the per-ray ratio (median 21 rays per accepted frame; without it
  the quiet-frame rms doubles, 0.22 % → 0.49 %; at strain it is a
  modelling choice with a first-order effect, see Limits). No shape
  model, no extrapolation. r0 stays `baseline_disc`'s radius, so the baseline row is
  still exactly π·r0², the px→mm anchor is untouched and `active_diam_mm`
  is 2·r0·√ratio. The ellipse is still fitted: it is the drawn outline, the
  sanity gates and the self-audit, and its area over the circle rides on
  the candidate as `ellipse_over_circle`. Edge Review's card says so for
  every tracker candidate (the outline encloses ellipse_over_circle × A0;
  the number is the ray ratio).
- *The assumption, stated plainly:* the part of the perimeter the rays
  cannot use strains like the part they can. It is large (32 to 55 % of
  the perimeter has no measurable edge at rest; a typical accepted frame's
  ratio uses about half, `hidden_pct`), and nothing in the image checks
  it. Its likely sign was measured afterwards: the rays nearest the leads
  strain 1 to 4 points less than the top and bottom rays at 2.25 to 6 kV on
  four runs, which puts an over-read of order 1 point at the peak on this
  estimator (`SLDEA_MEASUREMENT.md`, the note under table 1.1). Evidence,
  not a correction.
- *Decision: when the ratio refuses.* Fewer than 60 common rays after the
  trim, rays in fewer than 6 of the 18 twenty-degree blocks, or
  one-sidedness (length of the mean unit vector of the ray directions)
  above 0.6. The first two never fired (accepted frames have ≥ 92 rays and
  8 blocks). The third refuses 31 frames, 26 already in review: above 0.6
  the ratio read +6.0 % (median, n = 24) over the independent sector
  measurement, below it +0.1 %. The 5 others are rows 29 to 33 of retired
  233451 (3.0 to 3.4 kV, wrinkle onset), which used to auto-accept +2.0 to
  +2.7 % high; a refused frame has no tracker candidate, as with any other
  refusal. The limit's value was tuned on this corpus. (Superseded
  2026-10-03, sub-entry above: the limit no longer refuses, it makes the
  candidate review only; the 31 is the offline count, 14 in the pipeline.)
- *Decision: a gated frame is measured, not asserted.* This reopens the
  2026-07-28 "state resting" decision on new evidence (S35, S50): the 112
  corpus frames that auto-accepted as exactly A0 hid real growth. The
  tracker now runs on every gated frame with a known disc
  (`_resting_refit`, responding gates waived); the measurement takes the
  frame only when it is fit to auto-accept on its own, and the `resting`
  claim stays as the runner-up (tagged `capped_by: disc-fit` where it was
  stepped down). 111 of the 112 are now measured: median +0.30 %, 90th
  percentile +1.4 %, maximum +2.6 %. The baseline frame itself stays a
  `resting` row (A0 by definition).
- *Decision: what `spread_pct` means now.* For a tracker candidate
  `ci85_pct` (shown as `spread_pct`) is the half-width of the central 85 %
  of a 20-degree block bootstrap of the ratio (300 resamples, fixed seed):
  median 0.57 %, 0.20 to 1.88 % (5th to 95th percentile), growing with
  voltage. **It is not a calibrated confidence interval and not a total
  uncertainty**, and nothing in the code, the GUI, the plot tooltip, the
  diag legend, the manual source or the budget calls it one any more. The
  old edge-scatter formula held 21 to 49 % where it claimed 85 % (S49).
- *Decision: the spread stays out of the pair tolerance.* The new spread
  holds strain differences both snapshots share; left in `reconcile_pairs`
  it widened the tolerance to 6.5 % at 10 kV on P3_3 and passed a 10.0 %
  pre/post disagreement on both sides. The tracker hands the pair check
  `pair_ci_pct = 0`, so a tracked pair meets the 4 % / 8 % rule it always
  met in practice; `reconcile_pairs` reads that key when present and is
  otherwise unchanged (the frozen `78315cc` oracle still passes).
- *Decision: old and new numbers never meet, in the CSV or on a plot
  axis.* `se.AREA_ESTIMATOR_VERSION` is 2 (1 = the ellipse, and what a run
  with no stamp holds). Edge Review's Save writes `area_estimator: 2` into
  the run's Edge Detection settings block through `save_settings`, after
  `data.csv` is committed, beside the baseline's provenance
  (`base_rays`, `base_hidden_pct`, `base_one_sided`,
  `base_ellipse_over_circle`; `STAMP_KEYS`, which `load_settings` never
  returns and a settings save carries over untouched). On a run whose
  stamp is older, an unreviewed row that still holds a `disc-fit` area is
  **emptied** and its notes replaced by `not kept: measured with the old
  area method (ellipse, before 2026-10-02) - re-review this frame`
  (`stale_estimator_rows`, `apply_results(stale=)`; `data.csv.bak` keeps
  the value), and the yes/no Save dialog states the count before anything
  is written. A trace-only Save (no Detect this session) on an old run
  says in the same dialog that those rows are emptied and not re-measured.
  Hand traces, patch tiers and `resting` rows are never emptied. The
  tuner's "tuned" flag ignores a block holding only stamps.
  `sldea_diag` prints one `tracker at rest` line with the same provenance.
  Across runs (the review's finding: the Save kept the two apart within
  a run only), `sldea_plot.prepare_runs` refuses a run holding `disc-fit`
  areas with no `area_estimator` stamp, or an older one, from area axes
  (`old_estimator_areas`), the way it refuses the 2026-07-28 scale era:
  the message names the run and says to re-review it; the CLI's
  `--allow-old-estimator` draws it anyway, named in the caption, and the
  tidy CSV's new `area_estimator` column says which estimator wrote each
  `disc-fit` row; in current/power mode the run plots with its area
  columns blanked; the plot window has no override, as for the scale era.
  A run holding only hand traces, patch tiers, `resting` rows or emptied
  rows passes without a stamp. In the review data copy this refuses
  DOT_P3_1 from area axes until it is reprocessed (the only run there
  with saved areas).

**Result on the six campaign runs** (old → new; auto-accepted tracker
rows; "independent" is the gate reviewer's half-height series on the top
and bottom sectors, no repo detector code):

| Run | step at the old hand-over, landing means | auto / review | new minus independent ≤ 4 kV, mean (SD) | old minus independent | peak A/A0, auto |
|---|---|---|---|---|---|
| DOT_P3_1 | +8.8 → +0.3 points | 56/25 → 63/18 | −0.02 (0.39) | +7.32 | 1.630 → 1.557 |
| P3_2 | +5.1 → +1.1 | 67/14 → 67/14 | +0.46 (0.44) | +3.03 | 1.581 → 1.575 |
| P3_3 | +5.3 → +0.6 | 71/10 → 69/12 | 0.00 (0.44) | +3.24 | 1.608 → 1.584 |
| P3_5 | +4.3 → +1.0 | 60/21 → 60/21 | −0.97 (0.68) | −0.13 | 1.540 → 1.579 |
| P3_6 | +3.8 → +1.0 | 52/29 → 52/29 | +0.33 (0.71) | +1.42 | 1.521 → 1.532 |
| 104531 | −0.5 → +0.2 | 81/0 → 81/0 | +0.04 (0.15) | −0.53 | 1.048 → 1.034 |

Frame to frame at the old hand-over (the last frame old code accepted as
`resting` to the first it measured) the new reading of the same two
frames is +0.6, +0.7, +0.2, +0.4, −0.0, −0.1 points; from the baseline to
the 0.25 kV landing the new curve moves +0.05, +0.02, +0.03, −0.07, +0.34,
−0.12. Whole corpus 472 auto / 328 review / 99 reject → 471 / 329 / 99:
gained DOT_P3_1 rows 15 to 20 (2.0 to 2.5 kV, the old resting-versus-
ellipse "pair mismatches") and row 80; lost the six 233451 rows above and
the P3_3 10 kV pair, now 10 % apart and capped (the independent series
puts that pair 9 points apart). Quiet frames (0.25 to 0.5 kV) read
0.9996 to 1.0036 × A0 per run with SD 0.08 to 0.26 %. The one saved
operator trace, DOT_P3_1 row 20 (226645 px = 1.042 × A0): new 222162 px =
1.022 × A0, auto-accepted; the old ellipse for that frame was 1.093 × A0.
Consistent, not a validation.

**Measured and not taken** (same harness; the chosen design in the
right-hand column).

- *Keep asserting A0 on gated frames* (the 2026-07-28 rule). On the 77
  frames `main` auto-accepted as `resting` that have an independent value:
  asserted 1.000 minus independent, pooled bias −0.45 points, rms 0.73,
  worst −1.84; measured minus independent, bias +0.07, rms 0.22, worst
  +0.45 (SD 0.21). Per run (rms asserted / measured): DOT_P3_1 0.16 / 0.26,
  P3_2 0.76 / 0.19, P3_3 0.69 / 0.18, P3_5 0.97 / 0.34, P3_6 0.85 / 0.34,
  104531 0.79 / 0.14. Step at the old hand-over landings if the lower one
  stayed asserted: +0.8, +2.5, +2.0, +2.4, +2.1, +0.9 points, against
  +0.3, +1.1, +0.6, +1.0, +1.0, +0.2 measured. Asserting removes the
  0.1 to 0.3 % frame noise and puts back a one-sided bias and the dead
  band; it also leaves DOT_P3_1 rows 15 to 20 as pair mismatches.
- *A translation-corrected ratio* (first harmonic of r − r0 removed, for
  rig drift): worse on quiet frames (rms 0.26 % against 0.22 %; P3_5's
  quiet mean moved from 0.9996 to 1.0038) and unstable on one-sided arcs.
  The fixed centre costs 0.22 % of area per px of shift (median) and
  0.04 % at the 0.2 px median rig drift.
- *A trim-share refusal for retired 152205* (see Scope): its over-reading
  frames trim 6 to 10 % of their rays against a corpus median of 11 %,
  and the 12 auto rows above 25 % have no common sign against the
  independent series. Trim share does not separate the fixture.
- *The other design judged against this one* (the ellipse divided by a
  median quiet-frame ellipse/circle, branch `sldea-area-same-estimator-
  a0`): quiet-frame SD 0.15 to 1.67 % per run (this design 0.08 to
  0.26 %), 9 of 96 auto rows up to 2 kV more than 1.5 points from the
  independent series (0 of 96 here), and its constant-offset assumption
  fails where strain is large (DOT_P3_1 8 to 10 kV: −9.7 points against
  the series, this design +2.6).

**Scope.** The two retired 2026-07-23 fixtures are outside the ±1 to 2 %
figure above 4 kV. 152205 (ellipse/circle 1.147; the tape edge lies
outside the foil mask) is within 1.5 points of the independent series up
to 4 kV (SD 3.0) but +8 points above it at 4.25 to 6 kV (n = 3), growing
from +2 at 3.5 kV; 233451 is within 1 point up to 4 kV and has one auto
row above (+3.8). The figure is documented in `SLDEA_MEASUREMENT.md`
§2.5; no refusal was added for them.

**Limits.** The hidden-perimeter assumption is the largest term left and
is not tested by anything here (the independent series is a cross-check
between two estimators that both see part of the edge; P3_5 reads about 1
point below it and I cannot say which is right). Peaks moved by −4.5 %
(DOT_P3_1) to +2.5 % (P3_5); the 1.3 r0 ceiling (S51) and the buckled
footprint (S52) are not touched. **The P3_5 peak and the DOT_P3_1
post-washout rows rest on the trim** (found by this entry's review and
re-measured on the same rays): trimmed minus untrimmed ratio on the 450
auto rows is median abs 0.27 / 0.33 / 0.47 / 0.85 / 0.69 points by band
(0–0.5 / 0.75–2 / 2.25–4 / 4.25–6 / 6.25+ kV), 90th percentile 0.7 /
0.8 / 1.9 / 2.6 / 1.8, maximum 11.8. P3_5's peak is 1.579 trimmed and
1.463 untrimmed (the independent series reads 1.595, so the trimmed
value is the supported one); DOT_P3_1 at 8 to 9.5 kV reads +4.5 to +4.9
above the series trimmed and −6.3 to −7.3 below it untrimmed. On those
21 frames the rule drops 16 to 31 % of the rays, a coherent minority of
the edge, so it is a modelling decision with a first-order effect at
strain, not an outlier rule; it has a row in `SLDEA_MEASUREMENT.md`
table 2.1 and the numbers are in §2.1b. The 47 operator labels scored the ellipse
outline, which is unchanged; `edge_labels.json` entries written before
today hold the old machine area. The audit still runs on the ellipse
outline (S1). Numbers are OpenCV 4.13 (S54). Nothing on the lab share was
reprocessed.

**Reprocessing a saved run.** Open it in Edge Review, confirm the scale
anchor, Detect Edges, review the queue, Save. `setup.txt` then holds
`area_estimator: 2` and the provenance lines. Rows left unreviewed are
emptied with the note above; `data.csv.bak` holds the old values. A run
with no `area_estimator` line is estimator 1. There is no offline
conversion factor (on DOT_P3_1 old over new falls from 1.074 at rest to
1.047 at the 6 kV peak); `ellipse_over_circle` reproduces the old number
per frame (DOT_P3_1 6.0 kV post-ramp: 354377 px against the saved
354378 px). In this data copy only DOT_P3_1 has saved areas (58 rows);
its row 20 now auto-accepts at 1.022 × A0, so a plain Detect and Save
replaces the hand trace unless the trace is staged again.

**Open owner decisions** (as of 2026-10-02; decisions 2 and 9 below were
taken on 2026-10-03, see the sub-entry above). Measuring gated frames
instead of asserting A0; the one-sidedness limit 0.6 as a refusal versus
a capped review-only tracker candidate (a2's `rest_ref_missing` shape;
taken: review only); `pair_ci_pct = 0` for
tracked pairs; which sectors the hidden perimeter follows (a device
statement that sets a systematic of order 1 point at peak); reprocessing
DOT_P3_1's saved CSV and the staged hand trace on row 20; renaming
`ci85_pct` (keeps its key for the candidate contract); the retired
fixtures' scope; whether Edge Review should draw the measured rays
instead of the ellipse; a review-only tag (not a refusal) when the trim
share `n_trimmed / (n_common + n_trimmed)` exceeds about 0.2, which
would route 21 auto rows to a human, 18 of them among the 36 rows the
trim moves by more than 2 points (the other 18 sit at or below 0.2,
among 429) (taken 2026-10-03: the tag exists, 21 rows routed).

**Tests.** `tests/test_sldea_edge.py` (93): the baseline measured against
itself reads exactly 1.000 while the ellipse on that frame is off by more
than 2 %; an outline grown by s reads s² within 0.5 % with about 30 % of
the perimeter blocked; a bulge only behind a lead leaves the ratio where
it was and is reported through `hidden_pct`; the drawn outline encloses
`ellipse_over_circle` × A0 while `area_px` is the ratio; each refusal; the
trim; bootstrap repeatability; the drift formula; the stamps round-trip
and never become settings; the baseline provenance; stale rows are
emptied and marked; the pair tolerance. Three existing tests pinned the
old gated-frame behaviour and were changed on purpose
(`test_gated_frame_is_measured_and_resting_is_the_fallback`,
`test_bias_tripped_resting_is_refit_to_the_moved_edge`,
`test_disc_fit_tracks_the_moving_ink_edge`). GUI: the Save dialog counts
the rows it empties (trace-only Save included; an unreadable frame
holding an old area is counted as emptied, not kept), the stamp carries
the provenance, a failed stamp is said; the card text, and that the
panel SHOWS all of it (an unconstrained probe label with the same font
and wraplength must need no more height than the panel got, for every
frame and for the longest text the function can produce; at 4 lines Tk
clipped the outline sentence). Diag: the `tracker at rest` line. Tuner:
a stamp-only block is not "tuned". Plot: an unstamped run with
`disc-fit` areas is refused from area axes, kept on
`--allow-old-estimator` with the caption line and the `area_estimator`
column, kept with blanked areas in current mode, refused under
`--vs-area`; a run with only resting, traced and emptied rows passes;
the flags reset on a reused run dict. Plot GUI: the bands tooltip no
longer calls the spread a CI.

## The strain-mode uncertainty band is ±2 % of the area, and --strain-pct works on the command line (2026-10-02)

**TL;DR:** with strain percent on, the shaded uncertainty band was ±2 % of
the strain number, so it had no width at rest and was 2.6 to 10.5 times too
narrow on the campaign's DOT_P3_1 run. It is now the same ±2 % (±1 % on
hand-traced levels) of the AREA, drawn in strain points: ±2 points at 0 %
strain, wider as the disc grows. The command line takes `--strain-pct` now
too; the usage text promised it and the parser refused it.

**Observation (from the code at `1eb85b2`, and read-only on
`DOT_P3_1_20260729`).** The budget is quoted on the expansion ratio, ±1–2 %
of A/A₀ (`SLDEA_MEASUREMENT.md` §1.1), and the figure's caption says "bands
±2% machine / ±1% traced". `_series` drew every band as `y × (1 ∓ p)`. On
the mm² and A/A₀ panels that is the right band. With strain percent, `y` is
(A/A₀ − 1) × 100, so the same line made the band ±p of the *strain value*.
Reading the band polygon back off the axes, the half-width in strain points:

| Level | A/A₀ | drawn | budget gives | too narrow by |
|---|---|---|---|---|
| 0 to 2.0 kV (9 levels) | 1.000 | 0.00 | 2.00 | no band at all |
| 2.5 kV (traced, ±1 %) | 1.042 | 0.042 | 1.042 | 24.6× |
| 2.75 kV | 1.106 | 0.211 | 2.211 | 10.5× |
| 5.0 kV | 1.337 | 0.674 | 2.674 | 4.0× |
| 6.0 kV (peak) | 1.623 | 1.246 | 3.246 | 2.6× |

So the figure understated the uncertainty in the unit the lab quotes, under
a caption that still said ±2 %. The tidy CSV, the mm² panel, the ratio-mode
band and the aggregate's SEM band were never affected (the SEM map is
affine and already had a test).

**Decision (this PR; Anatol merges).**

- The band is built in ratio space and then mapped to the displayed unit:
  its edges are `norm_y` of `r(1 − p)` and `r(1 + p)`, with `r = 1 + y/100`.
  The half-width is `p × 100 × A/A₀` points: ±2 at 0 % strain, ±2.8 at
  40 %. A contraction no longer crosses its own edges.
- Only the strain panel's band changes. Ten figure variants of a synthetic
  run were rendered before and after. Nine are byte-identical: default,
  `--prepost`, `--prepost --mean`, `--no-bands`, `--subplots first`, strain
  with `--no-bands`, strain with `--subplots first`, current and power. Only
  the strain figure with bands differs.
- That figure's caption gets one sentence on its second line: "Strain bands
  = ±2% machine / ±1% traced of the AREA: ±2 / ±1 points at 0 % strain,
  wider as strain grows." It goes on the second line because the first is
  already wider than the figure (see the note above `CAPTION_LINE_MAX` in
  `sldea_plot.py`) and a clause added there would be cut off. It prints only
  when the strain panel and the bands are both drawn, and it ends at about
  98 % of the frame width; a test measures that in pixels.
- `--strain-pct` joins the parser's flag list and the usage block, wired to
  the option the window's tick box sets. A test now requires the usage block
  and the parser to name the same flags.

**Open (Anatol's call): bands under `--prepost`.** Not changed here. The
2026-08-09 entry says "Pre/post drawn as separate lines keeps no band, which
is what already ships", and the module text says the aggregate drops its
band "exactly as --prepost suppresses it". The code draws a band on each of
the post and pre lines, and has since the first commit of `sldea_plot.py`
(`cb0715d`, 2026-08-05, before that entry). Only the mean line's band is
dropped under `--prepost`. Either the log or the code is wrong. Dropping the
bands would remove the only uncertainty display on that figure, and the
budget includes pre/post pair scatter (`SLDEA_MEASUREMENT.md` §2.2), so it
is a policy choice and not a bug fix. The bands drawn there are now the
right width in both units.

## Every run names its breakdown watchdog's state before the HV and in its records; the watchdog stays ticked by default (2026-10-08)

**TL;DR:** "Energize HV?" now names the breakdown watchdog's state, ON with
its rule or OFF with the reason, and run.log's start line and setup.txt's
`Breakdown watchdog:` line record it in every run (`#406`). The box stays
ticked by default. Its 100 µA / 3 s rule misses small breakdowns
(`#219`), but it is the only thing that stops a LIVE run on a
breakdown, and replayed on the single-layer runs on file it stops none
that was not breaking down: healthy runs stayed within 15.0 µA of their
baseline. After the same day's HV review, Run is refused before any HV
when the state changed while a question was open, or when a ticked LIVE
run's Trip or Confirm is not a positive number.

**Observation.**

- The trip rule is |I - baseline| ≥ Trip (µA) held for Confirm (s) of
  consecutive reads at about 2 Hz. Both numbers are typed by hand, with
  defaults of 100 µA and 3 s (`#219`).
- It misses small or short breakdowns:
  - `SLDEA_20260723_152205`: 4 frames confirmed on 26 µA and 79 µA
    deviations against a 0.9 µA run-median baseline, both under the
    default trip.
  - `SLDEA_20260723_233451`: the -207 µA staircase, which the live
    watchdog missed in real time.
  - The 2026-08-04 ground-truth batch: every confirmed breakdown was a
    deviation of 11 to 192 µA, so the smallest sit below the default. The
    step-change detector caught them after the fact (`#158`, shipped in
    `#195`).
  - The two 07-23 runs are retired from the measurement campaign but kept
    as the breakdown fixture: a geometry error does not touch a current
    trace (2026-08-06 comment on `#219`).
- On the runs on file it makes no false stop. The 18 single-layer runs
  with current on the lab share were summarized and replayed on
  2026-10-08 for `#219` (labels set from each run's own samples; the two
  2026-08-05 runs recorded no current):
  - The 11 healthy runs stayed within 15.0 µA of their baseline:
    `P3_5_2.5mL_0729` 15.0 µA, `P3_6_2.5mL_20260729` 14.6 µA, the other
    nine 6.9 µA or less. The borderline `SLDEA_20260806_151857` reached
    14.5 µA.
  - The three self-clearing transients reached 24.4 µA (one read on a
    ramp in an operator run), 48.4 µA (`P3_7_2.3mL_20260729`, one
    snapshot) and 137.4 µA (`SLDEA_20260729_104531`, one snapshot, then
    healthy to 10 kV).
  - The three breakdowns reached 58.5 µA (`SLDEA_20260723_155425`),
    79.3 µA (152205) and 208.5 µA (233451).
  - Replayed on all 18, the 100 µA / 3 s rule trips only on 233451, 52 s
    after its onset. 12 of the 18 are snapshot-only, with reads seconds to
    a minute apart, so the replay cannot say how long 104531's 137.4 µA
    lasted; that run went on to 10 kV.
- It is the only thing that stops a run on a breakdown. `#219`'s N-sigma
  rule runs in shadow and acts on nothing, so with the box unticked a
  LIVE run that breaks down keeps ramping until its end or ■ Abort. By
  its rule the watchdog trips on a sustained short (100 µA or more from
  the baseline, or the scope's off-screen sentinel, for 3 s). That is the
  rule's design, not an observation: the one trip on single-layer data is
  the replay's on 233451, and that run's live watchdog missed it.
- Nothing recorded the watchdog's state. The run-start line named its rule
  only when armed and said nothing otherwise; setup.txt and
  "Energize HV?" never mentioned it. A run started with the box unticked
  (a preset saved unticked loads unticked) left no line saying that
  nothing watched it.
- The owner's direction of 2026-08-07 (`#219`): our breakdown current
  transients last milliseconds, so a sustained-over-threshold rule is
  mismatched at its core. The trip should be N sigma from the run's own
  running mean, with N's default set from the quiet-rig spread that the
  §N probe measures. That work waits on §N1 at the bench.

**Decision (owner, 2026-10-08; `#406`).** An unticked default was decided
first that day and reversed the same day. The evidence first cited for
the reversal came from multilayer devices filed among the SLDEA runs by
mistake; the owner discounted it, and the decision rests on the
single-layer runs above.

1. The box stays ticked by default until `#219`'s N-sigma rule replaces
   the typed trip. A preset saved unticked still loads unticked, and one
   that predates the box leaves it ticked, with the usual "not in this
   preset" note.
2. "Energize HV?" names the state inside the same dialog: no new
   question, the same title, and No is still the default. Armed:
   "Breakdown watchdog: ON. The run stops itself when the current stays
   100 µA or more away from the baseline it learns at 0 kV, for 3 s of
   consecutive reads." Unticked: "Breakdown watchdog: OFF. Nothing stops
   this run on a breakdown; only ■ Abort or the end of the run does."
   Ticked with no scope: OFF, "no scope to read the current".
3. run.log's start line always carries a watchdog tag. The armed wording
   is unchanged (`[watchdog: dev ≥100 µA for 3s, baseline learned at
   0 kV]`); otherwise it is `[watchdog: OFF (box unticked)]`,
   `(no scope to read the current)` or `(dry run, no HV)`.
4. setup.txt carries `Breakdown watchdog: ON, trips when |I - baseline| >=
   100 uA for 3 s of consecutive reads (...)` or `Breakdown watchdog: OFF
   (<reason>)`, under the I_Out line. It is ASCII, so the runner's
   locale-encoded write cannot refuse it. Runs from before this change
   have no such line, so "OFF" and "not recorded" stay apart.
5. One function, `sldea_profile.watchdog_record`, words all three from the
   one reading that sldea_run hands the worker, taken before
   "Energize HV?" and checked again at the commit point (decision 6).
   The dialog cannot name a watchdog the run does not start with. A scope
   lost after the run has started is the HV review's second observation
   below.

**What it costs.** A ticked run that starts is armed as on main: the box
ticked, a LIVE run, a scope at the commit point. What is new for it is
two refusals before any HV (decisions 6 and 7). An operator who
unticks the box still can, and that LIVE run keeps ramping through a
breakdown or a short until its end or ■ Abort, with the Trek's own current
limit as the only automatic stop. The difference is that it is now said
before the HV and written into the run's own files.

**HV review, same day (2026-10-08).** An adversarial review of this
change's HV path. Each observation was reproduced on the real sldea_run
and worker over the scope-lock suite's fakes.

*Observation.*

- Reading the state before the questions opened a gap that main
  (`9e94274`) did not have. A scope Reconnect sets the scope handle to
  None at once and restores it from its done callback, and that callback
  can run inside a pre-HV dialog's nested event loop. With the scope back
  inside "No current monitoring", "Energize HV?" said "OFF (no scope to
  read the current)" and the run went unarmed beside a connected scope:
  at 120 µA over a 100 µA / 1 s trip it ran to its end, where main armed
  and ended in BREAKDOWN-ABORT. The other way round, a scope gone inside
  "Energize HV?" left all three records saying ON for a run that could
  not arm.
- The worker does not arm on the decision it is handed alone. Its arming
  line, after the SG output goes on, needs the scope as well, so a LIVE
  Reconnect confirmed in the run's first seconds (the open item of
  `#339`) leaves the run unarmed while all three records say ON, and no
  line says so. Losing the watchdog this way predates `#406`; the records
  that claim ON are this change's.
- The Trip and Confirm boxes took any value. Junk ran as 100 µA / 3 s
  without a word; a nan or inf trip or confirm was armed and can never
  fire; a zero or negative trip fires on every read. That predates
  `#406` too, but the records now quote the boxes as the rule.

*Decision (2026-10-08).*

6. sldea_run computes the decision once more at the commit point, after
   the final start gate, with the same expression (box ticked, a LIVE
   run, a scope). Nothing from there to the worker yields to Tk. If it
   differs from the one the dialog and the records were worded from, the
   run is refused the way the start gate refuses one: a "run blocked"
   box that names the change (for example "OFF (no scope to read the
   current) → ON"), nothing sent to the SG, and ▶ Run asks again with the
   state as it is then. The check must stay below the last point that
   yields, the camera pre-flight, not just below "Energize HV?": the
   final HV review moved it to just after that question and every suite
   still passed, while a run whose scope came back inside the pre-flight
   went to its end unarmed. `test_sldea_watchdog_default` now lands the
   change inside the pre-flight both ways, and that mutant fails it.
7. Ticked on a LIVE run, a Trip or Confirm that is not a finite number
   above zero refuses Run before any HV question, with a message naming
   the box. The start gate's "Stepped sweep still running" and the video
   pre-flight's questions can come first; neither writes to an
   instrument, and both are asked again on the next press. A DRY run and
   an unticked LIVE run arm nothing from the boxes and keep the old
   fallback.
8. For the second observation the owner chose to run on with a truthful
   record (2026-10-08): a ticked LIVE run that reaches the worker's
   arming line with no scope goes on unwatched, run.log gets a
   "⚠⚠ BREAKDOWN WATCHDOG NOT ARMED" warning and setup.txt an ASCII
   `Breakdown watchdog (start): NOT armed (no scope)` line, and the start
   records keep what the dialog said; the `#339` open item (a LIVE
   Reconnect early in a run leaves it unwatched) stands.

**Not done here.** Setting the trip from real runs (`#219`), and the trip
logic and spike capture (`#189`).

## A LIVE run locks the scope channels it reads, and the settings they share (2026-09-24)

**TL;DR:** during a LIVE run, the Oscilloscope tab or a bench-profile load
could reconfigure the scope channels the run reads: AC coupling, Stop or
AutoSet on the I_Out channel could blind the breakdown watchdog without
anyone noticing. Now a LIVE run locks its V_Out and I_Out channels, the
timebase and trigger, and Stop, Single and AutoSet, with a loud note like
the SG lock's. The other two channels, Run and the reads stay usable,
Reconnect asks first (default No), DRY runs lock nothing, and only
writes are withheld.

**Observation (from the code at `78315cc`).** #335's adversarial review
found this, and the code confirms it. The run reads the Trek's monitors
off the two channels picked on the SLDEA tab, with the scope's MEAN
measurement (`MEASUREMENT:IMMED`):

- the breakdown watchdog reads I_Out every 0.5 s;
- telemetry and every snapshot read both channels, for `telemetry.csv`
  and `data.csv`;
- `setup.txt` records the vertical setup that `sldea_run` read back at
  the start.

No scope writer checked for a run. Here is what each could do mid-run:

| Writer | Mid-run effect |
|---|---|
| Apply CHx Config on I_Out | AC or GND coupling strips the DC current, so I_Out reads about 0 and the watchdog cannot trip. A small enough V/div, or a position shift, pushes I_Out off-screen. The scope then answers its 9.9E37 sentinel, which the watchdog counts as over-trip: a false BREAKDOWN-ABORT once the confirm time (3 s by default) runs out. |
| Apply CHx Config on V_Out | measured kV reads about 0 (AC/GND) or goes blank (off-screen), and `setup.txt` no longer describes the run |
| Enable Channel, turning either off | what the MSO24 answers for a channel that is off is unknown: an invalid reply reads as monitoring lost, the sentinel as over-trip |
| Stop, Single | freeze the acquisition, so every later read comes from one record, marked `ok`, and the monitoring-lost alarm never fires |
| AutoSet | re-picks scale, timebase and trigger |
| the timebase (Apply All) | sets the record MEAN averages over: 10 s/div is 100 s |
| Apply All Settings, Tools → Load Bench Profile | the coupling, scale and position of all four channels, plus the timebase and trigger, at once |

Only the off-screen sentinel is bench-verified: on V_Out, 2026-07-25 and
07-29 (the `measure_raw` docstring). The rest is how Tek scopes are
expected to behave. Nobody has checked AC/GND coupling on the MSO24, roll
mode at slow timebases, or what AutoSet picks. None of it is needed to
justify the lock: each is a write the run did not choose, landing on a
setting its safety reads depend on.

**Decision (Anatol, 2026-09-24).** Three questions were asked before
building, and the recommended answer was taken on each:

1. **What locks.** The run's two monitor channels, plus the settings
   every channel shares. Enable and Apply CHx on V_Out and I_Out refuse,
   and so do Stop, Single and AutoSet. These stay usable:
   - the other two channels;
   - Run, which asks for continuous acquisition, the state the run's
     reads need;
   - the reads: Get Measurements, Capture Waveform and Data Logging;
   - Reconnect. Reopening the scope sends `*IDN?` and the waveform-transfer
     format (`DATA:ENCDG`, `DATA:WIDTH`). The driver also asks VISA for a
     device clear, which PyVISA-py 0.8.1 does not implement over USB, so
     nothing else reaches the scope: no vertical, timebase, trigger or
     acquisition setting. A test on the real driver now pins that.
     Reconnect is how monitoring comes back after
     a link drop: the worker re-reads `self.scope` on every sample, and the
     watchdog ignores unreadable samples without resetting its streak. The
     SG's Reconnect stays refused, because it would close the handle the
     run drives the Trek with. Revised the same day (branch
     `claude/scope-reconnect-live-ask`): during a LIVE run the scope's
     Reconnect now asks first, default No, because any Reconnect blinds
     the watchdog while it runs.
2. **Which runs.** LIVE only, like the SG lock. The watchdog and the
   `setup.txt` readback exist only on LIVE runs. A DRY run is the rig
   check, where retuning the scope while it runs is the point.
3. **Apply All mid-run sends what is not locked.** The free channels go.
   The monitor channels, timebase and trigger are held back, with one note
   naming them, and their values stay in the fields to send after the run.
   A bench-profile load pushes the scope through Apply All, so it is held
   back the same way. The profile's LCR and SG parts are unchanged, and the
   SG's own lock still guards the channel driving the Trek.

How it is built:

- `sldea_run` makes the claim, `_sldea_scope_chs = (vch, ich)`, at the
  commit point beside `_sldea_live_ch`. That is after the monitor check's
  own rescale, the `setup.txt` readback and every question, so a run
  cancelled at any question claims nothing. A LIVE run started without a
  scope claims too, because a scope connected mid-run is read at every
  snapshot.
- The claim records the channels the run started with. The SLDEA tab's
  boxes stay editable during a run, and changing them does not move it.
- `_sldea_finished` releases the claim on the Tk side, after the Trek is
  zeroed and the run's files are closed. That holds after ■ Abort and
  after a BREAKDOWN-ABORT too: the claim is never released earlier.
- `_scope_live_locked(channel)` holds a channel only if it is V_Out or
  I_Out. Called without a channel, it means a shared setting, which is
  always held. The lock is checked before a channel's fields are, so a
  half-typed field on a held channel gets the lock note, not a
  Configuration Error.
- A refused Enable click puts its tick back. The box flips before its
  command runs, and a click the scope never saw must not change it.
- Apply All checks only the fields it will send, so a half-typed field it
  is holding back cannot block the rest.
- The helpers sit under `# Scope methods`, not beside `_sg_live_locked`.
  The video branch inserts its camera lock beside `_sg_live_locked`. When
  a keep-both merge combines two insertions at one spot, the trailing
  `return True` ends up shared, so `_scope_live_locked` returned None and
  every scope write went through again.
- The change only withholds writes: it adds no SCPI and no read.

**Every scope caller, after this change.**

| Caller | During a LIVE run |
|---|---|
| Apply CHx Config, Enable Channel | refused on V_Out and I_Out; the other channels work as before |
| Apply All Settings, bench-profile load | sends the other channels only; V_Out, I_Out, timebase and trigger held back |
| Stop, Single, AutoSet | refused |
| Run | allowed, by decision |
| Get Measurements, Capture Waveform, Data Logging | allowed. They set the scope's one shared measurement slot or data source under its I/O lock, and the run re-sets the slot on every read. |
| Reconnect | allowed after a question, default No (revised the same day); it sends only the connect sequence above |
| startup auto-connect | the same connect sequence |
| window close | a shutdown: asks the run to stop first (up to about 3 s), then hands the scope back to local and closes it |
| the run: monitor-check rescale, watchdog, telemetry, snapshots | it owns them |

`tests/test_scope_live_lock.py` keeps an inventory of the scope calls in
the app (writes, probes and session calls), per function, with the calls
each function makes. A new one fails the suite until someone classifies it,
as #335's inventory does for the SG.

It sees the spellings the app uses:

- `self.scope`, `app.scope` and a bare `scope`;
- a method handed out as a callback;
- `getattr` with a literal name;
- methods called on the `TekMSO24` class;
- the raw `.inst` handle.

It does not see:

- an alias under another name, such as the shutdown loop's `inst` or
  Reconnect's `old`;
- `type(<handle>)`;
- `getattr` on a computed name;
- a command smuggled through `ask()` or `query()`;
- anything inside the driver.

For the driver, two tests pin what connecting and the read paths send.

**Limits.**

- **A scope job already in flight when ▶ Run is pressed.** The scope's I/O
  lock is taken per command, not per job. Apply All is 22 separately
  locked commands, and AutoSet sends one command and then waits 2 s
  outside the lock. So the monitor check, which runs before "Energize
  HV?", can read a half-applied setup and pass it. What normally lets the
  job finish before the `setup.txt` readback is the operator's time in
  "Energize HV?", and even then the readback records only scale, position,
  offset and attenuation. Refusing a LIVE start while a `scope-io` job is
  in flight belongs in PR #334's start gate, which already does this for
  `sg-io`. That is a follow-up once #334 merges.
- **Nothing checks, at run start, the state the lock protects mid-run.**
  The monitor check and the readback query scale, attenuation, position
  and offset. They never query coupling, channel on/off or acquisition
  state. So a run can start already blind, which is the state the lock now
  prevents mid-run. Two ways:
  - a bench profile loaded before ▶ Run that puts I_Out on AC coupling;
  - Stop pressed before ▶ Run.
  
  Either passes the check. Checking needs `CH<n>:COUPLING?`,
  `SELECT:CH<n>?` and `ACQUIRE:STATE?`. That is new instrument I/O, so a
  bench session comes first. `bench/test_sldea_watchdog_probe.py` already
  reads `ACQUIRE:STATE?` and `TRIGGER:A:MODE?` (#189). The other two go
  into its `STATE_QUERIES`, and then into the monitor check.
- **The trigger source can be a free channel.** The trigger settings are
  locked, but a free channel's own settings are not. The app never sets
  the trigger mode, and AUTO is the scope's default. If the mode is
  NORMAL, re-coupling the source channel so it never crosses the level
  would stop acquisition and freeze the reads, as Stop does. The bench
  probe's `TRIGGER:A:MODE?` answers whether this can happen at all. Naming
  the source needs a `TRIG:A:EDGE:SOURCE?` read, which is bench-first.
- **The front panel.** Nothing in the app stops a hand on the scope's
  knobs.
- **Reads still share the instrument.** A waveform capture or a Data
  Logging sample holds the scope's I/O lock for its transfer, and delays
  the watchdog's next read by that long. That was true before too, and the
  watchdog is slow by design: it needs 3 s of sustained current by
  default.
- **Run.** If pressing it restarts the record, one read may come back as
  the sentinel. That starts an over-trip streak but cannot complete one.
  Not bench-verified.

**Found by this entry's adversarial review, not fixed here.** Both
findings are older than this change, and both concern the Reconnect that
this entry keeps usable:

- **A scope Reconnect while another instrument's connect is in flight
  drops the scope for the rest of the run.** `_reconnect` nulled the
  handle before `_run_bg` refused the job, and nothing restored it. The
  review reproduced it with the real worker: I_Out at 200 µA against a
  100 µA trip, "CURRENT MONITORING LOST … watchdog is BLIND" after 10 s,
  and the run ended "complete". PR #336 fixes `_reconnect`; merge it with
  this one or before it.
- **A Reconnect during the worker's setup leaves the whole run without a
  watchdog, silently.** The worker builds the watchdog only if
  `self.scope` is set at that moment. That window is about 0.3–1 s after
  the camera pre-flight closes, and longer with the video branch, which
  first waits up to 5 s for its first frame. The start banner still says
  the watchdog is on, and no alarm fires, because the reads succeed. The
  review reproduced it: the control run trips, and the run with the
  Reconnect ends "complete" at 200 µA. The fix is to arm the watchdog from
  `wd_on and not dry` and let the existing 10 s alarm cover a missing
  scope. That changes the run itself, so it is its own change.

Also, Reconnect closes the old session without taking its I/O lock. A read
in progress is expected to fail as one unreadable sample (from pyvisa-py;
not bench-verified). Any Reconnect blinds the watchdog while it runs, and
the over-trip streak survives the gap.

**Verification.**

- **Tests:** `tests/test_scope_live_lock.py` has 27 tests, and all pass.
  - They drive the real Oscilloscope-tab writers, `_apply_bench_profile`,
    `_reconnect`, `sldea_run`, `sldea_abort` and `_sldea_finished` on a
    Tk-free stub. The stub talks to a fake scope that records every write,
    and which function made each read.
  - Two tests run the real `_sldea_worker` through a LIVE run with the
    watchdog armed. One presses every locked control at the watchdog's
    first I_Out read after the ramp starts, then checks that the watchdog
    itself, not just the snapshots, kept reading I_Out. The other trips
    the watchdog and presses AutoSet while the breakdown frame is taken.
  - Two tests build the real `TekMSO24` on a recording session.
  - The suite cannot import on unfixed `78315cc`, because it binds the new
    helpers.
- **Mutation:** 42 mutants were run, and all 42 were caught. They include
  every survivor the review found that is in this suite's reach:
  - the tick restored the wrong way;
  - the claim made only with a scope, released by ■ Abort, or kept after
    a trip;
  - the lock asked after the fields are checked;
  - the watchdog stopping, or reading V_Out, once the ramp starts;
  - the scope closed, handed back to local, or written raw in a read path;
  - `*RST` or a Stop added to the connect sequence;
  - a Stop in the waveform read, or a coupling write in a measurement.

  The first 27 cover:
  - every guard removed, or moved after its write;
  - Run locked;
  - each Apply All filter, note or status text dropped;
  - the claim made on DRY runs, never made, swapped, made too early or
    never released;
  - either role dropped, and the same-channel case;
  - Reconnect refused.

  A command smuggled through `ask()` or `query()` stays a stated blind
  spot.
- **Full suite, on the Windows PC:** 37 of 40 suites pass. All three
  failures are known and Windows-only, and open PRs fix them:
  - #331: `test_easywave_export` writes to `/tmp`;
  - #331: `test_sldea_plot_gui` has a resize race, which passed on an
    earlier run of this branch;
  - #332: `test_tk_fontfix`.
- **Real Tk:** on Windows, the full app ran with a fake scope and a fake
  LIVE claim on CH2 and CH3, and the actual widgets were pressed. The
  harness is a one-off script and is not in the repo.
  - Apply CH3, Enable CH2, Stop, Single and AutoSet each showed the native
    note, owned by the main window, and sent nothing. The CH2 tick box
    stayed unticked.
  - Apply CH4, Enable CH4 and Run went through.
  - Apply All sent CH1 and CH4 only.
  - After `_sldea_finished`, AutoSet went through.
- **Merges** (trial merges on this branch's final commit):
  - #334, #335 and `claude/sldea-video-capture` each conflict only in this
    file's top entries; keep both.
  - #336 merges cleanly.
  - With all of them stacked, every suite involved passes.
- **No bench gate:** there is no new instrument I/O; the change only
  withholds writes.

## A ticked LIVE run waits at 0 V for a scope Reconnect in flight while it arms its watchdog, then arms as usual (2026-10-08)

**TL;DR:** when a ticked LIVE run's scope Reconnect is still running as
the run arms its breakdown watchdog, the run now waits for it at 0 V
before its run clock starts. That covers the arming line and also the
0 kV baseline, where such a Reconnect most likely lands. All the waits
together last at most 25 s. A scope back in time gets the normal baseline
and the watchdog arms as an on-time arming does. One rule covers the
rest: a ticked LIVE run always arms, on the absolute rule |I| >= trip
when its baseline gets fewer than 4 of its 8 reads or there is no scope
at its arming line at all, and only a stop (■ Abort or the window
closed) leaves it NOT ARMED. That supersedes `#406`'s NOT ARMED record
for a run with no scope at its arming line. setup.txt says which rule
the run armed on (`#423`, `#339`).

**Observation.**

- The worker builds the watchdog once, at its arming line, right after
  the SG output goes on at 0 V, and only if `self.scope` is set there. A
  scope Reconnect confirmed in a run's first seconds sets the handle to
  None on the Tk thread at once and puts the new driver there from its
  done callback. A run that reached the arming line in between never
  armed; since `#406`'s HV review it says NOT ARMED.
- Nothing told the worker that a Reconnect was in flight. The busy key
  `connect` is shared by every instrument's connect, and `_run_bg` clears
  it before the done callback sets the new handle, so a reader of the key
  could see nothing in flight and no scope for a Reconnect that worked.
- What a scope connect does (`TekMSO24()`): four USB transfers, each
  bounded by `TekMSO24.TIMEOUT_MS` = 5 s (the `*IDN?` write and its
  reply, and the two data-format writes). Its device clear fails at once
  over USB: in the installed PyVISA-py 0.8.1 the USB session does not
  implement it (the base `Session.clear` returns
  `error_nonsupported_operation`), and the driver swallows the error.
  Closing the old session and finding the USB device are not bounded by
  the timeout, and no bench session has timed them.
- The first attempt at `#423` (branch `archive/423-late-arming-2026-10-08`,
  dropped) armed late, from inside the run loop, while the run was still
  at 0 kV before its first step. Its HV review found that it cannot arm
  on the bench. The late baseline's ten reads had to finish before the
  first step, 2 s into the run clock, which holds only for reads under
  about 0.067 s. One `measure_raw` takes about 0.13 s on the bench: per-run
  medians of 104 to 141 ms in nine bench telemetry.csv files (rows with a
  V_Out read minus rows without one; the run.log baseline spans agree).
  The only late arming the bench could complete was blind: the scope
  dropped again mid-baseline, the run armed on 1 of 8 reads, and it was
  recorded as armed. A hung read could skip the first ramp, and the tests
  could not tell a learned baseline from none, because the fake read
  0 µA at 0 kV.

**Decision (owner, 2026-10-08; `#423`).**

1. The wait happens at the arming line, before the run clock starts.
   Only a ticked LIVE run whose scope is gone there waits, and only while
   the scope's own Reconnect is in flight. The SG is on at 0 V, as it
   always is there (DC, offset 0, output on), and nothing writes its
   offset until the run loop. The profile, the stills, the video (the
   recorder keeps nothing before `set_t0`) and telemetry all start with
   the run clock, so none of their timing moves, and there is no
   read-time window. No Reconnect in flight means no wait: the run goes
   on exactly as before.
2. The signal is `_scope_reconnecting`. `_reconnect` sets it on the Tk
   thread just before it drops the scope handle and clears it in its done
   callback just after the new handle is in place (after a failed
   connect, before the error box). At the arming line the worker reads
   the handle, then the flag; in the wait, the flag, then the handle. So
   a dropped handle always comes with the flag set, and a cleared flag
   means the next handle read is the Reconnect's outcome. These are plain
   attribute reads, as the worker already makes of the handle, with no
   lock.
3. The bound is `SLDEA_SCOPE_WAIT_S` = 25 s: 20 s for the four 5 s
   transfers of a connect that succeeds, plus 5 s of margin for the close
   and the USB discovery, which are untimed. The wait polls every 0.1 s
   (`SLDEA_POLL_S`), ■ Abort ends it within a poll, and the run then ends
   at 0 V through the normal shutdown. The status line counts the wait.
4. When the scope is back, the on-time baseline code runs on the new
   scope: a 0.5 s settle, ten reads 0.1 s apart with the first two
   discarded, the median of at least four, and the credibility bound.
   The `#219` shadow starts from it as at an on-time arming. (The first
   version left a run NOT ARMED when a first wait ended without the
   scope, or when the baseline after a wait got fewer than four reads;
   decisions 10 and 7 reverse both.)
5. Records. run.log says when the run starts waiting, how long it may,
   and when the scope is back. A run that waited and armed then gets
   `breakdown watchdog ARMED after <t> s of waiting at 0 V for the scope
   Reconnect; ...` after the usual baseline line. setup.txt keeps the
   start line "Energize HV?" was worded from, and gets one ASCII
   `Breakdown watchdog (scope wait): <t> s at 0 V for a scope Reconnect
   <where>; <how it ended>` row per wait. (A first wait that ended
   without the scope got `#406`'s NOT ARMED records in the first
   version; decision 11 has what it gets now.)

**HV review, same day (2026-10-08).** An adversarial review of the change
above (`45c26ef`), reproduced on the real sldea_run and worker over the
scope-lock suite's fakes.

*Observation.*

- After a wait, a short baseline left the run NOT ARMED where an on-time
  arming falls back to the absolute rule. With the scope back, gone again
  during the baseline and back once more reading 120 µA on the ramp,
  nothing tripped, although the scope was read 6 times on the ramp. The
  same drop on an on-time arming armed on the absolute rule and tripped
  at 120 µA once the scope answered.
- On the fakes the worker reaches the arming line about 0.5 s after Run,
  and the baseline then takes about 2.8 s at 0.13 s reads. Opening the
  Oscilloscope tab and answering "Scope in use" takes longer than 0.5 s,
  so a Reconnect pressed in a run's first seconds most likely lands in
  the baseline, not before the arming line. Inferred, not bench-timed.
- The baseline loop did not look at the stop flag: Abort or the window
  closing waited out all ten reads, up to 10 x 5 s on a scope that times
  out on each.
- The records said "Abort was pressed" also when the window was closed:
  `_on_app_close` sets the same flag. An on-time short baseline left
  setup.txt saying "baseline learned at 0 kV".
- The tests missed a connect that fails during the wait and the order of
  the Reconnect's writes: five of the reviewer's eight mutants survived.

*Decision (owner, 2026-10-08).*

6. A Reconnect in flight during the baseline is waited for too. When the
   baseline ends with fewer than 4 good reads and `_scope_reconnecting`
   is set, the run waits at 0 V again and then takes the whole baseline
   again, still before the run clock starts. One bound covers every wait:
   all of them end within `SLDEA_SCOPE_WAIT_S` of the first one's start,
   and no new wait starts once it is spent.
7. A baseline still short of reads (fewer than 4 of 8), on time or after
   a wait, arms on the absolute rule |I| >= trip. This reverses the first
   review's advice to leave such a run NOT ARMED. The absolute rule reads
   whatever scope there is on every 0.5 s tick and trips as soon as one
   answers, and reads that keep failing raise the 10 s CURRENT MONITORING
   LOST alarm. A NOT ARMED run with telemetry off reads nothing and raises
   no alarm. The cost is precision at a non-zero rest offset: at the
   07-29 era's −16 µA, a 100 µA absolute trip is 84 µA one way and
   116 µA the other.
8. The baseline checks the stop flag before each read, so Abort or the
   window closing ends it at once, and no baseline verdict is logged for
   a run that is over.
9. Records. A run that fell back gets the existing run.log line
   `watchdog baseline unavailable (<n>/8 reads ok) — absolute trip ...`
   and a new ASCII setup.txt row, `Breakdown watchdog (start): armed on
   the absolute rule |I| >= <trip> uA; only <n> of 8 0 kV reads
   answered`, so setup.txt no longer claims a learned baseline it did not
   get. A re-wait logs `breakdown watchdog: only <n> of the 8 baseline
   reads at 0 kV answered, and a scope Reconnect is running, so the run
   waits for it here at 0 V, up to <t> s more ...`, and its setup.txt row
   says `after only <n> of 8 0 kV baseline reads answered`. A stopped wait
   says "the run was stopped (Abort or the window closed)": both set the
   same flag, and telling them apart would take new state for a record
   only.

**Owner decision, same day (2026-10-08): one rule.** After the HV
re-check of `713208c`.

*Observation.*

- With decisions 1 to 9, a ticked LIVE run with no scope at its arming
  line (a first wait that ended 'failed' or 'timeout', or no Reconnect in
  flight, for example one that had already failed) still went on NOT
  ARMED, as `#406` decided. With telemetry off it then took no monitor
  reads at all: a scope that a later Reconnect brought back was read only
  at the snapshots, and nothing could trip.
- The reviewer's E6, an armed watchdog with no scope: each tick's read
  raises on the None handle, is caught, is logged once ("⚠ monitor scope
  read failed"), and counts toward the 10 s CURRENT MONITORING LOST
  alarm, which only logs. The next tick reads `self.scope` afresh, so a
  later successful Reconnect is picked up. In this branch's test of it,
  with the first Reconnect failing at the arming line and a second
  pressed 11.5 s into the run clock: the alarm at +10.0 s, monitoring
  recovered at +12.2 s, the trip at 120 µA at +13.2 s (1.1 s after the
  recovery, the 1 s confirm), and BREAKDOWN-ABORT at +13.5 s.
- The re-check's low finding: a Reconnect that finishes before the
  baseline ends has already cleared the flag, so nothing waits, and a
  short baseline with a fresh scope in place fell back to the absolute
  rule instead of being taken again. That costs precision, not
  protection.

*Decision (owner, 2026-10-08).*

10. One rule: a ticked LIVE run always arms. With a usable 0 kV
    baseline it trips on |I − baseline|; with no usable baseline, or no
    scope at its arming line at all, on the absolute rule |I| >= trip.
    Only a stop (■ Abort or the window closed, or a check before the HV
    such as the video codec check) leaves it NOT ARMED: during a wait, or
    before the arming line with no scope there. This supersedes `#406`'s
    decision 8 (run on NOT armed) for the no-scope case. A run with no
    scope at its arming line takes no baseline (nothing could answer it).
    A ticked LIVE run with no scope when ▶ Run is pressed is unchanged:
    "Energize HV?" says OFF (no scope to read the current) and it does
    not arm.
11. Records, `sldea_profile.absolute_no_scope_record`: run.log says `⚠
    breakdown watchdog armed on the absolute rule |I| >= <trip> uA with
    no scope at the arming line: nothing is read until a scope Reconnect
    succeeds, and the monitoring-lost alarm fires after 10 s`, and
    setup.txt gets `Breakdown watchdog (start): armed on the absolute rule
    |I| >= <trip> uA; no scope at the arming line`. A wait that ended
    without the scope logs how it ended first. The NOT ARMED wording is
    kept only for a stop (`stopped_not_armed_record`): `NOT armed (stopped
    while waiting for the scope)` or `NOT armed (stopped before the arming
    line)`. `#406`'s "(a Reconnect?)" warning and its `NOT armed (no
    scope)` row are gone. The armed-after-waiting line no longer says "as
    at any arming"; it is written only after a baseline was taken.
12. The `#219` shadow runs as it does at any arming without a baseline:
    it is built with no 0 kV location (`base_loc` None), reads nothing
    while there is no scope, and once a scope answers it seeds its window
    from settled landing reads before it judges any. So a fault already
    present when the scope comes back is learned as normal by the shadow;
    the fixed rule's absolute trip is what catches it (E6's 120 µA).
13. A baseline short of reads, with the flag clear but a different scope
    session in place than the one it started on (a Reconnect finished
    during it), is taken once more on that session, within the one bound.
    One retake only; a second short baseline falls back to the absolute
    rule. run.log and setup.txt (`Breakdown watchdog (retake): ...`) say
    so.

**What it costs.** A run that waits holds the Trek at 0 kV with the SG
output on for up to 25 s longer before its first frame; the status line
and run.log say why. A run that falls back to the absolute rule trips at
|I| >= trip whatever the rest offset. A run armed with no scope reads
nothing until a scope Reconnect succeeds, and its 10 s CURRENT
MONITORING LOST alarm only logs. The remaining exposure is the one any
armed run has: a returning scope that answers slowly can hold the run
thread, the one that writes the SG, for up to 5 s per transfer
(`TekMSO24.TIMEOUT_MS`). The "Scope in use" question still tells the
operator to abort and reconnect when the run started only seconds ago;
it is unchanged.

**Tests.** `tests/test_sldea_watchdog_reconnect_wait.py` (21 tests)
drives the real sldea_run, worker, `_reconnect` and `_run_bg`: connects
run on their own thread and their done callbacks on a pumped "Tk"
thread. Reads take 0.13 s and the scope reads 7 µA at 0 kV.

- Scope back 1 s after the press: no offset write until the new scope's
  ten baseline reads are done, a 7.0 µA baseline, the shadow built from
  (7.0, 0.0), and a trip at 120 µA over the 100 µA trip. At −95 µA it
  trips too, which only a watchdog holding the 7 µA baseline can
  (|−95 − 7| = 102, |−95| = 95).
- A connect that fails 0.5 s into the wait ends it then, and one that
  never finishes ends it at the bound; either way the run arms on the
  absolute rule with no scope and says so. A scope back between two
  polls, with the bound passed in between, still counts as back.
- The reviewer's E6: a first Reconnect that fails at the arming line,
  then a second 11.5 s into the run clock bringing back a scope at
  120 µA. The monitoring-lost alarm at +10.0 s, monitoring recovered at
  +12.2 s, the trip at +13.2 s and BREAKDOWN-ABORT at +13.5 s; the
  shadow built with no baseline.
- The Reconnect's writes, recorded in order: the flag up before the
  handle is dropped, the new handle in before the flag goes down, the
  flag down before a failed connect's error box, and nothing for another
  instrument.
- A Reconnect at an on-time baseline's fourth read: a re-wait, the
  baseline again on the new scope, and a trip at −95 µA. A second
  Reconnect during a waited baseline: armed after two waits, a trip at
  120 µA. A 3 s bound: the re-wait gets only what is left, and the run
  arms on the absolute rule with the row that says so.
- A short baseline, on time and after a wait: the absolute rule, its
  setup.txt row, and a trip at 120 µA once the scope answers again.
- Abort 0.3 s into a wait: over in under 1 s at 0 V, NOT ARMED. Abort
  at the second of ten 1 s baseline reads: over in under 1.6 s, with no
  verdict. Abort before the arming line with no scope: the SG never
  switched on, NOT ARMED (stopped before the arming line).
- A Reconnect that failed before the arming line means no wait, and
  the absolute rule with no scope. An on-time arming is unchanged.
- A session that stops answering at the fourth baseline read and a new
  one in place by the last: one retake on it, and a trip at −95 µA. A
  second such drop: no second retake, the absolute rule.
- Mutants for decisions 10 to 13, all four killed: a run with no scope
  left NOT ARMED, a run armed after a stopped wait, no retake, and a
  baseline taken with no scope.
- Mutants, run at `713208c` (before decisions 10 to 13): the reviewer's
  runner, with its anchors moved to the fixed code, plus eight for
  that round's paths. All 16 are killed. The
  reviewer's M1 to M8 are the flag's two write orders, no clear on a
  failed connect, no 'failed' end, arming after any wait, the bound
  checked before 'back', and the shadow losing its baseline after a
  wait; their M4 disabled the NOT ARMED branch decision 7 removed, so
  its inverse puts that branch back. M9 to M16 are a baseline blind to
  Abort, no re-wait, a bound per wait instead of one, no fallback row,
  no first wait, the waited arming or every arming dropping its
  baseline, and a wait blind to Abort.
- `#406`'s NOT ARMED test in `test_sldea_watchdog_default` is now
  `test_a_scope_lost_before_the_arming_line_arms_on_the_absolute_rule`:
  the scope it drops before the arming line (no Reconnect marked, so no
  wait) comes back 0.3 s later and trips the run at 120 µA, where that
  run used to go to its end. Decision 10's tests fail on `713208c`.

**Bench.** No new instrument I/O: the waits read two attributes, and the
baseline is the existing reads. The `#369` HV section gets a line for it.

## A LIVE run asks before the scope's Reconnect closes the session its watchdog reads (2026-09-24)

**TL;DR:** during a LIVE run, the Oscilloscope tab's Reconnect used to
close the scope at once. That left the breakdown watchdog blind until a
new session was up, and for longer if the connect failed. Now it asks
first, default No. Yes reconnects as before, which is how a dropped link
is recovered without aborting.

**Observation.** PR #336's adversarial review found this, and it was
checked on #336's head `cde5562`. Of the five Reconnect buttons, the LIVE
lock (audit 2026-07-25 C1) refuses only the SG's. `_sldea_worker` reads
`self.scope` on every monitor tick. Unlike the SG's, the scope handle is
not captured at the start. A scope Reconnect sets `self.scope = None` on
the Tk thread, then closes the old session and opens a new one on a
`_run_bg` worker. Until that lands:

- every watchdog read fails. `BreakdownWatchdog.update` ignores an
  unreadable sample: it neither counts toward a trip nor resets the 3 s
  streak;
- periodic telemetry rows are blank, with `i_status` `error`. A snapshot
  taken meanwhile skips its scope read: blank kV/µA, status `skipped`,
  nothing logged;
- 10 s after the first failed read, the run logs "CURRENT MONITORING LOST
  … breakdown watchdog is BLIND" and carries on (policy 2026-07-25). A
  connect that takes longer than that raises the alarm too, followed by
  "current monitoring recovered".

If the connect fails, `self.scope` stays None until a later Reconnect
succeeds. A successful one sends no vertical, timebase or trigger
command. After the USB open, the driver sends `*IDN?`, `DATA:ENCDG
RIBINARY` and `DATA:WIDTH 2`, which set the waveform-transfer format. Its
device-clear call does nothing over USB: PyVISA-py 0.8.1 does not
implement one, and the driver swallows the error. The monitor loop picks
up the new handle on its next tick. The worker's first seconds are the
exception; see Limits.

**Decision (Anatol, 2026-09-24).** Three answers were offered: refuse, as
for the SG; ask first, default No; or leave it allowed. Anatol took the
recommended one, ask first. The trade-offs:

- Refusing would leave a scope whose link dropped mid-run unrecoverable
  short of ■ Abort.
- Leaving it allowed let one press on a healthy link blind the run, with
  no warning beforehand.
- The question has the same shape as the run-start "No current
  monitoring — proceed?" (default No). The operator may choose to run
  unmonitored, but has to choose it.

This revises one row of the same day's scope-lock decision (PR #337, open
when this was written), which kept Reconnect usable with no question. Its
reasons still hold, so Reconnect stays usable, but behind a question now.
Whichever of the two merges second has to bring #337's texts in line:

- its `test_reconnect_stays_usable_during_a_live_run`, which fails on the
  unexpected question;
- its lock note ("…and Reconnect stay available");
- its Oscilloscope-tab manual line ("…and Reconnect still work");
- its handoff entry;
- the comment in its `reconnect_scope()`.

**How it is built.**

- `_reconnect` asks after its existing checks, in their existing order:
  the Linux gate, the SG LIVE lock, then PR #336's `'connect'` busy
  guard. A connect in flight gets the busy note and no question.
- It asks only when the key is `'scope'`, a scope handle exists, and
  `_sldea_live_ch` is set. That flag means a LIVE run; a DRY run claims
  nothing, as with the SG lock.
- With no handle there is nothing to close, so it goes straight through.
  That covers a LIVE run started without a scope, and the retry after a
  failed Reconnect.
- While the question is up, the run keeps reading the old session.
  Nothing is closed until Yes.
- No leaves everything as it was.
- Yes runs the busy check again before touching the handle, because the
  dialog ran the Tk event loop and the first check is stale. Then, if the
  run is still on, it writes one run-log line ("⚠ scope Reconnect during
  the LIVE run (confirmed) …") and takes the unchanged Reconnect path.
- No new SCPI, and no change to the worker or the watchdog.

**Limits.**

- **A Yes in the worker's first seconds leaves the whole run without a
  watchdog, and nothing says so.**
  - The worker builds the watchdog once, after the run folder, the camera
    controls and the SG setup, and only if `self.scope` is set at that
    moment.
  - Telemetry opens the same way, but logs "telemetry armed but the scope
    is gone". The watchdog logs nothing, and the run-start line has
    already called it armed.
  - The window is about 0.3–1 s by #337's review, and up to 5 s with the
    video branch. A Yes during the 1.5 s of baseline learning that follows
    costs the baseline instead: the trip falls back to absolute.
  - This is older than the question: before it, one click with no
    question did the same. So the question only tells the operator to say
    No in the run's first seconds.
  - The fix is to arm from `wd_on and not dry`, so the 10 s alarm covers
    the gap. That changes the run itself, so it is its own change. #337
    reached the same verdict.
- **Not bench-checked: closing a session in the middle of a read.**
  - The question sends the operator to Reconnect exactly when the scope
    has stopped answering. That is when the worker is likely blocked in a
    read (up to the 5 s timeout), holding the instrument lock.
  - `close()` takes no lock, so PyVISA-py disposes of the session under
    that read. Reconnect has always done this. Whether it fails cleanly
    or can take the process down, skipping the SG ramp-down, is unknown.
  - It can be checked without HV: start a DRY run with telemetry on, pull
    and replug the scope USB, press Reconnect, repeat a few times, and
    watch for a hang or crash.
- **The question cannot tell a healthy link from a dead one.** The
  operator decides, from the run log's "monitor scope read failed" and
  "CURRENT MONITORING LOST" lines, which appear when the watchdog or
  telemetry is on. Asking only until the worker has flagged the loss
  would need the worker to publish that state. Not done.
- **A LIVE run with both the watchdog and telemetry off still gets the
  question,** although it reads the scope at snapshots only. `sldea_run`
  computes what it arms (`wd_on`, `tel_on`) but does not keep it, and the
  worker can still fail to arm it (the first limit).
- **The run log records the confirmation, not the outcome.** A failed
  connect shows up as "CURRENT MONITORING LOST", 10 s after the first
  failed read. A successful one shows up as readings resuming in
  `telemetry.csv`.

**Verification.**

- **Tests:** `tests/test_scope_reconnect_live.py` has 15 tests, in the
  stub-app style of #336's suite. It runs the real `_reconnect`, `_run_bg`
  and `_sg_live_locked` on a Tk-free stub, with a real worker thread and a
  scripted `askyesno` that can act while it is "up", as the event loop
  would.
  - On #336's head `cde5562`, the 6 tests that expect the question fail.
    The other 9 pass there too: 8 pin behaviour that has not changed, and
    one (no log line when the run ends during the question) also holds
    for code that never asks.
  - Here all 15 pass, and #336's suite still passes 9/9.
- **Adversarial review,** before the PR, as CLAUDE.md asks for HV-safety
  paths. Two independent passes ran: one tried to break the change, the
  other merge-checked it.
  - **No bypass.** The only writers of `self.scope` are `__init__`,
    start-up auto-connect, `_reconnect` and window close, which stops the
    run first. Nothing on a timer calls a Reconnect.
  - **Tk.** Tk 8.6's `msgbox.tcl` maps Escape, window close and destroy
    to No for a yes/no box. Forced on this PC's Tk, the same Tcl dialog
    returned False for all of them, and ran about 15 `after` callbacks
    while it was up.
  - **The re-check.** Nothing in gui.py can add a `'connect'` job or
    claim a run from a callback, so the re-check is defensive today.
    `_sldea_finished` can release the claim meanwhile, which the log
    guard handles.
  - **Mutation:** 46 mutants, 38 caught. Of the 8 survivors:
    - 4 are equivalent: the truthiness of the handle and of the claim,
      the log guard reading `_sldea_running`, and a key test that also
      names the SG, which its lock refuses first;
    - 1 needs a run ending and a connect starting during the dialog,
      which its grab rules out;
    - 3 dropped a sentence of the dialog. Two of those sentences are now
      pinned; the third is gone.
  - **What the review changed in this entry:** the start-up window, the
    device clear that is never sent, the `skipped` snapshot status, and
    the wording.
  - **Merges:** `gui.py` merges cleanly with #334, #335 and #337's head.
    #337 then needs the text changes listed above. Otherwise only the top
    of this file and `content.json` conflict.
- **Full suite, on the Windows PC:** 38 of 41 suites pass. The three
  failures are the known Windows-only ones: #331 fixes
  `test_easywave_export` and the plot window's resize race, and #332
  fixes `test_tk_fontfix`.
- **No bench gate:** no new instrument I/O.

## Fire and the Waveform Editor's upload obey the LIVE channel lock (2026-09-24)

**TL;DR:** during a LIVE run, two buttons could still write the signal
generator channel that drives the Trek: the Signal Gen tab's **Fire**, and
the Waveform Editor's **Upload && Select**. The upload would have switched
the Trek's DC drive to an arb at 20 Vpp. Both now refuse that channel with
the same warning that Apply and Output show. The other channel still works,
and nothing changes when no LIVE run is going.

**Observation (on `78315cc`).** The LIVE lock (`_sg_live_locked`,
2026-07-25) guarded Apply, Output and Reconnect. Two writers never asked
it:

- `sg_fire_burst` sent `C<n>:BTWV MTRIG` to either channel.
- `ArbWaveformEditor.upload` sent five commands to its Send-to channel, in
  this order: `WVDT` (the arb), `BSWV WVTP,ARB`, `ARWV NAME`,
  `SRATE MODE,TARB`, and `BSWV AMP,<2 × full scale>,OFST,0`. At the
  editor's default ±10 V full scale that is 20 Vpp, a ±10 kV swing at the
  DEA. The run loop re-sends only OFST, and only when the staircase
  moves. It never re-sends WVTP or AMP, so the arb would have played until
  the run ended.

The new suite, run against unfixed `78315cc`, records these writes on the
LIVE channel. PR #334 (`claude/sldea-sweep-interlock`) lists the same two
writers as its follow-ups.

**Decision.**

- Both call `_sg_live_locked` before anything else, as Apply does. The
  owner's rule of 2026-07-25 stands: lock the driven channel, leave the
  other usable, show the loud note. A DRY run owns no channel, so it
  locks nothing.
- The editor's lock follows its **Send to CH** box, not the channel the
  editor was opened on: an editor opened on CH2 can target CH1.
- `_sg_live_locked` takes an optional `parent`. The editor passes itself,
  as its own dialogs all do, so the note opens over the editor. On Linux,
  where LIVE runs happen, Tk draws the note itself (`msgbox.tcl`): the
  parent decides where it is centred and which window it stays above, and
  its grab blocks the whole app either way. On Windows a real-Tk check
  showed the note owned by the main window without `parent`, with the
  editor still clickable behind it. Other callers pass nothing and behave
  as before.
- An inventory test lists every function in the app modules that writes
  the SG, with the writes it makes. A new write, in a new function or in
  a listed one, fails the suite until someone decides whether the lock
  applies to it. Every writer listed as locked must ask `_sg_live_locked`
  in a top-level `if ...: return` before its first write, so the
  inventory alone would have failed on `78315cc` for Fire and the upload.
  It sees the spellings the app uses (`self.sg`, `app.sg`, `sg`, a write
  method handed out as a callback, `getattr` with a literal name, the raw
  `.inst` handle). An alias under another name is its stated blind spot.

**Every SG writer, after this change.**

| Writer | What keeps it off a LIVE run's channel |
|---|---|
| Apply (and preset / bench-profile loads, which chain through it) | `_sg_live_locked` (2026-07-25) |
| Output | `_sg_live_locked` (2026-07-25) |
| Reconnect | refused while any channel is LIVE (2026-07-25) |
| **Fire** | `_sg_live_locked` (this entry) |
| **Waveform Editor upload** | `_sg_live_locked` on the Send-to channel (this entry) |
| Webcam stepped sweep, timed-capture trigger | a `_sldea_live_ch` check before each write, from PR #334 (open on 2026-09-24). On `main` until it merges: **nothing** |
| The run itself | it owns the channel |
| Window close | asks the run to ramp down, then switches both outputs OFF |

**Limits.**

- **A job already in flight when ▶ Run claims the channel.** The lock is
  checked when the button is pressed, not again when the write goes out.
  Fire, Output and Apply send from a background job, and each command
  waits for the generator's I/O lock. The Data Logging tab's SG reads can
  hold that lock for up to the 5 s VISA timeout each. So on a stalling
  link, a job clicked just before ▶ Run could land after the run has set
  up its channel: an Output OFF would leave the run dark, and an Apply
  could swap its waveform. The run's own dialogs come first, so this
  needs a link that stalls for seconds. PR #334 closes it: a LIVE start
  refuses while any Signal Gen job (`sg-io`) is still in flight. The
  editor's upload runs on the Tk thread, and so does the claim, so those
  two cannot interleave.
- **An upload to the other channel still holds up a ramping run.** The
  upload runs on the Tk thread and holds the generator's I/O lock for the
  transfer, which the driver allows up to 20 s. While it runs, the window
  is frozen, ■ Abort included. A run that is ramping waits to send its
  next offset, in the same loop that samples the breakdown watchdog; a
  landing sends nothing, so it does not wait. The 2026-07-25 rule keeps
  the other channel usable. Whether to refuse uploads on both channels
  during a LIVE run is the owner's call.
- **The other channel is independent only if the channels are not
  coupled.** The 4055B has channel coupling / tracking settings (the
  SDG2000X-class `COUP`). With them on, a write to the other channel could
  move the driven one. Nothing in the app reads them, and reading them is
  new instrument I/O. Confirming they are off is a bench follow-up.

**Found by this entry's adversarial review, not fixed here.** Each needs
its own change:

- **Tools → Update Software → Restart now** calls `root.destroy()` and
  `os.execv` with no run check. That skips both the window-close shutdown
  and the run's own zeroing. A LIVE run leaves the Trek energized, and the
  restarted app shows an idle SLDEA tab. *Fixed by #338 (merged
  2026-09-24): Restart now and Update Software refuse during a run.*
- **The monitor scope can be reconfigured mid-run.** A bench-profile load
  or the Scope tab can do it (AC coupling on I_Out would blind the
  breakdown watchdog), and neither checks `_sldea_running`. *Fixed by
  #337 (2026-09-24): a LIVE run locks its monitor channels, timebase,
  trigger and Stop/Single/AutoSet; see its entry above.*
- **`_reconnect` can drop the handle.** It sets the handle to None before
  `_run_bg` checks its `connect` busy key. With a connect already in
  flight, the handle is dropped and never restored. *Fixed by #336
  (merged 2026-09-24): Reconnect checks for a connect in flight before it
  touches the handle.*

**Verification.**

- **Tests:** `tests/test_sg_live_lock.py` has 17 tests. They drive the
  real `sg_fire_burst`, `apply_sg_channel`, `sg_toggle_output`,
  `_reconnect`, `_sldea_finished` and the editor's real `upload` on
  Tk-free stubs, against a fake SG that records every write. The
  inventory is also tested on modules whose answer is known. On unfixed
  `78315cc`, 6 fail: both refusals, the Send-to rule, `parent`, the
  inventory's locked-writer check, and the release test (it fires on the
  live channel first). On this branch, all 17 pass.
- **Mutation:** 18 mutants were run, and 17 were caught. They include the
  three the review found surviving the first version of this suite. The
  survivor is a DRY run claiming its channel. How `sldea_run` makes the
  claim is not driven here: PR #334's suite pins it, and on `main` before
  #334 nothing does.
- **Real Tk:** a smoke on Windows built the full app with a fake LIVE run
  on CH1 and pressed the actual buttons. On CH1, Fire and Upload were
  refused with the native warning, and the editor owned its warning. On
  CH2, both went through.
- **No bench gate:** there is no new instrument I/O; the change only
  withholds writes.
- **The bench demo:** `bench/arb_demo.py` gets a no-op `_sg_live_locked`.
  Its mock `upload_arb` now also takes the `points=` that the editor has
  passed since 2026-06-27 (`fdffcf4`). The demo's upload had raised on it
  ever since, and now works again.

## ▶ Run's monitor check cannot see coupling, on/off or a stopped scope, and the bench probe learns the replies first (2026-09-24)

**TL;DR:** before a LIVE run, ▶ Run checks each scope monitor channel's
scale, attenuation, position and offset, and nothing else. So an I_Out
channel left on AC coupling, an I_Out channel switched off, or a scope
left stopped all pass, and the breakdown watchdog would then read about
0 µA, or one frozen record, from the first second. Catching these needs
scope queries that have never been run on this MSO24, so this change is
bench-side only. The §N probe now asks them. A new walk (BENCH_TEST §N2)
records what they, and the watchdog's own read, return in each blind
state, and which of the queries actually follow the front panel. The app
itself does not change until a bench session has those replies.

**Observation (#337's adversarial review, 2026-09-24; the code at
`78315cc`).**

- `_sldea_check_monitors` (`gui.py`) queries `SCALE?`,
  `PROBEFUNC:EXTATTEN?`, `POSITION?` and `OFFSET?` on the V_Out and I_Out
  channels, and `sldea_profile.monitor_problems` judges only the visible
  window and the attenuation. `_sldea_scope_readback` records the same
  four in `setup.txt`.
- Neither asks whether a channel is DC-coupled, whether it is on, or
  whether the scope is acquiring. The auto-fix already *writes*
  `CH<n>:COUPLING DC` and `SELECT:CH<n> ON`, but it is only offered when
  one of the four window checks fails.
- So these three pass the check today. The right-hand column is what we
  expect, from how Tek scopes behave; none of it has been seen on this
  scope, and §N2 is what records it:

| State at ▶ Run | What the watchdog would then read |
|---|---|
| I_Out on AC coupling, e.g. from a bench profile loaded before the run | about 0 µA whatever the current, marked `ok`, so it never trips |
| I_Out switched off | unknown. The 9.9E37 sentinel would count as over-trip and abort a healthy run once the confirm time (3 s by default) ran out. An unreadable reply would log MONITORING LOST after 10 s, and the run would carry on blind |
| the scope stopped (Stop, or a finished Single) | one frozen record, marked `ok`: no alarm ever fires |

- #337 (still open) would withhold the app's own writes to these settings
  *during* a LIVE run. Nothing checks them at the *start*, and nothing in
  the app stops a hand on the scope's knobs.
- The trigger mode adds a fourth route. In NORMAL mode the scope acquires
  only on a trigger, so if the trigger source is a channel the run does
  not read, re-coupling that channel or turning it off freezes the reads
  just as Stop does. #337 leaves those channels free. If the source is
  I_Out itself, a quiet I_Out that never crosses the trigger level does
  the same with nothing touched. The app never sets the trigger mode, so
  whether the rig is in NORMAL mode is itself unknown.

**Decision: bench first.** `CLAUDE.md` says never ship bench-unverified
instrument I/O. `CH<n>:COUPLING?` and `SELECT:CH<n>?` have never been
run on this scope, and the check cannot be designed until we know their
replies and what `MEASUREMENT:IMMED:VALUE?` returns in each blind state.
So this change touches only `bench/`, `tests/` and the docs. `gui.py` and
`sldea_profile.py` are unchanged.

What `bench/test_sldea_watchdog_probe.py` does now:

- **Section C** asks each monitor channel for `CH<n>:COUPLING?`,
  `SELECT:CH<n>?` and `DISPLAY:GLOBAL:CH<n>:STATE?`. The last is a second
  on/off candidate, in case `SELECT?` does not answer, so one bench visit
  settles it. C also asks `TRIGGER:A:TYPE?`, `TRIGGER:A:EDGE:SOURCE?` and
  `HORIZONTAL:SCALE?`, beside the `ACQUIRE:STATE?`, `ACQUIRE:STOPAFTER?`
  and `TRIGGER:A:MODE?` it already asked for #189. Each reply is printed
  raw, with a plain-words reading beside it, and C ends with a line on
  whether the trigger can stall the run.
- **Section D, `--walk`** (BENCH_TEST §N2). The operator sets four
  states on the front panel, one at a time: normal use, I_Out AC-coupled,
  I_Out off, and the scope stopped. In each state the probe reads every
  C query, then takes six raw `MEASUREMENT:IMMED:VALUE?` reads of I_Out,
  0.5 s apart as the watchdog reads it. Beside each read it says what the
  watchdog would make of it. The step then says whether its target query
  moved. It also re-reads the watched queries and `ACQUIRE:STOPAFTER?`
  after the reads, so a measurement that switches a channel back on, or a
  scope that stops meanwhile, shows up.
- **Its main result is a list: which queries follow the front panel.** A
  query counts only if it changed, at the step that changed what it reads,
  away from its reply in normal use and not to the reading a LIVE run
  needs. Only those queries can serve the check.
- **The walk ends with a restore check, and trusts only what it proved.**
  - It prints `RESTORED` only when both monitor channels read DC-coupled
    and on, the scope reads acquiring and not in Single, and the
    watchdog's own read is a readable current. All of it is judged on the
    replies from both before and after its reads.
  - A bad reading counts from any query. A good one counts only from a
    query on that list. Everything else is `NOT CONFIRMED`, for the
    operator to check on the screen.
  - `NOT READY FOR A LIVE RUN` asks again after each fix. `NOT CONFIRMED`
    ends the walk, because reading again cannot confirm what the probe
    cannot see.
  - A walk that started blind is judged on what a LIVE run needs, and is
    never sent back to how it started.

Why these choices:

- **The operator makes each change by hand.** Two reasons.
  - The probe stays query-only. Apart from the driver's connect sequence
    (a VISA device clear, `*IDN?`, and the waveform-transfer format
    `DATA:ENCDG`/`DATA:WIDTH`, which the app also sends on every
    connect), its only writes are the `MEASUREMENT:IMMED` TYPE and SOURCE
    that every measurement sends. A test holds that through the real
    `TekMSO24` constructor, in both modes.
  - The check has to recognise a state that a person or a bench profile
    set. If the probe wrote `COUPLING AC` and read it back, it would only
    prove the query echoes the probe's own write.
- **Proof before trust.** The first version trusted any reply it could
  parse, and this entry's adversarial review broke it. `SELECT?` answered
  1 while `DISPLAY?` followed the panel, and a walk that left CH3 off
  printed `RESTORED` and exited 0, because the restore read `SELECT?`
  first. A query that did not move when the operator changed what it
  reads says nothing about the panel, so it can never vouch for a good
  state.
- **The raw reply is always the record.** The readings beside it
  tolerate a header (`:CH3:COUPLING DC`) and Tek's short keywords
  (`NORM`, `RUNST`, `DCREJ`, `EDG`). HEADER is off in practice, but
  nobody has seen these replies. A reply the probe cannot read is shown
  as not recognised, never guessed at.
- **The read verdicts use the driver's own rules.** The walk classifies
  a measurement reply exactly as `TekMSO24.measure_raw` does, header
  intolerance included, because the point is what the watchdog would
  have seen. A test holds the two together on the real driver.

**Follow-up: to be built only after a bench session has verified the
replies, citing that session's date.** Not code now.

1. `_sldea_check_monitors` also queries `CH<n>:COUPLING?` and on/off on
   both monitor channels, plus `ACQUIRE:STATE?` and
   `ACQUIRE:STOPAFTER?`. It uses only queries the walk showed follow the
   front panel.
   - Refuse, or offer to fix, a monitor channel that is not DC-coupled or
     not on, and a scope that is not acquiring or is in Single.
   - Pass these facts into `monitor_problems` as arguments, so the logic
     stays headless-testable.
   - The auto-fix already writes `COUPLING DC` and `SELECT ON`. A stopped
     scope needs the driver's `run()` (`ACQUIRE:STOPAFTER RUNSTOP`, then
     `ACQUIRE:STATE RUN`). That is what the Oscilloscope tab's Run button
     sends, and #337 leaves that button allowed during a run.
   - A query that fails is still reported as "SKIPPED, not passed", as
     the four window queries are today.
2. `_sldea_scope_readback` records each monitor channel's coupling and
   on/off state in `setup.txt`, so a run records what it was coupled
   with.
3. Let the walk's replies decide how hard to gate:
   - If `MEASUREMENT:IMMED:VALUE?` on a switched-off channel returns the
     sentinel, that run would false-trip, and a refusal fits.
   - If identical reads reliably mark a stopped scope at the rig's
     timebase, detecting a mid-run freeze is possible. That is the older
     STOP-detection follow-up in `PROJECT_HANDOFF.md`, and it stays a
     separate change.
   - If `TRIGGER:A:MODE?` reads NORMAL on the rig, the check also has to
     settle the trigger-source question above. If it reads AUTO, that
     question is moot.

**Verification.**

- **Adversarial review**, by a fresh agent before the PR opened. Its
  worst finding: the first version's restore check could print
  `RESTORED` and exit 0 with I_Out still off or AC-coupled, because it
  trusted a query that the walk had just shown ignores the panel. It also
  found that the restore:
  - ignored the second read of the queries, and Single mode;
  - put-back text named only CH3 and always said Run/Stop.

  And, outside the restore:
  - the query-only claim left out the connect sequence;
  - this entry stated #337 and unobserved scope behaviour as fact;
  - a HEADER-ON table was unreadable;
  - a digital or AUX trigger source was called safe;
  - `--ich == --vch` was accepted;
  - `--selftest` could overwrite a real report.

  All of it is fixed, each with a test, and the review's own reproduction
  scripts were re-run against the fix.
- **Tests.** `tests/test_bench_watchdog_probe.py` has 60 tests, and all
  pass in under a second. It needs no hardware.
  - The parsers, with and without a header, and short and long keywords.
  - The classification, against the real `TekMSO24` on a recording
    session.
  - The query-only claim, held twice. It holds on the driver in both
    modes. It also holds through `main()` and the real constructor: the
    first four commands are the connect sequence (device clear, `*IDN?`,
    `DATA:ENCDG`, `DATA:WIDTH`), and every command after them is a query
    or a `MEASUREMENT:IMMED` TYPE or SOURCE.
  - Which queries count as following the front panel, and every restore
    verdict. That includes the review's cases: a stuck `SELECT?` beside a
    tracking `DISPLAY?`, a stuck `COUPLING?`, a stop or a Single pressed
    during the reads, and unreadable V_Out.
  - The whole walk against the selftest's fake front panel:
    - every step moving;
    - a step that did not move;
    - a change left over from an earlier step;
    - a restore that takes two tries, one given up, and one quit before
      the check;
    - a Ctrl-C, and a closed stdin;
    - a query the scope never answers, which must not loop;
    - a read that switches the channel back on;
    - a start that already reads blind.
  - That every output name, the selftest's included, falls under the
    existing `.gitignore` patterns.
- **Mutation.** 100 mutants were run on the final code, and all 100 were
  caught, each by a named test failure.
  - The first version's pass left four survivors, and each became a
    test: `DCREJ` described as DC-coupled, errors-only reads left
    unexplained, table rows with trailing spaces, and two-digit channels.
    It also exposed two harness hazards. An operator that always pressed
    Enter would hang the suite instead of failing it, and a Ctrl-C
    escaping the walk would kill the process. Both are fixed, and the
    selftest's own scripted operator now types q at a third restore
    prompt.
  - The redesign's pass left three survivors, and each became a test:
    one proven query vouching while another went silent, `_reading`'s
    own contract, and Single pressed during the reads.
- **Selftests.** `--selftest` and `--selftest --walk` both run clean.
- **Python 3.11.** The bench runs 3.11. Two independent tokenizer scans,
  mine and the reviewer's, found no f-string that needs 3.12. Each scan
  was itself checked on known-bad samples.
- **Full suite, on the Windows PC:** 37 of 40 suites pass, in both full
  runs. The three that fail are the known Windows-only ones:
  `test_easywave_export` and `test_sldea_plot_gui` (#331) and
  `test_tk_fontfix` (#332).
  - In the first run, `test_sldea_plot_gui` also failed
    `test_the_click_through_is_discoverable_and_does_not_go_stale` once,
    with an `IndexError` on the window's prepared runs.
  - It did not recur in three standalone runs on this branch, nor in
    three on `origin/main`. There, the known resize race failed 2 of 3
    runs, and the third skipped 2 tests ("desktop too short").
  - No file this change touches is imported by that suite.
- **Merges** (trial merges onto this branch's final commit):
  - Every open branch with its own top entry in this file conflicts with
    this change only here. That is #333, #334, #335, #337, #338, #339,
    #340, and the local video and plot branches. Keep both entries.
  - `BENCH_TEST.md` merges cleanly with #334's §R and the video branch's
    §Q, because this change edits §N only. #331, #332 and #336 merge
    cleanly.
  - Stacked with #331–#334, #336–#338, #340 and the local plot and
    preview-marker branches, all 46 suites pass on the Windows PC.
  - #335, #339 and the video branch conflict with other branches in that
    stack, in files this change does not touch.
- **No bench gate:** this adds no app I/O. The probe is the bench tool.

## A LIVE run switches its SG channel on under the SG's lock, so a window close cannot leave the output ON at DC 0 V (2026-10-21)

**TL;DR:** A LIVE run's first SG writes (load and polarity, DC at 0 V,
output ON) checked the stop once, outside the SG's I/O lock. If those
writes queued behind a long hold of that lock, a window close could switch
the outputs off first, and the run's writes could then switch its channel
back ON at 0 V. Now the run checks the stop again under the lock and makes
all three writes, and the window-close mark, before it lets go (#471). What
is sent is unchanged. Not bench-checked yet; the check is in #369.

**Observation (on `38e4cbd`, from the second adversarial review of PR
#467).**

- `_sldea_worker` read `_sldea_stop` once, then called `set_load_polarity`
  and `set_basic_wave(WVTP='DC', OFST=0.0)`, set the `_sldea_sg_dc_ch`
  mark, and called `set_output(sgch, True)`. Each driver call takes
  `instruments._io_lock` by itself, so the three writes were three
  separate lock holds, all after the one check.
- Continuous Logging reads the SG on its own thread, and one timed-out
  query holds that lock for up to 5 s (`BK4055B.TIMEOUT_MS`), longer than
  window close's 30 x 0.1 s wait. A worker that passed the check and then
  queued behind such a hold had not set the mark, so the close wrote no
  zero and went on to switch CH1 and CH2 off. Those writes queue on the
  same lock, and the run's writes and the close's then take turns on it,
  so the run's output ON could land after the close's OFF, before the
  session closed. The channel was left ON at DC 0 V.
- That is 0 V, not a level, but it is the opposite of what the close
  promises, and it is in the HV path.

**Decision (2026-10-21; the fix #471 asks for, the pattern of #460's level
writes).**

- The run's start takes `_io_lock(sg)`, checks `_sldea_stop` again under
  it, and makes the three writes and the mark before it releases the lock.
  A stop set while the worker waits for the lock means no write and no
  mark. A close that comes after the check waits for those writes, so its
  outputs-off lands after the output ON.
- `sg` is the handle the worker captured at its start, the one its finally
  block zeroes. On a LIVE run it is `self.sg`: the SG's Reconnect is
  refused from the moment `sldea_run` claims the channel, before the
  worker starts.
- Nothing sent changes: the same three calls, with the same arguments, in
  the same order. A DRY run still takes no SG lock and writes nothing.
- No deadlock. Under the lock the worker makes only driver writes, which
  re-take the same RLock on the same thread, and one attribute write. It
  hands nothing to the Tk thread there (no `_sldea_log`,
  `_sldea_set_status` or `root.after`), and no SG driver call does either.
  That matters because a Tk callback can wait for this lock (window close
  does). On threaded Tcl a call into Tk from another thread waits for the
  Tk thread to run it, so a worker that called `root.after` while holding
  the lock a Tk callback waits on would deadlock; the adversarial review
  reproduced that on real Tk. The close holds no SG lock during its wait.
  So the Tk thread can wait for the worker's hold, but the worker never
  waits for the Tk thread. A write that raises leaves the `with` block,
  and that releases the lock.
- Cost: a close that comes during the start writes waits for the rest of
  them before its own. A link that dies costs one timeout, not three: the
  write that times out raises, and leaving the `with` block releases the
  lock. Each write is bounded by the session's timeout, 5 s
  (`BK4055B.TIMEOUT_MS`), with one exception that predates this change:
  `upload_arb` on the other channel raises the shared session's timeout
  to 20 s while it runs, outside the lock, and then restores it. Before,
  the close's writes went in between the run's.

**Evidence.** `tests/test_sldea_start_under_lock.py`, 6 cases, all on the
real `sldea_run`, worker and `_on_app_close`. The fake SG takes the SG's
lock around each of its own writes, as `VisaInstrument.write` does, and
notes whether the caller already held it. The lock lets waiting threads in
strictly in arrival order and knows who holds it. It fails a wait over
60 s, so a lock-against-lock cycle fails instead of hanging, but it cannot
see a wait on the Tk thread. For that, the stub app's `_sldea_log`,
`_sldea_set_status` and `root.after` fail when the calling thread holds
the SG's lock, and every case checks that none did.

- With no contention, the last stop check before the start writes, the
  three writes and the mark are made in one lock hold the worker took
  itself, in the old order and with the old arguments.
- Abort pressed while the worker waits for the lock: no start write and no
  mark, and the run's only SG writes are its finally block's zero.
- A close while another thread holds the lock past the close's wait: the
  close writes CH1 OFF, CH2 OFF and `SYST:LOC`, nothing switches CH1 on,
  and both outputs end OFF.
- A close in the middle of the start writes: the Tk thread waits on the
  lock, the worker finishes without it, and the close's CH1 OFF lands
  after the run's ON.
- Each start write in turn times out inside the hold. The lock is free
  afterwards, no output ON lands, no level is written, and the finally
  block's zero lands. A close afterwards does not wait. The mark is set
  exactly when the DC write landed: it means the channel is in DC, where
  the close's 0 V offset is a known write, not that the output is ON. So
  a failed output ON leaves it set until `_sldea_finished` clears it, and
  the finally block zeroes that channel anyway.
- A DRY run takes no SG lock and writes nothing.

On main's code, 4 of the 6 cases fail. The end-to-end close case shows the
race itself: the run's load write, the close's CH1 OFF, the run's DC
write, the close's CH2 OFF, then the run's CH1 ON.

Fourteen mutants of the start block were run against the new file, in a
scratch copy with `python -B` and every `__pycache__` wiped. Thirteen are
caught, each by at least one case:

- main's code (one check, outside the lock);
- the stop read before the lock is taken, with the lock kept;
- the check under the lock, and the writes after it is released;
- only the output ON after the release;
- the check and the writes in two separate holds;
- the mark before the check, inside the lock or before it (two mutants);
- no check under the lock;
- the mark after output ON;
- the DRY guard dropped;
- and three from the adversarial review: a log line and a status line
  inside the hold; a failed DC write swallowed, then the mark and output
  ON anyway; and the lock taken with `acquire()` and `release()` and no
  try/finally, which a raising write leaves held by the dead worker.

The fourteenth survives, and it is equivalent: dropping the check before the
lock leaves the check under it, which stops the same writes. #460's level
writes have the same equivalent mutant. One case in
`tests/test_app_close_zeroes_sg.py` counts the run's entries into the SG's
lock, and the start's hold adds one to that count.

**Not changed.** The level writes, the finally block and the close
handler. Bench check owed in #369.

## Window close zeroes a LIVE run's SG channel when the run has not stopped in time, and a stopping run writes no new level (2026-10-19)

**TL;DR:** Closing the window during a LIVE run waits about 3 s for the
run to set its SG channel to 0 V. A run blocked longer, in a scope read
or a photo, used to get only both SG outputs switched off: its last level
stayed set, and the next Output ON put it back on the Trek. Now the close
sets that channel to 0 V itself and then switches the outputs off, and the
run loop writes no new level once a stop is asked (#460). Not
bench-checked yet; the check is in #369.

**Observation (on `f22527f`, from the adversarial review of PR #455).**

- `_on_app_close` set `_sldea_stop`, pumped Tk for up to 30 x 0.1 s, then
  called `set_output(ch, False)` for CH1 and CH2. Only the worker's
  finally block writes `set_offset(sgch, 0.0)`, and the worker is a daemon
  thread: once the window is destroyed and the interpreter exits, a worker
  that has not reached its finally block may never zero anything.
- A tick can block past the wait. The watchdog's scope read holds the
  scope lock for a TYPE/SOURCE/VALUE? triple at a 5 s timeout, and a photo
  in progress holds off the next stop check. The channel then holds
  `trek_sign * control_v_for_kv(kv)`, up to full scale. `OUTP OFF` changes
  only the output state, so the next Output ON from the Signal Gen tab
  (which sends only `set_output`) or from the front panel puts that level
  straight back on the Trek.
- Zeroing in the close handler alone is not enough. In a tick, the drive
  write follows the scope read with no stop check in between, so a read
  that comes back after the close writes the next ramp level over the
  close's 0 V.
- README's instrument quirks say nothing about OFST outside DC, and the
  Signal Gen tab never sends it in NOISE mode. A close-time OFST on a
  channel in an unknown mode would be bench-unverified instrument I/O.

**Decision (owner, 2026-10-19).**

- The worker marks its channel (`_sldea_sg_dc_ch`) right after its
  `WVTP='DC', OFST=0.0` write and before output ON. `_sldea_finished`
  clears the mark, and so does each run's start.
- After the wait, if the run is still flagged (`_sldea_running` clears
  only in `_sldea_finished`, which the worker queues after its zeroing
  attempt) and has marked a channel, the close writes `set_offset(ch,
  0.0)` to it, best-effort, then runs the existing outputs-off loop. That
  is the worker's order. No offset goes to a channel the run has not set
  to DC (a close during camera startup), to the other channel, on a DRY
  run, or after a run that finished.
- The loop skips its drive write once `_sldea_stop` is set. Abort, the
  watchdog trip and the baseline stop all set it, and none of them wants
  the drive raised afterwards. The finally block's zero is unchanged.
- The stop is checked again inside the SG's own I/O lock
  (`instruments._io_lock`), which the close's zero also takes. The
  adversarial review found why: Continuous Logging reads both SG channels
  on its own thread during a run, and one timed-out query holds that lock
  for up to 5 s, past the close's wait. A worker that passed the first
  check before the stop and then waited for the lock could otherwise land
  its level after the zero. Python does not promise which waiter gets a
  released lock, so the order cannot be left to chance.
- Cost: on a dead SG link the close makes one more write, so up to one
  more 5 s timeout before the window goes.

**Evidence.** `tests/test_app_close_zeroes_sg.py`, 15 cases. They cover
the close handler's call order on a recording SG (zero on the run's
channel, written as +0 V, then CH1 and CH2 off, then the session handed
back), every case that must not write an offset, and a dead link. Six run
the real sldea_run and worker:

- the mark lands between the DC write and output ON;
- a DRY run never marks a channel;
- Abort during a scope read makes the zero the next SG write;
- a stop set while the worker waits for the SG's lock still stops the
  level;
- every level is written while the worker still holds the lock it
  checked the stop under;
- a close during a scope read held past the wait leaves CH1's last
  writes at 0 V and output off.

Seven mutants of the fix are each caught by at least one case: no check
under the lock, no lock, no close zero, a zero without the running
check, the mark set before the DC write, the mark kept after the run,
and a zero on the claimed channel instead of the marked one. An eighth
survives, and it is equivalent: dropping the stop check before the lock
leaves the check under it, which stops the same writes. `SG_WRITERS` in
tests/test_sg_live_lock.py lists the new `set_offset`.

A second adversarial review (2026-10-19) found two more survivors that
were not equivalent, and a case now catches each. The first: the stop is
checked under the lock, but the level is written after the lock is
released, so close's zero can land between them; the recording SG never
takes the lock itself, so the earlier lock case could not see it. The
second: close writes -0.0, which the call-order compare cannot tell from
0.0. Two further survivors are equivalent: no mark reset at run start
(`_sldea_finished` always clears it), and `last_kv` updated outside the
inner check (the loop ends once a stop is asked).

That review also found an older race this change does not close. The
run's SG setup (stop check, then the DC write, the mark and output ON)
does not hold the SG's lock. A worker that passed that stop check and
then waited longer than close's ~3 s for the lock (a Continuous Logging
query can hold it up to 5 s) finds no mark set, so close writes no zero,
switches both outputs off, and the worker can then switch its channel ON
at 0 V DC before the session closes. Reaching it needs that lock held
across the whole wait, and it leaves 0 V, not a level. It is a separate
follow-up.

**Not changed.** Once the window is destroyed the close still cannot show
the HV NOT ZEROED alarm, and a worker still going when the process exits
may not write the end of its records. ■ Abort stays the way to end a run.
Bench check owed in #369.

## A window close that zeroed or switched off the run's channel is logged as that, not as FAILED TO ZERO (2026-10-20)

**TL;DR:** Since #460 a window close can set a LIVE run's SG channel to
0 V, switch it off and close the SG session before the run gets there.
It can also switch off the channel of a run that never switched it on.
The run's own zero then failed on the closed session, and run.log said
FAILED TO ZERO with an HV NOT ZEROED alarm, which was untrue. Now the
close records what it did when its writes went through, and the run logs
that instead. Every other failed zero keeps the alarm (#472). The SCPI
sent is unchanged.

**Observation (on `38e4cbd`, from #467's review and #471's).**

- After its ~3 s wait, `_on_app_close` wrote `set_offset(ch, 0.0)` to the
  run's marked channel and `set_output(1, False)`, `set_output(2, False)`,
  then handed each instrument back and closed it. A worker that reached
  its finally block after that sent its zero to the closed session. pyvisa
  1.16.1 raises `InvalidSession` ("Invalid session handle. The resource
  might be closed.") on any call once `Resource.close()` has cleared the
  session (`pyvisa/resources/resource.py`, the `session` property). Every
  attempt failed, so the run logged "⚡⚡ FAILED TO ZERO THE SG OUTPUT",
  set the NOT ZEROED status and queued the HV NOT ZEROED box.
- The same happened to a run closed before it marked its channel: during
  its camera start-up, or, with #471, when its start writes find the stop
  under the SG's lock. Such a run never switched its channel on, and the
  close wrote no offset to it, but its failed zero said "the Trek may
  still be energized" (#471's adversarial review).
- A record set by the close is not enough by itself. Each close write took
  the SG's I/O lock and let it go again, so a write queued behind the
  close's writes could land before the session closed. The run's start-up
  output ON is one such write while its stop check is outside that lock
  (#471), and a thread's write would be another. A record would then speak
  for a channel that had been switched back on.

**Decision.**

- For a LIVE run still flagged after the wait, the close takes the SG's
  I/O lock (`instruments._io_lock`) before any of its SG writes and reads
  the run's mark under it. It records `_sldea_close_zeroed = (SG handle,
  channel, zeroed)` and keeps the lock until it has closed the SG session,
  in the existing order (LCR bias off, LCR and scope handed back, then the
  SG), when either:
  - the run had marked its channel, and `set_offset(ch, 0.0)` and
    `set_output(ch, False)` on it both went through: zeroed, so 0 V and
    off;
  - the run had not marked a channel, and `set_output(ch, False)` on its
    claimed channel went through: not zeroed, so off, offset untouched.
  When those writes fail it records nothing and lets the lock go right
  after the outputs-off writes, so the run's own zero still gets an open
  session. The other channel failing to switch off does not void the
  record.
- The close sets `_app_closing` as its first step. From then on, the
  run's finally block makes each zeroing attempt (offset, then output off)
  in one hold of that handle's lock, and on its own handle reads the
  record as the hold begins. When every attempt fails and that record
  names the run's own handle and channel, run.log gets, after the
  attempt's own error line, one of:
  - zeroed: "SG CH1 is at 0 V and off: window close set it to 0 V and
    switched it off, then closed the SG session, so this run's own zeroing
    found the session already closed";
  - not zeroed, and the run never marked the channel itself: "SG CH1 is
    off: this run never switched it on, and window close switched it off
    and closed the SG session, so this run's own zeroing found the session
    already closed".
  No NOT ZEROED status and no box. Otherwise the alarm, as before. A run
  that marked its channel and got only "off" from the close keeps the
  alarm: its last level may still be set.
- The "off" case rests on the mark coming before output ON, on main and
  with #471 (`test_the_run_marks_its_channel_after_the_dc_write_and_before_output_on`
  pins it). A run that never marked never switched its channel on and
  never wrote a level. Once the close's output-off went through under a
  lock held until the session closed, nothing could switch it on again.
- With no close begun, the run's zero is made exactly as before, unlocked
  and reading no record. So ■ Abort, a watchdog trip and a completed run
  shut down as they did, and the lock-entry count that
  `test_a_stop_that_comes_while_the_run_waits_for_the_sg_lock_still_holds`
  pins is unchanged here (#471 changes it for its own lock).
- Race-free because the record is written and read only under the SG's
  I/O lock, which the close holds from its writes to its session close.
  An attempt that sees the record began after the session was closed,
  with the channel as the record says and no write able to reach it
  since. An attempt that began before the close's writes sees no record,
  whatever the close does after. The flag only decides whether an attempt
  reads the record at all: one that found it unset reads none and keeps
  its alarm. The run's own mark is set only by the run's thread. The Tk
  thread clears it, at a run's start (`sldea_run`) and in
  `_sldea_finished`, but neither can run during that run's finally
  block, so its "never marked" check cannot race.
- No deadlock. A Tk call made from the worker waits for the Tk thread, and
  the close waits for this lock on the Tk thread, so the run logs only
  after it lets the lock go. No thread holds an SG I/O lock while it waits
  for the Tk thread. The close does take the LCR's and the scope's locks
  while it holds the SG's, but nothing waits for the SG's lock while
  holding another instrument's: the drivers lock only themselves, and the
  app's other explicit holds of the SG's lock (the level write, the run's
  zero, and #471's start writes) touch only the SG inside.

**Interleavings.**

| Order | CH at the end | run.log |
|---|---|---|
| close zeroes (both writes OK) and closes the session; the run's attempt comes after | 0 V, off | the zeroed line |
| close during the run's camera start-up, or (#471) its start writes find the stop under the lock: no mark; close's off OK | off, never on | the off line |
| without #471, the run's start writes queue behind the close's lock: the first lands, the rest fail on the closed session; no mark | off, never on | the off line |
| the run marks its channel while the close waits for the lock (#471's start hold) | 0 V, off | the zeroed line: the mark is read under the lock |
| the wait ends while the run is zeroing: the close waits for the lock, the run's attempt succeeds | 0 V, off | no new line; the close zeroes again |
| the close's writes failed; the run's attempt then succeeds on the open session | 0 V, off | no new line |
| the close's offset or output-off failed (dead link) | unknown | alarm |
| the close zeroed another channel | unknown | alarm |
| the close zeroed through another SG handle | unknown: the levels went through the run's handle and lock | alarm |
| the close saw no mark and only switched the channel off, but the run had marked it | off, may hold a level | alarm |
| the run's attempt failed first, then the close zeroed (before or after the run decided) | unknown when it failed | alarm |
| no close | unknown | alarm |
| the run's attempt began just before the close began, and its writes then waited for the lock behind the close's writes and session close | 0 V, off | alarm: a false one, kept, since that attempt read no record |
| a write queued behind the close's writes | that write fails on the closed session | the line, true |

**Evidence.** `tests/test_app_close_zeroes_sg.py`, 33 cases (18 new, one
extended; the lock-count case is untouched).

- On the stub close:
  - the zeroed record only when both writes went through (six cases, the
    SG writes unchanged in each);
  - the off record for a run that never marked, only when its channel's
    output-off went through (four cases);
  - no record and no lock with no LIVE run;
  - the lock held from the first write to the session close, and released
    after the outputs-off writes when they failed (five cases);
  - a write queued behind the zero lands after `close` and fails.
- On the real sldea_run and worker, with a recording SG whose session
  refuses writes once closed:
  - the zeroed line, with no status or box;
  - the off line after a close during camera start-up, and after a close
    while the run's start writes wait for the SG's lock behind another
    thread (a lock that serves waiters in arrival order);
  - the zeroed line when the run marks its channel while the close waits
    for the lock;
  - the alarm after a close on a dead link, a close that zeroed another
    channel, a close through another handle, a close that only switched
    off a channel the run had marked, a failed zero with no close (a
    record set by hand is not read), and a close that zeroed after the
    run's attempt had failed;
  - the wait running out mid-zero, both with the run's zero going through
    (offset and off together, then the close's) and with it timing out
    (alarm);
  - with no close, the run's zero made unlocked as before, under a lock
    that records every `acquire()`, so a zero that took it would be seen.
- The stub app's Tk hand-offs (`_sldea_log`, `_sldea_set_status`,
  `root.after`) fail when a worker thread makes one while it holds an SG
  I/O lock: in the app that would deadlock against the close. Across all
  33 cases there were none.
- The same 33 cases, `tests/test_sldea_start_under_lock.py` and
  `tests/test_sg_live_lock.py` pass on a trial merge with #471's branch.
  There the close-during-start case shows the run writing nothing at all,
  and on this branch alone its first start write landing and the second
  failing on the closed session.
- Mutants, each in a scratch copy run with `python -B` and no
  `__pycache__`: all 12 run on `1be81ec` fail at least one case.
  They are: suppress whenever the close ran (no write, handle, channel or
  mark check), never suppress, the zeroed record without checking its
  writes, or without the output-off, the off record without checking
  its write, no channel check, no handle check, the off line without the
  run's own mark check, the off record taken as zeroed, the record read
  when the run decides, the mark read before the lock, and the lock let
  go after the outputs-off writes. Main's own `gui.py` fails 14 of the
  33 cases.
- The adversarial review's mutants, re-run on `74c9328`, each fail
  at least one case:
  - no lock in the close: 14 cases fail, or 6 when it still records;
  - no lock in the run's zero: 6, or 2 when it still reads the record;
  - the flag ignored: 2;
  - the flag never set: 6;
  - the handle check made against `self.sg`: 1;
  - the close taking the lock only after its writes: 6;
  - the run logging its failed attempt while it still holds the lock: 9.

**Not changed.** The SCPI sent by the close and by the run. ■ Abort stays
the way to end a run, the close still cannot show an alarm once the window
is gone, and a worker still going when the process exits may not write
its line at all. One residual, on this branch without #471:
`Resource.close()` leaves the session open when `before_close()` or
`visalib.close` raises, and a write queued behind the close could then land
after it. That write can be the run's output ON, at DC 0 V. If the run's
own zero then also failed, the zeroed line would say "0 V and off" while
the output is on at 0 V. The off line cannot be wrong that way: the run
marks its channel before it sends ON, so a run whose ON could land has
marked, and it keeps the alarm. With #471 the run's start-up writes check
the stop under the same lock and cannot land after the close. No bench
line of its own: the path needs a run held past
the close's wait, which #460's line in #369 records as desk-tested only,
with no bench way to hold one.

## Update Software and its Restart now refuse while an SLDEA run is going (2026-09-24)

**TL;DR:** Tools → Update Software → **Restart now** used to restart the
app even in the middle of a LIVE run. The restart replaced the app at once,
so the run never got to set the SG back to 0 V, and the Trek stayed
energized while the new app showed an idle SLDEA tab. Now both Update
Software and Restart now refuse while any SLDEA run is going (LIVE, DRY,
or still stopping after ■ Abort), and say to ■ Abort first. With no run
going, nothing changes.

**Observation (on `78315cc`).** The adversarial review of PR #335 (the SG
writer lock) found this. `_restart_app` called `root.destroy()`, then
`os.execv(sys.executable, [sys.executable] + sys.argv)`, and checked
nothing. During a LIVE run the SG channel that drives the Trek (1 V = 1 kV
at the DEA) is ON at the run's current offset. `os.execv` replaces the
process immediately, so two things never ran:

- the run worker's `finally` block, which sets the offset to 0 and
  switches the output off. The worker is a daemon thread and died with
  the process;
- the window-close shutdown (`_on_app_close`). It sets `_sldea_stop`,
  waits up to ~3 s for the worker, then switches both SG outputs off.

It is the same class of hazard as audit 2026-07-25 C1, where Reconnect
nulled `self.sg` mid-run and skipped the ramp-down. Starting an update
did not check for a run either. The update dialog is not modal, so a run
could also be started under an open dialog whose Restart button was
already enabled.

**Decision (owner, 2026-09-24).** Two options went to the owner:

- **(a)** refuse Restart during a run, and send the operator to ■ Abort;
- **(b)** route Restart through the window-close shutdown before
  re-executing.

(b) was turned down. Mid-run it would end the run with the best-effort
3 s wait instead of ■ Abort. It would also switch both SG outputs off on
every restart. The owner chose (a), and also refusing the update itself
during a run.

- **One check: `_sldea_run_blocks(action, parent=None)`.** While
  `_sldea_running` is set, it shows a warning and returns True. The
  warning says which kind of run it is: a LIVE run on SG CH*n*, a DRY
  run, or a run still stopping after ■ Abort. It says what a restart
  would do and what to do instead. A LIVE run would end before it could
  set the SG to 0 V and switch it off, leaving the Trek energized. A DRY
  run would be cut off before it closes its run folder.
- **Why `_sldea_running`:** `sldea_run` sets it before it starts the
  worker, so before the worker's first SG write. It clears only in
  `_sldea_finished`, which the worker queues as the last step of its
  `finally`, after its attempt to set the SG to 0 V and switch it off.
  So a run that is still stopping is refused too. Nothing in `sldea_run`
  writes the SG before the flag is set. If the zeroing attempt fails on
  a dead link, the HV NOT ZEROED alarm goes up and the flag still
  clears, as it did on `78315cc`. Until this entry nothing tested either
  ordering; both are now tested on the real worker (see Verification).
- **A DRY run is refused as well.** It drives nothing, but a restart
  would cut it off before it closes its run folder.
- **Restart now checks on every click**, not when the dialog was built.
  Its warning is parented on the update dialog.
- **Update Software checks first**, before the script lookup and before
  its own confirmation question. Its warning gives the owner's two
  reasons for refusing the update and not only the restart:
  - Restart now is refused until the run ends anyway.
  - The update copies files onto the shared drive the run may be saving
    to. It rsyncs and pip-installs onto the same NAS as the default
    output folder. A stalled share has delayed this run loop's HV path
    before (review 2026-08-05). Whether an update's traffic causes such
    stalls was not measured.
- **With no run going, nothing changes.** Update asks its question as
  before. Restart destroys the window and re-execs the same command line.
  Restart is still **not** the window-close shutdown: SG outputs and LCR
  bias stay exactly as they are. The manual now says so.

**Adversarial review (before the PR).** There was no blocker. The gate
held on the real worker: Restart pressed while the worker was zeroing the
SG was refused.

- **The MAJOR finding: nothing tested the two orderings the gate relies
  on.** Any of three changes would have re-opened the hazard, and every
  suite would still pass:
  - a worker that queued `_sldea_finished` at the top of its `finally`;
  - an error path that cleared the flag;
  - a `sldea_run` that claimed the run after starting the worker.

  All three are now tested on the real worker.
- **Also fixed:**
  - the process-ender check was narrower than the hazard;
  - a stale `_sldea_stop` after ■ Abort was untested;
  - the messages said "ramp-down" for what is a step to 0 V;
  - the update refusal gave a reason that did not hold;
  - the display-less part of the suite did not check the button's parent
    wiring;
  - the first version of the figures below was imprecise.
- **Left to the owner:** the first two Limits below.

**Limits.**

- **The flag clears even when the zeroing failed.** This is unchanged
  from `78315cc`. The HV NOT ZEROED alarm is modal. Once the operator has
  acknowledged it, Restart is allowed while the Trek may still be
  energized. Whether to refuse Restart until a not-zeroed alarm has been
  dealt with is the owner's call.
- **Starting a run while an update is running is not refused.**
  `sldea_run` does not read `_updating`, and the update dialog is not
  modal. Restart stays safe, because it is checked on the click. But the
  share traffic the owner gave as a reason can still overlap a run in
  that order. If the owner wants this refused too, PR #334's start gate
  (`_sldea_start_conflicts`) is the natural home.
- **Window close is unchanged.** It is still a best-effort ramp for a run
  (it waits up to ~3 s). A LIVE run still ends through ■ Abort
  (CLAUDE.md).
- **The flag could stick on.** Update and Restart would then be refused
  for the whole session, saying a run is in progress. Two ways, neither
  seen:
  - the worker dies before its `try` block;
  - `sldea_run` raises between setting the flag and starting the worker
    (its `finally` only disarms the log buffer).

  ▶ Run would be stuck the same way already. Window close still works:
  it waits 3 s, then switches both SG outputs off.
- **The process-ender check sees only the spellings the app uses:**
  - `os.exec*`, `os._exit`, `os.abort` and `sys.exit`;
  - `raise SystemExit`;
  - the Tk root's `destroy` and any `.quit`;
  - those names imported from `os` or `sys`.

  It counts both calls and names handed out as callbacks. It does not see
  an alias under another name (`r = self.root; r.destroy()`), a widget's
  `winfo_toplevel().destroy()`, or a `getattr`. Its scope is gui.py plus
  every repo module it imports, worked out from the source.
- **Some endings no in-app check can cover.** A signal (Ctrl-C, SIGTERM),
  logout or a crash also ends the process without the worker's
  `finally`. Only hardware can cover those.

**Found while doing this, not fixed here.** **Restart now probably
reloads the OLD code on the bench.** `launch_gui.sh` runs `gui.py` from a
per-user local cache (`~/.cache/scpi_control/SCPI_Control`), and it
refreshes that cache only when the launcher itself starts. The update
deploys to the share. `os.execv` re-runs the cached path, with the cached
`PYTHONPATH`, without going through the launcher. So the restarted app is
the version that was already running. The exception is when the cache sync
failed at launch: the app then runs from the share, and a restart would
load the new code. This was read from `deploy/launch_gui.sh.reference`;
the live copy on the share was not checked. It is filed as a separate
task. **Follow-up (2026-09-24): reproduced against the reference copy and
fixed in #340.** Restart now runs the desktop launcher again when the app
runs from the cache. The bench check is pending; see
`deploy/BENCH_PC_NOTES.md`.

**Verification.**

- **Tests:** `tests/test_update_restart_guard.py` has 21 tests.
  `gui.messagebox` is a recorder, and `gui.os` is a stand-in whose `execv`
  records the call instead of re-executing. The tests:
  - **Stub tests:** they drive the real `_restart_app`,
    `_sldea_run_blocks`, `open_update_software`, `_sldea_finished` and
    `sldea_abort` on a Tk-free stub.
  - **Real-worker tests:** they run the real `_sldea_worker` as a LIVE run
    on a fake SG whose switch-off blocks, ended three ways: it completes,
    it is aborted, or its SG link fails during setup. While the worker is
    stuck in its zeroing, Restart and Update are refused. Afterwards both
    work. `_sldea_finished` is queued once, after the offset has gone to
    0 and the output off.
  - **Source checks:** one pins that `sldea_run` claims the run before it
    starts the worker. Another pins the button's parent wiring, and it
    runs without a display.
  - **Real-Tk test:** it builds the real update dialog, starts a fake LIVE
    run after the update has finished, and presses the real Restart now
    button.
  - **Process-ender inventory:** every call that can end the bench app's
    process, with the gate check for the gated ones, plus two self-tests
    of the scanner.
- **The same suite on unfixed `78315cc`:** 13 of the 21 fail. The suite
  binds the new helper with `getattr`, so it still runs on code without
  the gate. The 8 that pass:
  - 4 check behaviour that must not change: restart with no run, a
    restart whose window is already gone, update with no run, and an
    aborted run that has ended;
  - 1 checks the claim-before-start rule, which `78315cc` already had;
  - the inventory, because `78315cc` has the same four sites (the gate
    check beside it is the one that fails);
  - the 2 scanner self-tests.

  On this branch all 21 pass.
- **Mutation:** 33 mutants were run, and all 33 were caught. The final
  pass was bytecode-safe: `python -B`, no `.pyc` written, and
  `__pycache__` wiped before every mutant. A same-length mutant written
  within the same second would otherwise run stale bytecode.
  - The first 16 cover a gate that is removed, moved after `destroy()`
    or asked but not obeyed, a gate keyed on the LIVE claim only, a
    still-stopping run ignored, a silent refusal, a lost parent, swapped
    messages, a changed argv, and Restart turned into the window-close
    shutdown.
  - 11 are the reviewer's. They include the 7 that survived the first
    version of this suite: the three flag-ordering mutants, over-refusal
    on a stale stop flag, a Quit path with `sys.exit`,
    `from os import execv`, and a lost update reason.
  - 6 are new: a Quit menu item handing out `root.destroy`, `.quit()`,
    `raise SystemExit`, ■ Abort clearing the flag, `_sldea_finished`
    queued twice, and the button passing no parent.
- **Real Tk, full app (Windows):** two runs, on the final text, with a
  fake LIVE run on SG CH1.
  - Update Software was refused with the native warning, owned by the
    main window.
  - With no run going, the usual question came up (answered Yes) and the
    real update dialog opened.
  - A LIVE run was then started under the open dialog. Restart now was
    refused while the run was going and while it was stopping, each time
    with the warning owned by the update dialog.
  - Once the run had ended, the same button asked for the restart.

  Stubbed: `os.execv`, `_find_update_script` and `_update_worker` (no
  script ran). The Tools menu item is greyed on Windows by design, so it
  was called directly. The dialogs were read and answered through user32.
- **Suite:** `run_tests.py` gave 38/40 on the Windows lab PC, twice. The
  two failures are that PC's known environmental ones: the `/tmp` path in
  `test_easywave_export` (#331) and MiKTeX's `fc-list` in
  `test_tk_fontfix` (#332). The reviewer's run gave 37/40; the extra
  failure was `test_sldea_plot_gui`'s intermittent resize race, which #331
  also fixes. `test_app_launch` skips its 4 tests on that PC (no Xvfb).
- **No bench gate:** there is no new instrument I/O; the change only
  withholds a restart.

**Merge notes.**

- **With #334 and #335:** each PR adds a top entry to this file; keep
  all of them. That is this branch's only conflict. Trial merges of the
  final tree were run with #334 alone, with #335 alone, and with both.
  - gui.py and content.json merge cleanly each time. When both are
    merged, content.json does conflict, but between #334 and #335
    themselves.
  - On the combined tree, these suites pass: this one (21/21),
    `test_sldea_interlock` (26/26), `test_sg_live_lock` (17/17) and
    `test_gui_tabs` (6/6).
- **With #336, #337 and #339:** #336 merges cleanly and #337 conflicts
  only here. Stacked with #334, #335, #336, #337 and #339 (#339 builds on
  #336), everything conflicts only in the docs, and this suite passes
  21/21. #337's `test_reconnect_stays_usable_during_a_live_run` fails on
  that stack, with or without this branch: #339 makes the scope's
  Reconnect ask first, and #339's PR body carries that test's follow-up.
- **#335's SG-write inventory is unaffected,** because this adds no SG
  write.
- **#335's own entry** lists this finding under "Found by this entry's
  adversarial review, not fixed here". Once both are merged, that bullet
  is answered here.
- **The unpushed video branch** (`claude/sldea-video-capture`) moves the
  worker's `_sldea_finished` call into a nested `finally`. The real-worker
  tests here check exactly that ordering. Their stub (`_RunApp`) may need
  the recorder state that branch adds.

## ▶ Run refuses to start beside a Webcam-tab sweep, and a sweep never writes a LIVE run's channel (2026-09-23)

**TL;DR:** a stepped sweep started on the Webcam tab before a run used to
keep writing the signal generator during it, and on the run's own channel
that overwrote the Trek drive for up to a whole landing. ▶ Run now
refuses to start beside anything that could still write its channel or
grab its camera, and asks (Enter = No) only about a sweep on the other
channel. A sweep also stops, rather than write, the channel a LIVE run
owns.

**Observation.** An adversarial review of `78315cc` found that
`sldea_run` never looked at the Webcam tab. The stepped sweep
(`_cam_seq_worker`) writes `set_basic_wave(ch, OFST=v)` once per level.
The run loop re-sends its offset only when the commanded kV changes
(`abs(kv - last_kv) > 1e-4`), so a level that lands mid-landing stays
until the next ramp. This is not an exotic wiring: the sweep's own
tooltip says its channel drives "the device under the camera", which on
this rig means through the Trek. The LIVE channel lock (`_sg_live_locked`,
2026-07-25) covered only the Signal Gen tab's controls used *during* a
run.

**Decision (the owner's rule, 2026-09-23).**

- **Refused** (`_sldea_start_conflicts` / `_sldea_start_gate`):
  - a stepped sweep on the run's SG channel. DRY runs too, because the
    sweep can still energize the Trek; the DRY message adds that a
    stopped sweep leaves its last level behind;
  - a timed capture;
  - any capture that is still stopping;
  - a camera adjustment (the `camera-ctrl` job behind Apply & Lock /
    Auto-expose / Auto-WB once / Stabilize), which rewrites the camera
    settings the run is about to lock;
  - for LIVE runs, a Signal Gen tab command still being sent (`sg-io`).
    An Apply landing after the run set up its channel could swap the
    waveform, and the run re-sends only its offset. No poller holds
    `sg-io`, so this refuses only right after an operator's own click.
- **Asked, Enter = No:** a sweep on the other channel. It does not write
  the drive channel, but it competes for the camera, and a snapshot that
  loses logs NO FRAME. A yes is written into `run.log`. This is the line
  the LIVE channel lock already draws: the driven channel is locked and
  the other stays usable.
- **When:** first, before any HV question and before the camera is
  touched. Then again at the commit point, after the camera pre-flight,
  because every dialog in between waits on the operator for as long as
  they take. The commit check never asks. The sweep allowed at the top
  passes; any other sweep is refused there. That way no dialog can yield
  to Tk between the check and `_sldea_live_ch` claiming the channel.
- **Judged by the thread, one worker at a time:** a capture counts as
  running while its worker THREAD is alive, because after Stop it still
  finishes the step it was on. The Webcam starters now refuse to start a
  new capture over a worker that is still finishing
  (`_cam_worker_alive`), so `cam_seq_thread` is always the only live
  worker and the gate can see it. The adversarial review found this
  hole, and a probe confirmed it. A sweep whose write stalls on the
  instrument lock is stopped, and then displaced by a new capture. It
  becomes invisible to the gate, and its write lands after the run's
  set-up: 2.5 kV instead of 1.0 kV for 5 s in the probe.
- **The worker check:** `_cam_seq_worker` reads `_sldea_live_ch` before
  every write and stops with *Capture failed: SG CHn is driving the Trek
  in a LIVE SLDEA run* instead of writing. The timed capture's burst
  trigger follows the same rule. The claim it reads is held from the
  commit point until `_sldea_finished` runs on the Tk side, after the
  worker has zeroed the SG and switched its output off, ■ Abort
  included. A test pins that span.
- **Left alone:** the live preview and the interval capture. `sldea_run`
  already stops the preview, and the interval capture stops with it
  (audit 2026-07-25). The gate does not tell camera indices apart: the
  run always shoots camera 0, the one camera this rig has.

**Not covered (follow-ups).**

- **Two more lock bypasses:** the Signal Gen tab's **Fire** button
  (`sg_fire_burst`) and the Waveform Editor's LAN upload (`arb_editor.py`,
  which also rewrites WVTP/OFST on its channel) both bypass the LIVE
  channel lock. *Fixed by #335 (2026-09-24): both now ask
  `_sg_live_locked` first; see its entry above.*
- **A DRY run never checks its SG channel is at rest.** A finished sweep,
  or an earlier Apply, can leave it at a level with the output on.
  Checking needs signal-generator reads, so it is new instrument I/O and
  needs a bench session first.
  *Fixed by #522 (2026-12-02): a DRY run with the SG connected reads
  its channel and refuses to start while its output is ON; see the
  2026-12-02 entry at the end of this log.*
- **Mid-run starts on main:** a sweep can still be *started* on a DRY
  run's channel mid-run, because the worker check guards LIVE runs only.
  The unmerged `claude/sldea-video-capture` adds `_cam_owned_by_sldea()`
  start guards, which close that for every run.

**Merging with `claude/sldea-video-capture`.** The two changes are
complementary. A trial merge conflicts in three places, and each resolves
by keeping both sides:

- the top of `sldea_run`'s `try:` (this gate first, then the video
  pre-flight);
- this entry beside the video entry;
- BENCH_TEST §R after §Q.

Both test suites pass on the merged tree. Two follow-ups belong to that
merge:

- With Record ticked, an other-channel sweep should be refused rather
  than asked about, because the recorder holds the camera for the whole
  run.
- The gate should count a previous run's recorder that is still shutting
  down (`_sldea_recorder.reader_alive()`) as holding the camera.

**Verification.**

- **Tests:** `tests/test_sldea_interlock.py` has 26 tests. They drive the
  real `sldea_run`, the gate, both Webcam starters, both capture workers,
  `sldea_abort`, `_sldea_finished` and the real `_sldea_worker` against a
  fake signal generator that records which thread wrote what.
- **Reviews:** two adversarial passes, one on the logic and threading,
  one on the tests and these docs. Every finding is fixed above or listed
  as a follow-up.
- **Mutation:** 29 mutants, each guard removed or weakened in turn. They
  include every mutant either reviewer reported as surviving the first
  version of the suite, and all 29 fail at least one test.
- **No bench gate:** there is no new instrument I/O (the change only
  withholds writes). BENCH_TEST §R is a five-minute DRY look at the
  dialogs for the next bench visit.

## A pair is one landing, not one kV: up/down and repeat runs stop pooling their visits (2026-09-23)

**TL;DR:** on an up/down or repeat run, Edge Review treated every frame
at one kV as a single "pair", and the pair check loosened the more often
a level was visited. Repeat runs got confidence they had not earned,
sometimes enough to auto-accept. Real hysteresis between the legs went
to review as "detection disagreement". A pair is now the two snapshots
of one landing, and a current spike only backs a collapse on its own
visit. Runs that land on each kV once come out exactly as before, and
tests pin that. That includes every rising sweep, which is every run
recorded so far.

**Observation → decision.**

- *Observed* (read in the code on `78315cc`, then measured on fixtures
  built from `SldeaProfile(...).snapshots`): `reconcile_pairs` keyed the
  best candidates by nominal kV over the whole run. `sequence()` lands
  every level below the peak twice on an up/down run, and the bottom one
  twice in a row where two cycles meet. Repeat multiplies all of it. A
  "pair" was therefore four frames (2N × 2 on a repeat), and the
  tolerance, a SUM over the members, grew with them: 12% for a real
  blob-tier pair, 24% across both legs, 72% for up/down ×3. On repeat
  ×3, pairs 16.5% apart came out `pair_confirmed`, taking conf from 0.72
  to 0.77, past `accept_conf`: a contradiction auto-accepted on both
  sides. On up/down ×2 with 30% hysteresis between the legs, all 16
  disc-fit frames below the peak were capped into review.
- The same whole-run key was used in two more places.
  `breakdown_flags` let a current event at the same kV **on the other
  leg** corroborate an area collapse, and a confirmed flag brands every
  later frame `_BREAKDOWN`: the P3_5 failure, reached by another road.
  `ramp_consistency` wrote "pair mismatch" into data.csv on all four
  frames of a level whenever the legs differed by more than 12%, which
  is whenever the run showed the hysteresis it was recorded for. And
  `sldea_plot.first_breakdown_kv`, documented as the run's FIRST
  breakdown, returned the lowest flagged kV.
- *Decision:* `se.sweep_landings(rows)` works out, from nominal kV in
  CSV order, each row's **landing** (one hold), **leg** (the direction
  of the ramp into it) and **cycle**. Pairing, corroboration and the
  consistency notes group by landing. The tolerance formula is
  untouched: it is back to the two members it was written for.
- *How a landing is found:* consecutive rows at one kV. Where two
  landings share a kV back to back, a row opens a new one only when
  **all** the evidence it carries agrees: a `step` the landing does not
  hold AND a snapshot phase it already holds. Either kind alone decides
  when a row carries only that kind: the 07-23 tags with no step column,
  or steps with no tags. The runner writes both and they always agree.
  Demanding both keeps the grouping of layouts the runner never wrote:
  `sldea_plot`'s fixtures (pre-ramp before post-ramp, no step) and
  `sldea_diag`'s self-test run (a step per snapshot). Two layouts no
  known writer produces now split where they used to pool: a step per
  snapshot with no tags, and a duplicated snapshot with no step column.
- *The watchdog's trip row* (tag `breakdown`, step 99: a sentinel, and
  also a real landing number on runs of 99+ landings) never splits a
  landing on its step. If it tripped during a hold, it belongs to that
  landing, where grouping by kV always put it. Its current therefore
  still corroborates a collapse the post-ramp frame had shown, and a
  tripped single sweep flags exactly as before. If it tripped mid-ramp,
  it is a landing of its own. This is the one place where "pair only the
  two snapshots" bends, and it bends on purpose: excluding the row would
  change tripped single sweeps. One case the rows cannot settle: a trip
  in the first seconds of a hold at the same kV as the landing before
  (the bottom level where two cycles meet), before that hold's first
  snapshot, joins the earlier landing.
- *Decision: `first_breakdown_kv` is now first in time, and the
  aggregate cap does not follow it* (from the adversarial review, same
  day). A time-ordered cap was the task as written, and on `main` it is
  wrong. `run_level_curve` pools every visit to a level. An up/down run
  that broke at 3.5 kV on the way up and stayed flagged down to 2.0 kV
  therefore holds its collapsed frames in its 2.0–3.0 kV means. A
  time-ordered cap drew that mixture into the aggregate: 101–109 at
  those levels, against 122–133 from a healthy run. On a falling single
  sweep, the cap would have kept exactly its collapsed levels. The cap
  keeps the lowest flagged kV under an honest name,
  `lowest_breakdown_kv`, so every figure is exactly as before. The first
  breakdown in time becomes the cap once the aggregate averages one leg
  per run (last bullet).
- *No change where no kV recurs, proven:* the three `78315cc` functions
  are frozen verbatim in `tests/test_sldea_edge.py` as oracles.
  Randomized inputs over five profiles and every layout must reproduce
  them exactly: stats, confs, tags and flag order. The layouts are the
  runner's rows, a trip in the hold or mid-ramp, the 07-23 tags, no
  step, neither step nor tag, rows built in code with numeric cells,
  and both fixture layouts. Five plausible wrong rules each fail those
  tests: the trip row always alone, step alone decides, post-after-pre
  splits, no resting landing, and kV parsed differently from the
  chain's own `float(cell or '')`. A sixth, phase alone decides, changes
  no single sweep and fails the landing tests instead. The eight local
  bench runs (`Downloads\Tuning\SLDEA_data`, read-only, SHA-1 of all 436
  files unchanged) were run through both versions with a real detection
  pass. Every row's landing equals its `step`, and the results match
  exactly: pairs on 420 frames (382 of them confirmed or capped by the
  pair pass), breakdown flags on all eight (the three breakdown runs
  carry 4, 1 and 13 confirmed rows), consistency notes, and the
  breakdown kV (5.75, 6.0, 5.6). The adversarial pass then ran 38,000
  randomized runner single sweeps in eight layouts and 4,000 up/down and
  repeat runs against the change. Beyond the cap, it found a crash on
  rows built in code with a numeric 0 kV. It is fixed: the helper parses
  kV as the chain does, and the oracles cover it.
- *Changed on purpose, on one kind of single sweep:* a falling staircase
  that ends on 0 kV lands there after the whole sweep. Its warm-up,
  baseline and last landing were one "pair", and a device still
  relaxing read as a mismatch on all four frames. They are separate
  landings now, pinned by a test.
- *Not changed:* the collapse and dip rules keep their "kV did not
  decrease" gate. On a falling leg it already skips the step-to-step
  checks, and it still checks inside a landing.
  `sldea_diag.repeat_pairs` is photometric instrumentation, not
  measurement. The wording that called the rule "same kV" now says
  landing in four places: the Edge Review tooltip, the manual source
  (`addendum_b_edge.json`, rebuilt at the next release), the diag
  report and the trace report.
- *For `claude/plot-hysteresis-axis`* (unmerged; it has its own
  `sweep_legs`): it gives the same landings, legs and cycles on every
  CSV the runner writes. For drawing, it makes the trip row a landing
  of its own and splits on step alone, which is fine there. When it
  lands, it can read `se.sweep_landings` instead of deriving them
  again. Its aggregate averages an up/down run's first rising leg. That
  is where `first_breakdown_kv` becomes the right cap: that leg's first
  breakdown, or no cap from the run if it broke later. Until then,
  `aggregate_cap_kv` stays on `lowest_breakdown_kv`. Note that `cycle`
  counts hysteresis loops, not Repeat passes: a plain repeat's second
  pass starts on a falling ramp, and its cycle turns only when the
  voltage rises again.

## The aggregate averages BY GROUP, the runs it averages can be hidden, and the group palette is a shape argument rather than a colour one (2026-08-10)

**TL;DR:** the cross-run aggregate produced one mean over everything
selected. It now produces one mean per operator-named group, so carbon
black and P3 are two lines on one panel, and a tick box hides the
contributing runs so the panel carries two curves instead of fifteen.
The decided band policy is unchanged and is applied **per group** — which
matters immediately, because the CB group is a single run and gets no
band plus a caption saying so, while the P3 group is five and gets its
SEM. Grouping is **assigned by the operator**, not read from any field.

**Observation → decision.** Everything below was measured today against
`Upload 20260804\SLDEA_data (1)` and
`Upload 20260805\SL Ramp Test Initial CB`, read-only, through the
plotter's own loaders and its real window.

*Why the grouping is the operator's and not a field.* `#268`'s
electrode-family sub-item was parked because it keys on the
`Electrode family:` field `#231` added to `setup.txt`, and **zero of the
13 corpus runs carry it**. That blocker applies only to AUTOMATIC
grouping. An operator selecting runs and naming a group needs no field at
all and works on every run that exists, including the whole 2026-07/08
campaign. The field, if it is ever populated, becomes a convenience that
pre-fills the grouping — not a prerequisite. Confirmed with the owner
before building.

*Why several parent folders had to come first (`#323`).* The window took
its parent from the first argument and silently dropped every preselected
run living elsewhere. On this corpus **no single parent contains both
families** — CB is under `Upload 20260805\SL Ramp Test Initial CB` and
the P3 family under `Upload 20260804\SLDEA_data (1)` — so the comparison
could not be drawn at all, whatever the aggregate did. The window now
holds several parents; the remembered-options file and the default output
folder stay keyed on the **first** of them, and the window prints which
one above the run list rather than leaving it to be discovered. Merging
several parents' remembered entries was the alternative and has no
defensible answer to "which wins": the same two folders opened in the
other order would restore different options.

*The band policy, per group, on the real data.* Unchanged from
2026-08-09 and applied to each group's own runs: SEM for n ≥ 2, and for
n = 1 **no band plus a caption saying the aggregate needs ≥ 2 runs**.
Measured on the campaign: `CB = SLCBvalidationTest` is **1 run over 6
levels, all measured, no band**; `P3` = the five poolable runs is **5
runs over 41 levels, all measured, SEM band**. Neither group carries a
current-confirmed breakdown, so neither cap fires and both caption and
console say so rather than implying the cap looked and found nothing.
The cap, the two interpolation guardrails and the first-breakdown rule
are all computed **per group** — a shared cap would let a breakdown in
the CB run truncate the P3 mean, which is a claim about P3 that no P3
device made.

*Why the group palette is a SHAPE argument and not a colour one — this
is the part worth reading.* The requirement was that group colours
collide neither with each other nor with a run colour. The first half is
achievable and achieved; **the second half is not achievable by hue at
all**, and that is a measurement rather than a compromise. Worst-case
CIEDE2000 under normal + deuteranopic + protanopic + tritanopic
simulation (Machado 2009 severity-1.0 matrices), every candidate against
every `TOL_BRIGHT` entry:

| group colours drawn | nearest other GROUP | nearest RUN colour |
|---|---|---|
| 2 | 29.23 | 8.24 (`#BB5566` vs `#AA3377`, tritan) |
| 3 | 22.05 | 3.98 (`#004488` vs `#AA3377`, protan) |
| 4 | 18.70 | 2.22 (`#DDAA33` vs `#CCBB44`, deutan) |

`TOL_BRIGHT`'s own adjacent-pair floor, measured the same way, is
**18.00**. So group-vs-group clears the run palette's own standard at
every size. Group-vs-run cannot be fixed by picking a better palette:
`TOL_BRIGHT` already spans the hue wheel, and an exhaustive search over
Paul Tol's other qualitative schemes could not get a four-colour set past
**10.67** even allowing olive, grey and brown — a muddy palette that buys
4 ΔE and loses the house look. **Decision:** take Paul Tol
**high-contrast** (`#000000`, `#BB5566`, `#004488`, `#DDAA33`, ordered by
measured distance to the run palette so the two that do collide are
reachable only at three and four groups), and carry the separation from
the runs on **shape** instead — square markers, a 2.2 pt line against the
runs' 1.8, and a line style per group — plus `--aggregate-only`, which is
the state this figure is normally read in and removes the question
entirely. Black stays first, so one group draws exactly the black solid
curve the ungrouped aggregate has always drawn. Stated with its limit
rather than claimed as solved.

*Per-level support counts are dropped on a grouped figure, and the
caption says so.* `#312` moved the counts to exceptions-only because one
row of 6 pt numbers above the x axis already collided with the marker
key. G groups want G rows, at the same x positions, with nothing on the
figure saying which row is whose. So a grouped caption states each
group's n and how many of its levels fall short in words, and the console
names each group's thinnest level. Guardrail 3 is unchanged; where it is
said moves again, for the same reason it moved the first time.

*Found while measuring the caption, and NOT fixed here.* The caption's
"Points = per-level..." line runs to **280 characters** on a default area
figure — the band widths (`, bands ±2% machine / ±1% traced`) are
appended whenever the budget bands are drawn, which is every figure not
under an aggregate. Rendered on the corpus it **clips**, ending
"…never averaged), banc" and losing the band widths entirely. Under an
aggregate the same line is 248 and fits, which is where
`CAPTION_LINE_MAX` comes from. This is a pre-existing defect on the most
ordinary figure this tool draws; it predates `#313`, and repairing it
moves the default figure's pixels, which the byte-identity guard exists
to make a deliberate decision rather than a side effect of a grouping
change. The numbers are recorded here and asserted in the suite so it
cannot get quietly worse.

*What the tidy CSV gained, and why it had to.* A `group` column, second,
beside `run`. A figure whose two lines are the CB mean and the P3 mean
cannot be reproduced from a table that does not say which run was in
which line, and the CSV is the figure's evidence. It is written from the
same opts the figure was drawn from, so it cannot describe a different
grouping than the picture. The figspec records the grouping too, keyed on
absolute run directories, so `--from-spec` re-renders two lines rather
than one.

## Guardrail 3 is stated once in the caption and marked only where a level falls short of it (2026-08-10)

**TL;DR:** the aggregate printed every level's support count in a row
above the x axis. Under the default interpolated grid that is the same
number at every level, and the row ran straight under the marker key, so
neither could be read. Decision, from Anatol against `#312`: **drop the
per-level row, state the one n in the caption, and keep a printed count
only on the levels whose MEASURED support falls below it.** Guardrail 3
is unchanged — what changes is where it is said.

*What the row actually cost.* Measured through the plotter's own loaders
on the campaign corpus, read-only. The five poolable P3 runs pool to
**41 levels, n = 5 at every one, all measured** — 41 labels, all reading
"5", and the last of them sat under the marker-fill legend. Adding
`DOT_P3_1_20260729` gives 41 levels at n = 6, again all measured, again
41 identical labels. Under the new rule both figures print **no counts at
all** and the caption carries "n = 5 at every level, all measured."

*What it was worth keeping for.* The window's own worst case is the
eight-run selection that mixes the P3 family with the three July-23 runs:
**45 levels, n = 8, and 39 of them thin** — the 0.2 kV stepper against
everyone else's 0.25 puts 1 measured + 7 interpolated on half the grid
and 7 + 1 on the other half. Those 39 keep their `a+b` counts, so the one
figure where the counts carry information still carries them, and the
console warning names the thinnest (0.2 kV, 1 measured of 8).

*Why the test is on measured support, not on n.* `n < max(n)` would have
been the obvious rule and it is the wrong one: interpolation is what
keeps n uniform, so the level carried by one measured run and seven
interpolated ones sits at **exactly full n** and would have gone unmarked
— which is the case guardrail 3 was written for in the first place.
Since `n_measured <= n <= full`, testing `n_measured < full` marks a
level iff it is short of runs OR carries any interpolation, in one
comparison.

*Why the collision was certain rather than unlucky.* The counts were
placed in axes fractions (y = 0.012 / 0.045) and the key in font-sized
padding from the corner: two different units sharing one corner, which
agree at no window size at all. Measured on a mixed-grid fixture across
figure sizes from 3.2×2.0 in to 20×9 in, the old geometry overlapped by
**20.1 px at every one of them**; both are now measured in POINTS from
the axes floor (row baselines 3 and 12 pt, key floor 24 pt) and the
clearance is **13.2 px at every size**, which is the point of using
points. The lift applies only when a count is actually printed, so every
figure that marks nothing lays out exactly as before.

*One thing this does NOT do.* On the eight-run mixed selection the 39
surviving labels still crowd each other at small window sizes — 39 marks
in 5.6 kV is dense however it is drawn. That is a selection pooling two
electrode families and two campaigns, which `#268`'s family grouping is
meant to prevent and cannot yet (zero corpus runs carry the
`Electrode family:` field); the console warning states the interpolation
share in words either way. Not fixed here, and not a reason to drop
labels — the thin levels are exactly the ones worth printing.

## Cadence guard: no corpus run can support a point-in-time breakdown mark, and the default flip is Anatol's call (2026-08-09)

**TL;DR:** the breakdown X on a cross-run figure says "the device broke
*here*". `#264` asks whether that claim is honest when the run only
measured current every few seconds. Measured today on the 13-run
campaign corpus, read-only: **zero runs carry a `telemetry.csv`**, and
of the **854** gaps between snapshots the smallest is **1.80 s** — not
one gap is at or under the **1 s** threshold the code uses, so **all 13
runs are coarse**. The guard that annotates this already ships and is
**OFF by default**; only the default is open. Two things the owner
should weigh before flipping it: it restyles **18 X marks across the 3
runs that carry any**, and the plot window's remembered-options file
would silently keep the old behaviour for anyone who has opened that
window before, while a colleague on a clean machine sees the new one.
**No decision is made here — this entry is the evidence for one.** My
recommendation: keep it OFF until the first telemetry-era captures
exist, and if it is ever flipped, ship the memory migration in the same
change.

**Observation → decision.** Everything below was measured today against
`Upload 20260804\SLDEA_data (1)`, read-only, through the plotter's own
loaders (`sp.load_run`, `sp.run_cadence`) so the numbers are the ones
the figure would use, not a re-implementation.

*What the corpus actually sampled.* 13 run folders, each with a
`data.csv`; **0 of 13 carry `telemetry.csv`** (`find -iname telemetry*`
returns nothing anywhere under the upload). So every run's cadence falls
to the fallback branch of `run_cadence` (`sldea_plot.py:350-379`): the
median gap between snapshot timestamps. Corpus-wide there are **854**
positive gaps — **min 1.801 s, median 8.055 s, mean 25.99 s, max
57.243 s** (min in `SLDEA_20260723_155425`, max in
`P3_2_2.5mL_20260728`). Against `CADENCE_COARSE_S = 1.0`
(`sldea_plot.py:347`, justified there as `sldea_profile`'s slowest
guaranteed telemetry kV/µA period, `sldea_profile.py:456`): **0 of 854
gaps fall at or under it, 854 of 854 above.** The issue's "~8 s apart"
is right on the nose as a corpus median; it is also the optimistic end.

*Per-run medians, and why the median is itself misleading here.* Five
07-23-era runs sit at **4.59 / 5.91 / 6.14 / 7.10 / 7.17 s**; the eight
07-28/07-29 runs sit at **32.48–32.53 s**. Median of the 13 run
medians: **32.49 s**; spread **4.59 s to 32.53 s**, a 7× range that a
single figure can and does mix. But the 32.5 s figure is an artifact
worth knowing about before it is printed on a caption: those runs'
spacing is strictly **bimodal** — alternating ~8 s and ~57 s
(`P3_1_2.5mL_20260728`'s first gaps: 7.20, 56.83, 8.02, 57.07, 7.94,
56.83…), the pre-ramp/post-ramp pair then the ramp-settle pause.
Corpus-wide **534 gaps are ≤ 10 s and 320 are ≥ 30 s, with nothing at
all between 20 s and 30 s.** A 50/50 bimodal split puts the median in
the empty middle: **no run ever waited 32.5 s for anything.** The guard
is not wrong to call these runs coarse — every gap is far above 1 s
either way — but `_cadence_note`'s "every 32.5 s"
(`sldea_plot.py:392-398`) states a spacing that does not occur. If the
default is ever flipped, that caption should quote the worst gap or the
pair, not the median; as an opt-in it is a smaller problem, which is one
more reason the two questions are separable.

*Where the marks actually are.* Confirmed (X-drawing) breakdown flags
exist in **3 of 13 runs, all from the 07-23 era**:
`SLDEA_20260723_152205` rows 45-48, `SLDEA_20260723_155425` row 48,
`SLDEA_20260723_233451` rows 56-68 — **18 flagged rows, hence 18 X
marks**, at cadences of 7.17 s, 4.59 s and 6.14 s. Three further runs
carry advisories, which draw nothing: `P3_5_2.5mL_0729` row 46
(`collapse? area -36% (no current signature)`), `P3_7_2.3mL_20260729`
row 64 and `SLDEA_20260729_104531` row 53 (both `transient discharge?`).
The remaining seven runs are clean. One stale-brand warning still fires,
as expected and already documented: P3_5's 35 branded rows are not
current-confirmed.

*`#264`'s own example does not reproduce, and the entry should say so.*
The issue names "P3_6's advisory event … deviation +0.0 µA at the event"
as its recorded case. **`P3_6_2.5mL_20260729` has no confirmed flags, no
advisories, and no breakdown branding at all**: 81 parseable µA rows,
median −16.00 µA, worst deviation 14.62 µA against a 20 µA threshold,
zero `_BREAKDOWN` frame names, zero notes mentioning breakdown. The
example is real but **misattributed — it is `P3_5_2.5mL_0729` row 46**,
whose current reads exactly −16.00 µA, i.e. **deviation +0.00 µA**, while
the area collapses 36 % (609028 → 364384 px across rows 44-46). That row
also happens to sit at the far end of a **57.01 s** gap (12:14:29.854 →
12:15:26.864), which makes it a *better* illustration of the issue's
point than the run it was filed under: an area collapse whose current
channel was working, said nothing, and had a minute of unobserved time
in front of it. `#264`'s argument survives intact; only the run name in
its body is wrong and should be corrected there.

*The mechanism, as shipped (merged via PR #279 / #284, opt-in).* Nothing
below changed today.
Threshold: `CADENCE_COARSE_S = 1.0` — `sldea_plot.py:347`.
Detection: `run_cadence` — `sldea_plot.py:350-379`; a present
`telemetry.csv` short-circuits to 0.5 s (`TELEMETRY_MAX_HZ`,
`sldea_profile.py:451`) without parsing the file, else the median
snapshot gap, else `(None, 'unknown')` — and an unknown cadence is
deliberately **not** coarse (`coarse_cadence`, `sldea_plot.py:382-389`).
Rendering: the mark is **annotated, never suppressed** — hollow white
face with a coloured edge (`_cross_marks`, `sldea_plot.py:603-616`) plus
a caption naming the spacing (`_cadence_caption`,
`sldea_plot.py:559-570`), wired into both draw paths at
`sldea_plot.py:731` and `sldea_plot.py:934`, each only inside
`if opts['breakdown']`.
Engine default: `make_opts(..., cadence_guard=False)` —
`sldea_plot.py:1123`, stored at `sldea_plot.py:1158`.
CLI: `--cadence-guard` in `_BOOL_FLAGS` at `sldea_plot.py:1444`, wired
at `sldea_plot.py:1541`.
GUI: the indented child checkbox "…and flag coarse current sampling" at
`sldea_plot_gui.py:902-906`, enabled only while breakdown marks are on
(`sldea_plot_gui.py:1149`), initialised at `sldea_plot_gui.py:778`,
tooltip at `sldea_plot_gui.py:561-566` — which already says in as many
words that the default "is an open decision for the bench (`#264`), not
a rendering preference".

*Consequence 1 — a flip restyles every figure this suite has drawn a
mark on.* **13 of 13 corpus runs are coarse**, so under a flipped
default no historical run escapes: every one of the **18 X marks** in
the 3 marked runs goes hollow, every figure containing any of those runs
gains the sampling caption, and the console/window gains a warning line
per coarse run. Figures drawn only from the other 10 runs are unchanged
in the marks (they have none) but still gain the caption whenever
breakdown marks are on and a marked run is present. This is
presentation of the measurement chain, not a bug fix, which is why it is
a bench decision. One partial mitigation already exists and is worth
knowing: the figspec sidecar records the option explicitly — the corpus's
one exported figure, `plots\sldea_plot_area.figspec.json`, carries
`"cadence_guard": false` (and `"breakdown": false`), and `--from-spec`
prefers the spec's value over the built-in default
(`_cli_opts`, `sldea_plot.py:1499-1521`), so **any figure re-rendered
from its spec keeps the style it was published with.** Only fresh
renders change.

*Consequence 2 — the persistence trap, and it is the real hazard.*
Precedence is **defaults < remembered < explicit** (`sldea_plot_gui.py:746-756`,
and the module docstring at `sldea_plot_gui.py:35-37`). `cadence_guard`
is in `REMEMBERED` (`sldea_plot_gui.py:234-235`), and `save_options`
writes the **whole** remembered set every time —
`entry = {k: opts[k] for k in REMEMBERED if k in opts}`,
`sldea_plot_gui.py:311` — from `_closing`, i.e. on **every window close**
(`sldea_plot_gui.py:1115`) and on every export
(`sldea_plot_gui.py:1420`). So anyone who has opened the plot window
once already has a per-parent-folder `cadence_guard: false` on disk in
`~/.local/share/scpi_control/sldea_plot_gui.json`. Flip the engine
default and **that stored `false` wins** — `o.update(...)` at
`sldea_plot_gui.py:753` applies the remembered value over the default,
and `explicit_opts` (`sldea_plot_gui.py:339-354`) cannot rescue it: it
derives "explicit" by diffing against `make_opts()`'s defaults, so a CLI
invocation sitting on the new default is indistinguishable from one that
never mentioned the option. Result: the operator who has used the window
before sees the old marks, a colleague on a fresh machine sees hollow
ones, **and neither is told they disagree** — the worst failure mode for
a figure that goes into a report. Any flip therefore needs the memory
handled in the same change: bump the options-file `version`
(`sldea_plot_gui.py:325`) and drop or migrate stale `cadence_guard`
keys, or move the key out of `REMEMBERED` entirely.

*One implementation note for whoever executes a flip.* It is two edits,
not one. `_cli_opts`'s `on()` helper hardcodes its own fallback —
`return True if flag in flags else bool(base.get(key, False))`,
`sldea_plot.py:1521` — and `_cli_opts` always passes an explicit value
into `make_opts`, so changing `sldea_plot.py:1123` alone would flip the
GUI and library callers while leaving the CLI on the old behaviour. A
real flip turns `--cadence-guard` into `--no-cadence-guard`
(`_BOOL_FLAGS`, `sldea_plot.py:1444`) and moves the wiring at
`sldea_plot.py:1541` from `on(...)` to `off(...)`, matching how
`--no-bands` / `--no-breakdown` / `--no-marker-key` are already done.

*Options on the table.* **(a) Leave OFF, revisit when telemetry-era runs
exist** — costs nothing, keeps every published figure byte-identical,
and defers the call to a point where the guard actually discriminates
between runs instead of flagging all of them. **(b) Flip ON now** —
maximally honest about the corpus, but every mark this suite has ever
drawn restyles at once, on evidence that is uniform (13/13 coarse) and
therefore carries no comparative information yet; needs the memory
migration and the two-place CLI edit above. **(c) Flip ON and fix the
caption first** — same as (b) plus quoting the real spacings rather than
a bimodal median that names an interval no run used. **(d) Widen the
threshold** (say to 2 s so a 2 Hz sidecar is comfortably inside) — does
not change today's answer, since the smallest gap in the entire corpus
is 1.80 s and all 13 runs stay coarse either way; worth noting only so
nobody proposes it as an escape.

*Recommendation, for Anatol to accept or overrule.* **(a) now, then (c)
when telemetry-era captures land.** While 13 of 13 runs are coarse the
guard is a constant, and a constant annotation on every figure teaches a
reader nothing — its value appears the moment some runs are 0.5 s and
others 32 s and the figure has to distinguish them. Until then the
opt-in flag, the tooltip and this entry carry the honesty; nobody is
being misled by a default that has been documented as provisional since
the mechanism merged. Two things to do independently of the default,
both cheap and neither a behaviour change: **correct `#264`'s body**
from P3_6 to `P3_5_2.5mL_0729` row 46, and note the bimodal-median
caption problem on the same issue so a future flip does not print
"every 32.5 s" on a figure. (Measurements this session, read-only
against the campaign corpus; scripts kept in the session scratch.
Decision itself NOT taken — `#264` stays open and stays in
`PROJECT_HANDOFF.md`'s parked decisions.)

## Cross-run aggregate: the band means a different thing at each n, and the common grid is interpolated by default (2026-08-09)

**TL;DR:** `#268` wants a mean curve across several runs with a shaded
band. Decision, from Anatol: the band is the **standard error of the
mean** (σ/√n) when averaging a family of runs, and the **calibrated
±1–2 % budget** when averaging one run's pre/post pair. Pre/post drawn
as separate lines keeps no band, which is what already ships. Runs are
put on a **common grid by interpolation by default**, with exact-key
pooling behind a toggle. The aggregate stops at the first breakdown.
None of this is implemented yet — this entry is the policy the
implementation has to satisfy.

**Observation → decision.** Measured today on the five poolable P3-family
runs, read-only from the campaign corpus, using A/A₀ so the pre-2026-07-28
`active_area_mm2` scale bug divides out. (P3_7 drops out of every
aggregate — five runs pool, not six. Worth knowing before any *n* is
quoted in print.)

> **CORRECTIONS, 2026-08-10, found while implementing this.** Three
> figures above were measured with a plain mean over all rows, which is
> NOT what the plotter does; `levels()` has applied the "never average
> across edge conventions" rule since the 2026-08-05 audit
> (`sldea_plot.py:445`). Recomputed through the real loaders:
> **SD max is 16.29 % and SEM max 7.28 %, both at 5.50 kV** — not
> 15.63 % / 6.99 % at 7.50 kV. Every median, every count, and the peak
> mean A/A₀ reproduce exactly; only the two maxima move, because the
> machine-only rule lifts 5.50 kV from 13.90 % to 16.29 % and that
> becomes the new maximum. **No part of the decision changes.**
> Also: "every one of them above 4 kV" is off by one — 22 are above and
> one sits exactly *at* 4.00 kV, under either rule. And the reason given
> for P3_7 was wrong: it **does** have a row tagged `baseline`. What it
> lacks is any `active_area_mm2` value at all — 81 rows, zero areas — so
> A₀ is None. It drops out for that reason, and five runs still pool.

*Why the family band is SEM, not the budget.* Per-level spread across
runs is SD median 4.94 %, max 16.29 %; the corresponding SEM is median
2.21 %, max 7.28 %. SEM exceeds the ±2 % end of the budget at **23 of 40
levels, 22 of them above 4 kV and one exactly at it**. Below 4 kV the two are the same
size (SEM 0.87–2.21 %) and either would look alike; above it the
instrument stops being the limit and a budget band would overstate
confidence in the mean by up to ~3.5×, exactly where the physics gets
interesting. The line drawn is the mean, so the band belongs to the
mean.

*Why the pre/post pair takes the budget instead.* Two reasons, and the
second is the real one. First, n = 2 is one degree of freedom — a SD
from a pair carries ~76 % relative uncertainty on itself, so a
calibrated external term beats it. Second, and decisive: the pre/post
difference **is not a sampling error**. Across 200 complete pairs the
direction is consistent in 4 or 5 of 5 runs at nearly every level, and
it flips sign at breakdown — post-ramp reads *smaller* than pre-ramp
below (−0.36 % to −1.77 %) and *larger* above (+1.11 % to +3.01 %).
Treating that spread as random error would report relaxation as noise.
This also confirms the existing suppression at `sldea_plot.py:711`: with
pre/post drawn apart, the difference between the two lines is the
information and a band would compete with it.

*Why the aggregate stops at first breakdown.* Mean A/A₀ climbs to 2.041
at 5.25 kV and then collapses to ~1.18–1.27 for the rest of the
staircase. Past that point the average mixes intact and collapsed
devices, which is not a physical quantity. The SD signature confirms the
mechanism rather than merely suggesting it: spread spikes to ~15 %
through the transition, then falls again at 5.75 kV as the runs
re-agree on having collapsed.

> **The cap is decided policy, and on this campaign it never fires
> (2026-08-10).** `run['flags']` is empty for **all seven** P3 runs;
> the only current-confirmed breakdowns in the whole corpus are the
> three July-23 runs (4, 1 and 13 flags). So the A/A₀ collapse above
> 5.25 kV that motivates this paragraph is an **area-only signature
> with no current corroboration**, and the aggregate runs the entire
> staircase straight through it.
>
> The implementation does NOT invent an area-collapse trigger to make
> the cap bite. `CLAUDE.md` is explicit that area collapse alone is an
> advisory and only current-confirmed events count — the rule exists
> because an area-triggered rename false-branded 35 healthy frames
> once. The figure and console instead state that the cap did not fire
> and name any advisories present (P3_5 row 46, `collapse? area -36%`).
>
> **If the cap was meant to bite here, that needs a new decision about
> non-current-confirmed collapse.** It is not a bug and not an
> oversight; it is the decided rule meeting data the rule does not
> cover.

*Why the grid is interpolated by default.* Eight runs step 0.25 kV; one
steps 0.2 and shares only eight levels with them. Exact-key pooling
drops that run at 33 of 41 levels, so *n* alternates 4/5 level to level
and the SEM band steps discontinuously for a reason that is an artifact
of grid choice, not of the devices. Interpolation keeps *n* uniform.
Three guardrails make it honest, and an implementation without them
does not satisfy this decision: **never extrapolate** past a run's own
measured range (the 0–5 kV and 0–6 kV runs must leave the aggregate
above their maxima, not be extended into it); **never interpolate across
a breakdown event**, since the curve is not smooth there — which the
first-breakdown cap already mostly enforces; and **record per level how
many contributing values were measured versus interpolated**, and
surface it, because a level carried by one measured run and four
interpolated ones is not the same evidence as five measured ones.
Exact-key pooling stays available as a toggle for anyone who wants only
real readings.

*One thing this entry does NOT do.* The SEM figures above are an
empirical descriptor of these five runs — one electrode family, two
dates — not a budget term. `SLDEA_MEASUREMENT.md:196-201` already sets
the house rule for this ("do not put a per-run spread in the budget…
one operator, one disc, one method: that is a first data point, not a
distribution"); that warning is about calibration repeatability, so it
does not block SEM as a *band*, but the same logic applies and nobody
should promote these numbers into the budget later. Note also that the
budget for A/A₀ is **±1–2 %** (`SLDEA_MEASUREMENT.md:22`), a range, not
the flat ±2 % that shorthand elsewhere has used; a figure caption should
quote the range. The electrode-family grouping half of `#268` is
untouched here and stays blocked — the `Electrode family:` field it keys
on is carried by zero of the 13 corpus runs. (Decision Anatol,
measurements in the 2026-08-09 session; both scripts kept in that
session's scratch.)

## setup.txt stays a text document; structure, if ever needed, arrives as a sidecar (2026-08-08)

**TL;DR:** Anatol asked whether `setup.txt` should become JSON or CSV.
Decision: it stays plain text. It is a lab-notebook document first —
prose sections, units inline, readable at a bench in ten seconds — with
the machine-read lines already behind structured accessors
(`se.load_settings` / `se.save_settings`, `electrode_family`). If typed
or nested structure is ever genuinely needed, it lands as a machine
SIDECAR beside the txt (single writer, txt stays the canonical human
record) — never by converting the document.

**Observation → decision.** A real header (`P3_1_2.5mL_20260728`) reads:
staircase prose, "HV gain: 1 V(control) = 1 kV(Trek)", camera settings,
snapshot timing — a run description a human at the bench actually reads,
and one the manual tells them to hand-edit in a named failure case (a
wrong DEA diameter). CSV is the wrong shape outright: heterogeneous
keys, sections, one file per run. JSON would trade the notebook
readability and hand-editability for structure the code does not
currently need — and format is not where this chain has been bitten:
the calibration-letter vocabulary swap and the `pre/post` vs
`pre-ramp/post-ramp` tag drift were VALUE-vocabulary incidents that a
JSON container would not have prevented. Conversion cost would be every
reader and writer in the chain, 18 existing runs, both manuals, and
bench habit. So: new fields keep the `Key: value` convention
(`Compliant electrode:`, `Electrode family:`, the incoming
`Concentration (mL):` — `#276`), vocabularies stay canonicalized in
code (`electrode_family`, `se.cal_mode_read`), and any future
structured need gets a sidecar file. (Decision Anatol, analysis in the
2026-08-08 session log.)

## Calibration dialog: six operator cuts, and the commit warning moves to the button that commits (2026-08-07, second pass)

**TL;DR:** The operator drove all three calibration modes on real runs the
same evening and asked for six more cuts. All six are presentation plus one
relocation: the commit warning is off every mode's header and lives on the
primary button and in its confirmation; the "this run already has px" row is
off the top of the window and the re-anchor confirmation now *opens* by asking
whether to overwrite the calibration on record; the round header is down to
the round; the aim rule is an instruction instead of a metrology definition;
the verify mode's post-accept footer is gone; and controls that do not apply
to a mode are absent rather than greyed out. Every mode is now **3 on-screen
lines in the ordinary worst case**. The run record is byte-identical —
same SHA-256 across the change for all three modes.

Observation → decision:

- **The commit warning was on the round header of every measuring mode** as
  `📏 CALIBRATE — NOTHING is written until the next 💾 Save` /
  `📏 RE-ANCHOR — WRITTEN TO data.csv IMMEDIATELY`. Operator: *"the commit
  warning belongs in one place — on the primary button and in its
  confirmation."* → `scale_intent_banner` came off `head_text`. It is still
  stated in **three** places, and all three are places where it decides
  something: the window **title**, the **primary button** on exactly the press
  that commits (`✔ Finish & RE-ANCHOR NOW`), and the re-anchor
  **confirmation**. The function itself is unchanged and still pinned so
  neither branch can borrow the other's promise.
- **The "already calibrated" row stood above the picture on every saved run**
  (`⚠ 81 row(s) already carry px — accepting RE-SCALES every recorded mm² at
  the next 💾 Save…   ·   an anchor is on record — press P to REUSE it.`), and
  it stood there through every round of a blind measurement it could not
  affect. → deleted, and the **re-anchor confirmation now leads with the
  question**: *"This run ALREADY HAS A CALIBRATION on record (…). OVERWRITE it
  with the anchor you just measured?"* The operator's reasoning is the one
  adopted: once you have said *overwrite the existing calibration*, that every
  area is re-derived follows from what overwriting a scale means. The prose
  went; the **evidence stayed** — before → after resting area, the multiplier,
  the row counts on both sides of the `[critical]` blank-vs-re-derive rule.
  The lead **branches on the truth**: a pre-gate run with no anchor block is
  asked to *write* one, not to overwrite one that does not exist. `P` keeps its
  own button, which carries its own key.
- **The round header was still a run-on.** → `· view rotated 299.3°` and
  `· disc 16 mm` are off it; what is left is `Method B · Round 1 of 3` (plus
  the two-point mode's `· 0 of 2 points`, which is progress and is what the
  line is for). The angle is a fact the operator can *see* — the frame is
  visibly rotated — and it stays in `rot=` on the log line, which is what the
  A/B comparison reads. `disc 16 mm` was named for the circle mode and applied
  to both, because the two measuring screens have to read the same; its one
  **warning** (`diam_mm` is the settings default, never measured at capture) is
  conditionally true, so it moved to the gate block, which is the label that
  exists for conditionally-true warnings.
- **The aim rule was a definition, not an instruction.** It read *"aim at the
  ink edge's HALF-HEIGHT (mid-gray), never its outer toe"* — the metrology
  convention, correctly named, and not something a hand can do. → the screen
  now says where to put the mark: **`straddle the edge: half the stroke on the
  disc, half on the paper`** (circle) and **`half the ring on the disc, half on
  the paper`** (two-point, where the marker ring is centred on the click and
  therefore straddles it by construction). The half-height convention it
  achieves is unchanged and stays in `SLDEA_MEASUREMENT.md` §1.3 with its
  +5.2–5.7 % area / +2.6 % diameter band.
- **The verify mode's post-accept footer arrived after the decision.** The
  status line ended with 160 characters — *"σ/SE undefined (one fit, no
  rounds); NOT cross-checked, and no independent check of an automatic anchor
  exists — overrides every automatic reference at Save"* — on the one surface a
  person reads next while doing something else. → dropped. Every honesty clause
  is still in the record and it was **verified, not assumed**: `se.verify_note`
  in `setup.txt`'s `guard:` field, `sigma=undefined se=undefined
  range=undefined verdict=NOT-GATED` on the log line, and `sldea_diag` in two
  verdicts *and* its text report. **One clause is flagged rather than quietly
  dropped:** "overrides every automatic reference at Save" is a statement about
  how the app ranks references (`se._is_manual_cal` matches the method *set*),
  not a measurement of this run, and what the record carries is the fact it
  follows from — `method: auto-verified`. The hand-measurement and reuse status
  lines still say it in words.
- **A disabled control still costs a line of visual scanning and invites a
  click; an absent one does not.** → `◀ Back`, `⟲ Restart all rounds`, the
  round-count selector and the stroke selector are **de-rendered** where they
  do not apply, not greyed: none of the four in the verify mode, no stroke
  selector in the two-point mode (its markers are specified by
  `marker_shapes` and have no width to choose). They are boxed so a mode round
  trip cannot bring the row back in a different order, and their `state` stays
  `normal` so nothing is ever *shown* greyed. `back_round`/`restart_all` still
  sit the verify mode out on their own — a Backspace keybinding is not a button
  and cannot be unpacked.

**Measured, at a simulated 1080p, ordinary worst case** (a prior anchor that
differs plus already-measured px rows):

| mode | window | canvas | zoom | on screen | chars | controls rendered |
|---|---|---|---|---|---|---|
| **A** verify | 1020 × 892 | 1000 × 760 | 1.18× | **3 lines** | **293** | none |
| **B** circle | 1020 × 833 | 1000 × 680 | 0.52× | **3 lines** | **247** | Back/Restart, rounds, stroke |
| **C** twopoint | 1020 × 833 | 1000 × 680 | 0.31× | **3 lines** | **271** | Back/Restart, rounds |

The measuring modes lost a further ~29 px of window height (862 → 833) with
the gate row. The two character caps **converged** — 400/560 → 300/300 — which
is itself the result: the three screens finally cost the same.
`CAL_SCREEN_MAX_LINES` stays 4 as the *pathological* ceiling (it is what
`verify_evidence` shares) and `CAL_SCREEN_MAX_LINES_ORDINARY` = 3 is the new
number the budget test drives. The per-line cap came down 200 → 180.

**A test-helper hole this pass had to fix, because the de-rendering created
it:** `_cal_visible_lines` decided "on screen" from the label's own
`winfo_manager()`, and a Label inside an *unpacked Frame* still reports
`pack` for itself — so once the chooser's controls moved into boxes, the
budget test would have counted text nobody can see. It walks the parent chain
now (`_cal_rendered`). `winfo_ismapped()` is not usable instead: most of these
cases never put the window on screen.

**Rendered:** `PrintWindow` on each Toplevel's own HWND at a simulated 1080p.
Two capture notes for whoever does this next. (1) `GetDIBits` **requires** the
bitmap not to be selected into a DC — skipping that returns a uniformly black
image and no error, which is how the first three grabs came back blank.
(2) A screen-rect `ImageGrab` on this box came back showing an unrelated
full-screen application instead of the dialog, which is the same trap the
2026-08-07 morning note recorded, only worse. `PrintWindow` renders the text
and the canvas *vectors* but not the theme background or the canvas
PhotoImage, so what the grabs prove is layout, line placement and which
controls exist — not colour and not the frame bitmap.

## Calibration dialog: the measuring modes lose their wall of text, and the disagreement gate becomes a glance (2026-08-07)

**TL;DR:** The operator drove the two hand-measurement modes on real data and
said what they had already said about the verify mode: too much text. The
verify mode was showing 2 lines and the circle and two-point modes were
showing 9 each, so the same trim was applied to them — they now show two short
lines plus the live readout, and the gate block appears only when it has a
warning to give. The "Rounds disagree" prompt went from 7 lines to 3: the
round σ, what it implies as area error against the budget, and the choice.
Nothing about what is measured, gated or recorded changed — `setup.txt`, the
calibration log and the status line come out byte-identical.

Observation → decision:

- **The measuring modes were never decluttered, only the verify mode was.**
  Measured through the real dialog at a simulated 1080p: verify 2 lines / 124
  chars, circle **9 lines / 1112 chars**, two-point **9 lines / 1349 chars**.
  → the line budget is no longer the verify block's private rule. It is the
  SCREEN's rule (`CAL_SCREEN_MAX_LINES` = 4 in every mode), and what survives
  in a measuring mode is only what a person needs *while placing points or
  sizing a circle*: **which round they are on** (the round header, which now
  also carries the nominal disc size and the folded action's tag) and **the
  immediate instruction** (one line: the gesture plus the aim rule), above the
  live readout. Result: **3 lines / 321 and 369 chars**, 4 in the worst
  ordinary case. Window height 907 → 862 (circle) and 955 → 862 (two-point).
- **What came off was reference material, and it is named rather than
  forgotten:** what the method is for, why the rounds are blind, why the view
  rotates, and the key-binding catalogue. The two keys that change a
  *measurement* are still named where they are needed — Z by the live line's
  own sub-1:1 warning, Backspace on the ◀ Back button — and the full
  catalogue is in `_calibrate_scale`'s docstring. The round header's third
  copy of "use the ✔ Finish button" went too; the button says it.
- **The gate block is warnings-only now**, so on an ordinary run it is not
  packed at all and the picture keeps the height. Its two standing lines
  moved rather than died: the folded action's tag (`scale_intent_banner`,
  shortened from a 127-character paragraph to a one-line tag) and the nominal
  disc size are both on the round header, so the CALIBRATE/RE-ANCHOR
  asymmetry is still stated three times over — header, window title, primary
  button — plus in the re-anchor confirmation. Its conditional warnings were
  compressed to one line each, and the prior-anchor and px-rows warnings now
  share one line exactly as the verify mode's consequence line does.
- **The recorded anchor's DIAMETER came off that line, and that is a small
  win rather than a loss.** It is in `setup.txt`, which is where P reads it
  from; standing on screen through every round of a *blind* measurement it
  was a printed target to steer onto. What the operator needs there is that
  an anchor exists and that P reuses it.
- **"Rounds disagree" was a wall at the worst moment.** 7 non-blank lines /
  862 chars, met on real data. → three lines: `σ = x % of diameter → ±y % in
  area (budget ±0.8 %)`, the round count that would clear the gate (kept
  because it is a number and it decides *which* of the three answers is
  right), and `Yes = refit all n rounds · No = accept as measured · Cancel`.
  Rendered: 426×400 → 418×192. The derivation went to §2.1a, where a reader
  who wants it will be. **Two properties are unchanged and load-bearing:** it
  still quotes PERCENTAGES ONLY, because a refit is one of its answers and a
  disclosed diameter would defeat the blind rounds; and it still has
  `default='cancel'`, because `<Return>` reaching an accept on this exact
  prompt is a demonstrated failure, not a hypothetical.
- **Nothing numeric left the record — diffed, not assumed.** A full accepted
  round-set was driven through the real dialog in all three modes on both
  sides of the change, dumping the calibration log in full, the `setup.txt`
  anchor block written through the real Save builder, the `load_scale_anchor`
  round trip and the status line: **10217 bytes, sha256
  `28090802889def40…`, identical**. The mean's SE in diameter and the raw
  range that came off the disagreement prompt are `se=` and `range=` in
  `scale_calibration_log.txt` and `se_pct`/`spread_pct` in `setup.txt`; d₂ is
  fixed by the `n=` both of them carry.
- **Rendered and looked at**, one `ImageGrab` per dialog. Two notes for
  whoever renders this next: a grab straight after a mode switch returns the
  wrong mode's pixels (so open one dialog per mode with `mode=`), and on a box
  running translucent always-on-top overlays a screen-rect grab comes back
  with those composited over the dialog however hard it is lifted — use
  `PrintWindow` on the Toplevel's own HWND instead.

## Scale UI: one button, self-describing method names, a leaner verify screen (2026-08-06, late)

**TL;DR:** The two 📏 buttons became one, because they opened the same
dialog; which of the two things happens now follows the run's state and is
spelled out on screen. The method letters were swapped so A is the verify
mode, and — because the old letters are already written into live run
records — what gets recorded is now the method's NAME. In the two-point
mode the second click banks the round and moves on, with ◀ Back to undo it.
Five operator-requested changes; nothing about what is measured changed.

Observation → decision:

- **Two 📏 buttons for one dialog confused the operator.** 📏 Calibrate…
  and 📏 Re-anchor scale… open the same window with the same gates; what
  differs is whether the accepted number is held for the next Save or
  written into `data.csv` immediately. → **ONE** 📏 entry point
  (`_scale_action`), whose behaviour follows the run
  (`_scale_intent`): an open review pass, a detect worker in flight, or a
  run with nothing measured yet → CALIBRATE, applied at Save; a saved run
  with px measurements and no pass open → RE-ANCHOR, committed. The old
  re-anchor's refusal on an open review pass **survives as that routing
  rule and as an independent check inside `_reanchor_scale`** — re-anchoring
  over a partial pass is the `[critical]` mixed-scale bug's own shape, and
  folding two buttons must not be able to turn a refusal into a silent
  commit.
- **One of the two writes immediately and the other does not, so the
  dialog says which.** Computed at click time, never cached on the
  toolbar button (a stale label would be lying about exactly the thing that
  differs), and stated in the window title, on the primary button, and in
  the confirmation. The button label names both outcomes and never changes.
- **The re-anchor's confirmation became THREE-WAY.** As a dedicated button,
  declining it correctly threw the measurement away. As the only 📏 route on
  a saved run that would dead-end an operator who wants an anchor in order
  to re-Detect a frame, so: YES commits, **NO keeps the anchor for the next
  Save without writing anything**, CANCEL discards it. `default='cancel'`,
  the option that changes nothing.
- **The method letters were renumbered — and the old ones are on disk.**
  The operator asked for A = verify (where the gate opens), B = circle,
  C = two-point; before the swap A was circle, B two-point, C verify. Live
  `P3_2_2.5mL_20260728` holds `cal_mode: C` and `prev_cal_mode: C`, both
  meaning verify, and eight `mode=C` lines in its
  `scale_calibration_log.txt`. Renumbering silently reinterprets every one
  of them. → **The record holds a self-describing NAME**
  (`verify` / `circle` / `twopoint`), immune to any future relabelling; the
  letters are UI labels only (`se.CAL_MODE_LABELS`); and the read rule for
  a stored letter is its **pre-swap** meaning (`se.cal_mode_read`:
  A = circle, B = twopoint, C = verify), applied in `load_scale_anchor`, in
  the log formatter, in `sldea_diag` and in the re-anchor's provenance
  builder. A log file written before the change gets one note marking where
  its vocabulary changes rather than silently mixing both. Covered by
  `test_a_stored_mode_LETTER_keeps_its_pre_swap_meaning`, which uses P3_2's
  actual `cal_mode: C`.
- **The verify screen's standing disclaimer came off.** *"View is
  contrast-stretched so the edge is visible… your eye is the check."* was
  true on every run, which is why nobody read it. → Off the screen, and
  **unchanged in the record**: the whole statement — the display-only
  stretch, the absent cross-check and the algebra that makes an independent
  one impossible — is still in `setup.txt`'s `guard:` field
  (`se.verify_note`) and still repeated by `sldea_diag` in both its
  verdicts and its text report. What survives on screen is the case that is
  *not* a standing disclaimer: a frame whose disc/paper step could not be
  measured has no stretch, and the operator judging a nearly flat grey field
  has to be told. The screen is normally **two lines** now; the four-line
  budget stays because the pathological case can still reach it.
- **The ✎ Measure by hand instead button was a second control for one
  job.** The radio row already switches methods. → Dropped. The radios are
  the only route now, so they read as one: the caption is bold and each
  manual entry says *measure BY HAND* rather than just naming its gesture.
- **In the two-point mode the Continue press was ceremony.** Nothing
  happens between placing the second point and pressing it. → The second
  click **banks the round and advances**. Two deliberate limits: the
  **last** round still needs ✔ Finish, because what follows it is the
  acceptance gate, the anchor guard and an anchor — auto-advancing into that
  would let a stray click accept a scale and then meet warnings it never
  read, the hazard `<Return>` is refused for; and auto-advance removes the
  only moment a bad second click could be noticed, so **◀ Back / Backspace**
  steps one round back and re-randomises it. The label names the round it
  lands on. A redone round comes back with a **fresh** rotation: restoring
  the old view with the old clicks would be a correlated second look at one
  fit, which is what the blind independent rounds exist to prevent. Well
  defined at any point, because the mean is not computed until the last
  round is in, and a discarded round is never logged (only completed
  round-sets reach `scale_calibration_log.txt`).

Unchanged, deliberately: the four-line on-screen budget in the verify mode,
blind rounds in the measuring modes, `<Return>` unable to reach an accept,
declining `default=` on every warning gate, the n-aware statistics and the
SE gate, `auto-verified` vs `manual-calibration` provenance, and every
re-anchor guarantee (reuse of `apply_results`, the px column untouched,
notes untouched, A/A₀ bit-identical from px, idempotence).

## Re-anchor: a run's scale can be corrected without re-reviewing it (2026-08-06)

**TL;DR:** A new 📏 Re-anchor scale… button fixes a run's px→mm factor and
re-derives every recorded area from the pixel measurements already in
data.csv. No detection runs and nothing is re-reviewed, because nothing
needs to be — only the scale was ever wrong. It takes one calibration
instead of minutes of detection over 81 frames, and the run's record says
plainly that the scale was corrected rather than the run re-reviewed.

Observation → decision:

- **Three runs are wrong in absolute mm² for one reason only: a human
  mis-calibrated the scale.** The corpus-wide sweep
  (`_analysis/auto_calibration_sweep_20260806.md`) explains every one of the
  eleven recorded resting areas, to two decimal places, by its anchor's
  deviation from the automatic disc fit — and the eight runs that never had
  a manual anchor are exactly the eight that land on π·8² perfectly.
  `P3_2_2.5mL_20260728` is −4.42 % in area, `SLDEA_20260723_152205` −3.38 %,
  `SLDEA_20260723_233451` +2.44 %. Their PIXEL measurements are correct.
- **Correcting one cost a full detect-and-save cycle, and that cost lost a
  correction.** An operator accepted the corrected fit on live P3_2 on
  2026-08-06 and closed before Save rather than wait for detection over 81
  frames. Eight further runs carry no anchor at all and are one re-save away
  from acquiring a fresh error, so the friction would have recurred. →
  📏 Re-anchor scale… opens the EXISTING calibration dialog (mode C / A / B,
  unchanged), then re-derives and commits.
- **The re-derivation is not new code, and that is the point.** The commit is
  `apply_results(rows, {}, new_scale, {}, None)`: with an empty results dict
  every row takes the unreviewed branch, which is the rule the [critical]
  partial-re-save entry (2026-08-05) already put in force — keep the px,
  RE-DERIVE mm²/diam at this scale, and blank a bug-era mm² that has NO px
  rather than keep it on an unknowable anchor. That branch reads each row's
  own `notes` back unchanged, touches no other column, and — because
  `plan_breakdown_marks`/`apply_rename_plan` are never reached — can neither
  re-apply nor revert a `*_BREAKDOWN` rename. `se.mm_per_px` derives the
  scale exactly as Save does. Save and the re-anchor now write their
  setup.txt anchor through ONE builder (`_anchor_record`) so a field added
  for one path cannot go missing from the other.
- **Verified on scratch copies of all three runs, against the real frames.**
  `baseline_disc` reproduced 577.08 / 370.65 / 362.18 px, and re-anchoring
  each run to its own fit moved its resting area to **201.06 mm² = π·8²** —
  192.181 → 201.062 (×1.046211), 194.259 → 201.062 (×1.035021), 205.977 →
  201.063 (×0.976141). That landing is an arithmetic identity: declaring the
  fitted disc to be 16 mm forces it, which is why a resting area that does
  NOT land there means the anchor is not the fit, and why the confirmation
  warns when it misses by more than 1 %.
- **A/A₀ is unaffected, and the precise claim matters.** Ratios recomputed
  from `active_area_px` are BIT-IDENTICAL — the re-anchor never writes that
  column, and `breakdown_flags` and `sldea_plot` both read px. Ratios
  recomputed from the stored `active_area_mm2` agree only to ~1e-5 relative
  (measured worst 1.2e-5 over the three runs), because mm² is quantised to
  3 decimals and rounding does not commute with multiplication. "Bit
  identical" is true of the px ratios and not of the rounded mm² ones; the
  test pins each claim at its own strength.
- **One button rewrites every area in the run, so the confirmation carries
  numbers.** Rows to re-derive, rows that would BLANK (before the commit,
  not after — it is a deletion), both anchor diameters, the multiplier, and
  the before → after resting area with its deviation from π·8² on both
  sides. It also detects and reports a column that ALREADY holds more than
  one scale (the [critical] state itself), a setup.txt anchor that disagrees
  with the scale the column was really derived at, and the absence of any
  recorded anchor. The old scale is recovered from the run's own mm²/px
  (`implied_scale`) rather than trusted from setup.txt, which is what lets
  the eight pre-gate runs be re-anchored at all.
- **Refuses rather than guessing.** No row carrying `active_area_px` (nothing
  to re-derive — refused BEFORE the dialog opens, so no disc is measured for
  nothing); a detect worker in flight; and an UNSAVED review in memory —
  that last one is the mixed-scale bug's own shape, two writers on either
  side of one column. `apply_results` mutates in place and `write_back` can
  fail after it (data.csv open in Excel), so the rows are snapshotted and
  restored: a failed re-anchor leaves the run byte-identical in memory AND
  on disk, where otherwise the next attempt would report a ×1.000
  multiplier against numbers nobody agreed to.
- **The run must not end up looking re-reviewed.** The anchor block gains
  `reanchor: scale-only`, the previous anchor's diameter and method
  (`prev_diam_px`/`prev_method`/`prev_cal_mode`), the diameter the data
  itself implied (`prev_implied_px` — the only one that exists on a pre-gate
  run), and the row counts. A normal Save writes NONE of them, which is how
  the two are told apart. `sldea_diag` surfaces it as its own verdict,
  outside the `baseline_disc` branches so it is not lost on the runs where
  the fit refuses, and warns not to read the anchor's timestamp as a review
  date. A line goes into `scale_calibration_log.txt` through the same
  formatter the three modes use (`outcome=reanchor-committed`); the mode
  A/B/C round-set lines are byte-identical, since the group renders only
  when `reanchor` is present.
- **One artifact goes stale and is named rather than deleted.**
  `area_vs_voltage.png` is drawn from a review pass's accepted results and a
  re-anchor has none, so it cannot be regenerated and keeps showing the old
  absolute mm² until the next Save. The confirmation says so. The outlines
  in `overlays/` are px contours and carry no scale, so they stay correct.

## Scale gate v2: fit a circle, three rounds averaged, plus an anchor sanity guard (2026-08-06)

**TL;DR:** The px→mm calibration is no longer two clicks on opposite
edges. The operator now drags and resizes a thick circle onto the resting
disc, three times, and the mean of the three fitted diameters is the
run's anchor. The spread between the three is written down — it is the
first operator-repeatability number this project has ever had. And a new
guard warns, before Save, when the accepted anchor disagrees with the
automatic disc fit or with the 16 mm mask's π·8² resting area by more
than ~1 %, because a run shipped 4.4 % low last week and nothing said a
word.

Observation → decision:

- **The two-click calibration failed in the field, exactly as `#215`
  predicted.** Run `P3_2_2.5mL_20260728`, reviewed 2026-08-06: the
  operator's two clicks landed at **590.26 px** where the automatic
  resting-disc fit sits at **577.1 px** (circ 0.999, conf 0.871). That is
  **+2.28 % in diameter → −4.42 % in every absolute mm²** in the run: its
  resting area recorded 192.18 mm² / 15.643 mm where the 16 mm laser-cut
  mask requires π·8² = 201.06 mm² / 16.000 mm. Every other run in the
  corpus lands on that anchor. **Nothing warned**, because 2.28 % sits
  comfortably inside the dialog's own 3 % cross-check tolerance. Anatol's
  call was to keep it as a recorded offset rather than recalibrate, so
  the run carries a "quote ratios, not absolute mm²" caveat.
  → **Judging "exactly opposite" is the weak link, so it is gone.** The
  calibration is a circle fitted against the *whole* visible boundary:
  drag the interior to move, drag any of 8 handles to resize about the
  centre, wheel for fine resize, arrows to nudge, Shift+arrows to resize
  1 px, Ctrl+wheel to zoom, right-drag to pan, F to fit, **Z for 1:1**.
  Geometry is always full-res image px at any zoom, which also closes the
  audit's 0.41×-preview finding.

- **One fit is a number; three fits are a measurement.** Each round
  respawns at a **randomized position and size inside the central ROI**
  (the same ROI `baseline_disc` searches), because three nudges of one
  circle are three correlated fits and their spread would flatter the
  operator. → `diam_px` = plain mean of every round performed, no outlier
  rejection (dropping the odd one out would edit the very number the
  spread reports). If (max−min)/mean exceeds **`CAL_SPREAD_PCT` = 1 %**,
  the dialog offers a **refit** of all rounds before accepting (see the
  review sub-entry below: an extra round cannot clear a range gate, so
  the original "add another round, up to 6" offer was withdrawn).

- **The spread is persisted, and it is the number `SLDEA_MEASUREMENT`
  §2.5 has been asking for.** The batch control round's operator-repeat
  leg has never had data — `sldea_trace.py` finds 140 labels across 8
  runs and **zero repeat pairs**, and tracing them by hand was abandoned
  as too tedious on 2026-08-06. Three averaged fits generate that number
  automatically, forever, as a side effect of calibrating. → `setup.txt`'s
  scale-anchor block gains `n_rounds`, `rounds_px`, `spread_px`,
  `spread_pct` and `guard`; `sldea_diag` reports them as an explicit
  repeatability verdict.

- **[new, additional to `#215`] The app knew two independent references
  and checked the operator against neither.** → **Anchor guard**
  (`se.anchor_guard`): at calibration time, before Save, the accepted
  mean is compared against (1) the automatic `baseline_disc` fit and (2)
  the 16 mm mask anchor of §2.4 via the resting area
  `auto_area_px · (diam_mm/mean)²` vs π·(diam_mm/2)². Over
  **`ANCHOR_GUARD_DIAM_PCT` = 1 %** or **`ANCHOR_GUARD_AREA_PCT` = 1 %**
  the operator must **override deliberately** — and the override is
  recorded in the run (`guard: OVERRIDDEN by operator: auto +2.28% diam,
  mask -4.41% area`), so a deviation becomes a decision instead of
  silence. P3_2 trips both, and its numbers are the regression test.
  **Honest about the algebra:** `baseline_disc` returns a *circle* fit,
  so its `area_px` is πr² and the area test is the diameter test squared
  — one measurement in two units, not two independent votes. The area
  gate is therefore the binding one (1 % area ≈ 0.5 % diameter) and is
  quoted in the units the downstream numbers are quoted in. The guard
  measures **accuracy**; the three-round spread measures **precision**. A
  consistently mis-placed circle scores a tight spread and is caught only
  by the guard.

- **The detect-time modal stays at 3 %, on purpose.** Firing the 1 %
  guard as a modal after every detection would nag every honestly
  calibrated run — `baseline_disc` agrees with the by-eye measurement
  only to ~1 % itself (§2.1) — and an operator trained to click through
  warnings will click through the one that matters. The status line
  carries the 1 % tier as a ⚠ with both numbers; the modal fires past
  `ANCHOR_MODAL_DIAM_PCT` = 3 %, **or** whenever the guard trips on a
  **reused** anchor, which is the one path that never met the
  calibration-time guard.

- **The partial-re-save consequence is now stated where the damage is
  done.** The [critical] 2026-08-05 entry below: unreviewed rows keep
  their px and their mm²/diam are RE-DERIVED at the current save's
  scale, so re-reviewing one frame under a new anchor rewrites the whole
  run's absolute column — which happened to a user. → The calibration
  dialog counts the rows that already carry px and says so up front, and
  the Save dialog now states the actual number: *"this anchor differs
  from the recorded one (577.1 → 590.3 px): EVERY re-derived mm² moves
  −4.42 %, including rows you did not re-review."* `se.rescale_pct` is
  that arithmetic, tested against P3_2.

- **Backwards compatibility is not optional and is tested.** 15 runs
  carry the 2026-08-05 two-click anchor with none of the new fields, and
  `P3_6_2.5mL_20260729` / `DOT_P3_1_20260729` predate the gate with no
  anchor block at all. Every new field is optional on read; a missing
  spread is reported as **missing**, never as a zero that would read as
  perfect repeatability. A hand-garbled `rounds_px` costs that field, not
  the anchor.

**How tight is the 1 % spread gate, really?** Simulated against a
converged operator whose residual *radius* error is Gaussian, on the
580 px disc these runs actually have (2000 trials per row):

| per-fit radius σ | as % of diameter | median 3-round spread | how often the 1 % gate trips |
|---|---|---|---|
| 0.5 px | 0.09 % | 0.27 % | 0 % of runs |
| 1.0 px | 0.17 % | 0.55 % | 10 % |
| 1.5 px | 0.26 % | 0.82 % | 35 % |
| 2.0 px | 0.34 % | 1.09 % | 56 % |

So 1 % assumes the operator repeats the radius to about **1 px** on a
580 px disc. That is plausible at ≥1:1 zoom against a whole boundary but
it is **not measured yet** — the first few real calibrations decide it.
`CAL_SPREAD_PCT` is a named constant precisely so loosening it is one
edit, not a redesign. If it proves noisy, raise it and say so here.

**Verification, and its limits.** `tests/test_sldea_calibration.py` (25
tests) pins the geometry (spawn stays in the ROI and never repeats,
handles, hit-test — including that a press which grabs nothing does
*not* teleport the circle, clamping, key/wheel deltas), the averaging and
the spread gate, the guard against P3_2's real numbers, `rescale_pct`,
and the backwards-compatible read path for all three eras of anchor. One
new case in `tests/test_sldea_edge_gui.py` drives the **real dialog** on
a synthetic run through three rounds and both gates, and asserts the
override lands in the record. **That case needs a display and skips
headlessly**, and `tests/test_app_launch.py` self-skips on Windows — so a
green suite is *not* evidence that the window looks right. The stroke
weight, the handle size and the drag feel have not been judged by a human
eye on real bench frames. **First bench use should check exactly that.**

### Adversarial review of the above, applied the same day (2026-08-06)

**TL;DR:** Three reviewers took the calibration apart before it shipped
and found four ways it could hand you a calibration that *looks*
validated and is not. All four are fixed. The short version: Enter used to
answer every warning with "yes"; the three rounds could see each other's
answers, so the repeatability number was fabricable; the guard was dead on
runs whose baseline frame will not load; and the repeatability verdict was
missing from the diagnostic on exactly those runs.

- **`<Return>` answered every warning with its dangerous option.** The
  Toplevel bound Enter to Continue/Finish while the gates used
  `askyesno`, which defaults to **YES** and was passed no `default=`.
  Driven with a stub returning each prompt's default: six Enter presses
  produced four "Rounds disagree" prompts and then the "Anchor sanity
  check", and the out-of-tolerance anchor was **accepted** — the guard
  that exists to catch a P3_2-style error could be dismissed without
  being read. → Every yes/no gate now passes an **explicit `default=`**,
  and it is the *declining* button on every accept-anyway prompt; `ask()`
  **unbinds `<Return>`** for the duration of each modal; and the LAST
  round requires the button, so Enter can no longer reach `finish()` at
  all. Pinned by `test_calibration_warnings_default_to_declining_them`
  (the reviewer's own harness — every question answered with its default,
  and the anchor must not be accepted) and
  `test_return_key_cannot_finish_a_calibration`.

- **The three rounds were not independent, which corrupted an
  error-budget term.** The header rendered `accepted so far: N px` beside
  a live `circle: N px across` readout, so an operator could wheel round 2
  until the numbers matched. Randomizing the spawn is worthless against a
  printed target: the spread is then biased toward zero *by
  construction*, the spread gate can never fire, and the figure §2.1a
  converts into an error term (R/2.93, R/1.47) becomes fabricated
  precision entering the budget. → **Nothing about a previous round is
  shown while rounds are being fitted** — progress is `Round n of 3` plus
  a plain statement that the earlier rounds are hidden and why. All three
  values, the mean and the spread appear the moment the last fit is in
  (and in the status line afterwards). The live readout of the *current*
  circle stays: that is the fit being made, not a target to match. The
  mid-round "add a round" prompt was also stripped of the min/max, so no
  fitting ever proceeds against a disclosed number. Pinned by
  `test_mid_round_display_never_reveals_a_previous_fit`.

- **The guard was structurally dead on the fallback-frame path.**
  `_anchor_frame()` falls back to a later, activated frame when the
  baseline PNG is unreadable (the disk-full failure mode), but
  `_auto_disc()` goes through `_base_gray()`, which needs the baseline row
  itself. So on that path `anchor_guard` returned `available=False` with
  an **empty** warn list and `finish()` accepted in silence — one line
  after the dialog announced *"cross-checking the mean against the
  automatic disc fit…"*, which reads as a check that passed. → An absent
  cross-check is now its own **modal, defaulting to No** ("Anchor NOT
  cross-checked"), the status line says `⚠ NOT cross-checked`, the run's
  record says `NOT CROSS-CHECKED: no automatic disc fit was available`,
  and `sldea_diag` reports it at **MED** ("Scale anchor has never been
  cross-checked") instead of an OK line reading "cross-check
  unavailable". Note what this path means: with no automatic fit, the
  mask-area test cannot run either, so *neither* reference exists.

- **The repeatability verdict was blind where it matters most.** Both new
  verdicts sat inside `if ref and anchor and anchor.get('mm_per_px')` in
  `sldea_diag.verdicts`, so when `baseline_disc` refused, control fell to
  the pre-existing `elif` and **no repeatability verdict was emitted at
  any severity** — on exactly the runs with no automatic reference, where
  the operator's own repeatability is the only evidence there is. → The
  spread verdict is **hoisted out**: it needs no automatic fit, being a
  property of the three fits alone, and now fires whenever an anchor
  exists.

- **[minor, applied] The spread gate's remedy could not clear it.**
  `spread_pct = 100·(max−min)/mean` has a floor of `100·(max−min)/max`, so
  once tripped, adding rounds essentially never brings it back under the
  threshold — yet the dialog offered *"Add another round?"* and then always
  landed on *"Accept the mean anyway?"*. → The offer is withdrawn. One
  yes/no/**cancel** question: **refit all rounds** (the only remedy that
  can clear a range gate), **accept the mean as measured**, or **leave the
  gate closed** — which is the default. `CAL_MAX_ROUNDS` is gone with it.
  The gate **statistic** stays the range on purpose: §2.1a consumes a
  range, and a statistic that shrinks with *n* (SD, SEM) would need a
  threshold of its own, which would be a second invented number on a
  feature whose first one is still unvalidated. Revisit when real spreads
  exist. Pinned by `test_adding_a_round_can_never_clear_the_spread_gate`
  — the old test built a *fresh* tight 4-value list, which is how the
  flaw stayed invisible.

- **[minor, applied] The pre-gate runs got no number.**
  `P3_6_2.5mL_20260729` and `DOT_P3_1_20260729` carry px rows and **no
  anchor block**, so the re-scale percentage was `None` in the dialog and
  at Save — no number on exactly the runs whose whole mm² column is about
  to hang on a hand-fitted anchor for the first time. → The percentage is
  quoted against the **automatic disc fit** instead, which is the scale a
  pre-gate Save derived those mm² at, in the calibration dialog and at
  Save; with no automatic fit either, both say plainly that there is no
  percentage and the whole column is derived fresh.

**What is still NOT verified after this round** (unchanged unless noted):
the drag/press/release gesture, the view-px hit test at non-unit zoom,
wheel resize, Ctrl+wheel zoom, right-drag pan and the F/Z bindings have
never been exercised as **events** — only the math they call, so a swapped
argument or a wrong `event.state` mask would pass every test written
(`<Return>` and the arrow-key path are now the exception). No operator has
fitted a circle to a real disc, so **there is still no measured
three-round spread anywhere**: the 1 % gate, the 0.5/5.0 px wheel steps
and the 0.30–0.40 spawn band are chosen, not validated. The two guard
references are not independent (πr² makes the area test the diameter test
squared, binding at ~0.5 % diameter). Nothing has been run against a real
run directory — every backwards-compatibility claim rests on synthetic
`setup.txt` files. **The dialog has now been rendered and looked at**
(2026-08-06, synthetic 320×240 frame, this workstation): the header, the
live readout, the buttons, the bright-green stroke, the 8 handles and the
centre cross all draw as intended at 3.12× fit zoom, and with *every*
warning showing the window measures 1020×1006 px — which fits a 1440p
screen comfortably and a 1080p bench screen with ~35 px to spare. That is
a rendering check, not a usability one.

**Consequence for the error budget, restated because it is the point:**
the per-run operator-repeatability figure must **not** be fed into
`SLDEA_MEASUREMENT.md` until a real spread has been measured on a real
disc. Until then it is a number the tool produces, not a number the tool
has measured.

### Measured: the circle misses the budget. A second method to A/B against it (2026-08-06, evening)

**TL;DR:** An operator finally drove the circle dialog on a real disc, six
times, and it is not precise enough — per fit it scatters about 1.05 % of
the diameter, which puts the 3-round average 1.5× outside the error
budget. So there is now a **second calibration method** you pick from a
chooser in the same dialog: click two opposite edge points, five times,
with the picture **rotated a random amount between rounds**. Both methods
are in the same build so the same disc can be measured with each and the
numbers compared. The acceptance gate stopped judging the raw spread and
now judges the average's standard error, which is the thing the error
budget is actually written in — and every round-set, accepted **or
declined**, is now written to a log file in the run folder, because last
time the numbers only survived by being typed into a chat.

Observation → decision:

- **The circle method misses the error budget, measured.** Anatol drove
  mode A six times on a scratch copy of `P3_2_2.5mL_20260728` (its real
  anchor is +2.28 % off, so it is the sharpest available test). Recorded
  3-round spreads: **1.94, 2.09, 1.62, 1.81, 1.44 %**, plus a sixth that
  passed the 1 % gate. Via §2.1a at *n* = 3 that is **per-fit σ ≈ 1.05 %
  of diameter** → 3-round mean SE **0.61 % diameter / 1.21 % area**
  against §2.1's standing **~0.4 % / ~0.8 %**. Mode A would need **~7
  rounds** to reach budget. The 1 % spread gate also nagged on 5 of the 6
  attempts, which is exactly the "if real spreads land at 1.5 % the gate
  will nag on every run" outcome the PR predicted.
  → **The prediction that the fit-a-circle gate would tighten this term is
  withdrawn until mode B is measured.** §2.1's numbers stay the ones to
  quote, and §2.1a now records σ ≈ 1.05 % as the first real data point
  with a blockquote saying it is a data point and not a distribution.

- **Operator diagnosis: the stroke hides the edge.** *"the bright green
  circle occludes the edges."* Persuasive: a circle fit uses the *whole*
  boundary and should beat a single chord, so its failing to points at the
  3 px stroke covering the very feature being aligned to.
  → **Mode B — two-point diameter, N rounds, randomly rotated.** Click two
  roughly-opposite edge points, N times (default **5**), the mean of the N
  diameters is the anchor. Markers are a **1 px hollow ring plus a
  crosshair with a hole in it**, and nothing is drawn within 3 px of the
  judged point (`marker_shapes`, asserted by
  `marker_clear_radius`) — never a filled dot, never a stroke laid along
  the boundary. Mode A is **unchanged** and stays the dialog's default;
  `se.CAL_DEFAULT_MODE` is one edit if B wins.

- **Rotation is the load-bearing idea, not decoration.** Mis-judging
  "exactly opposite" is *systematic* while the disc always sits the same
  way up — one biased chord, forever. Rotate the display randomly each
  round and the same misjudgement lands in a different direction every
  time, so it becomes *random* and averaging suppresses it as √n. It also
  averages out the human preference for horizontal and vertical chords
  over diagonal ones. → Angles are **stratified**: one uniform draw per
  equal sector of the **full** circle (the H/V bias is 90°-periodic), then
  shuffled. Independent uniform draws can cluster, and a round-set whose
  rotations clustered is a round-set whose rotation did nothing.

- **Measured in ORIGINAL image coordinates.** The display is rotated; the
  two clicks are mapped back through the inverse rotation
  (`unrotate_point`) and the diameter is computed in original px. A length
  is rotation-invariant so a correct implementation gets the same number
  either way — doing it in original space is what keeps the *recorded*
  click positions meaningful. Pinned against PIL's real `Image.rotate` at
  ten angles: recovered points sit within ~1.5 px (PIL's expand ceil/floor
  is a pure translation) and the **diameter within 0.35 px**, because a
  translation cancels in a difference. Rotation also resamples, which
  softens the ink edge slightly — identically in every round, so it can
  inflate σ and cannot bias the mean.

- **The statistics are n-aware, and refuse rather than guess.** §2.1a hard-
  wired the *n* = 3 constants (σ ≈ R/1.693, SE ≈ R/2.93, area ≈ R/1.47).
  With the round count configurable those are wrong. → **d₂(n) is a
  documented lookup** (`se.D2_RANGE_FACTORS`, ASTM E2587 / Duncan, n =
  2–8): σ ≈ R/d₂(n), mean SE = σ/√n, area SE = 2·SE. For an *n* with no
  factor, `se.d2()` returns None, `calibration_stats` leaves σ/SE None
  *together*, `se.se_ok()` returns **None — not True**, and the dialog and
  `sldea_diag` both report the gap. Silently reusing 1.693 would have put a
  wrong error term into the budget with nobody seeing it happen.

- **The acceptance gate moved from the raw range to the mean SE.** Minor 5
  of the review above was right and was only half-applied. Two reasons: a
  range is **not comparable across n** (the range of 5 fits is 1.37× the
  range of 3 at identical precision), so it cannot survive a configurable
  round count; and **a range cannot shrink when a round is added**, so a
  range gate's own remedy can never clear it. → **`CAL_SE_PCT` = SE ≤
  0.4 % of diameter (≡ 0.8 % area), derived from §2.1's standing budget —
  not measured, and not a second invented number**: the budget already
  existed and SE is the quantity it is expressed in. Because SE falls as
  1/√n, the gate now *names* the round count that would clear it, computed
  from the σ just measured (`se.rounds_for_se`) — and says plainly when
  that count is past the factor table, i.e. when the method is the problem
  and more rounds are not the answer. The range is still recorded and
  still reported; `spread_ok` survives with its monotonicity test intact.
  **This changes mode A's gate too, deliberately**: two modes judged by
  different statistics could not be compared.

- **Report the comparison on σ, not on the spread.** σ is the *method's*
  per-fit precision and the only figure that survives a different round
  count, so it leads every readout: the dialog's reveal, the log line,
  `sldea_diag`'s verdict and the detect-time status line.

- **Every completed round-set is captured, accepted or declined.** The six
  spreads above exist only because they were read off a screen and typed
  into a chat: `setup.txt` was never written, because every one of those
  calibrations was **declined** at a gate and `setup.txt` is written at
  Save. → `se.append_calibration_log` writes one line per round-set to
  **`<run>/scale_calibration_log.txt`** — method, n, every diameter in px,
  the range, σ, mean SE in diameter and area, the rotation angles, the
  automatic disc fit for reference, the outcome and a timestamp — and the
  **same line is printed to stdout**, so a read-only or full run folder
  (the 2026-08-04 disk-full incident) costs the file and not the
  measurement. `.gitignore` blocks the file: it is run data.

- **The third arm, because it was cheap.** If occlusion really is mode A's
  problem, a thinner stroke may rescue it. → A stroke chooser offers **3 px
  solid (the default, unchanged) / 1 px solid / 1 px dashed**, and the
  choice is recorded in the log line so the A/B data distinguishes them.

**Verification, and its limits.** Suite **28/32**, only the four known
environmental failures (`test_arb_bin`, `test_camera_controls`,
`test_presets_path`, `test_tk_fontfix`). `tests/test_sldea_calibration.py`
27 → **45** cases (the d₂ lookup and its refusal outside the table, σ/SE
arithmetic at every *n* in the table, the measured mode-A numbers
reproducing the issue's conversion, the SE gate including its boundary and
its monotonicity, `rounds_for_se`, the rotation mapping against real PIL,
marker clearance, the stroke spec, the log line and file, and the
`cal_mode`/σ/SE round trip through `setup.txt`).
`tests/test_sldea_edge_gui.py` 22 → **27**, the five new cases all driving
the **real dialog** in mode B: the click→original mapping under five
rotations, mid-round blindness, the log for a declined *and* an accepted
set, the mode chooser's restart, and mode B inheriting all four fixes of
the review round.

**What is still unverified**, and it is the same list as before plus mode
B's own: **no operator has used mode B**, so its σ is entirely unmeasured
and the 5-round default, the marker sizes and the stratified rotation are
chosen, not validated. Whether a rotated frame is comfortable to work in
has not been judged by a human eye. The mode-B tests put the dialog **on
screen** to deliver synthetic mouse clicks (an unviewable widget drops
them silently) and each self-checks that its clicks landed — but that is a
click-delivery check, not a usability one. The dialog's "precision cannot
be judged" modal is **unreachable through the chooser** (which only offers
round counts in the d₂ table) and so is untested in the dialog; its
arithmetic is pinned headlessly. Nothing has been run against a real run
directory. **The bench session that matters is: calibrate the same disc
with A then B, five rounds each, and compare the two σ figures the tool
prints.**

### Mode C: the machine measures, the operator verifies (2026-08-06, evening)

**TL;DR:** Eleven hand calibrations on one disc say the automatic disc fit
is better at this than a person — it beat **all eleven** on accuracy and
**nine of eleven** on precision. So the scale gate now **opens on the
machine's own measurement and asks the operator to approve it**, with hand
measurement kept for the runs where the fit refuses. And there is one thing
this mode cannot do, which is the important part: **there is no independent
cross-check for an automatic anchor.** Calling the fitted disc 16 mm makes
the resting area π·8² by construction, so the anchor guard would read
+0.00 % on any frame however wrong the fit is. It is not run, and — the
part that matters — it is not claimed anywhere. The verification is the
operator's eye, supported by the fit's own quality numbers.

Observation → decision:

- **The measurement that inverts the premise.** Anatol's A/B/A′ session on
  a scratch copy of `P3_2_2.5mL_20260728`, against an automatic fit of
  **577.08 px** (circ 0.999, conf 0.871, residual 2.3 px, 204 edge points):
  eleven hand calibrations, and the fit beat **all eleven on accuracy** and
  **nine of eleven on precision**. Per-fit human precision is
  **σ ≈ 1.0–1.1 % of diameter regardless of method or stroke width** — mode
  A at 3 px 1.03 %, mode A′ at 1 px dashed 1.11 %, mode B 2.09 % — so ~7
  rounds would be needed to average down to the 0.4 % SE gate.
  → **The scale gate now opens in MODE C, "verify the automatic fit",
  whenever `se.baseline_disc` returns one.** The operator judges; they do
  not re-measure.

- **Why no gesture was ever going to fix the human side.** A radial
  intensity profile of that baseline: the disc reads **166 gray**, the paper
  **186**, and that **20-level step is spread over ~60 px of radius**. There
  is no line to click. Asking an operator to pick "the edge" is asking them
  to pick a point inside a gradient *wider than the stroke they draw with*,
  and the point a human picks is the outer toe (§1.3, **+2.6 % in
  diameter**) — which is mode A's measured bias, to within the noise of four
  samples. `baseline_disc` instead takes the strongest dark→light step on
  each of 204 surviving radial rays and fits a circle robustly.
  → Three things follow, and all three are implemented:
  **(1)** the fit is drawn with a **1 px dashed** stroke, never 3 px — the
  measured cost of a stroke laid on the boundary is **+2.07 % vs +0.77 %**,
  so a dialog whose whole job is to present a boundary *for judgement* may
  not use one; **(2)** the displayed crop gets a **contrast stretch**
  (~157–195 gray → black–white, measured from the frame's own disc and
  paper levels, using the fit's foil-rejected `paper_lum` where it has one)
  because a 20-level step on a 186 background is nearly invisible and an
  operator squinting at a flat grey field is verifying nothing — it is
  **display only** and the dialog says so on two lines; **(3)** the numbers
  are on screen *before* the button: `diam_px`, the implied `mm_per_px`, the
  resting area, `circ`, `conf`, `fit_resid_px` (also as a % of diameter),
  `n_edge`, arc coverage, fill, and the deviation from any recorded anchor
  with the re-save consequence spelled out.

- **[the honest constraint] There is no independent cross-check available
  for an automatic anchor, and none is invented.** Declaring the fitted disc
  to be `diam_mm` makes the resting area π·(diam_mm/2)² **by
  construction**, so `se.anchor_guard` returns **exactly +0.00 % on both of
  its tests** for a mode-C anchor — on any frame, at any diameter, however
  wrong the fit is (pinned over a 12→900 px sweep in
  `test_the_anchor_guard_is_VACUOUS_on_an_autofit_derived_anchor`). A green
  tick from a test that cannot fail is worse than no test: it reads as
  verification the code never performed. This is the same algebra an earlier
  reviewer found in the guard itself — its two tests are one measurement in
  two units — taken to its limit.
  → **The guard is not run on a mode-C anchor and not claimed anywhere**:
  not in the dialog, not on the accept status line, not on the detect-time
  status line, not in the run's record, not in `sldea_diag`
  (`se.guard_is_vacuous` is the single predicate every reader consults). All
  five surfaces instead say, in words, that no cross-check was performed and
  that no independent one exists. **The verification is the operator's eye**,
  supported by circ / conf / residual / n_edge.

- **Provenance: "a human measured this" must be distinguishable from "a
  human approved the machine's measurement."** Two different claims with
  different failure modes — a hand measurement can carry the +2.6 %
  outer-toe convention bias; an approved fit carries whatever the
  step-finder locks onto.
  → A verified anchor is recorded with **`method: auto-verified`**, against
  the existing `manual-calibration`. Both are in `se.ANCHOR_METHODS` and
  both still override every automatic reference at Save (`_is_manual_cal`
  matches the set, not the one string — a mode-C anchor falling through to
  the automatic branch would let a baseline-row detection silently outrank
  the number the operator signed off, which is the 2026-08-05 audit's bug
  all over again). `setup.txt` gains `fit_circ`, `fit_conf`,
  `fit_resid_px`, `fit_arc_cov`, `fit_n_edge`, `verified_by`,
  `verified_at`; `sldea_diag` reports the distinction in both its verdicts
  and its text report. **Older runs keep loading**: the 15 two-click
  anchors and the two with no block at all (`P3_6_2.5mL_20260729`,
  `DOT_P3_1_20260729`) are untouched, every new key being optional on read.

- **σ and SE do not exist for one fit, and must not be written as 0.** A
  mode-C anchor has no rounds, so `spread_pct = 0.00 %` — which is what
  `calibration_stats([d])` honestly returns for one value — would read as
  **perfect precision** in the log, on the status line and in `sldea_diag`.
  → `se.verify_stats` returns them all as **None**, the log writes
  **`sigma=undefined se=undefined area_se=undefined range=undefined`**
  (distinct from mode A/B's `unconvertible`, which means a number exists
  that d₂ cannot convert), the verdict column is **`NOT-GATED`** rather than
  `UNJUDGEABLE`, and the deviation column reads **`auto=577.1px(IS-the-anchor)`**
  instead of a vacuous `(+0.00%)`. **Mode A and B log lines are
  byte-identical to before** — pinned by an exact-string assertion.
  What *does* quantify a mode-C anchor is the fit's own residual:
  `se.fit_resid_pct` = 2.3 px / 577.08 px = **0.40 % of diameter**, which
  lands on §2.1's budget. It is deliberately **conservative** — the
  per-point scatter, not the fitted radius's standard error, which is
  ~√n ≈ 14× smaller at n = 204.

- **A refusal is a fall-through, not a dead end, and it says why.**
  `baseline_disc` refuses on `P3_7_2.3mL_20260729`, and it used to refuse
  with a bare `None` — right for every automatic caller, useless to an
  operator being sent to do the slower, measurably worse job instead.
  → Mode C is **withdrawn** (its radio is not even offered) when the fit
  refuses, or when the frame being calibrated on is not the baseline the fit
  ran on (the fallback-frame path — drawing the baseline's circle over a
  later activated frame would be an outright lie). The gate opens on mode A
  and states the fitter's **own reason**, from a new
  `se.baseline_disc_refusal`: all eleven refusal sites in
  `_baseline_disc_uncached` now name their gate, and the four documented
  ones (arc coverage, residual, fill, plausibility) are named individually
  rather than as one combined test — "the arc covers only 87°" sends the
  operator to move whatever is lying across the frame, "the diameter is
  outside the plausible range" sends them to the camera zoom and `diam_mm`.

- **Accept is the primary button — and `<Return>` still cannot reach it.**
  Unlike every warning gate on this branch, whose safe default is to
  decline, the measured evidence says accepting the machine is the **good**
  outcome, so ✔ Accept is first in the row and is Tk's `default='active'`
  button. But Enter is refused in mode C with a message naming the button,
  because an operator who taps Enter out of habit would approve a scale they
  had not read, and "Accept is a judgement rather than a reflex" is the only
  thing between mode C and a rubber stamp. Nothing else about the branch's
  `<Return>` discipline changed. Mode C's other actions are **✎ Measure by
  hand instead** (→ mode A, round 1, and the fit's diameter is *gone from
  the screen* so there is no printed target to wheel a circle onto) and
  **Cancel**. Nothing the mouse or the arrow keys do can move the displayed
  circle: it is the machine's measurement, not the operator's.

**Tests.** `tests/test_sldea_calibration.py` 46 → **57**;
`tests/test_sldea_edge_gui.py` 27 → **33** (six new cases driving the real
dialog: mode C is where the gate opens and Enter cannot approve; a refused
fit falls through to the hand measurement and quotes the reason; ✎ Measure
by hand lands in a blind mode-A round set with no fit diameter on screen;
switching *into* mode C gives it the same room as opening in it; reusing a
verified anchor keeps it verified; and a verified anchor still reports when
the fit has *moved* underneath it). The last three are holes found while
writing the first three — `reuse()` hardcoded
`method='manual-calibration'`, which would have relabelled every reused
mode-C anchor as a hand measurement and then given it a vacuous tick; and a
canvas sized once for mode A and then filled with mode C's evidence
overflowed a 1080p screen by ~80 px, so the canvas height now follows the
MODE (measured: every switch path stays inside 1040 px at 1080p).
Suite **28/32** with only the four known-environmental failures
(`test_arb_bin`, `test_camera_controls`, `test_presets_path`,
`test_tk_fontfix`). Eight existing dialog cases now pass `mode='A'`
explicitly, because `mode=None` no longer means mode A.

**What is still unverified.** **No operator has used mode C** — whether the
stretched display makes the edge judgeable by eye is the entire premise and
it has been tested only against synthetic frames. The window geometry was
measured (1084×977 at a simulated 1080p, canvas 1004×544, fits with the
taskbar) but **nobody has looked at the dialog**. **It has never been run
against a real run directory**: no P3_2, no P3_7, no carbon-black baseline —
so the contrast window's behaviour on a *saturated* baseline (the CB run
medians 255) is only covered by a synthetic case that correctly declines to
stretch. The refusal strings are pinned for three of eleven sites; the other
eight are unreached by any test. And the **fit's systematic term is not
measured by anything** — which feature the step-finder locks onto versus the
true mechanical boundary — so an auto-verified anchor's accuracy rests on
`baseline_disc` agreeing with the by-eye measurement to ~1 % on three P3
baselines and on this experiment's eleven-attempt comparison, on one disc,
in one session. **The bench session that matters is: open a real P3 run,
look at the stretched frame at 1:1, and say whether the dashed circle is
visibly on the middle of the ramp.**

### That bench session happened, and mode C's screen was stripped to four lines (2026-08-06, late)

**TL;DR:** An operator drove mode C on a real disc (P3_2's baseline,
automatic fit 577.08 px) and said two things: the fit looks right, accept
it — and the calibration screen is *way* too busy with text and unnecessary
garbage. So the premise is now confirmed by a human on real ink, and the
screen is cut from 13 lines of prose to **four short lines**. Nothing was
removed from the *record*: `setup.txt`, the calibration log and
`sldea_diag` carry exactly the same bytes as before, verified by diff.

Observation → decision:

- **The premise held. The presentation did not.** The item still open
  above — "open a real P3 run and say whether the dashed circle is visibly
  on the middle of the ramp" — was answered yes. The 1 px dashed stroke on
  the contrast-stretched view *is* judgeable by eye, and the judgement
  agreed with the fit.
  → Mode C stays exactly as it is behaviourally. Nothing about what it
  measures, records, refuses or provenances changed.

- **The evidence block was 13 lines wrapping to 19, and 2326 characters of
  8-point prose above a canvas showing the 577 px disc at 282 px.** The
  original brief asked for every quality number the fitter reports, and
  that is what it got: circ, conf, arc coverage, interior fill, residual in
  px and in %, n_edge, the implied resting area, a paragraph of
  A/B-experiment justification, a paragraph on uncertainty, a paragraph of
  cross-check algebra, and a "how to judge" paragraph — plus a round header
  saying there were no rounds, plus a live line re-announcing the contrast
  stretch a second time and nagging "below 1:1 — press Z".
  → **Four lines, hard budget** (`CAL_VERIFY_MAX_LINES`): the value being
  adopted (`Automatic fit — 577.1 px across = 16.00 mm (0.027726 mm/px)`),
  two quality numbers (residual as % of diameter, circularity), one
  compressed honest sentence (*"View is contrast-stretched so the edge is
  visible; the fit is measured on the raw frame. Nothing cross-checks it —
  your eye is the check."*), and a consequence line **only when a prior
  anchor exists and differs**. Measured: **13 → 3 lines** on a run with no
  prior anchor, **4** with one; 2326 → 263 chars.

- **`conf` is off the screen on purpose.** It is *derived from* the same
  residual/circularity/coverage quantities the line above it already
  shows, so it is not independent evidence and there is nothing a human
  can do with it. `n_edge`, arc coverage and interior fill went for the
  same reason — they qualify the residual rather than challenging it. The
  two numbers that would make a reader *doubt* the fit are the residual as
  a fraction of diameter and circularity, and those stayed.

- **The "below 1:1 — press Z" nag was noise generated by a bad default.**
  Mode C opened fit-to-*frame*, so on a 1080p frame the operator arrived at
  0.50× and was told off for it.
  → Mode C now opens framed on the **circle** (`verify_zoom`, 82 % of the
  canvas's shorter side): 1.10× on the real geometry, the disc spanning 623
  of 760 canvas px. The nag is not suppressed — it has nothing to warn
  about, and it stays in modes A/B where a fit-to-window view genuinely is
  sub-1:1 and the operator is about to measure on it.

- **The canvas/text split now runs the other way.** Mode C used to need
  ~180 px more text room than A/B and gave the canvas up for it; it now
  needs far less, and the picture — which in mode C *is* the
  verification — gets the difference. Measured at a simulated 1080p:
  window **1302×902 → 1053×898**, canvas **1000×540 → 1000×760**.

- **Auditability was the constraint, not a hope.** Everything cut from the
  screen still reaches `setup.txt`'s anchor block, the
  `scale_calibration_log.txt` line and `sldea_diag`'s verdicts. Verified
  by capturing a full mode-C accept — the fit dict, `manual_ref`, the log
  line, the anchor block, the `load_scale_anchor` round trip, the status
  line and the diag verdicts — before and after: **byte-identical, same
  SHA-256** (9240 bytes, `64eff329…`).

**Tests.** `tests/test_sldea_calibration.py` 57 → **59**;
`tests/test_sldea_edge_gui.py` 33 → **34**. The budget is pinned at both
ends: purely on `verify_evidence` (line count, per-line length, the exact
value line, and that each dropped number is absent) and **through the real
dialog** on the pack-managed labels, because the gate block, the round
header and the live readout are separate widgets and re-inflating any of
them would leave a pure-function test green. A companion case asserts the
cut numbers are still in `se.verify_note` and the log line, so a future
declutter cannot reach into the record. `verify_zoom` is pinned headlessly.
Suite **28/32**, the four known-environmental failures only.

**One real bug, found by rendering rather than by a test.** The first cut
hid the live line in mode C by unpacking it — and never packed it back on
the way to A/B, so mode A returned from a C→A switch with its diameter
readout's *text set and its label invisible*. Every write to that line now
goes through one `say_live` helper that guarantees non-empty text is
visible text, and the dialog-level case asserts mode A's readout is on
screen after the switch.

**What is still unverified.** The dialog was rendered and looked at (an
`ImageGrab` of the Toplevel's own rect at a simulated 1080p, both the
3-line and 4-line cases) and it reads as uncluttered — but **the four-line
screen has not been driven by the operator on the bench**, which is the
same class of claim the 13-line one failed. Mode A/B's own text is
unchanged, verified character-for-character against `e6702dd`.
## A trace can no longer be labelled without a machine candidate (2026-08-06)

**TL;DR:** Tracing a frame in a run that had never been detected wrote
the label with `machine: null`, and such a label can never give an IoU —
so it is useless as ground truth and nothing said so. Four real labels
were lost that way and had to be re-traced. Now the tracer detects that
one frame on demand, and when the detector genuinely has nothing to
offer, the operator is told before tracing instead of finding out
offline. That single-frame candidate is good enough to pair a label
against but not to review with, so it stays out of the detection pass and
the calibration report marks the points that came from it.

Observation → decision:

- **Observation, measured 2026-08-06.** Repro: open an already-reviewed
  run in Edge Review **without** `--auto`, navigate to a frame, trace it,
  close. `cands_all` is empty because detection never ran, so
  `_trace_staged` passed `machine=None`; `machine_summary(None)` returns
  None and `label_iou` then returns None forever. Driven against
  `origin/main` on the synthetic fixture: `machine = None`,
  `label_iou = None`, **zero** warnings shown. The real cost: the batch
  control round traced across three runs (`DOT_P3_1_20260729` row 28,
  `P3_3_2.5mL_20260728` rows 28 and 65, `P3_5_2.5mL_0729` row 25) — all
  four labels unpaired, so the machine-vs-operator IoU and the
  definitional-offset gate could not be computed at all.
- **Decision — create the pairing, don't just report it.** A single
  frame's detection is cheap (`candidates()` runs at
  `DETECT_MAX_W = 640`) and writes nothing to disk, so `_trace()` now
  detects the current frame before the tracer opens when nothing has
  (`_detect_one`), same settings, same code path. The verdict is cached
  per frame, **failures included** — `_trace` and Done both ask, and an
  uncached failure branch made the operator sit through the baseline
  decode plus detect twice per traced frame (~1 s each at 3840×2160).
- **Decision — but say what a single frame cannot reproduce, and do not
  overstate it.** The ramp-order hysteresis bonus and the same-kV pair
  reconciliation each move conf by up to 0.05 and both need neighbouring
  frames. **Correction to the first version of this entry, which claimed
  "identical geometry to a full pass" and "the AREA is unaffected":** it
  is not. The hysteresis bonus is applied *before* `candidates()` sorts
  (`sldea_edge.py:1437-1462`), so its absence can change WHICH candidate
  ranks first — measured 2026-08-06 on synthetic diff-tier scenes, best
  area moved **3–9 %** between `prev_method=None` and
  `prev_method=<tier>`, and the disc-fit cap means the live window is
  exactly the frames where the fit refuses, i.e. the event/breakdown
  frames an operator hand-traces. So an on-demand point is
  self-consistent (its stored conf and its stored contour come from the
  same candidate) but it is **not the point a full pass would have
  made**. Two consequences, both now enforced:
  - the label records `machine.detect_scope` (`run-pass` vs
    `frame-on-demand`) **and `calibration_summary` marks those points**
    — per conf bin, per method, plus a footnote naming run + row.
    Recording the tag without reading it was the same silent mix it was
    added to prevent (cf. the two wrinkle normalizations in one column,
    audit 2026-08-05).
  - on-demand candidates live in `pair_cands`, **never `cands_all`**.
    They cannot reach the A/B/C radios, cannot be accepted into
    `active_area_px`, and cannot flip Advanced → Apply's `has_pass`
    (see the regression below). The tracer may still *draw* them
    (`trace_overlay_cands`) — the operator should see what their polygon
    is compared with.
- **Regression caught in review, fixed here (2026-08-06).** The first
  version wrote the on-demand candidates into `cands_all`, which made a
  never-detected session look like a completed pass:
  `has_pass = bool(self.results or self.cands_all)` flipped to True, so
  changing a detect key in Advanced offered to clear a "pass" of
  "0 decided frame(s), 0 by hand" and `self.traces = {}` took every
  staged hand trace with it. Reproduced on the synthetic fixture: staged
  traces `[1, 2]` → `[]`, while `origin/main` raised no dialog and kept
  them — i.e. the change re-created the very "operator's work had to be
  redone" harm it exists to end, and the new no-candidate dialog steers
  the operator into it ("lower `min_diff` in Advanced and re-detect").
  Pinned by `test_on_demand_pairing_does_not_fake_a_detection_pass`.
  The confirmation dialog now also *counts the staged traces* it is
  about to discard, which it never did.
- **Decision — an unpaired label is now impossible to write by
  omission.** `label_record` raises `ValueError` unless a missing pairing
  is NAMED (`unpaired=`, one of `sldea_trace.UNPAIRED_REASONS`). Two
  causes survive on purpose and cannot be detected away: an unreadable
  baseline (refuse-don't-fabricate — the detector legitimately produces
  nothing for any frame) and an honest no-change frame. Those get an
  ok/cancel dialog **before** the tracing effort, naming the cause and
  the fix, and the label carries the reason so
  `python sldea_trace.py <run>` reports it instead of it merely being
  absent from the curve. Pre-gate labels report as `unrecorded`, named
  with their run (a pooled report of three runs printed two bare
  "row 28"s, which tells an operator nothing about which run to
  re-detect).
- **Decision — the one case the dialog must NOT promise a recovery.**
  For `frame-unreadable` the tracer decodes the same file with PIL that
  the detector failed to decode with cv2, so "tracing anyway still
  RECOVERS the measurement" was a promise that branch cannot keep: OK
  raised `PIL.UnidentifiedImageError` straight out of
  `TraceWindow.__init__` (pre-existing on `origin/main` too), 0 labels,
  0 traces, an unhandled traceback to a console nobody is watching. The
  dialog now says the tracer may not open at all, and the open is
  guarded — the operator gets an error dialog instead of a traceback.
- **Unchanged: the recovery path.** #162's first job — tracing when every
  automated candidate has been REJECTED — has a non-empty candidate list
  (rejection lives in `results`, never in `cands_all`), so it pairs
  normally and shows no dialog. And a trace whose pairing is impossible
  is still SAVED: recovery outranks calibration.
- **Also fixed, same session:** the new report text put a `⚠` into a
  printed line and took the whole CLI down with a `UnicodeEncodeError` on
  the cp1252 console — the third time this trap has fired here (the
  arrow, the 📏, this). It then fired a **fourth** time in the fix
  itself: an em dash survived in the *no-labels-yet* line, the first-use
  path, and the ASCII test excluded that one line one statement after
  asserting on its text (crashes under cp437/cp850, mojibake under
  cp1252). Every line the CLI can print is now ASCII, and the test
  encodes the empty-report and empty-curve branches too, in all three
  code pages. **Durable rule: report text stays ASCII; Tk dialog text may
  not.**
- **Pinned by** `tests/test_sldea_trace.py` (headless, 16 tests):
  `test_machine_pairing_keeps_rejected_candidates_pairable` (the recovery
  vs never-detected distinction),
  `test_label_record_refuses_an_unexplained_missing_pairing`,
  `test_on_demand_single_frame_detection_supplies_the_pairing` (and its
  honest limit: no baseline, no candidate),
  `test_unpaired_summary_names_the_dead_labels_including_legacy`,
  `test_calibration_report_marks_on_demand_points`. Plus, in
  `tests/test_sldea_edge_gui.py` (21 tests, **display-only**):
  `test_trace_without_a_detection_pass_is_still_paired` (the repro
  itself, plus the per-frame caching),
  `test_trace_gate_is_shown_once_and_can_be_declined` (drives the real
  `_trace` with a stub tracer: Cancel writes nothing, OK carries the
  acknowledgement, Done does not nag twice),
  `test_on_demand_pairing_does_not_fake_a_detection_pass` (the
  Advanced → Apply regression above),
  `test_trace_of_an_undecodable_frame_says_so_instead_of_crashing`.
  Verified 2026-08-06 that the three deletions a review said would ship
  green now fail: dropping the gate, restoring the double nag, and
  leaking the on-demand candidates into `cands_all`. **These four skip
  where Tk has no display** (headless CI, `tests/test_app_launch.py`
  self-skips on Windows), so on a display-less box the guarantee rests on
  the headless five and "tests pass" is not evidence the GUI opens.

## Electrode mask default 220 → 255, and the Tune button's bad resolver (2026-08-05)

**TL;DR:** Two bench-reported bugs. The electrode mask masks pixels that
are BRIGHT, which is the wrong tool for a carbon-black electrode — at the
old 220 default it was rejecting the wrong things and breaking edge
detection outright, so the default is now 255 (effectively off). And the
SLDEA tab's **🎚 Tune params…** button said "no finished runs (data.csv)"
about a folder with `data.csv` sitting in it; it was using the wrong
resolver. Tuning has never needed a prior detection pass.

Observation → decision:

- **Electrode mask, bench observation 2026-08-05, mechanism measured
  after the fact on `SLCBvalidationTest`.** With a pitch-black (carbon
  black) electrode, `electrode_lum = 220` breaks edge detection.
  → **Default raised to 255.**

  The first explanation written here — "the electrode is dark, so
  brightness masking rejects whatever else is bright" — was the right
  conclusion for the wrong reason. Running the real CB run says what
  actually happens: **that baseline is saturated.** Its luminance is
  `median 255, p99 255, max 255` — more than half the frame is clipped
  pure white. So `reject |= baseline_px >= 220` swallows **88 % of the
  frame**, including the ring of context immediately around the device
  that difference imaging needs. Detection collapses to a 1930 px sliver
  at conf 0.69 against a true area of ~134 500 px. At 255 the cut keeps
  only the genuinely clipped pixels (still 70 % of the frame) and the
  disc traces cleanly: **134 521 px at conf 0.99**.

  Measured side by side at 3.0 kV, same code, same frames:

  | run | electrode | lum 220 | lum 255 |
  |---|---|---|---|
  | `SLCBvalidationTest` | carbon black | 1 930 px, conf 0.69 | **134 521 px, conf 0.99** |
  | `P3 1.5mL Triazole Bake1-1` | foil | 125 917 px, conf 0.96 | 125 917 px, conf 0.96 |
  | `P3_1_2.5mL_20260728` | foil | 299 509 px, conf 0.84 | 299 509 px, conf 0.84 |

  So the change is decisive where it matters and a no-op everywhere
  else. **Lighter values remain untested on the CB device.**

- **The CB run is overexposed, and 255 is working around that.** A
  baseline whose MEDIAN is 255 is not a mask-tuning problem, it is a
  camera problem — and even at 255 the brightness cut still removes 70 %
  of that frame. Detection succeeds only because the dark device itself
  survives the mask. Fixing the exposure (**#193**, defeat the firmware
  auto-exposure — a black electrode on a bright backing is exactly the
  scene that drives auto-exposure to blow out) would give this device
  real headroom, and would be worth re-testing 220 against afterwards.
  Until then treat CB areas as usable but the run as fragile.
- **The cost on the real batch: none. Measured, after an initial
  over-estimate.** A synthetic bright rectangle made `baseline_disc`
  refuse to fit at 255, and the first version of this entry generalised
  that into "bright/copper devices lose their px→mm cross-check". **That
  was wrong**, and running it on the actual P3 data is what showed it.
  `foil_mask` is TEXTURE-derived, so on a real foil strip it already
  covers the whole strip; the brightness cut only ever caught the
  specular streaks *inside* that footprint. It never recognises a flat
  painted rectangle, which is why the synthetic case behaved so
  differently.

  Across all 12 readable runs of the batch (P3_1/2/3/5/6/7, DOT_P3_1,
  the four 07-23 runs, 104531):

  | | 220 → 255 |
  |---|---|
  | frame area lost on P3 runs | **0.00–0.09 %** |
  | resting-disc cross-check, P3 | **identical to the pixel** (578, 577, 584, 606, 543, 527 px) |
  | resting-disc, 07-23 optics | moves ≤ **1 px** (370→371, 361→362) |

  The 07-23 runs lose more raw area (6–19 %, their brightness cut was
  catching 25 % of the frame) and still land within a pixel. P3_7 fails
  to fit at BOTH settings — that is the known low-contrast device
  (#193/#194), not this change. So no run needs `electrode_lum` put back
  to 220, and nothing in the reviewed batch moves.
- **Only untuned runs move.** Per-run values live in that run's
  `setup.txt` and still win, so nothing already tuned or reviewed
  changes. The default only reaches runs nobody has tuned.
- **What is deliberately NOT claimed.** The gain side — that 255 makes
  detection work on the dark-electrode device — is a bench observation
  and is not asserted by any test. It was not reproducible on synthetic
  frames, and a test pretending otherwise would be the kind of
  measurement that lies. Treat it as reported-and-plausible until a run
  from that device goes through review.
- **Two hardcoded `220` fallbacks removed.** The disc-fit path had
  `settings.get('electrode_lum', 220) or 220` in two places, so a caller
  omitting the key silently got the OLD default no matter what
  `DEFAULT_SETTINGS` said. Both now read `DEFAULT_SETTINGS`, and a test
  fails if a literal `220` fallback comes back.
- **The Tune button.** `gui.py` resolved its target with
  `sldea_tuner._newest_run`, which only inspects SUB-directories — so
  with the output dir pointed at a run folder (the obvious thing to do
  while working on one run) it found nothing and reported "No finished
  runs (data.csv) found under …" about a directory containing exactly
  that. → It now uses `resolve_run`, the shared resolver the CLI and the
  Windows launcher already use, which accepts a run folder, a parent full
  of runs, or a bench shortcut. `sldea_edge.resolve_run`'s own docstring
  says it exists so "the three cannot disagree about what a given
  argument means" — the app's Tune button was the one caller not using
  it. The correlation with "no prior edge detection" was incidental:
  nothing in the tuner ever required a detection pass.

## The diagnostic's maps carry a color bar, because the old and new color scales run opposite ways (2026-10-21)

**TL;DR:** each of the three maps in `sldea_diag.png` now has a color
bar that says what dark means: "dark = more change" on the two difference
maps, "dark = more texture" on the wrinkle map. The bar is numbered in the
map's own values. Which way an archived sheet reads depends on when it was
written: before v1.4.6 bright meant more (magma), v1.4.6's sheets mean dark
= more but have no bar, and sheets from now on carry the bar (`#475`).

**Observation.**

- `#464` (`#461`, shipped in v1.4.6) moved the maps from matplotlib's
  magma to Paul Tol's iridescent. Magma's high end is its brightest color;
  iridescent's is its darkest (`#46353A`). The figure had no key, so a
  sheet already in a run folder and a new one read in opposite directions,
  and nothing on either said which way it ran.
- `imshow` scales each map to its own minimum and maximum, and the sheet
  never showed either number. On the self-test's expanding run at 6 kV
  (the manual's `31_diag_selftest`) the raw difference runs 0 to 42 gray
  levels, the difference after the gain+offset fit 0 to 41.6, and the
  wrinkle ratio 0.80 to 3.00, where 3 is the figure's cap.
- On the wrinkle map pale is the map's lowest ratio (0.80 there), not a
  fixed "no change" value. 1.0 means as textured as the baseline. On that
  self-test map 22.2 % of the pixels sit exactly at 1.0 (foil and glint
  are pinned there), 55.6 % below it and 22.2 % above. So the pale half of
  the map is "no more texture than the baseline, or smoother", not mostly
  smoother.
- A constant map has no range for the bar to number. A frozen camera hands
  back the baseline byte for byte, and then all three maps are constant
  (|diff| 0, ratio 1.0). matplotlib's color bar widens such a norm to
  +-0.1 around the value, and the maps then drew mid-scale blue
  (`#81C4E7`), so no change looked like change.
- matplotlib 3.11.2 warns that `Colormap.set_bad` will be deprecated
  (`PendingDeprecationWarning`, "Use cmap.with_extremes(bad=...)").

**Decision.**

- Each map gets a slim color bar at its right, labeled with its unit and
  its direction. The bar is an inset in the map's axes coordinates, so it
  stays as tall as the picture once the equal aspect has shrunk the axes.
  A bar taken from the grid cell instead measured 0.416 of the figure
  height beside a 0.321 picture.
- Each map keeps its own scale. A shared or fixed scale would change what
  the maps show, and the bar now gives each scale's numbers.
- A constant map is pinned to the pale end, its bar running from its value
  to one unit above, so a frozen camera's maps read as no change.
- The bad-data gray is set with `with_extremes(bad=MAP_BAD)`, which every
  matplotlib `requirements.txt` allows (>= 3.5) has. Same colors, no
  warning.
- To read an archived sheet: a bar means read the bar. No bar and pale
  backgrounds (iridescent) mean dark = more. No bar and a black background
  (magma) mean bright = more.

**Pinned by** three tests in `tests/test_sldea_diag.py`:

- `test_each_map_has_a_color_bar_that_says_dark_is_more`: a bar per map,
  beside it and as tall as it, high end at the top, at least two numbers
  drawn from the map's own range, and a label with that map's unit and
  direction and none of the other map's words. NaN takes `MAP_BAD`.
- `test_a_constant_map_stays_pale_beside_its_bar`: the frozen-camera
  maps draw pale with their bars present.
- `test_the_figure_builds_its_maps_without_a_pending_deprecation`.

Each fails on its mutant: no bar, a label without the direction, a
difference map labeled "more texture", a bar with no numbers, a
grid-cell bar, no pin for a constant map, and `set_bad`.

## The diagnostic crashed on its own report text again (2026-08-05)

**TL;DR:** `sldea_diag.py --selftest` died on the Windows analysis PC
while the v1.1.0 manual was being built. The 2026-08-05 scale-gate
wording put a 📏 emoji into three printed verdicts, the bench and
analysis consoles are cp1252, and one such character takes the whole
diagnostic down. Same failure mode as the arrow that did this once
before. Fixed at a choke point this time, with a test.

- **Observation.** The crash is not cosmetic and not confined to the
  selftest: `report()`'s text goes to stdout **and** to `sldea_diag.txt`,
  which is opened with the locale codec — so on the bench PC (Windows,
  cp1252, launched from `Tune_SLDEA_Windows.bat /diag`) a run whose
  verdicts include the scale-gate wording would die after doing all the
  analysis and before writing any of it. The characters came in with the
  manual-anchor verdicts, so they only fire on runs that reached the new
  scale gate — which is why nothing noticed until now.
- **Decision.** `report()` returns through `_ascii()`: a small
  substitution table for the characters that actually turn up (— → --,
  → → ->, µ → u, ² → 2, ±, ≥, ≤, ×, …, quotes, 📏 → "ruler") and then a
  hard `encode('ascii', 'replace')` so anything unmapped degrades to '?'
  instead of raising. One clamp at the single point every consumer goes
  through. The previous fix policed individual f-strings and did not
  survive one round of new copy — that is the reason for the change of
  approach, not the character set.
- **Pinned by** `test_report_is_ascii_so_a_cp1252_console_cannot_kill_it`
  in `tests/test_sldea_diag.py`, which asserts the whole rendered report
  encodes as ASCII and that the substitutions stay readable rather than
  collapsing to '?'.

## Electrode material is recorded, and the baseline gets a warm-up frame (2026-08-05)

**TL;DR:** Two changes that follow from the CB run. Runs now record which
**compliant electrode** the device uses — the study compares CNT vs
carbon black vs (later) liquid metal, and until now that lived only in
folder names. And the 0 kV baseline is now the SECOND frame: a throw-away
frame fires at t=0, the reference is taken 2 s later, and the staircase
does not start until after it. Both are groundwork, not fixes: nothing in
detection keys off the electrode yet (#229), and the warm-up is a
mitigation for #193, not a cure.

Observation → decision:

- **The campaign compares materials and the material was not in the
  data.** `setup.txt` records diameter, camera settings, scope setup and
  every detection setting — but not what the electrode is made of. →
  Optional free-text `Electrode:` on the SLDEA tab, written to
  `setup.txt` as `Compliant electrode:` plus a canonical
  `Electrode family:` (`cnt` / `carbon_black` / `liquid_metal` /
  `other`) from `sldea_profile.electrode_family()`. Left blank by
  design; **Run asks for confirmation before starting without it**
  rather than refusing — a shakedown or an unknown sample is a real
  case. Blank is recorded as "(not specified)" rather than omitted, so
  a run that predates the field and a run that declined to answer are
  distinguishable.
- **Nothing keys off it yet, deliberately.** The measured position
  (2026-08-05) is that the mask default at 255 is a no-op on CNT and
  decisive on CB, so no per-family branching is justified today. The
  family function exists so #229 has one place to hang it when liquid
  metal arrives and inverts the dark-disc assumption.
- **The baseline was the mis-exposed frame.** On `SLCBvalidationTest`
  the baseline is 73.7 % saturated while its own ramp frames are
  0.27 % — the reference was exposed differently from everything
  differenced against it. The camera's firmware re-decides exposure on
  every open and walks written values back within ~0.5 s
  (`webcam.apply_locked`), so the FIRST frame of a session is the one
  most likely to be wrong. → `SldeaProfile` takes
  `baseline_warmup_s` (default **2.0 s**): a frame at t=0 tagged
  **`warmup`**, the real baseline at t=2, and the staircase starts at
  t=2. Set it to 0 for the old single-baseline behaviour.
- **Tagged `warmup`, NOT `baseline-warmup`.** `sldea_plot` phases rows
  with `tag.startswith('baseline')`, so a baseline-prefixed tag would
  have been averaged into A₀ — the exact quantity the warm-up exists to
  protect. Every other consumer keys on `tag == 'baseline'` exactly and
  therefore picks the settled frame.
- **[HV] `kv_at()` had to be fixed in the same change.** It falls through
  to `segments[-1][4]` when no segment matches, so the moment the
  staircase stopped starting at t=0, every warm-up tick would have
  commanded the SG to the **FINAL level** — the runner writes
  `kv_at(el)` to the SG without questioning it. It now returns 0.0
  before the first segment, pinned by
  `test_no_voltage_is_commanded_during_the_camera_warm_up`.
- **Cost:** +2 s per run and one extra frame. The warm-up frame does
  enter `data.csv`, so it will appear in Edge Review's queue as an
  unremarkable 0 kV frame.
## Saturation measured: the detector did NOT break, the exposure discipline did (2026-08-05)

**TL;DR:** Operator question, and the right one: does the CV actually
break down on a saturated background if the electrode is nicely
contrasted against it? **No.** Measured on the CB run: the disc is
0.00 % saturated, detection runs at conf 0.98–0.99 at every level with a
monotonic area curve, and it is BETTER behaved than the CNT run shot the
same session. The gate stays, but for the honest reason, and its wording
has been corrected — it was claiming the measurement was worthless.

Observation → decision:

- **Where the saturation actually is.** Frame-wide 73.7 % is a
  misleading number. Localised against the fitted disc:

  | region | saturated | median level |
  |---|---|---|
  | inside the disc | **0.00 %** | 89 |
  | expansion annulus (1.0–1.7 r) | 60.07 % | 254 |
  | far background | 79.11 % | — |

  The electrode is nowhere near clipping. The boundary is a dark disc
  against a clipped-white surround — a ~165-level step, i.e. the
  easiest edge in the whole corpus to find, not the hardest.
- **Detection across the ramp, CB vs the CNT run from the same
  session.** CB: conf **0.98–0.99** at all five levels, area strictly
  monotonic 122 610 → 140 263 px, method `disc-fit` throughout. The CNT
  run: conf 0.86–0.96 falling to **0.74** at 8 kV, with non-monotonic
  dips at 7.2–7.4 kV. **The saturated run is the cleaner of the two.**
- **No measurable bloom bias.** The concern that highlight bloom would
  eat the dark disc's edge and shrink A₀: the baseline disc measures
  393 px, and the 1 kV frame (0.27 % saturated) implies 395 px from its
  detected area. **0.5 % apart** — no evidence of it.
- **So the earlier claim was wrong** and is retracted: "areas measured
  against a mostly-white baseline carry an uncertainty nothing in
  `SLDEA_MEASUREMENT.md` covers" is not supported by the data. It was
  reasoning from the frame-wide number instead of measuring where the
  saturation sat.
- **What IS wrong, and why the gate stays.** Two things, neither of them
  "detection fails":
  1. **Clipped pixels cannot be photometrically normalised.**
     `photometric_fit` can only scale what still varies; a clipped pixel
     is information that is gone.
  2. **The exposure was not pinned.** The CB baseline is 73.7 %
     saturated while its own ramp frames are **0.27 %** — the reference
     frame was shot at a different exposure from everything it is
     differenced against, and the affine fit is absorbing a ~0.67 gain
     to compensate. That is #193 caught in the act, and it is a real
     defect in the run's provenance even though the areas survived it.
- **Wording corrected in code.** `exposure_verdict`'s `clipped` message
  said "Difference imaging has nothing to work with; every area from
  this run would be measured against a white frame". Measured false on
  the very run that motivated it. It now says the accurate thing —
  clipped pixels can't be normalised, and a baseline exposed differently
  from the ramp frames is not a comparable reference. The pre-flight
  dialog likewise no longer implies detection will collapse. Thresholds
  unchanged: the gate still fires on the right run and on none of the 13
  healthy ones.

## A blown-out baseline is now a gate, and the cv2 camera path honours the exposure fields (2026-08-05)

**TL;DR:** The carbon-black run started from a baseline that is MEDIAN
255 — more than half the frame clipped pure white — and the app let it
through with a one-line hint. Every area a run reports is a difference
against that frame, so this is the optical twin of the scope-window
clipping #195 gates on, and it now gates the same way. Separately, the
tab's exposure/gain fields were silently ignored on ordinary webcams,
and the exposure lock was only re-stamped per grab on the Bayer path.

Observation → decision:

- **The warn tier was already right; there was no stop tier.** Measured
  across all 14 baselines held on 2026-08-05 the two populations do not
  overlap remotely: the 13 healthy runs sit at mean 128–190 with
  **0.12–3.62 %** of pixels ≥ 250; the CB validation run sits at mean
  235, median 255, **73.7 %**. The existing hint (`mean > 215 or
  sat > 8`) already fired on the CB run and on nothing else — it was
  just advisory text beside a Proceed button. → New
  `sldea_profile.exposure_verdict()` adds a **`clipped` tier** at
  `sat ≥ 20 %` or `mean ≥ 225`: 5.5× above the worst healthy baseline
  and 3.7× below the blown-out one. The pre-flight now demands a
  deliberate second confirmation defaulted to No, and **run.log records
  both the verdict and the override** — a run started from a white frame
  says so in its own log forever.
- **Why a gate rather than a louder hint.** A baseline that is mostly
  255 threw the signal away before the ramp started. No later tuning
  recovers it: CB detection collapsed to a 1930 px sliver against a true
  ~134 500 px and only came back by disabling the electrode mask, which
  is a workaround, not a fix. Thresholds are pinned against the measured
  corpus in `test_exposure_verdict_separates_the_real_corpus`, so they
  can be re-argued from data rather than from taste.
- **The cv2 path ignored the exposure fields entirely.** Both the run
  worker and the pre-flight applied `auto_exposure` /
  `exposure_time_absolute` / `gain` **only when `spec['kind'] ==
  'bayer'`**, and `oneshot_rgb`'s cv2 branch opened a fresh
  `VideoCapture` per grab with no control setting at all — so on an
  ordinary webcam the tab's numbers did nothing and the firmware chose
  the exposure afresh on every frame. → `resolve_camera` now carries the
  `/dev/videoN` path for cv2 devices too, both call sites gate on
  **having a device** rather than on the kind, and the cv2 grab
  re-stamps the locked controls exactly like the Bayer one.
- **Re-stamp per grab, not in advance** — worth writing down because the
  obvious fix is wrong. `apply_locked`'s own bench note says the DFK's
  firmware auto-gain **overrides a written value within ~0.5 s**, so a
  lock applied half a second before the shutter is a lock the firmware
  has time to walk back. The Bayer path had this right already ("user-
  locked knobs win on every grab"); the cv2 path now matches.
- **The run's camera lock is saved and restored.** `LOCKED_CONTROLS` is
  shared with the Webcam tab's Apply & Lock, so the runner snapshots it,
  overlays the run's four controls, and restores the operator's set in
  the `finally` block. A run must not silently redefine what the tab
  locked.
- **What this does NOT fix.** If the firmware ignores UVC manual control
  outright, none of this helps — that is **#193**, still the real answer
  for that camera. This stops the app *hiding* the problem: it applies
  the controls everywhere it should, re-applies them where the firmware
  actually wins, and refuses to start a run from a frame that has
  already lost the measurement.

## Correction: the watchdog's 0.5 s cadence is a gate, not a validated period; LIVE runs record a 0.56 s median tick, and the shortfall bar is 70 %, not 80 % (2026-10-08)

**TL;DR:** The telemetry sidecar entry below (2026-08-05) calls the
breakdown watchdog's 0.5 s monitor cadence "bench-validated", but 0.5 s
is only the gate: three LIVE runs with the watchdog armed recorded a
median tick of 0.56 s and gaps up to 1.45 s, and nobody has checked the
confirm streak against those numbers. The same entry says the shortfall
warning fires below 80 % of target, but the code uses 70 %. Wording
only; no value and no behavior changes (`#424`).

**Observation.**

- The 2026-08-05 entry says: "When the watchdog is armed the monitor
  cadence stays exactly 0.5 s: a logging feature does not get to re-time
  a bench-validated safety sampler (its confirm-streak semantics are tuned
  to that cadence)." The run loop's comment in `gui.py` said: "With the
  watchdog armed it stays exactly 0.5 s — its bench-validated sampling is
  NOT re-timed by a logging feature".
- The commit that wrote both (`6bd72c9`, 2026-08-05) says "the watchdog's
  0.5 s cadence is untouched", which was true. Its "Not bench-verified
  yet — smoke it on the next visit before trusting the file" is about
  `telemetry.csv`, not the cadence. No check then or since has validated
  the period.
- 0.5 s is a gate, not a period. The loop sleeps `SLDEA_POLL_S` = 0.1 s a
  pass and reads I_Out on the first pass where `el - last_mon >= mon_dt`,
  so a tick is never shorter than 0.5 s. It runs late by however long the
  pass that notices it takes, and a still's camera grab holds the loop.
  The code's own desk estimate, beside `TELEMETRY_SHORTFALL_FRAC`: "a
  0.5 s gate actually fires at 0.5-0.6 s, and every snapshot steals a
  tick for its camera grab". The gate and `SLDEA_POLL_S` are unchanged
  since `6bd72c9`.
- **The bench records the period.** At the default 2 Hz every tick writes
  one periodic `telemetry.csv` row stamped with the tick's own elapsed
  time, and run.log's `telemetry:` line gives the achieved rate and the
  longest gap. Three LIVE runs had the watchdog armed (`dev ≥100 µA for
  3s, baseline learned at 0 kV`) and telemetry at 2 Hz. The gaps below
  are recomputed from their periodic rows (copies pulled from the lab
  share on 2026-10-08):

  | Run | run.log `telemetry:` line | Ticks | Gap min / median / mean / max (s) | Gaps over 1 s | Stills |
  |---|---|---|---|---|---|
  | `SLDEA_20261001_151016` | 1.69 Hz, max gap 1.4 s | 347 | 0.500 / 0.555 / 0.592 / 1.433 | 22 | 26 |
  | operator run 13 (2026-10-05) | 1.65 Hz, max gap 1.4 s | 623 | 0.500 / 0.558 / 0.606 / 1.449 | 51 | 52 |
  | operator run 16 (2026-10-06, video) | 1.69 Hz, max gap 1.1 s | 136 | 0.501 / 0.556 / 0.591 / 1.101 | 2 | 14 |

  Every gap over 1 s has a still inside it. The one-shot runs show about
  one such gap per still; run 16 takes its stills off the video stream
  and shows two. LIVE runs at the same gate with the watchdog off agree:
  `13_backlight_2` 1.71 Hz with a max gap of 1.3 s (the figure `#369`
  quotes under §M as evidence on file), `13_backlight` 1.66 Hz,
  `SLDEA_20260806_151857` 1.78 Hz.
- **Until now the repo quoted no bench value.** The only measured tick
  figure in this log is a desk one, in the 2026-08-05 entry: "Measured:
  mean tick gap at a 3 s share 3.10 s → 0.73 s", against a simulated
  slow share.
- **Recorded is not validated.** Nobody has checked the confirm streak
  against these numbers. The streak counts seconds, not reads
  (`BreakdownWatchdog.update`): `_over_since` is the first over-trip
  read's time, and the trip is the first later read with
  `t - _over_since >= confirm_s` (3 s). So the trip comes at least 3.0 s
  after the first over-trip read and less than 3.0 s plus the gap that
  crosses the 3 s mark: under 4.45 s at the longest gap measured. At an
  exact 0.5 s it takes 3.0 / 0.5 + 1 = 7 reads. Replaying every tick of
  the three runs above as the start of a sustained over-trip current, the
  trip comes 3.01 to 4.27 s after the first over-trip read: after 7 reads
  in 667 of 1090 starts, 6 reads in 375 and 5 reads in 48 (fewer reads
  where a still's long gap falls inside the streak).
- **§N1 section B measures the read, not the period.** `#369` says: "Its
  section B times one I_Out read and an I+V pair." It prints the
  worst-case read as a share of the 0.5 s tick (`rate_verdict` in
  `bench/test_sldea_watchdog_probe.py`) and does not run the loop.
- The 2026-08-05 entry also says: "a run below 80 % of target says so
  explicitly". The same commit set `TELEMETRY_SHORTFALL_FRAC = 0.7`, with
  the comment "Only a real inability to keep up should raise a warning,
  so the bar is 70% of target, not 80%." §M's pass bar, 1.4 Hz, is 70 %
  of 2 Hz. No other document states 80 % (searched: README, BENCH_TEST,
  SLDEA_MEASUREMENT, the quickstart, CHANGELOG and the manual sources).

**Decision.**

- Quote 0.5 s as the watchdog's monitor gate, the cadence its confirm
  streak was designed around. Quote the bench period as recorded, from
  the three runs above: median tick 0.56 s, mean 0.59 to 0.61 s, longest
  gap 1.45 s, 1.65 to 1.69 Hz. Call neither one validated: whether a 3 s
  streak that trips 3.0 to 4.3 s in, after 5 to 7 reads, is the right
  rule has not been decided. Telemetry still does not re-time the gate.
- §N1 section B in `#369` stays open for what it measures: the cost of a
  read and the headroom for polling faster than 2 Hz. The period needs no
  new check; every LIVE run with telemetry at 2 Hz records it in its
  `telemetry:` line.
- The telemetry shortfall warning fires below 70 % of the target rate
  (`TELEMETRY_SHORTFALL_FRAC`), 1.4 Hz at the default 2 Hz. Read the
  80 % in the 2026-08-05 entry as 70 %.
- The run loop's comment in `gui.py` now says this. The 2026-08-05 entry
  stays as written, because this log is append-only.

## Live telemetry sidecar — the watchdog's 2 Hz samples are written down (2026-08-05)

**TL;DR:** Every live run has been measuring the Trek current twice a
second and throwing all of it away, so a breakdown could only ever be
dated to the frame it happened to land next to. Those samples now go
into `telemetry.csv` beside `data.csv`, with a kV read at ≤1 Hz on top.
`data.csv` and every reader of it are untouched. This is #189's
increment (2) and it implements #157. **Desk work: tested against a
fake scope, NOT bench-verified** — the first live run smoke-tests it,
and until then nothing depends on the file.

Observation → decision:

- **The samples already existed.** The run loop reads I_Out at ~2 Hz for
  the breakdown watchdog and hands the value to `watchdog.update()`,
  which returns a bool; the reading itself is dropped on the floor. A
  40-step run therefore recorded ~80 electrical points (two per landing)
  over an hour, and the 07-23 233451 staircase — a −207 µA excursion —
  had to be reconstructed from frames. → The samples are appended to a
  SIDECAR file. Separate file, not new `data.csv` columns: `data.csv` is
  one row per frame and every consumer (`load_run`, Edge Review, the
  tuner, `sldea_diag`, `sldea_plot`) assumes that. `sldea_edge.run_csv`
  matches `^data(\d*)\.csv$`, so the sidecar can never be mistaken for
  the run CSV — pinned by a test.
- **One scope read per tick, not two.** Telemetry rides the watchdog's
  existing read rather than taking its own. When the watchdog is armed
  the monitor cadence stays exactly 0.5 s: a logging feature does not
  get to re-time a bench-validated safety sampler (its confirm-streak
  semantics are tuned to that cadence). Telemetry decimates off the
  tick, so the current rows are literally free. The rate is capped at
  **2 Hz** — anything faster is new instrument duty cycle inside the
  live loop, which is a bench decision, not a desk one.
- **kV is not free, so it is sub-sampled.** A V_Out read is a second
  `MEASUREMENT:IMMED` triple under the instrument lock (the lock is held
  across TYPE/SOURCE/VALUE? because the scope's measurement state is
  global). It is taken at most every 1 s; `nominal_kV` — the exact
  commanded voltage, free from `p.kv_at(t)` — is on every row, so the
  intermediate rows are not blind, they are just not independently
  measured.
- **A blank cell must say why it is blank.** Each row carries
  `i_status` / `v_status`: `ok`, `offscreen` (the Tek 9.9E37 sentinel —
  clipped off the visible window), `invalid` (unparseable reply),
  `error` (the read raised) or `skipped` (not sampled this row). The
  whole 07-29 `measured_kV` dropout investigation (#159) was ambiguous
  precisely because an empty cell recorded no reason. Unreadable
  samples still get a ROW — the gap in the record is the evidence that
  monitoring was lost, and silently omitting it is the same bug in a
  new place.
- **Telemetry is a record, not a safety device, and the code says so in
  that order.** In a tick the watchdog decides FIRST and the telemetry
  row is written after, so a trip is never delayed by a logging
  round-trip; on trip, an event row is written from the very reading
  that tripped (the frame capture that follows takes hundreds of ms and
  a fresh read, so its row is a different, later instant). The writer
  never raises into the run loop — a full disk or a yanked USB stick
  sets a flag, logs once and stops the file; it does not touch the ramp
  or the abort. The file closes AFTER the SG is zeroed.
- **Same sign convention as `data.csv`.** Values are Trek-polarity
  corrected on both monitors (D5 2026-08-04), so the dense trace and the
  snapshot rows are directly comparable. Note the watchdog itself still
  decides on the RAW reading — its rule is deviation/absolute, so
  polarity cannot change a verdict, but the two numbers are written from
  the same sample and would differ in sign on an inverted run.
- **The achieved rate is reported, not assumed.** The run log ends with
  `telemetry: N samples, X.XX Hz achieved (target 2), max gap …`, and a
  run below 80 % of target says so explicitly — a sparse file must not
  be readable as quiet current. #157's acceptance asked for exactly
  this.
- **Snapshots are marked in the stream.** Each capture writes an event
  row (no extra scope traffic — it reuses the readings it just took)
  naming the frame file, so the dense trace lines up with the frames
  without matching on timestamps.

**Adversarial-review hardening (HV-safety path, per `CLAUDE.md`).** Two
review rounds; six real defects, each fixed with a test. The first three
came from the design/impact pass:

- **A stalled flush would have made the ramp-down wait on the file
  system.** The loop that writes telemetry is the same loop that services
  ■ Abort, and the bench's default output directory is a network share
  (`sldea_edge` already carries a "NAS hiccup mid-write" comment). Going
  from one flush per snapshot to two a second raised that exposure ~100×.
  → Each write is timed and a slow directory drops to periodic flushing.
- **A failed log kept the scope busy for nobody.** With the watchdog off,
  the tick fired on `tel is not None` — so after the file gave up, the
  run still spent three locked round-trips every tick, contending with
  the Data Logging tab. → The gate checks `not tel.failed`.
- **Event-row times were skewed by the camera grab.** A snapshot's row
  used the tick that scheduled it while its timestamp came from after a
  multi-hundred-ms frame capture. → `t_s` is now measured at the scope
  read itself, so the dense trace and the frames line up on either key.

The second round (five lenses, every finding independently refuted or
confirmed — 4 of 20 survived) found three more, all confirmed by
measurement against the real runner, not by reading:

- **The slow-share throttle was inert in exactly the regime it exists
  for.** A fixed 1 s flush window has already expired by the time the
  next row arrives if a single write costs ≥1 s, so every row flushed
  anyway and the monitor tick tracked the share 1:1 — 0.5 s → 3.0 s at a
  3 s/flush share, which stretches a watchdog trip from ~3 s to up to 6 s
  of sustained overcurrent at 10 kV. → The window is sized to CLEAR the
  worst write seen (`flush_period_s()`, 4× `max_write_s`), and the run
  log reports the window actually in force instead of a constant it was
  not honouring. Measured: mean tick gap at a 3 s share 3.10 s → 0.73 s.
- **The breakdown path blocked on two writes with the HV still up.** The
  trip row and the capture row were both flushed between "ramping to 0"
  and the SG actually reaching 0 V: +0.6 s / +2.0 s / +4.0 s of arcing at
  0.6 / 1.0 / 2.0 s per flush, which can outlive the ~3 s the app-close
  path allows the worker before it cuts outputs itself. → `hold_flush` is
  set the moment the trip fires: the rows are still written (they are the
  record) but nothing waits on the file system until `close()`, which
  runs after the SG is zeroed. Marginal delay measured back to ~0.
- **A snapshot row could claim `v_status=ok` beside a blank
  `measured_kV`.** The two `measure_raw` calls are separate lock
  acquisitions; a link that answered V_Out and then timed out on I_Out
  fell into the shared handler, which discarded the good kV while `vst`
  kept saying `ok` — a positive denial that anything was wrong with the
  channel whose cell was empty, i.e. the exact #159 ambiguity this column
  was added to end. → Each reading is converted straight after its own
  read. `data.csv` gets the kV that really arrived, too.

**Honest limit, stated rather than fixed:** the throttle bounds the flush
DUTY CYCLE, not the worst single stall — one unlucky flush still parks
the run thread for its full duration. A hard bound on ■ Abort latency
needs the write off that thread entirely (a queue drained after the SG is
zeroed). Follow-up, not this change. Note also that "the file closes
after the SG is zeroed" covers `close()`; the per-row writes are handled
by `hold_flush` above.

**Two calls Anatol made on the PR (2026-08-05), settled — do not
re-litigate:**

- **The rate control stays in Hz.** Every other periodic control in the
  app is an interval in seconds (`Sample Interval (s):`, `--interval`),
  so this one breaks that pattern; #157 is phrased in Hz and the rate is
  the thing being reasoned about here, so Hz wins. The tooltip gives the
  seconds equivalent for the kV sub-rate.
- **Telemetry stays ON for dry runs.** It needs only the scope, not HV,
  so **dry runs now take scope readings between snapshots where they took
  none before** — deliberate: it makes a dry run the natural smoke test
  for this feature, and lets the rig be checked before the Trek is
  energized.

**Impact on past data: none.** No run in the 13-run batch has telemetry
and none ever will; nothing in the analysis chain reads the file, so no
verdict, area, scale or breakdown flag can move because of it. A run
captured with the box unticked is complete without it.

**Terminology collision, for whoever greps.** "Telemetry" now names this
file. `sldea_plot.py`'s caption already uses the word loosely for
measured_kV coverage — unrelated.

**What this does NOT fix.** The sampling is still 2 Hz MEAN, so a
ms-scale arc still falls between samples and is still averaged away when
it does land on one. That is the rest of #189 — increment (1)
MEAN→MAXIMUM/PK2PK, then (3) trigger-armed single-shot capture and (4)
post-trip `get_waveform()` forensics — all of which touch new SCPI
paths and are therefore bench-first. Note what this does **not**
supersede in the 2026-08-04 "Deferred to #189" list: the polling half of
#157 is shipped, but continuous `CURVE?` I(t) logging between landings,
MEAS-slot fast polling and Hi-Res acquisition all stay deferred and
still need SCPI verification on the real MSO24. One more follow-up the
review surfaced: a scope left in STOP (Scope tab ■) freezes MEAN, and telemetry
would faithfully record a plausible flat trace for the whole run.
Detecting that needs an `ACQUIRE:STATE?` query — a new SCPI path, so
bench-first, not squeezed in here.

**Verification:** `python tests/test_sldea_telemetry.py` — 27 tests: 22
on the writer (schedule, statuses, slow-disk degrade including a write
slower than its own flush window, `hold_flush`, ASCII clamping, garbage
input, failure latching, rate maths) and 5 that drive the REAL
`_sldea_worker` against a fake scope — a breakdown trip and a half-dead
link among them.

## Edge-suite audit round: 28 double-confirmed defects fixed — save/reprocess path made honest (2026-08-05)

**TL;DR:** The 2026-08-05 audit (67 subagents, every finding verified
twice independently) found the analysis math sound but 28 real defects
in the save/reprocess path and around the new scale gate — three
critical. All are fixed on the scale-gate branch with a regression test
each: one scale per save (a partial re-review can no longer write two
anchors into one mm² column), unreadable frames refuse instead of
fabricating "no change", run switching is locked during detection, and
breakdown branding now retracts as well as brands. Suite: 26/30 Windows
baseline, all SLDEA suites green (131 SLDEA tests, +25 new).

Observation → decision, in audit priority order:

- **[critical] Partial re-save mixed two absolute scales in one
  column.** `apply_results` left not-re-reviewed rows untouched; under
  the per-session manual anchor, Save then wrote the new anchor's mm²
  on reviewed rows next to the old anchor's on the rest — a 56.1%
  artificial step on the real-data repro, invisible to breakdown_flags
  and sldea_plot (both read px). → One scale per save: unreviewed rows
  keep their px measurement and their mm²/diam are RE-DERIVED from px
  at this save's scale; a bug-era mm² with no px is blanked, never kept
  on an unknowable anchor. The Save dialog now says "kept, re-scaled"
  instead of the false "left blank".
- **[critical] Unreadable frames laundered into measurement verdicts.**
  A missing/0-byte/undecodable frame became `cands=[]`, auto-rejected
  as "no change vs baseline (auto)", never entered the review queue,
  drew a silently blank card, and Save blanked previously saved values
  into "rejected (no reliable edge)" — a physical claim about a file
  that was never opened (155425 row 48 sits in exactly this state).
  → Unreadable frames are a distinct state end to end: counted
  separately, kept in the review queue, card shows FRAME UNREADABLE
  with the filename, saved values survive (re-scaled), and the note
  says "frame unreadable — kept, not re-measured".
- **[critical] No baseline ⇒ refuse, don't fabricate.** With the
  baseline unreadable, `prepared_diff`'s fallback thresholded the raw
  photograph; every honest channel refused and the Otsu tiers
  auto-accepted the ROI *background* at conf 0.85–0.90 — 2.74× the true
  area under a perfectly good manual anchor. → `candidates()` returns
  nothing without a baseline, and both GUI detect paths refuse with an
  explicit dialog. The tuner refuses the same way instead of silently
  promoting the mid-run panel to baseline (`panels[0]` was positional).
- **[critical] Detect-in-flight run switch cross-contaminated runs.**
  The Run combobox and Browse… stayed live during a multi-minute
  detect; the stale worker/poll chain refilled `cands_all`, `base_ref`
  and the Save button AFTER `_pick_run`'s reset — run A's px areas
  through run B's anchor. → Run switching is disabled while a worker
  runs; every worker binds its inputs at start and tags output with a
  generation token that `_poll_detect` enforces; `_base_ref_pending`
  resets on every switch and detect.
- **Scale-gate lockout via setup.txt encoding.** `_diam_recorded` read
  setup.txt with the locale codec and caught only OSError; one
  hand-annotated non-ASCII byte raised UnicodeDecodeError mid-dialog-
  build, publishing a half-built singleton that made every later Detect
  lift a dead window and return — silently, forever. → Read hardened
  (utf-8/replace, like load_settings), and `_calibrate_scale` is fail-
  closed: the singleton handle publishes only when fully built, and a
  try/finally destroys the window and clears the handle on any raise.
  `save_settings` and `load_run` got the same encoding treatment
  (write_back and the label sidecar write UTF-8; load_run decodes
  utf-8-sig exactly like sldea_plot).
- **Breakdown branding now retracts, heals, and orders correctly.**
  (a) `frame_file` was rewritten to a `_BREAKDOWN` name even when the
  file was missing everywhere — a permanently dangling link (155425
  row 48; the row auto-blanked on every later save). (b) The CSV-
  branded/disk-unbranded state short-circuited before any disk check —
  unrepairable in either direction. (c) Retracted flags left files,
  links and 'post-breakdown' notes branded forever (P3_5's 35 falsely
  branded frames). (d) Save renamed frames BEFORE the CSV commit, so a
  failed write left renamed frames, a stale CSV and a dialog promising
  a .bak that was never made. → `mark_breakdown_files` is split into
  plan (rows) + execute (disk) and made symmetric: rows outside the
  branded zone are UN-branded (files, links, notes — including rows
  never re-reviewed), `frame_file` only ever points at a name that
  exists (or is about to), and both mismatch directions self-heal on
  the next save. save() now commits data.csv (backup + atomic) before
  any rename; a write failure leaves the run byte-identical with zero
  files renamed. **155425 row 48 heals itself on its next save** (the
  flag is terminal-confirmed, so the plain file on disk is renamed
  forward to match the CSV).
- **The manual anchor is now recorded, reusable, and checkable.** The
  mandatory 📏 anchor was a pair of clicks recorded nowhere — two
  sessions produced different absolute mm² from identical inputs with
  byte-identical files, and manual- vs auto-anchored runs were
  indistinguishable. → Save writes a scale-anchor block into setup.txt
  (diam_px, mm/px, anchor frame, auto cross-check, user, timestamp;
  atomic, coexists with the settings section). The 📏 dialog shows the
  recorded anchor and reuses it with P; it also states the click
  convention (ink-edge HALF-HEIGHT, matching the machine) and is now
  zoomable (wheel/pan/F) instead of a fixed 0.41× preview. The
  cross-check got a second tier: status-line ⚠ above 1% diameter (the
  budget), modal above 3%. The diagnostic and tuner read the recorded
  anchor and report Edge Review's actual saved scale (the diag verdict
  no longer claims "px→mm is anchored on the resting disc", which
  stopped being true the day the gate landed); sldea_plot warns when a
  multi-run figure mixes recorded-anchor and pre-gate runs.
- **Hand-traced wrinkle_idx measured like the machine's.** The trace
  path computed the wrinkle index on the RAW frame; |Laplacian| is
  linear in gain, so traced rows carried the correct value × the run's
  photometric gain (20–30% off on the P3 campaign, sign varies) in the
  same column as normalized machine values — P3_5's traced wash-out
  rows lost their wrinkle-mode onset annotation to it. → New
  `se.wrinkle_index` measures on the normalized frame exactly as
  `candidates()` does; the GUI uses it. An accepted result carrying no
  wrinkle (e.g. 'resting') now blanks a stale wrinkle_idx instead of
  keeping the previous pass's. **Follow-up for the operator round:
  traced rows of the 07-28/07-29 runs carry the raw-frame values on
  disk; they recompute on the next re-review of those runs.**
- **norm_bg no longer dies at roi_frac 1.0.** The border-band widths
  gated ALL photometric normalization; at the tuner slider's own
  maximum both are 0, silently disabling the affine fit — the residual
  pedestal auto-accepted a 5.3× outline. Only the legacy scalar needs
  the band; mode 2 runs at any roi_frac. The tuner also no longer
  silently upgrades a legacy norm_bg:1 run to 2 at open (the checkbox
  preserves the run's own mode), so "a run tuned under it reprocesses
  identically" holds again.
- **Power mode measures the device, not the instrument.** `power_mW`
  was |kV × raw µA|: on the −16 µA-idle era that is ~100% instrument
  zero × the voltage axis (158.7 "mW" at 10 kV for ~0.3 real), and it
  rank-inverted real dissipation. → Power now uses the run-median-
  corrected current (same rule as breakdown_flags), labeled as such;
  runs with <5 parseable µA rows keep the raw product and the caption
  says so.
- **Absolute mm² never blends edge conventions.** The per-level mean
  averaged an outer-toe hand trace with a half-height machine area
  (+5.2–5.7% definitional gap) into a number belonging to neither, then
  captioned it "outer toe ±1%" — 11 levels across 6 of 13 real runs.
  → A mixed level's mean uses the machine member(s) only and plots
  filled; the tidy CSV gained a `convention` column; the diag's `tex`
  column and wrinkle-map panel now show the DETECTOR's regularized,
  foil-neutralized ratio (the map `wrinkle_ratio` actually cuts) rather
  than a raw quotient reading up to 30% higher off the electrode
  strips.
- **GUI truthfulness:** Advanced… Apply now recomputes flags/advisories
  immediately for post-processing knobs (Save could rename frames on
  thresholds the operator had just changed away from) and, for
  detection knobs, invalidates the pass after an explicit confirm.
  Re-tracing an already-accepted frame no longer impersonates
  acceptance: the info line, radio D and the card all mark the staged
  polygon as NOT committed until Enter commits it.
- **Test gaps the mutation pass exposed, closed:** the gate's per-run
  re-arm (deleting the reset left everything green), tmp+os.replace
  atomicity in all three writers (write_back / save_settings /
  append_label), the save-order fault injection, the 07-23-era
  14-column save round-trip (write_back now also self-heals unknown
  columns in front of 'notes' so a non-GUI caller cannot crash
  mid-save), and detect-state clearing. Suite baseline is **26/30**
  (PROJECT_HANDOFF updated; was stated 25/29 since #199 added the
  30th suite).

A second adversarial review pass over the fix diff itself (same day)
found 12 more issues, all folded in before the PR opened. The two that
mattered: the un-branding heal was one-directional (a CSV-plain/
disk-branded orphan — mintable by an interrupted retraction save — had
no repair path, contradicting the code's own "self-heals in either
direction"), and Advanced… Apply during an in-flight detect could let
the still-streaming worker resurrect a just-invalidated pass with
old-settings candidates (the settings dialog now refuses while a worker
runs, and the review keys are inert during detection too). Also fixed:
a processing crash is no longer misreported as a missing file (the
not-measured reason is tracked per row), an `inf` px cell no longer
aborts the whole save, data.csv is written utf-8-sig so Excel renders
it, the rename plan never clobbers when both name twins exist, a
P-reused anchor keeps its own provenance, the Save dialog announces
un-brand renames, and the mid-detect regression test was de-vacuumed
(the two fixture runs now differ in size so stale application is
observable).

Refuted by the audit's verifiers, for the record: the area-collapse
corroboration accepting advisory current events is DESIGN (decision-
logged 2026-08-04, test-pinned), and the "operators click the outer toe
when calibrating" premise did not survive contact with the project's own
repeatability data.

## Scale gate: manual calibration required per run; it now really overrides (2026-08-05)

**TL;DR:** Edge Review's px→mm anchor is now clicked by hand on every
run — Detect diverts to 📏 Calibrate until it is, Save hard-blocks
without it, and the anchor resets on run switch. This also fixes a real
bug: the manual calibration used to be silently IGNORED at Save whenever
the baseline row had an accepted result.

Observation → decision (Anatol flagged the unverified anchor as a major
issue: camera zoom moves between runs and nothing forced a human to
check the scale):

- **Bug found while implementing:** `mm_per_px`'s preference order put
  the baseline-row accepted result ahead of `baseline_ref`, so in the
  normal case (baseline disc detected and accepted) an operator's 📏
  clicks never reached the saved mm² — while the status line claimed
  "used at Save". → Preference revised: a `manual-calibration` ref now
  outranks everything; automatic refs keep the old order. Pinned by
  `test_mm_per_px_manual_calibration_overrides_baseline_row`.
- **Gate:** Detect and Save both require `manual_ref` for the CURRENT
  run (`_pick_run` resets it, so the gate re-arms per run). Detect
  chains automatically after the two clicks; `--auto` (SLDEA tab "auto
  process") opens the calibrate dialog on launch and proceeds the same
  way. `detect_all_sync` (tests/headless) stays ungated by design.
- **Auto disc fit demoted to cross-check:** after detection, the fitted
  baseline disc is compared against the manual anchor; >3% diameter
  disagreement raises a warning dialog (bad clicks, moved optics, or a
  wrong-feature fit) — the manual anchor is still what Save uses.
- **Diameter provenance:** the gate dialog warns when the run's
  setup.txt lacks the capture-side `DEA nominal diameter:` line (the
  SLDEA tab's "DEA diam (mm)" field writes it per run — that half of
  the loop already existed), so a default-16 assumption is never silent.
- **Hardened by the adversarial review pass (same day):** (1) an
  unreadable baseline PNG (0-byte/truncated — the disk-full failure
  mode) used to crash the gate as a stderr-only traceback and
  permanently lock the run; the gate now falls back to the next
  readable frame (flagged non-baseline in the dialog: only calibrate
  there if the disc is visibly at rest) and shows an error dialog when
  nothing is readable. (2) `_pick_run` now resets ALL review state
  BEFORE anything that can raise — an exception mid-load (e.g. an
  undecodable setup.txt; `load_settings` also hardened to utf-8/replace)
  could pair the new run with the previous run's manual anchor, results
  and live Save button. (3) The gate dialog is a singleton like
  Advanced… (#176): review keys pierce the pointer-only grab, and a
  stacked second dialog could chain two detect workers onto one queue.
  (4) The user-manual source no longer claims --auto "starts detection
  immediately".
- Impact on past data: none retroactively — but note the whole reviewed
  batch was anchored by the automatic disc fit (resting = π·8² exactly
  everywhere says it anchored correctly); the batch control round
  remains the independent check for absolute mm².

## Cross-run plot tool ships — breakdown marks recompute, never trust brands (2026-08-05)

**TL;DR:** `sldea_plot.py` (#199) now draws the campaign's cross-run
figures (area + A/A₀ panels, pre/post view, current/power modes, 300 dpi
PNG + tidy CSV). Its breakdown X marks are RECOMPUTED from the saved
current trace at plot time; saved `*_BREAKDOWN` brands are never trusted
and no row is ever dropped for a breakdown note.

Observation → decision, from the 13-run batch:

- **Saved breakdown branding is not ground truth.** P3_5 carries 35
  stale-branded frames + `post-breakdown` notes from the old area-jump
  heuristic (current flat the whole time); the two real raw breakdown
  runs (233451, 152205) carry NO branding at all; 155425's single real
  terminal event is branded but its frames/-vs-CSV names disagree.
  → The tool calls `sldea_edge.breakdown_flags` on the saved CSV (same
  code path as Save, 2026-08-05 semantics) for its X marks; a saved
  brand the recompute does not confirm prints a stale-brand warning and
  gets no mark. Saved brands are still exported in the tidy CSV
  (`saved_breakdown_brand` column) so nothing is hidden.
- **Filtering on breakdown notes is forbidden** (would silently discard
  half of P3_5) → every row of every run is plotted and exported;
  breakdown/advisory only ever ADD marks.
- **Band semantics** follow `SLDEA_MEASUREMENT.md` §1.1: ±2 % on
  machine (half-height) stretches, ±1 % on hand-traced (outer-toe)
  stretches, open markers = traced, captions state the convention. The
  X axis is nominal kV (measured_kV telemetry is incomplete on every
  run in the batch). Areas predating the 2026-07-28 scale fix are
  excluded unless the baseline matches the nominal disc
  (`--allow-suspect-scale` overrides).
- **Validated against the batch ground truth:** recompute confirms
  233451 rows 56–68 (−207 µA staircase), 152205 rows 45–48, 155425's
  terminal row 48; demotes 104531 (−153 µA) and P3_7 (−64 µA) to
  advisory; and flags P3_5's brand as stale. Matches the 2026-08-04
  ground-truth table on every run.

## Breakdown detection rebuilt on current deviation (2026-08-04)

Triggered by the 2026-08-04 upload batch (13 runs, both campaigns).
Observations, each from the real CSVs:

- **P3_5 false positive.** `breakdown? area collapsed 36%` at 5.75 kV
  renamed 35 healthy frames `_BREAKDOWN` while the measured current
  never left ±11 µA of its baseline — the "collapse" was the
  manual-trace → disc-fit method switch at the wrinkle transition, not
  physics (all three observed collapses carry a `pair mismatch` note).
- **233451 is a real breakdown the tools half-missed.** A −207 µA
  staircase (−5 → −27 → −62 → −123 → −208 µA, 13 rows ≥ 20 µA of
  deviation over ~78 s, then recovery — sample burned open), yet the
  LIVE watchdog never fired and the post-hoc `abs(ua) > 50` rule flags
  it late because…
- **…every 07-29 run sits on a stiff −16 µA I_Out offset** (present at
  the 0 kV baseline row; instrument, not physics). The absolute 50 µA
  rule was really 34 µA more-negative / 66 µA positive depending on
  campaign polarity.
- **104531 / P3_7 self-clearing transients.** Single rows at −153 /
  −64 µA, fully recovered by the next sample, runs healthy to 10 kV.
  Magnitude alone cannot confirm: any tier that keeps 155425's
  terminal −57 µA also fires on these. Recovery/persistence is the
  signal.
- **The 4.25 kV clipping mechanism (#159 confirmed).** All three 07-29
  runs blanked `measured_kV` from row 34 (4.25 kV) with the pre-run
  monitor check PASSING: CH2 at 1 V/div / position 0 gives span
  8 V ≥ 6 V but a visible window of ±4 V — the check never queried
  POSITION/OFFSET, and nothing persisted the scope state to prove it.

Decisions (observation → decision, all shipped this session):

| Decision | Why | Evidence |
|---|---|---|
| Post-hoc current rule = deviation from the run's median (`breakdown_dev_ua`, 20 µA), CONFIRMED only on 2 adjacent event rows or a terminal event; single recovered spike → advisory `transient discharge?` note, no renames | Absolute µA is offset- and polarity-dependent; persistence/recovery separates the corpus perfectly (true events sustain 26.5–208 µA dev, false ≤ 14.6, transients 48–137 recover) | Ground-truth table 2026-08-04; every value in (14.6, 26.5) works, 20 splits it |
| A blank-µA row between two event rows BREAKS "consecutive" | At ~30 s/row there is no evidence the excursion spanned the gap — conservative | test_breakdown_blank_row_breaks_consecutiveness |
| Area collapse alone is demoted to advisory `collapse? … (no current signature)`; it confirms only with a ≥ dev event at the same kV level | All three observed collapses were detector-mode artifacts with flat current; collapse corroborated zero real breakdowns in this corpus | P3_5 36% / DOT_P3_1 34% / P3_6 27%, all with `pair mismatch` |
| `breakdown_ua` (50 µA absolute) survives ONLY as the fallback when < 5 parseable µA rows exist (no median) | Dry runs and sparse logs still need a rule; legacy behaviour preserved there | test_breakdown_flags_current_and_collapse (repinned as the fallback test) |
| `breakdown_flags` returns (confirmed, advisory); only confirmed reaches `mark_breakdown_files` | One advisory must never brand the rest of a run `post-breakdown` | The P3_5 35-frame rename |
| Live watchdog trips on deviation from a baseline median learned at 0 kV (~8 reads before the ramp); no baseline → absolute, exactly as before | Same −16 µA offset argument at 2 Hz; dry runs/tests unchanged | test_watchdog_baseline_makes_the_trip_deviation_based |
| `TekMSO24.measure_raw` distinguishes the 9.9E37 sentinel (`offscreen`) from parse failure; an OFFSCREEN current is an over-trip watchdog sample, an OFFSCREEN V_Out is a per-row note + one log line, numeric columns stay blank | A clipping current is a huge current, not a missing one — the old path made the watchdog go blind precisely at the event | test_watchdog_offscreen_counts_as_over_trip |
| `monitor_problems` computes the actual visible window from SCALE+POSITION+OFFSET; unverifiable channels are logged, not silently passed | The exact 07-29 hole: span check passed while the top of screen sat at 4 V for a 6 kV run | test_monitor_window_math_catches_the_2026_07_29_clipping |
| SCALE/POSITION/OFFSET/EXTATTEN are read back after the check (post-auto-fix) into `setup.txt` + the run log | The row-34 investigation was ambiguous only because no run recorded its scope state | `--- Scope vertical (read back at run start) ---` section |
| `_sldea_log` persists to `<run>/run.log` (buffered until the run dir exists), including the monitor-dialog outcome and the watchdog-BLIND alarm | Those alarms only lived in the Tk widget and died with the session | D4; run.log |
| `vsign` now applies to `measured_uA` too (the Trek inverts both monitors) | Provenance hygiene — detection is deviation/abs-based, so no verdict ever depended on it, but the logged sign was wrong on inverted-Trek runs | D5; `_sldea_capture` comment |

Ground-truth validation (read-only, run after the suite):
233451 confirmed (onset 5.6 kV region), 152205 + 155425 confirmed
(terminal), P3_5 advisory-only (zero renames), P3_6 clean/advisory,
104531 + P3_7 advisory-only, DOT_P3_1 not confirmed.

Adversarial-review hardening (same session, two reviews deduped):
the monitor window check and fix plan are polarity-aware (`v_sign`:
with "Trek inverts" V_Out swings 0..−need, so the plan writes V
position +3 instead of −3); the I_Out window must contain the full
±i_need swing and the plan centres it (I position 0, scale sized for
2·i_need — the old shared −3 left one division below 0 V for an
excursion that is always negative); the learned watchdog baseline
settles 0.5 s + 2 discarded reads and is REFUSED beyond
min(30, trip/2) µA (`credible_baseline_ua` — a large "rest level" at
0 kV is a standing fault current, and the absolute fallback then
trips on it, correctly); the trip alarm reports "I=OFF-SCREEN
(clipping)" when the tripping streak was the sentinel rather than a
stale readable number (`last_offscreen`); the snap status line formats
kV and µA independently ('?' for None — an off-screen I beside a fine
V is expected-by-design and used to TypeError the snapshot loop); a
confirmed `breakdown_flags` row drops its own superseded advisories;
the run.log prelog is disarmed on every early sldea_run exit and all
buffer access is under one lock (the flush→swap raced appends).

**Deferred to #189 (bench session required — do not ship untested
instrument paths):** MEAS-slot fast polling (1 query/sample instead of
the 3-command IMMED triple + scope-side MAX/MIN/STDEV between polls),
Hi-Res acquisition (fixes the 12.5 µA/LSB quantization at 2 V/div),
scope-side single-shot current trigger (hardware-latency detection +
a µs-resolution CURVE? record of the arc), continuous CURVE? I(t)
logging between landings (#157). All need SCPI verification on the
real MSO24 first.

## THE NEXT TASKS: operator work (agent-assisted)

In order of value:

1. **Cross-campaign definitional-offset check (~15 min tracing).**
   The +5.2–5.7% human-over-machine edge-definition offset is
   measured on P3 only. Repeat the 4-control protocol on one 07-23
   run — suggest `SLDEA_20260723_152205` (cleanest low ramp, review
   1/40 below 5.2 kV): trace ~2 `resting` and ~2 mid-ramp `disc-fit`
   auto-accepted frames below ~5 kV. Agent playbook: launch Edge
   Review on the REAL run (labels are the point — trace, Done, arrow
   on; no Enter needed on auto-accepted controls, no Save), then
   compute per-label trace-vs-machine deltas (the round-4 scripts'
   pattern) and compare to +5.2–5.7%. Verdict updates
   `SLDEA_MEASUREMENT.md` §2.3/§2.5 and this file: stable → the
   offset is an operator/edge constant and the budget generalizes;
   different → it is scene/optics-dependent, quote it per campaign.
2. **Declare the edge convention (a sentence, not a measurement).**
   The one remaining choice for any publication quoting absolute mm²:
   half-height (the machine's, audited) or outer toe (the eye's,
   +5.5%). When Anatol declares it, record a decision-log row here
   and the convention line in `SLDEA_MEASUREMENT.md` §1.3 — after
   that, absolute mm² is a clean ±1–2%.
3. **Spot-read the post-refit review queues.** Regenerate diagnostics
   (`python sldea_diag.py <run> --out <scratch>` — ALWAYS `--out`)
   and read the contact sheets, especially the 1.5–3 kV band where
   bias-tripped resting frames now auto-accept as refit boundaries —
   eyes on a few of those confirms the refit on frames no label
   covers.
4. **Upstream instrumentation** — this framing is superseded: all three
   turned out to be this codebase's GUI after all. #158 shipped in #195
   (post-hoc step-change detection, CLOSED); #157 shipped 2026-08-05 as
   the telemetry sidecar (entry at the top, bench smoke pending); #159's
   pre-run window check shipped in #195 with the live verify still owed.
   See "Related issues" at the bottom.

If new GUI reports arrive, work them the way #171–#179 were worked:
file the issue, fix display-only, never touch accept semantics or
`sldea_edge.py` from a GUI task.

How to work: branch from `main`; python is
`C:\ProgramData\anaconda3\python.exe` on the analysis PC (the PATH
python has no cv2). Launching Edge Review for the operator: run
`sldea_edge_gui.py <run-dir> --auto` detached with that python. The
REAL runs are correct targets when labeling is the goal — operator
traces through the GUI are the ground truth. What stays forbidden:
calling `_trace_staged`/`append_label` programmatically against a
real run, using the GUI Save path on real data without the operator
asking, and committing run data or outputs. For code work: extend
`tests/test_sldea_edge_gui.py` (Tk tests skip cleanly without a
display; `_fake_run` builds a synthetic run) and verify with the five
sldea suites + `run_tests.py` (25/29 is the clean baseline — the four
failures are documented environmental ones).

## The review-card fixes #178/#179 (2026-07-31) — DONE

Both display-only, in `sldea_edge_gui.py`; accept semantics, the
candidate-D flow and `sldea_edge.py` untouched.

- **#178 — the card fills the preview area.** `_render_card` takes
  `view=(w, h)` (default: the live canvas size) and contain-fits the
  frame via the pure `card_geometry` helper — `scale = min(vw/img_w,
  vh/img_h)` capped at `MAX_UPSCALE` (2x native) — and `_draw` centers
  the card ON the canvas instead of resizing the canvas to the card.
  The canvas's `<Configure>` is tracked with a 120 ms `after` debounce
  (the event streams during a drag-resize) and re-renders once per
  settle; the detect banner spans the live size too. The #173 outline
  widths and `TAG_PX` letter tags stay in VIEW pixels, so legibility
  is constant at any size — verified on rendered P3_1 cards at
  780x560 and 1400x900 (card 1400x788, tags legible). The TraceWindow
  and the one-shot Calibrate dialog keep their own viewports, as
  scoped.
- **#179 — the right panel never moves.** `side.pack_propagate(False)`
  makes the 330 px width real (propagation had left it inert, so the
  panel tracked its widest radio text and slid the buttons under a
  rapid-clicking cursor); candidate/D radio text is elided to a fixed
  pixel budget (`elide`, measured with the widget's real font — the
  tail, i.e. the wrinkle term, drops first); the info label has a
  fixed height (`INFO_LINES = 5`) + wraplength, so a flag line changes
  content, not layout. Acceptance pinned by
  `test_side_panel_geometry_is_fixed_across_frames`: requested panel
  geometry is identical across frames with absurd radio text, a
  staged D row and a wrapping flag line.

Tests: `tests/test_sldea_edge_gui.py` 3 → 7 (card_geometry math and
elide headless; view-tracking + centered draw + debounce and the fixed
panel on a real Tk, skipping cleanly without a display).

## Reading order

This file top to bottom. For GUI work: `sldea_edge_gui.py`
(`_build_ui`, `_show`, `_render_card`/`_draw`) and
`tests/test_sldea_edge_gui.py`. `sldea_edge.py` (`candidates`,
`audit_boundary`, `_resting_refit`, `reconcile_pairs`) and
`sldea_trace.py` are the detection core — read them before touching
anything non-GUI.

**`SLDEA_MEASUREMENT.md`** is the research-facing companion: the
measured error budget (what uncertainty to quote for which quantity),
method trust tables, and the algorithm explained at five levels. Any
change that moves a calibration number (new labels, ranking changes,
new campaigns) must update that file in the same PR.

## Session history (compressed; details in the sections below)

- **2026-07-28**: resting-disc scale measured (old areas were 2.3–2.7x
  understated), texture foil mask, paper-only photometry, tex-ratio
  channel, the disc-fit boundary tracker, `resting` statements,
  pair/ramp consistency.
- **2026-07-29 (round 2)**: sub-pixel adaptive rays, hysteresis,
  pair-confirm, containment cap; unmodified generalization to the
  07-23 campaign; the "does higher conf mean more correct?"
  epistemics.
- **2026-07-29**: the boundary self-audit folded into ACCEPTANCE
  (nostep + bias gates); the stale-resting discovery; the #162 tracer
  built; calibration rounds 1–3 → `accept_conf = 0.75` FINAL;
  repeatability ceiling IoU 0.973; GUI issues #171–#173 filed.
- **2026-07-29/30**: #171–#173 shipped (candidate D — Done STAGES,
  Accept commits, the label appends at Done); #176 singleton windows;
  operator hand-test.
- **2026-07-30**: calibration round 4 (controls + the 2.0 kV pair) →
  the +5.5% definitional-offset discovery, the bias gate vindicated,
  the auto-accept stratum validated; the resting-refit SHIPPED and
  validated; #178/#179 filed; the Reject doctrine recorded.
- **2026-07-31**: #178/#179 shipped (the card contain-fits the live
  canvas, debounced; the side panel is a fixed box with elided text) —
  the GUI polish queue is empty.

## The audit fold (done this session)

Inside `candidates()`, after ranking: the winning `disc-fit`/`resting`
candidate is audited (`audit_boundary`, attached as `cand['audit']`)
and CAPPED to `accept_conf - 0.01` when either gate trips — the winner
keeps its rank and its area (it is still the best measurement on
offer); it only loses the right to auto-accept, and the tag says why:

- **`audit_nostep`** (`audit_nostep_pct`, default 15): more than 15% of
  the fitted arc has no measurable ink step under it — the interpolated
  onset sectors. Exactly the frames the previous handoff ordered to
  review.
- **`audit_bias`** (`audit_bias_px`, default 3): the median signed
  offset between the fitted boundary and the measured step exceeds
  3 px — the fit (or the resting circle) is not where the ink is.

`reconcile_pairs` cannot boost a capped frame back over the bar: two
snapshots interpolated over the same washed-out arc — or stated resting
while the edge sat outside the circle in both — agree beautifully;
that is precisely the correlated error pair agreement cannot certify
against. The clean partner still gets its bonus. Both knobs are in
DEFAULT_SETTINGS / Advanced… / setup.txt; 0 disables either gate.

## The stale-resting discovery — READ THIS

The nostep gate was the assignment; running the audit against
acceptance exposed a second failure mode on **all six runs, both
campaigns**: in the 1.5–3 kV band the gated frames win as `resting`
("area = resting area", conf 0.84–0.99, auto-accept) while the audit
measures the actual ink step **outside** the claimed circle, drifting
monotonically with kV — bias −4 px at 1.5–2.2 kV growing to **−11 px
(P3_2 at 2.0 kV)** before disc-fit takes over. The disc starts creeping
out below the no-change gate's sensitivity (a few px of a 10–25-level
edge is invisible to the downscaled diff p99), and "resting" silently
understates the area by up to ~7%. The audit saw it all along; nothing
was listening. Those frames now cap to review tagged `audit_bias`, and
each one is a two-minute manual trace away from being both a correct
measurement and a calibration label.

## Where the six runs stand (re-run this session, both gates on)

| run | review | capped: no-step | capped: bias | notes |
|-----|--------|-----------------|--------------|-------|
| P3_1 | 7/48 (was 4) | 2 (5.25–5.75 kV) | 4 | bias caps incl. 5.75 kV disc-fit at +10.4 px |
| P3_2 | 12/48 (was 8) | 0 | 4 | the −11 px resting pair at 2.0 kV |
| P3_3 | 8/48 (was 6) | 0 | 2 | 1.5 kV resting pair |
| 152205 | 21/48 | 9 (2.25–5.25 kV) | 8 | onset 4.75–5.25 kV nostep 19–31% |
| 155425 | 33/48 | 20 | 8 | **see floor note below** |
| 233451 | 31/48 | 8 | 8 | all 8 bias caps are the 2.2–3 kV resting drift |

Median audit bias per run stays −0.4..+0.4 px — the no-feature-bias
verdict stands; these caps are per-frame exceptions, not a systematic.

**The 155425 floor:** that device's resting boundary has a stable
~15.5–16% faint-arc sector (constant 24–25 of 155 audited rays on
every low-kV frame, bias clean there). The 15% default sits just under
that floor, so its whole low ramp capped to review. **Resolved
2026-07-29** after the operator spot-read (below): `audit_nostep_pct:
20` is saved in that run's setup.txt — both the `D:\Downloads` and the
OneDrive copies, a `.bak-20260729-pre-audit-knob` kept beside each —
so the benign floor no longer floods review while the bias gate keeps
catching the real 2.25–2.75 kV drift. Do NOT raise the default: P3's
floor is 0–2.8% and the default catches real onset interpolation
there. (With the saved knob, the diagnostic measures the run's review
load at 21/48, not this table's 33/48 snapshot at defaults.)

**Operator spot-read (Anatol, 2026-07-29, 155425 contact sheet):**
the baseline trace, the resting circles (0.25–2.75 kV) and both
disc-fit boundaries (3.5 / 4.5 kV) read as good; at 5.25 kV the good
outline is the RANK-3 disc-fit (160,667 px² = 1.48× resting, conf
0.70), not the diff-patch winner — the follow-up task spawned on this
is **done 2026-07-29**: the containment cap now covers the diff tiers
(see the round-2 containment bullet and the decision log; that frame
now records the boundary, and its pair agrees); the 6 kV frame is
okay-with-caveats (near breakdown, stays in review). One caveat the
sheet cannot arbitrate: the 2.25–2.75 kV resting circles carry a real
−4..−6 px audit bias, which is ~1 px at contact-sheet scale —
invisible there — so their `audit_bias` caps stand even though the
circles look clean by eye.

## The #162 manual-trace tool (built session 4; candidate-D flow session 5)

`sldea_trace.py` (headless model, 10 tests) + `TraceWindow` in
`sldea_edge_gui.py` (**candidate row D** in the Candidates panel — the
radio, or keys 4/D/T, opens the tracer; the old separate button is
gone, per #172). Everything in the issue spec: click-to-place points
closing into the outer boundary, wheel zoom about the cursor,
middle/space-drag pan, F fit, drag to move a point, right-click to
delete one, Undo/Redo as buttons AND Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z,
Restart-with-confirm that is itself one undoable op, min 3 points,
self-intersection warning with override, optional edge-snap magnet
(OFF by default, labels tagged `snapped`), overlays (resting disc ON
by default; candidates and previous outline OFF so labels are not
anchored to what the machine drew — visibility state recorded per
label).

On Done the polygon is **STAGED as candidate D** (#172): row D shows
px²/mm²/point count, the outline is drawn on the review card (magenta,
letter D) like any candidate, and **Accept (Enter) commits it** as the
frame's result (`method 'manual-trace'`, conf 1.0, `chosen_by: user`,
wrinkle index computed over the traced region), flowing through the
normal `apply_results`/`write_back` path — CSV note
`edge:manual-trace conf 1.00 (user)`. Re-opening D edits the pending
polygon (seeded, full precision); Cancel keeps the previous staging.
The label record (full-res polygon, frame shape, kV/tag, timestamp, OS
user, zoom, overlay state, elapsed seconds, snapped flag, and the
machine's best candidate at trace time) is appended to
`edge_labels.json` **at Done, not at Accept** — a completed trace is
ground truth whether or not it is committed, and a re-trace appends
another record (repeat labels are how the repeatability ceiling was
measured). Atomic tmp+replace, append-only across sessions, refuses
(never clobbers) a corrupt file. Tracing itself never touches
data.csv/setup.txt.

The calibration consumer already exists:

```
python sldea_trace.py <run-or-parent> [...]
```

pools every `edge_labels.json` it finds and prints the conf-vs-IoU
table (P(IoU >= 0.8) per conf bin, per-method medians) — the curve
that decides what `accept_conf` may rise to.

## Calibration round 1 (2026-07-29) — the first 13 labels

The operator traced 13 review-queue frames of 155425 (3.75–6 kV) with
the new tool. First conf-vs-IoU data, and it answers the "could we be
more confident that we've circled the noise?" question with numbers:

| conf bin | n | P(IoU>=0.8) | median IoU |
|----------|---|-------------|------------|
| 0.50–0.75 | 5 | 0.40 | 0.57 |
| 0.75–0.95 | 2 | 0.00 | 0.42 |
| 0.95–1.00 | 6 | 0.00 | 0.46 |

**On this sample conf is ANTI-calibrated, and the reason is method
semantics, not noise.** Every conf >= 0.95 label is a `diff-hi` winner
at 5.5–6 kV (pair-confirmed to 0.97–0.99, correlated): it outlines the
interior wrinkle PATCH, IoU 0.39–0.47 against the operator's boundary.
The boundary tracker, wherever it can fit at all, agrees with the
human at IoU 0.82–0.89 (median 0.84 over 4 frames) — including the
5.25 kV pair where disc-fit fit fine (IoU 0.83) but was outranked by
two patches and TRUNCATED out of the top-3. Above 5.5 kV the ink
washes out and the fitter cannot run: no boundary-shaped candidate
exists there today (the known bright-wrinkle limit); those frames are
correctly review/manual-trace territory.

**Consequences:**
- **`accept_conf` stays at 0.75.** The curve is non-monotone because
  the bar means different things per method (disc-fit 0.74 → IoU
  0.85–0.89; diff-hi 0.99 → 0.46). Raise it only after the ranking fix
  below and a re-calibration, method-conditional.
- A follow-up task is running (separate session, spawned 2026-07-29):
  extend the containment cap so diff patches inside a valid disc-fit
  are demoted like tex patches already are. The 5.25 kV pair is its
  smoking gun.
- Re-calibration costs no new operator time: the polygons are stored,
  so after any ranking change, re-run detection on the labeled frames
  and score the NEW winners against the stored traces offline.
- Sample bias to keep in mind: all 13 labels are one run's review
  queue — the hard frames. The clean auto-accepted majority
  (resting/disc-fit below 3.75 kV) is unlabeled and the audit says it
  is fine; label a few anyway as controls before trusting the bins.

## Label re-score after the containment fix (same day)

The containment-cap-for-diff-tiers task landed (PR #166, its own
session) and the 13 stored labels were re-scored against fresh
detection — no new operator time, exactly the re-calibration path the
sidecar exists for:

- **The fix's target is fixed**: the 5.25 kV pair now records the
  disc-fit boundary — IoU vs the operator 0.42/0.43 → **0.82/0.82**.
  Overall median across the labeled frames 0.47 → 0.57; disc-fit
  median 0.84 wherever it fits.
- **The remaining low-IoU mass is entirely the >= 5.5 kV wash-out
  frames**: no boundary candidate can exist there (the ink is gone),
  the winner flips between patch tiers at conf 0.94–0.99 with IoU
  0.46–0.57 — and every one is HELD IN REVIEW by the 16–20%
  cross-tier spread, so nothing misleading auto-accepts. (−57 µA at
  6.0 kV: this is breakdown territory; the bright-wrinkle boundary
  mode is the honest fix if those frames ever matter.)
- **The queue is now conservative in the opposite direction**: the
  onset disc-fits (4.0–5.25 kV) score IoU 0.82–0.89 against the human
  while sitting audit-capped at conf 0.73–0.74 → review. Correct per
  the audit (part of their arc IS interpolated), but the labels say
  the interpolation is landing on the right boundary — a
  method-conditional acceptance decision after the full ~30 labels
  can recover those without loosening anything else.

**Pooled at 19 labels (evening, + 6 P3_1 traces):** the method split
is now cross-campaign and unambiguous — **disc-fit winners score
IoU >= 0.82 on 9 of 9 labels (median 0.89)**, including the P3_1 onset
frames the audit caps to review at conf 0.74 (they trace at
0.89–0.92); **patch-tier winners score < 0.6 on 10 of 10** (median
~0.55), whatever their conf (0.44–0.99). Method identity predicts
correctness; conf does not. The one hard failure is P3_1 6.0 kV post
(wash-out, diff-hi at conf 0.44, IoU 0.31 — in review). Still
unlabeled: every `resting` frame (the 1.5–3 kV bias-capped band —
P3_1's 2.0 kV pair went untraced) and any clean auto-accepted
control; the method-conditional `accept_conf` decision waits on
those.

**The repeatability ceiling (evening, +8 repeat traces; 27 labels
total):** the operator re-traced eight already-labeled onset frames,
which measures the labels' own precision — **intra-operator
repeatability is median IoU 0.973** (9 repeat pairs, 0.960–0.981;
area deltas 0.2–2.5%, i.e. ~1% area precision, the same order as
disc-fit's CI). Consequences: the IoU >= 0.8 calibration target is
comfortably below the ceiling (sane); **disc-fit's median 0.91 on
those frames is ~0.06 below the operator's self-agreement** — near
human-level wherever it can fit — while the patch tiers (~0.5) are
nowhere near it; and the 6.0 kV wash-out frame reads human-vs-human
0.966 but machine 0.32, so that failure is entirely the machine's
(and is held in review). No machine number should ever be judged
against a bar above ~0.97.

## The accept_conf DECISION (2026-07-29, final for this label set)

34 labels (21 P3_1 + 13 155425, current winners). The pooled table:
conf 0.50–0.75 bin P(IoU>=0.8)=0.88 median 0.89 (all boundary
methods); every bin above 0.85 P=0.00 (all patch tiers). Per method:
disc-fit n=22, IoU median 0.89, **minimum 0.82**; patch tiers n=12,
never above 0.6, area error −40..−69%.

**The labels also measure AREA error, and it settles the open
question the IoU alone flattered**: the audit-capped onset disc-fits
(>= 5 kV, n=21) run **median −6.9% area vs the human** (range −15.7
to +12.4%) — the ellipse interpolates the washed sectors and cuts the
bulge the operator traces. IoU 0.85–0.95 coexists with a real ~7%
understatement of the recorded quantity.

**Decision: `accept_conf` stays 0.75, and nothing is loosened.**
- Raising it buys nothing: every wrong high-conf winner (the patches
  at 0.94–0.99) is already held in review by the cross-tier spread /
  pair rules; a higher bar would only push the audit-clean
  auto-accept population into review with no evidence against it.
- Lowering it (or recovering the audit-capped disc-fits at 0.74, the
  idea floated at 19 labels) is **REJECTED on the area evidence**:
  those frames carry the −7% median area error. The audit caps are
  earning their keep on exactly the frames they cap — review + trace
  IS the correct pipeline there, and each trace both fixes the row
  and deepens the calibration set.
- The precondition for ever moving the knob is unchanged and still
  unmet: the auto-accept population (clean resting / mid-ramp
  disc-fit at conf >= 0.75) has ZERO labels after three tracing
  rounds — every trace so far is an onset/review frame. Label 4–6 of
  those controls (plus P3_1's 2.0 kV bias-capped resting pair and
  the 0.25 kV oddity) before revisiting.

## Calibration round 4 (2026-07-30) — the controls, and what they exposed

The operator labeled the last dark stratum: P3_1's auto-accept
controls plus the audit-flagged low-kV frames (and, earlier the same
day, 7 more onset/wash-out review frames that replicate the round-3
findings). Six low-kV labels, machine vs trace:

| kV / tag | machine | conf | IoU | trace vs machine area | audit bias (px) |
|---|---|---|---|---|---|
| 0.25 post | resting | 0.99 | 0.95 | +5.2% | +2.7 (clean) |
| 0.25 pre  | resting | capped 0.74 | 0.94 | +5.7% | +4.2 |
| 1.0 post  | resting | 0.97 | 0.94 | +5.6% | +1.4 (clean) |
| 2.0 post  | resting | capped 0.74 | 0.89 | **+11.9%** | −5.9 |
| 2.0 pre   | resting | capped 0.74 | 0.91 | **+9.4%** | −5.3 |
| 3.0 post  | disc-fit | 0.94 | 0.95 | +5.2% | −0.1 (clean) |

**Three findings, in order of importance:**

1. **A consistent +5.2–5.7% human-over-machine offset exists on CLEAN
   frames** — controls where the audit certifies the fit sits ON the
   measured ink step (bias −0.1..+2.7 px). Spread across the four
   controls is 0.5%: this is a systematic edge-DEFINITION difference
   (~+7 px radius — the operator traces the outer toe of the soft
   edge; the machine takes the half-height point), not noise. The
   operator's own read: "the resolution is a bit tough — those pixel
   errors are inevitable." Consequences: (a) the repeatability
   ceiling (0.973) measured PRECISION; these controls expose the
   accuracy annulus — human-vs-machine IoU on clean frames is
   0.94–0.95 and that gap to the ceiling IS the annulus; (b) the
   round-3 "−6.9% onset understatement" DECOMPOSES: ~5.5% of it is
   this definitional offset present on every frame, leaving only
   ~1–2% onset-specific excess (within trace noise). The
   `accept_conf` conclusion is UNCHANGED (the onset caps stand on the
   nostep audit and review-conservatism), but the area-evidence line
   under it is corrected — see the new decision-log row; (c) absolute
   mm² carries a ~5% definitional uncertainty either way; expansion
   RATIOS are barely affected (a fixed annulus roughly cancels,
   second-order ~1%).

2. **The 2.0 kV bias gate is VINDICATED.** Against the operator's own
   definitional baseline (+5.4% mean on controls), the 2.0 kV pair
   shows an EXCESS of +4.0/+6.5% (pre/post) — the audit's measured
   −5.3/−5.9 px creep predicts +3.8/+4.2%. The disc really does creep
   out below the diff gate's sensitivity while "resting"
   auto-accepts. Follow-up worth building: when `audit_bias` trips on
   a gated frame, run the disc-fitter anyway ("resting-refit") — that
   band becomes correct auto-accepts instead of review load.

3. **The auto-accept population is ground-truthed at last**: first
   labels ever at conf >= 0.75 with boundary methods — IoU 0.94–0.95
   at conf 0.94–0.99, 4/4 over the 0.8 target. The trusted majority
   is validated (up to the definitional annulus, which review cannot
   fix anyway). The 0.25 kV "oddity" is a marginal gate trip (+4.2 px
   vs the 3 px gate; pre/post trace differential ~0, below trace
   precision) — leave the gate; it costs one review frame.

Pooled: 47 labels (34 P3_1 + 13 155425). disc-fit median IoU 0.89
(n=26); patch tiers 0.43 (n=15); conf 0.50–0.75 bin P(IoU>=0.8)=0.90.
Method identity still predicts correctness; `accept_conf` stays 0.75.

## The resting-refit (2026-07-30, same day) — SHIPPED

Round 4's follow-up, built and validated: in `candidates()`, when the
audit trips the BIAS gate on a `resting` winner, the fitter runs on
that frame (`_resting_refit` -> `_disc_fit_candidate(...,
assume_responding=True)` — the change-map "responding" gates are
waived because the audit just proved a measurable step exists off the
circle; every ink-profile quality gate stays). The refit is audited
like any winner and takes the frame only on its own merits; the
capped resting claim stays as the tagged runner-up, and a refused or
audit-dirty fit changes nothing (both paths pinned by tests). Note:
the refit's `solidity` is change-fill and reads ~0 on a gated frame
by construction — it is not filtered on; `resting_refit: True` marks
provenance on the candidate.

Validation on the real runs (read-only probe vs the stored labels):

- P3_1 2.0 kV: refit **+4.6/+4.1%** vs resting (audit predicted
  +3.8/+4.2), conf 0.96, clean audit — auto-accepts. The operator's
  traces now sit **+4.6/+7.5%** over the refit, i.e. at the
  definitional offset (+5.4% ± spread) with residual excess ~0 — the
  refit closes exactly the gap round 4 measured.
- P3_1 0.25 kV pre: refit −1.0% (the circle sat ~4 px outside the
  ink), conf 0.96 — auto-accepts.
- Clean controls (0.25/1.0 post): untouched, still `resting`.
- P3_2 2.0 kV (the −11 px pair, never traced): refit **+9.1/+10.5%**,
  conf 0.92/0.95 — the worst stale-resting band in the fleet now
  auto-accepts with a measured area.

Review load drops by the whole 1.5–3 kV bias-capped band wherever the
fit can run (P3_1: 3 frames; 233451's 8 bias caps are the same class).

## GUI TODOs from operator review (2026-07-29) — DONE (session 5)

All three coded, tested (`tests/test_sldea_edge_gui.py`) and verified
on rendered cards from a real P3_1 1080p frame:

- **#171** — fixed: the card highlight follows the accepted result
  when there is one, else the radio selection (`hot_slot`); an
  unreviewed frame now renders its default-selected A at the heavy
  weight immediately.
- **#172** — done: manual trace is **candidate D** (see the #162 tool
  section above for the full stage-at-Done / commit-at-Accept
  semantics; the label appends at Done).
- **#173** — done: outlines 3 px selected / 2 px unselected; letter
  tags 20 px bold with a solid 2 px black halo (falls back through
  arialbd/DejaVu to PIL's default). Contact sheet untouched, as
  scoped.

The operator hand-tested this build (sandbox copy of P3_1, deleted
after) and filed **#176**: "Tune…" spawned a new tuner process on
EVERY click (unconditional Popen, N tuners racing on one setup.txt)
and "Advanced…" stacked Toplevels the same way; Calibrate and the
tracer were already modal. **Fixed 2026-07-30**: `_advanced` fronts
the live dialog (lift+focus) instead of building another; `_open_tuner`
keeps the Popen and refuses while the child runs (status note — a
foreign process's window cannot be focused from Tk), spawning fresh
once it exits. **Superseded for Tune on 2026-07-31**: the operator
ruled Edge Review has ONE settings-editing path, so the Tune button
(and `_open_tuner`) is removed outright — see the decision log. The
tuner itself is untouched: it stays reachable from the Multitool's
SLDEA tab ("Tune params…", the acquisition context where it belongs)
and the bench launcher `deploy/Tune_SLDEA_Windows.bat`.

## The original self-audit spec (historical; implemented and now folded into acceptance)

**Build the boundary self-audit, run it on all six runs, and report the
bias numbers — before any labeling happens.** Rationale: conf is
currently a consistency score (see "Does higher conf mean more correct
edges?" below); the audit is the only correctness check that costs the
operator nothing, and if it finds a systematic bias, that gets fixed
BEFORE operator labeling time (#162) is spent measuring a known flaw.

Spec, agreed with Anatol:

- New function in `sldea_edge` (so the GUI/tuner can reuse it), e.g.
  `audit_boundary(prep, cand, settings)`; reported by `sldea_diag`.
- For every frame whose best candidate is `disc-fit` or `resting`:
  along the FITTED boundary, per kept ray, locate the local ink step's
  half-height position and report the SIGNED offset to the fitted
  radius (+ = fit outside the step), plus the fraction of boundary arc
  with NO measurable step beneath it (step below the scene's adaptive
  cut within a ±window).
- Per frame: median signed offset (px, full-res), MAD, no-step arc %.
  Per run: median bias, p95 |offset|, median no-step arc — new report
  section + JSON block + two per-frame columns.
- Decision rule: |median bias| <= 2 px AND no-step arc <= 10% on all
  six runs -> detections trustworthy at the current bar; proceed to
  #162 labeling. Anything worse -> investigate the feature bias first
  (prime suspects: halo interference, asymmetric-soft-edge smoothing
  shift; see the rejected-designs history in the decision log).
- Tests: a synthetic with a known boundary audits to ~0 bias; a
  candidate deliberately shifted +5 px audits to ~+5; the ring-artifact
  scene audits to a large no-step arc.
- "Circled the noise" maps exactly to: large no-step arc. Systematic
  wrong-feature maps to: nonzero bias with small MAD. Say which, with
  numbers, in the handoff when done.

Then, second: the #162 manual-trace tool + ~30 operator labels across
both campaigns -> the conf-vs-IoU calibration curve -> raise
`accept_conf` to whatever the curve supports. In that order.

Start from `main`. The work described here was developed on
`claude/automated-tuning-tasks-3f935d`.

## The physical setup

VHB 4910 acrylic elastomer sandwiched between two rigid annuli that sit
just barely in frame. Electrodes are CNT ink (2.5 mL used in the transfer
— that is what the `2.5mL` in the run names means, not a liquid volume).
Copper strips contact the electrodes and run roughly horizontally across
the frame; smooth dark CNT traces connect the strip ends to the disc.
The whole assembly lies flat on **paper**, which is the background. There
is no liquid and no dish.

Frames are 1920×1080. A run is ~40 voltage steps to 10 kV, with **two
snapshots per step** (`pre-ramp` and `post-ramp`) about 57 s apart, so a
run takes ~40 minutes and yields ~81 rows.

**The contrast asymmetry that drove everything.** The resting disc sits
10–25 gray levels below the paper (measured: disc 162–167, paper
176–190); the foil strips span 120–255 and cover 12.7–13.3% of the frame
(median foil pixel 173 — most of the strip is *dimmer* than paper, which
is why `electrode_lum` never could mask it). The device is the
lowest-contrast object in the scene; texture, not brightness, is the
channel where it wins.

### Where the data is

The three runs are OneDrive-synced to (at least) two machines:

```
C:\Users\anato\OneDrive - University of Connecticut\Recordings\SLDEA_data\        (bench PC)
C:\Users\Anatol Gogoj\OneDrive - University of Connecticut\Recordings\SLDEA_data\ (analysis PC)
    P3_1_2.5mL_20260728\   P3_2_2.5mL_20260728\   P3_3_2.5mL_20260728\
```

each with `data.csv`, `setup.txt` and `frames/` (81 frames + baseline).
`sldea_edge.BENCH_RUNS` now picks whichever root exists, so
`python sldea_diag.py 1` works on both machines. None of the three runs
has a saved edge-settings section, so **all three run on
`DEFAULT_SETTINGS`** — including the new `tex_seg: 1`.

## Done and verified this session (2026-07-28)

**The resting-disc diameter is measured, by eye and by code, and the old
scale error is quantified.** Radial-edge measurement with a trimmed circle
fit, verified on overlays drawn on the real baselines (they hug the
visible disc edge on all three runs):

| run | by eye (px) | `baseline_disc` (px) | old blob (px) | old error | mm/px now |
|-----|------------|----------------------|---------------|-----------|-----------|
| 1   | 579.1      | 576.5                | 896           | 1.55×     | 0.02775   |
| 2   | 578.2      | 577.5                | 951           | 1.65×     | 0.02771   |
| 3   | 586.4      | 586.5                | 897           | 1.53×     | 0.02728   |

Every `active_area_mm2` recorded in the three CSVs is therefore
**understated by 2.3–2.7× (area)**. The run CSVs were *not* rewritten
(guardrail below); reprocessing through Edge Review with the fixed code
will produce correct values. Ellipse fits are near-circular (axis ratio
0.97–1.00) and the three runs agree within 1.5%, as they should for a
fixed camera geometry.

**`baseline_disc` was rewritten** (the old one merged disc, strips and
surround into one blob spanning 85% of the frame — circ 0.32 at conf
0.93). Region-growing is unfixable here: smooth CNT traces and
under-strip shadows bridge the dark class to the strips no matter how the
foil is masked. The new detector seeds on the central dark region, casts
360 radial rays, keeps the strongest dark→light step per ray where the
edge neighborhood is clear of foil/glint, and fits a circle robustly
(twice — an off-centre seed truncates the far side). It **refuses**
(returns None) unless ≥120° of arc, fit residual ≤6% of radius, the
circle is filled with the dark class, the diameter is a plausible ROI
fraction, and the edge-point ellipse is round (≥0.85 — the P3 discs
measure 0.966–0.999; the blob read 0.32). conf is built from fill, arc
coverage and residual, so a barely-passing shape cannot read as
certainty. On the P3 baselines it lands within 0.4% of the by-eye
measurement at conf 0.86–0.87; on a scene with no disc it returns None
where the old code returned the blob.

**The electrode footprint is texture-defined** (`sldea_edge.foil_mask`):
p92 of local Laplacian energy (floored so flat scenes yield nothing),
close-41 / open-15, drop components thinner than 30 px of inscribed depth
(a step edge smears into a band exactly one box-window wide — without the
thickness gate a hard-edged disc's own rim classifies as foil), keep
≥0.5% components, dilate 15. Coverage 12.7–13.3% on the three baselines,
hugging the strips — verified on overlays. Cached per baseline
fingerprint.

**Electrode suppression now covers the whole strip** (`prepared_diff`):
the brightness cut (34–42% coverage — only the specular streaks) is
unioned with the foil footprint under the same `electrode_lum` knob.
Result across the three runs: **detected area on foil went from 83–100%
to 0–1%** (`foil%` column in the diagnostic; verified on the contact
sheets — every best outline now sits on the device).

**The photometric fit is restricted to paper** (Q1 implemented):
`photometric_fit` takes an optional pixel mask; under `norm_bg: 2` the
fit region is ROI minus disc minus foil (`_paper_mask`), falling back to
the plain ROI when there is nothing to exclude, so synthetic scenes and
`norm_bg: 0/1` reprocess identically. The diagnostic reports both fits
per frame (`gain` vs `g-pap`); on run 2 the ~5 kV gain excursion
(0.78 → 0.67) survives the paper restriction, confirming it is a real
scene change, not the device dragging its own correction.

**Texture-ratio segmentation is in** (`tex_seg: 1`, method
`'tex-ratio'`): dense energy ratio frame/baseline (full-resolution, the
ridges do not survive downscale), regularized, foil+glint neutralized,
thresholded at `wrinkle_ratio` (1.4) — a physical ratio against the
frame's own baseline, so it transfers where a gray-level constant does
not. A candidate must be wrinkled *through* (its band-eroded core median
must clear the threshold), which kills the boundary-artifact rings that
plague ratio maps. The no-change gate no longer drops a frame the
texture channel can detect — a fine wrinkle can be invisible to the
downscaled diff, and that is precisely the P3 activation mode
(`sep_intensity` 0.000 everywhere; `sep_texture` ~0.3). On the bench
runs `tex-ratio` wins exactly in the 4.5–5.75 kV window — the Q2 event.

**Diagnostic upgrades:** per-frame `foil%` and winning `method` columns,
`g-pap`, a BASELINE header line (disc diam → mm/px, foil coverage), two
new verdicts (localization; scale anchoring), and the contact sheet now
leads with a baseline panel showing the disc trace and foil footprint.

## Added the same evening — the boundary tracker (disc-fit)

The lab ruled (2026-07-28): **active area = the full responding disc,
wrinkled and non-wrinkled together; the electrode leads that feed the
copper tape are not part of it.** That unlocked the strongest prior in
the scene — the object being tracked is known — and detection became
"fit the boundary of the known disc" instead of "pick the best blob".

**`disc-fit`** (in `candidates()`, wins by conf when the disc responds):
rays from the resting-disc centre; per ray, the strongest sustained
dark→light step of the **ink edge on the photometrically normalized
frame**, searched at 0.80–1.38 r₀; strips and the leads that feed them
excluded by azimuth (±10° around foil-blocked sectors); robust trimmed
ellipse fit; area from the fitted shape, so no merge-close area steps.
Its `spread_pct` is its own **85% CI on area** from the edge-point
scatter (0.2–0.5% on the bench runs) — a statistical statement, where
the cross-tier spread it replaces measured threshold sensitivity.

Two designs were tried and rejected on the frames before this one, and
both failure modes are worth remembering. A *change-map* boundary rides
out to the **passive membrane ring** that hoop-wrinkles around the
expanding disc (saturated response out to 1.27 r₀ at 4.25 kV — real
mechanics, but not active area) and reports impossible 1.6–2× areas; a
*valley* tracker between disc response and ring response follows the
taut rim of the active disc, which migrates inward with kV, so the area
shrinks as the voltage rises. The ink edge is the only feature that IS
the boundary. **Verified against intensity profiles**: at 4.25 kV the
edge visibly moved ~80 px and the fit sits exactly on the step
(`edge_profiles.png` in the session scratchpad; regenerate any time).

**`resting`**: a gated frame with a known resting disc now states
"area = resting area" (conf 0.82–0.91, growing with the gate margin)
instead of leaving an empty row queued for review over nothing.

**`ramp_consistency`** (sldea_edge): pre/post same-kV pairs must agree
and area must not dip against rising voltage; violations are annotated,
never averaged away. Wired into Edge Review's save path and the
diagnostic (verdict + `consistency` block; the diag now samples both
members of each chosen pair).

**Where the bench runs now stand** (24 sampled steps → 48 frames each):

| run | review rate | median conf | conf ≥0.85 | pair mismatches | dips |
|-----|------------|-------------|-----------|-----------------|------|
| 1   | 8/48       | 0.91        | 30/48     | 4               | 0    |
| 2   | 9/48       | 0.90        | 38/48     | 6               | 0    |
| 3   | 7/48       | 0.87        | 26/48     | 2               | 1    |

(Previous state: 24/24 review, median conf 0.42–0.48, 44% of up-ramp
steps going backwards.) The area-vs-kV curve is now reproducible across
all three runs: growth from 1.0× to a **peak ~1.4–1.5× around
4.5–5 kV, then partial retraction to ~1.15–1.3×** — consistent with
wrinkle onset converting in-plane expansion into out-of-plane buckling,
and with the ~5 kV event all previous evidence pointed at.

## Open — in rough priority order

0. ~~The boundary self-audit~~ — **done and folded into acceptance
   (2026-07-29)**, see the top of this file.

1. **Calibrate conf against human labels** — the #162 tool is BUILT;
   what remains is the operator's ~30 labels across both campaigns,
   then `python sldea_trace.py <runs>` for the curve, then raising
   `accept_conf` to what the curve supports. Conf still certifies
   consistency, not correctness, until this is done. See IMMEDIATE
   NEXT TASKS at the top.

2. **Pair mismatches (2–6 per run) need eyes.** Most sit around the
   ~5 kV event, where the pre-ramp and post-ramp snapshots are 57 s
   apart and the state may genuinely differ mid-transition — but some
   may be tier flips between channels. The annotations name the frames;
   the contact sheet shows them.

3. **The ~5 kV event**: now visible as the area peak + tex-ratio wins +
   run 2's surviving paper-gain dip. #157 (continuous kV/µA logging)
   would date it electrically against the area curve — shipped
   2026-08-05, but only for runs captured from now on; these ones were
   recorded before it existed and stay undatable.

4. **Per-frame Otsu instability** (previous task 5) — still open but
   demoted: the diff tiers are secondaries now. If they stay, express
   their thresholds in σ above the measured noise floor.

5. **Leads**: excluded by sector-blocking plus the robust fit. If a
   device is ever built whose leads leave the disc away from the strip
   azimuths, the exclusion needs the lead's own azimuth.

## Confidence round 2 (2026-07-29) — pair-confirm, hysteresis, sub-pixel

Three mechanisms, one commit, all three validated on both campaigns:

- **Sub-pixel, contrast-adaptive disc-fit rays**: parabolic refinement
  on the ink step, and the per-ray step cut derived from the scene's own
  median ink contrast (`max(3, 0.35·median)`) instead of a fixed 4 —
  the P3 ink steps 10–25 with a fainter top arc while the 07-23 devices
  step 40+ and their spurious lead/shadow edges alone reach 6–8. Effect:
  coverage up (disc-fit now holds through the P3 5.75 kV event frames it
  used to refuse), residuals down.
- **Channel hysteresis** (`candidates(..., prev_method=)`): the previous
  frame's winning channel gets +0.05, tagged `hyst_bonus`, so a
  challenger must win by a margin, not a coin flip. Threaded through the
  GUI detect loops, the diagnostic and the contact sheet.
- **Pair agreement folded into conf** (`reconcile_pairs`, called by the
  GUI between detection and auto-accept, and by the diagnostic): best
  candidates of a same-kV pair that agree within a CI-derived tolerance
  gain +0.05 (`pair_confirmed`); past twice the tolerance both are
  capped below `accept_conf` (`pair_mismatch_pct`) — a confident tier
  flip can never auto-accept on both sides of a contradiction.
- Plus the **containment cap**: a tex-ratio patch sitting inside a valid
  disc-fit is capped just below it (`capped_by`) — the recorded area is
  the boundary's, per the active-area ruling; tex still wins outright
  where the fit refuses. **Extended to the diff tiers 2026-07-29** after
  an operator spot-read (155425 @ 5.25 kV post: diff-hi outlined an
  interior patch at half the fit's area and outranked the correct
  rank-3 disc-fit boundary). Same containment geometry (centroid inside
  the fit, area <= 1.2x); a larger diff region is a disagreement, not
  support, and still competes.

| run (pre-event where marked) | review | median conf | conf ≥0.85 |
|------|--------|-------------|-----------|
| P3_1 | 4/48 (was 8) | 0.97 (was 0.91) | 79% (was 63%) |
| P3_2 | 8/48 (was 9) | 0.99 (was 0.90) | 83% (was 79%) |
| P3_3 | 6/48 (was 7) | 0.95 (was 0.87) | 90% (was 54%) |
| 152205 <5.2 kV | 1/40 (was 6) | 0.93 (was 0.84) | 83% |
| 155425 <5.2 kV | 2/40 (was 6) | 0.93 (was 0.83) | 78% |
| 233451 <5.2 kV | 2/32 (was 6) | 0.95 (was 0.87) | 78% |

Contact-sheet check (P3_2): every sampled frame disc-fit or resting,
boundaries on the visible edge including 5.75 kV (1.33× resting, conf
0.97, smooth between the 4.5 peak and the 7.25 plateau). The known
caveat of pair-confirm: correlated errors would be boosted together —
which is exactly what the human-label calibration (issue #162) exists
to audit. Do that next, before trusting any bar above 0.85.

## Does higher conf mean more correct edges? (operator question, 2026-07-29)

Anatol asked the right question after round 2: "for all I know, we could
be more confident that we've circled the noise." Here is exactly what is
and is not certified, so nobody mistakes the number for more than it is.

**What is ground-truthed (human- or profile-verified):**
- The resting-disc scale, on all six baselines across both campaigns —
  by-eye overlay measurement, agreement within 0.4% (P3) and repeat
  agreement 0.3% between two runs of one device (07-23).
- One activated frame verified against physics directly: run 2 @
  4.25 kV, where the fitted boundary sits exactly on the intensity step
  in the profile plot, and the step itself visibly moved ~80 px
  (`edge_profiles.png`). This is a SPOT CHECK, not a systematic audit.
- Contact sheets for five runs read frame-by-frame — but by the agent,
  from rendered PNGs. The operator has seen selected sheets in chat.

**What the round-2 boosts actually certify — consistency, not truth:**
- The hysteresis bonus is a prior, no new evidence at all.
- Pair-confirmation is real evidence against RANDOM error (two
  exposures, independent sensor noise) and no evidence against
  CORRELATED error: same scene, same lighting, same algorithm — two
  snapshots fooled the same way agree beautifully and both get +0.05.
- The sub-pixel/adaptive rays changed the measurement itself (more
  rays, tighter residuals). Probably more accurate; not proven against
  ground truth.
- The containment cap is a ranking rule, not a correctness claim.

**Why "circled the noise" is bounded but not excluded.** A disc-fit
boundary must be a sustained >=3-gray-level dark->light step, at
0.8–1.38x the verified resting radius, roughly concentric, round, and
reproducible across pairs, runs and devices — sensor noise cannot
manufacture that. What CAN survive every one of those checks is a
systematically wrong FEATURE: the halo's outer rim instead of the ink
edge, or a few-px bias from smoothing an asymmetric soft edge. The
change-map and valley failures caught during development (1.6–2x and
shrinking-with-kV areas) were exactly this class, caught by physics
plausibility and profile reads — the ink-edge design survived those
tests, but only one activated frame has been profile-verified since.

**Conf today = "strength of internally consistent evidence."** It is
valid for ORDERING frames for review. It is NOT a calibrated
probability of a correct boundary. Treat conf >= 0.85 as "no internal
contradiction found", not "validated correct".

**What converts it into the real thing, in order of power:**
1. Manual-trace labels (#162) -> the conf-vs-IoU calibration curve.
   This audits everything at once, including correlated-pair boosts.
2. A cheap automated self-audit (no human needed): for every ACCEPTED
   frame, report the signed offset between the fitted radius and the
   local step's half-height along each kept ray, plus the fraction of
   boundary arc that has no measurable step under it. A systematic
   feature bias shows up as a nonzero mean offset; "circled noise"
   shows up as no-step arc. Not yet implemented; small.
3. Operator spot-reads of the contact sheets (minutes per run).

**Status 2026-07-29: all three now exist.** The audit (2) is
implemented and gates acceptance; the spot-read (3) happened for
155425; and the first 13 labels (1) are in — see "Calibration round 1"
above. The question this section asked is answered for the diff-patch
channel: at conf 0.97–0.99 the machine HAD circled a subset of the
active area, at IoU 0.39–0.47 against the human boundary. The
boundary tracker where it runs measures IoU 0.82–0.89. conf remains a
review-ordering score until the method-conditional re-calibration.

## Generalization check (2026-07-29) — the 2026-07-23 dataset

Ran unmodified on `D:\Downloads\SLDEA_data\SLDEA_20260723_*` — a
different campaign entirely: color frames, the full 3D-printed annulus
in frame, a TEXTURED blue foam background instead of paper, tape strips
entering vertically (152205/155425) or horizontally (233451), a much
smaller higher-contrast disc, one run at camera gain 44, and a steady
camera (fitted gain 1.00 — the P3 photometric pedestal was that
campaign's artifact, and the fit correctly no-ops here). Zero retuning.

- **Scale**: disc 371/372 px on the two afternoon runs of the same
  device 32 min apart (0.3% repeatability), 362 px at night; circ 0.98,
  conf 0.85–0.88 on all three. Verified on the contact-sheet baseline
  panels.
- **Detection**: resting auto-accepts the low ramp; disc-fit tracks the
  expansion (CI 0.5–0.7%) mid-ramp; review 6/40 and 6/32 frames below
  5.2 kV at median conf 0.83–0.87.
- **The flags above 5.2 kV are the device, not the detector**: both
  devices break down — the CSVs record −78 µA at 6.0 kV (152205) and
  −26 → −123 µA over 5.6–6.4 kV (233451, which stopped at 7.6 of a
  planned 10 kV). Wrinkle onset ~5.2–5.6 kV is visible in the frames;
  post-breakdown frames yield small flagged non-disc changes, never a
  fabricated disc.
- **Known limits observed** (both fail toward review, not toward wrong
  numbers): the annulus' print texture partially enters the foil mask
  (harmless — a static object; costs a few blocked ray azimuths), and
  under violent bright wrinkling near breakdown the ink edge washes out
  and disc-fit yields to tex/diff candidates with review. A
  "bright-wrinkle boundary" mode could extend coverage there if those
  frames ever matter; they are post-failure frames today.
- The aborted 2-frame run (233426) and the frameless folder (145259)
  are handled gracefully (no crash; nothing invented).

## Decision log (2026-07-28, both sessions)

Every entry is a choice that could have gone another way; the evidence
column is what settled it. Do not relitigate these without new evidence.

| Decision | Why | Evidence |
|---|---|---|
| Active area = full responding disc, leads and passive ring excluded | Lab ruling (Anatol, 2026-07-28) | — |
| Measure the resting disc by radial rays + robust circle fit, not region-growing | Smooth CNT traces and under-strip shadows bridge the dark class to the strips past ANY mask; region-growing is unfixable here | Overlays: cyan region contour leaks to both strips on all 3 baselines; fit lands 0.4% from by-eye truth |
| A circle prior is legitimate for `baseline_disc` only | The resting disc is circular by construction; the activated area is not | P3 discs measure axis ratio 0.966–0.999 at rest |
| Define the foil by texture, not brightness | Median foil pixel (173) is dimmer than paper (176–190); a brightness cut can only catch specular streaks (34–42% coverage) | Foil-fraction of detections fell 83–100% → 0–1% after full-footprint suppression |
| Thickness gate (30 px inscribed depth) on foil components | A step edge smears into a band exactly one box-window wide; real crinkle is a filled region — without the gate a hard-edged disc's own rim classifies as foil | Synthetic rim false-positive; real strips have ~100 px depth |
| Fit photometry on paper only (ROI − disc − foil) | A changed region bigger than the trim can absorb drags its own correction | Q1: run 3's gain dip 0.77→0.55 vanished under restriction; run 2's survived (real scene change) |
| Texture threshold is a ratio vs the frame's own baseline (`wrinkle_ratio`), not a gray-level | Gray-level constants do not transfer: per-frame Otsu swings 0.3–3.2σ across one run | TRANSFER section of the diag; tex channel stable where tiers flip |
| Texture candidates must be wrinkled THROUGH (band-eroded core) | A step edge draws a high-ratio ring around a smooth interior; a ring thinner than the box window is indistinguishable from that artifact | Synthetic flat-disc ring false-positive at spread 27% |
| Boundary feature = the INK EDGE on the normalized frame | The change map cannot mark the boundary: a change edge rides out to the passive wrinkle ring (1.6–2× areas); the valley between responses tracks the taut rim, which migrates inward with kV | Radial profiles at 4.25 kV: ring saturates to 1.27 r₀; ink step visibly moved ~80 px and the fit sits on it (`edge_profiles.png`) |
| The passive membrane ring is excluded like the leads | It responds (hoop-wrinkles) but is not electroded | Lab ruling + the 4.25 kV profile |
| `spread_pct` on disc-fit = its own 85% CI on area | Cross-tier spread measures threshold sensitivity; a boundary fit's honest dispersion is its edge-point scatter | CI 0.2–0.5% on the bench runs |
| Corroboration pools split by semantics (tiers / tex / disc-fit) | Mixing full-region and interior-subset areas into one spread sent 24/24 frames to review over a difference of DEFINITION | Review rate 100% → 15–19% with no change to any threshold |
| Gated frames with a known disc are stated as `resting`, not blanked | "No detectable change + known object" is a measurement (area = resting), not an absence | Low-kV frames auto-accept at conf 0.82–0.91; empty-scene behavior unchanged (no ref → no fabrication) |
| Pair mismatches and dips are ANNOTATED, never averaged away | A mismatch usually means the detection changed, not the device; a dip usually IS the event | `ramp_consistency`; flags cluster in the 4.6–5.9 kV band |
| Report text stays ASCII | cp1252 consoles: one `→` crashed the whole diagnostic | UnicodeEncodeError on the analysis PC |
| Per-ray step cut adapts to the scene's median ink contrast (`max(3, 0.35·median)`) | One fixed cut cannot serve ink at 10–25 levels (P3, faint top arc) and 40+ levels (07-23, junk lead edges at 6–8) | Round-2 tables; disc-fit now holds through the P3 5.75 kV frames it refused |
| Incumbent channel gets +0.05 hysteresis, tagged | Near-tied channels flipped on single frames and caused most pair mismatches | Pair mismatches 2–6/run → 0–2 after |
| Same-kV pair agreement folded into conf: +0.05 within CI tolerance, both capped below accept past 2× | The pair is the run's own control — but it certifies against random error only, not correlated error | Round-2 tables; caveat in the epistemics section above |
| A tex patch contained in a valid disc-fit is capped below it | The recorded area is the boundary's, per the active-area ruling; interior wrinkle is supporting evidence | 5.75 kV frames now record the boundary, not the patch |
| The containment cap covers the diff tiers too (2026-07-29) | Same ruling, same geometry: a contained diff patch is supporting evidence; only a region LARGER than 1.2x the fit is a genuine disagreement and still competes | Operator spot-read: 155425 @ 5.25 kV post ranked an 81 kpx2 interior patch (diff-hi 0.76, diff-otsu 0.73) over the correct 161 kpx2 disc-fit (0.70) |
| conf is a review-ordering score, not a probability of correctness | Only the #162 label calibration can make it one; pair-confirm boosts correlated errors too | Epistemics section above |
| The self-audit gates ACCEPTANCE, not ranking: a capped winner keeps rank and area, loses auto-accept | The fit is still the best measurement on offer; the recorded area stays the boundary's, but the audit's contradiction sends it to a human | 2026-07-29 fold; audit_nostep / audit_bias tags |
| Per-frame no-step cap at 15% (audit_nostep_pct), per-run tunable | Sends the interpolated-arc onset frames to review, as specified in the previous handoff | 31 frames capped across six runs, all in the onset band or the 155425 floor |
| A second audit gate on per-frame bias (audit_bias_px, 3 px) | Stale 'resting' claims: all six runs drift −4..−11 px in the 1.5–3 kV band while auto-accepting at conf 0.84–0.99 — the disc creeps out below the diff gate's sensitivity | Stale-resting section above; P3_2 2.0 kV pair at −11 px |
| An audit cap survives pair confirmation | Two frames wrong the same way agree; the audit's per-boundary verdict outranks cross-frame consistency | reconcile_pairs; test_pair_agreement_cannot_lift_an_audit_capped_boundary |
| Labels are full polygons + the machine's candidate at trace time, in an append-only atomic sidecar | IoU must be computable offline without re-detection; a mid-write failure must never destroy accumulated ground truth | #162 spec; edge_labels.json; corrupt file refuses rather than clobbers |
| Manual traces flow through the NORMAL accept path (method 'manual-trace', conf 1.0) | One save path, one CSV semantics; tracing is also the recovery path for frames where the detector honestly gives up | apply_results note 'edge:manual-trace conf 1.00 (user)' |
| accept_conf stays 0.75 until a method-conditional re-calibration after the containment-cap fix | Calibration round 1: conf is anti-calibrated across methods — diff-hi at 0.97–0.99 scores IoU 0.39–0.47 (interior patch, correlated pair boosts), disc-fit at 0.70–0.74 scores 0.82–0.89 | 13 labels, 155425; "Calibration round 1" section |
| accept_conf = 0.75 FINAL at 34 labels; nothing loosened | Raising blocks nothing (wrong high-conf patches already in review via spread/pair); lowering/recovering capped disc-fits rejected — IoU flattered them while the recorded AREA runs −6.9% median vs the human on exactly those frames | "The accept_conf DECISION" section |
| The recover-the-audit-capped-disc-fits idea is REVERSED | IoU 0.85–0.95 coexists with −3..−16% area error at onset; the caps route those frames to the trace pipeline, which is both the fix and the label | Same section; area-error table |
| The IoU >= 0.8 calibration target is validated against a measured human ceiling | Intra-operator repeatability median IoU 0.973 (9 repeat pairs); no machine number gets judged against a bar above ~0.97 | Repeatability ceiling note |
| Manual trace is candidate D: radio/4/D/T opens the tracer, Done STAGES, Accept commits (2026-07-29) | The old commit-on-close asymmetry surprised the operator; one accept idiom for every candidate, and the staged outline renders on the card before committing | #172; test_trace_stages_as_candidate_D_then_accept_commits |
| The #162 label appends at trace-Done, not at Accept | A completed trace is ground truth whether or not it is committed (Done is explicit; Cancel never labels); re-traces append again — repeat labels ARE the repeatability measurement; no operator work can be lost to a navigation slip | Same test: label count 2 after stage+restage, still 2 after Accept |
| Card highlight follows the accepted result, else the radio selection (hot_slot) | Only an accepted result used to set the line weight, so an unreviewed frame drew its default-selected A thin until the radio was clicked | #171; operator report |
| Card outlines 3/2 px, letter tags 20 px bold + solid halo | 1–2 px lines and default-font letters were hard to see on 1080p frames downscaled to the ~780 px card; contact sheet left as-is per scope | #173; rendered-card check on P3_1 @ 5.0 kV |
| Auxiliary windows are modal or SINGLETON, never unbounded (2026-07-30) | Stacked Advanced… dialogs apply stale values last-writer-wins; N tuner processes race their Saves on one setup.txt; the operator could open both without limit | #176; hand-test report; test_aux_windows_are_singletons_not_unbounded |
| The auto-accept stratum is ground-truthed; accept_conf = 0.75 stands with its trusted population validated | First boundary-method labels at conf >= 0.75: IoU 0.94–0.95 at conf 0.94–0.99 (4/4 over target) | Calibration round 4 |
| The audit_bias gate is vindicated at 2.0 kV; "resting-refit" is the follow-up | Trace excess over the operator's own definitional baseline +4.0/+6.5% matches the audit-predicted +3.8/+4.2% creep — stale resting is real, and the fitter can measure it | Round-4 table; the refit section (shipped same day) |
| A +5.2–5.7% human-over-machine edge-definition offset exists on clean frames; the −6.9% onset area evidence decomposes (~5.5% definitional + ~1–2% onset excess) | Repeats measured precision, controls exposed accuracy: the operator traces the soft edge's outer toe, the machine the half-height step; conclusion of the accept_conf decision unchanged (nostep audit + conservatism), its area-evidence line corrected | Round-4 finding 1; do not compare absolute mm² across the two definitions |
| A bias-tripped resting claim is REFIT, not asserted: the fitter runs with the change-map responding gates waived, is audited itself, and wins only clean; the capped claim stays as runner-up (2026-07-30) | Round 4 made the creep a measured fact; measuring beats asserting, and the audit's proof-of-step is exactly the evidence the waived gates were checking for | test_bias_tripped_resting_is_refit_to_the_moved_edge / test_refit_refusal_keeps_the_capped_resting_claim; P3_1 2.0 kV refit +4.1/+4.6% (predicted +3.8/+4.2), P3_2 +9.1/+10.5% |
| Reject = the human verdict that NO defensible measurement exists (occlusion, breakdown debris, corrupt frame): derived columns blank, note 'rejected (no reliable edge)' — distinct from unreviewed (untouched row) and auto-reject (machine found nothing to detect). Wrong-candidates-with-a-visible-edge is a TRACE (candidate D), not a Reject | Operator question 2026-07-30 exposed that the button's post-#162 doctrine was never written down: since the tracer exists, Reject's only remaining legitimate use is "no boundary can honestly be drawn even by hand" — a trace both fixes the row AND labels; a Reject records an examined refusal | apply_results rejected branch; the 6.0 kV wash-out traces (human-human IoU 0.966) prove even extreme frames are usually traceable, so true Rejects should be rare |
| Review-UI geometry flows ONE way (2026-07-31): the canvas sizes the card (contain-fit, 2x upscale cap, tags/line widths in view px), and the fixed side panel sizes its text (pixel-measured tail-first elide, fixed info height) — content never drives geometry | The card sat letterboxed at 780 px in any window (#178) while the panel resized to its widest radio text and slid the buttons out from under a rapid-clicking cursor (#179); both are the same inversion, so the fix is one doctrine, not two patches | Operator labeling-session reports; test_card_tracks_the_view_and_draws_centered / test_side_panel_geometry_is_fixed_across_frames |
| Edge Review has ONE settings-editing path: the Tune button is REMOVED (2026-07-31, operator decision); Advanced… (every knob, tooltips, Apply+Save) is the sole in-review writer of setup.txt. The tuner survives as a development instrument — Multitool SLDEA tab "Tune params…" and deploy/Tune_SLDEA_Windows.bat unchanged | The tuner's per-run threshold hunting is obsoleted for review by the self-calibrating detector (adaptive cuts, ratio thresholds, zero-retune generalization); a second settings writer one click from review was pure accident surface (#176 was found by clicking it) | test_aux_windows_are_singletons_and_tune_is_gone (no Tune affordance; Calibrate stays) |
| Calibrate STAYS: it is the manual half of baseline_disc's refuse-don't-fabricate contract | When the auto-trace refuses, the status bar sends the operator to 📏 Calibrate; without it a refused baseline means no mm² at all (or the flagged activated-frame fallback). Two clicks, modal, zero maintenance | Same operator review 2026-07-31; the 07-23 campaign shows both the detector working unmodified AND refusing correctly on disc-less scenes |
| The 16 mm resting diameter is anchored by the laser-cut CNT application mask — the nominal-diameter error term is CLOSED for this series | Lab confirmation (Anatol, 2026-08-01): the anchor is a machined constraint, not an assumption; residual mask tolerance is common-mode across every device cut by it, so it cancels in cross-device comparisons as well as ratios | SLDEA_MEASUREMENT.md §2.4; absolute mm² now carries only scale trace (~0.8%) + fit CI |

## Repo state you are inheriting

- All of the above is code + tests on this branch; nothing else changed.
- Suites: `test_sldea_edge.py` 43, `test_sldea_diag.py` 16,
  `test_sldea_trace.py` 10, `test_sldea_tuner.py` 8,
  `test_sldea_edge_gui.py` 7 (hot_slot / card_geometry / elide
  headless + the staged-D flow, the #176 singleton guards, #178 view
  tracking and the #179 fixed panel on a real Tk, skips cleanly
  without a display); both `--selftest`s pass.
- `run_tests.py` on the analysis PC: 25/29 — the four failures are
  environmental and pre-existing (`test_arb_bin`, `test_camera_controls`,
  `test_presets_path` expect read-only-dir writes to fail, which Windows
  ACLs don't enforce the way the test assumes; `test_tk_fontfix` fails
  identically on a clean `main` checkout). `test_scope_trace` passes here
  (anaconda has tkinter).
- Python on the analysis PC: `C:\ProgramData\anaconda3\python.exe`
  (3.11, cv2 4.11, numpy 1.26). The PATH `python` (3.10) has no cv2.
- Git history was cleaned on 2026-07-28 (555 MB zip dropped from local
  history; never pushed). `.gitignore` excludes `P3_*/`, `SLDEA_*/`,
  `*.zip` and diagnostic outputs — that only protects you if nobody uses
  `git add -f`.

## How to run the loop

```
python sldea_diag.py 1                        # bench shortcut, either machine
python sldea_diag.py "<path to run>" --out DIR
```

Writes `sldea_diag.txt / .json / .png / _contact.png`. **Use `--out` —
the run folders already contain outputs from earlier sessions and the
default path overwrites them.**

**Read `sldea_diag_contact.png`.** Panel 0 is the baseline with the disc
trace and foil footprint; the rest are ramp frames with kV, method, area,
conf and review state. The statistics said nothing while every outline
sat on the strips; the frames are the check no residual substitutes for.

## Guardrails

- Do not commit run data, the zip, or diagnostic outputs. Never
  `git add -f` in this repo.
- Do not modify `data*.csv` or `setup.txt` in the runs. The diagnostic is
  read-only; `sldea_edge.write_back` and the tuner's Save are not, so if
  you use Edge Review's save path, work on a copy. (This is why the
  known-wrong mm² values in the three CSVs were left in place.)
- Keep `norm_bg: 1` working. Runs tuned under the legacy scalar must
  reprocess identically — the scalar branch in `prepared_diff` is
  untouched and `_paper_mask` only affects `norm_bg: 2`.
- `tex_seg: 0` restores the pre-2026-07-28 diff-only detector if a legacy
  comparison is ever needed.
- The bench PC is Windows with a conda Python; `deploy/Tune_SLDEA_Windows.bat`
  is the launcher and `/diag` runs the diagnostic. Two traps already hit
  and fixed there: `shift` moves `%0` so `%~dp0` must be banked first,
  and Python must never be invoked from inside a `for /f`.
- Report text must stay ASCII: the bench/analysis consoles are cp1252 and
  a single `→` in a verdict crashed the whole diagnostic.

## Verification

```
python tests/test_sldea_edge.py      # 63
python tests/test_sldea_diag.py      # 16
python tests/test_sldea_trace.py     # 16
python tests/test_sldea_tuner.py     # 12
python tests/test_sldea_profile.py   # 20
python tests/test_sldea_telemetry.py # 24  (writer + real-worker wiring)
python sldea_diag.py --selftest out.png
python sldea_tuner.py --selftest out.png
python run_tests.py
```

## Related issues

- #162 — manual boundary tracing: **the tool is built (this session)**;
  the issue stays open until the ~30 operator labels and the
  calibration curve exist.
- #157 — log kV/µA continuously at ≥1 Hz. **Shipped 2026-08-05, pending
  bench smoke** (see the telemetry-sidecar entry at the top): the
  watchdog's 2 Hz samples now go to `telemetry.csv` instead of being
  discarded. Runs captured from now on can be dated electrically; the
  runs already in hand cannot.
- #158 — breakdown detection on a step change rather than an absolute µA
  threshold: **CLOSED** — shipped in #195 and ground-truthed twice
  (2026-08-04 entry).
- #159 — `measured_kV` stops being recorded around snapshot 34. Leading
  hypothesis: the SLDEA path never sets the scope's vertical scale, so
  V_Out eventually leaves the screen and `measure()` returns the 9.9E37
  invalid-measurement sentinel for the rest of the ramp.

## A DRY run reads its SG channel first, and refuses to start while that channel's output is ON (2026-12-02)

**TL;DR:** a DRY run sends nothing to the signal generator, but its
checkbox said "HV OFF" and nothing looked at the generator. Now, with
the generator connected, both start checks read the run's channel and
refuse while its output is ON; with none connected the run starts and
its log line says "SG not checked". The checkbox reads "DRY RUN (sends
nothing to the SG)".

**Observation (#522, a code read of main at 272af3d; no bench event).**

- The checkbox read `DRY RUN — HV OFF` (`_sldea_build_run_row`,
  re-set in `_sldea_dry_toggle`).
- A DRY worker is handed no SG (`sg = self.sg if not dry else None`),
  and every SG check in `sldea_run` sits inside `if not dry:`.
- The start gate refused a DRY run only beside a sweep that was writing
  its channel.
- So a channel left ON at a level by a manual Apply, a stepped capture
  or the front panel stayed live through a run filed as dry, with real
  kV on the DEA. The 2026-09-23 entry ("▶ Run refuses to start beside a
  Webcam-tab sweep") listed this as a follow-up and held it back as new
  instrument I/O.

**Decision.**

- `sldea_dry_sg_refusal(sg, ch)` (module level in gui.py) reads the
  run's channel: `C<n>:OUTP?`, then `C<n>:BSWV?` only when the output is
  ON, to name what it is putting out. These are the two queries
  `_sg_fetch_channel` sends at every connect and Read Instrument; no new
  SCPI string. Under one hold of the SG's I/O lock the input buffer is
  drained first (`_drain`, a read, as the #65 sweep does before its
  read-backs), then both reads are echo-checked (`check_echo=True`). The
  echo check stops a reply to another query passing as this one's; the
  drain discards a late reply to an identical `C<n>:OUTP?` (Continuous
  Logging, a Read Instrument, or this gate's own first call), which the
  echo check cannot tell apart. Without it, a session left one reply
  behind by a timed-out query passed the commit check with the first
  call's OFF on a channel switched ON during the dialogs (adversarial
  review of #522).
- **The drain is bench-unverified on the 4055B.** BENCH_TEST section T
  says of the #65 sweep's drain: "the 4055B never has, and over USB it
  has wedged on unusual traffic before". Until section T step 3 passes,
  this check carries the same risk at every DRY start with the generator
  connected. A wedged box refuses the start (the read fails), and then
  needs a front-panel power cycle; a channel that was ON stays ON until
  then. Kept rather than dropped, because without it the stale-OFF hole
  above is open.
- An output that reads ON refuses the run: "SG CH1 output is ON (DC,
  offset 0.5 V). A DRY run sends nothing to the generator, but the Trek
  can still be live. Switch CH1 OFF first: on the Signal Gen tab press
  Read Instrument, so CH1's Output button shows the state the generator
  is in, then press Output." Read Instrument comes first
  because the Output button flips the state the tab last saw, which for a
  channel switched on at the front panel is OFF, so it would offer ON. A
  read that fails refuses the run too, because an output that cannot be
  read is not known to be OFF.
- The check clears only on a state word of exactly `OFF`. The driver's
  `get_output_dict` reads any word but `ON` as OFF in its `state`, so a
  reply that passes the echo check with no state word (a bare `C1:OUTP`)
  would have been logged as checked OFF. The driver now also returns the
  word itself (`token`), and the gate refuses on anything but `ON` or
  `OFF`, naming the word (owner-relayed review of #522). The driver's
  `state` is unchanged, so the #65 sweep and every other caller parse as
  before.
- In the same driver change (asked for at #524's review), a reply that
  does not carry a LOAD or a PLRT, or carries something else, gives
  `load` / `polarity` None instead of a guessed `HZ` / `NOR`. A guessed
  High-Z understates what a High-Z input such as the Trek sees by up to
  2x when the channel is set for 50 ohm. On the Signal Gen tab an unread
  load shows `--` and blanks the Load field, so Apply, a sweep and a
  preset save refuse until a load is chosen; an unread polarity shows
  `--` and leaves the Polarity field as it was. The 4055B's documented
  reply carries both (`C1:OUTP ON,LOAD,HZ,PLRT,NOR`); a code comment says
  some firmware sends the state alone, which nobody has dated or checked.
- `_sldea_start_conflicts` makes the check for a DRY run with the SG
  connected, so both gate calls do: the one at the top, before any
  question, and the commit re-check, which asks nothing. A channel
  switched ON while the start dialogs were open is refused at the commit
  point.
- A Signal Gen tab command in flight (`sg-io`) now holds off a DRY run
  with the SG connected, as it already held off a LIVE run, and before
  any read: an Output ON landing after the read would switch the channel
  on behind the check.
- With no SG connected nothing is read and the run starts. Its start
  line in run.log ends `[SG not checked: not connected]`; a checked run's
  ends `[SG CH<n> checked: output OFF]`. LIVE runs are unchanged.
- With no SG handle while an instrument connect is in flight
  (`connect`), the DRY run is held off instead: the SG's Reconnect drops
  its handle while it works, and a channel left ON stays ON through it,
  so "not connected" would be a guess.
- A sweep already refusing the run on its own channel (the Webcam tab's
  or the Signal Gen tab's) skips the read: it would only queue behind the
  sweep's writes and add a second reason.
- The checkbox says only what the software controls: `DRY RUN (sends
  nothing to the SG)`. The software cannot switch the Trek's HV off.

**Why refuse, not ask.** A sweep on the run's channel already refuses a
DRY run because "a DRY run started now would not be dry". A channel left
ON is the same state after the sweep has gone. A "start anyway" would
file a run as dry that is not.

**Cost.** The reads run on the Tk thread: the gate is synchronous, and
nothing between the commit check and the run's claim may yield to Tk.
How long they take on the bench is not measured; the drain alone waits
its 60 ms read timeout on an empty buffer, at each gate call. Against a
generator that does not answer, the window is held first for the wait
for the lock (another thread, such as Continuous Logging, may be in its
own query on the same dead link: up to the driver's timeout,
`BK4055B.TIMEOUT_MS`, 5 s), then for this gate's own `OUTP?` timeout
(5 s), and the run is refused. A link that dies while the start dialogs
are open costs the same again at the commit re-check. tk_stall logs
such freezes. No deadlock: no thread holds the SG's lock while it waits
on Tk.

**Left as is (review of #522).**

- Only the run's own channel is read, as the issue asks. A run whose SG
  CH box names CH2 while the Trek is wired to CH1 is not caught.
- The #65 sweep's OFF read-back still uses the driver's `state`, so a
  reply there with no state word reads as OFF. That is the sweep's code,
  outside #522.

**Not covered.**

- The Signal Gen tab's Output, Apply and Fire during a DRY run: the
  LIVE channel lock (`_sg_live_locked`) does not cover a DRY run's
  channel, and only the #65 sweep reads `_sldea_dry_ch`. The front panel
  is outside the software altogether.
- Bench verification (#369), after section T step 3 has passed (the
  drain): with Trek HV off, leave CH1 ON at 0.5 V and press ▶ Run in
  DRY; the start is refused and names CH1. Then switch CH1 OFF and press
  ▶ Run again; the run starts and run.log's start line ends
  `[SG CH1 checked: output OFF]`.
