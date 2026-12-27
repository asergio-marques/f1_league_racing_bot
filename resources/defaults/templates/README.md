# templates/

The sixteen default templates, one per image type. The bot looks for them here unless a
server points it elsewhere with `/images config template-directory`.

| File | Draws |
|---|---|
| `calendar_template.svg` | The season calendar of a division |
| `lineup_template.svg` | The lineup of a division |
| `results_qualifying_template.svg` | A qualifying classification |
| `results_race_template.svg` | A race classification |
| `standings_drivers_template.svg` | The drivers' championship |
| `standings_constructors_template.svg` | The constructors' championship |
| `attendance_template.svg` | The attendance sheet of a division |
| `rsvp_template.svg` | The check-in call for a round |
| `weather_p1_template.svg` | Phase 1 forecast |
| `weather_p2_template.svg` | Phase 2 forecast, non-sprint |
| `weather_p3_template.svg` | Phase 3 forecast, non-sprint |
| `weather_p2_sprint_template.svg` | Phase 2 forecast, sprint round |
| `weather_p3_sprint_template.svg` | Phase 3 forecast, sprint round |
| `weather_mystery_template.svg` | The mystery-round notice |
| `verdicts_template.svg` | A verdict card: a stewards' verdict or an attendance sanction |
| `verdict_banner_template.svg` | The header of a batch of verdicts |

Qualifying and race are separate files, as are the two championships and the attendance
sheet and check-in call — each pair shares too few columns to share one. A sprint and a
feature session of the same kind *do* share a template, told apart by the session-name field
alone, and so do the three kinds of verdict, which are told apart by the stage, the session
and the footer's `verdict_kind` field: that field reads "Attendance Sanction" on a sanction and
"Stewards' Verdict" on a penalty or a correction, in that casing, the converter not changing it.
A sanction's session line reads "Round". A template without `verdict_kind` draws without a footer
naming the kind.

## What a drawing file has to hold

