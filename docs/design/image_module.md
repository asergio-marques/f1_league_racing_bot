# Image — why the code is shaped as it is

This file says how the image module's code is laid out and why: its tables, its services and the
packages they are grouped in, its template model, its changes on the queue, its one timed job, what
it hands back for others to post, how it meets core and the modules that ask it to draw, how it
fails, and the constraints a later reader might tune away. Every path is under `src/leaguebot/`
unless it says otherwise.

It cites the rules it rests on rather than restating them, and is corrected at close-out where it
disagrees with the code (CLAUDE.md, the `docs/design/` row): what binds every module is
`architecture.md`'s, core's side of a seam is `core.md`'s, and what a league sees is the image
module specification's (`docs/specs/image_module_specification.md`), cited by its rules' IDs.

---

## The database

Answers to `architecture.md`, "The database".

### Image's tables

Image owns five tables (`TABLE_OWNER` in `tools/lint/tables.py`), all declared in
`framework/db/migrations/001_baseline.sql`.

| Table | One row is | Held to it by |
|---|---|---|
| `image_config` | the league's whole configuration: the switch (`module_enabled`), the template directory and the sixteen template filenames, the eight asset directories, the time zone and the clock and date formats, the fastest-lap colour, the per-tier colour switch, the nationality switch (`nationality_accepted`, on by default), and the four portrait settings | `CHECK (id = 1)`; every value column `NOT NULL`, its default the value the bot ships |
| `image_aspect_toggles` | one of the nine aspects a league switches on and off, and whether it is on | the aspect as primary key |
| `image_tier_colour` | one colour of one slot of a tier, keyed by the division's normalised name so that a tier's palette survives the season rollover that replaces its `divisions` row (`image_config_service`, `set_tier_colours_on`) | the primary key `(division_slug, slot)` |
| `image_season_config` | one season's record of whether it accepted a driver's nationality (`nationality_accepted`), stamped `captured_at` as its configuration was confirmed; kept as the season's history, which nothing reads (below) | the season as primary key, linked to core's `seasons` |
| `driver_portraits` | one portrait the bot obtained: the account it is of, and its key (`avatar_key`, `CLAIMED_KEY` while the portrait is being fetched, else made by `portrait_key` of the avatar it was made from and the shape it was wrapped at) | the account as primary key |

The toggles are kept by aspect, not by template: the sixteen templates are a detail of what each
aspect draws (`image_constants`'s module docstring; [IMG-SET-029]).

None of image's columns sits on core's tables, and none of its tables but `image_season_config` links
to one of core's: a tier's colours are keyed by the division's slug, and a portrait by the account, so
a season's end or a division's deletion is never refused for them. `image_season_config` references
the season it records, and that link stops no delete either, because the `season_deleted` subscriber
deletes the row in the delete's own save ("What is deleted, and by which hook").

`image_season_config` is a history kept without a reader, the exception [ARC-DAT-025] states. The
image specification [IMG-SET-063] requires each season to keep whether it accepted a nationality, so
the record is kept though no reader of image's reads it yet: the graphics read the switch itself,
which equals the season's record from the confirmation on, as the lock below holds it still.
Removing the table as unread would lose the history the specification requires. A column a command
may write is in the allow-lists of `image_config_store` (`SETTABLE_COLUMNS` for the text values,
and the flags apart), which a write outside raises on (`UnknownConfigField`), so that a caller
cannot reach `module_enabled` or `id` through the generic setter (the comment above
`SETTABLE_COLUMNS`).

### Who writes each table

The store that holds every write to each table [ARC-DAT-027]; the linter reads this table and holds the
code to it.

| Table | Written by | What it writes |
|---|---|---|
| `image_config` | `image_config_store` | the row created, the module's switch, naming only it, a text value, a flag, and the daily portraits' time |
| `image_aspect_toggles` | `image_config_store` | the nine toggles created, and one switched |
| `image_tier_colour` | `image_config_store` | a tier's colours |
| `image_season_config` | `image_config_store` | a season's record as its configuration is confirmed, deleted with the season |
| `driver_portraits` | `driver_portrait_store` | a portrait claimed and recorded, and let go |

### The switch, and what the switch-off keeps

The module's switch is `image_config.module_enabled`, read through `images_enabled_on`
(`image/services/config/module_switch_settings.py`), which the builder signs up with `ModuleService`
under the name `images` [ARC-MOD-010]. A league that has never switched it on reads as off, and
holds no row unless the nationality switch was saved.

The switch-off clears the flag and nothing else: no configuration row is deleted and no toggle reset
[ARC-MOD-026]. A disable keeps the whole of the configuration, the portrait settings and the tier
colours included, and re-enabling finds it as it stood. The daily portrait job the configuration
arms is not configuration and is not kept armed: the switch-off removes it and the switch-on arms it
again ("How a change is carried out", below).

The toggle refuses `MODULE_OFF` only where it switches an output on (`image_settings`), the
exception to the module-off rule that the image specification makes [IMG-MOD-024]; the
cog's gate on the module is likewise made only then.

The nationality switch (`image_config.nationality_accepted`, `/images config nationality-toggle`) is
the second exception, and is neither refused nor gated by the module's switch in either direction:
it is the league's whether the module is on or off (`image_settings`, `_nationality`; the cog makes
no `_module_gate` call for it). Its value is read the same way, by
`ImageDrawing.nationality_accepted_on` (and by `nationality_accepted`, for a caller holding no
connection) whatever the module's switch says, and kept on re-enabling like the rest of the
configuration. It is not the module's to gate because it governs what the other modules record and
ask, the signup wizard's first question, the bulk sign-up's refusal and `/driver nationality`'s
among them, and those run in a league whose image module is off.

It is also stated while the module is off, in two more places, so that a league can see what it
sets. `/images config view` answers the gate's refusal and, beneath it, the switch's state
(`build_module_off_report`, in the report's module, which also holds the refusal's words,
`MODULE_OFF_REPLY`, so that `_module_gate` and the view cannot word it apart: a service holds them
and the cog imports them, never the reverse). The view still records nothing, and the cog reads and
words nothing of it. Both season reviews state the switch alone under their image section
(`ImageDrawing.nationality_review_lines`), where `review_section` states it after the portrait
settings while the module is on, so that the switch is stated once in either state. The default, on where the
league holds no image configuration, is held by `image_config_service.nationality_accepted`, which
`read_nationality_accepted`, `nationality_accepted_on`, the review's line, `season_config` and the
report's line each ask, so that no reader restates it.

### The portrait register

