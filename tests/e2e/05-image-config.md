# 05 — The image configuration

Restores the base and works through the image module's configuration: the template folder and
the template filenames, the eight asset folders, an output switched off and on, the fastest-lap
colour, the per-tier colours and the driver portraits taken from Discord. Most changes are checked
by an `/images test` preview, as the PNG Discord shows. The time zone, the clock and the date format
are `04-settings-and-teams.md`'s. Read [the README](README.md) first for the step
format and how to report a failure, and run [`00-base.md`](00-base.md) first: this spec reuses
its **Fixture** throughout.

Its script, `tools/e2e/specs/spec_05_image_config.py`, runs these steps by itself, by the same numbers: change the two
together. It runs the commands for the host as they are written here.

Nothing here completes the season or switches test mode off, so the base's backup survives the
run.

## Conventions in this spec

As in `00-base.md`: every command is run in `#bot-commands`, as you, unless the step says
otherwise; **Reply:** is the outcome of the change; `<you>` in a log line is your display name and
mention.

**A refusal** answers you alone and writes one line to `#bot-log`:

```
⛔ `<the command>` refused for <you> — <the reply's first line, without its mark>
```

A step gives that line as **Log:**.

**`<checkout>`** is the absolute path of the bot's checkout — the folder holding `src/` and
`resources/`. Every image folder is resolved against it, whatever folder the bot was started
from, and a reply that says `Searched:` names an absolute path under it.

**The commands for the bot host** (steps 3, 4, 12, 16 and 31) are each pasted whole into a shell opened
in the bot's checkout, a new one each time or the same. Each stands in brackets, so it leaves the shell in the
folder it was opened in, and stops at the first line that fails.

**A preview** answers you alone, after a moment, with its pictures attached, in the shape
[`00-base.md` Part D, "Previews"](00-base.md) gives: a header
`**Preview — <title>** for `<division>`, round <R> — season 1` (no round for the calendar and the
lineup), a `✅ <label>` line per picture, and, where the render fell back on anything, a
`⚠️ **Image notices**` section, each picture under its name with a link, the same block being
written to `#bot-log`, in one message opening with you and the preview's command and, for each
picture, a block headed `Image render notices — <label> — <division>, round <R>:`. A step below says
what the **picture** shows and quotes the reply only where it differs from that shape. A preview
changes nothing and writes no log line of its own.

**Look at every picture as a PNG**: save the attachment off Discord and open the file. Never
judge one in a browser, and never open a template's SVG in one: the rasteriser draws what a
browser hides.

**Artwork.** The base may hold the league's own artwork in `resources/league/` (`00-base.md`
step 1). This spec never overwrites or deletes any of it: what it adds goes into a folder of
its own, `resources/league/e2e/`, which Part G removes whole, and the one file step 16 drops into
`resources/league/teams/` to show the ordinary way is set aside first where the league has one
of that name, and put back in Part G. Every file it adds is solid green
(`#00C853`), so where it is drawn is plain on the PNG, but for step 12's fallback, which is
magenta (`#FF00FF`).

---

## Part A — Restoring the base, and a picture to compare against

1. **Restore the base**, as [the README](README.md) sets out under "Restoring the base", and
   reload Discord.

2. **Do:** `/images test calendar division:Division 1`

   **Expect:** title `Calendar`, one picture, `✅ Calendar`. On the PNG: the heading underlined by
   a thin **red** rule across the full width; Division 1's three rounds, round 1 Silverstone
   Circuit dated `Thu 01 Mar 2035` at `20:00 UTC`, round 2 Hungaroring on 08 Mar, round
   3 the mystery round on 15 Mar; nothing at the right-hand end of the band holding `Race Calendar`, below the heading rule. Save it as the
   picture the later steps compare against.

### The files a league puts in place

3. **Prepare the league's template folder by hand**, on the bot host. The folder holds a copy of each
   of the sixteen templates the bot ships under its own name, a second copy named `e2e_<name>` whose
   heading rule is drawn green, and two files that are not usable templates:

   ```
   (
   set -e
   mkdir -p resources/league/e2e/templates
   cd resources/league/e2e/templates
   for f in ../../../defaults/templates/*_template.svg; do
     name=$(basename "$f")
     cp "$f" "$name"
     sed 's/y="93" \(width="[0-9]*"\) height="3" fill="#E8113C"/y="93" \1 height="3" fill="#00C853"/' "$f" > "e2e_$name"
   done
   sed -i 's|<rect x="0" y="0" width="1496" height="1260" fill="#0B0D10"/>|<rect class="colour-fill-accent" x="0" y="0" width="1496" height="1260" fill="#0B0D10"/>\n  <image id="division_logo" inkscape:label="division_logo" x="1360" y="108" width="88" height="88" preserveAspectRatio="xMidYMid meet"/>|' e2e_calendar_template.svg
   printf '%s\n' '<svg xmlns="http://www.w3.org/2000/svg" width="1300" height="900"><g></svg>' > e2e_broken.svg
   printf '%s\n' '<svg xmlns="http://www.w3.org/2000/svg" width="1300" height="900" viewBox="0 0 1300 900"><rect width="1300" height="900" fill="#0B0D10"/></svg>' > e2e_blank.svg
   )
   ```

   What each league file is for:

   | File | Made from | What it tests |
   |---|---|---|
   | the sixteen `<kind>_template.svg` | a plain copy of what ships | a league folder holding every template; "back to the default" names these |
   | the sixteen `e2e_<kind>_template.svg` | the copy, its heading rule `#E8113C` → `#00C853` | naming a league template: the rule under each picture's heading turns green |
   | `e2e_calendar_template.svg`, besides | the page background marked with the colour slot `accent` (`class="colour-fill-accent"`), and an 88 × 88 image box with the id `division_logo` at the top right | per-tier colours (Part E) and division logos (Part C) |
   | `e2e_broken.svg` | not well-formed: a `<g>` never closed | a malformed template |
   | `e2e_blank.svg` | a well-formed SVG with a canvas and nothing to fill | a drawing missing what a template must carry |

   **Expect:** `ls resources/league/e2e/templates` lists the sixteen
   `<kind>_template.svg`, the sixteen `e2e_<kind>_template.svg`, `e2e_broken.svg` and
   `e2e_blank.svg` — 34 files. `grep -c 00C853 resources/league/e2e/templates/e2e_lineup_template.svg` prints
   `1`; `grep -c division_logo resources/league/e2e/templates/e2e_calendar_template.svg` prints `1`.

