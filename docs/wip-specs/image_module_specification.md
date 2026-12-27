# Image module
- [IMG-MOD-001] The image module draws what the bot posts as pictures, from templates a league may make its own, in place of text.
- [IMG-MOD-002] What a division, a round, a team, a seat and a driver *are*, the stages of a season, the channels a division posts to and how a change is carried out are specified in [the core specification](core_specification.md). What a posting says, and when it is made, belongs to the module it reports: [results and standings](results_module_specification.md), [attendance](attendance_module_specification.md) and [weather](weather_module_specification.md), and to core for the calendar and the lineup. This document says how each is drawn.
- [IMG-MOD-003] Throughout this document, "league admin" and "league manager" are to be understood as the core specification defines them [COR-WHO-002]. A league admin may do whatever a league manager may.
- [IMG-MOD-004] Four words are used throughout:
  - [IMG-MOD-005] **output**: one of the nine kinds of posting that may be drawn;
  - [IMG-MOD-006] **template**: the SVG drawing a picture is made from;
  - [IMG-MOD-007] **field**: a place of a template, told by its name, that the bot fills, colours or removes; and
  - [IMG-MOD-008] **class of artwork**: one kind of image file a league may supply, such as flags or team images.

## The outputs
- [IMG-MOD-009] There shall be nine outputs, each posted as a picture where the league has switched it on and as text otherwise:
  - [IMG-MOD-010] **Calendar**: a division's calendar.
  - [IMG-MOD-011] **Lineup**: a division's lineup.
  - [IMG-MOD-012] **Session results**: the results of each session of a round, qualifying and race, sprint and feature.
  - [IMG-MOD-013] **Standings**: a division's driver standings and its constructor standings.
  - [IMG-MOD-014] **Attendance sheet**: a division's attendance table.
  - [IMG-MOD-015] **Check-in call**: the picture the check-in call of a round carries. As text the call is posted without it.
  - [IMG-MOD-016] **Weather forecasts**: the three phases of a round's forecast, and the notice of a mystery round.
  - [IMG-MOD-017] **Verdicts**: each verdict announced.
  - [IMG-MOD-018] **Verdict banner**: the heading of a batch of verdicts, naming the round it belongs to. As text the heading names the same round.
- [IMG-MOD-019] Every output shall be off by default.

## Who may do what
- [IMG-MOD-020] The module shall be switched on by "module enable images" and switched off by "module disable images", each a league admin's command.
- [IMG-MOD-021] Every "images" command shall be a league manager's.
- [IMG-MOD-022] Every reply to an "images" command, a preview and its errors included, shall be seen by the member who ran it alone.
- [IMG-MOD-023] While the module is off every "images" command shall be refused, but for two:
  - [IMG-MOD-024] switching an output to text with "images config toggle", the posting being text already; and
  - [IMG-MOD-025] "images config nationality-toggle", which governs whatever the state of the module.
- [IMG-MOD-026] "images config view" refused so shall still state the nationality switch beneath its refusal, with the command that sets it.

## The machine the bot runs on
- [IMG-MOD-027] Pictures shall be drawn by Inkscape, a program the machine running the bot must carry. Without it no picture shall be drawn.
  - [IMG-MOD-028] Its absence shall be stated by the season's two reviews. What it withholds is core's [COR-CNF-023].
  - [IMG-MOD-029] It shall be stated as well by "images config view", by every preview and by the reply to switching the module on, and no output shall be switched on without it.

## Switching the module on and off
- [IMG-MOD-030] The module shall be off by default.
- [IMG-MOD-031] Switching on a module already on, or off a module already off, shall be refused.
- [IMG-MOD-032] When the module may be switched on and off is set out in the core specification [COR-MOD-007].

### Switching on
- [IMG-MOD-033] Switching it on shall judge every channel that an output already on posts to, as IMG-SET-016 judges them for an output being switched on. Where one is gone from the server or lacks a permission the posting needs, the module shall stay off.
  - [IMG-MOD-034] The reply shall name each such channel, with what it lacks and the outputs that post there, and shall say to give the bot those permissions, to set those channels again, or to switch those outputs back to text, and then to switch the module on again.
  - [IMG-MOD-035] An output posted as text shall have no channel judged.
  - [IMG-MOD-036] Where the bot cannot tell, nothing shall change and the reply shall say to switch the module on again.
- [IMG-MOD-037] The first time the module is switched on, the reply shall say that every output starts off. After that it shall say that the configuration is kept, each output on or off as it was left, and that "images config view" shows which are on.
- [IMG-MOD-038] It shall be switched on where Inkscape is absent, the reply saying so and that no picture will be drawn until it is installed.
- [IMG-MOD-039] Switching it on shall schedule the daily update of driver portraits again, at the time stored, where portraits and the daily update are both on.
  - [IMG-MOD-040] Where that cannot be scheduled the module shall stay on, and the league shall be told as IMG-POR-023 has it.

### Switching off
- [IMG-MOD-041] Switching it off shall keep the whole of its configuration, to be found as it stood when the module is next switched on.
- [IMG-MOD-042] It shall remove the scheduled update of driver portraits, and no portrait shall be fetched while the module is off.
  - [IMG-MOD-043] Where the scheduled update cannot be removed the league shall be told that the setting is saved and that the update does nothing while the module is off.
- [IMG-MOD-044] The reply shall say that every output goes back to text and that the configuration is kept.
- [IMG-MOD-045] Switching the module off while the calendar output is on shall have the calendars already posted posted again as text [COR-CAL-012].

## Settings
- [IMG-SET-001] A setting given the value it already holds shall change nothing and say so. The bulk form and the import of colours do likewise where every colour they name is already held, the import still naming each block it passed over.
  - [IMG-SET-002] Every refusal shall be made before it.