`driver_portraits` is how the bot tells a portrait it obtained from one the league put in its own
driver directory: a file with no row is the league's, and is never fetched over or removed. The
register is written around the file it records, in the order and for the reason `architecture.md`
gives ("One queue"): the claim is written with `CLAIMED_KEY`, a key no avatar can match.
`driver_portrait_service`'s module docstring holds it, pinned by
`test_a_portrait_cut_off_once_written_stays_the_bot_s`.

The register's two writes (`_record`, `_disown`) commit on their own, off the change queue: they are
the register [ARC-CHG-002] excepts, for the reason given there, and the save check lists them for
good (`SAVES_ALLOWED`).

### The fingerprint

A season's fingerprint asks each module for its own configuration through core's
`fingerprint_areas_read` hook (`core.md`). Image hands one area, `fingerprint_areas`
(`image/services/config/fingerprint_areas.py`): its configuration with the switch among it, its
aspect toggles and its tier colours, read whatever the switch, since a change to what the module is
set to is a change to what a review reported. The tier colours are in it so that a colour changed
between a review and its approval reads as the review changed. The artwork on disk is not read here:
the fingerprint asks the drawing for it (`ImageDrawing.artwork_signature`, a stated exception, named
under "Errors and failures").

### What is deleted, and by which hook

Image deletes portraits and a season's record. A season's end, its cancellation and the abort of a
season being set up hand core's `drivers_deleted` hook the accounts no driver is drawn under any
longer, and image's `discard_portraits` removes each one's file and then its row (`image/wiring.py`,
`sign_up_to_drivers_deleted`); `/driver reassign` asks the same of the drawing
(`ImageDrawing.discard_portraits`). When a season is deleted core hands the `season_deleted` hook
its id, and image's `season_deleted_on` (`image/services/config/season_config.py`) deletes that
season's `image_season_config` row on the delete's own connection, inside its save, so that the
record goes with the season or not at all; the entry point signs it up with the other modules'
(`sign_up_to_season_deleted`), the order the hook is called in. Nothing else image holds is deleted
by any hook.

### What a season's confirmation keeps

A season's configuration is confirmed by one save of core's, which calls `configuration_confirmed`
with the season's id and the queue's clock, on the save's connection. Image's subscriber,
`season_config.configuration_confirmed_on`, writes the season's `image_season_config` row from
`image_config.nationality_accepted`, read on that connection through `read_config_on` and judged by
`nationality_accepted`, so on where the league holds no image configuration; a second
confirmation of the same season replaces the row.
It checks no switch, neither the image module's nor signup's: core calls every subscriber and each
checks its own module's, but the nationality switch governs a league whose module is off, so the
record is always kept ("Constraints a later reader might tune away"). It commits nothing, and the
record stands or falls with the confirmation.

---

## How the code is laid out

Answers to `architecture.md`, "How the code is laid out".

### Services, grouped by what they serve

This file groups image's services [ARC-LAY-013] into six packages under `image/services/`, by the
part of the module each serves.

| Package | Holds |
|---|---|
| `config/` | the configuration's reads, and what its settings decide before they write (`image_config_service`), its settings on the queue (`image_settings`) and what a setting says beside its value once saved (`image_setting_advice`), the module's switch (`module_switch_settings`), the season's record of the nationality switch (`season_config`), and the fingerprint's area (`fingerprint_areas`) |
| `validity/` | the layered template check (`image_validity_service`) and the roll-up of its reports into each aspect's state (`aspect_status`) |
| `render/` | the render (`image_render_service`) and the one object every other part of the bot asks to draw (`image_drawing`) |
| `aspects/` | for each of the nine aspects, its resolution (`image_<aspect>_service`) and, where it has one, its post module (`image_<aspect>_post`): the drawing for a caller, or for the lineup, which `ImageDrawing` draws, the resolution of its seats |
| `preview/` | the `/images test` previews: their resolution (`image_preview_service`), the outcomes they invent (`image_preview_data`), the protocol they read other modules' data through (`preview_sources`), the body every preview shares (`preview_runner`) and the `/images config view` report (`configuration_report`) |
| `portraits/` | the driver portraits (`driver_portrait_service`) |