**The bot fills a blank by its `id`.** A text element with `id="division_name"` receives the
division's name, and an image with `id="track_flag"` the flag. Each kind of picture has its own
list of blanks, some mandatory and some optional, and the image specification holds every list, in
a table under the picture's name: [calendar](../../../docs/wip-specs/image_module_specification.md#calendar-image-generation),
[lineup](../../../docs/wip-specs/image_module_specification.md#lineup-image-generation),
[results](../../../docs/wip-specs/image_module_specification.md#results-image-generation),
[standings](../../../docs/wip-specs/image_module_specification.md#standings-image-generation),
[attendance sheet](../../../docs/wip-specs/image_module_specification.md#attendance-image-generation),
[check-in call](../../../docs/wip-specs/image_module_specification.md#check-in-image-generation),
[forecasts](../../../docs/wip-specs/image_module_specification.md#weather-image-generation),
[verdicts](../../../docs/wip-specs/image_module_specification.md#verdicts-image-generation) and
[verdict banner](../../../docs/wip-specs/image_module_specification.md#verdict-banner-image-generation).
A file missing a mandatory blank, or holding one that belongs to another picture of the same module, such as a race's column in the
qualifying file, is refused, and
`/images template …` names the blank. A misspelt optional blank is not reported: it stays as you drew it.

- **Everything else is yours.** Layers, backgrounds and names of your own are left alone, so build
  the file however suits you. The one thing checked is a linked picture, whose file must be
  on the machine; a path with no leading slash is read from the bot's own folder. It is checked as the
  picture is drawn, so run a preview.
- **What repeats is numbered from 1, with no gaps:** `row_1_position`, `row_2_position`;
  `team_1_name`, `team_1_driver_1_name`. The bot counts them in your file. Draw as many as your
  largest division needs: a surplus one is removed (a spare reserve's place is left empty), and one too few is refused, naming who would
  have been left out.
- **Wrap a blank and its label in a group**, `row_<x>_group` or `race_name_group`, and the label
  leaves the picture with the blank whenever there is nothing to put in it. Leave nothing outside
  the group of a row that you would mind seeing on a short table.
- **The lineup numbers its teams by their place in the division**, alphabetical by full name, so one
  file serves every division. Draw no `reserve_` blank at all and reserves are never shown.
- **The two results files are not interchangeable.** Qualifying has `row_<x>_best_lap`,
  `row_<x>_gap` and an optional `row_<x>_tyre`; a race has `row_<x>_time`, `row_<x>_fastest_lap` and
  `row_<x>_ingame_penalty`.
- **The headings of the two sanction columns** go in `postrace_penalty_group` and
  `appeal_penalty_group`, which are removed while that review is still open. Declare neither and the
  headings always stand.
- **A forecast file needs room for the longest round it serves:** four sessions in a sprint file and
  two in the other and, for the final forecast, three weathers to a session in the sprint file and
  four in the other.

## The banner is the heading of a card with nothing under it

`verdict_banner_template.svg` is 1200 × 304 where every other file is 675 or taller, and that is
the whole of what it is: the masthead of a verdict card — the same eyebrow, the same
140 / 188 / 220 / 252 rhythm, the same rule — and then it stops. Banner and cards read as one run
in the channel because they open the same way.

It declares two mandatory fields, `division_name` and `round_number`, and four optional ones:
`season_number`, `division_tier`, `race_name` and `track_flag`, each in its own `_group`. It
declines `country_name`, which the catalogue admits — the flag says the country and writing it
out as well would say it twice, which is the same choice the forecasts make.

**The round takes the headline and the grand prix the line beneath it**, which is the opposite way
round from a forecast. Do not swap them back. `race_name` is read from the track record the round's
circuit matches, so a round matching none loses it — along with the flag and the country — and a
file whose headline was the grand prix would go blank across most of its band exactly when it had
least else to say. The round is the one thing a banner always knows, so the round holds the
headline. The verdict card orders the same two facts the same way.

## The verdict template wraps its prose

`verdicts_template.svg` is the only shipped template with **wrapped** fields, and the only
one drawing text a person wrote rather than a value the bot computed. `description` and
`justification` each declare `shape-inside` naming a rectangle below them — `description_shape`
and `justification_shape` — and it is those rectangles, not the text elements, that decide how
much prose fits.

- **The rectangle is the field.** Its width is what the text wraps against; its height divided
  by the field's `line-height` is how many lines it may occupy. It carries no fill and no
  stroke and is never drawn: it is there to be moved, not seen. Narrowing one is how you take
  a measure down to something easier on the eye; the cost is fewer characters before a long
  verdict starts shrinking.
- **`line-height` is required and is not guessed.** A wrapped field without one is refused the
  moment you name the file. The bot will not substitute a leading, because the number it chose
  would silently decide how much of a steward's prose your league sees.
- **Keep the height a whole multiple of the line height.** The packaged file uses 156 ÷ 26 = six
  lines. Changing either number changes the budget.
- Long prose is set down half a pixel at a time until it fits. Passing below half the declared
  size raises a note naming the field, but **stops nothing** — the text is never cut and no
  ellipsis is ever drawn. Because the leading falls with the size, a field set smaller holds
  *more* lines rather than the same number spread wider.

`penalty` may be wrapped the same way. It is a single unbounded line in the packaged file,
which relies on sanction descriptions staying as short as they are today.

## Every other field declares its room in CSS

Prose aside, a field states the room it has with two properties on the text element itself —
no rectangle, no extra node:

- **`inline-size`** is the width it may use.
- **`max-lines`** is how many lines it may take. Leave it out and the field takes one.

A value too wide is broken at word boundaries up to that budget, and then set down half a
pixel at a time until it fits. **Nothing is ever cut.** A circuit whose name will not fit is
drawn small, not shortened to something that names no circuit.

The lines are centred on the `y` you drew the field at, so a field that takes one line sits
exactly where you put it and one that takes two grows half a line either side. That is what
lets you bound a field without moving anything else on the drawing.

Two rules to keep in mind when raising a budget above one:

- **`line-height` is required** for a field that may wrap, exactly as it is for prose, and the
  bot refuses the file without it rather than guessing a leading.
- **Leave the vertical room yourself.** The bot measures a field against its own box and knows
  nothing of what you drew above or below it. `max-lines:2` on a field with room for one turns
  a sideways overlap into a downward one. The packaged weather and check-in files moved their
  round label up and their subtitle row down to win that room; the calendar grew its cards from
  88 px to 152 px, and its row pitch from 104 px to 168 px. It also widened its cards from 528 px
  to 676 px to carry a circuit map and a flag standing the full height of the text between them,
  so the canvas it declares went from 1200 × 876 to 1496 × 1260.

**A box must also clear whatever is drawn beside it**, which is a width, not a height. In the
packaged files the grand prix name stops short of the flag slot, the circuit stops short of the
country, and a weather title stops short of the rain-probability figure and the artwork plate on
its right — which is why the same `.track` class carries a different `inline-size` from one
weather file to the next. Widen one of these and it will run under the picture next to it.

## The font is declared once, and inherits

Every packaged file states its stack once, as a `font-family` on the root `<svg>`:

```
font-family="Inter, 'Segoe UI', 'DejaVu Sans', Arial, sans-serif"
```

A field carrying no `font-family` of its own takes the nearest one above it — the root, or any
group in between — and a field's own declaration overrides what it would inherit, whether that
declaration is a presentation attribute, a CSS rule or an inline style. Restyling a whole file is
therefore one edit, and setting one section apart is a `font-family` on the group holding it.

**The stack is the whole of the fallback.** The first family the machine carries is the one used,
and the bot measures against the same family the rasteriser draws with — which is the point of
declaring it where both can read it. A generic name closing the stack (`sans-serif`) leaves the
last word to the host, and the host answers differently on Windows and on Linux, so a file that
must come out identical everywhere names a face installed everywhere.

`font-weight` and `font-style` inherit the same way, and measurement follows both. The box
properties above do **not** inherit — `inline-size`, `max-lines` and `shape-inside` each bound one
field, and a group declaring one would otherwise re-bound every field beneath it.

## The three season sheets name an occasion, not a round

`standings_drivers_template.svg`, `standings_constructors_template.svg` and
`attendance_template.svg` carry a single mandatory `classification_label` field where they used to
carry the word `ROUND` as chrome beside a `round_number` field. It holds the whole phrase — `After
Round 10`, `Opening Classification`, `Final Classification`.

A season publishes its classification on three occasions: when it is approved, after each round,
and when it completes. The word drawn as chrome carried no id, so the fill engine could reach
nothing but the numeral beside it, and such a heading could only ever say the middle of the three.
One addressable field says all three, and the two sheets share it so that a division's standings
and its attendance record cannot describe the same moment differently.

`round_number` is no longer a field of any of the three. The other files about one round, eleven of them, keep it: one
round is what they name. A file declaring the wrong one of the two
is refused as the wrong file for its slot, in either direction.

Two fields empty themselves at a season boundary, quietly: `race_name` on all three, no grand prix
having been run at the opening and the final sheet being about the season rather than the last
race, and `result_status` on the standings at the opening alone, the final sheet resting on results
that are settled and naming them. Neither raises a notice — an emptied field here is what the
occasion determined, not a shortcoming of the file.

The phrase is set in the same `roundlbl` class the numeral was, its letter-spacing brought down
from `.20em` to `.04em`: a sentence in a caps register reads as neither. Give it an `inline-size`
that clears whatever stands to its right — `result_status` at the far edge on the standings, the
point-limit plate on the attendance sheet.

## A grid veils a cancelled round at its heading

`standings_drivers_template.svg`, `standings_constructors_template.svg` and `attendance_template.svg` each draw a
`round_<z>_cancelled` group for every one of their twelve rounds: a near-opaque dark panel over the
round's heading, with a red cross across it. The bot keeps it on a round that has been cancelled and removes it
from the others, so a league reading the picture can tell a called-off round from one yet to be raced.
The panel covers the round's number and flag; the cells of a cancelled round are empty as they are
for any round not raced.

The overlay is last in its round's group and left of that round's horizontal crop point, as the
checks for it require: a grid is cut across, so an overlay at or right of the point would be cut
away with the rounds the cut removes. A league's own grid may declare none; it is then drawn as it
was, a cancelled round looking like one not yet raced.

## The constructors grid names no driver

`standings_constructors_template.svg` draws two results per round for each of a team's cars —
sprint and feature — and **no driver name beside them**. Twelve rounds of that grid leave a name
about 70 px, which is not a width a name can be read at whatever size it is set in; the cars of a
row are told apart by the car number in the classification on the left instead. Dropping the
column took the file from 2000 px wide to 1128 px, which is the greater part of why it is now
legible.

The field itself has not gone away: `row_<x>_round_<z>_driver_<w>_name` is optional, exactly as
the lineup's reserve slots are, so a league that wants it may draw it in its own file and widen
the round pitch to suit. The packaged file simply declines it.

## The highlight chips on a standings grid

Both standings files stand **three** `<image>` slots beneath each race cell, before the
`<text>` so they paint under it, and all three share one box:

    row_<x>_round_<z>_<sprint|feature>_race_background      the plate
    row_<x>_round_<z>_<sprint|feature>_race_fastest_lap     top-left corner
    row_<x>_round_<z>_<sprint|feature>_qualifying_mark      top-right corner

and the constructors file the same under `..._driver_<w>_...`. They draw the **marker**
class — the same folder as the three position-change markers and the two attendance marks — so
what a mark looks like is artwork in that folder and not a colour written into the template.

The **datum** names the session: a race cell asks for `race_p1`, a qualifying one for
`qualifying_p1`, because one folder holds both sets. The **kind** does not — the stylesheet
selectors below stay `.highlight_p1_text`, so a template written before the files were renamed
still colours its numerals correctly.

They share a box deliberately: **where** a mark sits is the artwork's business. The plate fills
its box, the packaged `race_fastest_lap.svg` draws a triangle into the top-left of its own, and
`qualifying_p1.svg` and friends into the top-right. Redraw a file and its mark moves, with no
template to edit. Giving each a corner-sized slot instead would freeze that arrangement into
several thousand elements a league could not restyle.

The **qualifying mark hangs off the qualifying session's name though it is drawn over the race
cell**, because it marks the qualifying result. The raised qualifying figure shares one text
chunk with the race result and has no position of its own, so nothing can be drawn behind it —
a corner of the race cell is what can be, and that is what made qualifying markable at all. The
top-right is the corner nearest that figure.

All three are authored with **no href**, which is why a cell earning no highlight draws nothing
and is never removed: an `<image>` carrying no reference draws nothing, and removing the slot
instead would put thousands of identifiers into every fill spec.

All three carry `preserveAspectRatio="none"`, which is what makes the file stretch to the slot
rather than being letterboxed inside it — the drivers chip is 52 × 22 and the constructors chip
52 × 18, shapes fixed by two different row bands, and the position-change markers beside them in
the same folder are square. Draw artwork that survives being stretched.

`marker` is the **only** class whose slots may carry that declaration: a slot of any other
class declaring it is refused outright, whatever its shape. Were it merely ignored, a template
declaring it of every driver portrait slot would sail past the shape check and draw every face
in the league squashed.

The shape check ignores `marker` entirely, precisely because it holds both kinds at once. It
ignores one other class, for an unrelated reason — `division_logo`, added 2026-09-02, whose
files come one per division rather than one per class, so two slots of it on one template need
not agree. That class may not stretch: freedom from one shape is not licence to distort.

What remains in each file's `<style>` is the **ink**: `.highlight_p1_text` and friends colour
the result itself, and `.highlight_p1_sup_text` the raised qualifying figure, which sits on the
*plate* and would otherwise keep its grey `.sup`. A file cannot colour text drawn over it, so
these cannot move to the artwork.

**Only the background takes ink; neither corner mark does.** Both occupy a corner while the
numerals sit inboard over the plate, so the plate is the only thing they are read against. This
was learnt twice: the fastest lap kept taking the ink after it became a triangle and painted
white numerals onto a gold plate, and the qualifying mark did the same onto the bare row band.
A template may still name `.highlight_fastest_lap_text`; the render ignores it.

## The mark on an attendance total

The attendance sheet stands one `<image>` slot beneath each driver's total, before the `<text>`
so it paints under it:

    row_<x>_points_background

It draws the **marker** class as the standings chips do, out of the same folder, and follows the
same three rules: authored with no href, so a driver earning no mark draws nothing and the slot
is never removed; `preserveAspectRatio="none"`, so the file stretches to the 36 × 24 box rather
than being letterboxed into it; and the artwork decides what the mark looks like, the template
deciding only where it sits.

Two files answer it — `attendance_limit_near.svg` for a driver within two points of the point
limit and `attendance_limit_reached.svg` for one who has reached it. The packaged pair is amber
and red at the **same weight**, told apart by hue rather than by strength: a warning drawn as a
fainter red reads as a weaker version of the sanction, which is not what it means. No stylesheet
rule goes with them: the total is white and stays white, both marks being washes that fade to
nothing rather than plates.

## The point limit block

The sheet declares **one** limit block, not one per functionality:

    limit_group      the block, removed whole when no limit is set
    limit_label      "RESERVE AT" or "SACKED AT"
    limit_value      the number

The label is a field rather than fixed chrome because a league can only have one limit — the
auto-reserve and auto-sack commands refuse each other — so a file declaring a block for each
would always draw one and delete the other, leaving a hole beside the survivor. The unit sits in
its own `<tspan>` inside the value's element, as the heading composes SEASON and its number.

The class is **closed**, so deleting a file from a league's folder does not suppress that mark —
the packaged file is drawn in its place, which is the rule that makes a fresh clone work. A
league suppresses one mark by supplying a fully transparent SVG under that name, and the whole
feature by deleting the slots from its template.

## The grid is 54 px per column

Both files run their season grid from x=460 at a round pitch of 110 — two 54 px session columns
and a 2 px gutter — which puts the canvas at 1828 wide.

The 54 is not arbitrary. A result cell may be asked to carry an outcome literal with another
raised beside it, `DSQ` over `DSQ`, which measures about 46 px in the font the Raspberry Pi and
CI resolve. The columns were 32 and 24, so that pair overran into the next round — invisibly,
because SVG text simply overruns and reports nothing. Narrow them again and it will.

`tools/relayout_standings_grid.py` computes the whole grid from those constants and is
idempotent; `tests/image/test_image_standings_geometry.py` asserts the shipped files against the
same numbers from the other side, including a rasterised check that no text reaches a divider.

## None of these files draws a division logo, and yours may

`division_logo` is an optional whole-graphic field every one of the sixteen catalogues admits,
and which no file here declares. Add an `<image id="division_logo">` to a copy of any of these
templates and the bot fills it from `resources/league/division-logos/`, keyed on the division's
name — `Division 1` looks for `division_1.svg`.

## None of these files declares a colour slot, and yours may

The same shape, for colour rather than artwork. A league may run one file across every tier and
have each drawn in its own colour, by marking an element with a class naming a slot:
`colour-fill-<slot>` paints its fill, `colour-stroke-<slot>` its stroke, `colour-stop-<slot>` a
gradient stop. The remainder of the class is the slot id, which the league invents.

Every one of the sixteen kinds admits slots and none requires them, so a file declaring none —
which is every file here — is unaffected. The colours themselves are configured per division with
`/images config per-tier-set-colour`, behind a toggle that is off by default.

**A slot needs a colour to fall back on.** The injected stylesheet is placed after the ones a
template declares and so wins on document order, but only once a colour is actually configured and
the feature switched on. A class with nothing behind it draws black.

Two forms do that. `fill="#3DD6F5" class="colour-fill-accent"` keeps the literal on the element;
or the template declares `.colour-fill-accent { fill:#3DD6F5 }` in its own `<style>` and the
element carries the class alone. The second states each colour once rather than on every element
and is what the league templates under `resources/league/templates` use — see `_build/brand.py`,
where the palette and its slots are one table. Either way the file rasterises exactly as it did
before any of this existed.

Note that a class rule does **not** reach a `<stop>` in Inkscape — the module writes those into the
stop's inline style instead, which is why `colour-stop-` is its own prefix rather than a use of
`colour-fill-`.

Three things separate it from every other image field, and all three follow from its being
decoration a league opts into rather than data the bot went looking for:

- **It is never mandatory**, on any template. Leaving the id out is not a fault, which is what
  keeps these sixteen files valid without it.
- **Nothing is reported when a division has no logo.** The packaged `fallback.svg` for the
  class has nothing drawn in it, and unlike every other class, drawing it raises no notice at
  all. A misnamed file is therefore silent too.
- **It is held to no shape.** Two logo slots on one template may be any two shapes, because a
  league supplies one file per division rather than one per class. It still may not carry
  `preserveAspectRatio="none"` — see the marker section above for why that stays exclusive.