4. **Prepare the league's artwork folders by hand**, on the bot host. Each file is a solid
   green rectangle at the size the class is drawn at (`resources/README.md`), named by the
   lookup rule there — trim, lowercase, strip accents, every run of other characters one
   underscore:

   ```
   (
   set -e
   cd resources/league
   mkdir -p e2e/teams e2e/flags e2e/drivers e2e/tracks e2e/markers e2e/weather e2e/tyres e2e/division-logos
   box() { printf '<svg xmlns="http://www.w3.org/2000/svg" width="%s" height="%s" viewBox="0 0 %s %s"><rect width="%s" height="%s" fill="%s"/></svg>\n' "$2" "$3" "$2" "$3" "$2" "$3" "$4" > "$1"; }
   box e2e/teams/alp.svg 120 120 '#00C853'
   box e2e/flags/united_kingdom.svg 120 80 '#00C853'
   box e2e/drivers/9000000000000000001.svg 120 120 '#00C853'
   box e2e/tracks/silverstone_circuit.svg 120 120 '#00C853'
   for n in position_change_gained position_change_lost position_change_none; do box e2e/markers/$n.svg 64 64 '#00C853'; done
   for n in sunny mixed rain clear light_cloud overcast wet very_wet; do box e2e/weather/$n.svg 64 64 '#00C853'; done
   for n in soft medium hard intermediate wet; do box e2e/tyres/$n.svg 64 64 '#00C853'; done
   box e2e/division-logos/division_1.svg 88 88 '#00C853'
   )
   ```

   | Folder | File | Size | Why that name |
   |---|---|---|---|
   | `e2e/teams` | `alp.svg` | 120 × 120 | a badge is keyed on the team's **shorthand**: `ALP`, Alpha Racing |
   | `e2e/flags` | `united_kingdom.svg` | 120 × 80 | a flag is keyed on the **country**: British Adam Archer, and Silverstone's round |
   | `e2e/drivers` | `9000000000000000001.svg` | 120 × 120 | a portrait is keyed on the Discord user id: Adam Archer |
   | `e2e/tracks` | `silverstone_circuit.svg` | 120 × 120 | a circuit map is keyed on the track's **name**: Division 1's round 1 |
   | `e2e/markers` | `position_change_gained.svg`, `position_change_lost.svg`, `position_change_none.svg` | 64 × 64 | the three standings movement markers |
   | `e2e/weather` | `sunny`, `mixed`, `rain`, `clear`, `light_cloud`, `overcast`, `wet`, `very_wet` (`.svg`) | 64 × 64 | every weather icon the forecasts draw |
   | `e2e/tyres` | `soft`, `medium`, `hard`, `intermediate`, `wet` (`.svg`) | 64 × 64 | every compound |
   | `e2e/division-logos` | `division_1.svg` | 88 × 88, the box `e2e_calendar_template.svg` gives it | a logo is keyed on the division's **name**; Division 2 is left without one on purpose |

   **Expect:** `find resources/league/e2e -name '*.svg' -not -path '*/templates/*' | wc -l` prints `21`.

---

## Part B — The templates

The template folder is the one image folder with nothing behind it: the bot ships its templates
in `resources/defaults/templates`, but once a league names a folder of its own, that folder is
the only place a template is looked for. So `/images config template-directory` checks every
template the switched-on outputs need before it stores anything, and every `/images template`
command checks the file it names. A filename is always a file **inside** the configured folder.

### The folder

5. **A refusal: a folder that is not there.** **Do:**
   `/images config template-directory directory:resources/league/no-such-folder`

   **Expect:**
   - **Reply**, after a moment:
     ```
     ❌ **Template directory** was **not** changed — `resources/league/no-such-folder` does not hold every template the bot needs for the outputs you have switched on.
     The previously configured folder is still in force.

       ↳ **Calendar**: the folder your drawings live in can't be found. Point the bot at the right folder with `/images config template-directory`.
       ↳ **Lineup**: the folder your drawings live in can't be found. Point the bot at the right folder with `/images config template-directory`.
       …

     Searched: `<checkout>/resources/league/no-such-folder`
     ```
     sixteen `↳` lines in all, one per template, in the order `/images config view` lists them, every one alike
     but for its label: all nine outputs are on, so all sixteen templates are needed.
   - **Log:** ``⛔ `/images config template-directory` refused for <you> — **Template directory** was **not** changed — `resources/league/no-such-folder` does not hold every template the bot needs for the outputs you have switched on.``