`aspect_status` is apart from `image_validity_service` so that the dependency runs one way: it reads
the reports the validity service makes and never makes one, and the validity service reaches for it
only when called (`aspect_status`'s module docstring).

### Stores

`image/stores/` holds every write to image's tables. `image_config_store` writes the configuration, the
outputs switched on, the tiers' colours and what each season keeps; `driver_portrait_store` writes the
portrait register, on the connection the portrait service opens and commits.

### Models and utilities

`image/models/` holds plain data. `switch` holds `SWITCH_KEY`, the key image's switch is read by
(`"images"`). `image_module` holds the configuration as read (`ImageConfig`), the render's and the
validity check's outcomes (`RenderOutcome`, `ValidityReport`), whose shapes its module docstring
explains, with `Problem`, `AspectStatus`, the validity layers' numbers and
`DrawingRefused`, the base of the drawing's errors a league can put right (`CapacityError` and the
data error of each aspect that has one). `image_constants` holds the static maps: the nine aspects,
the sixteen templates, which aspect draws which and the plain words each kind of notice is headed by
(`KIND_WORDS`). `image_catalogues` holds the field catalogue of each image type. `forecast_values`,
`results_drawing`, `standings_drawing`, `attendance_drawing`, `verdict_banner_drawing` and
`verdict_kind` hold models another module composes for a picture and hands in (below, "How modules
and core fit together"). `driver_flag` holds what stands where any picture draws a driver's flag
(below, "The flag of a driver").

`image/utils/` holds the pure work, which reads no database and touches no Discord object:
`svg_document` (parsing, the canvas, style resolution and `off_the_loop`), `svg_fill` (the fill's
seven operations), `svg_palette` (the per-tier colour slots), `font_metrics`,
`asset_resolver`, `palette_import`, `colour`, `image_naming` and `date_formatting`
(the date and clock format tables, `DATE_FORMATS` and `TIME_FORMATS`, which it renders from, and
`TIME_FORMAT_NAMES`, the name a manager is shown for each clock, with `format_name`, which names a
clock or date format by it for the settings' log lines and the configuration view alike). Each says in its
module docstring that it is pure, which is what lets the engine be tested without a bot.

The tyre compounds are not here: they are a results datum an image happens to draw, so they sit in
`results/utils/tyre_compound.py`, and the preview takes them through `PreviewSources`
(`tyre_compound`'s module docstring).

### The template model

A template is checked and filled through one model of what it declares. Each check and each render
parses it once (`load_svg`) and indexes its fields by id, and by layer label as the fallback
(`FieldIndex`, `svg_document`). What an image type addresses is its catalogue (`image_catalogues`):
the fields it fills, by operation, each mandatory or optional. A collection's members are counted
from the names a template declares, indexed once into `DeclaredNames` so that each count is a
lookup. The validity check applies three layers in order (`image_validity_service`): the template
resolves and parses (Layer 1, for all sixteen), it carries every mandatory field (Layer 2), and
every bounded field can be laid out (Layer 3), stopping at the first that fails and stating the
depth it reached. Each layer assumes the one before. A fourth, a trial render, has its name
(`LAYER_TRIAL_RENDER`) and is not built. The fill then works through its operations: text, picture,
recolour, the emptying or removal of a field or of its group, the crop down the page and the crop
across it, and the fitting of a text (`svg_fill`). These are the only operations of the fill.
Outside them the bot changes the copy it has parsed in three ways: a tier's colours, applied before
the fill; the links of its `<image>` elements, made absolute; and every `inline-size`, taken out
once the texts are laid out, as the rasteriser would otherwise flow them again
(`_remove_inline_size`).

A template is a file its author draws. No code of the bot writes, assembles or alters the file, so
its layout and its size are changed by editing it alone, and so are its colours, but for the fastest
lap's and a tier's [IMG-SET-048, IMG-COL-001].

A value is placed only on a field the template declares. The fill reports one placed on a field it
does not, and the render gives the picture up. Every drawing reads what the template declares first,
so only a fault in the bot's own code can place one. The catalogue names the class of artwork each
picture field draws, for the check of a template's slots. A drawing names it again as it hands the
fill a class and a value, never a path, and the fill's one lookup finds the file.

One catalogue is read by the check and by the fill alike, so a template that passes cannot fail for a
field the check never asked of it. Image types whose fields are the same share a template, and types
whose fields differ are split, so that no template is asked for a field its picture has no use for.

Rows, columns and seats are addressed by ordinal, so that one template serves any league.
*Rejected:* blocks keyed by a team's or a driver's name, which would tie a template to one league's
line-up; and a capacity fixed by the data, which would leave a manager unable to tell what a template
holds until a drawing failed. What a type must hold at the least is a constant of the game (the
sessions of a weekend and the slots of a session, `_weather_floors`), never a league's figure.

A colour the bot applies to an element is written inline, because an inline style beats a class of
the template's own. A tier's colours go in before the fill, so that a colour the data gives a field,
a podium's plate say, stands over the tier's.

No shape is laid down in figures but the circuit map's, and no template is compared with another: a
picture's shape is its template author's, and the artwork is held to the template it is drawn in.

A text is measured by the bot, because the rasteriser reports nothing of a text that runs past its
place, and the measure errs towards finding a text too wide, a text made slightly too small being
readable where one that overflows is not (`font_metrics`). *Rejected:* cutting a text to fit, which
draws a value that is wrong rather than one that is small.

Artwork is looked for in the league's folder and then in the packaged one, so that an update of the
bot changes no file of a league's. A class whose members the bot knows beforehand (markers, weather,
tyres) ships whole; one only a league can fill (teams, drivers, circuits) ships a fallback, one to
each class because each is drawn in a slot of its own shape.

A field a catalogue declares optional and valueless, `round_<z>_cancelled` on the three grids'
headings as on the calendar's rows, is kept or removed by the fill and never given a value; a
template that declares none draws as it always did, because every fill guards on what the template
declares. Where such an overlay is drawn is judged by one check for the calendar and the three
grids (`cancellation_overlay_faults_of`, Layer 2). Its four rules are the same for each; the third
reads the round's crop point as the render cuts at it, the vertical one on a calendar, whose rounds
are cut down the page, and the horizontal one on a grid, whose rounds are cut across it. A grid
template with no overlay is not faulted, the calendar's overlay alone being mandatory.

`image_catalogues` is one file of every catalogue, one entry for each of the sixteen templates.
Declaring a type's catalogue entry is all that brings its catalogue-driven checks to life (its
module docstring).

### The cog

The `/images` group is one cog, `ImageCog` (`image/cogs/image_cog.py`), composed from one class for
each of its four subgroups, each in its own file: `config_commands`, `template_commands`,
`use_pfp_commands` and `test_commands`, split and declared as [ARC-LAY-024] has a cog too large for
one file: the group and its four subgroups are declared in `image_group.py`
(`test_the_listed_order_holds_whichever_subgroup_s_file_is_imported_first`), which also holds the
division autocomplete two subgroups share. The cog answers the command and checks the switch; the
rule is a service's: the preview's body is `preview_runner`'s and the configuration report
`configuration_report`'s, each handed what it reads rather than looking it up on the bot.

### The wiring

`image/wiring.py` is image's part of the builder [ARC-LAY-019]: it signs image's switch reader up
with `ModuleService`, its portrait discard to `drivers_deleted`, its fingerprint area to
`fingerprint_areas_read` and its kept job to `bot_packed`, registers its change types and the
handler of its one timed job, and names its one start-up step. It signs up two further subscribers,
the season's record to `configuration_confirmed` (`sign_up_to_configuration_confirmed`) and its
deletion to `season_deleted` (`sign_up_to_season_deleted`), the second called by the entry point
where it signs every module up to the hook, so that the delete's test builds its hooks from the same
place.

---

## How a change is carried out

Answers to `architecture.md`, "How a change is carried out".

### The settings

Each `/images` command that changes the configuration asks one `image.setting.…` change, built by
the framework's `setting_change` from a `Setting` in `image_settings`: the check is the command's,
run at the ask and again as the change starts; the save writes the value; and the advice a reply
carries beside it (what a directory resolves to, the fastest-lap colour's contrast) is a step after
the save, planned only where the save changed something, so that a fault in it leaves the value
saved and the reply says it could not be checked. `image_settings`'s module docstring holds each
part.

The presentation settings (`time-zone`, `time-format`, `date-format`) and the calendar's toggle end in a
step after the save, `redraw_after` (core's, `core/services/modules/dated_pictures.py`), handed the
`picture_dates_restyled` hook and the cause. Image posts nothing and reaches no other module, so the
step asks the hook for the jobs that post the standing pictures again and asks them as a change of
core's own, rather than carrying them as steps of the setting, whose steps after the save end on a
fault rather than stopping the lane (`framework.md`, "Settings"). Where a calendar is posted again
the reply gains the line `dated_pictures.POSTED_AGAIN`, "The calendars already up are being posted
again.", as the core specification asks [COR-CAL-013]; a redraw
of check-in pictures alone adds no such line. The notices of the pictures drawn again are added to
the setting's reply once they are up [IMG-PST-040]. Only a value that changes is planned.

The nationality switch (`image.setting.nationality`, a `Setting` built like the per-tier colours') is
refused while `configuration_fixed` (core's, `season_lifecycle_service`) names a season, the lock the
signup module's settings share, run at the ask and again as the change starts. It is never refused
for the module being off, and has no step after the save: the switch is the whole of what the save
writes. A value already held changes nothing and writes no audit entry. The save records one
`IMAGE_NATIONALITY_SET` entry, kept apart from `IMAGE_CONFIG_SET` so that the switch has a kind of
its own, and creates the configuration row where the league never switched the module on and holds
none.

A toggle has a step before the save, `picture_channels_check` (core's,
`core/services/modules/picture_channels.py`), handed the aspect as the change names it only where
the toggle switches on (`_switched_on`); the rule it enforces is the image specification's
[IMG-SET-016], and a refusal is `_toggle_refusal`. The step runs as the change starts, not at the
ask.

### The switch on and off

`/module enable images` and `/module disable images` each ask one change built from
`module_on_images` or `module_off_images` (`module_switch_settings`).

The switch-on first runs the same step for the outputs already on (`enabled_aspects_on`, read on the
connection the step holds, with `_enable_refusal`): the configuration is kept while the module is
off, so an output left on has its channels judged before the module is, and a channel failing for
the lineup and the calendar alike, the command channel, is one line naming both. The module stays
off where any fails. It is then one save: the configuration row and every aspect toggle created where missing, the
flag raised and the audit entry written, so a fault anywhere leaves none of it. Where the kept
configuration asks for daily portraits, a step after the save arms the daily job and carries the
success line, so that the save stands whatever the arming does, and what a league is told when it
fails holds [IMG-POR-023].

The switch-off is one save, the flag and the audit entry, with the daily job removed in a step after
it (`DAILY_JOB_NOT_REMOVED_MODULE_OFF` its reply where it cannot be; [IMG-MOD-043]). What that reply
says holds because the job reads the switch as it fires (below).

The switch-on tells its first run by the output rows (`image_aspect_toggles`), which only it
creates, and not by the configuration row, which the nationality switch's save can create first
(`image_config_store.create_config`'s docstring); a league that set the nationality switch before ever enabling
the module is still told the first-time reply.

Each switch asks the hub's panel to be refreshed once, as a step after it.

The portrait toggles arm and disarm the same job through the same two steps (`arm_daily`,
`disarm_daily` in `image_settings`).

### Off the queue

Two things image writes are not changes on the queue: the portrait register (above), and the picture
files it writes, which are not records. A rendered picture is taken down through the drawing's
`discard_attachment`, or `discard_picture` for a calendar or a lineup.

---

## Timed work and restarts

Answers to `architecture.md`, "Timed work and restarts".

Image has one timed job, the daily portrait refresh, a standing job at a time of day [ARC-TIM-012],
armed by `schedule_portrait_refresh` (`driver_portrait_service`), a plain function handed the
scheduler, which arms it through the scheduler's `arm_daily` and disarms it, with
`cancel_portrait_refresh`, through `remove`. The pack keeps the job because image's subscriber of
`bot_packed` hands back its id (`PORTRAIT_REFRESH_JOB_ID`).

The handler, `run_daily_refresh` (`driver_portrait_service`), is signed up by the wiring and handed
the queue's moment. It reads the module's switch as it fires and does nothing while the module is
off; reads the configuration and does nothing unless portraits and daily updates are on; and judges
from the moment it is handed, against `MISSED_AFTER`, whether the run was missed, and skips one that
was ([IMG-POR-026]; core specification [COR-RST-015]). It then works through every driver
assigned in the active season, a placement not yet confirmed included (`active_season_driver_ids`),
fetching for each one on the server whose portrait is stale or missing, with no time budget, since
nothing waits on it.

Image offers no step for `/test-mode advance`.

At start-up, image's one step (`portrait refresh job`) re-arms the job at the stored time where the
league has portraits and daily updates on (`rearm_daily_refresh`); a scheduler that refuses it makes
the step raise, for the start-up sweep to report.

---

## Posting to Discord

Answers to `architecture.md`, "Posting to Discord".

The image module posts nothing to a league's channels [ARC-MOD-015]: what a drawing hands back, and
who posts it, is `architecture.md`'s ("The image module"). On image's side, the line saying why a
picture that was due was not drawn is headed by the aspect's own name (each post module's
`*_TOGGLE_NAME`, the weather forecast's written in place), and its notices by what was drawn ("Image
render notices — …", `ImageRenderService.format_notices`). Image hands the notices back grouped by
kind (`grouped_notice_lines`), each kind headed by its words (`KIND_WORDS` in `image_constants`). A
post aspect's drawing comes back as a `NoticeBlock`, marked and left unopened, and the line saying
why a picture was not drawn comes back unopened too: a drawing knows no member, so the job that drew
the picture opens each with the member and the change (`framework.md`, "How a change is carried
out"). What `ImageDrawing` draws for core's jobs comes back as the grouped lines alone, for them to
head and open. The rules a league reads, the headings in plain words, repeats counted, a lone notice
naming its field and no template's key, are the image specification's [IMG-PST-020, IMG-PST-023,
IMG-PST-024]. Two drawings write their own notices [ARC-MOD-015]. The lineup a command draws is
`ImageDrawing.draw_lineup_for_command`, which, handed the member and the command, writes its notices
to the log, opening with both, and hands back neither notices nor link, the command's reply not
listing them [IMG-PST-039]. The `/images test` previews write theirs through the writer the runner
is handed (`preview_runner`), opening with the member and the preview's command and naming what each
picture drew. A new kind of notice takes its words from `KIND_WORDS`
(`test_every_notice_kind_has_a_heading_case`). *Rejected:* one heading, "Artwork fell back", for a
fallback and the bot's own artwork alike, which would state a fallback where the bot's own artwork
was drawn [IMG-ART-013].

As the new picture is posted before the old is deleted [ARC-CHG-020], a refused post leaves the
league the old one. A retry posts the text [ARC-PST-013, ARC-PST-014], save where the picture is
drawn again on every try: as a post on the shared part is, a weather forecast among them, which also
goes up as text in the same try where the picture cannot be drawn or Discord refuses it for its own
sake; as a season review's is; and as a standing check-in call's is after a restyle of the dates.

Whether a graphic is static, drawn once and never again as the data changes, is declared by its
author, and nothing can check the declaration. There are two grounds for it [IMG-PST-004]: the
graphic draws nothing the league's data change while its message stands, or it records an event whose
corrections come as posts of their own. What is edited in the message beneath the picture does not
count, nor does a change of the zone or of a format, which draws a call's picture again
[ATT-CAL-071]. One whose picture must be corrected in place as the data change is not static. Adding
a field to a static type means looking at the declaration again.

---

## How modules and core fit together

Answers to `architecture.md`, "How modules and core fit together".

### Image is asked only to draw

How image meets the other modules is `architecture.md`'s ("The image module"); the contract that
holds its side is `image-uses-no-other-module`. On image's side, the models it declares in
`image/models/` are `ResultsDrawing` and `StandingsDrawing`, which results composes
(`results_drawing_composer`, `standings_drawing_composer`); `ForecastValues`, which weather
composes; the attendance sheet's `DriverRecord` and `RoundHeading`, which attendance resolves into
the sheet's drawing through the same file's `resolve_drawing` (`attendance_drawing`), a record
carrying the kind of sanction that stands against its driver, which the picture words through
`SANCTION_ANNOTATIONS` and the textual sheet reads from the same map; the verdicts' banner, which
results builds and words through `verdict_banner_drawing`; and `VerdictKind`, which names a verdict
results asks to be drawn. The aspect a results or a standings picture is switched by is declared
beside its model, for results to ask the gate about. Results reads a verdict's team name and key
from core's team readers itself. Attendance hands in a check-in call's deadline. Both grids'
`RoundHeading` carry whether their round is cancelled, which results and attendance read from core's
round status and hand in; image keeps or removes the heading's overlay by it and decides nothing
else of what a cancellation means. A cancellation's repost of a standings picture or a sheet is the
owning module's posting, which image only draws. What a template can hold is a ceiling image reports
and never one it decides for the league, and dates and times are written in one place
(`date_formatting`), so that no two pictures write them differently. The attendance sheet's rows are
drawn in the order attendance hands them: the sheet's own order is attendance's [ATT-SHT-005,
ATT-SHT-006], and the picture adds none of its own (`attendance_drawing.resolve_drawing`). A
resolution kept among the models is pure, as the models are; the projection onto a template stays in
the aspect's service.

A value the text has no column for, such as the gap between two totals or a change of position, is
worked out by the module that owns the figures (`derive_gaps`, `derive_movement`,
`derive_checkin_deadline`), so that its text may take it up without a second copy. The attendance
limit's plate and marks alone are worked out in image (`active_limit`, `mark_for`), being the
picture's own [IMG-ATT-014, IMG-ATT-016].

A value is handed to image without the Discord formatting the bot itself adds. The text path puts
bold or italics on the value once it is made, so that no picture has formatting to strip. A mention
inside a text a person typed, or inside one a module composes, as a sanction's justification is
(`sanction_card_texts`), is part of the text, and image replaces it with the name
(`resolve_mentions`, [IMG-SHW-005, IMG-SHW-013]).

*Rejected:* the sheet's and the banner's shapes declared beside their aspect's resolution in
`aspects/`, which the callers then imported. No contract could keep a caller out of the rest of an
aspect's service while the shapes it needs lived there, and the verdict's team readers sat in image
with results their only caller.

*Rejected:* image composing or formatting a classification's values itself. A rule of how a
classification reads would then be held twice, and a picture could disagree with the text table it
stands for: every value comes from `results_formatter`'s row builders and is merely placed
(`results_drawing_composer`'s module docstring), and image imports no other module [ARC-MOD-014].

### One drawing

Every module that asks image to draw is handed one object, `ImageDrawing`
(`image/services/render/image_drawing.py`), which the builder makes once over image's services and
attaches as `bot.image_drawing`; a wiring hands it to the change types that post, and reaches it as
image's own class through `as_image_drawing`. The contract that keeps results, attendance and
weather out of image's render, configuration and aspects' services is
`results-attendance-and-weather-do-not-reach-image-s-services`. Core reaches the same
object through the protocol it declares (`core/services/modules/image_drawing.py`, `core.md`).

The drawing also answers whether a nationality is accepted: the nationality switch, whatever the
module's switch says, and on where no row exists. `nationality_accepted()` reads it on a connection
of its own, for signup, which holds the drawing and imports nothing of image; a switch that cannot
be read answers its default, a broken read being no reason to fail a picture or a signup.
`nationality_accepted_on(db)` reads it on the caller's connection, for the refusals of core's bulk
sign-up and `/driver nationality`: it reads through `read_config_on(db)` and never `get_config`,
which opens a second connection that a save already holding one must not wait on [ARC-DAT-006]. The
drawing also answers `nationality_review_lines`, the switch's line both season reviews state while
the module is off, worded as `review_section` words its own through one `_nationality_review_line`;
it reads `get_config`, being asked by a cog and not by a save.

### The flag of a driver

Five kinds of picture draw drivers, as do the previews of each, and none of them works out a flag.
`driver_flags` (`image/services/aspects/driver_flags.py`) is the one place that brings together the
nationality a driver holds, the nationality switch and the country a nationality belongs to, and
answers a `DriverFlag` (`image/models/driver_flag.py`) in one of three states: a country to draw,
missing and so reported, or none and nothing said. `read_driver_flags` is given the drivers and
answers every one of them, a driver with no profile included. The lineup, the verdict and the
previews call it; results and attendance, which may not import image's services [ARC-MOD-016], ask
`ImageDrawing.driver_flags`, which calls it for them. A drawing's model carries each driver's
`DriverFlag`, and `place_driver_flag` puts it on the template. The rules it keeps are the
specification's [IMG-ART-031, IMG-ART-035, IMG-ART-036].

*Rejected:* each composer reading the switch and the nationalities and handing both to the drawing,
since every picture would then judge the two for itself, and a change to either would have to find
them all; and the drawing resolving the flags itself from the drivers' ids, since a preview's
invented drivers have a flag and no profile to read it from [IMG-PRE-014].

Each picture says how it takes away a flag nobody is told of, by the list it hands
`place_driver_flag`: removed on the lineup, the sheet and the verdict, emptied quietly on the
results and the standings.

### The gate

Every picture drawn for a post or for a command's output, but the weather forecast's and the
`/images test` previews', asks `ImageDrawing.aspect_wanted` [ARC-ERR-021]; the forecast asks
`_weather_gate`. Results asks the gate for each standings template before composing, and hands the
drawing only the championships wanted. The `/images test` previews ask the module's switch alone. A
cancellation's repost of the standings and of the sheet puts no aspect gate on whether its jobs run,
being the owning module's posting step: each posting asks `aspect_wanted` for the picture as an
ordinary post does, and when the jobs are due and in what form they post is the specifications'
(results [RES-STA-068 to 076]; attendance [ATT-CAN-029 to 041]).

`aspect_attaches_files` answers the attachment a channel's permissions are judged by: results'
reposting, attendance's recalculation and each module's channels at a confirmation, each stating
what its channel needs of the bot and asking the drawing only whether a picture could attach a
file. `calendar_attaches_files` and `lineup_attaches_files` put the same question for core's two
channels, which core asks through its protocol. Why it does not ask template validity is its
docstring's, pinned by `test_template_validity_is_deliberately_not_consulted`.

### A command whose picture cannot be drawn

A render that fails is posted as text whatever caused the posting, save where the picture is all the
command is for [IMG-PST-007, IMG-PST-008]. Everywhere else the drawing is one job of a
change already saved: an approval or an amendment cannot be refused for a broken template by the
time its picture is drawn, and holding a league's results up over artwork would be the wrong price.

The seven aspects drawn through an `image_<aspect>_post` resolve a failure in
`ImageRenderService.render_for_posting`, which hands back a `PostingDecision` the caller reads and
does exactly one thing with: post the picture, or fall back to text. The three commands that refuse
do not draw through it. They make the split elsewhere: the calendar and the lineup in their own
drawing methods (`draw_lineup`, `draw_lineup_for_command`, `draw_review_lineup`) and in core's
`render_for_command`, and the previews in their runner.

*Rejected:* having `render_for_posting` also answer that a command be refused, by an origin each
caller states. Every posting drawn through it is a job of a change already saved, so all of them
would state the same one.

### The previews' sources

What a preview draws is the image specification's [IMG-PRE-004]. What another module owns is read
through a protocol image declares, `PreviewSources` (`preview/preview_sources.py`): each module
implements the part whose data it owns, results its sample sessions and classification rows and the
points its rule confers on them, compounds, standings, results drawing and the sanction's wording
(`results/services/publishing/preview_sources.py`), and attendance its check-in deadline, the order
its sheet lists a set of drivers in after a round, which the attendance preview's fabricated rows
take, whether a round sanctions anyone, whom its rule sanctions at the totals the preview
fabricates, the ways a driver's round can go with the points its rule gives each at the league's
penalties (the stored ones, or the module's defaults where none are stored or where they let no
round confer a point, whether or not the module is on), and its scoring of the cases the preview
chose into each cell and running total (`attendance/services/hooks/preview_sources.py`), and the
builder joins the two and attaches them as `bot.preview_sources`. A method hands back a worked
answer, never a stored row or a service of the module's. Image may read the points of the cases it
is handed, to choose among them and to set the limit it fabricates [IMG-ATT-048]; every cell and
total it draws is the module's own scoring.

The attendance preview chooses outcomes and attendance scores them: each driver's case per round is
`image_preview_data.fabricate_attendance_cases`' choice, and the cells and totals come back from
`attendance_scored`. Which reserve is drawn, and from which round, is the image specification's
[IMG-ATT-058, ATT-SHT-003]; the code's own choice is the first driver of the Reserve team, and the
other reserves, never distributed, are left out.

A league that runs without reserves (`core.md`) has its Reserve team left out by the previews' own
loader (`image_preview_service._load_teams_and_drivers`), before any driver is invented, so that no
preview draws the team or a driver for it [IMG-PRE-018].
A posted lineup needs no such step, drawing Reserve only where a driver sits in it.

*Rejected:* image scoring the cells itself, from counts of its own, which holds the rule twice,
and the cells could show a figure the league's penalties never give.

*Rejected:* attendance inventing whole records, since which outcomes a preview shows, and so the
cases it wants drawn, is `image_preview_data`'s to choose.

Image has no entry in the dependency table and declares no hook; the one seam it declares for others
to fill is this protocol [ARC-MOD-017].

### Core's readers

Core's readers that image asks [ARC-DAT-009] are, among others, a division's seating as the lineup
of record shows it (`division_seating`), a round's and a division's context (`round_context`,
`division_context`), and a driver's name and nationality (`core/services/drivers/driver_names.py`):
the name it asks with core's `driver_names_read` hook, the one signup answers (`core.md`), the
nationality from the driver's profile, whichever season a graphic is of, which `driver_flags` alone
asks for. The country of a nationality is core's too, from the table that holds the nationalities a
driver may give (`core/utils/nationality_data.py`). Whether a nationality is accepted at all is
image's own to answer, and no reader of core's knows of it.
The channels an output posts to are read through core's `picture_channels_check`, which asks the
`picture_channels_read` hook (`core.md`) that image does not answer, the outputs' channels being the
modules' and core's. The portrait roster reads every driver assigned in the active season through
`active_season_driver_ids`.

### The hooks image signs up to

| Hook | Image's subscriber |
|---|---|
| `drivers_deleted` | `discard_portraits`: the portraits of accounts no longer drawn |
| `fingerprint_areas_read` | `fingerprint_areas`: image's configuration, toggles and tier colours |
| `bot_packed` | `bot_packed_on`: hands back the daily refresh's job id under `KEPT_JOB_IDS`, so the pack keeps it |
| `starting` | the `portrait refresh job` step, under image's switch key |
| `configuration_confirmed` | `season_config.configuration_confirmed_on`: the nationality switch as it stands, written to the season's record whatever either module's switch, in the confirmation's save |
| `season_deleted` | `season_config.season_deleted_on`: the season's record, deleted in the delete's save |

---

## Errors and failures

Answers to `architecture.md`, "Errors and failures", and its catch-all places.

The places, and the stated exceptions with their reasons (the gates, the portraits, the verdict's
optional fields, the artwork signature), are `architecture.md`'s, and are not repeated here. This
section is not exhaustive: every catch-all its shape does not place is in the catch-all check's
lists (`CATCH_ALLS_ALLOWED`, `KNOWN_CATCH_ALLS_OUTSIDE_THE_PLACES`).

**The render is of the fifth place** [ARC-ERR-019]. `ImageRenderService.render` and its worker
`_draw` hold the render's fallback: a tier's colours that cannot be read or applied are drawn in the
template's own, with a notice; data that cannot be assembled or a template that cannot be filled
comes back as a problem, from which the caller falls back to text [IMG-PST-007]. A render's problem
and its notices are distinct outcomes (`RenderOutcome`, [IMG-PST-007, IMG-PST-019]). Of what the
spec build and the fill raise, only a `DrawingRefused` is meant as a problem: an error raised on
purpose, worded for the league, which it can put right, and which keeps its words
(`PROBLEM_UNRESOLVED_VALUE`). Any other exception is a fault in the bot. A caller with a fallback
still takes it as a problem, which is the default, but one of an internal kind
(`PROBLEM_DRAWING_FAULT`, in `INTERNAL_PROBLEM_KINDS`), in plain words: `describe_fault`'s kind of
fault, with the detail logged on the host and never in the problem, so that `Problem.message` cannot
echo it. A caller with no fallback, the preview, `/team lineup` and the review's lineup, asks
`render` to raise it (`raise_faults`), so that it reaches the command's failure path (core
specification, "When a command fails" and "The record of what changed"): a problem there would be a
fallback with nothing to fall back to.

**The converter's failures are of the same kind, save two.** A timeout, a converter that could not
be run, a non-zero exit and a missing output file are faults in the bot, since the league can
correct none of them, and the render treats them as the build's and the fill's faults are treated:
a problem of the internal kind by default, raised where `raise_faults` asks. The two that keep
their words have errors of their own, subclasses of `RasterisationError`, so that the render tells
them apart by type and never by their text: `ConverterAbsent`, which the host puts right by
installing Inkscape (`PROBLEM_CONVERTER_ABSENT`, also what `render`'s opening check returns), and
`RasterisationRefused`, an image larger than Discord accepts, which the league can shrink
(`PROBLEM_RASTERISER`). The template, verify and unresolved-field problems are not faults in the
bot and come back as problems either way.

**A problem says where its fault lies.** `Problem.source` is a `FaultSource` (core's, as core's
pictures carry it): `BOT` for an internal kind, `HOST` for `PROBLEM_CONVERTER_ABSENT`, `LEAGUE`
for the rest. The pictures core asks for (`CalendarPicture`, `LineupPicture`) carry it as
`fault_source`, so that the module that posts the picture words what puts it right by it, and
image words no other module's step. A refusal raised before the render, a vanished division or a
round whose track cannot be named, comes back as the picture's problem with the league as its
source, rather than raised.

**A drawing that rides on a post is of the sixth place** [ARC-ERR-020]. Image's own are
`ImageDrawing.attach_forecast`, `attach_check_in_call`, `draw_attendance_sheet` and `draw_banner`.
Each words what it catches through `ImageDrawing.drawing_fault`: a `DrawingRefused` in its own
words, any other exception as `describe_fault`'s kind of fault, with its detail in the host's log;
the forecast's `_weather_gate` words its fault by `describe_fault` directly. A `FaultWords` loses its
mark as it is formatted or joined (its docstring), so each aspect's line is marked anew, with where
the fault lies and with the reason bare (`FaultWords.reason`), which the posting module words again
for its stop notice [COR-QUE-089]. A line made at these catches carries the kind of fault and no
remedy. The modules that post the picture add what puts it right only where the mark's source is
`HOST`, which only the render's own problem line has; attendance also adds, to any marked line of a
cancelled season's sheet, that nothing puts it right. Where another module posts the picture, the
catch is the caller's, of the fifth place, the post itself falling back to text: results'
`produce_session_results`, `produce_standings` and `_send_verdict` read the fault through the
drawing they already hold (`drawing_fault`), so that its mark survives to their line; core's
`LineupPoster._refresh_lineup_post` and `post_division_calendar` word it by its kind with
`describe_fault` and record the bot as its source, as core's protocol carries no `drawing_fault`.
The calendar a command draws for the placements review rides on no post: core's `render_for_command`
refuses on its fault, as a commanded render does.

**Work off the event loop is of the fourth place** [ARC-ERR-018]. The worker's catch is
`_contained`, which hands the fault back as plain text, and `off_the_loop` raises it afresh on the
loop, so that nothing parsed leaves the thread.

**A portrait fetch.** A Discord error stops the tasks not yet started, since the CDN fetch has no
back-off (`driver_portrait_service`'s module docstring, pinned by
`test_an_http_error_abandons_the_rest_of_the_batch`).

**The rasteriser is a separate program.** The render hands the filled drawing to Inkscape, a binary
no package declaration installs, which the image specification names [IMG-MOD-027]; its absence is
fatal to the module and reported, not raised (`image_render_service`'s module docstring).
`rasterise` writes the drawing to an intermediate SVG beside the PNG, runs the converter on it with
a timeout (`_RASTERISE_TIMEOUT_SECONDS`), and removes that SVG whatever the outcome; the render
calls it in a thread, as a blocking subprocess must not run on the event loop (the comment at its
call in `ImageRenderService.render`). A lookup of the converter's location is reused for up to a
minute (`_CACHE_TTL_SECONDS`, whose comment gives the reason: it is probed too often for a
filesystem walk each time, and briefly enough that installing it is noticed without a restart), save
where a caller asks afresh: the switch-on's reply and the previews.

**At most two pictures are drawn at once** (`PICTURES_AT_ONCE`), whoever asks, previews included,
and a further one waits for its turn. Each is a run of the rasteriser, and several divisions' posts
going up together would otherwise start one apiece on a small host. The limit is the render
service's own, of which the bot has one, and holds the drawing alone: filling a template waits for
nothing (`ImageRenderService`'s docstring, pinned by
`test_no_more_than_two_pictures_are_drawn_at_once`).

---

## Constraints a later reader might tune away

Each of these is held by the docstring named, and pinned by a test where one is named there.

- **A drawing's links are checked by the bot and written absolute or embedded**: Inkscape says
  nothing of a link that leads nowhere, and resolves a relative one against the drawing's own
  temporary folder (`svg_fill`, `driver_portrait_service`'s module docstring).
- **A picture is judged as PNG, never as SVG in a browser** (CLAUDE.md, "Working conventions"),
  which flows text and substitutes fonts as the rasteriser does not.
- **What a league chose to leave out raises no notice**, a notice being for what somebody could put
  right [IMG-ART-036, IMG-SET-060, IMG-ATT-015].
- **Every class of artwork is held to one shape, allowed to stretch, or named with its reason in the
  test that counts them** (`RATIO_CONSISTENT_ASSET_CLASSES`, `STRETCHABLE_ASSET_CLASSES`,
  `test_every_asset_class_is_either_held_to_one_shape_or_allowed_to_stretch`), so that none leaves
  the check by being forgotten, and none is moved between them to suit one template.
- **`DeclaredNames` is never rewrapped in a plain set** on its way down the member loops: that
  silently restores the quadratic scan (`DeclaredNames`,
  `test_a_template_s_names_are_indexed_once_per_enumeration`).
- **Nothing parsed leaves a worker thread** (`load_svg`, `off_the_loop`).
- **A mandatory field's ids are read before anything is removed** (`svg_fill._mandatory_ids`): a
  group removal part-way through a fill would otherwise read as a gap.
- **`FieldIndex` skips `<defs>`**, while the palette's scan walks it (`FieldIndex`, `svg_palette`).
- **A colour slot reaches a stylesheet only through `normalise_slot`**, the one gate between a
  league's typing and a CSS selector (`svg_palette`).
- **A palette is a stylesheet, not CSS custom properties**, which the rasteriser rejects
  (`svg_palette`'s module docstring).
- **Inkscape is started with the desktop's message bus disabled**, not merely unset, as copies
  started together crash there (`converter_environment`,
  `test_inkscape_is_started_off_the_desktop_bus`).
- **Layers 2 and 3 skip an empty catalogue rather than pass it**, so no template is reported checked
  more deeply than it was (`image_catalogues`, `image_validity_service`).
- **The portrait register is written around the file**, claimed before and removed after
  (`driver_portrait_service`, `test_a_portrait_cut_off_once_written_stays_the_bot_s`).
- **A portrait is an SVG wrapping the PNG**, so that asset resolution keeps one extension
  (`driver_portrait_service`'s module docstring).
- **The nationality switch is read and set, and the season's record written, whatever the module's
  switch** (`nationality_accepted`, `nationality_accepted_on`, `_nationality`, `season_config`):
  gating any of them on the module would stop a league without the module from stating what its
  seasons accept, and the record of a season confirmed while the module was off would be missing.
  Pinned by `tests/image/test_image_drawing_nationality.py`,
  `test_the_nationality_switch_may_be_changed_either_way_while_the_module_is_off` in
  `tests/image/test_image_settings.py` and `tests/image/test_image_season_config.py`. So is stating
  it while the module is off, in the view (`test_the_view_states_the_nationality_switch`,
  `tests/image/test_image_cog_log_lines.py`) and in both reviews
  (`test_the_nationality_review_lines_state_the_switch_whatever_the_module_s_switch`,
  `tests/image/test_image_drawing_review.py`).
- **A setting writes a column only through the allow-lists** (`SETTABLE_COLUMNS` for text values,
  `FLAG_COLUMNS` for flags), which `image_config_store.set_column` holds, so it cannot reach
  `module_enabled` or `id`.
- **`aspect_attaches_files` does not ask template validity** (above).
- **A picture's channels are judged as if the output were a picture**, Attach Files among the needs
  whatever the output's switch holds: the step runs while the output is still text, and the drawing
  is not asked, the step's connection being held (`picture_channels`, `core.md`).
- **A row holding no seat is said, never spelled, by its builder.** `StandingsEntry` and
  `SheetEntry` carry `seated`, and spell `UNSEATED_TEAM_NAME` (core's, which `/team add` and `/team
  modify` refuse as a full name) in `__post_init__`, as `RoundHeading` spells the mystery datum, so
  that the word has one place; `resolve_drawing` says it where the seating was read and names no
  seat for the driver. The two aspects draw the team folder's fallback for such a row with no notice
  (`fallback_when_absent`, declared for the team image of both catalogues; [IMG-ART-016]).
  Attendance reads the seats before it chooses its rows and posts nothing where they cannot be read,
  so the sheet's drawing of a row seated under no name, which removes the badge, is a guard no
  posting reaches. Each preview deals a row holding no seat where it has one to deal: the standings
  preview the driver `fabricate_unseated_driver` picks among the racing drivers, handed through
  `PreviewSources.standings_drawings`, so that a division seating only reserves deals none
  [IMG-STA-087], and the attendance preview each driver attendance's rule sanctions
  (`PreviewSources.attendance_sanctions`), asked at the latest round run up to the one named, or at
  the round run before it where that is the division's last (`build_attendance_preview`); the image
  specification says when a sanction is drawn [IMG-ATT-054].
- **A mystery round is said, never spelled, by its drawing.** `ResultsDrawing`, `StandingsDrawing`
  (after a round) and `VerdictBannerDrawing` carry `mystery` and spell `MYSTERY_GRAND_PRIX` (the
  banner `MYSTERY_DATUM` too) in `__post_init__`, so that the word has one place. The published
  pictures are told `mystery` by results' composers and its verdict announcement; the results and
  standings previews hand `MYSTERY_GRAND_PRIX` through `_race_name`, and the banner preview passes
  `mystery` as the banner does (`test_a_mystery_round_names_the_mystery_grand_prix` of the results
  and standings fills, and
  `test_a_mystery_round_names_the_mystery_grand_prix_and_flies_the_mystery_flag`).
- **The attendance picture's rows keep the order they are handed**, whichever sheet it is: image
  sorts none, so the picture cannot disagree with the text sheet, and the preview takes its order
  from attendance too (`attendance_drawing.resolve_drawing`, `PreviewSources.attendance_sheet_order`,
  `build_attendance_preview`, `test_rows_are_drawn_in_the_order_they_are_handed`,
  `test_the_opening_sheet_and_its_picture_list_drivers_by_team_then_name`,
  `test_the_preview_draws_its_rows_in_the_sheet_s_order`).
- **The configuration report sets a blank line only round its title, its rasteriser line, each
  section, the templates' depth note and the note on aspects not yet in effect, and indents each
  reason beneath its output**, because `/images config view` divides a long reply at its blank lines
  and, within a section too long for one message, between its entries (outputs or templates), as the
  image specification requires [IMG-REP-045] (`build_configuration_report`,
  `test_a_report_whose_outputs_alone_pass_the_limit_keeps_each_output_with_its_reasons`).
- **The image section of the two season reviews keeps no blank line among its lines and indents each
  reason beneath its output**, because `/season placements-review` and `/season config-review`
  divide it between its entries in the same way, as the image specification requires [IMG-REP-045]
  (`ImageDrawing.review_section`; `nationality_review_lines`, the one line the section holds while
  the module is off, keeps the same shape).
  `test_the_review_section_states_each_aspect_template_folder_and_the_depth_checked` pins the
  section's lines; no test divides the real section, the reviews' tests standing in a section of
  their own.