- [IMG-SET-003] A command that flips a setting shall switch it to the state opposite the one it read when it was run. Where it finds that state already there when it is carried out, it shall change nothing and say so.
- [IMG-SET-004] What a setting is refused for shall be looked for when it is asked, and again as it is carried out, so that a change made in between is not missed.
- [IMG-SET-005] A setting that could not be saved shall leave nothing saved, and the reply shall say to run the command again.
- [IMG-SET-006] Where a setting was saved but what the reply tells beside it (a folder's state, a contrast, a slot no template marks) could not be worked out, the reply shall say that the setting is saved, that it could not be checked against the templates, and that "images config view" shows how it stands.
- [IMG-SET-007] A template, a folder or a colour that changes shall post nothing again. It takes effect at the next posting.

### Switching an output
- [IMG-SET-008] "images config toggle" shall take one of the nine outputs and flip it.
- [IMG-SET-009] Switching an output off shall never be refused, a league being always able to go back to text.
- [IMG-SET-010] Switching an output on shall be refused, the output left off, while anything stands in the way of drawing it:
  - [IMG-SET-011] a template it draws, looked for in the template folder, is missing, at fault or too small for a division of the season that is not cancelled;
  - [IMG-SET-012] the module it draws from is off: results for the session results, the standings, the verdicts and the verdict banner; attendance for the attendance sheet and the check-in call; weather for the forecasts;
  - [IMG-SET-013] Inkscape is absent; or
  - [IMG-SET-014] per-tier colours are on and a colour slot of one of its templates has no colour for a division of the season that is not cancelled.
- [IMG-SET-015] The reply shall name each thing in the way, and say that the output is still posted as text.
- [IMG-SET-016] Switching an output on shall also judge every channel it posts to that is set, as one a picture is posted to: each shall be on the server and give the bot every permission its use needs, Attach Files among them.
  - [IMG-SET-017] Where one is gone or lacks a permission the command shall be refused, naming each such channel with the use it serves and what it lacks, or that it is no longer on the server. The output shall be left off.
  - [IMG-SET-018] The channels of a module that is off, of a cancelled division and of a finished season shall be passed over.
  - [IMG-SET-019] The channel the bot takes commands in shall be judged for the lineup and for the calendar, whose pictures are posted there too, and named once.
  - [IMG-SET-020] Switching an output off shall judge no channel.
  - [IMG-SET-021] Where the bot cannot tell, nothing shall change and the reply shall say to run the command again.
- [IMG-SET-022] Switching the calendar output either way shall have the calendars already posted posted again in the form it now takes [COR-CAL-012].
- [IMG-SET-023] An output shall stay on where the module it draws from is later switched off. It then has nothing to post.
- [IMG-SET-024] An output the bot cannot yet draw on the occasions it is posted shall be named as such by the reply to switching it on and by "images config view", and neither shall say so of one it can.

### The template folder
- [IMG-SET-025] "images config template-directory" shall set the folder the templates are looked for in, by default "resources/defaults/templates".
- [IMG-SET-026] A template shall be looked for in that folder alone. Unlike a class of artwork, it has no packaged file behind it.
- [IMG-SET-027] The folder shall be judged before it is saved: every template of an output that is on shall be found in it and be valid. Otherwise it shall be refused, naming each template at fault with its reason, and the folder in force kept.
  - [IMG-SET-028] A template that only outputs switched off draw shall not refuse the folder. It is judged when its output is switched on.

### The template files
- [IMG-SET-029] Each template shall have a command of its own under "images template", taking the name of the file:
| Command | Draws | File by default |
|---|---|---|
| calendar | the calendar | calendar_template.svg |
| lineup | the lineup | lineup_template.svg |
| results-qualifying | a qualifying session's results | results_qualifying_template.svg |
| results-race | a race session's results | results_race_template.svg |
| standings-drivers | the driver standings | standings_drivers_template.svg |
| standings-constructors | the constructor standings | standings_constructors_template.svg |
| attendance | the attendance sheet | attendance_template.svg |
| rsvp | the check-in call | rsvp_template.svg |
| weather-p1 | the Phase 1 forecast | weather_p1_template.svg |
| weather-p2 | the Phase 2 forecast | weather_p2_template.svg |
| weather-p2-sprint | the Phase 2 forecast of a sprint round | weather_p2_sprint_template.svg |
| weather-p3 | the Phase 3 forecast | weather_p3_template.svg |
| weather-p3-sprint | the Phase 3 forecast of a sprint round | weather_p3_sprint_template.svg |
| weather-mystery | the notice of a mystery round | weather_mystery_template.svg |
| verdicts | a verdict | verdicts_template.svg |
| verdict-banner | the heading of a batch of verdicts | verdict_banner_template.svg |

- [IMG-SET-030] A sprint session and a feature session of the same kind shall share a template.
- [IMG-SET-031] The name shall end in ".svg".
  - [IMG-SET-032] It is a file's name and not a path. One holding "/" or "\" shall be refused, pointing to "images config template-directory".
- [IMG-SET-033] The file shall be looked for in the template folder and judged in full, as IMG-TPL-004 has it, whether its output is on or off. Where it is missing or at fault the command shall be refused, naming the fault, and the file in force kept.
- [IMG-SET-034] A template that marks a colour slot no division has a colour for shall be accepted.

### The artwork folders
- [IMG-SET-035] Each class of artwork shall have a command of its own under "images config" setting the folder its files are looked for in:
| Command | Holds | Folder by default |
|---|---|---|
| track-image-directory | circuit maps | resources/league/tracks |
| team-image-directory | team logos, badges and cars | resources/league/teams |
| flag-directory | the flags of countries, for drivers and rounds alike | resources/league/flags |
| driver-image-directory | portraits of drivers | resources/league/drivers |
| marker-directory | the marks drawn over a cell: a change of position, and the marks of a standings result and of an attendance total | resources/league/markers |
| weather-icon-directory | weather conditions | resources/league/weather |
| tyre-directory | tyre compounds | resources/league/tyres |
| division-logo-directory | logos of divisions | resources/league/division-logos |

- [IMG-SET-036] A file a league places in the default folder of its class shall be drawn with nothing configured, and an update of the bot shall not overwrite it.
- [IMG-SET-037] An update of the bot that changes a default shall change no folder a league's configuration already holds.
- [IMG-SET-038] Every folder, the template folder included, shall be read as a path from the project's root.
  - [IMG-SET-039] A path leading outside the root, or an empty path, shall be refused and the folder in force kept.
- [IMG-SET-040] A folder of artwork that does not exist yet shall be saved all the same, the reply saying that nothing is there yet and that files placed there later will be picked up. One naming a file shall be saved with a warning that it is not a folder.

### Times and dates
- [IMG-SET-041] "images config time-zone" shall set the zone times are shown in, by default "UTC".
  - [IMG-SET-042] It shall be named in the IANA form, "Europe/Lisbon" and the like, typed freely and completed as it is typed.
  - [IMG-SET-043] A name that is no such zone shall be refused, with an example.
- [IMG-SET-044] "images config time-format" shall choose between the 24-hour clock, the default, and the 12-hour clock.
- [IMG-SET-045] "images config date-format" shall choose how dates are written, each choice shown by example:
  - [IMG-SET-046] "Sun 14 Jun 2026", the default; "14 Jun 2026"; "14/06/2026"; "06/14/2026"; "2026-06-14"; "Sunday 14th June 2026"; "14th June 2026"; "Sunday 14 June 2026"; "14 June 2026"; "June 14, 2026"; and "Sunday, June 14th, 2026".
- [IMG-SET-047] A zone, a clock or a date format that changes shall have the pictures already posted that carry a date drawn again: the calendars [COR-CAL-012] and the check-in calls [ATT-CAL-071]. One already held shall change nothing.

### The colour of the fastest lap
- [IMG-SET-048] "images config fastest-lap-colour" shall set the colour that marks the fastest lap of a race on its results, by default "#A020F0".
- [IMG-SET-049] The colour shall be a "#" and exactly six hexadecimal digits, of either case. Anything else shall be refused with a clear error.
- [IMG-SET-050] The reply shall state the contrast of the colour against the background the race results template draws behind it, and shall warn where it is below 4.5:1, under which text of that size is hard to read. The colour shall be saved all the same.
  - [IMG-SET-051] The background is every shape the template marks with the class "fastest-lap-background". Where several are marked the lowest contrast shall be stated.
  - [IMG-SET-052] Where the template marks none, or marks one whose colour cannot be read as a plain colour, the contrast shall be said not to have been measured, naming the class.
  - [IMG-SET-053] So it shall where the template is missing or at fault, with the reason.
- [IMG-SET-054] Where per-tier colours are on, the contrast shall be measured against the background each division of the season under way is drawn with, and the lowest stated once, naming its division.
  - [IMG-SET-055] Where several divisions share the lowest, each shall be named, in the order of their tiers; where all do, the reply shall say it is the same for every division.
  - [IMG-SET-056] The divisions whose background cannot be measured shall be named together with the reason, and the lowest of the others stated. Where none can be measured only the reason shall be given.
- [IMG-SET-057] Where per-tier colours are off, it shall be measured once, against the background as the template has it, and no division named. Where they are on but no season is under way, or the season holds no division, it shall be measured so too and the reply shall say that no tier was measured.

### Whether a nationality is accepted
- [IMG-SET-058] "images config nationality-toggle" shall state whether a driver's nationality is accepted at all. By default it is.
- [IMG-SET-059] While it is, a driver holding none shall be drawn without a flag and reported as IMG-ART-035 has it, whether or not the signup module is on.
- [IMG-SET-060] While it is not, no driver's flag shall be drawn and nothing shall be reported.
- [IMG-SET-061] It shall be changed whether the module is on or off, and hold in test mode as elsewhere.
- [IMG-SET-062] It shall be fixed for a season from the confirmation of the season's configuration until the season ends. A change shall then be refused, naming the season and when the command is available again.
- [IMG-SET-063] Every season shall keep whether a nationality was accepted, recorded when its configuration is confirmed whether or not the signup module is on, replaced if it is confirmed again, and deleted with the season.
- [IMG-SET-064] The reply shall say what the signup wizard and the pictures now do.

## The colours of a tier
- [IMG-COL-001] A league may give each division colours of its own, so that one template serves every tier. This is optional: no template shipped with the bot marks a colour slot.
- [IMG-COL-002] "images config per-tier-colour-toggle" shall take whether pictures are drawn in each tier's colours. By default they are not, and while they are not no colour shall be applied to a template and none asked of a division.
  - [IMG-COL-003] Switching them on shall never be refused. Unless they were on already, the reply shall name each slot that lacks a colour IMG-COL-011 asks for with the division lacking it, or say that every slot it asks for is set.

### The slots of a template
- [IMG-COL-004] A template marks a slot by a class on an element: "colour-fill-<slot>" for its fill, "colour-stroke-<slot>" for its stroke and "colour-stop-<slot>" for the colour of a gradient stop, the rest of the name being the slot's.
- [IMG-COL-005] Every template may mark slots and none need.
- [IMG-COL-006] A slot marked on a group shall apply to everything the group holds.
- [IMG-COL-007] The colours of a division shall be applied to the template before anything is placed on it, so that a colour the template states for the bot to read is the one the league chose.
- [IMG-COL-008] They shall stand over the template's own colours, and below any colour the data gives a field, such as that of a fastest lap or of a result.
- [IMG-COL-009] A slot with no colour shall be left as the template has it, and the picture drawn.
- [IMG-COL-010] Where the colours of a division cannot be read or applied the picture shall be drawn in the template's own, and the notice shall say "the colours of <division> could not be applied, so the graphic is drawn in the template's own colours".

### What a missing colour withholds
- [IMG-COL-011] While per-tier colours are on, every slot marked by a template that an output switched on draws shall have a colour for every division of the season under way that is not cancelled.
  - [IMG-COL-012] One that has none shall be reported by "images config view" and by both reviews, against every output the template serves, in the same words.
  - [IMG-COL-013] It shall withhold the confirmation of the configuration and the first confirmation of the placements.
- [IMG-COL-014] A template that marks no slot shall ask for no colour, whatever another marks, and a league with no division shall be asked for none.

### Setting one colour
- [IMG-COL-015] "images config per-tier-set-colour" shall take a division, a slot and a colour, the colour in the form IMG-SET-049 gives.
- [IMG-COL-016] The colour shall be kept under the division's name, told as IMG-ART-004 has it, so that a tier keeps its colours from one season to the next.
  - [IMG-COL-017] A division given another name shall not take its colours with it.
  - [IMG-COL-018] The division is typed freely, completed from those of the season. Colours may be set for one no season holds.
- [IMG-COL-019] A slot's name shall be one to sixty-four letters, digits, hyphens or underscores, and shall be told without regard to case.
- [IMG-COL-020] A slot or a colour out of its form, or a division whose name holds no letter and no digit, shall be refused and nothing saved.
- [IMG-COL-021] A slot no template marks shall be saved all the same, the reply saying that none marks it yet.
- [IMG-COL-022] A colour may be set while per-tier colours are off, the reply saying that it is kept but not drawn.
- [IMG-COL-023] There shall be no command to clear a colour.

### Setting several colours of a tier
- [IMG-COL-024] "images config per-tier-bulk-colour" shall take a division and open a form to paste slots and colours into, one pair to a line.
- [IMG-COL-025] A line shall hold a slot and a colour, parted by a space, a tab, an equals sign, a colon or a comma.
  - [IMG-COL-026] A line beginning with "#" shall be passed over, and so shall an empty one.
- [IMG-COL-027] Every fault shall be reported at once, by its line, and where any line is at fault nothing shall be saved.
  - [IMG-COL-028] A slot given twice with two colours is a fault, and so is a text naming no colour at all.
- [IMG-COL-029] A slot the text does not name shall keep its colour.
- [IMG-COL-030] The reply shall say how many colours changed and how many were already held.

### Importing the colours of several tiers
- [IMG-COL-031] "images config colour-xml-import" shall take an XML file, or open a form to paste its text into where none is attached.
- [IMG-COL-032] The text shall hold a "division" block for each tier, told by its "name", with a "colour" element for each slot, told by its "slot".
- [IMG-COL-033] Text that cannot be parsed shall be refused whole.
  - [IMG-COL-034] So shall text that holds no "division" block, and one of which every block is passed over, each reason named.
- [IMG-COL-035] Otherwise a division shall be imported whole or not at all, and the others imported whatever becomes of it. A block shall be passed over where it:
  - [IMG-COL-036] names no division, or one with no letter and no digit in its name;
  - [IMG-COL-037] names a tier an earlier block named, under the same spelling or another, "Division 1" and "Division-1" being one tier, the reason naming the earlier block;
  - [IMG-COL-038] holds a slot or a colour that cannot be read, or a slot given twice with two colours; or
  - [IMG-COL-039] holds no colour.
- [IMG-COL-040] The reply shall name every tier imported, and every block passed over with its reason.
- [IMG-COL-041] A file shall be refused where it is empty, is not UTF-8, or is larger than 100 KB.
- [IMG-COL-042] Where an import cannot be saved, none of its tiers shall be, and the reply shall say to run it again.
- [IMG-COL-043] Either form shall be refused, and nothing saved, where the module was switched off while it stood open.

## What the reviews and the view report
- [IMG-REP-001] The state of the module's configuration shall be shown by "season config-review", "season placements-review" and "images config view".
- [IMG-REP-002] The three shall read the same evaluation of it, and so shall the two confirmations, so that what a review shows as standing in the way is exactly what its confirmation is refused for.

### What each shows
- [IMG-REP-003] "images config view" shall show the whole of it:
  - [IMG-REP-004] whether Inkscape is found;
  - [IMG-REP-005] the template folder and each of the sixteen templates, with its file and what is at fault in it;
  - [IMG-REP-006] the folder of each class of artwork, and whether it can be read;
  - [IMG-REP-007] the time zone, the clock, the date format, the colour of the fastest lap, the settings of driver portraits and the nationality switch;
  - [IMG-REP-008] whether per-tier colours are on, and the colours set, by division; and
  - [IMG-REP-009] the nine outputs.
- [IMG-REP-010] Each review shall state, under its image section:
  - [IMG-REP-011] that Inkscape is absent, where it is;
  - [IMG-REP-012] the nine outputs;
  - [IMG-REP-013] how many of the sixteen templates can be used, and each of the others with its fault and what to do about it, those that stand in the way of the confirmation apart from those that do not;
  - [IMG-REP-014] the folder of each class of artwork, and whether it can be read; and
  - [IMG-REP-015] the settings of driver portraits and the nationality switch, as "images config view" states them.
- [IMG-REP-016] While the module is off, each review shall state the nationality switch alone there.
- [IMG-REP-017] Where the section cannot be read the review shall say so in its place, and go on with the rest.

### How an output is shown
- [IMG-REP-018] Each output shall be shown as on (✅), as off (❌) or as on and at fault (⚠️).
- [IMG-REP-019] One not on and sound shall say why beneath itself, each reason with the command that puts it right.
  - [IMG-REP-020] A template at fault shall be named by itself: which phase of the forecast, whether for a sprint round or another, or the notice of a mystery round; qualifying or race results; driver or constructor standings.
  - [IMG-REP-021] One that is off shall say that it is posted as text, the command that switches it on, and all that would have to be put right first: its templates at fault, the module it draws from being off, a missing tier colour, and the absence of Inkscape.
  - [IMG-REP-022] That shall be what would be shown against it were it on, so that switching it on surprises no one. A template too small for the season is the exception, being measured only as the output is switched on.

### What withholds a confirmation
- [IMG-REP-023] These are the faults of the module's configuration that count against a season, each judged at the configuration review as at the placements review. What they withhold, and until when, is core's [COR-CNF-023, COR-CNF-027]:
  - [IMG-REP-024] the absence of Inkscape;
  - [IMG-REP-025] a template at fault that an output switched on draws;
  - [IMG-REP-026] a folder of artwork that leads outside the bot's own and that an output switched on draws from;
  - [IMG-REP-027] a missing tier colour, as IMG-COL-011 has it; and
  - [IMG-REP-028] settings of driver portraits under which none would ever be fetched.
- [IMG-REP-029] A template at fault that only outputs switched off draw shall be shown as a warning.
- [IMG-REP-030] A folder of artwork that is missing or empty shall be shown as a warning.
- [IMG-REP-034] The placements review and "images config view" shall state how deeply the templates were checked, and claim no check that was not made.

### How a fault is worded
- [IMG-REP-035] The two reviews and "images config view" shall state each fault in plain words, in terms of the drawing and the folder the league configured, and in the same words as each other. They name no field, and no program but Inkscape.
  - [IMG-REP-036] The exact fault shall be written to the bot's own log on the host.
  - [IMG-REP-037] An "images template" command answers a manager who has just named one file, and shall name the field or the path at fault.
- [IMG-REP-038] Each fault shall be followed by the command that puts it right, named in full:
  - [IMG-REP-039] for a template, the "images template" command of that template or, where the fault is the folder's, "images config template-directory";
  - [IMG-REP-040] for a folder of artwork, the "images config" command of that folder;
  - [IMG-REP-041] for an output that is off, "images config toggle" and the choice that names it; and
  - [IMG-REP-042] for a module that is off, "module enable" and that module.
  - [IMG-REP-043] Where no command puts it right, as where Inkscape is absent, it shall say so.
- [IMG-REP-044] An output shall have one name in the choices of "images config toggle" and in every report.
- [IMG-REP-045] A report too long for one message shall be divided over several, between its sections or between the entries of one, never parting an output from the reasons beneath it.

### Where part of it cannot be read
- [IMG-REP-046] Templates that cannot be read at all are such a fault, and the review shall say so.
- [IMG-REP-047] Where the colours or the portrait settings cannot be read, that check alone shall be passed over, and nothing withheld for it.

## Driver portraits
- [IMG-POR-001] "images use-pfp toggle" shall flip whether the bot obtains drivers' portraits from the pictures of their Discord accounts on the server. By default it does not.
- [IMG-POR-002] While it does not, no portrait shall be obtained by any means, and those in the folder shall be drawn as they stand.
  - [IMG-POR-003] Switching it off shall remove none already obtained.
  - [IMG-POR-004] Switching it on shall schedule the daily update at the time stored, where that is on, and switching it off shall remove it.
- [IMG-POR-005] A portrait shall be drawn on the lineup alone.

### Bringing portraits up to date
- [IMG-POR-006] "images use-pfp prerender-toggle" shall flip whether the portraits a lineup needs are brought up to date just before it is drawn. By default they are.
- [IMG-POR-007] "images use-pfp daily-toggle" shall flip whether the portraits of every driver placed in the season are brought up to date once a day. By default they are not.
- [IMG-POR-008] Neither shall be used while portraits are not being obtained.
- [IMG-POR-009] At least one of the two shall be on while portraits are obtained. A command that would leave neither shall be refused, naming the one to switch on first.
- [IMG-POR-010] Switching any of the three on shall obtain nothing at once. The first portraits come with the next lineup drawn or the next daily update.

### The hour of the daily update
- [IMG-POR-011] Switching the daily update on shall open a form asking for the time of day, filled in with the one stored, which is "03:00" until a league names another.
  - [IMG-POR-012] It shall be read as UTC, and the form shall say so.
  - [IMG-POR-013] It may be typed as "03:00", "3am", "3:30 pm" or "1530" and the like. One that cannot be read shall be refused, with examples, and nothing changed.
- [IMG-POR-014] The setting shall be saved only once a confirmation given after the form is pressed. Until then nothing changes.
  - [IMG-POR-015] The confirmation is seen by the member who opened it alone, and carries "⏰ Enable daily updates", in green, and "Keep it". It closes in place, with no buttons, saying what became of it:
    - [IMG-POR-016] on "⏰ Enable daily updates", "✅ Confirmed. The outcome follows.";
    - [IMG-POR-017] on "Keep it", "↩️ Kept. Nothing was done from this confirmation."; and
    - [IMG-POR-018] left unanswered, "⏱️ This confirmation lapsed. Nothing was done from it. Run `/images use-pfp daily-toggle` again if it is still needed."
  - [IMG-POR-019] It shall lapse after two minutes.
  - [IMG-POR-020] It shall be answered by the member who opened it alone. A press by anyone else shall be refused as not theirs and leave it as it stands, and a second answer shall be refused and change nothing.
- [IMG-POR-021] Whether the module and portraits are on, and the daily update still off, shall be looked at again when the form is sent and when the confirmation is pressed. Where any has changed nothing shall be saved, and the refusal shall say why.
- [IMG-POR-022] Switching the daily update off shall ask for no time and open no form.
- [IMG-POR-023] Where either command switches the daily update on but it cannot be scheduled, the league shall be told that it failed, that the setting is saved, and that the update will be scheduled when the bot next starts with the module on or when the module is next switched on. No success shall be recorded.
- [IMG-POR-024] Where either switches it off but the scheduled update cannot be removed, the league shall be told that the setting is saved and that the update does nothing while it is off.

### The daily update
- [IMG-POR-025] The daily update shall cover every driver placed in a division of the season who is on the server, whether or not their placement is confirmed yet.
- [IMG-POR-026] One due while the bot was stopped shall be skipped and not made late.
  - [IMG-POR-027] So shall one that starts more than five minutes after its time.

### Obtaining a portrait
- [IMG-POR-028] The portrait obtained for a driver shall be the picture they show on the server: the one set for that server where there is one, and that of their account otherwise.
  - [IMG-POR-029] For a driver with neither, none shall be obtained, the picture Discord generates for them being no portrait.
  - [IMG-POR-030] It shall be trimmed evenly about its middle to the shape of the portrait slots of the league's lineup template, and be square where that template has none or cannot be read.
- [IMG-POR-031] A portrait the league placed in the folder itself shall never be replaced or removed, and none shall be obtained for its driver.
- [IMG-POR-032] One already obtained shall be obtained again only where the driver's picture, or the shape of the slots, has changed, or its file is gone.
- [IMG-POR-033] One obtained shall be removed when an update finds that its driver has taken their picture down, when "driver reassign" replaces the account, and when the driver is deleted at the end of a season.
- [IMG-POR-034] A lineup shall wait no more than two seconds for portraits. Those that have not arrived by then are left for the next time.
- [IMG-POR-035] A portrait that cannot be obtained shall not keep the lineup from being drawn. The driver is drawn as if none had been sought, and it is tried again at the next occasion.

## Templates
- [IMG-TPL-001] A template is an SVG drawing whose fields the bot fills. One template serves every division of the league, naming none of its teams, drivers or tracks.
- [IMG-TPL-002] A picture shall be drawn at the width and height its template declares, cut only as IMG-TPL-053 and IMG-TPL-056 have it.
  - [IMG-TPL-003] The size is the width and height of the drawing's outermost element, in pixels, points, picas, inches, centimetres or millimetres, or its view box where either is absent or a percentage. It is rounded to whole pixels.

### When a template is valid
- [IMG-TPL-004] A template is valid where:
  - [IMG-TPL-005] its file is in the template folder and can be read, one that cannot being told apart from one that does not parse;
  - [IMG-TPL-006] it parses as SVG. One that does not shall be reported as an invalid SVG file, naming the file and what is wrong in it, and never in the parser's own words;
  - [IMG-TPL-007] it declares a size;
  - [IMG-TPL-008] it holds every mandatory field of its kind;
  - [IMG-TPL-009] its collections are numbered as IMG-TPL-038 has it;
  - [IMG-TPL-010] it holds no field that belongs only to another template of the same output or of the same module, which shows it is the wrong file for its place, the template it belongs to being named;
  - [IMG-TPL-011] it holds no field for a circuit map, unless it is the calendar's or the check-in call's;
  - [IMG-TPL-012] its picture slots keep to the shapes IMG-ART-019 asks; and
  - [IMG-TPL-013] its text boxes are sound, as IMG-TXT-021 has it.
- [IMG-TPL-014] It shall be judged when its command names it, when the template folder is changed, when its output is switched on, at the two reviews and their confirmations, and just before each picture is drawn, against the data to be drawn.
- [IMG-TPL-015] The faults are looked for in turn, and only the first kind met is reported. A template put right may be refused again for another.
- [IMG-TPL-016] Where several mandatory fields are missing, the reply shall name the first eight and say how many more there are.
- [IMG-TPL-017] A field name the bot does not know shall be neither a fault nor reported. A misspelt optional field is left as the template drew it.

### Fields
- [IMG-TPL-018] A field is told by the identifier ("id") of an element of the drawing.
  - [IMG-TPL-019] Where no element has the name of a field for its identifier but a layer has it for its label, that layer is the field.
  - [IMG-TPL-020] Where both are there and are not the same element, the one with the identifier is the field.
  - [IMG-TPL-021] An element in the drawing's definitions is never a field.
- [IMG-TPL-022] A field that is a layer or a group shall be filled through the one text element, or the one image, it holds. Where it holds none or several, the field cannot be filled: a fault where it is mandatory, reported and left alone where it is optional.
  - [IMG-TPL-023] A text may be placed on a "text" element or on a "tspan" within one.
- [IMG-TPL-024] A mandatory field that is missing, or whose value cannot be worked out, shall keep the picture from being drawn. An optional one shall not.
- [IMG-TPL-025] A field with no value shall be emptied where it is text and removed where it is a picture.
  - [IMG-TPL-026] An optional picture field that names no file of its own, and for which there is nothing to draw, may be left as it stands, drawing nothing.
- [IMG-TPL-027] A value known to be empty, such as the name on a seat nobody holds, is no fault, and nothing shall be reported for it.
- [IMG-TPL-028] A field may carry no value at all, serving by its place or its colour alone, as a crop point does.
- [IMG-TPL-029] A field given a colour by the data shall still be filled as any other. The colour shall be seen whatever the template's own styles say.
  - [IMG-TPL-030] Where the data decide which colour, the colours themselves shall be read from the template's stylesheet, by the class names given for the picture. One the template gives no rule for shall not be applied.
- [IMG-TPL-031] Every template may hold a "division_logo" field, optional, on which the logo of the division is placed. No template shipped with the bot holds one.
- [IMG-TPL-032] The fields that head a picture are the same on every template that holds them, and each table below lists only whether they are mandatory: "season_number", the number of the season; "division_name", the name of the division; and "division_tier", its tier.

### Groups
- [IMG-TPL-033] Any field may be wrapped in a group named after it with "_group" added. Wherever the field would be emptied or removed the whole group shall be removed instead, so that a label or a plate drawn round a value leaves with it.
  - [IMG-TPL-034] A template need not declare such a group unless the tables below make it mandatory. Those they name are not the only ones it may declare.
- [IMG-TPL-035] A group may wrap one field, one member of a collection, a block of fields that stand or fall together, or the heading of a column. One wrapping the heading of a column shall hold no cell of any row, a cell leaving with its row.
- [IMG-TPL-036] Removing a group shall not resize the picture.

### Collections
- [IMG-TPL-037] A collection is a set of fields a template repeats: the rounds of a calendar, the rows of a classification, the teams of a lineup. Its members are told by a number alone.
  - [IMG-TPL-038] They shall be numbered from 1 without a gap or a leading nought, or the template is at fault.
  - [IMG-TPL-039] A template shall declare at least one member of each collection, or be at fault, save where its table says that the collection may be left out.
  - [IMG-TPL-040] The reserve team of a lineup is a member with no number.
- [IMG-TPL-041] The number of members a template declares is its capacity, whatever the picture.
  - [IMG-TPL-042] Members beyond the data shall be removed, and nothing reported.
  - [IMG-TPL-043] Data beyond the members is a fault: the picture shall not be drawn, neither cut short in silence nor carried on to a second picture. The report shall name the template and give the count of the data, the capacity of the template and what would have been left out.
  - [IMG-TPL-044] A collection a template may leave out altogether shall not be exceeded by a template that declares no member of it.
  - [IMG-TPL-045] A member the league has and has left empty, such as a team that has recruited nobody, shall be drawn empty and not removed, save where a picture's section leaves it out.
  - [IMG-TPL-046] Where a collection stands within a member of another and that member's own setting bounds it, as the seats of a team bound its cars, the members declared are the most that can be drawn. Those beyond the member's setting shall be removed, and nothing reported.
- [IMG-TPL-049] The template of every output that is on shall be measured against each division of the season that is not cancelled. One with too few teams, seats, reserves, rows, rounds or sessions is a fault, naming the division and the template, how many it needs and how many the template draws, and saying to enlarge the template or switch the output off.
- [IMG-TPL-051] Where a picture has nothing to say without a member, as a calendar with no round, drawing it with none shall be a fault naming the division. Each section says which.
- [IMG-TPL-052] The number of a member is a value the picture draws only where its section says so, as the row of a classification is a position. Otherwise it is a place on the picture and shall not be drawn.

### Cutting a picture to what it holds
- [IMG-TPL-053] A calendar, a lineup, a results picture, a standings picture and an attendance sheet shall be cut below the last member drawn, so that a division of twenty drivers is not drawn on a picture built for fifty.
  - [IMG-TPL-054] The cut is at the height of the last member's "<collection>_<x>_vertical_crop_point" field.
  - [IMG-TPL-055] The field is mandatory on the calendar, for every round, and optional elsewhere. A template without it is drawn at full height.
- [IMG-TPL-056] A standings picture and an attendance sheet shall be cut likewise beside the last round drawn.
  - [IMG-TPL-057] The left edge of the round's "round_<x>_horizontal_crop_point" field marks the end of the round columns, and its right edge is where the picture is cut.
  - [IMG-TPL-058] The field is optional. A template without it is drawn at full width.
- [IMG-TPL-059] The band a template draws beneath its rows, in a "footer_group" field, shall be carried up to the cut and kept, on every picture that is cut but the calendar, which has no such band.
- [IMG-TPL-060] What stands wholly beyond the round columns shall be carried in with the cut and kept.
- [IMG-TPL-061] A line, a rectangle, or a path that is one straight rule, drawn across the cut shall be shortened so as to keep its distance from the edge.
  - [IMG-TPL-062] Any other path, whatever has been scaled or rotated, and whatever stands in the drawing's definitions shall be left as it stands.
- [IMG-TPL-063] Anything else drawn wholly below the cut is lost.
- [IMG-TPL-064] The crop point of the last member a template declares shall stand at the edge of the drawing. Where it does not, and a picture reaches that member, the picture shall be cut there all the same, and the template reported.
- [IMG-TPL-065] A picture with no member to draw, or no round, shall not be cut.

### The veil over a cancelled round
- [IMG-TPL-066] A "round_<x>_cancelled" field stands for the cancellation of its round, drawn over the round on a calendar and over its heading on a standings picture or an attendance sheet. It carries no value: it is kept where the round is cancelled and removed otherwise.
  - [IMG-TPL-067] It shall be drawn after every other field of its round, and within the round's group where the template has one.
  - [IMG-TPL-068] It shall stand above the round's crop point on a calendar, and to the left of it on the others.
  - [IMG-TPL-069] Where it has a box, every other field drawn of its round, or of its heading, shall have its own position within that box, the group and the crop point apart. One with no box is not measured.
  - [IMG-TPL-070] A template that places it otherwise is at fault.

## Text
- [IMG-TXT-001] **A text shall never be cut.** No picture shortens a value or ends it with dots. It is drawn in full, however small it must be set.
- [IMG-TXT-002] A text shall be drawn in the capitals and small letters it carries. "text-transform" has no effect.

### The box of a text
- [IMG-TXT-003] A text may be given a box, the room it must keep within, in either of two ways:
  - [IMG-TXT-004] by an "inline-size", its width. Its height is then its "max-lines" times its line height, centred on the place the field stands at; or
  - [IMG-TXT-005] by a "shape-inside" naming a rectangle of the template, which is never drawn itself. Where a field has both, the rectangle is used.
- [IMG-TXT-006] A field that may hold a value of any length, such as the name of a person, a circuit, a country or a grand prix, a date or a time, should be given one.
  - [IMG-TXT-007] One with none shall be drawn on a single line at the size the template sets, however far it runs, and nothing shall be reported.
- [IMG-TXT-008] "inline-size", "shape-inside" and "max-lines" are read from the field itself, and not from a group round it. Where the field is itself a group, they are read from the text inside it. Its font and its line height may be set on either.
- [IMG-TXT-009] "max-lines" is the number of lines a text may take, whichever way its box is given. Without one, a text in a rectangle may take the lines the rectangle has room for, and any other takes one.
- [IMG-TXT-010] A text too long for one line shall be broken between words, up to that number of lines. A single word wider than its box shall be broken within itself.
  - [IMG-TXT-011] The line breaks a person typed shall be kept, blank lines among them, each counting as a line.
- [IMG-TXT-012] Where it still does not fit, its size shall be reduced, half a pixel at a time, and the text broken again, until it does.
  - [IMG-TXT-013] Its line height shall be reduced in proportion, so that a rectangle holds more lines of a smaller text.
  - [IMG-TXT-014] Each field shall be reduced by itself, no other following it.
  - [IMG-TXT-015] A text set below half the size the template gives shall be reported, naming the field.
  - [IMG-TXT-016] It shall not be set smaller than one pixel, and one that does not fit even so shall be drawn as it is.
- [IMG-TXT-017] The lines of a text shall be centred on the height of its box, so that one line and two sit alike.
  - [IMG-TXT-018] Those in a rectangle shall start at its top instead.
  - [IMG-TXT-019] Each line shall keep the alignment the field declares.
- [IMG-TXT-020] The bot measures a text against its box and nothing else. A template that gives a field several lines leaves the room for them.
- [IMG-TXT-021] The box of a text is at fault, and so the template, where:
  - [IMG-TXT-022] its "shape-inside" names a rectangle the template does not hold;
  - [IMG-TXT-023] it has no width a text could be set in, or no height and no "max-lines";
  - [IMG-TXT-024] its "max-lines" is not a whole number above nought;
  - [IMG-TXT-025] its "max-lines" is above one and it has neither an "inline-size" nor a "shape-inside"; or
  - [IMG-TXT-026] it stands in a rectangle, or may take several lines, and no line height is set for it.

### Fonts
- [IMG-TXT-027] A template sets its fonts, by "font-family" on a text or on anything it stands in, the nearest one counting. The bot has no setting for them.
- [IMG-TXT-028] Where several are named the first the machine carries shall be used, for measuring as for drawing.
- [IMG-TXT-029] Where the machine carries none, another shall take its place and be reported, naming the field and the font.
  - [IMG-TXT-030] It shall be reported too where the first named is absent and a later one is used.
  - [IMG-TXT-031] So shall a text that names no font, or only a general one such as "sans-serif".
  - [IMG-TXT-032] A font embedded in a template shall not be used. The machine must carry it.
- [IMG-TXT-033] A font whose names cannot be read shall be taken as one the machine does not carry. One whose widths cannot be read shall keep a picture from being drawn that has a text to fit in a box with it.
- [IMG-TXT-034] Two machines with different fonts may so draw one picture differently.
- [IMG-TXT-035] A font installed while the bot runs shall be used once the bot is restarted.

## Artwork
- [IMG-ART-001] Artwork shall be a plain SVG file.
  - [IMG-ART-002] Files of any other kind, and names in capitals, are not found.
- [IMG-ART-003] A template may carry pictures of its own on no field. Where one names a file that is not there, no picture shall be drawn, and the element and the file shall be named.

### The name of a file
- [IMG-ART-004] A file is named after what it stands for: trimmed, its accents removed, in small letters, every run of anything but letters and digits turned into one underscore, and none left at either end. "Golf GP" is found as "golf_gp.svg", and "Echo Racing (B)" as "echo_racing_b.svg".
- [IMG-ART-005] What each class is named after:
| Class | Named after |
|---|---|
| Circuit maps | the name of the track, or "mystery" |
| Team images | the shorthand of the team |
| Flags | the name of the country, or "mystery" or "other" |
| Portraits | the Discord ID of the driver's account |
| Marks of a change of position | "position_change_gained", "position_change_lost" or "position_change_none" |
| Marks of a race result | "race_p1", "race_p2", "race_p3", "race_points" or "race_fastest_lap" |
| Marks of a qualifying result | "qualifying_p1", "qualifying_p2", "qualifying_p3" or "qualifying_points" |
| Marks of an attendance total | "attendance_limit_near" or "attendance_limit_reached" |
| Weather conditions | "clear", "light_cloud", "sunny", "overcast", "mixed", "rain", "wet" or "very_wet" |
| Tyre compounds | "soft", "medium", "hard", "intermediate" or "wet" |
| Division logos | the name of the division |

- [IMG-ART-006] The rules a team's shorthand is held to, so that it always names one file, are core's [COR-TEA-020, COR-TEA-021], and hold whether or not the image module is on.

### Where a file is found
- [IMG-ART-007] A file shall be looked for in this order, and the first found drawn:
  - [IMG-ART-008] the file of that name in the league's folder for the class;
  - [IMG-ART-009] the fallback in the league's folder;
  - [IMG-ART-010] for what is the bot's own to name, the file of that name shipped with the bot; and
  - [IMG-ART-011] the fallback shipped with the bot.
- [IMG-ART-012] Where there is none the picture shall not be drawn.
- [IMG-ART-013] Drawing any but the first shall be reported, naming what had no file, and saying which was drawn: a fallback, or the bot's own file, which is no fallback.
- [IMG-ART-014] What is the bot's own to name is every mark, every weather condition, every tyre compound, and "mystery" and "other". Nothing else is: a league that supplies flags for most countries shall not be given the bot's for the rest.
- [IMG-ART-015] The fallback of a class is "fallback.svg". The marks have two instead, "position_change_fallback.svg" for a change of position and "standings_attendance_fallback.svg" for the others, looked for before "fallback.svg" in the same folder.
- [IMG-ART-016] Where there is nothing to draw, such as the flag of a driver who gave no nationality, no file shall be looked for. A field may be said, in the tables below, to draw its class's fallback then instead, and nothing shall be reported.
- [IMG-ART-017] A folder that cannot be resolved shall be reported as such, naming it and the reason. One that is merely empty or missing is a folder with no file in it.
- [IMG-ART-018] The logo of a division is the exception to IMG-ART-013. Where a league has supplied none the bot's own fallback, which draws nothing, shall be used, and nothing reported.

### The shape of a slot
- [IMG-ART-019] Every slot of one class on one template shall have the same proportions, for the circuit maps, team images, flags, portraits, weather conditions and tyres.
  - [IMG-ART-020] Which proportions is the league's to choose: those most slots of the class have are taken, and any slot that differs is a fault, named as one of shape.
  - [IMG-ART-021] Proportions within a hundredth of each other are the same.
  - [IMG-ART-022] Marks and division logos are not held to it.
- [IMG-ART-023] A slot may be drawn stretched to its field, by 'preserveAspectRatio="none"', only where it is a mark's. One of any other class that says so is a fault.
- [IMG-ART-024] Two templates may draw one class in different proportions, and nothing shall be said of it.
- [IMG-ART-025] Artwork should have the proportions of its slot, with clear margins where its subject does not fill it. Artwork that has not shall be fitted within the slot, its outermost colour carried across the band left over. The bot adds no margin of its own.
- [IMG-ART-026] The artwork shipped with the bot is drawn at one shape for each class:
  - [IMG-ART-027] flags at three to two, and every other class square.
  - [IMG-ART-028] Where one is fitted into a slot of another shape it shall be reported, naming both shapes and saying that a file of the league's own ends it.

### Flags
- [IMG-ART-029] The flags of drivers and of rounds shall be drawn from one folder, each named after a country.
- [IMG-ART-030] The flag of a round is that of the country of its track. Circuits in one country share its flag.
- [IMG-ART-031] The flag of a driver is that of the country of the nationality they hold, whichever season is drawn, "British" giving "united_kingdom.svg".
  - [IMG-ART-032] Every nationality the signup wizard accepts has its country, and every member state of the United Nations its nationality: "Bissau-Guinean", "Congolese (Kinshasa)" and "Dominican (Dominica)" tell those states from the ones they share a name with.
  - [IMG-ART-033] A driver whose nationality is "Other" shall be drawn with "other.svg".
  - [IMG-ART-034] A test driver's flag is found as any driver's is.
- [IMG-ART-035] A driver holding no nationality shall be drawn without a flag, and reported while nationalities are accepted.
- [IMG-ART-036] While they are not, no flag shall be drawn for any driver, one who holds a nationality from before included, and nothing shall be reported.

### Circuit maps
- [IMG-ART-037] A round is pictured by its flag, its circuit map, or both, each on a field of its own: one ending in "_flag" for the flag, and in "_image" for the map.
- [IMG-ART-038] Only the calendar and the check-in call may draw a circuit map. Each may draw either, both or neither, and the calendar may choose differently for each round.
- [IMG-ART-039] The two templates shipped with the bot draw both.
- [IMG-ART-040] A flag not found shall never be replaced by a map, nor a map by a flag.

### Portraits the bot obtains
- [IMG-ART-041] Portraits are the one class the bot may obtain for the league, where the league asks for it, as IMG-POR-001 has it. They are written to the league's folder for them.

## What a picture shows
- [IMG-SHW-001] A picture shall tell at least what the text it stands for tells, save that a time is shown in one zone for every reader, and that nothing on it can be pressed. It may tell more.
- [IMG-SHW-002] A picture shall decide nothing. An order, a tie, an award of points or a sanction is drawn as the module that owns it recorded it.
- [IMG-SHW-003] What a picture and a text both show shall read the same on both.
- [IMG-SHW-004] What a picture shows shall be read when it is drawn.

### People
- [IMG-SHW-005] A person shall be drawn under the name they go by on the server, a picture being unable to carry a mention.
- [IMG-SHW-006] Where that cannot be reached, the first of these that is there shall be taken:
  - [IMG-SHW-007] the server name recorded in their signup to the season drawn or, where they made none, in their latest;
  - [IMG-SHW-008] the Discord username recorded in the same signup;
  - [IMG-SHW-009] the name of a test driver; and
  - [IMG-SHW-010] their Discord ID.
- [IMG-SHW-011] Each shall be drawn without any mention, emoji or formatting it holds, the words formatting wraps being kept. A name with nothing left is passed over for the next.
- [IMG-SHW-012] One person shall have one name throughout a picture.
- [IMG-SHW-013] A mention of a member within a text a person wrote shall be replaced, where it stands, by that member's name.

### Teams
- [IMG-SHW-014] A team shall be drawn under its full name, as the division has it when the picture is drawn, whatever has become of its role.
- [IMG-SHW-015] One team shall have one name throughout a picture.
- [IMG-SHW-016] Its image shall be found by its shorthand on every picture that draws one.

### Dates and times
- [IMG-SHW-017] A date and a time shall be drawn in the zone, the clock and the date format the league has set, the zone's abbreviation following the time.
- [IMG-SHW-018] That zone is the same for every reader, where a text shows each their own.

### Mystery rounds
- [IMG-SHW-019] A round of the mystery format shall be drawn as any other, on every picture, its track concealed:
  - [IMG-SHW-020] "Mystery Grand Prix" for its grand prix;
  - [IMG-SHW-021] "Mystery" for its country and for its track; and
  - [IMG-SHW-022] the file "mystery.svg" for its flag and for its circuit map, one being shipped for each and a league being free to place its own.

## Posting a picture
- [IMG-PST-001] A picture stands for a text. When it is posted, posted again and taken down, and in which channel, is for the specification of what it shows: core for the calendar and the lineup, and otherwise the module.
- [IMG-PST-002] It shall carry no text beside it unless its section says so.

### While its message stands
- [IMG-PST-004] The picture of the check-in call, and those of a verdict and its banner, carry no value that becomes false while their message stands. What a button of the call changes is in the message beneath, and a verdict records what was decided when it was decided.

### When a picture cannot be drawn
- [IMG-PST-007] A picture that cannot be drawn shall be posted as the text it stands for, whatever caused the posting.
  - [IMG-PST-008] Three commands are the exception, their purpose being the picture itself: "division calendar-sync" [COR-CAL-017], "team lineup" [COR-LIN-021] and the previews. Each shall be refused with the reason.
  - [IMG-PST-009] One picture that cannot be drawn shall not keep the others of the same occasion from being drawn and posted.
  - [IMG-PST-010] The text posted for it shall carry its part alone, and not repeat what a picture already posted shows.
  - [IMG-PST-011] Whether it is drawn or not shall never keep back, delay or change anything the module that owns the posting does.
- [IMG-PST-012] A picture shall be given up where Inkscape takes longer than two minutes over it, or where it is larger than Discord takes on the server it is posted to, the size and the limit being named.
- [IMG-PST-014] What is wrong shall be told by whose it is to put right:
  - [IMG-PST-015] a fault the league can put right is named in its own words, with what to correct;
  - [IMG-PST-016] a fault in the bot is named by its kind in plain words, saying that it is the bot's, that its detail is in the host's log, and what posts the picture once it is cleared; and
  - [IMG-PST-017] where Inkscape is absent, that the host must install it, and what posts the picture once it has.
  - [IMG-PST-018] The raw message of a program shall never be shown.

### What a picture had to do without
- [IMG-PST-019] What a picture was drawn without, or drawn differently for, shall be a **notice**. It shall not keep the picture from being posted.
- [IMG-PST-020] Notices shall be grouped by kind, each kind headed in plain words:
| Heading | What it tells |
|---|---|
| Font substituted | the font named, that the machine lacks it, and what was used instead |
| Text set smaller | a text set below half the size the template gives |
| Artwork not supplied by the league | the class and the value with no file, and whether a fallback or the bot's own file was drawn |
| Packaged artwork stretched | the shape of the bot's file and that of the slot it was fitted into |
| Field left empty | an optional field whose value could not be worked out, or that could not be filled |
| Crop point off the canvas | a last crop point that does not stand at the edge of the drawing |
| Tier colours not applied | a division whose colours could not be applied |

- [IMG-PST-021] The notices of a picture shall be recorded in the log channel, in one message, and never in a channel drivers read.
  - [IMG-PST-022] The message shall open with the member and the change it was written for, or with the bot where no member caused it, and say what was drawn: the championship, the session or the round.
  - [IMG-PST-023] One met once shall name its field. One met several times shall be told once, with how many.
  - [IMG-PST-024] A template shall be named as the league knows it, "the calendar template", and no kind by a code.
- [IMG-PST-025] A command that drew a picture shall list its notices in its reply too, under "Image notices", by the picture they were met in, each with a link to the message in the log channel.
  - [IMG-PST-026] Where that message could not be written, the link alone shall be left out.
  - [IMG-PST-027] It shall list those of every picture it drew.
  - [IMG-PST-028] The notices of a picture that then had to be posted as text, or whose command was refused for it, shall be listed all the same.

### The name of the file
- [IMG-PST-033] The file of a picture shall be named for what it shows, by these parts in this order, joined by underscores, one that is not known being left out:
  - [IMG-PST-034] "season<N>", for the season;
  - [IMG-PST-035] "division<T>", for the tier of the division, or its name, told as IMG-ART-004 has it and cut to forty characters, where it has no tier;
  - [IMG-PST-036] "round<Z>", for the round, on every picture but the lineup and the calendar; and
  - [IMG-PST-037] what it shows: "calendar", "lineup", the session of a results picture, "standings_drivers", "standings_constructors", "attendance", "checkin", "weather_p1", "weather_mystery", "verdict", "verdict_banner" and the like.

## Previews
- [IMG-PRE-001] The "images test" commands shall draw a picture for a league manager to judge, posting nothing to any division's channel and changing no record of the league.
- [IMG-PRE-002] There shall be one for each kind of picture: calendar, lineup, results, standings, attendance, rsvp, weather-p1, weather-p2, weather-p3, weather-mystery, verdict and verdict-banner.
- [IMG-PRE-003] The commands for the calendar and the lineup shall take a division; the others shall take a division and a round. Each is mandatory.
- [IMG-PRE-004] Each shall draw the league's own data, as a posting for that division and round would, inventing only what a league cannot have yet. Its section says what.
- [IMG-PRE-005] A preview is there for a league to judge its artwork by, and need not follow every setting a posting would.
  - [IMG-PRE-006] It shall find its artwork where a posting would, and fall back as one would.
  - [IMG-PRE-007] Its files shall be named for their season, division and round as a posting's are.

### What a preview draws from
- [IMG-PRE-008] It shall draw the season that is under way, whether or not its placements have been confirmed. One completed or cancelled shall not be drawn.
  - [IMG-PRE-009] One whose placements are not confirmed shall be drawn exactly as one whose placements are.
- [IMG-PRE-010] A cancelled division shall be offered and drawn as any other.
- [IMG-PRE-011] The seats of a division that has seated any driver shall be drawn as they stand, an empty one empty.
  - [IMG-PRE-012] A driver whose placement is not confirmed yet is not drawn, as no posting draws one.
  - [IMG-PRE-013] Where the division has seated nobody, every seat shall be given an invented driver.
  - [IMG-PRE-014] An invented driver's nationality shall be one the signup wizard accepts, and none where nationalities are not accepted.
- [IMG-PRE-015] A test driver shall be drawn by the name it was created with, and is a driver as any other.
- [IMG-PRE-016] A driver holding no nationality shall be drawn without a flag.
- [IMG-PRE-017] It shall read the same data in the same way whether or not test mode is on.
- [IMG-PRE-018] In a league that runs without reserves, no preview shall draw the reserve team or invent a driver for it.

### What a preview is refused for
- [IMG-PRE-019] A preview shall be refused with a clear error, before anything is drawn, where:
  - [IMG-PRE-020] the server has no season under way, naming the command that starts one;
  - [IMG-PRE-021] the season has no division of that name, the choices offered being its divisions;
  - [IMG-PRE-022] the division has no round of that number;
  - [IMG-PRE-023] for the calendar, the division has no round;
  - [IMG-PRE-024] for the lineup, the results, the standings, the attendance sheet and the verdict, the division has no team beyond its reserve team;
  - [IMG-PRE-025] for a phase of the forecast, the round is a mystery round; or
  - [IMG-PRE-026] for the notice of a mystery round, it is not one.

### The reply
- [IMG-PRE-027] The reply shall name the preview, the division, the round and the season.
- [IMG-PRE-028] It shall say so where the season's placements are yet to be confirmed.
- [IMG-PRE-029] It shall say so where the drivers were invented, whether or not the picture draws a driver.
- [IMG-PRE-030] It shall say how many of the seated drivers, reserves counted, hold no nationality, whether or not the picture draws a driver.
- [IMG-PRE-031] It shall carry the notices of what it drew, and record them in the log channel, so that every file that was missing is named with the reason.
  - [IMG-PRE-032] Every folder of artwork that could not be resolved or does not exist shall be named, whether or not the picture uses it, apart from a folder that held no such file.
- [IMG-PRE-033] A picture that cannot be drawn shall be named in the reply with the reason, no text being posted in its place.
  - [IMG-PRE-034] The others of the same preview shall still be sent. Where the fault is in the bot, none shall.

## Calendar image generation
- [IMG-CAL-001] A calendar shows the rounds of one division, one calendar to a division. It names no driver and no team, and carries no result.
- [IMG-CAL-002] It shall stand in place of the textual calendar.
- [IMG-CAL-003] A calendar template shall hold these fields, <x> being the number of a round's place, from 1:
| Field | Needed | What it carries |
|---|---|---|
| division_name | mandatory | |
| season_number, division_tier | optional | |
| round_<x>_group | optional | everything of the round |
| round_<x>_number | mandatory | the number of the round |
| round_<x>_country_name | mandatory | the country of its track |
| round_<x>_race_name | mandatory | the grand prix name of its track |
| round_<x>_date | mandatory | its date |
| round_<x>_time | optional | its time |
| round_<x>_track_name | optional | the name of its track |
| round_<x>_format | optional | its format |
| round_<x>_flag | optional | the flag of its country |
| round_<x>_image | optional | the circuit map of its track |
| round_<x>_vertical_crop_point | mandatory | no value: where the picture is cut when the round is the last |
| round_<x>_cancelled | mandatory | no value: the veil over the round, as IMG-TPL-066 has it |

- [IMG-CAL-004] The template shipped with the bot draws twelve rounds.

### What is drawn
- [IMG-CAL-005] The rounds shall be placed in the order of their numbers.
- [IMG-CAL-006] The country and the grand prix name are those the server's list of tracks gives for the round's track. A round whose track is not on that list, or whose track has no country or no grand prix name there, is a fault, naming the round and the track.
- [IMG-CAL-007] The flag and the circuit map of a round shall be found as IMG-ART-030 and IMG-ART-005 have it, any report of them naming the round by its number.
- [IMG-CAL-008] The format is "Sprint", "Endurance" or "Mystery", and is left empty for a normal round, nothing being reported.
- [IMG-CAL-009] A division with no round is a fault.
- [IMG-CAL-010] A template that places rounds side by side shall place them across and then down. Rounds the division does not hold that stand below the cut leave with it, and those standing above it are removed.
- [IMG-CAL-011] Nothing of a calendar template but its background shall cross a crop point.
- [IMG-CAL-012] A template should draw nothing between two fields that may be empty independently of each other, a mark drawn there staying when both are.

### Too many rounds
- [IMG-CAL-014] At the placements review the rounds of the template are measured as IMG-TPL-049 has it.
- [IMG-CAL-015] A calendar with more rounds than the template draws shall not be drawn.

### Its preview
- [IMG-CAL-038] "images test calendar" shall draw the rounds the division holds, exactly as they stand, and invent nothing.

## Lineup image generation
- [IMG-LIN-001] A lineup shows the teams of one division and the drivers in their seats, one lineup to a division.
  - [IMG-LIN-002] It shows who is seated for the season, not who drives in one round. The reserves an attendance module gives a seat for a round do not change it.
  - [IMG-LIN-003] A driver whose placement is not confirmed shall not be drawn, save at the placements review.
  - [IMG-LIN-004] A driver seated in several divisions shall be drawn in each.
- [IMG-LIN-005] It shall stand in place of the textual lineup, in the division's channel, in the reply to "team lineup" and at the placements review alike.
- [IMG-LIN-006] A lineup template shall hold these fields, <x> being the place of a team and <y> of a seat, each from 1:
| Field | Needed | What it carries |
|---|---|---|
| division_name | mandatory | |
| season_number, division_tier | optional | |
| footer_group | optional | the band beneath the teams, the reserves with it where the template so draws them |
| team_<x>_group | optional | everything of the team |
| team_<x>_name | mandatory | the name of the team |
| team_<x>_image | optional | its image |
| team_<x>_vertical_crop_point | optional | no value: where the picture is cut when the team is the last |
| team_<x>_driver_<y>_group | optional | everything of the seat |
| team_<x>_driver_<y>_name | mandatory | the name of the driver in the seat |
| team_<x>_driver_<y>_flag | optional | the flag of their nationality |
| team_<x>_driver_<y>_image | optional | their portrait |
| reserve_group | optional | everything of the reserve team |
| reserve_name | optional | the name of the reserve team |
| reserve_image | optional | its image |
| reserve_driver_<y>_group | optional | everything of the reserve |
| reserve_driver_<y>_name | mandatory for the first where the template draws any reserve, optional for the others | the name of the reserve |
| reserve_driver_<y>_flag | optional | the flag of their nationality |
| reserve_driver_<y>_image | optional | their portrait |

- [IMG-LIN-007] The template shipped with the bot draws eleven teams of two seats, and ten reserves.

### Teams and seats
- [IMG-LIN-008] The teams shall be placed in the order core gives the teams of a division [COR-TEA-006], the reserve team apart, the same order being used by the textual lineup, "team lineup", the preview and the placements review.
- [IMG-LIN-009] The reserve team's image is found by its shorthand as any team's is.
- [IMG-LIN-010] The drivers of a team, the reserve team included, shall be placed in the order of their seat numbers.
- [IMG-LIN-011] A seat nobody holds shall be drawn with no name, no flag and no portrait. A team with no driver is drawn so, and not left out.
- [IMG-LIN-012] A place with no team, and a seat beyond those a team has, shall be removed.
- [IMG-LIN-013] More teams than the template draws is a fault, naming the teams left out, the first eight of them where there are more.
- [IMG-LIN-014] More drivers in a team than its seats on the template is a fault, naming the drivers left out as far as the first eight. Seats nobody holds do not count, and are the ones left out first.
- [IMG-LIN-015] At the placements review the teams, the seats and the reserves of every division are measured as IMG-TPL-049 has it.

### Reserves
- [IMG-LIN-016] A template draws the reserves only where it declares a place for them. One that declares none draws none, and nothing shall be reported.
- [IMG-LIN-017] The reserve team shall be left out altogether where it has no driver.
- [IMG-LIN-018] Places beyond the division's reserves shall be drawn empty.
- [IMG-LIN-019] More reserves than the template has places for is a fault, naming those left out as far as the first eight.

### "team lineup"
- [IMG-LIN-027] Ten of the pictures of "team lineup" at most go in a message, the rest following in others.

### Its preview
- [IMG-LIN-037] "images test lineup" shall draw the teams of the division, the reserve team included where the league runs with reserves, and the drivers seated in them, as IMG-PRE-011 has it.

## Results image generation
- [IMG-RES-001] A results picture shows the classification of one session of one round of one division, with the sanctions applied and the points given.
- [IMG-RES-002] It shall stand in place of the textual table of that session. What is posted where a round's results are entered stays text.
- [IMG-RES-003] Two templates draw it: the qualifying one for a sprint and a feature qualifying, the race one for a sprint and a feature race.
- [IMG-RES-004] Both shall hold these fields, <x> being the number of a row from 1:
| Field | Needed | What it carries |
|---|---|---|
| division_name | mandatory | |
| season_number, division_tier | optional | |
| round_number | mandatory | the number of the round |
| race_name | mandatory | its grand prix name |
| session_name | mandatory | the name of the session |
| result_status | mandatory | the stage the round's results stand at |
| postrace_penalty_group | optional | the heading of the penalty column, removed while the penalty phase is open |
| appeal_penalty_group | optional | the heading of the appeal column, removed while the appeal phase is open |
| footer_group | optional | the band beneath the rows |
| row_<x>_group | mandatory | everything of the row |
| row_<x>_position | mandatory | the position |
| row_<x>_driver_name | mandatory | the name of the driver |
| row_<x>_driver_flag | optional | the flag of their nationality |
| row_<x>_team_name | mandatory | the name of the team they drove for |
| row_<x>_team_image | mandatory | its image |
| row_<x>_postrace_penalty | mandatory | what the penalty phase applied |
| row_<x>_appeal_penalty | mandatory | what the appeal phase applied |
| row_<x>_points | mandatory | the points the session gave |
| row_<x>_vertical_crop_point | optional | no value: where the picture is cut when the row is the last |

- [IMG-RES-005] The qualifying template shall hold these too:
| Field | Needed | What it carries |
|---|---|---|
| row_<x>_best_lap | mandatory | the best lap, or the outcome |
| row_<x>_gap | mandatory | the gap to the reference lap |
| row_<x>_tyre | optional | the image of the tyre compound; the fallback where none is recorded |

- [IMG-RES-006] The race template shall hold these too:
| Field | Needed | What it carries |
|---|---|---|
| row_<x>_time | mandatory | the race time, the interval, the laps behind or the outcome |
| row_<x>_fastest_lap | mandatory | the fastest lap of the entry |
| row_<x>_ingame_penalty | mandatory | the time penalty the game applied |
| fastest_lap_group | optional | the fields of the fastest lap below, removed where the session has none |
| fastest_lap_driver_name | optional | the driver holding the fastest lap |
| fastest_lap_time | optional | their lap |
| fastest_lap_legend_group | optional | a legend saying how the fastest lap is marked, removed with "fastest_lap_group" |

- [IMG-RES-007] The templates shipped with the bot draw twenty-two rows.

### The heading
- [IMG-RES-008] The session is named "Sprint Qualifying", "Sprint Race", "Feature Qualifying" or "Feature Race" in a sprint round, and "Qualifying" or "Race" in any other.
- [IMG-RES-009] The stage is "Provisional Results", "Post-Race Penalty Results" or "Final Results".

### The rows
- [IMG-RES-010] Rows are placed and numbered by position, a disqualified driver having been moved to the bottom first.
- [IMG-RES-011] The team of a row is the one the driver drove for in that session. For a reserve it is the team they stood in for, and never the reserve team.
- [IMG-RES-012] A lap and a race time shall read as minutes, seconds and milliseconds, with the hours only where there are any.
- [IMG-RES-013] The gap in qualifying is the driver's best lap less the reference lap, written with a plus sign in seconds and milliseconds, the minutes and hours only where there are any.
  - [IMG-RES-014] The reference lap is that of the first-placed driver or, where they hold none, of the first in the classification who does. The first-placed driver has no gap. Where the reference lap is another driver's, theirs reads "+0.000".
  - [IMG-RES-015] Where nobody holds a lap, no gap shall be drawn.
- [IMG-RES-016] In a race the first-placed driver shows their race time, and another who completed as many laps their interval to it, written as a gap is.
  - [IMG-RES-017] One who finished laps behind shows how many: "+1 Lap", "+2 Laps".
  - [IMG-RES-018] Where the first-placed driver has no time, every driver on the lead lap shows their own race time.
- [IMG-RES-019] A driver who did not finish, did not start or was disqualified shall show that, as "DNF", "DNS" or "DSQ", in place of the best lap or of the time, whatever else is recorded for them.
- [IMG-RES-020] The points are those the session gave, the fastest-lap bonus included.
  - [IMG-RES-021] A driver who did not start or was disqualified shows "0". One who did not finish scores nothing for their place, but keeps the bonus where they earned it.
- [IMG-RES-022] The tyre is found by its compound. Where none is recorded the fallback shall be drawn and nothing reported.

### The sanctions
- [IMG-RES-023] A sanction field shall be:
  - [IMG-RES-024] empty while its phase is open;
  - [IMG-RES-025] a dash where the phase is closed and gave the driver nothing; and
  - [IMG-RES-026] the time penalty, or "DSQ" where the phase disqualified the driver, otherwise.
- [IMG-RES-027] The penalty phase is closed once the results are no longer provisional, and the appeal phase once they are final.
- [IMG-RES-028] A time penalty shall be drawn in seconds with its sign, to the precision recorded and never rounded: "+5s", or "+5.500s".
- [IMG-RES-029] A disqualification shall stand in one of the two fields alone. Where a driver was disqualified in both phases the appeal field carries "DSQ", and the penalty field the time penalty of its phase, if any.
  - [IMG-RES-030] Where a disqualification of the penalty phase was lifted on appeal, neither field shall carry "DSQ": the penalty field carries the time penalty of its phase, the appeal field the one given in its place, and a field with none a dash.
- [IMG-RES-031] Qualifying takes no time penalty, so its sanction fields carry "DSQ", a dash or nothing.
- [IMG-RES-032] The penalty the game applied is drawn from the first posting on, as a time penalty is, and as a dash where there was none.

### The fastest lap
- [IMG-RES-033] The fastest lap of the session shall be drawn in the league's fastest-lap colour.
  - [IMG-RES-034] It is that of the driver the results module names as holding it, whether or not it earned a point. One who was disqualified or did not start is passed over for the next fastest.
  - [IMG-RES-035] Where the session has none, no row shall be coloured.
- [IMG-RES-036] A template that draws a ground behind the lap times shall mark it with the class "fastest-lap-background", so that the contrast of the colour is measured against it.

### Too many entries
- [IMG-RES-037] More entries than the template has rows is a fault, naming the drivers left out.
- [IMG-RES-038] A session with no entry cannot be drawn, and is a fault.

### What stays text
- [IMG-RES-046] The note of a session that was not held shall stay text.
- [IMG-RES-048] The guide shall tell a league that a post with no text cannot be found by searching the channel, its file's name being all there is to go on, and that a league wanting tables it can search should leave the output off. That holds of the standings and the attendance sheet too.

### Its preview
- [IMG-RES-049] "images test results" shall draw one picture for each session the round is run over, each as "Final Results".
- [IMG-RES-050] The entries are the drivers seated in the division's teams, each once, and not those of the reserve team.
  - [IMG-RES-051] Where only reserves are seated, they are the entries.
- [IMG-RES-052] The qualifying pictures shall hold, as far as the number of drivers goes:
  - [IMG-RES-053] a leader with no gap, each other driver 0.4 seconds behind the one ahead;
  - [IMG-RES-054] the second-placed driver with no tyre, the rest given the compounds in turn;
  - [IMG-RES-055] from four drivers, one who did not start; and
  - [IMG-RES-056] from five, one disqualified and placed last.
- [IMG-RES-057] The race pictures shall hold, as far as the number of drivers goes:
  - [IMG-RES-058] a leader with a race time of over an hour, each other driver on the lead lap 1.8 seconds behind the one ahead, the game's penalty counted;
  - [IMG-RES-059] from four drivers, one a lap behind; from five, one who did not finish; and from six, one disqualified and placed last;
  - [IMG-RES-060] the third-placed driver with a five-second penalty from the game, the others with none; and
  - [IMG-RES-061] the fastest lap held by the second-placed driver.
- [IMG-RES-062] Both shall hold drivers no phase sanctioned, and points as the results module's rules give them.

## Standings image generation
- [IMG-STA-001] A standings picture shows one championship of one division after one round. There are two for each round: the drivers' and the constructors'.
- [IMG-STA-002] They shall stand in place of the textual standings, as two messages, the drivers' first.
- [IMG-STA-003] Both templates shall hold these fields, <x> being the number of a row and <z> of a round, each from 1:
| Field | Needed | What it carries |
|---|---|---|
| division_name | mandatory | |
| season_number, division_tier | optional | |
| classification_label | mandatory | what the standings stand after |
| race_name | optional | the grand prix name of the round |
| result_status | mandatory | the stage the round's results stand at |
| footer_group | optional | the band beneath the rows |
| row_<x>_group | mandatory | everything of the row |
| row_<x>_position | mandatory | the position |
| row_<x>_team_name | mandatory | the name of the team |
| row_<x>_team_image | mandatory | its image |
| row_<x>_points | mandatory | the points |
| row_<x>_gap_to_leader | optional | the points behind the first |
| row_<x>_previous_position | optional | the position after the round before |
| row_<x>_position_change_group | optional | the two fields below, removed where the change cannot be told |
| row_<x>_position_change | optional | the number of places gained or lost |
| row_<x>_position_change_marker | optional | the mark of its direction |
| row_<x>_vertical_crop_point | optional | no value: where the picture is cut when the row is the last |
| round_<z>_group | optional | the heading of the round, and no cell of any row |
| round_<z>_number | mandatory where the round is declared | the number of the round |
| round_<z>_flag | optional | the flag of its country |
| round_<z>_horizontal_crop_point | optional | no value: where the picture is cut when the round is the last |
| round_<z>_cancelled | optional | no value: the veil over the heading, as IMG-TPL-066 has it |

- [IMG-STA-004] The drivers' template shall hold these too:
| Field | Needed | What it carries |
|---|---|---|
| row_<x>_driver_name | mandatory | the name of the driver |
| row_<x>_driver_flag | optional | the flag of their nationality |
| row_<x>_round_<z>_group | optional | everything of the round on that row |
| row_<x>_round_<z>_sprint_qualifying_result, row_<x>_round_<z>_sprint_race_result, row_<x>_round_<z>_feature_qualifying_result, row_<x>_round_<z>_feature_race_result | optional | the driver's result in that session |
| row_<x>_round_<z>_sprint_race_background, row_<x>_round_<z>_feature_race_background | optional | the mark of a race result, beneath it |
| row_<x>_round_<z>_sprint_race_fastest_lap, row_<x>_round_<z>_feature_race_fastest_lap | optional | the mark of the fastest lap, above that |
| row_<x>_round_<z>_sprint_qualifying_mark, row_<x>_round_<z>_feature_qualifying_mark | optional | the mark of a qualifying result, over the race cell of that session |

- [IMG-STA-005] The constructors' template shall hold these too, <w> being the number of a car from 1:
| Field | Needed | What it carries |
|---|---|---|
| row_<x>_round_<z>_driver_<w>_group | optional | everything of the car in that round |
| row_<x>_round_<z>_driver_<w>_name | optional | the name of the driver, or drivers, who drove it |
| row_<x>_round_<z>_driver_<w>_sprint_qualifying_result, row_<x>_round_<z>_driver_<w>_sprint_race_result, row_<x>_round_<z>_driver_<w>_feature_qualifying_result, row_<x>_round_<z>_driver_<w>_feature_race_result | optional | that driver's result in that session |
| row_<x>_round_<z>_driver_<w>_sprint_race_background, row_<x>_round_<z>_driver_<w>_feature_race_background | optional | the mark of a race result, beneath it |
| row_<x>_round_<z>_driver_<w>_sprint_race_fastest_lap, row_<x>_round_<z>_driver_<w>_feature_race_fastest_lap | optional | the mark of the fastest lap, above that |
| row_<x>_round_<z>_driver_<w>_sprint_qualifying_mark, row_<x>_round_<z>_driver_<w>_feature_qualifying_mark | optional | the mark of a qualifying result, over the race cell of that session |

- [IMG-STA-006] The rounds and their cells may be left out altogether, the picture then showing the standings alone.
- [IMG-STA-007] The templates shipped with the bot draw fifty rows for the drivers and eleven for the constructors, each with twelve rounds, and two cars to a team. Neither draws a grand prix name nor who drove a car.

### The heading
- [IMG-STA-008] The label reads "After Round <n>" after a round, "Opening Classification" when the season's placements are confirmed, and "Final Classification" when the season has completed.
- [IMG-STA-009] The grand prix name shall be empty on the opening and the final classification, and the stage on the opening one alone.

### The rows
- [IMG-STA-010] The drivers' standings list whom the textual ones list: every driver of the division who is no reserve, with points or without, and a reserve only while "results reserves toggle" is on and they hold points or have been entered in the results of a session, qualifying included.
- [IMG-STA-011] The constructors' standings list every team of the division but the reserve team, with points or without.
- [IMG-STA-012] The position is the one the standings recorded, so that where a reserve is not listed the numbers skip theirs.
- [IMG-STA-013] The team of a driver is the one seating them when the picture is drawn, and the reserve team for a reserve.
  - [IMG-STA-014] A driver with no seat in the division shall be drawn as "Unseated", with the fallback for a team image and nothing reported.
- [IMG-STA-015] The gap to the leader is drawn with a minus sign, and is empty for the first row and for any level on points with it.
- [IMG-STA-016] The previous position and the change are those since the last round of the division that holds standings, a round cancelled or not yet run being passed over.
  - [IMG-STA-017] The change shall be drawn without a sign, and as "0" where there is none.
  - [IMG-STA-018] In the first round, and for one the standings before did not hold, both shall be empty and nothing reported.
  - [IMG-STA-019] Its mark shall show whether the position was gained, lost or kept.

### The rounds
- [IMG-STA-020] Every round of the division shall have its column, run or not, in the order they are run.
  - [IMG-STA-021] The cells of a round shall be empty where it is not yet run, is cancelled, or comes after the round the standings stand after. A round is shown cancelled as it stands when the picture is drawn. On the constructors' picture its cars are left out, as IMG-STA-030 has it.
  - [IMG-STA-022] The flag of a round is found as on the calendar, and drawn whether or not nationalities are accepted, standing for the round.
- [IMG-STA-023] A cell shall carry the position the driver finished that session in or, where they were not classified, "DNF", "DNS" or "DSQ". It shall be empty where they took no part, or the round has no such session.
  - [IMG-STA-024] A template that raises one result beside another in one cell should leave room for an outcome beside an outcome, nothing being reported where they overrun.
- [IMG-STA-025] The cars of a team are the team's, whoever drives them. On the constructors' picture each car shall show, session by session, the result of the driver who drove it:
  - [IMG-STA-026] a driver seated in the team drives the car of their seat;
  - [IMG-STA-027] one who is not drives, for each session, the car of the driver they replace, the lowest-numbered one that no driver seated in the team drove in it;
  - [IMG-STA-028] where there are several in a session, they take the cars left in the order of their Discord IDs;
  - [IMG-STA-029] nobody drives two cars in one session, nor for two teams in one round; and
  - [IMG-STA-030] a car nobody drove in a round is left out of it, whether the round was run, was cancelled or is still to come.
  - [IMG-STA-031] The name on a car is that of the driver who drove it or, where several did over the round, of each in the order they drove.

### The marks of a result
- [IMG-STA-032] A result may be marked by up to three images, each on a field of its own and none in place of another: one beneath it for the race, one above that for the fastest lap, and one for qualifying.
- [IMG-STA-033] The mark beneath a race result, and the one for qualifying, shall be that of the first of these that holds:
  - [IMG-STA-034] the driver finished first, second or third; and
  - [IMG-STA-035] the result earned points.
  - [IMG-STA-036] Any other result has none.
  - [IMG-STA-037] Nor has one that was not classified, whatever its position.
- [IMG-STA-038] The fastest lap is marked where it earned its bonus, and so never where the points give none for it, or the driver finished beyond the place the bonus is given to. It is a matter of races alone.
- [IMG-STA-039] The mark of a qualifying result is drawn upon the race cell of its session, the qualifying result having no place of its own there.
- [IMG-STA-040] A sprint and a feature session are marked alike, and a race and a qualifying result by different images.
- [IMG-STA-041] A field for which there is no mark shall be left as the template drew it.
- [IMG-STA-042] A league that wants one mark not drawn shall supply a transparent image under its name; one that wants none shall leave the fields out of its template.
- [IMG-STA-043] The colour of a race result may change with the mark beneath it, and with that mark alone.
  - [IMG-STA-044] A qualifying result raised beside it takes its colour from the same mark.
  - [IMG-STA-045] The template names the colours in its stylesheet, under the classes "highlight_p1_text", "highlight_p2_text", "highlight_p3_text" and "highlight_points_text" and, for a raised qualifying result, the same with "_sup" before "_text". Where the latter is missing the former is used.

### Too much for the template
- [IMG-STA-046] More drivers or teams than the template has rows is a fault, naming those left out.
- [IMG-STA-047] More rounds than the template has columns is a fault, naming the rounds.
- [IMG-STA-048] More drivers in a team's cars in one session than the template has cars is a fault, naming the team's row, the round and the car.
- [IMG-STA-049] Rows, rounds and cars the template has beyond the data shall be removed with every cell of theirs, and nothing reported. So shall a car beyond the seats of its team.
- [IMG-STA-051] At the placements review the rows and the round columns of both templates are measured as IMG-TPL-049 has it.
  - [IMG-STA-052] It shall name the drivers' template and the constructors' template apart.

### One without the other
- [IMG-STA-067] A failure of one championship shall not keep the other from being a picture. The text of the one that failed shall carry its championship alone.

### The opening and the final classification
- [IMG-STA-068] The opening classification [RES-STA-038] shall be drawn so:
  - [IMG-STA-069] it lists every driver of the division but its reserves, and every team, on no points, with every round of the calendar and no cell filled;
  - [IMG-STA-070] its teams are in alphabetical order, and its drivers in that of their team and then of their own name; and
  - [IMG-STA-071] it shows no change of position.

### Its preview
- [IMG-STA-077] "images test standings" shall draw both pictures, as "Final Results", standing after the round named and with the division's whole calendar.
- [IMG-STA-078] Results shall be invented for every round up to the one named that is not cancelled, and for none after it.
  - [IMG-STA-079] Each round shall have an order of its own, the same every time the preview is run.
  - [IMG-STA-080] The fastest lap shall go round by round to different drivers, a winner and one off the podium among them, and never to one disqualified.
- [IMG-STA-081] The drivers' picture shall hold, as far as the division's drivers and rounds go:
  - [IMG-STA-082] two drivers level on points, and one with none;
  - [IMG-STA-083] a reserve with results in the latest round run alone, where they can stand in for a driver, whether or not the league shows reserves;
  - [IMG-STA-084] a driver who took no part in one round, and others who did not finish, did not start and were disqualified;
  - [IMG-STA-085] drivers who gained, lost and kept their position, and one the round before did not hold; and
  - [IMG-STA-086] in a division racing at least three, a driver shown as "Unseated": the one on the fewest points above none who is neither the leader nor level with another.
  - [IMG-STA-087] Where only reserves are seated, every one shall be listed, with points and no result.
- [IMG-STA-088] The constructors' picture shall hold, as far as the division's teams and rounds go:
  - [IMG-STA-089] two teams level on points, one with none, and one with none in one of the rounds;
  - [IMG-STA-090] teams that gained, lost and kept their position;
  - [IMG-STA-091] a team one of whose cars a reserve drove in one round; and
  - [IMG-STA-092] a team one of whose cars nobody drove in one round.

## Attendance image generation
- [IMG-ATT-001] An attendance sheet shows the attendance points of one division as they stand after one round.
- [IMG-ATT-002] It shall stand in place of the textual sheet.
- [IMG-ATT-003] The template shall hold these fields, <x> being the number of a row and <z> of a round, each from 1:
| Field | Needed | What it carries |
|---|---|---|
| division_name | mandatory | |
| season_number, division_tier | optional | |
| classification_label | mandatory | what the sheet stands after |
| race_name | optional | the grand prix name of the round |
| limit_group | optional | the two fields below, removed where the league sets no limit |
| limit_label | optional | what happens at the limit |
| limit_value | optional | the points it stands at |
| footer_group | optional | the band beneath the rows |
| row_<x>_group | mandatory | everything of the row |
| row_<x>_driver_name | mandatory | the name of the driver |
| row_<x>_driver_flag | optional | the flag of their nationality |
| row_<x>_team_name | optional | the name of their team |
| row_<x>_team_image | optional | its image |
| row_<x>_points | mandatory | their attendance points |
| row_<x>_points_background | optional | the mark of that total, beneath it |
| row_<x>_sanction | optional | the sanction standing against them |
| row_<x>_vertical_crop_point | optional | no value: where the picture is cut when the row is the last |
| row_<x>_round_<z>_points | optional | the points that round gave them |
| round_<z>_group | optional | the heading of the round, and no cell of any row |
| round_<z>_number | mandatory where the round is declared | the number of the round |
| round_<z>_flag | optional | the flag of its country |
| round_<z>_horizontal_crop_point | optional | no value: where the picture is cut when the round is the last |
| round_<z>_cancelled | optional | no value: the veil over the heading, as IMG-TPL-066 has it |

- [IMG-ATT-004] The rounds and their cells may be left out altogether, the sheet then showing the totals alone.
- [IMG-ATT-005] The template shipped with the bot draws fifty rows and twelve rounds.

### What is drawn
- [IMG-ATT-006] The label and the grand prix name read as they do on the standings, IMG-STA-008 and IMG-STA-009.
- [IMG-ATT-007] The drivers and their order are those of the textual sheet. The sheet gives no position.
- [IMG-ATT-008] A total is that of the division alone.
- [IMG-ATT-009] The team of a driver is the one seating them in the division when the sheet is drawn, and the reserve team for a reserve. A driver with no seat shall be drawn as "Unseated", with the fallback for a team image and nothing reported.
- [IMG-ATT-010] Every round of the division shall have its column, run or not, shown cancelled as it stands when the sheet is drawn.
  - [IMG-ATT-011] A cell shall be empty wherever the round gave the driver no points, whatever the reason, a pardon among them, and nothing shall be reported.
  - [IMG-ATT-012] The flag of a round is found as on the calendar, and drawn whether or not nationalities are accepted.
- [IMG-ATT-013] A driver shall be shown as "Moved to Reserve" or as "Sacked" on every sheet for as long as that sanction stands against them, and as "Sacked" alone where both do.
- [IMG-ATT-014] The limit is that of the automatic sanction the league has on: "RESERVE AT" with the points set by "attendance config autoreserve", or "SACKED AT" with those set by "attendance config autosack". Where both are recorded it is the latter.
  - [IMG-ATT-015] Where neither is on, the limit shall be left out, and nothing reported.
- [IMG-ATT-016] A total that has reached the limit shall carry the mark of the limit reached, and one at most two points short of it the mark of the limit near.
  - [IMG-ATT-017] A total of nought, and every total where there is no limit, carries none, its field being left as the template drew it.

### Too much for the template
- [IMG-ATT-018] More drivers than the template has rows is a fault, naming those left out, and more rounds than it has columns a fault naming the rounds.
- [IMG-ATT-019] Rows and rounds beyond the data shall be removed with every cell of theirs, and nothing reported.
- [IMG-ATT-020] A sheet for a division with no driver cannot be drawn, and is a fault.
- [IMG-ATT-022] At the placements review the rows and the round columns of the template are measured as IMG-TPL-049 has it.

### The opening sheet
- [IMG-ATT-032] The opening sheet lists every driver of the division but its reserves, on no points, in the order of the opening standings, IMG-STA-070.

### Where part of it cannot be read
- [IMG-ATT-044] Where the tracks cannot be read, the sheet shall be drawn without the flags of its rounds, and the log channel told.

### Its preview
- [IMG-ATT-045] "images test attendance" shall draw the sheet standing after the round named, with the division's whole calendar, whether or not the attendance module is on.
- [IMG-ATT-046] Attendance shall be invented for every round up to the one named that is not cancelled, and for none after it.
  - [IMG-ATT-047] Each round gives the points the attendance module's rules give for what was invented, at the penalties the league has set, or at the default ones where it has set none or where those it set can give no point.
  - [IMG-ATT-048] The limit shall be invented too: the most those penalties can give in a round times the rounds run, at most ten save where a single round can give more.
  - [IMG-ATT-049] It shall read "SACKED AT", whichever sanction the league has on, if any.
- [IMG-ATT-050] The drivers are those of the division, less any reserve never given a seat for a round.
- [IMG-ATT-051] It shall hold, as far as the division's drivers and rounds and the league's penalties go:
  - [IMG-ATT-052] a driver with no points at all, and one with points from several rounds;
  - [IMG-ATT-053] a driver who has reached the limit, shown as sacked and "Unseated", whichever sanction the league has on;
  - [IMG-ATT-054] at the division's last round, where nobody is sanctioned, one at the limit with their team and no sanction, and another sanctioned at the round before where there was one;
  - [IMG-ATT-055] a driver near the limit;
  - [IMG-ATT-056] two drivers level, near the limit;
  - [IMG-ATT-057] a driver whose points for one round were all pardoned;
  - [IMG-ATT-058] a reserve given a seat for the latest round run; and
  - [IMG-ATT-059] a driver with no record for one round.
- [IMG-ATT-060] The totals shall differ across the drivers, on both sides of the limit.
- [IMG-ATT-061] Whoever the attendance module's rules would sanction at those totals shall be shown sanctioned, and nobody else.

## Check-in image generation
- [IMG-CHK-001] A check-in picture shows the call to check in for one round of one division.
- [IMG-CHK-002] It shall be added to the message of the call, which keeps its mention, its roster and its buttons. It takes the place of none of them.
- [IMG-CHK-003] The template shall hold these fields, <x> being the number of a session, in the order they are run, from 1:
| Field | Needed | What it carries |
|---|---|---|
| division_name | mandatory | |
| season_number, division_tier | optional | |
| round_number | mandatory | the number of the round |
| race_name | mandatory | its grand prix name |
| round_format | mandatory | its format |
| round_date, round_time | mandatory | when it is held |
| deadline_date, deadline_time | optional | when check-in closes |
| track_name | optional | the name of its track |
| country_name | optional | the country of its track |
| track_flag | optional | the flag of that country |
| track_image | optional | the circuit map |
| session_<x>_group | mandatory where the session is declared | everything of the session |
| session_<x>_name | mandatory where the session is declared | the name of the session |

- [IMG-CHK-004] The sessions may be left out altogether.

### What is drawn
- [IMG-CHK-005] The format is "Normal", "Sprint", "Endurance" or "Mystery".
- [IMG-CHK-006] The sessions are named as on a results picture, IMG-RES-008.
- [IMG-CHK-007] The deadline is the one the attendance module holds full-time drivers to. That of the reserves is not shown.
  - [IMG-CHK-008] Where it cannot be read the picture shall be drawn without it, and the log channel shall say so.
- [IMG-CHK-009] A template that draws a card or a plate round the country, the flag or the map should put it in that field's group, IMG-TPL-033, so that it leaves with them.
- [IMG-CHK-010] More sessions than the template has places for is a fault, naming those left out. Places beyond them shall be removed.
- [IMG-CHK-011] At the placements review the sessions of the template are measured as IMG-TPL-049 has it, against the round of each division with the most.

### What stays text
- [IMG-CHK-018] The reminder to those who have not answered, the announcement of who the reserves drive for, and the notice that no reserve is available shall stay text.

### Its preview
- [IMG-CHK-022] "images test rsvp" shall draw the round as it stands, inventing nothing, with the deadline the attendance module gives it, or its default where none is set, whether or not that module is on.

## Weather image generation
- [IMG-WEA-001] A weather picture shows the forecast of one phase of one round of one division, or the notice of a mystery round.
- [IMG-WEA-002] It shall stand in place of the text of that forecast. What the log channel is told of the calculations stays text.
- [IMG-WEA-003] The message shall carry the mention of the division's role and nothing more. That of the notice of a mystery round carries none.

### The six templates
- [IMG-WEA-004] There is one template for Phase 1, two for each of Phases 2 and 3, one of them for a sprint round and the other for any other, and one for the notice of a mystery round. The format of the round alone decides which is drawn.
- [IMG-WEA-005] Those of the three phases shall hold these fields:
| Field | Needed | What it carries |
|---|---|---|
| division_name | mandatory | |
| season_number, division_tier | optional | |
| phase_description | mandatory | what the forecast is |
| round_number | mandatory | the number of the round |
| race_name | mandatory | its grand prix name |
| track_name | optional | the name of its track |
| country_name | optional | the country of its track |
| track_flag | optional | the flag of that country |
| rain_probability | mandatory in Phase 1, optional in the others | the chance of rain |

- [IMG-WEA-006] Those of Phase 2 shall hold these too, <x> being the number of a session, in the order they are run, from 1:
| Field | Needed | What it carries |
|---|---|---|
| session_<x>_group | mandatory | everything of the session |
| session_<x>_name | mandatory | the name of the session |
| session_<x>_slot_type | mandatory | the type of weather drawn |
| session_<x>_slot_type_icon | optional | its image |

- [IMG-WEA-007] Those of Phase 3 shall hold these instead, <y> being the number of a slot within its session, from 1:
| Field | Needed | What it carries |
|---|---|---|
| session_<x>_group | mandatory | everything of the session, its slots included |
| session_<x>_name | mandatory | the name of the session |
| session_<x>_slot_type | optional | the type of weather drawn in Phase 2 |
| session_<x>_slot_type_icon | optional | its image |
| session_<x>_summary | optional | the weather of the whole session in one line |
| session_<x>_slot_<y>_group | mandatory | everything of the slot |
| session_<x>_slot_<y>_label | mandatory | its weather |
| session_<x>_slot_<y>_icon | optional | the image of that weather |

- [IMG-WEA-008] That of a mystery round shall hold "division_name" and "round_number", both mandatory, and may hold "season_number" and "division_tier".
- [IMG-WEA-009] The templates of Phases 2 and 3 shall have a place for all that a round of theirs can hold:
  - [IMG-WEA-010] four sessions for a sprint round and, in Phase 3, three slots in each; and
  - [IMG-WEA-011] two sessions for any other and, in Phase 3, four slots in each, as an endurance race needs.
  - [IMG-WEA-012] One that has fewer, or none, is at fault, the round it could not draw being named.
- [IMG-WEA-013] A short qualifying holds at most two slots, a sprint race one, a long race three and a full race four.
  - [IMG-WEA-014] A full qualifying holds at most three.

### What is drawn
- [IMG-WEA-015] The description is "Initial chance of rain" in Phase 1, "Initial session forecast" in Phase 2 and "Final session forecast" in Phase 3.
- [IMG-WEA-016] The chance of rain is that of Phase 1, in every phase, with its percent sign.
- [IMG-WEA-017] The sessions are named as on a results picture, IMG-RES-008.
- [IMG-WEA-018] The type of weather of a session is "Sunny", "Mixed" or "Rain", and the weather of a slot "Clear", "Light Cloud", "Overcast", "Wet" or "Very Wet".
- [IMG-WEA-019] The summary is the weather of the slots in turn, as the text of Phase 3 writes it, and the one weather alone where all of them share it.
- [IMG-WEA-020] A template that draws a label before an optional field, or a mark between two, should put it in that field's group, IMG-TPL-033.
- [IMG-WEA-021] Places for sessions or slots beyond those of the round shall be removed, and nothing reported. More sessions or slots than there are places for is a fault, naming them.

### What stays text
- [IMG-WEA-026] The notice that an amendment withdrew the forecasts of a round shall stay text.

### Its previews
- [IMG-WEA-028] The four previews shall each draw the picture of that phase, or notice, for the round named, from the template a posting for that round would use.
- [IMG-WEA-029] The weather shall be invented, and none of the league's read:
  - [IMG-WEA-030] a chance of rain of 37%;
  - [IMG-WEA-031] in Phase 2, the three types dealt in turn to the sessions; and
  - [IMG-WEA-032] in Phase 3, as many slots as each session can hold, the five weathers dealt in turn so that each appears.

## Verdicts image generation
- [IMG-VER-001] A verdict picture shows one decision on one driver: a penalty, a correction on appeal, or an attendance sanction. One template draws all three.
- [IMG-VER-002] It shall stand in place of the text of that verdict. A pardon of attendance is no verdict and has none.
- [IMG-VER-003] The message shall carry the mention of the driver and nothing more.
- [IMG-VER-004] The template shall hold these fields:
| Field | Needed | What it carries |
|---|---|---|
| division_name | mandatory | |
| season_number, division_tier | optional | |
| round_number | mandatory | the number of the round |
| race_name | optional | its grand prix name |
| session_name | mandatory | the session, or "Round" for an attendance sanction |
| verdict_stage | mandatory | the stage the verdict was given at |
| verdict_kind | optional | the kind of verdict |
| driver_name | mandatory | the name of the driver |
| driver_flag | optional | the flag of their nationality |
| team_name | optional | the name of the team they drove for |
| team_image | optional | its image |
| penalty | mandatory | the sanction |
| description | mandatory | the description entered |
| justification | mandatory | the justification entered |

- [IMG-VER-005] The description and the justification should each have a text box, as IMG-TXT-003 has it, sized for the longest the league writes. How long each may be is the results specification's [RES-REV-049]. The sanction may have a box too.

### What is drawn
- [IMG-VER-006] The session is named as on a results picture, IMG-RES-008. That of an attendance sanction reads "Round", and nothing shall be reported.
- [IMG-VER-007] The stage is "Post-Race Penalty", "Appeal" or "Attendance Sanction".
- [IMG-VER-008] The kind is "Attendance Sanction" for a sanction, and "Stewards' Verdict" for the others.
- [IMG-VER-009] The sanction is worded as in the text, and never in the short form of a results picture.
- [IMG-VER-010] The description and the justification are drawn as they were entered. Where one was not, the words the text puts in its place are drawn.
- [IMG-VER-011] The team is the one the driver drove for in that session, as IMG-RES-011 has it. An attendance sanction names none, its team name and image being left out and nothing reported.

### Its preview
- [IMG-VER-020] "images test verdict" shall draw five verdicts of the penalty phase: five seconds added, ten seconds added, three seconds removed, a disqualification and no further action. It shall draw no verdict the bot cannot give, nor one of an appeal or an attendance sanction.
- [IMG-VER-021] All shall be on one driver of the division, in sessions of the round named.
- [IMG-VER-022] Their texts shall between them hold one of a single line, one that fills its box, one a little too long for it, one very much too long for it, and one not entered.

## Verdict banner image generation
- [IMG-BAN-001] A verdict banner heads the verdicts one approval announced, naming their round. It names no session, driver, team or sanction.
- [IMG-BAN-002] It has an output and a template of its own. Either of the banner and the verdicts may be drawn without the other, and a banner that cannot be drawn shall never keep a verdict from being posted.
- [IMG-BAN-003] The template shall hold these fields:
| Field | Needed | What it carries |
|---|---|---|
| division_name | mandatory | |
| season_number, division_tier | optional | |
| round_number | mandatory | the number of the round |
| race_name | optional | its grand prix name |
| country_name | optional | the country of its track |
| track_flag | optional | the flag of that country |

- [IMG-BAN-004] Where the server has no record of the round's track, the grand prix name, the country and the flag shall all be left out, and nothing reported.

### Beside it
- [IMG-BAN-006] A banner shall carry no text beside it. Where it is off or cannot be drawn, a line of text naming the season, the division and the round stands for it.
- [IMG-BAN-007] The guide shall tell a league what that costs, as IMG-RES-048 has it.

### Its preview
- [IMG-BAN-018] "images test verdict-banner" shall draw the banner of the round named, inventing nothing, and needs no driver in the division.

## Portraits for a review
- [IMG-PLR-010] Before it draws a lineup the review shall obtain, within the time IMG-POR-034 allows, a portrait for each driver who has none, in a league that has the bot obtain them, whichever way it has them brought up to date. One a driver already has shall be left as it is.
  - [IMG-PLR-011] Failing to obtain one shall not withhold the button.

## What is recorded
- [IMG-LOG-001] What is recorded in the log channel, and how, is set out in the core specification [COR-LOG-004]. What is the image module's own is here.
- [IMG-LOG-002] An import of colours shall be recorded whether it succeeds or fails.
- [IMG-LOG-003] "images config view" and the previews change nothing and shall not be recorded, refused or not, save for the notices of what a preview drew and for a preview that failed, which is recorded as any command's failure is.

## When the bot restarts
- [IMG-RST-001] Every setting of the module, and every portrait obtained, shall survive a restart.
- [IMG-RST-002] A daily update of portraits shall be skipped, as IMG-POR-026 has it.
- [IMG-RST-003] A font installed on the machine shall be used from the next start of the bot.

## Test mode
- [IMG-TST-001] Pictures shall be drawn in test mode exactly as outside it, by the same rules and from the same settings.
- [IMG-TST-002] A test driver shall be drawn as any other, under the name it was created with.