6. **Do:** `/images config template-directory directory:resources/league/e2e/templates`

   **Expect:**
   - **Reply:**
     ```
     ✅ **Template directory** set to `resources/league/e2e/templates`.
     ✅ Every drawing the outputs you have switched on need is present and valid.
     Searched: `<checkout>/resources/league/e2e/templates`
     ```
   - **Log:**
     ```
     <you> | /images config template-directory | Success
       Template directory: resources/league/e2e/templates (was resources/defaults/templates)
     ```

   **Then do:** `/images test calendar division:Division 1`

   **Expect:** the same picture as step 2, the heading rule still **red**: the folder's
   `calendar_template.svg` is a plain copy of what ships, and the stored filename is still
   `calendar_template.svg`.

### One template, named and refused

7. **Do:** `/images template calendar filename:e2e_calendar_template.svg`

   **Expect:**
   - **Reply:**
     ```
     ✅ **Calendar** template set to `e2e_calendar_template.svg`.
     ✅ Valid.
     ```
   - **Log:**
     ```
     <you> | /images template calendar | Success
       Calendar template: e2e_calendar_template.svg (was calendar_template.svg)
     ```

   **Then do:** `/images test calendar division:Division 1`

   **Expect:** step 2's picture with the heading rule drawn **green**. The page background is
   unchanged, `#0B0D10`: per-tier colours are off, so the `accent` slot marked on it takes no
   colour. The 88 × 88 logo box at the right-hand end of the band holding `Race Calendar`, below the heading rule, draws nothing and no
   notice names it: `resources/league/division-logos` holds no `division_1.svg` (unless the
   league's own artwork put one there, in which case it is drawn).

8. **A refusal: a malformed template.** **Do:** `/images template calendar filename:e2e_broken.svg`

   **Expect:**
   - **Reply:**
     ```
     ❌ **Calendar** template was **not** changed — not a valid SVG file — an opening tag and its closing tag do not match at line 1
     The previously configured filename is still in force.
     ```
   - **Log:** ``⛔ `/images template calendar` refused for <you> — **Calendar** template was **not** changed — not a valid SVG file — an opening tag and its closing tag do not match at line 1``

### Every other kind

9. **Another picture's template.** **Do:**
   `/images template results-race filename:results_qualifying_template.svg`

   **Expect:**
   - **Reply:**
     ```
     ❌ **Results — race** template was **not** changed — it declares `row_10_best_lap`, `row_10_gap`, `row_10_tyre`, `row_11_best_lap`, `row_11_gap`, `row_11_tyre`, `row_12_best_lap`, `row_12_gap`, and 58 more, which belong to the **Results — qualifying** template. This looks like the wrong file for this slot.
     The previously configured filename is still in force.
     ```
   - **Log:** the refusal line, its reason the reply's first line after `❌ `.

   **Then do**, for each row in turn: its command, then its preview.

   | Command | `<Label>` | Preview, and what turns green |
   |---|---|---|
   | `/images template lineup filename:e2e_lineup_template.svg` | Lineup | `/images test lineup division:Division 1` — the one picture |
   | `/images template results-qualifying filename:e2e_results_qualifying_template.svg` | Results — qualifying | `/images test results division:Division 1 round:1` — the qualifying picture; the race picture is still red |
   | `/images template results-race filename:e2e_results_race_template.svg` | Results — race | `/images test results division:Division 1 round:1` again — both pictures |
   | `/images template standings-drivers filename:e2e_standings_drivers_template.svg` | Standings — drivers | `/images test standings division:Division 1 round:1` — the drivers picture; constructors still red |
   | `/images template standings-constructors filename:e2e_standings_constructors_template.svg` | Standings — constructors | `/images test standings division:Division 1 round:1` again — both pictures |
   | `/images template attendance filename:e2e_attendance_template.svg` | Attendance sheet | `/images test attendance division:Division 1 round:1` |
   | `/images template rsvp filename:e2e_rsvp_template.svg` | Check-in call | `/images test rsvp division:Division 1 round:1` |
   | `/images template weather-p1 filename:e2e_weather_p1_template.svg` | Weather — phase 1 | `/images test weather-p1 division:Division 1 round:1` |
   | `/images template weather-p2 filename:e2e_weather_p2_template.svg` | Weather — phase 2 (non-sprint) | `/images test weather-p2 division:Division 1 round:1` (a Normal round) |
   | `/images template weather-p3 filename:e2e_weather_p3_template.svg` | Weather — phase 3 (non-sprint) | `/images test weather-p3 division:Division 1 round:1` |
   | `/images template weather-p2-sprint filename:e2e_weather_p2_sprint_template.svg` | Weather — phase 2 (sprint) | `/images test weather-p2 division:Division 1 round:2` (the Sprint round) |
   | `/images template weather-p3-sprint filename:e2e_weather_p3_sprint_template.svg` | Weather — phase 3 (sprint) | `/images test weather-p3 division:Division 1 round:2` |
   | `/images template weather-mystery filename:e2e_weather_mystery_template.svg` | Weather — mystery notice | `/images test weather-mystery division:Division 1 round:3` |
   | `/images template verdicts filename:e2e_verdicts_template.svg` | Verdicts | `/images test verdict division:Division 1 round:1` — all five pictures |
   | `/images template verdict-banner filename:e2e_verdict_banner_template.svg` | Verdict banner | `/images test verdict-banner division:Division 1 round:1` |

   **Expect**, for each command:
   - **Reply:**
     ```
     ✅ **<Label>** template set to `<filename>`.
     ✅ Valid.
     ```
   - **Log:**
     ```
     <you> | /images template <command> | Success
       <Label> template: <filename> (was <the shipped filename>)
     ```

   where `<command>` and `<filename>` are the row's, and `<the shipped filename>` its filename
   without `e2e_`.

   and for each preview, every `✅` line and no `❌`, the rule under the heading of the
   pictures named **green** and every other part of them as before the change. A weather
   preview of the wrong format draws the other variant: phase 2 of round 1 on the non-sprint
   template, of round 2 on the sprint one.

10. **The whole configuration.** **Do:** `/images config view`

    **Expect:**
    - **Reply**, seen by you alone, in several messages where it passes 2000 characters:
      ```
      **Image module configuration**

      Rasteriser: ✅ Inkscape found

      **Templates**
        Directory: `resources/league/e2e/templates`
        ✅ Calendar: `e2e_calendar_template.svg`
        ✅ Lineup: `e2e_lineup_template.svg`
        ✅ Results — qualifying: `e2e_results_qualifying_template.svg`
        ✅ Results — race: `e2e_results_race_template.svg`
        ✅ Standings — drivers: `e2e_standings_drivers_template.svg`
        ✅ Standings — constructors: `e2e_standings_constructors_template.svg`
        ✅ Attendance sheet: `e2e_attendance_template.svg`
        ✅ Check-in call: `e2e_rsvp_template.svg`
        ✅ Weather — phase 1: `e2e_weather_p1_template.svg`
        ✅ Weather — phase 2 (non-sprint): `e2e_weather_p2_template.svg`
        ✅ Weather — phase 3 (non-sprint): `e2e_weather_p3_template.svg`
        ✅ Weather — phase 2 (sprint): `e2e_weather_p2_sprint_template.svg`
        ✅ Weather — phase 3 (sprint): `e2e_weather_p3_sprint_template.svg`
        ✅ Weather — mystery notice: `e2e_weather_mystery_template.svg`
        ✅ Verdicts: `e2e_verdicts_template.svg`
        ✅ Verdict banner: `e2e_verdict_banner_template.svg`

        _Checked to layer 3 (Resolution, Catalogue conformance, Bounds declaration). Not yet checked: 4 Trial render._

      **Asset directories**
        ✅ Circuit images: `resources/league/tracks`
        ✅ Team badges: `resources/league/teams`
        ✅ Nationality flags: `resources/league/flags`
        ✅ Driver portraits: `resources/league/drivers`
        ✅ Markers and result marks: `resources/league/markers`
        ✅ Weather icons: `resources/league/weather`
        ✅ Tyre compounds: `resources/league/tyres`
        ✅ Division logos: `resources/league/division-logos`

      **Presentation**
        Time zone: `UTC`
        Clock: 24-hour (14:30)
        Date format: Sun 14 Jun 2026
        Fastest-lap colour: `#A020F0`
        ❌ Driver portraits from Discord: disabled
        Nationality switch: `on`

      **Per-tier colours**
        Enabled: `off`
        No tier has a colour set.

      **Output aspects**
        ✅ Calendar
        ✅ Lineup
        ✅ Session results
        ✅ Standings
        ✅ Attendance sheet
        ✅ Check-in call
        ✅ Weather forecasts
        ✅ Verdicts
        ✅ Verdict banner
      ```
    - **Log:** nothing; it is a view.

---

## Part C — The asset folders

Each of the eight asset classes is looked for first in the folder configured for it, which is
`resources/league/<class>` out of the box, and then, for a fallback or for one of the bot's own
closed-set files, in `resources/defaults/<class>`. Unlike the template folder, an asset folder
is **not** checked before it is stored: a folder that is empty or not there yet is accepted, with
a warning, because whatever it lacks falls back to what the bot ships.

| Command | `<Label>` | Shipped default | Class, as a preview names it |
|---|---|---|---|
| `track-image-directory` | Circuit images | `resources/league/tracks` | `track` |
| `team-image-directory` | Team badges | `resources/league/teams` | `team` |
| `flag-directory` | Nationality flags | `resources/league/flags` | `flag` |
| `driver-image-directory` | Driver portraits | `resources/league/drivers` | `driver` |
| `marker-directory` | Markers and result marks | `resources/league/markers` | `marker` |
| `weather-icon-directory` | Weather icons | `resources/league/weather` | `weather` |
| `tyre-directory` | Tyre compounds | `resources/league/tyres` | `tyre` |
| `division-logo-directory` | Division logos | `resources/league/division-logos` | `division_logo` |

**Setting one** — `/images config <command> directory:<value>` — answers, unless a step says
otherwise:
- **Reply:**
  ```
  ✅ **<Label>** set to `<value>`.
  <what the folder is>
  Searched: `<checkout>/<value>`
  ```
  where `<what the folder is>` is `✅ Resolves.` for a folder that is there,
  `⚠️ Nothing is there yet — files placed there later will be picked up.` for one that is not,
  and `⚠️ That path exists but is not a directory.` for a file.
- **Log:**
  ```
  <you> | /images config <command> | Success
    <Label>: <value> (was <the folder it held>)
  ```
  where `<the folder it held>` is the row's shipped default until a step sets another.

**A notice of a fallback** in a preview sits under `Artwork not supplied by the league ×<n>`; no
line names the template by its key (`lineup_template`, `calendar_template`, …). A notice met once
names its field, one met several times is counted. For a class the league supplies:
``- [`<field id>` — ]no `<class>` image is supplied for “<datum>”; the directory's fallback was drawn instead.[ (×<n>)]``
and, for one of the bot's own files (a marker, a weather icon, a tyre, `mystery`, `other`):
``- [`<field id>` — ]the configured `<class>` directory has no image for “<datum>”; the bot's own `<name>.svg` was drawn instead.[ (×<n>)]``
A step below quotes only the detail, the part after the `—`. A missing division logo draws
nothing and raises no notice.

### A folder of the league's own

11. **Do**, one after another:
    - `/images config team-image-directory directory:resources/league/e2e/teams`
    - `/images config flag-directory directory:resources/league/e2e/flags`
    - `/images config driver-image-directory directory:resources/league/e2e/drivers`

    **Expect**, for each: the answer above with `✅ Resolves.`

    **Then do:** `/images test lineup division:Division 1`

    **Expect:** `✅ Lineup`. On the PNG:
    - Alpha Racing's badge is a **green square**; the badge of every other team and of the reserve
      block is the packaged grey shield. Among the notices, one
      ``no `team` image is supplied for “<shorthand>”`` for each of `BRV`, `CHL`, `DLT`, `ECH`,
      `FOX`, `GLF`, `HTL`, `IND`, `JLT`, `KLO` and the reserve team, and **none** for `ALP`. Each is
      met once, so names its field, for example
      ``- `team_2_image` — no `team` image is supplied for “BRV”; the directory's fallback was drawn instead.``
    - the flags of the two British drivers, Adam Archer (`ALP`) and Samuel Shaw (`JLT`), are
      **green**; every other driver's is the packaged grey flag, with a `flag` notice;
    - Adam Archer's portrait is a **green square**; every other driver's is the packaged grey
      portrait, each with a `driver` notice naming the driver's Discord user id (for example
      `“9000000000000000002”`), none naming `9000000000000000001`.

12. **A fallback of the league's own.** Make one by hand, on the bot host:

    ```
    (
    set -e
    cd resources/league/e2e/teams
    printf '%s\n' '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120"><rect width="120" height="120" fill="#FF00FF"/></svg>' > fallback.svg
    )
    ```

    Run no command.

    **Do:** `/images test lineup division:Division 1`

    **Expect:** every badge but Alpha Racing's is now a **magenta square**, the league's own
    fallback being looked for before the bot's. The notices read as in step 11: the fallback was
    the directory's.

13. **Do**, one after another:
    - `/images config track-image-directory directory:resources/league/e2e/tracks`
    - `/images config marker-directory directory:resources/league/e2e/markers`
    - `/images config weather-icon-directory directory:resources/league/e2e/weather`
    - `/images config tyre-directory directory:resources/league/e2e/tyres`
    - `/images config division-logo-directory directory:resources/league/e2e/division-logos`

    **Expect**, for each: the answer above with `✅ Resolves.`

    **Then do**, and expect of each:
    - `/images test calendar division:Division 1`: round 1's circuit map and flag (Silverstone,
      United Kingdom) are **green**; round 2's (Hungaroring, Hungary) are the grey fallbacks, each
      with a notice; round 3's, the mystery round, are the bot's own `mystery` map and flag, with the
      second kind of notice; and a **green square** fills the logo box, at the right-hand end of the
      band holding `Race Calendar`.
    - `/images test calendar division:Division 2`: nothing in the logo box, and no notice of any kind
      about a division logo. `division_2.svg` is missing, and a missing logo is silent by design.
    - `/images test standings division:Division 1 round:2`: on both pictures, every position-change
      marker beside a row is a **green square**. The podium plates, points tints and corner marks of
      the result cells are the bot's own, each kind with a notice of the second kind
      (``the configured `marker` directory has no image for “<mark>”; the bot's own `<mark>.svg` was drawn instead.``):
      the folder holds the three movement markers and nothing else.
    - `/images test weather-p2 division:Division 1 round:1`: every weather icon a **green square**,
      and no `weather` notice.
    - `/images test results division:Division 1 round:1`: on the qualifying picture, every tyre a
      **green square**, and no `tyre` notice. A row with no compound recorded, if the invented
      results hold one, draws the bot's empty dashed ring and raises no notice. The race picture
      draws no tyres.

### A folder that is not there

14. **Do**, one after another:

    ```
    /images config track-image-directory directory:resources/league/e2e/nowhere
    /images config team-image-directory directory:resources/league/e2e/nowhere
    /images config flag-directory directory:resources/league/e2e/nowhere
    /images config driver-image-directory directory:resources/league/e2e/nowhere
    /images config marker-directory directory:resources/league/e2e/nowhere
    /images config weather-icon-directory directory:resources/league/e2e/nowhere
    /images config tyre-directory directory:resources/league/e2e/nowhere
    /images config division-logo-directory directory:resources/league/e2e/nowhere
    ```

    **Expect**, for each: the answer above, the value `resources/league/e2e/nowhere`, with
    `⚠️ Nothing is there yet — files placed there later will be picked up.` and
    ``Searched: `<checkout>/resources/league/e2e/nowhere` ``. Nothing is refused, and the log line
    says `Success`, the folder it replaced being the one step 11 or 13 set for the command
    (`Team badges: resources/league/e2e/nowhere (was resources/league/e2e/teams)`).

    **Then do:** `/images test lineup division:Division 1`

    **Expect:**
    - **Reply:** `✅ Lineup`, and, before the notices, the section:
      ```
      ⚠️ **Asset directories** — these did not resolve as configured:
        ↳ `division_logo`: `resources/league/e2e/nowhere` — the configured directory does not exist
        ↳ `driver`: `resources/league/e2e/nowhere` — the configured directory does not exist
        ↳ `flag`: `resources/league/e2e/nowhere` — the configured directory does not exist
        ↳ `marker`: `resources/league/e2e/nowhere` — the configured directory does not exist
        ↳ `team`: `resources/league/e2e/nowhere` — the configured directory does not exist
        ↳ `track`: `resources/league/e2e/nowhere` — the configured directory does not exist
        ↳ `tyre`: `resources/league/e2e/nowhere` — the configured directory does not exist
        ↳ `weather`: `resources/league/e2e/nowhere` — the configured directory does not exist
      ```
      Every class is listed, not only those the lineup draws, in alphabetical order of class.
    - **The picture**: every badge, flag and portrait the packaged grey one, Alpha Racing's and
      Adam Archer's included, each with its notice.

    **Then do:** `/images config view`

    **Expect:** under `**Asset directories**`, eight lines of the form
    ``  ⚠️ <Label>: `resources/league/e2e/nowhere` — this folder can't be found. Point the bot at the right folder with `/images config <command>`.``
    Under `**Output aspects**`, all nine still `✅`: a missing asset folder blocks nothing.

### Back to the default folders

15. **Do**, to set each of the eight back to its shipped default, one after another:

    ```
    /images config track-image-directory directory:resources/league/tracks
    /images config team-image-directory directory:resources/league/teams
    /images config flag-directory directory:resources/league/flags
    /images config driver-image-directory directory:resources/league/drivers
    /images config marker-directory directory:resources/league/markers
    /images config weather-icon-directory directory:resources/league/weather
    /images config tyre-directory directory:resources/league/tyres
    /images config division-logo-directory directory:resources/league/division-logos
    ```

    **Expect**, for each: the answer above with `✅ Resolves.`

    **Then do:** `/images test lineup division:Division 1`, then
    `/images test calendar division:Division 1`

    **Expect:** no `⚠️ **Asset directories**` section. The lineup as it drew before step 11 —
    Alpha Racing's badge the packaged grey one (unless the league's own artwork supplies one),
    not magenta: the league's fallback sits in the
    `e2e` folder, which is no longer read. The calendar as step 7 (green rule, empty logo box).

16. **What a league ordinarily does: drop a file in.** By hand, with no command:

    ```
    (
    set -e
    cd resources/league
    [ -e teams/alp.svg ] && ! cmp -s e2e/teams/alp.svg teams/alp.svg && mv teams/alp.svg ~/alp.svg.league-backup
    cp e2e/teams/alp.svg teams/alp.svg
    )
    ```

    The line that moves a file sets the league's own badge aside, outside the checkout, where it has one; step
    31 puts it back. It leaves the spec's own badge alone, so that a second run never writes over the
    league's.

    **Do:** `/images test lineup division:Division 1`

    **Expect:** Alpha Racing's badge a **green square**, no `team` notice for `ALP`; every
    other badge the packaged grey shield, unless the league's own artwork supplies one. Nothing
    had to be configured.

---

## Part D — An output off and on, and the fastest-lap colour

17. **Do:** `/images config toggle aspect:Calendar`

    **Expect:**
    - **Reply:**
      ```
      ❌ **Calendar** image output **disabled**. Posting stays as text.
      The calendars already up are being posted again.
      ```
    - **Log:**
      ```
      <you> | /images config toggle | Success
        Calendar image output: disabled (was enabled)
      ```
    - **Posts** (`#d1-calendar`, `#d2-calendar`): a new calendar, as text, then the picture standing
      there deleted.

    **Then run it again.**

    **Expect:**
    - **Reply:**
      ```
      ✅ **Calendar** image output **enabled**.
      The calendars already up are being posted again.
      ```
      then, once the calendars are up, where one drew with notices, a blank line and the
      `⚠️ **Image notices**` section, naming each calendar.
    - **Log:**
      ```
      <you> | /images config toggle | Success
        Calendar image output: enabled (was disabled)
      ```
      and any image notices line for each calendar.
    - **Posts** (`#d1-calendar`, `#d2-calendar`): a new calendar, a picture with no text, drawn as
      step 7 shows, then the text calendar deleted.

### The fastest-lap colour

The colour is checked against the background behind the fastest lap: every shape the race
results template marks with the class `fastest-lap-background`, the lowest contrast reported.
The shipped template marks its canvas (`#0B0D10`) and its row bands (`#14171C`), so the contrast
is measured on it; the lighter band gives the lowest figure for any colour lighter than it.

18. **A colour given by name.** **Do:** `/images config fastest-lap-colour colour:purple`

    **Expect:**
    - **Reply:**
      ```
      ❌ `purple` is not a valid colour. Give a `#` followed by exactly six hexadecimal digits, for example `#A020F0`.
      The stored colour is unchanged.
      ```
    - **Log:** ``⛔ `/images config fastest-lap-colour` refused for <you> — `purple` is not a valid colour. Give a `#` followed by exactly six hexadecimal digits, for example `#A020F0`.``

    **Then do:** `/images config fastest-lap-colour colour:#00ff00`

    **Expect:**
    - **Reply:**
      ```
      ✅ Fastest-lap colour set to `#00FF00`.
      Contrast against the background behind the fastest lap (`#14171C`): **13.09:1**
      ```
    - **Log:**
      ```
      <you> | /images config fastest-lap-colour | Success
        Fastest-lap colour: #00FF00 (was #A020F0)
      ```

    **Then do:** `/images test results division:Division 1 round:1`

    **Expect:** on the race picture, the fastest lap time in the row of the driver who set it
    drawn in **bright green**; every other lap time as before. The qualifying picture is
    unchanged.

19. **A colour too dark to read.** **Do:** `/images config fastest-lap-colour colour:#202020`

    **Expect:**
    - **Reply:**
      ```
      ✅ Fastest-lap colour set to `#202020`.
      Contrast against the background behind the fastest lap (`#14171C`): **1.10:1**
      ⚠️ That is below 4.5:1, the threshold at which text of this size stays legible. The colour is stored all the same — it is your league's to choose.
      ```
    - **Log:** the success line with `Fastest-lap colour: #202020 (was #00FF00)` beneath it.

---

## Part E — Per-tier colours

A league gives each tier its own colours by marking elements of its own template with a colour
slot, and setting a colour for each slot per division. Nothing the bot ships marks a slot.
`e2e_calendar_template.svg`, named since step 7, marks its page background with the slot
`accent`, so each division's calendar is drawn on a background of its own colour once per-tier
colours are on. A tier's colours are stored under the division's normalised name
(`division_1`, `division_2`).

**No command removes a tier's colour once stored.** This part stores `accent` for both
divisions, and nothing takes it out again: it is left stored, and drawn nowhere once
per-tier colours are off. The next restore clears it.

### Switching them on before the colours are set

20. **Do:** `/images config per-tier-colour-toggle enable:True`

    **Expect:**
    - **Reply:**
      ```
      ✅ Per-tier colours are now **on**.

      ⚠️ These are wanted before your graphics will draw:
      - the calendar template — `accent` is not set for **Division 1**
      - the calendar template — `accent` is not set for **Division 2**
      ```
    - **Log:**
      ```
      <you> | /images config per-tier-colour-toggle | Success
        Per-tier colours: on (was off)
      ```

### Setting them: one, a pasted block, and an import

21. **Do:** `/images config per-tier-set-colour division:Division 1 slot:accent colour:#0D2B4F`

    **Expect:**
    - **Reply:** ``✅ **Division 1** — `accent` set to `#0D2B4F`.`` and nothing more: a
      template marks the slot, and per-tier colours are on.
    - **Log:**
      ```
      <you> | /images config per-tier-set-colour | Success
        Tier colour: Division 1 / accent = #0D2B4F (was not set)
      ```

22. **Do:** `/images config per-tier-bulk-colour division:Division 2`, and paste:

    ```
    # Division 2's palette
    accent #3B0D4F
    ```

    and submit. A line starting `#` is a comment and is skipped.

    **Expect:**
    - **Reply:**
      ```
      ✅ **Division 2** — 1 colour(s) set.
      - `accent` = `#3B0D4F`
      ```
    - **Log:**
      ```
      <you> | /images config per-tier-bulk-colour | Success
        Tier colours: Division 2
        accent = #3B0D4F (was not set)
      ```

23. **Do:** `/images test calendar division:Division 1`, then
    `/images test calendar division:Division 2`

    **Expect:** Division 1's calendar drawn on a **navy** background (`#0D2B4F`), Division 2's on
    a **dark purple** one (`#3B0D4F`); both with the green heading rule, and every card, text and
    picture on them as before. The logo box is empty on both: the division logo folder is back
    on `resources/league/division-logos`.

24. **Some blocks taken, some passed over.** **Do:** `/images config colour-xml-import`, and
    paste:

    ```
    <palettes>
      <division name="Division 1"><colour slot="accent">#1B5E20</colour></division>
      <division name="Division 2"><colour slot="accent">#4E342E</colour><colour slot="accent">#000000</colour></division>
      <division name="---"><colour slot="accent">#000000</colour></division>
    </palettes>
    ```

    **Expect:**
    - **Reply:**
      ```
      ✅ Imported 1 colour(s) across 1 tier(s).
      - **Division 1** — 1 colour(s)
      ⚠️ 2 block(s) were not imported:
      - `Division 2`: `accent` is given twice, as #4E342E and #000000.
      - `---` is not a division name the bot can store colours under.
      ```
    - **Log:**
      ```
      <you> | /images config colour-xml-import | Success
        Division 1:
          accent = #1B5E20 (was #0D2B4F)
        passed over:
          `Division 2`: `accent` is given twice, as #4E342E and #000000.
          `---` is not a division name the bot can store colours under.
      ```

    **Then do:** `/images test calendar division:Division 1`, then
    `/images test calendar division:Division 2`

    **Expect:** Division 1 on a **dark green** background (`#1B5E20`); Division 2 still dark
    purple, its block having been passed over whole.

25. **An attached file.** On your own computer, save this as `e2e-palette.xml`:

    ```
    <palettes>
      <division name="Division 1"><colour slot="accent">#0D2B4F</colour></division>
      <division name="Division 2"><colour slot="accent">#3B0D4F</colour></division>
    </palettes>
    ```

    **Do:** `/images config colour-xml-import file:e2e-palette.xml`

    **Expect:**
    - **Reply:**
      ```
      ✅ Imported 2 colour(s) across 2 tier(s) (1 changed, 1 already held).
      - **Division 1** — 1 colour(s)
      - **Division 2** — 1 colour(s)
      ```
    - **Log:**
      ```
      <you> | /images config colour-xml-import | Success
        Division 1:
          accent = #0D2B4F (was #1B5E20)
        Division 2:
          accent = #3B0D4F
      ```

### The fastest-lap colour, measured per tier

26. **Do:** `/images config fastest-lap-colour colour:#00E676`

    **Expect:**
    - **Reply:**
      ```
      ✅ Fastest-lap colour set to `#00E676`.
      Contrast against the background behind the fastest lap (`#14171C`) is the same for every division: **10.76:1**
      ```
      Each tier's palette is painted onto the background before it is measured; nothing on the
      race template takes the `accent` slot, so both tiers read alike.
    - **Log:** the success line with `Fastest-lap colour: #00E676 (was #202020)` beneath it.

    **Then do:** `/images test results division:Division 1 round:1`

    **Expect:** the fastest lap time on the race picture in a slightly softer green than step
    18's.

### Switching them off

27. **Do:** `/images config per-tier-colour-toggle enable:False`

    **Expect:**
    - **Reply:**
      ```
      ✅ Per-tier colours are now **off**.
      Your templates draw the colours they were authored in, and nothing is validated while this is off.
      ```
    - **Log:**
      ```
      <you> | /images config per-tier-colour-toggle | Success
        Per-tier colours: off (was on)
      ```

    **Then do:** `/images test calendar division:Division 1`

    **Expect:** step 7's picture: the background `#0B0D10` again.

---

## Part F — Driver portraits from Discord

The bot can take each driver's portrait from the profile picture they show on the server,
writing it into the driver portrait folder under their Discord user id. It is off in the base.
Two triggers keep the portraits current — just before each picture is drawn (on by default),
and once a day at a time in UTC (off by default) — and while portraits are taken at all, one of
the two must stay on.

**Test mode cannot show a portrait being fetched.** The fake drivers have no Discord account, so
there is no profile picture to take, and nothing is written into `resources/league/drivers`. This
part checks the settings, their record, and that `/images config view` states them: the season
reviews that state them too are closed while the season is under way.

28. **Do:** `/images use-pfp toggle`

    **Expect:**
    - **Reply:** `✅ **Discord profile pictures** enabled.`
    - **Log:**
      ```
      <you> | /images use-pfp toggle | Success
        Discord profile pictures: enabled (was disabled)
      ```

### The daily update

29. **A confirmation left unanswered.** **Do:** `/images use-pfp daily-toggle`, leave `03:00`,
    submit, and press nothing for two minutes.

    **Expect:**
    - a question, seen by you alone, with the buttons **⏰ Enable daily updates** and **Keep it**:
      ```
      Daily driver-portrait updates will run at **03:00 UTC**.
      The bot runs on UTC, so this is not your local time unless you are on it.
      Press **⏰ Enable daily updates** to turn them on.
      ```
    - after two minutes, the question itself replaced by
      ``⏱️ This confirmation lapsed. Nothing was done from it. Run `/images use-pfp daily-toggle` again if it is still needed.``,
      with no buttons;
    - **Log:**
      ```
      ⌛ `/images use-pfp daily-toggle` lapsed unconfirmed (started by <you>)
        Nothing was done from this confirmation. Run `/images use-pfp daily-toggle` again if it is still needed.
      ```

    **Then do:** `/images use-pfp daily-toggle`, enter `3am`, submit, and press
    **⏰ Enable daily updates**. `3am` is read as `03:00`.

    **Expect:**
    - the question itself replaced by `✅ Confirmed. The outcome follows.`, with no buttons;
    - **Reply:** `✅ **Daily driver-portrait updates** enabled, running at **03:00 UTC** each day.`
    - **Log**, written once the daily job is scheduled:
      ```
      <you> | /images use-pfp daily-toggle | Success
        Time of day: 03:00 UTC (was off)
      ```

30. **Do:** `/images use-pfp prerender-toggle`

    **Expect:**
    - **Reply:** `❌ **Pre-render portrait updates** disabled.`
    - **Log:**
      ```
      <you> | /images use-pfp prerender-toggle | Success
        Pre-render portrait updates: disabled (was enabled)
      ```

    **Then do:** `/images config view`

    **Expect:** under `**Presentation**`, just above `Nationality switch`:
    `✅ Driver portraits from Discord: enabled — updated daily at 03:00 UTC`.

---

## Part G — The host's folders

The configuration is the next restore's to put back. The files are not.

31. **Take the spec's files out**, by hand, on the bot host:

    ```
    (
    set -e
    cd resources/league
    if cmp -s e2e/teams/alp.svg teams/alp.svg; then rm teams/alp.svg; fi
    rm -r e2e
    if [ -e ~/alp.svg.league-backup ]; then mv ~/alp.svg.league-backup teams/alp.svg; fi
    )
    ```

    The line that compares removes the badge only where it is the spec's own. The one that moves a file puts back the badge
    step 16 set aside, where there was one.

    **Expect:** `resources/league/e2e` is gone, the templates with it, so no preview draws until the base
    is restored; `resources/league/teams` holds what it held before step 16.
