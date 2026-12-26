# Image module
- [IMG-MOD-001] The image module draws what the bot posts as pictures, from templates a league may make its own, in place of text.
- [IMG-MOD-002] What a division, a round, a team, a seat and a driver *are*, the stages of a season, the channels a division posts to and how a change is carried out are specified in [the core specification](core_specification.md). What a posting says, and when it is made, belongs to the module it reports: [results and standings](results_module_specification.md), [attendance](attendance_module_specification.md) and [weather](weather_module_specification.md), and to core for the calendar and the lineup. This document says how each is drawn.
- [IMG-MOD-003] Throughout this document, "league admin" and "league manager" are to be understood as the core specification defines them. A league admin may do whatever a league manager may.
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
  - [IMG-MOD-028] Its absence shall be stated by the season's two reviews, and shall withhold the confirmation of the configuration and of the placements.
  - [IMG-MOD-029] It shall be stated as well by "images config view", by every preview and by the reply to switching the module on, and no output shall be switched on without it.

## Switching the module on and off
- [IMG-MOD-030] The module shall be off by default.
- [IMG-MOD-031] Switching on a module already on, or off a module already off, shall be refused.
- [IMG-MOD-032] The module shall not be switched on once a season's placements have been confirmed, until that season ends, nor switched off while the season is pending completion, as the core specification's "Modules" has it.

### Switching on
- [IMG-MOD-033] Switching it on shall judge every channel that an output already on posts to, as IMG-SET-016 judges them for an output being switched on. Where one is gone from the server or lacks a permission the posting needs, the module shall stay off.
  - [IMG-MOD-034] The reply shall name each such channel, with what it lacks and the outputs that post there, and shall say to give the bot those permissions, to set those channels again, or to switch those outputs back to text, and then to switch the module on again.
  - [IMG-MOD-035] An output posted as text shall have no channel judged.
  - [IMG-MOD-036] Where the bot cannot tell, nothing shall change and the reply shall say to switch the module on again.
- [IMG-MOD-037] The first time the module is switched on, the reply shall say that every output starts off. After that it shall say that the configuration is kept, each output on or off as it was left, and that "images config view" shows which are on.
- [IMG-MOD-038] It shall be switched on where Inkscape is absent, the reply saying so and that no picture will be drawn until it is installed.
- [IMG-MOD-039] Switching it on shall schedule the daily update of driver portraits again, at the time stored, where portraits and the daily update are both on.
  - [IMG-MOD-040] Where that cannot be scheduled the module shall stay on, and the league shall be told as IMG-POR-022 has it.

### Switching off
- [IMG-MOD-041] Switching it off shall keep the whole of its configuration, to be found as it stood when the module is next switched on.
- [IMG-MOD-042] It shall remove the scheduled update of driver portraits, and no portrait shall be fetched while the module is off.
  - [IMG-MOD-043] Where the scheduled update cannot be removed the league shall be told that the setting is saved and that the update does nothing while the module is off.
- [IMG-MOD-044] The reply shall say that every output goes back to text and that the configuration is kept.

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
  - [IMG-SET-011] a template it draws, looked for in the template folder, is missing or at fault;
  - [IMG-SET-012] the module it draws from is off: results for the session results, the standings, the verdicts and the verdict banner; attendance for the attendance sheet and the check-in call; weather for the forecasts;
  - [IMG-SET-013] Inkscape is absent; or
  - [IMG-SET-014] per-tier colours are on and a colour slot of one of its templates has no colour for a division of the season under way.
- [IMG-SET-015] The reply shall name each thing in the way, and say that the output is still posted as text.
- [IMG-SET-016] Switching an output on shall also judge every channel it posts to that is set, as one a picture is posted to: each shall be on the server and give the bot every permission its use needs, Attach Files among them.
  - [IMG-SET-017] Where one is gone or lacks a permission the command shall be refused, naming each such channel with the use it serves and what it lacks, or that it is no longer on the server. The output shall be left off.
  - [IMG-SET-018] The channels of a module that is off, of a cancelled division and of a finished season shall be passed over.
  - [IMG-SET-019] The channel the bot takes commands in shall be judged for the lineup and for the calendar, whose pictures are posted there too, and named once.
  - [IMG-SET-020] Switching an output off shall judge no channel.
  - [IMG-SET-021] Where the bot cannot tell, nothing shall change and the reply shall say to run the command again.
- [IMG-SET-022] Switching the calendar output either way shall post again, in the form it now takes, the calendars already posted, as IMG-CAL-021 has it.
- [IMG-SET-023] An output shall stay on where the module it draws from is later switched off. It then has nothing to post.
- [IMG-SET-024] An output the bot cannot yet draw on the occasions it is posted shall be named as such by the reply to switching it on and by "images config view", and neither shall say so of one it can.

### The template folder
- [IMG-SET-025] "images config template-directory" shall set the folder the templates are looked for in, by default "resources/defaults/templates".
- [IMG-SET-026] A template shall be looked for in that folder alone. Unlike a class of artwork, it has no packaged file behind it.
- [IMG-SET-027] The folder shall be judged before it is saved, as the placements review judges it: every template of an output that is on shall be found in it and be valid. Otherwise it shall be refused, naming each template at fault with its reason, and the folder in force kept.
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
  - [IMG-SET-039] One leading outside the root, or an empty one, shall be refused and the folder in force kept.
- [IMG-SET-040] A folder of artwork that does not exist yet shall be saved all the same, the reply saying that nothing is there yet and that files placed there later will be picked up. One naming a file shall be saved with a warning that it is not a folder.

### Times and dates
- [IMG-SET-041] "images config time-zone" shall set the zone times are shown in, by default "UTC".
  - [IMG-SET-042] It shall be named in the IANA form, "Europe/Lisbon" and the like, typed freely and completed as it is typed.
  - [IMG-SET-043] A name that is no such zone shall be refused, with an example.
- [IMG-SET-044] "images config time-format" shall choose between the 24-hour clock, the default, and the 12-hour clock.
- [IMG-SET-045] "images config date-format" shall choose how dates are written, each choice shown by example:
  - [IMG-SET-046] "Sun 14 Jun 2026", the default; "14 Jun 2026"; "14/06/2026"; "06/14/2026"; "2026-06-14"; "Sunday 14th June 2026"; "14th June 2026"; "Sunday 14 June 2026"; "14 June 2026"; "June 14, 2026"; and "Sunday, June 14th, 2026".
- [IMG-SET-047] A zone, a clock or a date format that changes shall draw again the pictures already posted that carry a date, as IMG-CAL-021 and IMG-CHK-014 have it. One already held shall post nothing.

### The colour of the fastest lap
- [IMG-SET-048] "images config fastest-lap-colour" shall set the colour that marks the fastest lap of a race on its results, by default "#A020F0".
- [IMG-SET-049] The colour shall be a "#" and exactly six hexadecimal digits, of either case. Anything else shall be refused with a clear error.
- [IMG-SET-050] The reply shall state the contrast of the colour against the background the race results template draws behind it, and shall warn where it is below 4.5:1, under which text of that size is hard to read. The colour shall be saved all the same.
  - [IMG-SET-051] The background is every shape the template marks with the class "fastest-lap-background". Where several are marked the lowest contrast shall be stated.
  - [IMG-SET-052] Where the template marks none, or marks one whose colour cannot be read as a plain colour, the contrast shall be said not to have been measured, naming the class.
  - [IMG-SET-053] So it shall where the template is missing or at fault, with the reason.
- [IMG-SET-054] Where per-tier colours are on, the contrast shall be measured against the background each division of the season under way is drawn with, and the lowest stated once, naming its division.
  - [IMG-SET-055] Where several divisions share the lowest, each shall be named, in the order of their tiers; where all do, the reply shall say it is the same for every division.
  - [IMG-SET-056] The divisions whose background cannot be measured shall be named together with the reason, and the lowest of the others stated.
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
  - [IMG-COL-003] Switching them on shall never be refused. The reply shall name each slot that lacks a colour with the division lacking it, or say that every slot is set.

### The slots of a template
- [IMG-COL-004] A template marks a slot by a class on an element: "colour-fill-<slot>" for its fill, "colour-stroke-<slot>" for its stroke and "colour-stop-<slot>" for the colour of a gradient stop, the rest of the name being the slot's.
- [IMG-COL-005] Every template may mark slots and none need.
- [IMG-COL-006] A slot marked on a group shall apply to everything the group holds.
- [IMG-COL-007] The colours of a division shall be applied to the template before anything is placed on it, so that a colour the template states for the bot to read is the one the league chose.
- [IMG-COL-008] They shall stand over the template's own colours, and below any colour the data gives a field, such as that of a fastest lap or of a result.
- [IMG-COL-009] A slot with no colour shall be left as the template has it, and the picture drawn.
- [IMG-COL-010] Where the colours of a division cannot be read or applied the picture shall be drawn in the template's own, and the notice shall say "the colours of <division> could not be applied, so the graphic is drawn in the template's own colours".

### What a missing colour withholds
- [IMG-COL-011] While per-tier colours are on, every slot marked by a configured template shall have a colour for every division of the season under way.
  - [IMG-COL-012] One that has none shall be reported by "images config view" and by the placements review, against every output the template serves, in the same words.
  - [IMG-COL-013] It shall withhold the confirmation of the configuration and of the placements.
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
  - [IMG-REP-015] the settings of driver portraits and the nationality switch, in the words "images config view" uses.
- [IMG-REP-016] While the module is off, each review shall state the nationality switch alone there.
- [IMG-REP-017] Where the section cannot be read the review shall say so in its place, and go on with the rest.

### How an output is shown
- [IMG-REP-018] Each output shall be shown as on (✅), as off (❌) or as on and at fault (⚠️).
- [IMG-REP-019] One not on and sound shall say why beneath itself, each reason with the command that puts it right.
  - [IMG-REP-020] A template at fault shall be named by itself: which phase of the forecast, whether for a sprint round or another, or the notice of a mystery round; qualifying or race results; driver or constructor standings.
  - [IMG-REP-021] One that is off shall say that it is posted as text, the command that switches it on, and all that would have to be put right first: its templates at fault, the module it draws from being off, a missing tier colour, and the absence of Inkscape.
  - [IMG-REP-022] That shall be what would be shown against it were it on, so that switching it on surprises no one.

### What withholds a confirmation
- [IMG-REP-023] Whatever can be judged without a division, a round, a lineup or a calendar shall be judged at the configuration review as at the placements review, and a fault there shall withhold the confirmation of the configuration as it does that of the placements:
  - [IMG-REP-024] the absence of Inkscape;
  - [IMG-REP-025] a template at fault that an output switched on draws;
  - [IMG-REP-026] a missing tier colour, as IMG-COL-011 has it; and
  - [IMG-REP-027] settings of driver portraits under which none would ever be fetched.
- [IMG-REP-028] A template at fault that only outputs switched off draw shall be shown as a warning and withhold nothing.
- [IMG-REP-029] A missing folder of artwork shall be shown as a warning and withhold nothing.
- [IMG-REP-030] Whatever needs the data of a division shall be judged by the placements review alone, as each picture's own section and IMG-PLR-001 have it.
- [IMG-REP-031] The review and the confirmation shall each name every fault, and the confirmation shall be refused before anything of the season is saved.

### How a fault is worded
- [IMG-REP-032] The two reviews and "images config view" shall state each fault in plain words, in terms of the drawing and the folder the league configured, and in the same words as each other. They name no field, and no program but Inkscape.
  - [IMG-REP-033] The exact fault shall be written to the bot's own log on the host.
  - [IMG-REP-034] An "images template" command answers a manager who has just named one file, and shall name the field or the path at fault.
- [IMG-REP-035] Each fault shall be followed by the command that puts it right, named in full:
  - [IMG-REP-036] for a template, the "images template" command of that template;
  - [IMG-REP-037] for a folder of artwork, the "images config" command of that folder;
  - [IMG-REP-038] for an output that is off, "images config toggle" and the choice that names it; and
  - [IMG-REP-039] for a module that is off, "module enable" and that module.
  - [IMG-REP-040] Where no command puts it right, as where Inkscape is absent, it shall say so.
- [IMG-REP-041] An output shall have one name in the choices of "images config toggle" and in every report.
- [IMG-REP-042] A report too long for one message shall be divided over several, between its sections or between the entries of one, never parting an output from the reasons beneath it.

### Where part of it cannot be read
- [IMG-REP-043] Where the templates cannot be read at all, the review shall withhold its button and the confirmation be refused, saying so.
- [IMG-REP-044] Where the colours or the portrait settings cannot be read, that check alone shall be passed over, and nothing withheld for it.

## Driver portraits
- [IMG-POR-001] "images use-pfp toggle" shall flip whether the bot obtains drivers' portraits from the pictures of their Discord accounts on the server. By default it does not.
- [IMG-POR-002] While it does not, no portrait shall be obtained by any means, and those in the folder shall be drawn as they stand.
  - [IMG-POR-003] Switching it off shall remove none already obtained.
- [IMG-POR-004] A portrait shall be drawn on the lineup alone.

### Bringing portraits up to date
- [IMG-POR-005] "images use-pfp prerender-toggle" shall flip whether the portraits a lineup needs are brought up to date just before it is drawn. By default they are.
- [IMG-POR-006] "images use-pfp daily-toggle" shall flip whether the portraits of every driver placed in the season are brought up to date once a day. By default they are not.
- [IMG-POR-007] Neither shall be used while portraits are not being obtained.
- [IMG-POR-008] At least one of the two shall be on while portraits are obtained. A command that would leave neither shall be refused, naming the one to switch on first.
- [IMG-POR-009] Switching any of the three on shall obtain nothing at once. The first portraits come with the next lineup drawn or the next daily update.

### The hour of the daily update
- [IMG-POR-010] Switching the daily update on shall open a form asking for the time of day, filled in with the one stored, which is "03:00" until a league names another.
  - [IMG-POR-011] It shall be read as UTC, and the form shall say so.
  - [IMG-POR-012] It may be typed as "03:00", "3am", "3:30 pm" or "1530" and the like. One that cannot be read shall be refused, with examples, and nothing changed.
- [IMG-POR-013] The setting shall be saved only once a confirmation given after the form is pressed. Until then nothing changes.
  - [IMG-POR-014] The confirmation is seen by the member who opened it alone, and carries "⏰ Enable daily updates", in green, and "Keep it". It closes in place, with no buttons, saying what became of it:
    - [IMG-POR-015] on "⏰ Enable daily updates", "✅ Confirmed. The outcome follows.";
    - [IMG-POR-016] on "Keep it", "↩️ Kept. Nothing was done from this confirmation."; and
    - [IMG-POR-017] left unanswered, "⏱️ This confirmation lapsed. Nothing was done from it. Run `/images use-pfp daily-toggle` again if it is still needed."
  - [IMG-POR-018] It shall lapse after two minutes.
  - [IMG-POR-019] It shall be answered by the member who opened it alone. A press by anyone else shall be refused as not theirs and leave it as it stands, and a second answer shall be refused and change nothing.
- [IMG-POR-020] Whether the module and portraits are on, and the daily update still off, shall be looked at again when the form is sent and when the confirmation is pressed. Where any has changed nothing shall be saved, and the refusal shall say why.
- [IMG-POR-021] Switching the daily update off shall ask for no time and open no form.
- [IMG-POR-022] Where the daily update is saved but cannot be scheduled, the league shall be told that it failed, that the setting is saved, and that the update will be scheduled when the bot next starts with the module on or when the module is next switched on. No success shall be recorded.
- [IMG-POR-023] Where it is switched off but the scheduled update cannot be removed, the league shall be told that the setting is saved and that the update does nothing while it is off.

### The daily update
- [IMG-POR-024] The daily update shall cover every driver placed in a division of the season who is on the server, whether or not their placement is confirmed yet.
- [IMG-POR-025] One due while the bot was stopped shall be skipped and not made late.
  - [IMG-POR-026] So shall one that starts more than five minutes after its time.

### Obtaining a portrait
- [IMG-POR-027] The portrait obtained for a driver shall be the picture they show on the server: the one set for that server where there is one, and that of their account otherwise.
  - [IMG-POR-028] For a driver with neither, none shall be obtained, the picture Discord generates for them being no portrait.
  - [IMG-POR-029] It shall be trimmed evenly about its middle to the shape of the portrait slots of the league's lineup template, and be square where that template has none or cannot be read.
- [IMG-POR-030] A portrait the league placed in the folder itself shall never be replaced or removed, and none shall be obtained for its driver.
- [IMG-POR-031] One already obtained shall be obtained again only where the driver's picture, or the shape of the slots, has changed, or its file is gone.
- [IMG-POR-032] One obtained shall be removed when an update finds that its driver has taken their picture down, when "driver reassign" replaces the account, and when the driver is deleted at the end of a season.
- [IMG-POR-033] A lineup shall wait no more than two seconds for portraits. Those that have not arrived by then are left for the next time.
- [IMG-POR-034] A portrait that cannot be obtained shall not keep the lineup from being drawn. The driver is drawn as if none had been sought, and it is tried again at the next occasion.

## Templates
- [IMG-TPL-001] A template is an SVG drawing whose fields the bot fills. One template serves every division of the league, naming none of its teams, drivers or tracks.
- [IMG-TPL-002] A picture shall be drawn at the width and height its template declares, cut only as IMG-TPL-051 and IMG-TPL-054 have it.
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
  - [IMG-TPL-039] The reserve team of a lineup is a member with no number.
- [IMG-TPL-040] The number of members a template declares is its capacity, whatever the picture.
  - [IMG-TPL-041] Members beyond the data shall be removed, and nothing reported.
  - [IMG-TPL-042] Data beyond the members is a fault: the picture shall not be drawn, neither cut short in silence nor carried on to a second picture. The report shall give the count of the data, the capacity of the template and what would have been left out.
  - [IMG-TPL-043] A collection a template may leave out altogether shall not be exceeded by a template that declares no member of it.
  - [IMG-TPL-044] A member the league has and has left empty, such as a team that has recruited nobody, shall be drawn empty and not removed.
  - [IMG-TPL-045] Where a collection stands within a member of another and that member's own setting bounds it, as the seats of a team bound its cars, the members declared are the most that can be drawn. Those beyond the member's setting shall be removed, and nothing reported.
- [IMG-TPL-046] A command that would carry a division past what a template can draw shall be refused and nothing changed, as each picture's section has it.
  - [IMG-TPL-047] That shall be only while the output is on and its template can be used, and for each line of a list pasted in as for a single command.
- [IMG-TPL-048] Where a review can measure a template only against the greatest number any division holds, too small a template shall be a warning, as each picture's section has it.
- [IMG-TPL-049] Where a picture has nothing to say without a member, as a calendar with no round, drawing it with none shall be a fault naming the division. Each section says which.
- [IMG-TPL-050] The number of a member is a value the picture draws only where its section says so, as the row of a classification is a position. Otherwise it is a place on the picture and shall not be drawn.

### Cutting a picture to what it holds
- [IMG-TPL-051] A calendar, a lineup, a results picture, a standings picture and an attendance sheet shall be cut below the last member drawn, so that a division of twenty drivers is not drawn on a picture built for fifty.
  - [IMG-TPL-052] The cut is at the height of the last member's "<collection>_<x>_vertical_crop_point" field.
  - [IMG-TPL-053] The field is mandatory on the calendar, for every round, and optional elsewhere. A template without it is drawn at full height.
- [IMG-TPL-054] A standings picture and an attendance sheet shall be cut likewise beside the last round drawn.
  - [IMG-TPL-055] The left edge of the round's "round_<x>_horizontal_crop_point" field marks the end of the round columns, and its right edge is where the picture is cut.
  - [IMG-TPL-056] The field is optional. A template without it is drawn at full width.
- [IMG-TPL-057] The band a template draws beneath its rows, in a "footer_group" field, shall be carried up to the cut and kept, on every picture that is cut but the calendar, which has no such band.
- [IMG-TPL-058] What stands wholly beyond the round columns shall be carried in with the cut and kept.
- [IMG-TPL-059] A line, a rectangle, or a path that is one straight rule, drawn across the cut shall be shortened so as to keep its distance from the edge.
  - [IMG-TPL-060] Any other path, whatever has been scaled or rotated, and whatever stands in the drawing's definitions shall be left as it stands.
- [IMG-TPL-061] Anything else drawn wholly below the cut is lost.
- [IMG-TPL-062] The crop point of the last member a template declares shall stand at the edge of the drawing. Where it does not, the picture shall be cut there all the same, and the template reported.
- [IMG-TPL-063] A picture with no member to draw, or no round, shall not be cut.

### The veil over a cancelled round
- [IMG-TPL-064] A "round_<x>_cancelled" field stands for the cancellation of its round, drawn over the round on a calendar and over its heading on a standings picture or an attendance sheet. It carries no value: it is kept where the round is cancelled and removed otherwise.
  - [IMG-TPL-065] It shall be drawn after every other field of its round, and within the round's group where the template has one.
  - [IMG-TPL-066] It shall stand above the round's crop point on a calendar, and to the left of it on the others.
  - [IMG-TPL-067] Where it has a box, every other field drawn of its round, or of its heading, shall fall within that box, the group and the crop point apart. One with no box is not measured.
  - [IMG-TPL-068] A template that places it otherwise is at fault.

## Text
- [IMG-TXT-001] **A text shall never be cut.** No picture shortens a value or ends it with dots. It is drawn in full, however small it must be set.
- [IMG-TXT-002] A text shall be drawn in the capitals and small letters it carries. "text-transform" has no effect.

### The box of a text
- [IMG-TXT-003] A text may be given a box, the room it must keep within, in either of two ways:
  - [IMG-TXT-004] by an "inline-size", its width. Its height is then its "max-lines" times its line height, centred on the place the field stands at; or
  - [IMG-TXT-005] by a "shape-inside" naming a rectangle of the template, which is never drawn itself. Where a field has both, the rectangle is used.
- [IMG-TXT-006] A field that may hold a value of any length, such as the name of a person, a circuit, a country or a grand prix, a date or a time, should be given one.
  - [IMG-TXT-007] One with none shall be drawn on a single line at the size the template sets, however far it runs, and nothing shall be reported.
- [IMG-TXT-008] "inline-size", "shape-inside" and "max-lines" are read from the field itself, and not from a group round it. Its font and its line height may be set on either.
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
  - [IMG-TXT-026] it may take several lines and no line height is set for it.

### Fonts
- [IMG-TXT-027] A template sets its fonts, by "font-family" on a text or on anything it stands in, the nearest one counting. The bot has no setting for them.
- [IMG-TXT-028] Where several are named the first the machine carries shall be used, for measuring as for drawing.
- [IMG-TXT-029] Where the machine carries none, another shall take its place and be reported, naming the field and the font.
  - [IMG-TXT-030] It shall be reported too where the first named is absent and a later one is used.
  - [IMG-TXT-031] A font embedded in a template shall not be used. The machine must carry it.
- [IMG-TXT-032] A font the machine carries but cannot read shall keep the picture from being drawn.
- [IMG-TXT-033] Two machines with different fonts may so draw one picture differently.
- [IMG-TXT-034] A font installed while the bot runs shall be used once the bot is restarted.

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

- [IMG-ART-006] The rules a team's shorthand is held to, so that it always names one file, are core's, and hold whether or not the image module is on.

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
- [IMG-PST-001] A picture shall be drawn and posted on every occasion on which the text it stands for would be posted or posted again. Each picture's section names its own.
- [IMG-PST-002] It shall carry no text beside it unless its section says so.

### A picture that is replaced
- [IMG-PST-003] Discord takes no new picture into a message already posted, so a posting that would have edited its text shall post a new message and delete the old one, the new one posted first, as the core specification's "How a change is carried out" has it.
- [IMG-PST-004] Two pictures are drawn once, when their message is posted, and stay as they are while it stands, whatever is edited beneath them: the check-in call, a change of the zone or of a format apart, and the verdict with its banner.
  - [IMG-PST-005] Neither carries a value that becomes false while its message stands. What a button of the check-in call changes is in the message beneath, and a verdict records what was decided when it was decided, a later decision being a verdict of its own.
- [IMG-PST-006] A zone, a clock or a date format that changes shall draw again every picture already standing that shows a date or a time, as IMG-SET-047 has it. One that shows none, a forecast among them, shall be left.

### When a picture cannot be drawn
- [IMG-PST-007] A picture that cannot be drawn shall be posted as the text it stands for, so that what it says reaches the league all the same. That holds of every posting nobody commanded: one made at its hour, by a timer or when the bot starts.
  - [IMG-PST-008] One picture that cannot be drawn shall not keep the others of the same occasion from being drawn and posted.
  - [IMG-PST-009] The text posted for it shall carry its part alone, and not repeat what a picture already posted shows.
  - [IMG-PST-010] Whether it is drawn or not shall never keep back, delay or change anything the module that owns the posting does.
- [IMG-PST-011] A picture shall be given up where Inkscape takes longer than two minutes over it, or where it is larger than 25 MB, the size and the limit being named.
- [IMG-PST-012] One drawn but refused by Discord shall be posted as text: a lineup, a results table and standings in the same try, the refusal recorded with Discord's reason; a calendar, an attendance sheet and a forecast on the next, the queue being stopped until then.
- [IMG-PST-013] What is wrong shall be told by whose it is to put right:
  - [IMG-PST-014] a fault the league can put right is named in its own words, with what to correct;
  - [IMG-PST-015] a fault in the bot is named by its kind in plain words, saying that it is the bot's, that its detail is in the host's log, and what posts the picture once it is cleared; and
  - [IMG-PST-016] where Inkscape is absent, that the host must install it, and what posts the picture once it has.
  - [IMG-PST-017] The raw message of a program shall never be shown.

### What a picture had to do without
- [IMG-PST-018] What a picture was drawn without, or drawn differently for, shall be a **notice**. It shall not keep the picture from being posted.
- [IMG-PST-019] Notices shall be grouped by kind, each kind headed in plain words:
| Heading | What it tells |
|---|---|
| Font substituted | the font named, that the machine lacks it, and what was used instead |
| Text set smaller | a text set below half the size the template gives |
| Artwork not supplied by the league | the class and the value with no file, and whether a fallback or the bot's own file was drawn |
| Packaged artwork stretched | the shape of the bot's file and that of the slot it was fitted into |
| Field left empty | an optional field whose value could not be worked out, or that could not be filled |
| Crop point off the canvas | a last crop point that does not stand at the edge of the drawing |
| Tier colours not applied | a division whose colours could not be applied |

- [IMG-PST-020] The notices of a picture shall be recorded in the log channel, in one message, and never in a channel drivers read.
  - [IMG-PST-021] The message shall open with the member and the change it was written for, or with the bot where no member caused it, and say what was drawn: the championship, the session or the round.
  - [IMG-PST-022] One met once shall name its field. One met several times shall be told once, with how many.
  - [IMG-PST-023] A template shall be named as the league knows it, "the calendar template", and no kind by a code.
- [IMG-PST-024] A command that drew a picture shall list its notices in its reply too, under "Image notices", by the picture they were met in, each with a link to the message in the log channel.
  - [IMG-PST-025] Where that message could not be written, the link alone shall be left out.
  - [IMG-PST-026] It shall list those of every picture it drew: at the confirmation of placements; at the completion of a season; at the cancellation of a round, a division or a season; at the amendment of a round; at the approval of a penalty or appeals review, of an amendment's appeals stage and of an amendment of points; at each sync command, "attendance post-check-in" and the change of an attendance penalty; and at the reviews, the calendar's sync and "team lineup".
  - [IMG-PST-027] The notices of a picture that then had to be posted as text, or whose command was refused for it, shall be listed all the same.

### While pictures are being drawn
- [IMG-PST-028] Where one command or button draws several pictures in turn, a message saying that pictures are being drawn shall be posted before the first and deleted after the last.
  - [IMG-PST-029] It shall be posted where the person waiting is, and never where the pictures go: in the interaction channel for a command, and in the round's submission channel for a button of the results flow.
  - [IMG-PST-030] It shall be deleted and not turned into a summary.
  - [IMG-PST-031] Where posting or deleting it is a job of the change queue, a failure shall stop the queue as any other does. Otherwise it shall hold up nothing.

### The name of the file
- [IMG-PST-032] The file of a picture shall be named for what it shows, by these parts in this order, joined by underscores, one that is not known being left out:
  - [IMG-PST-033] "season<N>", for the season;
  - [IMG-PST-034] "division<T>", for the tier of the division, or its name, told as IMG-ART-004 has it and cut to forty characters, where it has no tier;
  - [IMG-PST-035] "round<Z>", for the round, on every picture but the lineup and the calendar; and
  - [IMG-PST-036] what it shows: "calendar", "lineup", the session of a results picture, "standings_drivers", "standings_constructors", "attendance", "checkin", "weather_p1", "weather_mystery", "verdict", "verdict_banner" and the like.

## Previews
- [IMG-PRE-001] The "images test" commands shall draw a picture for a league manager to judge, posting nothing to any division's channel and changing no record of the league.
- [IMG-PRE-002] There shall be one for each kind of picture: calendar, lineup, results, standings, attendance, rsvp, weather-p1, weather-p2, weather-p3, weather-mystery, verdict and verdict-banner.
- [IMG-PRE-003] The commands for the calendar and the lineup shall take a division; the others shall take a division and a round. Each is mandatory.
- [IMG-PRE-004] Each shall draw the league's own data, as a posting for that division and round would, inventing only what a league cannot have yet. Its section says what.
  - [IMG-PRE-005] It shall find its artwork where a posting would, and fall back as one would.
  - [IMG-PRE-006] Its files shall be named as a posting's are.

### What a preview draws from
- [IMG-PRE-007] It shall draw the season that is under way, whether or not its placements have been confirmed. One completed or cancelled shall not be drawn.
  - [IMG-PRE-008] One whose placements are not confirmed shall be drawn exactly as one whose placements are.
- [IMG-PRE-009] A cancelled division shall be offered and drawn as any other.
- [IMG-PRE-010] The seats of a division that has seated any driver shall be drawn as they stand, an empty one empty.
  - [IMG-PRE-011] A driver whose placement is not confirmed yet is not drawn, as no posting draws one.
  - [IMG-PRE-012] Where the division has seated nobody, every seat shall be given an invented driver.
  - [IMG-PRE-013] An invented driver's nationality shall be one the signup wizard accepts, and none where nationalities are not accepted.
- [IMG-PRE-014] A test driver shall be drawn by the name it was created with, and is a driver as any other.
- [IMG-PRE-015] A driver holding no nationality shall be drawn without a flag.
- [IMG-PRE-016] It shall read the same data in the same way whether or not test mode is on.
- [IMG-PRE-017] In a league that runs without reserves, no preview shall draw the reserve team or invent a driver for it.

### What a preview is refused for
- [IMG-PRE-018] A preview shall be refused with a clear error, before anything is drawn, where:
  - [IMG-PRE-019] the server has no season under way, naming the command that starts one;
  - [IMG-PRE-020] the season has no division of that name, the choices offered being its divisions;
  - [IMG-PRE-021] the division has no round of that number;
  - [IMG-PRE-022] for the calendar, the division has no round;
  - [IMG-PRE-023] for the lineup, the results, the standings, the attendance sheet and the verdict, the division has no team beyond its reserve team;
  - [IMG-PRE-024] for a phase of the forecast, the round is a mystery round; or
  - [IMG-PRE-025] for the notice of a mystery round, it is not one.

### The reply
- [IMG-PRE-026] The reply shall name the preview, the division, the round and the season.
- [IMG-PRE-027] It shall say so where the season's placements are yet to be confirmed.
- [IMG-PRE-028] It shall say so where the drivers were invented.
- [IMG-PRE-029] It shall say how many seated drivers were drawn without a flag for holding no nationality.
- [IMG-PRE-030] It shall carry the notices of what it drew, and record them in the log channel, so that every file that was missing is named with the reason.
  - [IMG-PRE-031] A folder of artwork that could not be resolved shall be told apart from a folder that held no such file.
- [IMG-PRE-032] A picture that cannot be drawn shall be named in the reply with the reason, no text being posted in its place.
  - [IMG-PRE-033] The others of the same preview shall still be sent. Where the fault is in the bot, none shall.

## Calendar image generation
- [IMG-CAL-001] A calendar shows the rounds of one division, one calendar to a division. It names no driver and no team, and carries no result.
- [IMG-CAL-002] It shall stand in place of the textual calendar in the division's calendar channel and at the placements review.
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
| round_<x>_cancelled | mandatory | no value: the veil over the round, as IMG-TPL-064 has it |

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
- [IMG-CAL-013] Adding a round, alone or in a list, that would give a division more rounds than the calendar template draws shall be refused as IMG-TPL-046 has it, the reply saying to enlarge the template or to switch the calendar output off.
- [IMG-CAL-014] At the placements review a template that draws fewer rounds than the longest calendar of the season shall be a warning, naming that division.
- [IMG-CAL-015] A calendar with more rounds than the template draws shall not be drawn.

### When it is posted
- [IMG-CAL-016] The calendar of a division shall be posted, in place of the one before, when:
  - [IMG-CAL-017] the season's placements are first confirmed;
  - [IMG-CAL-018] "division calendar-sync" is run for the division;
  - [IMG-CAL-019] a round of the division is amended; and
  - [IMG-CAL-020] a round of it is cancelled, by itself or with the division or the season.
- [IMG-CAL-021] It shall also be posted again, for each division still being raced that has one posted:
  - [IMG-CAL-022] where it is a picture, when the zone, the clock or the date format changes what is held, one posted as text being left; and
  - [IMG-CAL-023] when the calendar output is switched on or off, as a picture or as text accordingly.
  - [IMG-CAL-024] The calendar of a division cancelled or finished keeps the form it was posted in until "division calendar-sync" posts it again.
  - [IMG-CAL-025] The command that changed the setting shall say that the calendars are being posted again.
  - [IMG-CAL-026] Where those to post again cannot be found, the setting shall stay changed, and the reply shall say that they were not posted again and to run "division calendar-sync" for each division still being raced.
  - [IMG-CAL-027] One that a league admin discards shall be recorded in the log channel, naming the division, saying that its old calendar still stands and that "division calendar-sync" posts it again.
- [IMG-CAL-028] "division calendar-sync" takes the name of a division and shall post its calendar again, as a picture or as text, whichever the league's settings call for, and whether or not the image module is on.
  - [IMG-CAL-029] It shall be refused where the division has no calendar channel.
- [IMG-CAL-030] A calendar channel shall hold one calendar of the division, the one replaced being deleted in test mode too.
- [IMG-CAL-031] The calendar a placements review draws is not the calendar of record. It shall be posted to no calendar channel and replace nothing.
- [IMG-CAL-032] The textual calendar shall carry a heading; the picture has none beside it.

### When it cannot be drawn
- [IMG-CAL-033] A calendar posted as text for want of its picture shall be recorded in the log channel, naming the division, the problem and what puts it right:
  - [IMG-CAL-034] to correct the calendar template, then run "division calendar-sync" while the season is still being raced;
  - [IMG-CAL-035] where the fault is the bot's or Inkscape is absent, what IMG-PST-013 says; and
  - [IMG-CAL-036] where a season's cancellation posted it, that nothing puts it right and the textual calendar stands.
- [IMG-CAL-037] A cancelled round shall be struck through in the textual calendar.

### Its preview
- [IMG-CAL-038] "images test calendar" shall draw the rounds the division holds, exactly as they stand, and invent nothing.

## Lineup image generation
- [IMG-LIN-001] A lineup shows the teams of one division and the drivers in their seats, one lineup to a division.
  - [IMG-LIN-002] It shows who is seated for the season, not who drives in one round. The reserves an attendance module gives a seat for a round do not change it.
  - [IMG-LIN-003] A driver whose placement is not confirmed shall not be drawn, save at the placements review.
  - [IMG-LIN-004] A driver seated in several divisions shall be drawn in each.
- [IMG-LIN-005] It shall stand in place of the textual lineup in the division's lineup channel, in the reply to "team lineup" and at the placements review.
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
- [IMG-LIN-008] The teams shall be placed in the order core gives the teams of a division, the reserve team apart, the same order being used by the textual lineup, "team lineup", the preview and the placements review.
- [IMG-LIN-009] The reserve team's image is found by its shorthand as any team's is.
- [IMG-LIN-010] The drivers of a team, the reserve team included, shall be placed in the order of their seat numbers.
- [IMG-LIN-011] A seat nobody holds shall be drawn with no name, no flag and no portrait. A team with no driver is drawn so, and not left out.
- [IMG-LIN-012] Divisions may field different teams and different numbers of seats, one template serving them all. A place with no team, and a seat beyond those a team has, shall be removed.
- [IMG-LIN-013] More teams than the template draws is a fault, naming the teams left out.
- [IMG-LIN-014] More drivers in a team than its seats on the template is a fault, naming the drivers left out. Seats nobody holds do not count, and are the ones left out first.
- [IMG-LIN-015] At the placements review the same shall be measured for every division, whether or not the lineup output is on, and a division that does not fit shall withhold the confirmation, naming it with the team or the seats at fault.

### Reserves
- [IMG-LIN-016] A template draws the reserves only where it declares a place for them. One that declares none draws none, and nothing shall be reported.
- [IMG-LIN-017] The reserve team shall be left out altogether where it has no driver.
- [IMG-LIN-018] Places beyond the division's reserves shall be drawn empty.
- [IMG-LIN-019] More reserves than the template has places for is a fault, naming those left out.
- [IMG-LIN-020] A command placing a driver in the reserve team, past the places the template has, shall be refused as IMG-TPL-046 has it. A placement in any other team, or under a template with no place for reserves, never is on this ground.

### When it is posted
- [IMG-LIN-021] The lineup of a division shall be posted, in place of the one before, when placements are confirmed, when a driver of it is moved, released or sacked, and when the attendance module moves a driver to the reserve team or removes them.
- [IMG-LIN-022] A lineup channel shall hold one lineup of the division.
- [IMG-LIN-023] A placements review held while the season is raced shall draw the lineup of every division, with the drivers the confirmation will place seated. One that cannot be drawn, in any division, shall withhold the confirmation. Confirming shall post only those of the divisions it changes.
- [IMG-LIN-024] The review's warning of teams with no role shall be posted whichever form the lineup takes.
- [IMG-LIN-025] The lineups that "team lineup" and the placements review draw are not the lineup of record. They shall replace nothing in a lineup channel.

### "team lineup"
- [IMG-LIN-026] "team lineup" shall draw a picture for each division asked for, shown to the member alone or to the channel as its "public" option says.
  - [IMG-LIN-027] Ten pictures at most go in a message, the rest following in others.
  - [IMG-LIN-028] What the pictures were drawn without shall be told to the member alone, whatever the option says.
- [IMG-LIN-029] Where it is refused, whatever the cause, the member alone shall be told. The public acknowledgement shall be deleted first.
  - [IMG-LIN-030] Where Discord refuses that deletion, the channel shall be shown "The lineup could not be shown" and nothing of the problem.
  - [IMG-LIN-031] Where Discord refuses a later message of several, those sent shall stay and the member alone be told.
- [IMG-LIN-032] Where the lineup of one division cannot be drawn, none shall be shown and that division shall be named.

### When it cannot be drawn
- [IMG-LIN-033] A lineup posted as text for want of its picture shall be recorded in the log channel, naming the division, the problem and what puts it right:
  - [IMG-LIN-034] to correct the lineup template, the picture then being posted with the next change to the division's drivers;
  - [IMG-LIN-035] where Discord refused the picture, that the next change to the division's drivers posts it, the template not being named; and
  - [IMG-LIN-036] where the fault is the bot's or Inkscape is absent, what IMG-PST-013 says.

### Its preview
- [IMG-LIN-037] "images test lineup" shall draw the teams of the division, the reserve team included where the league runs with reserves, and the drivers seated in them, as IMG-PRE-010 has it.

## Results image generation
- [IMG-RES-001] A results picture shows the classification of one session of one round of one division, with the sanctions applied and the points given.
- [IMG-RES-002] It shall stand in place of the textual table of that session in the division's results channel, and nowhere else. The channel a round's results are entered in stays text.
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
  - [IMG-RES-014] The reference lap is that of the first-placed driver or, where they hold none, of the first in the classification who does. The driver holding it has no gap.
  - [IMG-RES-015] Where nobody holds a lap, no gap shall be drawn.
- [IMG-RES-016] In a race the first-placed driver shows their race time, and another who completed as many laps their interval to it, written as a gap is.
  - [IMG-RES-017] One who finished laps behind shows how many: "+1 Lap", "+2 Laps".
  - [IMG-RES-018] Where the first-placed driver has no time, every driver shows their own race time.
- [IMG-RES-019] A driver who did not finish, did not start or was disqualified shall show that, as "DNF", "DNS" or "DSQ", in place of the best lap or of the time, whatever else is recorded for them.
- [IMG-RES-020] The points are those the session gave, the fastest-lap bonus included.
  - [IMG-RES-021] A driver who did not start or was disqualified shows none. One who did not finish shows none for their place, but keeps the bonus where they earned it.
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

### When it is posted
- [IMG-RES-039] A session's picture shall be posted, in place of the one before, when:
  - [IMG-RES-040] its results are first posted as provisional;
  - [IMG-RES-041] the penalty phase, or the appeal phase, of its round is closed;
  - [IMG-RES-042] the results of its round are synced by command;
  - [IMG-RES-043] an amendment of the round is approved; and
  - [IMG-RES-044] the season's points are changed so that the round is worked out again.
- [IMG-RES-045] The notice of a session that was cancelled shall stay text.
- [IMG-RES-046] The results and the standings of a round shall be posted apart, a failure of one not keeping back the other.
- [IMG-RES-047] The guide shall tell a league that a post with no text cannot be found by searching the channel, its file's name being all there is to go on, and that a league wanting tables it can search should leave the output off. That holds of the standings and the attendance sheet too.

### Its preview
- [IMG-RES-048] "images test results" shall draw one picture for each session the round is run over, each as "Final Results".
- [IMG-RES-049] The entries are the drivers seated in the division's teams, each once, and not those of the reserve team.
  - [IMG-RES-050] Where only reserves are seated, they are the entries.
- [IMG-RES-051] The qualifying pictures shall hold, as far as the number of drivers goes:
  - [IMG-RES-052] a leader with no gap, each other driver 0.4 seconds behind the one ahead;
  - [IMG-RES-053] the second-placed driver with no tyre, the rest given the compounds in turn;
  - [IMG-RES-054] from four drivers, one who did not start; and
  - [IMG-RES-055] from five, one disqualified and placed last.
- [IMG-RES-056] The race pictures shall hold, as far as the number of drivers goes:
  - [IMG-RES-057] a leader with a race time of over an hour, each other driver on the lead lap 1.8 seconds behind the one ahead, the game's penalty counted;
  - [IMG-RES-058] from four drivers, one a lap behind; from five, one who did not finish; and from six, one disqualified and placed last;
  - [IMG-RES-059] the third-placed driver with a five-second penalty from the game, the others with none; and
  - [IMG-RES-060] the fastest lap held by the second-placed driver.
- [IMG-RES-061] Both shall hold drivers no phase sanctioned, and points as the results module's rules give them.

## Standings image generation
- [IMG-STA-001] A standings picture shows one championship of one division after one round. There are two for each round: the drivers' and the constructors'.
- [IMG-STA-002] They shall stand in place of the textual standings in the division's standings channel, and nowhere else, as two messages, the drivers' first.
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
| round_<z>_cancelled | optional | no value: the veil over the heading, as IMG-TPL-064 has it |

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
| row_<x>_round_<z>_driver_<w>_name | optional | the name of the driver who drove it |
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
  - [IMG-STA-021] The cells of a round shall be empty where it is not yet run, is cancelled, or comes after the round the standings stand after. A round is shown cancelled as it stands when the picture is drawn.
  - [IMG-STA-022] The flag of a round is found as on the calendar, and drawn whether or not nationalities are accepted, standing for the round.
- [IMG-STA-023] A cell shall carry the position the driver finished that session in or, where they were not classified, "DNF", "DNS" or "DSQ". It shall be empty where they took no part, or the round has no such session.
  - [IMG-STA-024] A template that raises one result beside another in one cell should leave room for an outcome beside an outcome, nothing being reported where they overrun.
- [IMG-STA-025] On the constructors' picture the cells of a round belong to those who drove the team's cars in it:
  - [IMG-STA-026] a driver seated in the team stands on the car of their seat;
  - [IMG-STA-027] one who is not stands on the lowest-numbered car left free;
  - [IMG-STA-028] where there are several, they take the free cars in the order of their Discord IDs;
  - [IMG-STA-029] nobody stands on two cars, nor in two teams; and
  - [IMG-STA-030] a car nobody drove is removed.
  - [IMG-STA-031] The name on a car is that of the driver who drove it.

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
- [IMG-STA-048] More drivers in a team's cars in one round than the template has cars is a fault, naming them and the round.
- [IMG-STA-049] Rows, rounds and cars the template has beyond the data shall be removed with every cell of theirs, and nothing reported. So shall a car beyond the seats of its team.
- [IMG-STA-050] A command placing a driver in a division, in any team but the reserve team, past the rows of the drivers' template, shall be refused as IMG-TPL-046 has it.
- [IMG-STA-051] The placements review shall measure the rows of both templates against the season, and their round columns against its longest calendar.
  - [IMG-STA-052] It shall name the drivers' template and the constructors' template apart.

### When they are posted
- [IMG-STA-053] The standings of a division shall be posted, in place of those before, when:
  - [IMG-STA-054] the results of a round are first posted as provisional;
  - [IMG-STA-055] the penalty phase, or the appeal phase, of a round is closed;
  - [IMG-STA-056] they are synced by command;
  - [IMG-STA-057] an amendment of a round is approved, or the season's points are changed, for that round and every one after it.
- [IMG-STA-058] They shall also be posted again when a round of the division is cancelled, by itself or with the division or the season, and when a round ends cancelled because none of its sessions was held:
  - [IMG-STA-059] those of the latest round raced, with the cancelled rounds shown so, where they were posted;
  - [IMG-STA-060] the opening classification, where no round has been raced and one stands; and
  - [IMG-STA-061] nothing, where the latest round raced had none posted.
  - [IMG-STA-062] The output being on or off shall decide only whether they are a picture or text.
  - [IMG-STA-063] Where a league admin discards one it shall be named, the earlier post standing.
- [IMG-STA-064] The standings of a cancelled round shall not be posted.
- [IMG-STA-065] Each championship's message shall be kept, replaced and deleted on its own.
- [IMG-STA-066] A failure of one championship shall not keep the other from being a picture. The text of the one that failed shall carry its championship alone.

### The opening and the final classification
- [IMG-STA-067] An opening classification shall be posted when the season's placements are first confirmed:
  - [IMG-STA-068] it lists every driver of the division but its reserves, and every team, on no points, with every round of the calendar and no cell filled;
  - [IMG-STA-069] its teams are in alphabetical order, and its drivers in that of their team and then of their own name; and
  - [IMG-STA-070] it shows no change of position.
- [IMG-STA-071] A final classification shall be posted when the season completes, showing the standings after the last round of the division with results. A division that raced no round, or was cancelled, has none.
- [IMG-STA-072] Where either is posted as text, a line naming the occasion shall head it.
- [IMG-STA-073] Neither replaces the standings of a round nor is posted again, save the opening one on a cancellation, as IMG-STA-060 has it. Where the channel keeps the latest standings alone, those of the first round replace the opening ones [RES-STA-055].
- [IMG-STA-074] Neither failing to be drawn or posted shall keep the season's placements from being confirmed, the season from completing, or another division from having its own. One that a league admin discards shall be named by the confirmation or the completion.
- [IMG-STA-075] Neither is posted in a division with no standings channel, or with no driver to list.

### Its preview
- [IMG-STA-076] "images test standings" shall draw both pictures, as "Final Results", standing after the round named and with the division's whole calendar.
- [IMG-STA-077] Results shall be invented for every round up to the one named that is not cancelled, and for none after it.
  - [IMG-STA-078] Each round shall have an order of its own, the same every time the preview is run.
  - [IMG-STA-079] The fastest lap shall go round by round to different drivers, a winner and one off the podium among them, and never to one disqualified.
- [IMG-STA-080] The drivers' picture shall hold, as far as the division's drivers and rounds go:
  - [IMG-STA-081] two drivers level on points, and one with none;
  - [IMG-STA-082] a reserve with results in the latest round run alone, where they can stand in for a driver;
  - [IMG-STA-083] a driver who took no part in one round, and others who did not finish, did not start and were disqualified;
  - [IMG-STA-084] drivers who gained, lost and kept their position, and one the round before did not hold; and
  - [IMG-STA-085] in a division racing at least three, a driver shown as "Unseated": the one on the fewest points above none who is neither the leader nor level with another.
  - [IMG-STA-086] Where only reserves are seated, every one shall be listed, with points and no result.
- [IMG-STA-087] The constructors' picture shall hold, as far as the division's teams and rounds go:
  - [IMG-STA-088] two teams level on points, one with none, and one with none in one of the rounds;
  - [IMG-STA-089] teams that gained, lost and kept their position;
  - [IMG-STA-090] a team one of whose cars a reserve drove in one round; and
  - [IMG-STA-091] a team one of whose cars nobody drove in one round.

## Attendance image generation
- [IMG-ATT-001] An attendance sheet shows the attendance points of one division as they stand after one round.
- [IMG-ATT-002] It shall stand in place of the textual sheet in the division's attendance channel, and nowhere else.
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
| round_<z>_cancelled | optional | no value: the veil over the heading, as IMG-TPL-064 has it |

- [IMG-ATT-004] The rounds and their cells may be left out altogether, the sheet then showing the totals alone.
- [IMG-ATT-005] The template shipped with the bot draws fifty rows and twelve rounds.

### What is drawn
- [IMG-ATT-006] The label and the grand prix name read as they do on the standings, IMG-STA-008 and IMG-STA-009.
- [IMG-ATT-007] The drivers and their order are those of the textual sheet. The sheet gives no position.
- [IMG-ATT-008] A total is that of the division alone.
- [IMG-ATT-009] The team of a driver is the one seating them in the division when the sheet is drawn, and the reserve team for a reserve. A driver with no seat shall be drawn as "Unseated", with the fallback for a team image and nothing reported.
  - [IMG-ATT-010] Where the seats of the division cannot be read, the team name and its image shall be left out.
- [IMG-ATT-011] Every round of the division shall have its column, run or not, shown cancelled as it stands when the sheet is drawn.
  - [IMG-ATT-012] A cell shall be empty wherever the round gave the driver no points, whatever the reason, a pardon among them, and nothing shall be reported.
  - [IMG-ATT-013] The flag of a round is found as on the calendar, and drawn whether or not nationalities are accepted.
- [IMG-ATT-014] A driver shall be shown as "Moved to Reserve" or as "Sacked" on every sheet for as long as that sanction stands against them, and as "Sacked" alone where both do.
- [IMG-ATT-015] The limit is that of the automatic sanction the league has on: "RESERVE AT" with the points set by "attendance config autoreserve", or "SACKED AT" with those set by "attendance config autosack". Where both are recorded it is the latter.
  - [IMG-ATT-016] Where neither is on, the limit shall be left out, and nothing reported.
- [IMG-ATT-017] A total that has reached the limit shall carry the mark of the limit reached, and one at most two points short of it the mark of the limit near.
  - [IMG-ATT-018] A total of nought, and every total where there is no limit, carries none, its field being left as the template drew it.

### Too much for the template
- [IMG-ATT-019] More drivers than the template has rows is a fault, naming those left out, and more rounds than it has columns a fault naming the rounds.
- [IMG-ATT-020] Rows and rounds beyond the data shall be removed with every cell of theirs, and nothing reported.
- [IMG-ATT-021] A sheet for a division with no driver cannot be drawn, and is a fault.
- [IMG-ATT-022] A command placing a driver in a division, in any team but the reserve team, past the rows of the template, shall be refused as IMG-TPL-046 has it.
- [IMG-ATT-023] At the placements review a template with fewer round columns than the longest calendar of the season shall be a warning.

### When it is posted
- [IMG-ATT-024] The sheet of a division shall be posted, in place of the one before, when:
  - [IMG-ATT-025] the penalties of a round are approved;
  - [IMG-ATT-026] the attendance of a round is worked out again after an amendment of it; and
  - [IMG-ATT-027] "attendance sync" is run, the penalties of attendance are changed during a season, or the season's points are changed.
- [IMG-ATT-028] It shall also be posted again when a round of the division is cancelled, by itself or with the division or the season, and when a round ends cancelled because none of its sessions was held:
  - [IMG-ATT-029] that of the latest round whose attendance was scored, or the opening one where none was, with the cancelled rounds shown so; and
  - [IMG-ATT-030] nothing, where the division has no sheet standing.
  - [IMG-ATT-031] The output being on or off shall decide only whether it is a picture or text.
- [IMG-ATT-032] A cancelled round shall have no sheet of its own.
- [IMG-ATT-033] An opening sheet shall be posted when the season's placements are first confirmed. It lists every driver of the division but its reserves, on no points, in the order of the opening standings, IMG-STA-069.
- [IMG-ATT-034] A final sheet shall be posted when the season completes, showing the attendance after the last round of the division with results.
- [IMG-ATT-035] Where either is posted as text, a line naming the occasion shall head it.
- [IMG-ATT-036] An attendance channel shall hold one sheet of the division, the first round's replacing the opening one, save that the final sheet is posted beside the last round's and both stand.
- [IMG-ATT-037] Neither the opening nor the final sheet failing to be drawn or posted shall keep the season's placements from being confirmed, the season from completing, or another division from having its own. One that a league admin discards shall be named by the confirmation or the completion.
- [IMG-ATT-038] Whether the sheet is drawn or posted shall not affect the sanctions, nor their announcements.

### When it cannot be drawn
- [IMG-ATT-039] A sheet posted as text for want of its picture shall be recorded in the log channel, naming the season, the division and the round, or the occasion, with the problem and what puts it right:
  - [IMG-ATT-040] "attendance sync" while the season is being raced;
  - [IMG-ATT-041] the amendment of the round once the season is in Pending completion; and
  - [IMG-ATT-042] for an opening or a final sheet, and for one a season's cancellation posted, that nothing does.
- [IMG-ATT-043] Where the rounds of the division cannot be read, no sheet shall be posted as a picture or as text, the one standing being left until its job is retried.

### Its preview
- [IMG-ATT-044] "images test attendance" shall draw the sheet standing after the round named, with the division's whole calendar.
- [IMG-ATT-045] Attendance shall be invented for every round up to the one named that is not cancelled, and for none after it.
  - [IMG-ATT-046] Each round gives the points the attendance module's rules give for what was invented, at the penalties the league has set, or at the default ones where it has set none or where those it set can give no point.
  - [IMG-ATT-047] The limit shall be invented too: the most those penalties can give in a round times the rounds run, at most ten save where a single round can give more.
- [IMG-ATT-048] The drivers are those of the division, less any reserve never given a seat for a round.
- [IMG-ATT-049] It shall hold, as far as the division's drivers and rounds and the league's penalties go:
  - [IMG-ATT-050] a driver with no points at all, and one with points from several rounds;
  - [IMG-ATT-051] a driver who has reached the limit, shown as sacked and "Unseated";
  - [IMG-ATT-052] at the division's last round, where nobody is sanctioned, one at the limit with their team and no sanction, and another sacked at the round before where there was one;
  - [IMG-ATT-053] a driver near the limit;
  - [IMG-ATT-054] two drivers level, near the limit;
  - [IMG-ATT-055] a driver whose points for one round were all pardoned;
  - [IMG-ATT-056] a reserve given a seat for the latest round run; and
  - [IMG-ATT-057] a driver with no record for one round.
- [IMG-ATT-058] The totals shall differ across the drivers, on both sides of the limit.
- [IMG-ATT-059] Whoever the attendance module's rules would sanction at those totals shall be shown sanctioned, and nobody else.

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
- [IMG-CHK-011] At the placements review a template with fewer sessions than the round of the season with the most shall be a warning.

### When it is drawn
- [IMG-CHK-012] It shall be drawn once, when the call is posted: when its notice falls due, when test mode advances to it, or when the bot starts after its time has passed.
  - [IMG-CHK-013] So shall it when "attendance post-check-in" posts the call, and when an amendment of the round posts it again.
- [IMG-CHK-014] The one change to it is that of the zone, the clock or the date format. While the output is on, each call standing with a picture, in a season neither completed nor cancelled, shall have it drawn again and swapped where it stands, before its deadline or after, the rest of the message being left alone.
  - [IMG-CHK-015] One that cannot be drawn shall leave the old picture standing, and be recorded in the log channel, naming the call.
  - [IMG-CHK-016] A call without a picture has none swapped, and switching the output on or off swaps none.
- [IMG-CHK-017] The reminder to those who have not answered, the announcement of who the reserves drive for, and the notice that no reserve is available shall stay text.
- [IMG-CHK-018] A call's message is taken down as the attendance module has it, with its picture or without.

### When it cannot be drawn
- [IMG-CHK-019] The call shall be posted without its picture, with its mention, its roster and its buttons, and the log channel shall say so, naming the season, the division and the round.
- [IMG-CHK-020] A call that Discord refused shall be posted without its picture when it is tried again.

### Its preview
- [IMG-CHK-021] "images test rsvp" shall draw the round as it stands, inventing nothing, with the deadline the attendance module gives it, or its default where none is set, whether or not that module is on.

## Weather image generation
- [IMG-WEA-001] A weather picture shows the forecast of one phase of one round of one division, or the notice of a mystery round.
- [IMG-WEA-002] It shall stand in place of the text of that forecast in the division's forecast channel, and nowhere else. The channel the calculations are logged to stays text.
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
  - [IMG-WEA-012] One that has fewer is at fault, the round it could not draw being named.
- [IMG-WEA-013] A short qualifying holds at most two slots, a sprint race one, a long race three and a full race four.
  - [IMG-WEA-014] A full qualifying holds at most three.

### What is drawn
- [IMG-WEA-015] The description is "Initial chance of rain" in Phase 1, "Initial session forecast" in Phase 2 and "Final session forecast" in Phase 3.
- [IMG-WEA-016] The chance of rain is that of Phase 1, in every phase, with its percent sign.
- [IMG-WEA-017] The sessions are named as on a results picture, IMG-RES-008.
- [IMG-WEA-018] The type of weather of a session is "Sunny", "Mixed" or "Rain", and the weather of a slot "Clear", "Light Cloud", "Overcast", "Wet" or "Very Wet".
- [IMG-WEA-019] The summary is the weather of the slots in turn, as the text of Phase 3 writes it, and the one weather alone where all of them share it.
- [IMG-WEA-020] A template that draws a label before an optional field, or a mark between two, should put it in that field's group, IMG-TPL-033.
- [IMG-WEA-021] Places for sessions or slots beyond those of the round shall be removed, and nothing reported. More sessions or slots than there are places for is a fault, naming the sessions.

### When it is posted
- [IMG-WEA-022] It shall be drawn each time the forecast is posted: at its phase's time, again after an amendment of the round withdrew it, when test mode advances to it, and when the bot starts after its time has passed.
- [IMG-WEA-023] The message of the phase before, and in the end the last one, is taken down as the weather module has it, whether it was a picture or text.
- [IMG-WEA-024] A failure in one phase shall keep back neither the next nor the same phase of another division.
- [IMG-WEA-025] The notice of a mystery round is posted when its Phase 1 would be. Nothing is posted for Phases 2 and 3.
- [IMG-WEA-026] The notice that an amendment withdrew the forecasts of a round shall stay text.
- [IMG-WEA-027] The log channel shall name a forecast by its round and division, "round 3 in **Pro**", and its phase, by the phase alone where the round cannot be read, and that of a mystery round as "the mystery round notice".

### Its previews
- [IMG-WEA-028] The four previews shall each draw the picture of that phase, or notice, for the round named, from the template a posting for that round would use.
- [IMG-WEA-029] The weather shall be invented, and none of the league's read:
  - [IMG-WEA-030] a chance of rain of 37%;
  - [IMG-WEA-031] in Phase 2, the three types dealt in turn to the sessions; and
  - [IMG-WEA-032] in Phase 3, as many slots as each session can hold, the five weathers dealt in turn so that each appears.

## Verdicts image generation
- [IMG-VER-001] A verdict picture shows one decision on one driver: a penalty, a correction on appeal, or an attendance sanction. One template draws all three.
- [IMG-VER-002] It shall stand in place of the text of that verdict in the division's verdicts channel, and nowhere else. A pardon of attendance is no verdict and has none.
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

- [IMG-VER-005] The description and the justification should each have a text box, as IMG-TXT-021 has it, sized for the longest the league writes, no limit being set on their length. The sanction may have one too.

### What is drawn
- [IMG-VER-006] The session is named as on a results picture, IMG-RES-008. That of an attendance sanction reads "Round", and nothing shall be reported.
- [IMG-VER-007] The stage is "Post-Race Penalty", "Appeal" or "Attendance Sanction".
- [IMG-VER-008] The kind is "Attendance Sanction" for a sanction, and "Stewards' Verdict" for the others.
- [IMG-VER-009] The sanction is worded as in the text, and never in the short form of a results picture.
- [IMG-VER-010] The description and the justification are drawn as they were entered. Where one was not, the words the text puts in its place are drawn.
- [IMG-VER-011] The team is the one the driver drove for in that session, as IMG-RES-011 has it. An attendance sanction names none, its team name and image being left out and nothing reported.

### When it is posted
- [IMG-VER-012] Each verdict shall have a picture and a message of its own.
- [IMG-VER-013] They shall be posted when a penalty review or an appeals review that applied anything is approved, and when an attendance sanction is applied.
  - [IMG-VER-014] So shall they when an amendment announces a round's verdicts again.
  - [IMG-VER-015] A review that applied nothing announces nothing.
- [IMG-VER-016] Whether a verdict is drawn shall hold up neither the review nor the sanction. What becomes of one that cannot be posted is for the results specification [RES-VER-010, RES-VER-015], as is the replacing and taking down of those posted [RES-AMD-081, RES-VER-020].
- [IMG-VER-017] One posted as text for want of its picture shall be recorded in the log channel, naming the season, the division, the round, the session and the driver, with what puts it right:
  - [IMG-VER-018] for a penalty or a correction, to correct the verdict template and, once the round is final, amend the round to announce it again; and
  - [IMG-VER-019] for an attendance sanction, that no command posts it again and the text stands.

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

### The heading of a batch
- [IMG-BAN-005] A batch of verdicts shall always be headed. Where the banner is off or cannot be drawn, or the module is off, a line of text naming the season, the division and the round shall take its place, under the same rules.
- [IMG-BAN-006] A banner shall carry no text beside it.
- [IMG-BAN-007] The guide shall tell a league what that costs, as IMG-RES-047 has it.
- [IMG-BAN-008] One heading shall be posted for each approval, over its verdicts and the attendance sanctions it brought about. That of an appeals review is another.
- [IMG-BAN-009] None shall be posted where nothing is to follow it.
  - [IMG-BAN-010] One over attendance sanctions alone shall not be posted where the attendance module is switched off before they are.
  - [IMG-BAN-011] One stands over nothing where a league admin discards every verdict beneath it.
- [IMG-BAN-012] An amendment that announces a round's verdicts again shall post a new heading and take the old one down.
  - [IMG-BAN-013] An attendance sanction it brings about goes beneath the heading of the round it falls due at or, where the amendment posts none for that round, beneath one of its own. The round may then show two.
- [IMG-BAN-014] An attendance sanction brought about outside a review or an amendment, by "attendance sync", by a change of the attendance penalties or by one of the season's points, goes beneath the heading of its round where that is the last standing in the channel, and beneath one of its own otherwise.
  - [IMG-BAN-015] Which is the last shall be told from what the bot has posted, and not from the channel.
- [IMG-BAN-016] A heading shall not say that its verdicts are posted again, nor be edited.
- [IMG-BAN-017] One that cannot be posted, for want of a channel among other causes, stops the queue, what it heads waiting behind it. Where a league admin discards it, what it heads goes out beneath none, and the reply and the log channel shall say that it was not posted [RES-VER-011].

### Its preview
- [IMG-BAN-018] "images test verdict-banner" shall draw the banner of the round named, inventing nothing, and needs no driver in the division.

## The drawing of placements under review
- [IMG-PLR-001] The placements review shall draw the calendar and the lineup of every division, and no other picture. The others are answered for by the checks of the configuration, IMG-REP-023.
- [IMG-PLR-002] Where one of them cannot be drawn:
  - [IMG-PLR-003] the review shall show that section as text, with the fault, and carry on;
  - [IMG-PLR-004] the question and its button shall not be posted, and the placements cannot be confirmed; and
  - [IMG-PLR-005] the manager shall be told privately which picture it was, and to run the review again once it is put right, by them, by the host where the fault is in the bot, or by the host installing Inkscape.
- [IMG-PLR-006] The confirmation shall draw nothing before it is pressed, resting on nothing that was drawn from having changed since the review, the files of templates and artwork among it.
- [IMG-PLR-007] What the review draws is shown to be judged and is not posted to any division. The pictures are drawn afresh once the placements are confirmed.
- [IMG-PLR-008] Each picture shall stand in the part of the review its division has, in the order the review lists them.
- [IMG-PLR-009] Before it draws a lineup the review shall obtain a portrait for each driver who has none, in a league that has the bot obtain them, whichever way it has them brought up to date. One a driver already has shall be left as it is.
  - [IMG-PLR-010] Failing to obtain one shall not withhold the button.

## What is recorded
- [IMG-LOG-001] What is recorded in the log channel, and how, is set out in the core specification. What is the image module's own is here.
- [IMG-LOG-002] An import of colours shall be recorded whether it succeeds or fails.
- [IMG-LOG-003] "images config view" and the previews change nothing and shall not be recorded, refused or not, save for the notices of what a preview drew.

## When the bot restarts
- [IMG-RST-001] Every setting of the module, and every portrait obtained, shall survive a restart.
- [IMG-RST-002] A posting that fell due while the bot was stopped shall be drawn as it would have been. A daily update of portraits shall be skipped, as IMG-POR-025 has it.
- [IMG-RST-003] A font installed on the machine shall be used from the next start of the bot.

<!-- Below: the former text, until every section above is in place. -->

The bot shall be able to compose images out of preprepared SVG templates and post them to the Discord server managed by the bot. This aims to provide an alternate manner for the bot to output the following aspects:
- Division Calendar
- Division Lineup
- Sprint and Feature Qualifying Results
- Sprint and Feature Race Results
- Driver Standings
- Constructor Standings
- Attendance Sheet
- Weather Phases 1, 2 and 3
- Verdicts
- Verdict Banner
For this purpose, the Discord bot shall require three new dependencies: one with which to modify the SVG (lxml), one with which to convert the SVG to PNG (the Inkscape command-line interface), and one with which to measure the width of a text (fontTools).
- lxml and fontTools are Python packages and shall be declared as such. Inkscape is not: it is a binary the machine running the bot must carry, and no package declaration installs it.
- The absence of Inkscape is fatal to the whole module. It shall be reported at the configuration review and at the placements review, and no generation shall be attempted while it stands.

## Configuration
- <COMMAND CHANGE> "images" shall be added to the list of accepted values in the "module enable" and "module disable" commands. Only when the "images" module is enabled can any of this functionality pertaining to it be utilized, but for two commands, which shall be allowed while the module is disabled: switching an output to text with "images config toggle", the posting being text already, and "images config nationality-toggle", which governs the graphics of a league that switches the module on later and whatever the module's state. "images config view", refused while the module is disabled, shall still state the nationality switch after its refusal, and record nothing. Decided 2026-11-18 (#570); 2026-12-15, 2026-12-16 (#878).
    - The images module is disabled by default.
    - Disabling the module shall keep the whole of its configuration, and clear only the flag that enables it: the template directory and the sixteen template filenames, the eight asset directories, the time zone and the clock and date formats, the fastest-lap colour, the per-tier colour switch and each division's tier colours, the nationality switch, the per-aspect toggles, and the driver-portrait settings with the time of their daily update.
    - Every reply the bot makes to an "images" command, its previews and their errors included, shall be seen by the member who ran it alone.
    - While the module is disabled the daily update of driver portraits shall fetch and write nothing. Disabling the module shall remove the scheduled update, and enabling it shall schedule the update again at the stored time where portraits and the daily updates are both enabled, a restart with the module disabled scheduling nothing. Where the scheduled update cannot be removed the league shall be told that the setting is stored and that the update does nothing while the module is disabled; where it cannot be scheduled the league shall be told as for "images use-pfp daily-toggle" below, the module staying enabled, and no success shall be recorded. A scheduled update missed because the bot was stopped at its time shall be skipped, not made late.
    - Enabling the module shall judge the channels every output already switched on posts to, as the "images config toggle" command below does for an output being switched on, the configuration having been kept while the module was disabled. Where any is gone from the server or lacks a permission the posting needs, the module shall stay disabled, the reply naming each such channel with what it lacks, and the outputs that post there, and saying to give the bot those permissions, to set those channels again, or to switch those outputs back to text, and to enable the module again. An output left as text has no channel judged. Where the bot cannot tell, nothing shall change and the reply shall say to enable the module again. Decided 2026-11-18 (#570).
- <NEW COMMAND> A new "images config toggle" command will be made available to league managers, which takes in one string parameter, scoped to the following:
    - calendar - When enabled, calendar posting will be done via a bot-generated image. When disabled, calendar posting will be done via the traditional, previously implemented way (text).
    - lineup - When enabled, lineup posting will be done via a bot-generated image. When disabled, calendar posting will be done via the traditional, previously implemented way (text).
    - results - When enabled, the posting of rounds' sessions' results will be done via a bot-generated image. When disabled, this shall be done via the traditional, previously implemented way (text).
    - standings - When enabled, posting of standings will be done via a bot-generated image. When disabled, this posting will be done via the traditional, previously implemented way (text).
    - attendance - When enabled, posting of the attendance table will be done via a bot-generated image. When disabled, this posting will be done via the traditional, previously implemented way (text).
    - rsvp - When enabled, the check-in call posted for a round will carry a bot-generated image. When disabled, the check-in call will be posted via the traditional, previously implemented way (an embed alone).
    - weather - When enabled, posting of phase 1, 2 and 3 weather generation, as well as the notice posted for a mystery round, will be done via a bot-generated image. When disabled, weather posting will be done via the traditional, previously implemented way (text).
    - verdicts - When enabled, posting of verdicts will be done via a bot-generated image. When disabled, verdict posting will be done via the traditional, previously implemented way (text).
    - verdict banner - When enabled, a batch of verdicts posted to a division's verdicts channel shall be headed by a bot-generated image naming the round it pertains to. When disabled, the header shall be posted in the traditional, previously implemented way (text), naming the same round. A batch of verdicts is headed however the league is configured; the aspect chooses only whether the header is drawn or written.
    - All of the above shall be disabled by default.
    - Fallback behavior: if an error is found at any step of the image generation or posting procedure for any of the above possibilities, then the previous manner of posting this information will be utilized (text).
    - An aspect whose source module does not yet call the image module on the occasions it posts records intent alone, and shall be declared as such.
        - The confirmation of "images config toggle" shall state that the aspect is not yet in effect where the aspect is one of these, and shall state nothing of the kind where it is not. A claim made over every aspect alike ceases to be true of the first one wired, and misleads a manager into thinking a working aspect broken.
        - The addendum to "images config view" shall name such aspects individually, and shall be absent entirely once none remains.
        - Both shall read one and the same declaration of which aspects post, so that the two cannot disagree.
        - All nine aspects presently post, so neither statement is made and the addendum is absent. The rule stands for any aspect added ahead of its posting path.
- <NEW COMMAND> A new "images config template-directory" will take in a string standing for the directory in which the image template files will be searched.
    - The directory will always be assumed to be a path relative to the project root.
    - By default, the template files will be searched in a "resources/defaults/templates" folder located at the project root.
    - The directory named shall be verified before it is stored, upon the same evaluation the placements review makes: every template belonging to an aspect that is switched on shall be found in it and shall be valid. A directory failing this shall be refused, naming each template at fault with its own reason, and the configuration left as it stood. A template belonging only to aspects that are switched off shall not refuse the directory, that aspect drawing nothing until it is switched on, at which point its own templates are verified.
        - This directory alone is verified thus, and is the only directory for which a league's artwork may be absent without consequence but a template may not. No other class is refused for holding nothing, every one of them having a packaged directory behind it.
- <NEW COMMAND> A new "images template calendar" command will take in a string standing for the filename of the template calendar image.
    - By default, the filename shall be "calendar_template.svg".
- <NEW COMMAND> A new "images template lineup" command will take in a string standing for the filename of the template lineup image.
    - By default, the filename shall be "lineup_template.svg".
- <NEW COMMAND> A new "images template results-qualifying" command will take in a string standing for the filename of the template image for qualifying session results.
    - By default, the filename shall be "results_qualifying_template.svg".
- <NEW COMMAND> A new "images template results-race" command will take in a string standing for the filename of the template image for race session results.
    - By default, the filename shall be "results_race_template.svg".
- The results of a qualifying session and those of a race session share no columns beyond the driver, the team, the sanctions and the points, and are therefore drawn from two templates and not one. A sprint session and a feature session of the same kind share a template, the two being distinguished by the text placed on the session name field alone.
- <NEW COMMAND> A new "images template standings-drivers" command will take in a string standing for the filename of the template image for the driver standings.
    - By default, the filename shall be "standings_drivers_template.svg".
- <NEW COMMAND> A new "images template standings-constructors" command will take in a string standing for the filename of the template image for the constructor standings.
    - By default, the filename shall be "standings_constructors_template.svg".
- The driver standings and the constructor standings share no columns beyond the team, the position and the points, and are therefore drawn from two templates and not one.
- <NEW COMMAND> A new "images template attendance" command will take in a string standing for the filename of the template attendance image.
    - By default, the filename shall be "attendance_template.svg".
- <NEW COMMAND> A new "images template rsvp" command will take in a string standing for the filename of the template image for the check-in call posted for a round.
    - By default, the filename shall be "rsvp_template.svg".
- The attendance sheet and the check-in call share no field beyond the heading fields and those naming the round, and are therefore drawn from two templates and not one.
- <NEW COMMAND> A new "images template weather-p1" command will take in a string standing for the filename of the template weather phase 1 image.
    - By default, the filename shall be "weather_p1_template.svg".
- <NEW COMMAND> A new "images template weather-p2" command will take in a string standing for the filename of the template weather phase 2 image.
    - By default, the filename shall be "weather_p2_template.svg".
- <NEW COMMAND> A new "images template weather-p3" command will take in a string standing for the filename of the template weather phase 3 image.
    - By default, the filename shall be "weather_p3_template.svg".
- <NEW COMMAND> A new "images template weather-p2-sprint" command will take in a string standing for the filename of the template weather phase 2 image of a round of the sprint format.
    - By default, the filename shall be "weather_p2_sprint_template.svg".
- <NEW COMMAND> A new "images template weather-p3-sprint" command will take in a string standing for the filename of the template weather phase 3 image of a round of the sprint format.
    - By default, the filename shall be "weather_p3_sprint_template.svg".
- <NEW COMMAND> A new "images template weather-mystery" command will take in a string standing for the filename of the template image for the notice posted for a mystery round.
    - By default, the filename shall be "weather_mystery_template.svg".
- The three phases of a weather forecast share no field beyond the heading fields and those naming the track, and the notice of a mystery round shares none beyond the heading fields, and are therefore drawn from separate templates and not one. Phases 2 and 3 are drawn from two templates each, a round of the sprint format holding four sessions and a round of every other format two, and a canvas serving one of the two well serving the other poorly. Six weather templates are therefore configured in all.
- <NEW COMMAND> A new "images template verdicts" command will take in a string standing for the filename of the template verdicts image.
    - By default, the filename shall be "verdicts_template.svg".
- The sixteen commands naming a template file stand under "images template" and not under "images config", and drop the "-template" suffix their names would otherwise carry. Discord admits at most twenty-five subcommands to a group and no third level of nesting, and "images config" carries twenty commands beside these: one naming the template directory, eight naming an asset directory, four carrying a presentation preference, four carrying the per-tier colours, the nationality switch, the toggle and the view. The two groups shall be kept within that limit as the module grows, and a command added to either shall be counted against it.
- <MODIFY COMMAND> The "season config-review" and "season placements-review" commands shall be augumented to display the enabling status of the images module, as well as all of the configurations above and if they are valid, the nationality switch among them. The switch shall be stated whether or not the module is enabled: with the module disabled, each review shall state it alone under the image section. Decided 2026-12-16 (#878).
- Every verification this specification makes at the placements review that needs no division, round, lineup or calendar — the presence of the rasteriser, the configured directories, the portrait settings, and every check of a template file read from the template alone — shall also be made at the configuration review, and a fault among them shall withhold the confirmation of the configuration exactly as it withholds the confirmation of placements. Every verification against the data of a division remains the placements review's alone.
    - For the configurations modified via the "images config toggle" command, there shall be a distinction between "enabled" (checkmark), "disabled" (cross), and "enabled but invalid" (warning sign). In the case of the weather template, invalid must show which exact phase is invalid, whether it is the template of a round of the sprint format or that of a round of every other, and whether it is the template of the mystery notice; in the case of the results template, which of the qualifying and race templates is invalid; in the case of the standings template, which of the drivers and constructors templates is invalid.
    - Every aspect not reported as enabled and valid shall state why beneath itself, and with each reason the command that addresses it. A warning sign states what is at fault, upon the terms above. A cross states that the aspect is switched off, that the posting it governs is made as text, and the command that switches it on; and shall further state what would need repairing were it switched on: the templates behind it that are at fault, each named individually; the module whose data it draws, where that module is itself switched off; and the absence of the rasteriser. What a cross promises shall be the same evaluation a warning sign would report were the aspect enabled, so that switching an aspect on can surprise no one.
    - A template at fault shall withhold the confirmation of a season's placements only where the aspect drawing it is switched on. An aspect that is switched off posts as text and draws no template, so a template belonging only to such aspects shall be reported as a warning and shall withhold nothing. The placements review and the confirmation of placements shall apply this one rule alike, so that what the review shows as blocking is exactly what the confirmation refuses upon.

- <MODIFY COMMAND> The "images config toggle" command shall verify, before switching an aspect on, every template that aspect draws, against the configured template directory. Where any is at fault the command shall be refused, naming each fault, and the aspect shall be left switched off. Switching an aspect off shall never be refused: the posting reverts to text, which draws nothing, and a league must always be able to retreat to it. Switching the calendar on or off posts again, in the form the switch gives them, the calendars already posted of the divisions still being raced, as set out under the calendar's own section; a cancelled or finished division's calendar stands as it was posted until "division calendar-sync" posts it again. Decided 2026-12-14 (#829).
    - Before switching an aspect on, the command shall also judge every channel the aspect posts to, as a picture it would post there: each channel the aspect posts to that is set shall be on the server and shall give the bot every permission its use needs, Attach Files among them. Where any is gone or lacks one the command shall be refused, naming each such channel with the use it serves and what it lacks or that it is no longer on the server, and the aspect shall be left switched off, posting as text. Switching an aspect off judges no channel, and an aspect left as text has none judged. The channels of a module that is disabled, of a cancelled division and of a finished season shall be passed over. The bot command channel is judged once for the lineup and the calendar. Where the bot cannot tell, nothing shall change and the reply shall say to run the command again. Decided 2026-11-18 (#570).
- <NEW COMMAND> A new "images config view" command will be made available to league managers which will print out all configurations above, plus the validity status of each one, in a manner similar to the addendum to "season placements-review".
- <NEW COMMAND> A family of "images test" commands will be made available to league managers, one for each type of generation: calendar, lineup, results, standings, attendance, rsvp, weather-p1, weather-p2, weather-p3, weather-mystery, verdict, verdict-banner.
    - The "images test calendar" and "images test lineup" commands take one parameter, the name of a division. Every other command of the family takes two, the name of a division and the number of a round. Both parameters are optional, being wanted only where the server holds a season to resolve them against; the rules of the family below govern when one is required and when it is disregarded.
    - Each command shall draw the division named, and where it takes one the round named, as a posting for that division and that round would draw it. It shall fabricate only the data a league cannot have configured in advance, which the "Test data" section of each type defines.
    - Any non-fatal errors shall be posted alongside the test output.
    - The commands of this family are governed by the "The test commands" section of the conventions below.
- <NEW COMMAND> A new "images config time-zone" command will be made available to league managers which will allow league managers to select the timezone with which to display times on images.
    - The zone shall be named in the IANA form, "Europe/Lisbon" and the like, and taken as free text completed as it is typed rather than chosen from a fixed list. Discord admits at most twenty-five choices to a parameter and the IANA database holds several hundred zones, so no fixed list can offer them all.
    - By default, the zone shall be "UTC", which is the zone the bot schedules and records in.
- <NEW COMMAND> A new "images config time-format" command will be made available to league managers which will allow league managers to select whether they prefer displaying time in 12-hour or 24-hour formats.
- <NEW COMMAND> A new "images config date-format" command will be made available to league managers which will allow league managers to select the preferred date format amongst those most popular.
    - At least one of the formats offered shall carry the day of the week, which for a season run on the same day of every second week is the part of a date a driver reads for.
- <NEW COMMAND> A new "images config fastest-lap-colour" command will be made available to league managers which will take in a string standing for a colour in hexadecimal notation, with which the fastest lap of a race is to be distinguished on a results graphic.
    - The input shall be rejected with a clear error unless it is a "#" followed by exactly six hexadecimal digits, of either case.
    - Upon a valid input, the contrast of the colour against the background the configured race results template draws behind that field shall be reported, and a warning issued where it falls below 4.5:1, which is the threshold at which text of that size is legible. The input is accepted all the same; it is the league's to choose.
        - The background is every shape the race results template marks with the class "fastest-lap-background", which a template marks upon whatever it draws behind the fastest-lap cells of its rows. Where more than one is marked, the contrast shall be measured against each and the lowest reported. Where a template marks none, or marks one whose colour the module cannot read as a plain colour, the contrast shall be reported as not measured, naming the class, and the colour stored all the same. The module shall not guess at a background.
    - Where per-tier colours are on, the contrast shall be measured against the background each division of the season under way would be drawn with, and the lowest reported once, naming its division. The warning shall follow the lowest. Decided 2026-09-24 (#165).
    - Where per-tier colours are off, the contrast shall be measured once, against the background as the template was authored, and no division named. Where they are on but no season is under way, or the season under way holds no division, it shall be measured in the same way, and the manager told that no tier was measured. Decided 2026-09-24 (#165).
    - Where several divisions share the lowest, every one of them shall be named, in the order of their tiers; where every division shares it, the reply shall say that it is the same for every division rather than name them. Decided 2026-09-24 (#165).
    - The divisions whose background cannot be measured shall be named together, with the reason, and the lowest reported of the others. Decided 2026-09-24 (#165).
    - By default, the colour shall be "#A020F0", purple being the convention of the sport for a fastest lap.
- The default directory of every asset class shall be the "resources/league/<class>" folder at the project root, which is the folder a league places its own artwork in and which an update of the bot shall not overwrite. A league placing a file there shall have it drawn without configuring anything. The packaged directory of the class answers every datum for which no file is placed there, upon the two-tier resolution defined in the conventions below, so a league that has placed nothing draws every graphic all the same.
    - The template directory is not of this kind and does not move. It has no packaged directory behind it, a template being sought in the configured directory alone.
    - The default governs a configuration newly created and no other. A server already configured shall keep the directory it holds for every class, whether it named that directory itself or inherited it as the default of an earlier version. A value a league is presently drawing from shall not be altered beneath it.
- <NEW COMMAND> A new "images config track-image-directory" command will take in a string standing for the directory in which the map files to be used to represent the track will be searched. Only the calendar and check-in graphics draw from this directory.
    - The directory will always be assumed to be a path relative to the project root.
    - By default, the map files will be searched in a "resources/league/tracks" folder located at the project root.
- <NEW COMMAND> A new "images config team-image-directory" command will take in a string standing for the directory in which the image files to be used to represent a team (logo, badge, car) will be searched.
    - The directory will always be assumed to be a path relative to the project root.
    - By default, the team image files will be searched in a "resources/league/teams" folder located at the project root.
- <NEW COMMAND> A new "images config flag-directory" command will take in a string standing for the directory in which the image files to be used to represent a country will be searched. One directory serves both the nationality of a driver and the country of a round, and its files are named for countries.
    - The directory will always be assumed to be a path relative to the project root.
    - By default, the flag image files will be searched in a "resources/league/flags" folder located at the project root.
- <NEW COMMAND> A new "images config driver-image-directory" command will take in a string standing for the directory in which the image files to be used to represent a driver themselves (portrait, photograph, avatar) will be searched.
    - The directory will always be assumed to be a path relative to the project root.
    - By default, the driver image files will be searched in a "resources/league/drivers" folder located at the project root.
- <NEW COMMAND> A new "images use-pfp toggle" command will, which governs whether the bot may obtain a driver's portrait for itself from the server profile picture of that driver's Discord account.
    - It shall be disabled by default. The module obtains nothing whatever until a league has asked it to.
    - The command shall fail where the images module is not enabled.
    - While it is disabled the module shall obtain no portrait by any means, and a portrait a league placed itself shall be drawn exactly as it is drawn today.
- <NEW COMMAND> A new "images use-pfp prerender-toggle" command will, which governs whether the portraits a graphic requires are brought up to date immediately before that graphic is drawn.
    - It shall be enabled by default.
    - The command shall fail where the images module is not enabled, and where "images use-pfp toggle" is disabled.
- <NEW COMMAND> A new "images use-pfp daily-toggle" command will, which governs whether the portraits of the drivers of the season being raced are brought up to date once a day, at a time of day the league configures.
    - It shall be disabled by default, and the time of day shall be "03:00" until a league names another.
    - On being used to enable the updates, a modal shall be presented in which the league names the time of day, prefilled with the time presently configured, and the setting shall be committed only upon a confirmation given after that modal. Where the league cancels at either step the command shall fail and the configuration be left as it stood.
    - On being used to disable them, no time is required and no modal shall be presented.
    - The confirmation shall be recorded whichever way it ends: its commitment, its "Keep it", and its lapse unanswered, the lapse naming the league manager who opened it. The cancellation and the lapse shall say that nothing was done from the confirmation and what to run if it is still needed, and shall claim nothing of whether the updates are on. The confirmation is a private panel that closes in place, with no buttons, and says what became of it there rather than in a message beside it: on "⏰ Enable daily updates", which is green, it reads "✅ Confirmed. The outcome follows."; on "Keep it", "↩️ Kept. Nothing was done from this confirmation."; and where it lapses unanswered, "⏱️ This confirmation lapsed. Nothing was done from it. Run `/images use-pfp daily-toggle` again if it is still needed." Only the member who opened it may answer it: a press by anyone else shall be refused as not theirs, recorded, and leave the panel as it stands. A second answer to a confirmation already answered shall change nothing, shall be refused, and shall be recorded as a refusal. A confirmation open when the bot stops shall be recorded as lapsed at the next start. Decided 2026-10-01, 2026-12-02 (#750), 2026-12-25 (#979).
    - The module, the toggle "images use-pfp toggle" and the daily updates shall be checked again when the modal is submitted and when the confirmation is given. Where the module or the toggle was disabled, or the updates enabled, while either stood open, nothing shall be stored and the refusal shall say why. Decided 2026-10-01.
    - Where the setting is stored but the daily update cannot be scheduled, the league shall be told that it failed, that the setting is stored, and that the update will be scheduled the next time the bot starts with the module enabled, or when the module is next enabled, and no success shall be recorded. The same holds of "images use-pfp toggle" and of "module enable images" where they cannot schedule the update. Decided 2026-10-01.
    - Where the updates are disabled, by "images use-pfp toggle" or by "images use-pfp daily-toggle", and the scheduled update cannot be removed, the league shall be told that the setting is stored and that the update does nothing while it is disabled.
    - The time named shall be read as UTC, and the modal shall say so. A league naming a time without being told the zone it is read in would read it as its own, and the bot would update at an hour the league did not choose.
    - The command shall fail where the images module is not enabled, and where "images use-pfp toggle" is disabled.
- Where "images use-pfp toggle" is enabled, at least one of "images use-pfp prerender-toggle" and "images use-pfp daily-toggle" shall be enabled, and both may be. A configuration enabling neither obtains a portrait at no moment whatever, which is what disabling the feature outright already provides, and is not a configuration the module shall hold.
    - A command that would leave neither enabled shall be refused and the configuration left as it stood, naming the toggle that must be enabled first. A league exchanging one of the two for the other shall therefore enable the second before it disables the first.
    - The configuration review, the placements review and "images config view" shall state all three settings, in the same words, and the two reviews shall withhold their confirmation while the configuration enables neither. Decided 2026-12-25 (#932).
- <NEW COMMAND> A new "images config marker-directory" command will take in a string standing for the directory in which the image files of every mark the bot draws over a cell will be searched: the direction of a change of standing position, the mark a standings result cell earns, and the mark an attendance total earns.
    - The directory will always be assumed to be a path relative to the project root.
    - By default, the marker image files will be searched in a "resources/league/markers" folder located at the project root.
    - The class is a closed set. The marks of a standings result cell and of an attendance total are drawn into slots that stretch; the markers of a change of standing position are not. The class is held to no aspect at all, serving three shapes of slot from one directory.
- <NEW COMMAND> A new "images config weather-icon-directory" command will take in a string standing for the directory in which the image files to be used to represent a weather condition will be searched.
    - The directory will always be assumed to be a path relative to the project root.
    - By default, the weather icon files will be searched in a "resources/league/weather" folder located at the project root.
- <NEW COMMAND> A new "images config tyre-directory" command will take in a string standing for the directory in which the image files to be used to represent a tyre compound will be searched.
    - The directory will always be assumed to be a path relative to the project root.
    - By default, the tyre icon files will be searched in a "resources/league/tyres" folder located at the project root.
    - The class is a closed set. The compounds a session may be run on are "Soft", "Medium", "Hard", "Intermediate" and "Wet", and there is no sixth.
- <NEW COMMAND> A new "images config division-logo-directory" command will take in a string standing for the directory in which the image files to be used to represent the logo of a division will be searched.
    - The directory will always be assumed to be a path relative to the project root.
    - By default, the division logo files will be searched in a "resources/league/division-logos" folder located at the project root.
    - The class is not a closed set, a division being named by the league. The datum of the class is the name of the division, normalized as every other datum of every other class is.
    - The class is optional in a sense no other class is. No template shipped with the module declares a field of it, so the class draws nothing until a league declares the field "division_logo" in a template of its own. Every one of the sixteen image types shall admit the field, and shall admit it as optional; which of them carries a logo is the league's to decide by which of its templates declare it.
    - The class shall be held to no aspect. The consistency required of a class across the slots of one template shall not be required of it, one file being supplied per division rather than one per class. A slot of the class shall nonetheless not declare that it stretches, as no class but the marker may.

- <NEW COMMAND> A new "images config per-tier-colour-toggle" command will be made available to league managers which will take in a boolean stating whether the graphics shall be drawn in each tier's own colours.
    - By default, per-tier colours shall be off. While they are off no colour shall be injected into any template and no colour shall be demanded of any division.
    - Given the value it already holds, the command shall change nothing and shall say "Nothing changed" alone, without listing the slots still lacking a colour. Decided 2026-10-01.
- <NEW COMMAND> A new "images config nationality-toggle" command will be made available to league managers which will take in a boolean stating whether a nationality is accepted at all. Decided 2026-12-15 (#878).
    - By default, a nationality shall be accepted. It is the league that holds the switch and not the signup module: a driver holds one nationality, given by the driver in the signup wizard where the signup module is on, and by a league manager, with "driver nationality", where it is off.
    - Where it is on, a driver holding no nationality shall be drawn without a flag and reported as an emptied flag, whether or not the signup module is on. Where it is off, no flag shall be drawn for any driver, and nothing shall be reported.
    - It shall govern whatever the state of the images module, test mode included, and shall be changeable while the module is disabled.
    - It shall be fixed for a season from the confirmation of the season's configuration to the season's end, as the signup module's settings are: it shall be changed only while the server holds no active season or while the active season is in Configuration, and refused otherwise, naming the season and when the command is available again. What was stated for one season shall not be changed afterwards.
    - Every season shall keep whether a nationality was accepted, recorded when its configuration is confirmed whether or not the signup module is on, replaced if the configuration is confirmed again and deleted with the season. A completed season is never redrawn.
    - Given the value it already holds, the command shall change nothing and shall say so. Its reply shall say what the signup wizard and the graphics now do.
- <NEW COMMAND> A new "images config per-tier-set-colour" command will be made available to league managers which will take in the name of a division, the identifier of a colour slot, and a colour in hexadecimal notation.
    - The colour shall be stored against the division's name, normalized as every datum of every asset class is, so that a tier keeps its colours across a change of season.
    - A slot identifier shall consist of between one and sixty-four characters, each a lower-case letter, a digit, a hyphen or an underscore, and shall be lower-cased on being accepted. An identifier outside that set shall be refused and nothing shall be stored.
    - A malformed colour shall be refused and nothing shall be stored.
    - A division name carrying no letter and no digit, which cannot be normalized into an identity to store colours under, shall be refused before anything is stored, and shall not be described as a fault of the bot. The bulk form refuses it likewise, and an import passes its block over with the other blocks it rejects. Decided 2026-10-01.
    - A slot no template declares shall be stored all the same, and the manager shall be told that no template declares it. A colour may be set before the template that uses it is drawn.
    - Storing a colour while per-tier colours are off shall be permitted, and the manager shall be told that it is stored but not drawn.
    - There shall be no command to clear a colour. A tier meant to draw in the colour the template was authored in shall be given that colour explicitly.
- <NEW COMMAND> A new "images config per-tier-bulk-colour" command will be made available to league managers which will take in the name of a division and open a form into which several slots and their colours are pasted, one to a line.
    - A line shall carry a slot and a colour, separated by a space, an equals sign, a colon or a comma. A line beginning with "#" shall be ignored, so that the output of the palette tool may be pasted whole.
    - Every fault shall be reported at once rather than the first alone, and where any line is faulty nothing shall be stored.
    - A slot the payload does not name shall keep the colour it had. Setting several colours is correcting part of a scheme, not declaring the whole of one.
- <NEW COMMAND> A new "images config colour-xml-import" command will be made available to league managers which will take an optional XML file attachment, and shall open a form for the payload where none is attached.
    - The payload shall carry a "division" block per tier, named by an attribute, holding a "colour" element per slot named by a "slot" attribute.
    - A payload that cannot be parsed shall be refused whole and nothing shall be stored, there being nothing to salvage from it.
    - Otherwise **the division shall be the unit of atomicity**: a block naming no division, naming one twice, carrying a slot or colour that cannot be read, or carrying no colours at all, shall be rejected in its entirety while every other block is imported. A division shall never be half-applied.
    - A tier is told by the name it is stored under, not by its spelling (2026-10-01): a block naming a tier already named earlier in the payload under another spelling ("Division 1" and "Division-1") shall be passed over like one naming it twice, the reason naming the earlier block, and only the first shall be stored.
    - The reply shall name every tier imported and every block rejected, with the reason for each.
    - Both the success and the failure of an import shall be recorded in the log channel.
    - An attached file shall be refused where it is empty, where it is not UTF-8, or where it exceeds the size the module sets for it, the size being checked before the file is read.
    - The module shall be checked again when either form is submitted. Where it was switched off while the form stood open, nothing shall be stored and the refusal shall say so. Decided 2026-10-01.
- Any configuration command of this module that sets a value (the directories, the templates, the fastest-lap colour, the per-tier colour toggle and colours, the nationality toggle, the time zone, the time format and the date format) given the value its setting already holds shall change nothing and shall say so, the log channel recording that nothing changed. The bulk form and the import do likewise where every colour they name is already held, the import still naming each block it rejected. Every refusal shall be made before it. A command that flips a setting is not subject to it: a flip is resolved when it is asked, the command switching to the state opposite the one it read, and finding it already there when it runs, it changes nothing and says so. Decided 2026-10-01; 2026-10-22. A time zone, clock format or date format that changes posts the calendars again, as the calendar's section sets out; one already held posts nothing.
- The colours a league has set shall be reported by "images config view", grouped by division, together with whether per-tier colours are on and whether a nationality is accepted.

### Verification of template files configured
- Right after one of the "images template X" commands is used, the following verifications shall be made:
    - The input string shall be verified for the ".svg" substring at the end.
    - On being used, it shall be verified that at the destination of the configured directory joined with this filename indeed exists a valid (non-corrupt SVG file).
    - Additionally, upon usage of this command, it shall be verified that the SVG file has the mandatory fields as per the image type's generation specification.
    - Furthermore, this verification shall be performed on all template files when the image module is enabled and placements review is triggered. Both the review and the confirmation of placements shall read one and the same evaluation, so that the two cannot disagree upon whether a template is usable.
- The verification of the mandatory fields shall additionally be performed immediately before every generation, this time against the concrete data the image is to be filled with, as the data may have changed since the template file was configured. Should it fail at that moment, the image shall not be generated and the failure shall be reported as described for each image type.
    - The mandatory and optional fields of each image type are those declared in that image type's generation specification below. A mandatory field whose value cannot be determined at generation, or that is absent from the template file, is a fatal error; an optional field is not.

## Conventions of every graphic
These hold for every image type of the module and are stated here rather than repeated in each catalogue below.

### What a generation does to a field
- A generation performs the following operations upon a field and no others:
    - it places text upon it;
    - it places an image upon it, by the reference the field carries to an image file;
    - it sets the colour of it, which applies to the "row_<x>_fastest_lap" field of a race results graphic and to the result cells of a standings graphic that carry a highlight;
    - it breaks its text into lines, where the field is a wrapping field as defined for the verdicts graphic;
    - it reduces the size of its text until it fits the room the field declares, as defined below;
    - it removes it, or empties its text.
- A field carrying an image is removed rather than emptied, an image field having nothing to empty. Emptying one would leave it pointing at whatever file the template shipped, drawn as a stale picture or as a broken-image mark.
- A colour shall be written into the inline style of the element, merged with the declarations already standing there. A presentation attribute loses to the stylesheet a template declares, and a style assigned wholesale takes with it the declarations the template placed upon the field.
- Setting the colour of a field is not filling it. A field that carries a value and is recoloured shall be filled as any other.
- A field may be declared to carry no value, being drawn by its geometry or its colour alone. Such a field shall be neither filled nor asked for a value, and its absence from the values a generation determines is not an error. A vertical crop point is of this kind.
- Where the colour a field is given is decided by the data, the colours themselves shall be read from the stylesheet the template declares, by the class names named for the graphic that uses them. A colour the template names no rule for shall not be applied, and the field shall be left as the template drew it. A league states the appearance of its graphics in the template, and states in configuration only which colour each of its tiers gives to a slot the template declares (see "The colours of a tier").
- An image field a generation determines no datum for may be left as the template drew it rather than removed, where the template declares it carrying no reference to a file. Such a field draws nothing. This is the only case in which an image field is neither filled nor removed.

### The colours of a tier
- A league may state the colours of a division separately from those of its fellows, so that one template serves every tier. This is optional, and is drawn only where a league declares a colour slot in a template of its own — no template shipped with the module declares one.
- A colour slot is declared by a class upon an element, named for the property the colour is to paint and for the slot: "colour-fill-<slot>" paints its fill, "colour-stroke-<slot>" its stroke, and "colour-stop-<slot>" the colour of a gradient stop. The remainder of the class name is the identifier of the slot.
- Every one of the sixteen image types shall admit colour slots, and shall admit them as optional. A template declaring none is unaffected, and which of them carry a tier's colours is the league's to decide by which of its templates declare them.
- A slot declared upon a group applies to every element the group contains.
- At generation, the colours the division has been given shall be applied to the template before the values are placed upon it, so that a colour the template declares for the module to read is the colour the league configured.
    - The colours of the fill and stroke slots shall be applied as a stylesheet placed after those the template declares, so that the template's own rule stands as the colour of the slot until the league configures one. The colour of a gradient stop shall be applied to the inline style of that stop.
    - **This is not a recolour.** A recolour addresses a field, is decided by the data, and is written into the inline style of the element; a tier's colours address a class, are decided by the league, and shall lose to any recolour of the same element. A tier's identity shall not overwrite what a colour says about the data.
- A slot a league has configured no colour for shall be left as the template drew it, and the graphic shall be drawn.
- Colours that cannot be applied to a graphic, the colours of its division being unreadable or unpaintable upon the template, shall be reported as a render notice reading "the colours of <division> could not be applied, so the graphic is drawn in the template's own colours", and the graphic shall be drawn. It shall not go out in the template's own colours unreported.
- Where per-tier colours are on, every slot a configured template declares shall have a colour for every division of the season under way. A slot lacking one for any division shall be reported:
    - by "images config view", and by the placements review, and as a reason against every output aspect the template backs, in the same words in all three;
    - and shall refuse the confirmation of a season's placements, as a template that cannot draw a lineup does.
- A template declaring no slot demands no colour, whatever another template declares.
- A league with no divisions demands no colour.

### Addressing of fields
- A field is addressed by the identifier of a node of the SVG file. The identifier is normative.
- Where a template declares no node of that identifier but declares a layer whose label is the name of the field, the labelled layer shall be taken for that field. A league manager editing a template in an SVG editor reaches for the label, and the identifier the editor generated is not the one they set.
- Where a node of that identifier and a layer of that label both exist and are not the same node, the node of that identifier is the field.
- A layer is a group, and an operation that requires an element of a particular kind shall descend to it: the placing of text to the single text element the layer holds, the placing of an image to the single image element it holds. Where the layer holds no such element, or more than one, the field is not resolved and the error is that of a mandatory or optional field as its catalogue declares it. The removal of a field, and of the group wrapping it, acts upon the layer itself.
- A field that is already an element of the kind the operation requires needs no descent. A text is placed upon a "text" element and upon a "tspan" alike, a manager labelling the styled run within a line as readily as the line itself.

### Removable groups
- Any field named in a catalogue below, mandatory or optional, may be wrapped in a group bearing the name of that field followed by "_group".
- Where a template declares such a group, the group shall be removed in its entirety wherever the rules below would have the field emptied or removed, and the field itself shall be left untouched. Where it declares none, the field is emptied or removed as those rules state.
- The groups named explicitly in the catalogues below are those a template is expected to declare. They are not the only ones it may declare.
- A group is ordinarily optional, being chrome around a field. A catalogue below may instead declare a group mandatory, where the block it wraps is one the template shall provide and the data may nonetheless have nothing to put in it, as the reserve block of a lineup is. A mandatory group absent from the template is a fatal error; its removal when the data are empty is the ordinary behaviour of a group and is no error at all.
- A group exists so that the static chrome standing around a field - a label, a separator, a card, a plate - leaves the graphic together with the value it introduces. A template drawing such chrome around a field that may be emptied shall declare the group.
- A group may wrap one field, one member of a collection, a block of fields standing or falling together, or the chrome of a column. A group wrapping the chrome of a column shall hold no cell of any member: a cell belongs to the member it stands on and leaves the graphic with that member's group. Where the columns of a graphic are themselves a collection, as the rounds of a standings grid are, the group of a column bears the ordinal of that column and is removed when the column is not drawn at all; the cells of that column are removed by the rule of their own catalogue and not by containment, a cell of a grid belonging to its row and to its column both and a node of an SVG file having one parent.
- The canvas is not resized by the removal of a group. A block that may be removed belongs where its removal is survivable.

### The capacity of a collection
- A collection is a set of fields a template repeats: the rounds of a calendar, the rows of a classification, the sessions of a forecast, the cars of a team, the teams of a lineup.
- A member of a collection is distinguished by an ordinal, and by nothing else. No collection is distinguished by a datum of the league: a template shall be authorable in ignorance of the teams, the drivers and the tracks of any one league, and one file shall serve every league alike. A collection may also hold a single member bearing no distinguisher at all, as the reserve team of a lineup does; the name of such a member is reserved, and no field of a sibling collection may bear it.
- The members of a collection are numbered continuously from 1. A gap in the numbering is a fatal error.
- The capacity of a collection is fixed by the template: the number of members the template declares is the capacity, and the data are measured against it. The rounds of a calendar, the rows of a classification, the teams of a lineup, the seats of a team and the seats of a reserve team are all of this kind. A collection standing inside a member of another may instead be bounded by a configured value of that containing member, as stated below.
- Members declared in excess of the data shall be removed, by the removable group of the member where the template declares one and field by field where it does not, and no error shall be reported. The calendar graphic removes them by its vertical crop instead, as defined in that section.
- Data in excess of the members declared is a fatal error, naming the count of the data, the capacity of the template, the file at fault and the members that would have been dropped.
- A collection a graphic declares optional as a whole is not overflowed by a template declaring no member of it. Such a template has left that part of the graphic undrawn, which is what the option is, and the data it does not draw are not measured against it. A template declaring some members and too few overflows as any other does.
- A member the data hold but leave empty, such as a team that has recruited nobody, is not an unused member and is drawn empty rather than removed.
- Where a collection stands inside a member of another and the configured value fixing its capacity is a value of that containing member, as the cars of a round stand inside the row of a team and are bounded by the seats configured for that team, the members the template declares are a ceiling and not a count. One template draws every containing member, and no count it declares can be right for all of them. Members declared in excess of the value configured for the containing member shall be removed, member by member, and no error shall be reported; data in excess of the members declared remain a fatal error, measured against the data actually drawn. Each graphic states which of its nested collections is of this kind.
- This holds for every collection of every graphic alike, whether the collection is the subject of the graphic or stands beside it.
- A command that would carry a division past the capacity of a configured template shall be rejected, and the change it carried not applied.
- Overflow shall not be truncated in silence, and shall not be spilled into a second graphic.
- A graphic may name a collection below whose emptiness it has no subject, and drawing that graphic against no data at all is then a fatal error naming the division that holds nothing. The calendar of a division holding no round and the attendance sheet of a division holding no driver are of this kind. Each graphic states whether it has such a floor, and a graphic that states none removes every member in silence as it removes any other unused member.
    - The floor is verified against the data being drawn, at generation and at any command that would empty the collection. It is not approximated at the moments before that, which hold no data to measure it against.
- Where the ordinal of a member is also a value the member draws, as the ordinal of a row of a classification is the position of that row, the field carrying that value is filled from the ordinal and the two are not reconciled.
- Where it is not, the ordinal is a place in the layout alone and shall not be drawn. The rows of an attendance sheet are ordered as the textual sheet orders them and stand in no classification, and two drivers level on totals stand level. Each graphic states which of the two its ordinal is.

### Errors and the rejection of input
- An error met by the module is fatal or non-fatal, as declared for each image type below. A fatal error prevents the graphic from being produced; a non-fatal one does not.
- A fatal error traceable to something a user configured or commanded shall reject that input, at every moment the module is in a position to detect it:
    - an "images template X" command naming a template that meets one shall be rejected, and the configuration left as it stood;
    - a placements review that meets one shall name every template found to be at fault, each with its own reason, and shall withhold its button while any of them stands; the confirmation of that season's placements shall be refused upon the same faults, beside the prerequisites of the other modules, so that a button standing when the fault arose stops nothing either;
    - a command that would carry a division past what its configured templates can draw shall be rejected, and the change it carried not applied;
    - a command that triggers a generation which meets one shall be rejected, and nothing posted in consequence of it.
- The fallback to the traditional textual manner defined in the configuration section applies to a posting no user commanded: one reached at a horizon, at a schedule or at startup. A user who commanded a posting is told what is at fault and invited to correct it, which a silent fall back to text would deny them.
- A fault in the bot met while drawing a graphic — in assembling its data, in filling its template or in converting it to an image — shall be named by its kind, in plain words, wherever it is reported: a command's reply, a review's report, a posting's line in the logging channel. It shall never be named by the exception's type or message, nor by the converter's own output, and its detail shall go to the host's log alone. An error the league can put right is named in its own words, and so are the converter's absence and an image larger than Discord accepts. Where such a reply, report or line says what puts a graphic right, it shall say so by where the fault lies. For a fault the league can put right, it names what to correct. For a fault in the bot, it says that the fault is in the bot, that its detail is in the host's log, and what posts the graphic once it is cleared. For the converter's absence, it says that the host must install Inkscape, and what posts the graphic once it has. Decided 2026-11-19 (#584).
- A fatal error abandons the graphic it was met in and that graphic alone. Where one occasion draws several graphics, as the sessions of a round and the two championships of a standings posting do, the failure of one shall not prevent the others from being generated and posted.
- The generation and the posting of a graphic shall never prevent, delay or condition anything the module owning the posting would have done without it. The enforcement of a sanction, the opening of the attendance rows of a round, the finalization of a review and the posting of the message the graphic is attached to shall each complete as they complete with the module disabled, and a generation that fails shall find that work already done.
- A fallback covers the graphic that failed and no more. Where the textual posting is coarser than one graphic, as the standings posting is in carrying both championships in one message where the graphics are two, the textual message posted in place of the failed graphic shall carry that graphic's part alone and shall not repeat what a graphic already posted carries. The textual flow shall be able to post that part on its own; that it cannot is a fault of the textual flow to be repaired, and not a reason to post the whole.
- A non-fatal error is reported in the logging channel of the server, and additionally alongside the output of the command where a command triggered the generation. It is never reported in a channel read by the drivers of the league.
- The non-fatal errors of one generation shall be reported in one message and not in one message apiece, grouped by their kind, and errors identical to one another counted rather than repeated. A generation degrades in the same manner as many times as it draws the field that degrades, and a line for each buries the one error that differs among those that do not.
    - An error standing alone shall name the field it was met upon. One repeated shall name how many times it was met, in place of the fields, a list of them being nothing a league manager acts upon.
    - The message shall name what was being drawn — the championship, the session or the round — the type of the template alone not distinguishing one posting from another in a log holding many.
    - Each message shall open as every line of the logging channel does, with the member and the change it was written for, or with the bot where no member caused it, and shall then say what was drawn. A preview opens with the member and the preview's command.
    - Each group shall be headed by its kind in plain words and never by a code: "Font substituted", "Text set smaller", "Artwork not supplied by the league", "Packaged artwork stretched", "Field left empty", "Crop point off the canvas" and "Tier colours not applied". "Artwork not supplied by the league" heads a fallback drawn in place of the league's own file and the bot's own artwork drawn where the league supplied none alike; each notice's own sentence says which, as set out under "The fallback image".
    - No message shall name a template by its internal key. A notice that concerns a template names it in the league's words, "the calendar template". Decided 2026-11-24 (#635).
    - The record kept of the errors is unaffected, and holds one entry for each. The grouping governs what is read and nothing else.
- Where a command triggered the generation, the output of that command shall carry a link to the message written in the logging channel, so that the manager may follow it. The message shall therefore be written before the output of the command is composed. A logging channel that cannot be written to shall cost the link and nothing else; the output of the command shall be produced regardless.
    - The output of every such command shall list the non-fatal errors under one heading, "Image notices", grouped by the graphic they were met in, each group named as the logging channel's message names it and carrying its link. Decided 2026-11-17 (#550).
    - Such a command is the approval of a season's placements, the completion of a season, the cancellation of a round, a division or a season, which draws the standings and the attendance sheet again beside the calendar, the amendment of a round, which draws the calendar again and may draw a check-in call and a forecast, the approval of a round's penalty review or appeals review, of a round amendment's appeals stage and of a points amendment, "results rounds sync", "results standings sync", "attendance sync" and "attendance post-check-in", and the change of an attendance penalty that recalculates the season and reposts its sheets, beside the calendar, lineup and review commands. Each lists every graphic it drew with notices, the opening and final standings and attendance sheets, the session results, the verdicts and their banners among them. Decided 2026-11-24 (#635), completed for the three commands that drew and listed none (#671).
    - A graphic posted as text on a retry, after the posting of the drawn graphic was refused, shall keep in the output the non-fatal errors met in drawing it. A command refused because a graphic could not be drawn shall still list those already met. Decided 2026-11-17 (#550).
- A report surveying the configuration — the placements review and the "images config view" command — states every fault in the language of the league manager reading it. It shall carry no field identifier, no layer of verification, no file path and no name of a program, the converter's absence excepted, which the review and the "images config view" command may name as Inkscape and say the host must install; and shall say what is wrong in terms of the drawing and the folder the manager configured. The precise fault shall be written to the log of the bot, which is the only place it is kept. The two reports shall state a fault in the same words, as they state it upon the same evaluation.
    - An "images template X" command is not such a report and does not fall under this rule. It answers a manager naming one file, in the moment they can repair it, and states the field or the path at fault.
- Every fault such a report states shall be followed by the remedy for that fault: the command that addresses it, named in full and with the parameter that selects the thing at fault. A fault of a template names the "images template X" command of that template and not of its group; a fault of an asset folder names the "images config X-directory" command of that folder; an aspect that is switched off names the "images config toggle" command and the choice that selects it; a module switched off at its source names the "module enable" command and that module. Where a fault is answered by no command a league manager may run, as the absence of the rasteriser is, the report shall say so plainly rather than name a command they cannot use.
    - The name by which an aspect is offered in the "images config toggle" command and the label by which a report names that aspect shall be one and the same, so that a manager may use what they read.
- A report shall be divided across as many messages as its length requires. A report too long for one message is lost entirely and not merely truncated.
    - The "images config view" report shall be divided only where it leaves a blank line, between its sections and around the note on how deeply its templates were checked, and a section too long for one message between its entries (outputs or templates), so that an output is never parted from the reasons beneath it. Decided 2026-12-08 (#802).
    - The image section of the placements review and of the configuration review shall be divided the same way where it is too long for one message: between its entries (its outputs, its lists of templates, its asset directories), each output kept with the reasons beneath it. Decided 2026-12-09 (#802).
- A graphic the placements review draws is drawn upon the data of the season being reviewed, so a fault met there is a fault every posting of that season will meet. Where the review meets one:
    - the fault shall be reported to the manager who invoked the review, and that section of the review posted in its traditional textual form, so that the review remains a complete account of the season;
    - the placements shall not be offered for confirmation. The question the review ends with, and its button, shall not be posted, and the manager shall be told privately which graphic did not draw and, as the review's own family words it, that the placements are not offered for confirmation, naming the review itself as what to run again once it is repaired, once the host has cleared a fault in the bot, or once the host has installed the converter. The rest of the review stands as posted. Decided 2026-10-21.
- The confirmation of a season's placements shall draw no graphic before it is pressed. It is made upon the evidence that nothing the review drew from has changed since the review was posted, the template and artwork files among it, as the core specification sets out. The graphics it posts are drawn afresh as they are posted (core specification, Confirming placements).
- Every fault of the image configuration that needs no division — the rasteriser absent, a template of a switched-on aspect that is not usable, a per-tier colour a template marks and a tier lacks, and the portrait settings — shall withhold the review's button and refuse the confirmation alike, upon one and the same evaluation, so that the review and the confirmation cannot disagree and a season cannot be committed past a fault the review named. The review draws the lineup and the calendar alone, so its drawing is no evidence that any other graphic of the season will draw, nor that the rasteriser is present where neither of those two is switched on. The confirmation shall name every fault, and shall refuse before anything of the season is committed.
    - Where the templates cannot be read at all, the review shall withhold its button and the confirmation be refused likewise, naming that fault. A season committed upon a check of its templates that never ran is the worse outcome of the two.
    - Where the per-tier colours or the portrait settings cannot be read, that check shall be passed over and its failure recorded in the host's log, and shall refuse nothing: a reader that cannot answer shall not be what refuses a season. Decided 2026-11-06 (#283).
- A field the data determine to be empty is not a field whose value could not be determined, and is no error at all. A seat of a team that no driver occupies is of this kind: the layout of a template is fixed, so the seat is drawn with its name emptied rather than omitted, and nothing shall be reported for it. A mandatory field is not thereby offended, a mandatory field being fatal when its value cannot be determined and this one having been determined.
- A field emptied or removed because the league switched the collection of that datum off at its source is no error at all, and nothing shall be reported for it. Nothing has degraded: the graphic draws what the league configured it to draw. The suppression requires a configuration switch that turns the datum off at its source, as "images config nationality-toggle" does for the nationality of a driver, and shall be stated for the field it applies to. It does not extend to a datum the league collects and merely happens not to hold for one member, which is an ordinary emptied field and reports as one: where the nationality switch is on, a driver holding none is reported, whether or not the signup module is on.
    - A switch turning the collection of a datum off suppresses the datum itself and not merely the report of its absence: where it is off, no flag shall be drawn for any driver, one holding a nationality recorded before it was turned off included. The switch shall be read before the datum, at every place either is read, so that a preview and a posting of the same division draw the same thing.
- The moments at which a template is verified differ in the data available to them, and the severity of a divergence follows from that:
    - where the moment holds the data that will be drawn, a divergence is of the severity that moment carries above: rejection of the command, refusal of the confirmation of the season's placements, or failure of the generation;
    - where the moment can compare the template only against a stand-in for the data that will be drawn, a divergence is a warning and the command succeeds. The placements review compares a calendar template against the most demanding division of the season, the division actually drawn being decided later.
- No template of this module is authored against a datum of the league, every field of every graphic being addressed by an ordinal. A stand-in therefore stands in for how *many* members will be drawn, and never for *which*: a calendar template is compared against a round count and a lineup template against a count of teams and of seats, neither against a list of names.

### When a graphic is drawn again
- A graphic shall be generated anew, and its posting replaced, on every occasion on which the textual posting it draws is currently reposted or edited. Each graphic states the occasions of its own.
- A graphic may instead be declared a static graphic, whereupon it is generated once, at the moment its message is first posted, and never again while that message stands, a restyle of the dates apart (the check-in graphic, below). The message beneath a static graphic is edited in place as the textual flow edits it, and the attachment survives every edit of it untouched. The check-in graphic of the attendance module and the verdict graphic are the two static graphics today.
- A static graphic shall carry no value that changes while its message stands. A graphic needing such a value is not static, and is deleted and reposted as every other graphic is.
- A change of the time zone, the clock format or the date format the graphics draw their dates and times in is an occasion on which every graphic already standing that draws a date or a time is drawn anew, wherever the change alters the value held: a value already held changes nothing and posts nothing. The calendar is such a graphic, and its occasion is set out under its own section. A graphic that draws no date or time, the weather forecast among them, is not drawn again by it. Decided 2026-12-14 (#829).
- That requirement is satisfied in either of two manners. A graphic may carry no value the module will ever alter, as the check-in graphic does, the style of its dates apart, everything the presses of its buttons alter living in the embed beneath it. A graphic may instead draw a record of an event rather than a view of a state, as the verdict graphic does, every value it carries having been settled at the moment the decision was taken. A driver renaming their Discord account does not make a verdict wrong: it records the name under which the decision was issued, which is what a record is for.
- The question is therefore not whether a value may ever change, but whether what the graphic says may become false while its message stands. For a graphic of a state the two are one question; for a graphic of an event they are not. A graphic taking the second manner shall be one whose corrections arrive as fresh postings and never as edits of the posting standing: a penalty overturned upon appeal is announced as a verdict of its own beside the first, and the first remains a true record of what was decided when it was decided.
- The declaration is made by the graphic, in the section defining it, and is not derived from its catalogue. Whether a field carries a value the module will alter is a fact of the module owning that value and is not visible in a list of fields. A field added to the catalogue of a static graphic is a change to that declaration and shall be weighed as one.

### The notice while a batch is drawn
- Where a single command or button draws several graphics in succession, a notice shall be posted before the first is drawn saying that graphics are being drawn, and deleted once the last has been posted.
- The notice shall be posted to the channel in which the command was issued, and never to a channel a graphic is posted to. A batch may post into several channels — results, standings and verdicts each have their own — and the notice follows the person waiting rather than the graphics.
- Two channels carry a notice today. A command a manager types is answered in the bot interaction channel. The results flow is answered in the round's results submission channel, the presses of its buttons being the commands of that flow.
- The notice shall be deleted rather than replaced by a summary, and shall therefore carry nothing a reader would afterwards want. A fault met while drawing is reported as it already is: to the manager, and to the server's logging channel.
- Where the notice is a job on the change queue (a review's republication, a season's confirmation, a season review's drawing), posting it and deleting it are jobs like any other, and either that fails stops the queue until it is retried or discarded, the reply naming one discarded (decided 2026-10-02, "Every failure stops the queue"; 2026-10-06, "It stops the queue"); otherwise it shall never be the cause of a failure: where it cannot be posted the graphics are drawn regardless, and where it cannot be deleted the batch stands as posted.

### The canvas
- The width and the height a template declares are the width and the height at which it is drawn, and the conversion to PNG shall honour them. No canvas is assumed of any template.
- The vertical crop and the horizontal crop defined below are the sole exceptions; each shortens one dimension and neither reads what the other did.

### The vertical crop
- A graphic whose collection is drawn as a list of rows, the lineup graphic, and the calendar, shall be cut to the members the data actually fill, so that a division of twenty drivers is not drawn upon a canvas built for fifty.
    - The members the lineup graphic is cut to are its **teams**, its collection being drawn as a block per team. The reserve block stands beneath them and rides up with the band, being a part of the lineup and not chrome beneath it; a lineup drawn short that lost its reserves would be a different graphic and not a shorter one. Where the division fields no reserve driver at all the block is removed as it always was, and the space it would have taken is the margin of the graphic.
- The cut shall be taken at the Y coordinate of the "<collection>_<x>_vertical_crop_point" field of the last member the data fill, <x> being the ordinal of that member.
- The cut shall be applied to the SVG before its conversion to PNG, by the height and the view box declared on the root of the document being rewritten to that coordinate. The width is unaffected.
- Where the template declares a "footer_group" field — the band of static chrome standing beneath the collection, such as a caption naming the graphic — that group shall be carried up by the difference between the height the template declares and the coordinate of the cut, and shall be carried up before the cut is made, so that a graphic drawn short keeps the band beneath its rows rather than losing it off the bottom.
- An element spanning the cut shall have its lower end carried up by that same difference, so that it keeps the distance from the foot of the canvas at which it was drawn. A rule ruled down the members — the separator between the round columns of a standings grid or an attendance sheet — shall therefore stop above the footer band of a graphic drawn short exactly as it does of one drawn whole, rather than running on to the cut.
    - A line, a rectangle, and a path drawing one straight vertical rule and nothing else are carried up in this way, those being the forms in which a template draws a rule. A path drawing anything more shall be left as it stands, its shape not being one whose lower end can be moved without reading it.
    - An element within a group the template merely positions shall be carried up as one at the top of the canvas is, the position of the group being read and its coordinates followed. An element the template has scaled or rotated shall be left as it stands, its coordinates not being those of the canvas.
    - An element within the footer group shall be left as it stands, that group being carried up whole. So shall an element within a definition — a clipping path, a mask, a symbol, a gradient — the geometry of which is borrowed by whatever refers to it and is not drawn where it stands.
    - An element spanning the cut and already reaching the foot of the canvas reaches the new foot, which is what the cut alone did to it.
- The crop point of the last member a template declares shall stand at the height that template declares, so that a division holding as many members as the template declares is drawn whole.
    - Where it does not, the image shall be cut at that crop point all the same and a non-fatal error reported naming the template. Such a template is not rejected, drawing correctly as it does for every division smaller than the number of members it declares.
- Anything a template draws wholly below the crop point of a member, and outside its "footer_group", is absent from every image cut at that point. A template shall therefore draw nothing there but what spans the cut from above it.
- The crop point and the footer group are mandatory of the calendar template alone and optional of every other. A template declaring neither is drawn at the full height it declares, and is not at fault for declaring neither.
- A graphic the data fill no member of shall not be cut. There is no crop point of a member that does not exist, and a single empty member band states something untrue of a division holding nobody.

### The horizontal crop
- A graphic drawing one column per round of the division shall be cut to the rounds the division actually holds, so that a division running eight rounds is not drawn upon a canvas built for twelve.
- The cut shall be taken at the "<collection>_<x>_horizontal_crop_point" field of the last round the data fill, <x> being the ordinal of that round. That field declares two coordinates and both are read:
    - its X coordinate is the **boundary**, which is the right edge of the column band, and
    - its X coordinate plus its width is the **edge**, at which the canvas is cut.
    - The two differ by whatever stands between the columns and the edge of the canvas: on a sheet drawing nothing beside its columns that is the margin alone, and on the attendance sheet it is the sanction column as well.
- The cut shall be applied to the SVG before its conversion to PNG, by the width and the view box declared on the root of the document being rewritten to the edge. The height is unaffected.
- Everything drawn wholly beyond the boundary shall be carried in by the difference between the width the template declares and the edge, and shall be carried before the cut is made, so that a graphic drawn narrow keeps the chrome standing beside its columns rather than losing it off the side. The chrome is identified by where it is drawn and not by a group it is named in, a sheet's chrome to the right of its columns being interleaved with its rows rather than gathered beside them.
    - Only the outermost element of a subtree so carried shall be moved, so that the carry is not taken once for every level of it.
- An element spanning the boundary shall have its right end carried in by that same difference, so that it keeps the distance from the side of the canvas at which it was drawn. A rule ruled across the sheet shall therefore stop at the margin of a graphic drawn narrow exactly as it does of one drawn whole.
    - A line, a rectangle, and a path drawing one straight horizontal rule and nothing else are carried in this way, those being the forms in which a template draws such a rule. A path drawing anything more shall be left as it stands.
    - An element the template has scaled or rotated shall be left as it stands, and so shall one within a definition, on the same terms as the vertical crop leaves them.
    - A crop point shall never itself be carried nor shortened, being geometry the render reads rather than anything it draws.
- The crop point of the last column a template declares shall end at the width that template declares, so that a division running as long a season as the template draws is drawn whole.
    - Where it does not, the image shall be cut at that crop point all the same and a non-fatal error reported naming the template, as the vertical crop reports one.
- A graphic the data fill no column of shall not be cut. There is no crop point of a round that does not exist, and cutting at the first round's would leave a sheet carrying a heading and no season.
- The crop point is optional of every template. One declaring none is drawn at the full width it declares, and is not at fault for declaring none.

### The rendered file
- A graphic is drawn to a file on the machine running the bot, in a directory of its own beneath that machine's temporary directory.
- A graphic shall be named for what it depicts and never for the template that drew it, that name being the name of the file on disk and the name of the attachment a league receives alike. It is composed of the parts below, in this order, joined by underscores, each part omitted where it is not known:
    - "season<N>", N being the number of the season drawn;
    - "division<T>", T being the tier of the division drawn, or the name of that division reduced by the rule that names an asset file where the drawing carries no tier;
    - "round<Z>", Z being the number of the round drawn, omitted by the lineup and the calendar, which stand for a season and not for a round of one;
    - the subject of the graphic — "standings_drivers", "attendance", "weather_p1", "calendar", "checkin", "verdict" and the like. A classification names the session it draws rather than the template that drew it, one template serving four sessions.
- A season number, a tier or a round number of nought is a value not yet set and shall be omitted, not drawn as nought.
- The preview commands name their output by the same rule, drawing as they do for a division and a round of the league.
- The file exists for the posting attempt and no longer. It shall be removed once that attempt is over, whether the posting succeeded, failed at the transport, or was abandoned before it was sent. Its directory shall be removed with it.
- A graphic that a transport failure stops shall be posted as text in the same try or the next: a lineup, a results table and standings in the same try, the posting going on (a lineup, a results table or a standings graphic Discord refuses is recorded in the logging channel with the service's reason); a calendar, a sheet and a forecast in the next, the job stopping the change queue until then. No graphic is kept for a later try, so no rendered file has a reader after its posting attempt ends. Nothing shall retain a path to one.
- A rasterisation refused after the file was written — a converter exiting in error, or a graphic above the attachment ceiling — shall remove what it wrote before reporting the fault.
- The intermediate SVG shall be removed as soon as the conversion has been attempted, whatever its outcome.
- The preview commands draw through the same pipeline and are bound by the same rule.
- No background sweep is provided. A file surviving a run that ended abnormally is left to the host's own housekeeping of its temporary directory.

### Fonts
- A template declares its font as a CSS "font-family", on the text itself or on anything containing it — a group, or the drawing as a whole. A field declaring none shall take the declaration of the nearest thing above it that carries one, and a field's own declaration shall override an inherited one. The bot offers no font setting: a league changing the face its graphics are drawn in edits the template.
- A declaration may name several families in order of preference, and the first the machine carries shall be the one used. That list is the whole of the fallback mechanism, and the family measured against shall be the family the converter draws with. A generic name closing the list — "sans-serif" and its fellows — resolves to whatever the machine offers for it and is the last resort; what that is differs from one operating system to the next.
- A template shall either embed the font it names or be authored against the font the machine running the bot resolves its font declaration to. A font a template names and the machine does not carry is substituted by the converter, and the graphic is drawn in a face of another width.
- The substitution of a font is non-fatal and shall be reported, naming the field and the font.
- A font the machine resolved and cannot read, so that a text cannot be measured against it, is a fault and not a substitution. The graphic shall fall back as it does for any other fault in its drawing, to the text it replaces, with the fault reported; it shall not be drawn with an estimate of the text's width, which could run the text out of its box.
- The wrapping of a text, the number of lines it occupies and the size it is reduced to are therefore properties of the machine that drew it, and two machines carrying different fonts may draw the same graphic differently. A league wanting them identical ships the font its template names.

### The room a text is given
- A text field declares a **box**, which is the room the template gives it. Every field that may receive a value of a length the league does not control shall declare one: the name of a person, of a circuit, of a country, of a grand prix, and a date or a time. A field left unbounded does not overflow tidily — it runs across whatever is drawn beside it, and the graphic is wrong in a way no error reports.
- A box may be declared two ways. In CSS: an "inline-size" gives its width, a "max-lines" multiplied by the line height in force gives its height, and it is positioned so that its vertical centre is the y the field declares. Or by a "shape-inside" naming a rectangle of the template, as the verdicts graphic does. Where a field declares both, the rectangle is used.
- A "max-lines" is the field's line budget, and where declared it is the budget however the box was declared. A field declaring none takes the lines its rectangle admits, and a field declaring neither takes one line.
- A text longer than one line of its box shall be broken at word boundaries, up to the budget. Where it still does not fit, the size of the field shall be reduced by half a pixel at a time and the text broken again, until it does.
- **A text is never cut.** No field is truncated and no ellipsis is drawn, on any graphic. Whatever the league entered is drawn in full, however small the field must become to hold it. A single word wider than its box is broken within itself, and its pieces are not cut either.
- Below half the size the template declares, a field is no longer the size its designer intended, and a non-fatal error shall be reported naming it. That floor stops nothing: the reduction continues past it until the text fits. A truncated value is a wrong value drawn confidently — "Autodromo Enzo e Dino Ferra…" names no circuit — while a reduced one is the right value, merely smaller.
- The lines of a field are centred vertically within its box, so that a field taking one line and a field taking two sit alike, and a template reads as one design whether or not a value happened to wrap. A field taking a single line therefore sits exactly where the template drew it.
- Fields declaring a "shape-inside" are the exception and are laid from the top of their rectangle. Those carry prose — a steward's description, a steward's justification — and prose floating in the middle of a box it does not fill reads as a mistake rather than as a design.
- A template that declares a "max-lines" greater than one shall leave the vertical room a second line needs. The module measures a field against its box and against nothing else: it does not know what is drawn above or below, so a budget of two lines set on a field with room for one will overlap its neighbour instead of overrunning them sideways.

### Images placed on a graphic
- An image file shall be authored at exactly the aspect of the slot it is placed into, padded with transparent margins where the subject of the image does not fill that aspect.
- One class of image carries one aspect throughout a template, and every slot of that class on that template shall carry it. A league authors one file per datum of a class, and a class serving slots of two aspects on one graphic would letterbox that one file wherever it did not match, which no authoring can answer.
- **The aspect a class carries is the league's to choose, and the module shall name no number.** The reference shall be read from the template being validated — the aspect the greater part of that class's slots declare — and the remaining slots reported against it. A template drawing every flag slot at 2:1 is valid; a template drawing most of them at 2:1 and one at 1:1 is not.
    - The classes bound by this are the track, team, flag, driver, weather and tyre classes.
    - The marker class is bound by none of it, drawing the square markers of a change of standing position and the stretching marks of a standings result cell and of an attendance total out of one directory, no one aspect serving all three. A marker slot at an aspect its fellows do not share shall be permitted, and shall be letterboxed.
    - The division logo class is bound by none of it either, and for a different reason: a league supplies one file per division rather than one per class, so two slots of the class upon one template may carry two aspects and each division may draw artwork for both. A division logo slot at an aspect its fellows do not share shall be permitted, and shall be letterboxed.
    - A class bound by none of it shall nonetheless not declare that it stretches, save the marker class. Freedom from one aspect is not licence to distort.
- **Agreement between templates shall not be required, and shall not be checked.** A class drawn by several templates may be drawn at a different aspect on each, and a league doing so shall have one file letterboxed wherever the aspects differ, unremarked. Requiring agreement would refuse the first template of any re-shaping, the others still disagreeing with it, and no league could move a class off the aspect it began with. The module shall document the consequence to leagues rather than refuse it.
- A slot may declare that it stretches, drawing an image to the room the field gives it rather than fitting the image within that room. Such a slot carries no aspect and the rules above do not bind it.
    - **A slot shall be permitted to declare this only where its class is the marker class**, and a slot of any other class declaring it is invalid and shall be refused whatever its aspect, the offending field being named. A driver portrait slot declaring that it stretches would draw every face of a league squashed to the shape of that slot, which nothing a league can author will correct; and were it merely exempted rather than refused, a template declaring it of every portrait slot would satisfy the agreement rule and be told nothing.
- A template declaring a slot at an aspect its class does not carry on that template is invalid and shall be refused, the offending field being named, and shall be reported as a fault of shape rather than as a missing field.
- The artwork the module itself supplies is drawn at one aspect per class, which a league that re-shapes a class cannot alter. Where such a file is drawn into a slot of another aspect it shall be stretched, and a notice shall be raised naming both aspects and saying that supplying the league's own file for that class answers it.
- An image whose aspect differs from that of its slot is letterboxed, and the converter fills the resulting band by carrying the outermost pixels of the image outward rather than leaving it transparent, so that a border or a background colour at the edge of the image is drawn across the band. The module does not pad an image at generation.
- An image file shall be referenced by the graphic as a URI. A filesystem path is not one, and a path so referenced is resolved to nothing by the converter and drawn as a broken-image mark.

### The fallback image
- Mandatory and optional classify the fields of a template, and nothing else. An asset is not a field: it is the file placed upon one. The rules of this section govern the resolution of an asset and are not qualified by the classification of the field receiving it.
- Every asset directory shall cover each datum of its class that a league can present it with, or resolve to a fallback that covers those it does not, drawn under the two-tier resolution below.
- The packaged directory of a class is the directory shipped with the module for it — "resources/defaults/<class>" — and carries that class's own fallback. It is distinct from the directory a league has configured for the class, and shall never be the same directory: the configured directory defaults to "resources/league/<class>", so the two tiers stand apart whether or not a league has moved anything. A league shall not be required to configure a class in order to reach either tier.
- A class whose data are drawn at more than one shape shall carry a fallback per shape rather than one for the class, and the fallback consulted for a datum shall be the one of its own shape. The marker class carries two: "position_change_fallback.svg" for the three directions of a change of standing position, and "standings_attendance_fallback.svg" for every mark of a standings result cell and of an attendance total. Where a directory holds the generic "fallback.svg" as well, it shall be consulted after the fallback of the datum's own shape and never before it.
- A datum that is the vocabulary of the module itself, rather than a value a league supplies, shall ship as a file in the packaged directory of its class beside that class's fallback. A league did not choose such a vocabulary and cannot be incomplete against it, whether or not it has pointed the class at a directory of its own: where the configured directory holds neither the datum's own file nor a fallback of its own, the packaged directory shall be searched for the datum's own file before its "fallback.svg" is drawn. This is the one respect in which a file of the datum's own name sitting in the packaged directory is drawn for a league that did not put it there.
    - A datum is of this kind in either of two ways, which are one rule at two granularities and not two rules.
        - Every datum of a class whose data are wholly the module's: the three directions of a change of standing position, and the vocabulary of weather. The class settles it, and the vocabulary is not restated here.
        - An individual reserved filename, in a class whose data are otherwise the league's own: "mystery", for a round concealed until it is run, and "other", for a driver who stated no nationality in particular. The datum settles it, the class being one whose other data are countries and circuits a league named.
    - The whole of a class such as the flag, the track image, the team badge or the driver portrait shall not be declared of this kind. A league supplying files for most of the countries it races in would otherwise be handed the module's file for the remainder, under a name it chose and for artwork it did not.
        - The bot may nonetheless obtain a league's own artwork upon the league's behalf, and for the driver portrait alone. Artwork so obtained is the league's own datum and not the vocabulary of the module: it is written into the directory the league configured and never into the packaged one, it is obtained only where the league has asked for it, and a file the league placed itself is never overwritten by it. No other class is obtained in this manner, and the rule above is otherwise undisturbed.
    - Where the file drawn is the datum's own, from whichever directory it came, the non-fatal error reported shall say that the file of the module was drawn and shall not state that a fallback was drawn. Nothing was substituted, and a league told otherwise would look for artwork it was never expected to supply.
- The directory of a class is resolved before any asset of it is sought. A directory a league configured which cannot be resolved shall be reported as a configured directory that was rejected, naming the value and the reason, and never as a class for which no directory is configured. The two are distinct faults and a league can act only on the first where it is told which it met.
    - A directory that resolves but names nothing on disk is not a rejection. It is an ordinary directory holding no file, and every asset sought in it falls back as the rules below require.
- The normalized form of a datum, by which the file bearing it is named, is that datum trimmed of whitespace, stripped of diacritics, converted to lowercase, with every run of characters that is neither a letter nor a digit replaced by a single underscore, and any leading or trailing underscore removed. "Golf GP" becomes golf_gp; "Echo Racing (B)" becomes echo_racing_b. One rule serves every class of asset: a team name, a country, a track, a tyre compound and a condition of weather are all normalized by it.
    - It names a file and never a field of a template, every field of every collection being addressed by an ordinal. It is therefore bound by what a filename admits, and not by what the identifier of a node of an XML document admits.
    - The driver portrait is the one class this rule does not name, its files being keyed on the Discord user ID of the driver rather than on a normalized datum. The lineup specification below states the keying and the reason for it.
- The resolution of an asset has four outcomes and no others:
    - the file named by the normalized datum is found in the configured directory, and is placed upon the field;
    - it is not found, but the configured directory holds a fallback, whereupon that fallback is placed upon the field and a non-fatal error reported, naming the field and the datum that had no file of its own;
    - it is not found and the configured directory holds no fallback, but the packaged directory of the class holds one, whereupon that fallback is placed upon the field and the same non-fatal error reported;
    - it is not found and neither the configured directory nor the packaged directory holds a fallback, whereupon the error is fatal and the generation is abandoned.
- Wherever else this document speaks of a directory holding, or not holding, a fallback, it means this two-tier check taken as a whole — the configured directory and the packaged directory of the class together — and not the configured directory alone.
- These outcomes supersede any statement elsewhere in this document that a field is removed, or an error withheld, for want of a matching asset file. A statement of that kind continues to govern the case of an absent datum, where no asset is sought at all.
- Every path by which a file is reached, whether it names an asset directory or is placed upon an image field, is interpreted relative to the project root wherever it is not absolute, and is placed upon the field as an absolute reference. The rasteriser reads the filled drawing from a directory of its own and would otherwise resolve a relative reference against that directory, drawing nothing and reporting nothing.
- A template may carry an image element of its own, upon no field of the catalogue and receiving no asset from the module. Such an element is bound by the file it names being present: where it is not, the error is fatal and the generation is abandoned, naming the element and the file it sought. The rasteriser says nothing whatever of a link it cannot follow and marks the place with a broken image, so a graphic drawn past one reaches a league defaced and unaccounted for.
- A fallback image is bound by the rules above as any other image is: plain SVG, authored at the aspect of the slot it fills, never padded at generation. One class carrying one aspect, its fallback is authored to that aspect as every other file of the class is; the fallback of a stretching class, and that of a class held to no aspect, is authored as its other files are.
- A class may be declared one whose fallback stands for the absence of artwork rather than for artwork that should have been supplied, whereupon the fallback is drawn and no error whatsoever is reported — neither that a fallback was drawn, nor that a packaged file was drawn off the shape of its slot. The division logo is such a class and is at present the only one. It is drawn only where a league's own template declares its field, having none of the module's own; a league that declares the field and supplies no artwork for a division is in the ordinary state of the class and not an incomplete one, and an error reported upon every graphic it posts would say nothing it could act upon.
    - The fallback shipped for such a class shall be an image with nothing drawn upon it, carrying a size and no mark, so that what is drawn in the absence of artwork is nothing.
    - The silence is declared for the class as a whole, where the silence of an absent datum below is declared field by field. The two are distinct: that one governs a datum never supplied, this one a datum supplied for which the league has drawn nothing.
- A datum whose normalized form is "fallback" resolves to the fallback file. No further provision is made against this.
- An absent datum is not a missing file, and no asset is sought for one. A catalogue below may nonetheless state, for a named image field, that an absent datum shall draw the fallback of its class, whereupon the fallback is drawn and no error whatsoever is reported: it stands for the absence itself and not for a file that should have existed. Where the directory holds no fallback the statement is inert and the field is removed as its catalogue declares it. The statement is made field by field and never for a class as a whole, a tyre that was never recorded being worth depicting where a seat that no driver occupies is not.
    - The standings of the drivers and the sheet of attendance state it for their team image field alone, a driver holding no seat being drawn as Unseated beside the fallback of the team class. Every other team field keeps the missing-file notice.

### The imagery of a round
- Two classes of image stand for a round, and a graphic draws them through two distinct optional fields:
    - the country flag of the round, searched for in the directory configured via "images config flag-directory";
    - the map of the track of the round, searched for in the directory configured via "images config track-image-directory".
- A field of the track image class shall be declared only by the calendar graphic and by the check-in graphic. Every other graphic drawing imagery for a round draws the country flag and nothing else. A template of any other kind declaring a track image field is invalid and shall be refused.
- A calendar or check-in template may declare either field, both, or neither, each being optional and each removable on its own terms.
    - The calendar makes that choice for each round of its grid separately, one round drawing both where another draws one or neither, the two fields of a round bearing its ordinal as every other field of it does.
- The templates packaged with the module for the calendar and for the check-in graphic shall each declare both fields, so that a league sees the two classes drawn from the first render and has a working example of each to author against.
- A field is named for the class it draws. A field drawing a country flag carries the "_flag" suffix a driver's flag already carries; a field drawing a track map carries the "_image" suffix.

### The country a flag stands for
- Every flag placed upon a graphic, whether it stands for a driver or for a round, is searched for in the one directory configured via "images config flag-directory", under a filename equal to the name of a country, normalized as the conventions above require.
- The flag of a round is resolved from the country recorded by the track object of that round. "United Kingdom" yields "united_kingdom.svg".
- The flag of a driver is resolved from the country of the nationality the driver holds, whichever season is being drawn, and not from the nationality itself. The module shall ship a map relating every canonical nationality adjective to the name of its country, so that "British" yields the country "United Kingdom" and thereby the file "united_kingdom.svg".
    - That map shall be total over the canonical nationalities the signup wizard admits. A nationality absent from it is a defect of the module and shall be caught by a test over the map itself, never by a fallback drawn at generation.
    - "Other", recorded for a driver who answered the question with "other", is not a country and gains none. It is carried through unchanged and resolves the file "other.svg", which is a reserved filename of the flag directory as "mystery.svg" is, and which the module shall ship. A driver holding no nationality at all is a distinct case and is drawn without a flag.
    - A driver created by test mode holds a nationality as any driver does, and its flag is resolved from it, without a flag where it holds none. Every place the module reads the nationality of a driver shall read the one the driver holds, for every driver alike, and never a signup's.
- Several circuits located in one country resolve to one flag. Las Vegas, Miami and the Circuit of the Americas each draw "united_states_of_america.svg", which is intended and is no collision.
- The map shall cover every UN member state. Three states share an English demonym with another country and would otherwise be unreachable behind it: Guinea-Bissau behind "Guinean", the Democratic Republic of the Congo behind "Congolese", and Dominica behind "Dominican". Each such state gains its own canonical adjective — "Bissau-Guinean", "Congolese (Kinshasa)" and "Dominican (Dominica)" respectively — so that it resolves its own flag rather than its more populous namesake's. The bare adjective is unaffected and continues to resolve the country it always has.

### When the imagery of a round is not found
- Each class answers a miss with its own fallback and never with the other class. A flag that is not found draws the fallback of the flag directory; a track map that is not found draws the fallback of the track image directory. Neither is ever substituted for the other, a graphic drawing imagery its league did not ask for being worse than one drawing a generic file.

### What a graphic works out
- A graphic shall carry at least what the posting it replaces carried, and may carry more. That is the whole of what is meant by the image path adding to the textual one: a league turning its images on shall lose nothing its textual posting told it, save the two things a picture cannot carry, which are the zone in which a time is drawn and the elements a reader can act upon. Those two are defined in their own sections and are the only respects in which a graphic is permitted to say less.
- There is no limit upon what a graphic may say beyond that. A graphic may carry a value the textual posting has never printed anywhere, in any message, at any horizon: a flag beside a name it prints, the stage at which a verdict was issued, the gap between two totals no table gives a column to. A picture has room a message has not, and denying it that room would buy a reader nothing.
- Because a graphic may say more, a fallback to the textual posting says less than the graphic would have. That is accepted and is why a fallback is a fallback and not an equivalent. A graphic shall not answer it by holding back what it could have drawn.
- What a graphic shall never do is decide. It may arrange what the bot holds, measure across it, and depict it in whatever medium its template gives it; it shall settle nothing.
    - A value both the graphic and the textual posting draw shall be produced by one and the same formatting code, which the generation calls and does not restate. A change to the manner in which the textual posting renders such a value is a change to the graphic by the same stroke.
    - A value that requires a rule to reach - an ordering, a tie-break, an eligibility, an award of points, a sanction - shall not be worked out for a graphic. It is read as the module owning it recorded it. The countback separating two entries level on points is the standings service's; the difference between their totals is the graphic's to subtract.
    - The working out of a value the textual posting gives no column to - the difference between two points totals, the distance between two recorded positions, the direction of that distance - shall be written in the service of the module owning those figures, and never in the generation utility of a graphic, so that the textual posting may take up the column without a second implementation of it.
    - Where such a working out reads a second record of the same kind, as a position change reads the standings of the preceding round, that record shall be read as it was persisted and shall not be recomputed.
- What a graphic shall carry at least is measured against the textual output of the module owning the posting, taken entire, and never against the single message the graphic is attached to. A graphic may gather onto one canvas what the textual posting said across three messages, as the likelihood of rain computed at phase 1 stands upon the phase 2 and phase 3 graphics.
- Two consequences of the above are worth naming, each of which reads as an exception only if a limit upon what a graphic may say is imagined back into place:
    - An image standing for an entity the graphic already names - the flag of a driver named upon it, the badge of a team named upon it, the portrait of a driver - is drawn freely, and the textual posting is under no obligation to print it. Such a field is resolved by the rules for images placed on a graphic and by nothing else. An image standing for a fact rather than for an entity - a tyre compound, a weather condition, the direction of a change of standing position - is a value as any other is, read from the module owning it. Drawing a value as a picture rather than as a word does not change what it is.
    - A graphic may name what kind of posting it is - the stage at which a verdict was issued, the phase a forecast stands at, the point of a lifecycle at which a table was drawn - whether or not the message ever said so in words. A picture read away from the channel that carried it holds only what is drawn upon it, and a verdict unable to say whether it was a penalty or the appeal that overturned one is a picture of nothing in particular.

### The name of a person
- The name of a person placed upon a graphic shall be the display name of their Discord account on the server at the moment of generation, an image being unable to carry a Discord mention as a textual posting does.
- Where that name cannot be reached, the first of the following that yields a non-empty value shall be taken:
    - The server display name recorded in the driver's signup to the season being drawn or, where they made none to it, their latest signup of any season;
    - The Discord username recorded in that same signup;
    - The test display name of the driver, if the driver is a test driver;
    - The driver's Discord user ID.
- Each name in that chain shall be drawn without any role mention, "@everyone" or "@here", emoji or Discord markup it holds, the words markup wraps being kept. A name holding nothing else, once they are removed, shall be passed over for the next. A league cannot control a member's Discord name, so it is cleaned rather than refused, by the rules a name the league types is refused by. Decided 2026-09-21 (#362).
- One person is drawn under one name throughout a graphic. A name resolved for a row is the name resolved for that person wherever else that graphic names them.
- A mention of a user standing within a text a graphic places is part of what was written and shall be replaced, in the position it stands, by the name of the person it addresses, resolved as above, the text around it drawn as it was written. This is no stripping of markup: markup is an instruction the textual posting applies to a value after the fact, whereas a mention is a value a person put there, and no repair upstream could remove it without removing it from the message too, which is the one place a reader can act upon it.

### The name of a team
- The name of a team placed upon a graphic, and the name normalized to search for the image of that team, shall be that of the team of the division the record being drawn names, taken at the moment of generation. A record names the team and never its Discord role, so a team whose role has been changed or deleted is named as any other (#375).
- One team is drawn under one name throughout a graphic, as one person is.
- The image of a team shall be searched for under a filename equal to the normalized form of that name, in every graphic that draws one: the lineup, the two results graphics, the two standings graphics, the attendance sheet and the verdict. No graphic addresses a team by its name in a field of the template, every field of every collection bearing an ordinal, so the name of a team reaches this module as a filename and in no other way.
- The names of teams are therefore constrained, so that the normalization above always yields a valid and unambiguous filename. The constraints belong to every graphic that draws a badge and not to the lineup alone.
    - These constraints shall hold whether or not the image module is enabled and whatever the toggles of "images config toggle" are set to. A name is constrained at the one moment it is set, and a league enabling the module later would otherwise hold names it could not correct without losing the history of the team.
    - <COMMAND CHANGE> The "team add" and "team modify" commands, each of which applies to the team list of the server alone, shall reject with a clear error a shorthand that:
        - is empty once trimmed of leading and trailing whitespace, or whose normalized form is empty;
        - normalizes to the same value as another team of the same scope, that scope being the server for the team list of the server and the division for the teams of a season;
        - normalizes to "reserve", which is reserved for the reserve team of the division.
    - A name beginning with a digit is admitted. The requirement that a name begin with a letter held only while the normalized form had to serve as the identifier of a node of an XML document, and is withdrawn with that use of it.
    - These criteria are the **shorthand's**, which is the datum a team's artwork is named after; the full name a graphic draws is held to its own rules and to no criterion of a filename (#381).
    - Only the new names taken by the command that changes a team are subject to these criteria. The name identifying the team, like the one taken by "team remove", identifies a team that already exists, and validating it would leave a team named before these criteria came into force impossible to rename or to remove.
    - <COMMAND CHANGE> The "season config-review" command shall fail validation of the configuration if any team of the team configuration of the server does not meet these criteria, naming every offending team. Seasons whose configuration has been confirmed shall not be re-validated against them, and no team shall be renamed nor removed by their introduction.
- A reserve team shall be created in the team configuration of a server whenever that configuration is read or written and none is present.

### The zone in which a time is drawn
- A date and a time placed upon a graphic are rendered via the configurations introduced via "images config date-format", "images config time-format" and "images config time-zone", the abbreviation of the zone being appended to the time.
- A textual posting renders a moment as a Discord timestamp, which every reader sees in their own zone. A graphic cannot, and carries the single configured zone for every reader alike. It is the one respect in which a graphic tells a reader less than the message carrying it.

### A round of the mystery format
- A round of the mystery format conceals its track until it is run and records none. It is drawn all the same and marked as such, and is never a reason for a graphic to be refused.
- Upon such a round every graphic shall place, on whichever of these fields it declares:
    - "Mystery Grand Prix" upon the field naming the grand prix of the round;
    - "Mystery" upon the field naming the country of the round;
    - "Mystery" upon the field naming the track of the round, which is the value the round object records as its location.
- Such a round conceals its country with its track. Both the flag and the track map of such a round are resolved as the conventions above require from the datum "Mystery", drawing the "mystery.svg" file of the directory configured for that class, so that a league decides by the files it places there how a concealed round is depicted.
- A generic "mystery.svg" shall ship in the packaged track image directory and in the packaged flag directory alike, as the fallback of each class does, so that a league draws a round of the mystery format without authoring one. It is a reserved name of both directories and is bound by the rules of every other image placed upon a graphic.
- The mandatory fields of a mystery round therefore carry values as those of any other round do, and no exemption arises for it.

### Validity of a template file
- A file that cannot be parsed shall be reported as an invalid SVG file, naming the file and what was found to be at fault, and never as the raw error of the parser. A run of two hyphens within a comment is the readiest way to produce one.
- A file that cannot be read shall be reported as unreadable, and never as a file that does not parse; the two are distinct faults. A directory bearing a template's name is the readiest way to produce one, and shall be judged unreadable by its own nature and not by what the parser makes of it.
- The "text-transform" property is not honoured by the converter. A text is drawn in the casing it carries, and a fixed label a template wants in capitals is typed in capitals.

### The test commands
- The commands of the "images test" family exist so that a league manager may judge the configuration of their own league before a posting path acts upon it. Each shall therefore draw the league's own data wherever the league holds it, and fabricate only what a league cannot have configured in advance.
- The season a command of this family draws shall be the live season of the server — its one active season, holding divisions, whether or not its placements have been confirmed. A season that is completed or cancelled shall not be drawn, and a server holding only such seasons holds none.
- A season whose placements are yet to be confirmed shall be drawn exactly as one whose placements are confirmed is, in its divisions, its rounds, its teams, its seats and its seated drivers. No datum of it shall be substituted, and nothing shall be fabricated over it, on account of its status alone.
- The reply shall name the number of the season drawn, and shall state where that season's placements are yet to be confirmed.
- The name of a division shall be resolved among the divisions of the season drawn. A name matching no such division shall be rejected with a clear error. The completion offered for the parameter shall list the divisions of that same season.
- In a league that runs without reserves (core specification, Running without reserves), no command of this family shall draw the reserve team or invent a driver for it. Decided 2026-12-22 (#746).
- A division recorded as cancelled shall be offered and drawn as any other is. A command of this family posts nothing to a channel a driver reads, so the withdrawal of a division is no reason to withhold a preview of it, and a cancelled division is often the one a manager most wants to draw a template against. This is the one place a cancelled division is not filtered out, and it is deliberate.
- The number of a round shall be resolved among the rounds configured for the division named. A number matching no such round shall be rejected with a clear error.
- The following further rejections apply, each with a clear error naming the condition that was not met:
    - "images test calendar" shall be rejected where the division named holds no configured round;
    - "images test lineup", "images test results", "images test standings" and "images test attendance" shall be rejected where the division named holds no team beyond the reserve team;
    - "images test weather-p1", "images test weather-p2" and "images test weather-p3" shall be rejected where the round named is of the mystery format;
    - "images test weather-mystery" shall be rejected where the round named is not of the mystery format.
- Every rejection above shall be determined before a generation is attempted, so that a fault of configuration is never reported as a failure to render.
- The name of a division and the number of a round shall each be a **mandatory** parameter of the command that takes it. A command of this family draws the league's own data and nothing else, so an invocation naming neither has nothing to resolve against and shall not be admitted at all.
- Where the server holds no live season, a command of this family shall be rejected with a clear error saying so and naming the command that starts one. It shall not fabricate a league to draw in its place: a league invented entire — its divisions, its calendar, its rounds, its circuits and its drivers — is not a preview of anything the manager configured, and a preview exists to show them what their own configuration produces (decided 2026-09-06, withdrawing the fabricated league of 046).
- Where a type draws drivers and the division named holds at least one seated driver, its seats shall be drawn as they stand, an unoccupied seat being drawn unoccupied as a posting would draw it. Where the division holds no seated driver at all, every seat shall be filled with a fabricated driver rather than the command rejected.
- A driver the league has seated shall be drawn with their own name and, where the league accepts one, their own nationality. Fabrication reaches only a division that has seated nobody.
- The nationalities given to fabricated drivers shall be among those the signup wizard accepts. Where the league does not accept a nationality at all, a fabricated driver shall be given none.
- A driver created by test mode shall be drawn by the mock name it was created with, in every type that draws drivers, and shall never be treated as an unoccupied seat. A division seated wholly with such drivers holds seated drivers, and no driver shall be fabricated over it.
- A seated driver carrying no nationality of their own shall be drawn without a flag, as a posting would draw them, and the reply shall name the count of drivers so drawn. A driver created by test mode carries the nationality it holds, and none where it holds none: the commands that create it take no nationality.
- A command of this family shall read the same data in the same way whether test mode is set or not. Test mode determines what data the server holds, never how a command of this family reads it.
- Every graphic a command of this family generates shall resolve its assets in the directories the league has configured, exactly as a posting for that division would resolve them, and shall answer a miss with the fallback of the class as the conventions above require, the packaged tier of that fallback included. A command of this family shall not substitute the packaged directories for those the league configured: the file named by the datum is sought in the configured directory alone, as it is for a posting. Withholding the packaged fallback tier from these commands would make a preview answer differently from the posting it exists to predict, and is not what this rule forbids.
- The reply of a command of this family shall name every asset for which a fallback was drawn, the datum that had no file of its own, and the reason. An asset class the league has configured no directory for shall be distinguished in that reply from a class whose directory holds no file for the datum sought.
- A command of this family shall write nothing to the records of the league and shall post nothing to any channel of a division. Its images and its errors alike are reported to the league manager who invoked it.
- A fatal error met by a command of this family shall be reported to the league manager who invoked it and no image posted. The fallback to a textual posting defined for each type does not apply to it, no command of the family having a textual counterpart.

## Calendar image generation
- For generation of a calendar graphic, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - round_<x>_group - Optional - Field acting as a container for every other field of the round, which shall be removed in its entirety when the division holds no round of that ordinal. Where the template declares no such group, every field bearing that ordinal shall be removed one by one instead
    - round_<x>_flag - Optional - Field on which the flag of the country of the round will be placed, searched for in the directory configured via "images config flag-directory".
    - round_<x>_image - Optional - Field on which the map of the track of the round will be placed, searched for in the directory configured via "images config track-image-directory". The calendar is one of the two graphics that may declare a field of this class.
    - round_<x>_number - Mandatory - Field on which the human-readable number of the round will be introduced as text, read from the round object definition.
    - round_<x>_country_name - Mandatory - Field on which the country where the track for the round is located, read from the track object definition.
    - round_<x>_race_name - Mandatory - Field on which the grand prix name of the round will be introduced as text, read from the track object definition.
    - round_<x>_track_name - Optional - Field on which the name of the track where the round takes place will be introduced as text, read from the track object definition.
    - round_<x>_format - Optional - Field on which the format of the round will be introduced as text.
    - round_<x>_date - Mandatory - Field on which the date of the round will be introduced as text, read from the round object, formatted via the configuration introduced via "images config date-format".
    - round_<x>_time - Optional - Field on which the time of the round will be introduced as text, read from the round object, formatted via the configuration introduced via "images config time-format" and "images config time-zone".
    - round_<x>_vertical_crop_point - Mandatory - Field on whose Y coordinate the image will be cropped if round number X is the final one
    - round_<x>_cancelled - Mandatory - Field drawn over round number X, standing for its cancellation. It carries no value: it shall be kept where the round is recorded as cancelled and removed otherwise. Decided 2026-09-19 (#175).
        - Where it is drawn shall be verified as its presence is, at the naming of the template and at every other moment a template is judged. The render neither moves, resizes nor restacks it, so its placement is the whole of whether it veils the round.
            - It shall be drawn after every other field of its round, and within "round_<x>_group" where the template declares one.
            - It shall stand above the crop point of its round, judged as the crop itself judges a field.
            - Where it declares a box, every other drawn field of its round shall fall within that box. A field's declared position is what is judged, the crop point being geometry rather than ink and excluded. An overlay declaring no box shall not be measured against its round, being drawn in a manner that states none rather than in the wrong place.
- <x> is a value between 1 and the total number of rounds scheduled for a given division.
- The rounds a template declares shall be numbered continuously from 1. A gap in the numbering is a fatal error.
- The graphic carries no name of a driver, no name of a team, no result of any session, no lifecycle label and no Discord mention. The one exception to the lifecycle label is a round's cancellation, which the graphic shows by keeping that round's "round_<x>_cancelled" field.

### The vertical crop
- The calendar is cut as the conventions above require, at the crop point of the final round of the division, so that the height of the image is decided by the number of rounds the division holds and not by the height the template declares.
- The crop point is mandatory of a calendar template, which is the one image type of which this is true.
- A round beyond the final round of the division whose every field falls below the cut shall be left as the template holds it, the cut being what removes it. A round beyond the final round of the division any field of which stands above the cut, which is any round a template places alongside the final one rather than below it, shall have its "round_<x>_group" field removed in its entirety, or every field bearing its ordinal removed one by one where the template declares no such group.
- The crop and the group therefore divide the work between them: the crop removes what a template draws below the final round of the division, and the group what it draws beside it.
- No element of a calendar template shall span the crop point of any round, the background of the canvas excepted. The shortening of a spanning line or rectangle defined in the conventions applies to a calendar as to any other graphic, and is what draws that background to the cut.
- A template placing more than one round abreast shall place them in the order in which they are run, read across and then down, so that the rounds a division does not hold are those the cut and the group between them remove. A template running its rounds down one column and then down the next cannot be cropped, the cut removing the foot of every column alike.

### Resolution of the data to be placed
- The number of a round is the human-readable number read from the round object.
- The grand prix name and the country are read from the track object of the round, found by the name the round records, a round holding the name of its track and not an identifier of it. The name of the track is read from the round itself.
- A round whose track name matches no track of the server's list yields neither the one nor the other, and the generation is abandoned as it is for any mandatory field whose value cannot be determined, the calendar of that division being posted in the traditional textual manner instead. The graphic is in this one respect the more fragile of the two forms, the textual calendar naming the track the round records and consulting no track object at all.
- The track map shall be searched for in the configured track image directory under a filename equal to the name of the track, normalized as the conventions above require, and resolved as the conventions above require, the number of the round standing for the field in any error reported.
- The flag of the round shall be searched for in the configured flag directory under a filename equal to the country recorded by the track object, normalized as the conventions above require, and resolved as they require, the number of the round standing for the field in any error reported.
- The date is read from the round object and rendered via the configuration introduced via "images config date-format". The time is read from the same and rendered via the configurations introduced via "images config time-format" and "images config time-zone", the abbreviation of the zone being appended to it.
- A round for which no time is recorded shall have the text of its time field emptied, as any optional field whose value cannot be determined is. No round records no time at present, a round carrying its date and its time as one moment and no flag standing for a time not yet known, which is a deliberate decision and not an omission. The provision therefore stands against a round shape the bot does not today hold, and needs no provision of its own in the drawing of a calendar.
- The format of a round is "Sprint", "Endurance" or "Mystery", and is emptied for a round of the normal format, so that a template author decides by the chrome they draw around the field whether an ordinary round is labelled or left unmarked, and nothing is reported for it, the value having been determined.
- A round of the mystery format is drawn as the conventions above require, its country name, race name and track name fields carrying the values named there and its flag and track map alike resolved from the datum "Mystery" in the directory configured for each class. No field of such a round is emptied for want of a track and no error is reported.
- A template shall draw nothing between two fields that may be emptied independently of one another, a separator drawn between them being static chrome that survives the emptying of both. Where it draws such chrome all the same, it shall declare the removable group of that field defined in the conventions above.
- The rounds are placed in the order in which they are run, the ordinal of a field being the number of the round it stands for.
- Where a value does not apply, the text of the corresponding field shall be emptied rather than filled with a dash.

### Handling of mismatches between division and template
- Divergences between the rounds of a division and the rounds a template declares are treated as follows:
    - rounds declared in excess of the rounds of the division are removed by the cut, or by their group where they stand above it, and no error shall be reported;
    - rounds of the division in excess of those the template declares are a fatal error, naming them.
- Each of the following is likewise a fatal error, naming what was found to be at fault:
    - a mandatory field of the graphic that the template does not hold;
    - a template declaring no round at all;
    - a gap in the numbering of the rounds;
    - a mandatory field whose value cannot be determined at generation;
    - a division holding no round at all.
- The fields that do not depend on the division are verified at every moment the template is verified, a mandatory one that is absent being a fatal error. The fields that do depend on it cannot be verified against a division when the template is configured; at that moment it shall be verified only that the template declares at least one round, numbered continuously from 1 and each holding every mandatory field of a round, its crop point included. At placements review they shall additionally be verified against the greatest number of rounds any division of the season holds, a divergence being a warning only. At generation they are verified against the division being drawn.

### Generation and posting
- Once the calendar is to be posted and the "calendar" toggle of "images config toggle" is enabled, the image shall be generated following the rules above via modification of the SVG file, which shall then be converted to PNG and posted to the calendar channel configured for the division via "division calendar-channel" as an attachment of a message carrying no message text. The graphic draws the name of the division and states what it is, so a heading above it would repeat the graphic rather than introduce it.
- The textual calendar shall carry its heading, being the only thing that names the list of rounds it holds.
- One graphic shall be generated per division. The same template file is reused for every division of the season, its fields being addressed by the ordinal of the round.
- The image shall be generated anew, and the post replaced, on every occasion on which the textual calendar is currently posted: upon the season's placements being first confirmed, upon the calendar of a division being reposted by command, upon a round of the division being amended (decided 2026-12-23, #916), and upon a round of the division being cancelled, by itself or with its division or season. It shall also be generated anew upon a change of the time zone, the clock format or the date format that alters the value held, for every division still being raced whose calendar is posted, while the "calendar" toggle is enabled; and upon the "calendar" toggle being switched on or off, the calendars posted of those divisions being posted again as a picture where it can be drawn and as text where it is now off. A calendar posted as text is not posted again by a change of the zone or a format, its times being Discord timestamps. A cancelled or finished division's calendar keeps the style it was posted in until "division calendar-sync" posts it again. Decided 2026-12-14 (#829).
- <NEW COMMAND> A new "division calendar-sync" command shall be made available to league managers, taking the name of a division, which shall delete the calendar message of that division and post it anew, persisting the ID of the new message. It is modelled upon the "results standings sync" and "results rounds sync" commands, which do the same for the standings and the results of a division, and is the command referred to above.
    - It stands as a subcommand of "division" and not as a group of its own, the commands of that group naming their subject with a hyphen as "division calendar-channel" does. A third level of nesting is admitted by Discord but is not the shape this group holds.
    - It is gated upon no module. It reposts whichever form of the calendar the configuration of the server calls for, the graphic where the images module and the "calendar" toggle are both enabled and the traditional textual calendar otherwise.
    - Where the division has no calendar channel configured, the command shall be rejected with a clear error.
- The calendar is the only graphic of the module not refreshed as a season is run, save upon a cancellation, upon an amendment of a round and upon a restyle of the dates or a switch of the calendar toggle, as set out above; a cancellation also draws the standings and the attendance sheet again, as their own sections set out. It is drawn when the season's placements are first confirmed, upon that command, upon a round of the division being amended or cancelled, and upon the restyle and the switch above, and stands otherwise as the calendar last drawn. Neither an amendment nor a cancellation is a posting the command asked for, so a graphic that cannot be drawn then falls back to the textual calendar, a cancelled round being struck through in it.
- An attachment cannot be introduced into a message already posted. Wherever the textual flow edits a calendar message in place, the image flow shall instead delete it and post a new one, persisting the ID of the new message in the place of the old. The previous message shall only be deleted once the message replacing it has been produced successfully, be it the image or, in the case of a fallback, the textual calendar.
    - The ID of the calendar message is not at present persisted, the textual calendar being posted once and never replaced. It shall be persisted against the division, as the ID of the lineup message already is, and the message it replaces is deleted by a job of its own once the new one is posted, whether the sync command, the confirmation of placements, an amendment of a round or a cancellation posted it.
    - The deletion of the message being replaced shall not be suppressed while the test mode is active, the suppression that governs the forecast messages not extending to it. It is half of a replacement and not a cleanup, and a calendar channel shall hold one calendar in the test mode as in live running.
- The calendar is drawn while the test mode is active as it is in live running, no step of its generation, its posting or its replacement branching upon that mode. Its triggers are reachable in that mode without provision being made for it: the confirmation of a season's placements is already run in it, and the sync command is a command. The rounds of a season of the test mode are dated in the future, as those of any season are, their phases fired early by being advanced, and the calendar draws the dates its rounds record whether they stand in the past or the future.
- The roster of fabricated drivers of the test mode has no bearing upon the calendar, which names no driver and no team.
- The calendar graphic replaces the textual calendar in the calendar channel configured for the division, and in the "placements review" command.
    - The image the review draws is output of a command and not the calendar of record. It shall neither be recorded as the calendar message of the division, nor cause the message in the calendar channel to be deleted, nor be posted to that channel.
- Non-fatal errors gathered during generation shall be reported in the logging channel of the server, naming the season and the division they pertain to, and never in the calendar channel of a division. Where the generation was triggered by a command, they shall additionally be reported alongside its output.
- Should a fatal error be met at any step of the generation or posting of the calendar of a division, the fallback behavior defined in the configuration section shall apply and the calendar of that division be posted in the traditional textual manner instead. The fallback applies to a posting no command triggered; where a command did, that command shall be rejected as the conventions above require and nothing posted in consequence of it. The error shall be reported in the logging channel and, where a command triggered the generation, to the user who invoked it. The failure of one division shall not prevent the others from being generated and posted as images.
    - A calendar posted as text in place of its graphic shall be recorded by its posting's own line in the logging channel alone, naming the division, the problem and what puts it right: to fix the calendar template, then to run "division calendar-sync" while the season is still being raced, or, where the fault is in the bot or the converter is absent, what the bullet under "Errors and the rejection of input" says for it. Where a season's cancellation posted it, the line shall say instead that nothing puts it right and that the text calendar stands, as the core specification sets out. Decided 2026-11-05 (#283).
    - Where the posting of a generated image fails for a reason of the Discord service rather than of the generation, the job shall stop the change queue and its next try posts the textual calendar (Constitution XIV, rule 8), whichever occasion posted it.
    - The calendars posted again upon a restyle or a switch are posted by a change of the bot's own, asked once the setting is saved and carried out after the command has replied, the reply saying that the calendars are being posted again. A posting Discord refuses stops the change queue for a retry or a discard, as every calendar posting does; a posting a league admin discards is recorded in the logging channel, naming the division, saying that its old calendar still stands and that "division calendar-sync" posts it again. Where the calendars to post again cannot be found, the setting stays saved and the reply says that they were not posted again and to run "division calendar-sync" for each division still being raced. Decided 2026-12-14 (#829).
    - The "images test calendar" command is the one exception, having no textual counterpart to fall back to. A fatal error met by it shall be reported to the league manager who invoked it and no image posted.
- The date and the time of a round are drawn in the single configured zone, as the conventions above require, where the textual calendar renders them as a Discord timestamp.

### Test data
- The "images test calendar" command shall generate one image, drawn for the division named, holding exactly the rounds configured for that division, in their configured order, with their configured tracks, formats, dates and times. It fabricates nothing: a server holding no season is rejected rather than drawn an invented one.
- The crop of the image shall be evaluated at the round count the division holds, that being the count a league would see.
- Should the division named hold no configured round, the command shall be rejected with a clear error, as there is no calendar to be drawn.

## Lineup image generation
- A lineup graphic represents the teams of one single division and the drivers occupying their seats. One graphic shall be generated per division; the same template file is reused for every division of the season, and holds nothing particular to any league.
- Its fields are addressed by the ordinal of the team, as the calendar's are addressed by the ordinal of the round. An ordinal stands for a place in the layout and never for a team in itself: which team is drawn in a given place is resolved from the division at the moment of generation, and the name and the badge of that team are the whole of what distinguishes one block from another.
- For generation of a lineup graphic, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - For each team of ordinal <x>:
        - team_<x>_group - Optional - Field acting as a container for every other field of the team, which shall be removed in its entirety when the division fields no team of that ordinal. Where the template declares no such group, every field bearing that ordinal shall be removed one by one instead
        - team_<x>_vertical_crop_point - Optional - Field on whose Y coordinate the image will be cropped if team block X is the final one the division fields, as the vertical crop above defines
        - team_<x>_name - Mandatory - Field on which the name of the team, read from the team object of the division, is placed as text
        - team_<x>_image - Optional - Field on which an image representing the team (e.g. logo, badge, car) will be placed, searched for in the directory configured via "images config team-image-directory"
        - team_<x>_driver_<y>_name - Mandatory - Field on which the name of the driver occupying seat number <y> of the team is placed as text
        - team_<x>_driver_<y>_flag - Optional - Field on which an image representing the nationality of the driver occupying seat number <y> of the team will be placed, searched for in the directory configured via "images config flag-directory"
        - team_<x>_driver_<y>_image - Optional - Field on which an image representing the driver occupying seat number <y> of the team themselves (portrait, photograph, avatar) will be placed, searched for in the directory configured via "images config driver-image-directory"
    - For the reserve team of the division, which is a team of the division in its own right and never a subset of the seats of any other team:
        - reserve_group - Optional - Field acting as a container for every other field of the reserve team, which shall be removed in its entirety when the division fields no reserve drivers, or when the template declares no reserve slot at all
        - reserve_name - Optional - Field on which the name of the reserve team of the division is placed as text
        - reserve_image - Optional - Field on which an image representing the reserve team will be placed, searched for in the directory configured via "images config team-image-directory"
        - reserve_driver_<y>_name - Mandatory for <y> equal to 1 where the template declares any reserve slot, optional beyond it, and not demanded at all of a template declaring none - Field on which the name of the driver occupying seat number <y> of the reserve team is placed as text
        - reserve_driver_<y>_flag - Optional - Field on which an image representing the nationality of the driver occupying seat number <y> of the reserve team will be placed, searched for in the directory configured via "images config flag-directory"
        - reserve_driver_<y>_image - Optional - Field on which an image representing the driver occupying seat number <y> of the reserve team themselves will be placed, searched for in the directory configured via "images config driver-image-directory"
- <x> is a value between 1 and the number of team blocks the template declares, numbered continuously from 1. The reserve team is never addressed via team_<x>_ fields, bearing a block of its own.
- <y> is a value between 1 and the number of seat slots the template declares within the block of ordinal <x>. The reserve team is configured with an unlimited number of seats, so the number of its slots is likewise decided solely by the template.
- Every division holds a reserve team, created together with the division and removable by no command, but a league is not thereby obliged to display it. Declaring the reserve block is how a template asks for reserves to be drawn: a template declaring no reserve slot draws no reserves, whatever the division fields, and reports nothing about it. A league that does display the block is likewise not forced to display it empty, as "reserve_group" is removed whenever the division fields no reserve drivers.
- A driver may occupy at most one seat of one team of a given division, the reserve team included, and shall therefore never be placed twice in the same graphic. A driver assigned in more than one division shall be placed in the graphic of each of them.
- The divisions of a season may field different teams, and different numbers of seats in each. One template file serves them all regardless, a block being filled from whichever team stands at its ordinal in the division being drawn, and a block beyond the teams of that division being removed. No requirement of uniformity is placed upon a season on account of this graphic.
- The default filename "lineup_template.svg" names a file that serves any league, as every other template of the module does. It is authored against a count of teams and of seats and never against a team list, so a file shipped with the bot draws a league whose teams it does not know. It declares eleven team blocks of two seat slots each, beside its reserve block of ten slots, and declares "team_<x>_group" and "team_<x>_vertical_crop_point" for each of those blocks, its reserve block and its caption standing together in "footer_group". Ten bounds that file alone: a league authoring its own may declare any number of reserve slots, or none.
- A team of the division that seats no driver is drawn as a team whose every seat is unoccupied, and is not removed. It is a team the division fields, and the ordinal it stands at is therefore filled. "team_<x>_group" removes an ordinal the division fields no team at, and never a team that fields no driver: the group belongs to a place in the layout and not to a team, so a league can no longer decide by the template whether a team that has recruited nobody is drawn.

### Resolution of the data to be placed
- The name of a driver shall be resolved as the conventions above require of the name of a person.
- The flag image of a driver shall be searched for in the configured flag directory under a filename equal to the country of the nationality the driver holds, normalized and resolved as the conventions above require. Nationalities are recorded as adjectives in canonical form, and the module's map relates each to a country, so that "British" yields the country "United Kingdom" and thereby "united_kingdom.svg"; a driver who answered "other" has "Other" recorded, which is no country and is carried through to yield "other", and one holding none is drawn without a flag. Decided 2026-12-16 (#878).
    - Where the nationality is absent, the "_flag" field shall be removed and a non-fatal error reported. As the acceptance of a nationality may be switched off entirely via "images config nationality-toggle", a lineup with no flags at all is a legitimate outcome and no error whatsoever. Where a nationality is recorded, its image is resolved as the conventions above require.
- The driver image of a driver shall be searched for in the configured driver image directory under a filename equal to the Discord user ID of that driver. It is keyed on the ID and not on a name because the ID is immutable where a name is not: both the username of an account and the display name that account carries on a server may be changed by the driver at any moment, and a portrait keyed on either would go missing on the day they changed it. Neither is therefore worth keying on.
    - The image is resolved as the conventions above require. A league supplies one file per driver or none at all; the latter being the ordinary case, a league that supplies none shall place a fallback in the driver image directory, from which every portrait is then drawn.
    - Where the league has enabled it, the module shall obtain the portrait itself from the server profile picture of the driver's Discord account, writing it into the configured driver image directory under that same filename. A portrait so obtained is the league's own artwork obtained on the league's behalf, as the conventions of the fallback image provide.
        - The picture obtained shall be the one the account presents upon the server: the profile picture set for that server where the driver has set one, and the profile picture of the account itself otherwise.
        - A driver presenting neither, and carrying only the picture Discord generates for an account that has set none, shall have nothing obtained for them, and their portrait shall resolve to the fallback of the class exactly as an unsupplied portrait does. A generated picture stands for the absence of a portrait and not for a portrait.
        - A file the league placed in that directory itself shall never be overwritten, and no portrait shall be obtained for the driver whose ID names it. The module obtains a portrait only where the league has supplied none.
        - A portrait already obtained shall be obtained again only where the picture of the account has changed since it was last obtained.
        - A failure to obtain a portrait shall not prevent the graphic being drawn. The portrait resolves as it would have resolved had nothing been obtained, and the attempt is made again upon the next occasion.
- The team drawn in the block of ordinal <x> is the team standing at position <x> in the team list of the division being drawn, the reserve team excepted, that list being ordered as the division holds it. The correspondence is held by the division and is resolved afresh at each generation; it is recorded in no template.
    - The team list of a division shall be ordered as the core specification orders teams: alphabetically by full name, ignoring case, the reserve team last. A team added or renamed may therefore stand elsewhere in the next season's lineup; the list is fixed while a season has divisions, so no lineup already drawn moves. Decided 2026-12-22 (#909).
    - The lineup posting path, the textual lineup, the "team lineup" command, the "images test" preview path and the team listing of "placements review" shall read that one order, so that the ordinal a team occupies upon the graphic is the position it occupies in the text posted beside it.
    - The same ordinal may stand for a different team in another division, and for a differently named team in another league. Nothing of the block save the name and the badge varies with the team, so no template is thereby made wrong.
- The team image shall be searched for in the configured team image directory under a filename equal to the normalized **shorthand** of the team, the reserve team included, and resolved as the conventions above require. It is resolved from the team standing at that ordinal, and never from the ordinal itself. Every graphic draws the team's **full name** and seeks its badge under the shorthand, the two being read apart wherever a team is drawn. Decided 2026-09-22 (#381).
- Drivers are placed within a team in ascending order of the number of the seat they occupy, the reserve team included. A reserve seat vacated by an unassignment is reused by the next driver assigned, so the order of the reserve drivers is that of their seat numbers and not that in which they joined the reserve team.
- A seat that is configured but unoccupied shall have the text of its "_name" field emptied and its "_flag" and "_image" fields removed, rather than being omitted as the textual lineup omits it, the layout of the template being fixed.

### Handling of mismatches between division and template
- The capacity of the team collection, and of the seat collection within each team, is fixed by the template. Divergences are treated as follows:
    - teams of the division in excess of the team blocks the template declares are a fatal error, naming the teams that would be dropped;
    - drivers occupying a team's seats in excess of the seat slots the template declares within that team's block are a fatal error, naming the drivers that would be dropped, a seat configured but unoccupied not counting towards this;
    - team blocks declared in excess of the teams of the division shall have the "team_<x>_group" field removed in its entirety, or every field bearing that ordinal removed one by one where the template declares no such group, and no error shall be reported;
    - seat slots declared in excess of the seats a team is configured with shall be removed silently and no error reported, while a slot within those configured seats that no driver occupies shall be drawn unoccupied.
- A division fielding fewer teams than the template declares is therefore drawn without error, as a division fielding fewer rounds than a calendar template declares is. It is the ordinary case of a league whose divisions differ in size, and not a fault of configuration.
- The number of reserve drivers of a division, in contrast, varies as drivers are assigned and unassigned over a season and cannot be known when the template is authored. Divergences in the reserve block are treated as follows:
    - reserve drivers in excess of the slots the template declares are a fatal error, naming them, where the template declares at least one slot;
    - a template declaring no reserve slot at all shall have its "reserve_group" field removed in its entirety, taking every other "reserve_" field with it, whatever number of reserve drivers the division fields, and no error nor warning shall be reported. This is not an overflow but an instruction: the league has authored a lineup on which reserves do not appear, and reporting it at every generation would report a decision already taken;
    - slots declared in excess of the reserve drivers of the division shall be treated as unoccupied seats are treated;
    - a division with no reserve drivers at all shall have its "reserve_group" field removed in its entirety, taking every other "reserve_" field with it.
- The reserve slots a template declares are a ceiling upon the reserve drivers it can draw, and the reserve team is configured with an unlimited number of seats, so a division's reserves may grow past it as drivers are assigned. A command assigning a driver **to the reserve team** of a division, where that assignment would carry its reserve drivers past the slots the configured lineup template declares, shall be rejected and the assignment not applied rather than the overflow being reported at generation.
- A placement into any other team of the division joins no reserve block and shall never be refused upon this ground, however many reserves the division already carries. Where the template declares no reserve slot at all, nothing is measured and no placement is refused.
- No field of this graphic depends upon the team list of a league, so every field of it is verifiable against the template alone, at every moment the template is verified. There is no moment at which the template can be checked only against a stand-in, and no divergence of this graphic is ever reported as a warning.
    - When the template is configured, it shall be verified that the template declares "division_name", that it declares at least one team block and at least one seat slot within it, each numbered continuously from 1, and that the blocks declare "team_<x>_name" and "team_<x>_driver_<y>_name" throughout. Nothing of the reserve block is required: a template declaring none of it is valid. Where it declares reserve slots, they shall be numbered continuously from 1 and the first shall declare "reserve_driver_1_name", a block declared by halves being a fault of the template as a gap in any numbering is. A mandatory field that is absent is a fatal error rejecting the command.
    - At generation the counts the template declares are measured against the division being generated, an excess of teams or of seats on the side of the division being fatal as stated above.
    - At placements review the same measurement is made against every division of the season, an excess being a failure of validation naming the division and the team or seat at fault. A placements review is the last moment at which it can be corrected before the graphic is posted anywhere; a warning there would let a league confirm placements every lineup of which then falls back to text.
    - These checks are made whether or not the "lineup" toggle of "images config toggle" is on. They report a template that cannot draw the season, and never restrict how a league may compose one.
    - They are made only where the image module is enabled, a league that has not enabled it having configured no template to measure.

### Generation and posting
- Once the lineup is to be posted and the "lineup" toggle of "images config toggle" is enabled, the image shall be generated following the rules above via modification of the SVG file, which shall then be converted to PNG and posted as an attachment.
- The image shall be generated anew, and the post replaced, on every occasion on which the textual lineup is currently refreshed: upon placements being confirmed, upon a driver being moved, released or sacked, and upon the enforcement of the autoreserve and autosack sanctions of the attendance module. A driver whose placement is not yet committed shall not be drawn.
- The graphic represents the assignment of drivers to teams for the season, and not the composition of the grid for any single round. The distribution of reserves among the teams performed by the attendance module once the RSVP deadline is reached shall therefore NOT alter it; the autoreserve sanction, which moves a driver to the reserve team for the remainder of the season, DOES.
- For the lineup channel of the division, and for it alone, the previously posted lineup message shall be deleted and the new one posted in its place, with its ID persisted, so that at most one lineup message exists there at any moment. The previous message shall only be deleted once the message replacing it has been produced successfully, be it the image or, in the case of a fallback, the textual lineup. The deletion is a job of its own, after the post, on the textual path as on the graphic one.
- The lineup image shall replace the textual lineup in the following surfaces:
    - The lineup channel configured for the division via "division lineup-channel" - the image replaces the textual message entirely.
    - The "team lineup" command - the image replaces the textual output, and shall respect the "public" parameter of that command; one image per division shall be posted when it is invoked for more than one.
    - The "placements review" command - the image replaces the textual lineup message, so that a league manager evaluates before confirming placements the output their league will actually receive. The warning naming the teams of the division holding no role is a finding of the review and not of the lineup, and shall be posted whichever form the lineup takes.
        - Run mid-season, the review shall draw the lineup of each division, with the drivers the confirmation will commit seated in it, although they stand outside every other lineup until then. A lineup that will not draw, in any division, shall withhold the confirmation. Confirming shall still post only the lineups of the divisions it changes. Decided 2026-09-22; 2026-12-15 (#865).
    - The images posted by the "team lineup" and "placements review" commands are output of a command and not the lineup of record. They shall neither be recorded as the lineup message of the division, nor cause the message in the lineup channel to be deleted.
- Non-fatal errors gathered during generation shall be reported in the logging channel of the server, naming the division they pertain to, and never in the lineup channel of a division, which is read by the drivers of the league and not by its staff. Where the generation was triggered by a command, they shall additionally be reported alongside its output.
    - The "team lineup" command shall report them to the manager who invoked it alone, in a private follow-up with a link to the logging channel's message holding them, whatever its "public" parameter says: the image it posts carries nothing but the image. Decided 2026-11-17.
    - A "team lineup" command invoked with "public" and refused shall be refused to the manager alone, whatever the cause (no season being raced, a division not found, no divisions, a rejected lineup, or a fault of the bot): the public acknowledgement shall be deleted before the refusal is sent, so that no problem is shown in a channel the drivers of the league read. Where Discord refuses the deletion, the channel shall be shown one line naming no problem ("The lineup could not be shown") and the manager still told privately. Decided 2026-11-17. Where a lineup takes several messages and a later one is refused by Discord, those already sent shall stay and the manager alone be told. Decided 2026-12-25 (#962).
- Should a fatal error be met at any step of the generation or posting of the lineup of a division, the fallback behavior defined in the configuration section shall apply and the lineup of that division be posted in the traditional textual manner instead. The fallback applies to a posting no command triggered; where a command did, that command shall be rejected as the conventions above require and nothing posted in consequence of it. The error shall be reported in the logging channel and, where a command triggered the generation, to the user who invoked it. The failure of one division shall not prevent the others from being generated and posted as images.
    - A lineup posted as text in place of its graphic shall be recorded by its posting's own line in the logging channel, naming the division, the problem and what puts it right: to fix the lineup template, the picture then being posted with the next change to the division's drivers, or, where the fault is in the bot or the converter is absent, what the bullet under "Errors and the rejection of input" says for it. Decided 2026-11-05 (#283).
    - Where the posting of a generated image fails for a reason of the Discord service rather than of the generation, the textual lineup shall be posted in its place in the same try, and recorded by the same line, its problem being the service's reason for the refusal and what puts it right being the next change to the division's drivers, which posts the picture again; the template is not named, being not at fault. Decided 2026-11-16 (#288).
    - The "images test lineup" command is the one exception, having no textual counterpart to fall back to. A fatal error met by it shall be reported to the league manager who invoked it and no image posted.

### Test data
- The "images test lineup" command shall generate a lineup image for the division named, holding exactly the teams of that division, the reserve team included where the league runs with reserves, and the drivers seated upon them.
    - Where the division named holds no seated driver at all, every seat shall be filled with a fabricated driver, so that a league that has configured its teams but not yet seated them may still judge the image.
    - Where the division holds at least one seated driver, the seats are drawn as they stand, an unoccupied seat being drawn unoccupied as a posting would draw it.
- Should the division named hold no team beyond the reserve team, the command shall be rejected with a clear error, as there is no lineup to be drawn.

## Results image generation
- A results graphic represents the classification of one single session of one single round of one division, together with the sanctions applied to it and the points it conferred. One graphic shall be generated per session and shall replace the textual table of that session's post. The post carries no message text: the heading and the lifecycle label belong to the textual table and appear only where a fallback to it is met.
- The graphic is a second manner of displaying results already displayed as text, and not a second set of results. Nothing is computed for it, nothing is submitted for it, and no command produces results that exist only as an image.
- The graphic adds to the textual table the badge of each team, the flag of each driver, and the marking of the fastest lap by colour rather than by a line beneath the table. It carries no Discord mention; the name of the driver and the name of the team stand in its place. Everything else is the same information in the same order.
- Two templates serve the four session types: the qualifying template draws Sprint Qualifying and Feature Qualifying, the race template draws Sprint Race and Feature Race. Their fields are addressed by the ordinal of the row, as the calendar's are, and not by the name of a driver or of a team.
- For generation of a results graphic of either kind, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - round_number - Mandatory - Field on which the human-readable number of the round will be introduced as text, read from the round object definition
    - race_name - Mandatory - Field on which the grand prix name of the round is placed as text, read from the track object definition
    - session_name - Mandatory - Field on which the name of the session is placed as text
    - result_status - Mandatory - Field on which the lifecycle label of the results is placed as text
    - postrace_penalty_group - Optional - Field acting as a container for the heading of the penalty column, which shall be removed in its entirety when the penalty phase has not been closed. It contains that heading and no cell of any row, a cell belonging to the row it stands on
    - appeal_penalty_group - Optional - Field acting as a container for the heading of the appeal column, which shall be removed in its entirety when the appeal phase has not been closed, on the same terms
    - For each row of ordinal <x>:
        - row_<x>_group - Mandatory - Field acting as a container for every other field of the row, which shall be removed in its entirety when the session has no entry of that ordinal
        - row_<x>_position - Mandatory - Field on which the finishing position of the entry is placed as text
        - row_<x>_driver_name - Mandatory - Field on which the name of the driver is placed as text
        - row_<x>_driver_flag - Optional - Field on which an image representing the nationality of the driver will be placed, searched for in the directory configured via "images config flag-directory"
        - row_<x>_team_name - Mandatory - Field on which the name of the team the driver drove for in that session is placed as text
        - row_<x>_team_image - Mandatory - Field on which an image representing that team (e.g. logo, badge, car) will be placed, searched for in the directory configured via "images config team-image-directory"
        - row_<x>_postrace_penalty - Mandatory - Field on which the sanction applied to the entry in the penalty phase is placed as text
        - row_<x>_appeal_penalty - Mandatory - Field on which the sanction applied to the entry in the appeal phase is placed as text
        - row_<x>_points - Mandatory - Field on which the points the session conferred to the driver are placed as text
- The qualifying template may additionally have, for each row of ordinal <x>:
    - row_<x>_tyre - Optional - Field on which an image representing the tyre compound recorded for the entry will be placed, searched for in the directory configured via "images config tyre-directory"
    - row_<x>_best_lap - Mandatory - Field on which the best lap time of the entry is placed as text
    - row_<x>_gap - Mandatory - Field on which the gap of the entry to the best lap of the first-placed driver is placed as text
- The race template may additionally have, for each row of ordinal <x>:
    - row_<x>_time - Mandatory - Field on which the total race time of the first-placed driver, or the interval of any other entry to it, is placed as text
    - row_<x>_fastest_lap - Mandatory - Field on which the fastest lap time recorded for the entry is placed as text, recoloured when the entry holds the fastest lap, whether or not it scored the bonus
    - row_<x>_ingame_penalty - Mandatory - Field on which the time penalty applied to the entry by the game is placed as text
- The race template may further have the following fields, which do not belong to any row:
    - fastest_lap_group - Optional - Field acting as a container for every other fastest-lap field, which shall be removed in its entirety when the session has no fastest lap
    - fastest_lap_driver_name - Optional - Field on which the name of the driver holding the fastest lap is placed as text
    - fastest_lap_time - Optional - Field on which the lap time of the holder of the fastest lap is placed as text
- <x> is the ordinal of the row counted from the top of the classification, beginning at 1, and equals the finishing position recorded for the entry placed on it. A driver disqualified by the penalty wizard is dropped to the bottom of the table and the positions renumbered before the graphic is drawn.
    - The "row_<x>_position" field therefore carries the ordinal of its own row, the renumbering having been persisted before the graphic is drawn. It is filled from that ordinal and no comparison is made between it and anything else.
- The rows a template declares shall be numbered continuously from 1. A gap in the numbering is a fatal error.
- The graphic carries no image of the track, no name of the country, no date of the round and no name of the points configuration.

### Resolution of the data to be placed
- The graphic re-presents the values the textual table shows and never derives them by rules of its own. A change to how the textual table renders any of them is a change to the graphic by the same stroke. The emptying of a sanction field for a phase not yet closed is the sole value the graphic carries that the textual table does not. In particular:
    - the position, the tyre, the best lap, the fastest lap and the points are those recorded for the entry;
    - a lap time and the total race time of the first-placed driver are rendered as minutes, seconds and milliseconds, the hours being shown only where there are any;
    - the gap of a qualifying entry is worked out at generation and not read: it is the best lap of the entry less the reference lap of the session, rendered as seconds and milliseconds prefixed with a plus sign, the minutes and hours being shown only where there are any, and is empty for the entry holding the reference lap. The reference lap is the best lap of the first-placed entry, or, where that entry holds none, the best lap of the first entry of the classification that does. Where no entry of the session holds a lap at all, the gap field of every entry is emptied;
    - the time of a race entry is the total race time for the first-placed driver, and the interval to that driver, rendered in the same manner as a qualifying gap, for any other classified entry that completed the same number of laps;
    - where no time is recorded for the first-placed driver, every entry carries its own total race time in the place of an interval;
    - a race entry that finished laps behind carries the number of those laps in the place of an interval, prefixed with a plus sign, the word being singular for one lap and plural beyond it;
    - an entry that did not finish, did not start or was disqualified carries that outcome as the text of its best lap field or of its time field, whatever time may have been recorded for it and whatever number of laps it may have finished behind;
    - the points are those the session conferred, the fastest-lap bonus included. An entry that did not start or was disqualified is conferred none. An entry that did not finish is conferred none for its position but keeps the fastest-lap bonus where it holds it and finished within the position limit of the points configuration, and may therefore show points against an outcome of "DNF".
- Where the textual table shows a dash for a value that does not apply, the text of the corresponding field shall be emptied rather than filled with a dash. The two sanction fields are the exception.
- The sanction fields distinguish three states:
    - where the phase the field stands for has not yet been closed, the text of the field shall be emptied;
    - where the phase has been closed and applied nothing to the entry, the field shall carry a dash;
    - where the phase has been closed and applied something, the field shall carry the time penalty, rendered as described below, or "DSQ" where that phase disqualified the entry.
- A time penalty, wherever one is placed, shall be rendered in seconds, signed, and to the precision with which it was recorded: a penalty of a whole number of seconds carries no decimal part, and one carrying a fraction of a second is rendered to three decimal places. Five seconds is "+5s" and five and a half "+5.500s". A penalty is never rounded to a whole second for display.
- A disqualification is carried by one sanction field only. Where an entry was disqualified in the penalty phase and again on appeal, the appeal field carries "DSQ" and the penalty field carries whatever time penalty that phase applied.
- The penalty phase is closed once the results of the round leave the provisional stage, and the appeal phase once they reach the final stage. A graphic labelled "Provisional Results" therefore has both sanction fields empty on every row; one labelled "Post-Race Penalty Results" has the penalty field resolved and the appeal field empty; one labelled "Final Results" has both resolved.
    - A graphic of a phase not yet closed therefore carries a column of empty cells under a heading the generation cannot otherwise reach, a heading being static chrome the template draws. A template declaring "postrace_penalty_group" or "appeal_penalty_group" has that heading removed with the group while the phase stands open; one declaring neither carries the heading over an empty column, which is meant and not a fault.
- Qualifying accepts no time penalties, only disqualification, so a sanction field of a qualifying graphic carries only "DSQ", a dash or nothing at all. Both fields are mandatory on both templates all the same.
- The in-game penalty of a race entry belongs to no phase and is known from the first posting onwards. Its field carries the penalty, rendered as any other time penalty is, or a dash where the game applied none, and is never left empty. It is the field most often carrying a fraction of a second.
- The fastest lap is marked by the colour of the text of the "row_<x>_fastest_lap" field of the entry holding it, whether or not it scored the bonus (the points column alone shows that), which shall be set to the colour configured via "images config fastest-lap-colour", written as an inline style in the manner the conventions above define. The field of every other entry keeps the colour the template gave it. It is the one field of the module a generation colours as well as fills, and it is filled as any other field is.
    - The colour is the only mark the module makes of the fastest lap. A template wanting a second cue that survives a colour of poor contrast - a plate behind the field, a weight, a legend - draws it as static chrome of its own, and marks whatever it draws behind the field of a row with the class "fastest-lap-background", which is the ground the contrast of the colour is measured against. No row is recoloured where the session has no fastest lap. The holder is the driver the results module names (its specification, "Results"), so it stands whether the points configuration confers no fastest-lap points for that session, the holder finished outside the position limit that configuration sets, or the holder did not finish; a driver who was disqualified or did not start is passed over for the next fastest.
- The name of a driver shall be resolved as the conventions above require of the name of a person.
- The flag image of a driver shall be searched for as it is for the lineup graphic. Where the nationality is absent the field shall be removed and a non-fatal error reported; where one is recorded, its image is resolved as the conventions above require.
- The tyre image of a qualifying entry shall be searched for in the configured tyre directory under a filename equal to the tyre compound recorded for the entry, normalized as the conventions above require, so that "Soft" yields soft. Where no tyre is recorded for the entry the fallback of the tyre directory shall be drawn upon the field and no error reported, a tyre being a value the submission of a session need not carry and the fallback standing for that absence rather than for a file that should have existed. Where the tyre directory holds no fallback the field shall be removed instead, and still no error reported. Where a tyre is recorded, its image is resolved as the conventions above require.
- The five compounds are a closed set the module itself defines and no league chooses, so the module shall ship a file for every one of them — "soft.svg", "medium.svg", "hard.svg", "intermediate.svg" and "wet.svg" — in the packaged tyre directory, beside the fallback of that directory, as it ships one for each type of weather. A league draws every qualifying graphic without authoring an icon, and a league pointing the directory elsewhere still draws the packaged directory's own matching icon for a compound missing from it, as the conventions above require of a closed-set class.
- The results of a session record the team of the division an entry drove for. The name to be placed, and the name to be normalized to search for the team image, shall be that team's name. Normalization is that defined in the conventions above.
- The team of an entry is the team its driver drove for in that session, which for a reserve driver standing in for another is the team whose car they drove and never the reserve team. A results graphic has no reserve block.
- The session name is "Sprint Qualifying", "Sprint Race", "Feature Qualifying" or "Feature Race" for a round of the sprint format, and "Qualifying" or "Race" for a round of any other.
- The lifecycle label is "Provisional Results", "Post-Race Penalty Results" or "Final Results" according to the stage the round's results have reached, and is the same text the textual table carries as its label.

### Handling of mismatches between session and template
- The number of entries of a session is not known when the template is authored. Divergences between the two are treated as follows:
    - rows declared in excess of the entries of the session shall have their "row_<x>_group" field removed in its entirety, taking every other field of the row with it, and no error reported;
    - entries in excess of the rows the template declares are a fatal error, naming the drivers that would have been dropped.
- Each of the following is likewise a fatal error, naming what was found to be at fault:
    - a mandatory field of the graphic that the template does not hold;
    - a template declaring no row at all;
    - a field of the row catalogue of the other kind of session;
    - a mandatory field whose value cannot be determined at generation.
- A flag image is resolved as the conventions above require. As the acceptance of a nationality may be switched off entirely via "images config nationality-toggle", a graphic with no flags at all is a legitimate outcome and no error whatsoever.
- A tyre image is resolved in the same manner. As a tyre need not be recorded against an entry at all, a qualifying graphic every row of which carries the fallback of the tyre directory is likewise a legitimate outcome and no error.
- The fields that do not depend on the entries of a session are verified at every moment the template is verified, a mandatory one that is absent being a fatal error. The fields that do depend on them cannot be verified against a classification when the template is configured or at placements review; at those moments it shall be verified only that the template declares at least one row, numbered continuously from 1, and holding every mandatory field of a row. At generation they are verified against the session being drawn.

### Generation and posting
- Once the results of a session are to be posted and the "results" toggle of "images config toggle" is enabled, the image shall be generated following the rules above via modification of the SVG file, which shall then be converted to PNG and posted as the attachment of a message carrying no text. The heading and the lifecycle label of that session are posted only by the textual table, where a fallback to it is met.
- **A league shall be told what that costs**, for the results, the standings and the attendance sheet alike. A message carrying no text cannot be found by a search of the text of a channel, so a manager looking for one round's table has the filename of the attachment to go on and nothing besides. The filename names the season, the division and the round as the conventions above require of every generated image. A league to whom a searchable table matters more than a drawn one shall disable the toggle and be given the table in words.
- The image shall be generated anew, and the post replaced, on every occasion on which the textual table is currently reposted: upon the results of a session being first posted as provisional, upon the penalty phase being closed, upon the appeal phase being closed, upon the results of a round being resynchronised by command, upon an amendment to a session being approved, and upon a change to the points configuration of a season causing the round to be recalculated.
- An attachment cannot be introduced into a message already posted. Wherever the textual flow edits a results message in place, the image flow shall instead delete it and post a new one, persisting the ID of the new message in the place of the old. The previous message shall only be deleted once the message replacing it has been produced successfully, be it the image or, in the case of a fallback, the textual table.
- A session recorded as cancelled shall keep its textual notice, the "results" toggle notwithstanding.
- The results graphic replaces the textual table in the results channel configured for the division and there alone. The channel opened for the submission of a round's results shall remain textual in its entirety.
- The standings posted alongside the results of a round are governed by the standings section below, not by this one. The failure of one shall not prevent the other.
- Non-fatal errors gathered during generation shall be reported in the logging channel of the server, naming the season, the division, the round and the session they pertain to, and never in the results channel of a division. Where the generation was triggered by a command, they shall additionally be reported alongside its output.
- Should a fatal error be met at any step of the generation or posting of the results of a session, the fallback behavior defined in the configuration section shall apply and the results of that session be posted in the traditional textual manner instead. The fallback applies to a posting no command triggered; where a command did, that command shall be rejected as the conventions above require and nothing posted in consequence of it. The error shall be reported in the logging channel and, where a command triggered the generation, to the user who invoked it. The failure of one session shall not prevent the other sessions of the round, nor the sessions of the other divisions, from being generated and posted as images.
    - Where the posting of a generated image fails for a reason of the Discord service rather than of the generation, the textual table shall be posted in its place in the same try, and the logging channel shall record that the picture was refused, with the service's reason, and that it is to be posted again with the command that posts the table.
    - The "images test results" command is the one exception, having no textual counterpart to fall back to. A fatal error met by it shall be reported to the league manager who invoked it and no image posted.

### Test data
- The "images test results" command shall generate one image for each session the round named is run over, drawn from the qualifying template for a qualifying session and from the race template for a race, each drawn for the division and round named and each labelled "Final Results".
- The entries fabricated shall be the drivers seated on the teams the division fields, each placed exactly once, and shall carry times, gaps, intervals and positions consistent with one another, so that a manager judges the drawing and not an evident nonsense.
    - The drivers of the reserve team are not entries of a classification. A reserve stands in for an absent driver and adds no car to the grid; drawing them alongside would state a field larger than the division runs, and would overflow a template authored for the field it does run.
- The entries of the qualifying image shall include, insofar as the number of rows declared allows:
    - the first-placed driver, whose gap field is empty;
    - every other driver who set a time 0.4 seconds further behind the first-placed driver than the driver ahead, so that the gap of the second-placed driver is less than a second;
    - the second-placed driver with no tyre recorded, and the rest dealt the compounds in turn;
    - a driver who did not start and so set no time, from a field of four;
    - a driver disqualified, placed last, from a field of five;
    - a driver sanctioned by neither phase, whose two sanction fields both carry a dash;
    - the points of every entry, which are those the results module's rule confers on it: none to a driver who did not start or was disqualified, nor to a driver from fourth place down.
- The entries of the race image shall include, insofar as the number of rows declared allows:
    - the first-placed driver, carrying a total race time of more than an hour;
    - every other finisher on the lead lap with an interval 1.8 seconds longer than the driver ahead, counted on the total time with the in-game penalty already added, so that the intervals grow down the classification;
    - a driver a lap behind, standing behind every finisher on the lead lap, from a field of four;
    - a driver who did not finish, from a field of five, and a driver disqualified, placed last, from a field of six;
    - the third-placed driver carrying a time penalty of five seconds applied by the game, and the rest none;
    - a driver sanctioned by neither phase, whose two sanction fields both carry a dash;
    - the holder of the fastest-lap bonus, who shall be the second-placed driver;
    - the points of every entry, which are those the results module's rule confers on it, the fastest-lap bonus included in the holder's: none to a driver disqualified, and none for its place to a driver who did not finish, whatever the place they stand in, nor to a driver from fourteenth place down.
- The cases listed above shall be drawn insofar as the driver count of the division named allows. A division of few drivers reaches fewer of them, and none is fabricated into existence to reach one.
- Should the division named hold no team beyond the reserve team, the command shall be rejected with a clear error.

## Standings image generation
- A standings graphic represents the classification of one championship of one division after one round. Two graphics are generated per round: one for the driver championship and one for the constructor championship.
- Nothing is computed for the graphic, and no command produces standings that exist only as an image. The ranking, the position and the points are those the textual standings show.
- The graphic adds to the textual standings the flag of each driver, the badge of each team, and the columns declared optional below. It carries no Discord mention; the name of the driver and the name of the team stand in its place.
- Two templates serve the two championships. Their fields are addressed by the ordinal of the row, as the results graphic's are.
- The post carries no message text. The heading and the lifecycle label belong to the textual standings and appear only where a fallback to them is met.
- For generation of a driver standings graphic, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - classification_label - Mandatory - Field on which the occasion of the season the standings stand at is placed as text: "Opening Classification" where the season's placements have been confirmed, "After Round <n>" where it stands after a round, "Final Classification" where the season has completed
    - race_name - Optional - Field on which the grand prix name of that round is placed as text, read from the track object definition, and which shall be emptied where the standings stand at a season boundary
    - result_status - Mandatory - Field on which the lifecycle label of the results of that round is placed as text, and which shall be emptied where the season's placements have been confirmed and no session has been run
    - For each row of ordinal <x>:
        - row_<x>_group - Mandatory - Field acting as a container for every other field of the row, which shall be removed in its entirety when the championship holds no driver of that ordinal
        - row_<x>_position - Mandatory - Field on which the standing position of the driver is placed as text
        - row_<x>_driver_name - Mandatory - Field on which the name of the driver is placed as text
        - row_<x>_driver_flag - Optional - Field on which an image representing the nationality of the driver will be placed, searched for in the directory configured via "images config flag-directory"
        - row_<x>_team_name - Mandatory - Field on which the name of the team of the driver is placed as text, "Unseated" where the driver holds no seat in the division
        - row_<x>_team_image - Mandatory - Field on which an image representing that team (e.g. logo, badge, car) will be placed, searched for in the directory configured via "images config team-image-directory"; for a driver holding no seat the fallback of that directory is drawn, and no error is reported of it
        - row_<x>_points - Mandatory - Field on which the total points accrued by the driver are placed as text
        - row_<x>_gap_to_leader - Optional - Field on which the points separating the driver from the first-placed driver are placed as text
        - row_<x>_previous_position - Optional - Field on which the standing position the driver held after the preceding round is placed as text
        - row_<x>_position_change_group - Optional - Field acting as a container for every other field of the position change, which shall be removed in its entirety when the position change of the driver cannot be determined
        - row_<x>_position_change - Optional - Field on which the number of positions the driver has gained or lost since the preceding round is placed as text, without sign
        - row_<x>_position_change_marker - Optional - Field on which an image marking the direction of the position change of the driver will be placed, searched for in the directory configured via "images config marker-directory"
    - The following further fields, by which the results obtained by the driver in each round of the division are displayed alongside the classification they produced. The whole of this catalogue is optional, a template declaring none of it drawing a classification alone:
        - For each round of ordinal <z>:
            - round_<z>_group - Optional - Field acting as a container for the heading of the round, which shall be removed in its entirety when the division holds no round of that ordinal. It contains the fields of the round named below and no field of any row: a result cell belongs to its row and to its round both, and a node of an SVG file has one parent
            - round_<z>_number - Mandatory - Field on which the human-readable number of the round is placed as text. A round a template draws shall always be identified by its number, the image below standing in addition to it and never in its place
            - round_<z>_flag - Optional - Field on which the flag of the country of the round will be placed, searched for in the directory configured via "images config flag-directory". A round drawn as a column heading carries no track map, at a size no circuit outline survives
            - round_<z>_horizontal_crop_point - Optional - Field whose X coordinate and width the image will be cut by if round number Z is the final one the division holds, as the horizontal crop above defines
            - round_<z>_cancelled - Optional - Field drawn over the heading of round number Z, standing for its cancellation, as the calendar's field of that name does. It carries no value: it shall be kept where the round is recorded as cancelled and removed otherwise, the heading's number and flag being filled as on any other round, and the cells of the round being emptied as on any round. A template declaring none draws a cancelled round's heading as any other. Decided 2026-12-08 (#814).
                - Where it is drawn shall be verified as the calendar's is, at the naming of the template and at every other moment a template is judged. The render neither moves, resizes nor restacks it, so its placement is the whole of whether it veils the heading.
                    - It shall be drawn after every other field of its round, and within "round_<z>_group" where the template declares one.
                    - It shall stand to the left of the horizontal crop point of its round, the grid being cut across it: an overlay at or to the right of that point is removed by the cut with the rounds the cut removes.
                    - Where it declares a box, every other drawn field of the heading of its round shall fall within that box. A field's declared position is what is judged, the round's group and its crop point being excluded. An overlay declaring no box shall not be measured against its round.
        - The graphic carries no grand prix name of any round of the grid. A round of the grid is identified by its number, and by its image where the template declares one.
        - For each row of ordinal <x> and each round of ordinal <z>:
            - row_<x>_round_<z>_group - Optional - Field acting as a container for every result cell of that round on that row, which shall be removed in its entirety when the division holds no round of that ordinal. Where the template declares no such group, every result cell bearing that ordinal shall be removed one by one instead
            - row_<x>_round_<z>_sprint_qualifying_result - Optional - Field on which the result obtained by the driver in the sprint qualifying session of that round is placed as text
            - row_<x>_round_<z>_sprint_race_result - Optional - Field on which the result obtained by the driver in the sprint race session of that round is placed as text
            - row_<x>_round_<z>_feature_qualifying_result - Optional - Field on which the result obtained by the driver in the feature qualifying session of that round is placed as text
            - row_<x>_round_<z>_feature_race_result - Optional - Field on which the result obtained by the driver in the feature race session of that round is placed as text
            - row_<x>_round_<z>_sprint_race_background - Optional - Field on which the mark of the highlight the sprint race result of that round earns will be placed, drawn beneath that result and searched for in the directory configured via "images config marker-directory"
            - row_<x>_round_<z>_sprint_race_fastest_lap - Optional - Field on which the mark of the fastest lap will be placed where that result holds it, drawn above the background named above and searched for in the same directory
            - row_<x>_round_<z>_feature_race_background - Optional - Field on which the mark of the highlight the feature race result of that round earns will be placed, drawn beneath that result and searched for in the same directory
            - row_<x>_round_<z>_feature_race_fastest_lap - Optional - Field on which the mark of the fastest lap will be placed where that result holds it, drawn above the background named above and searched for in the same directory
            - row_<x>_round_<z>_sprint_qualifying_mark and row_<x>_round_<z>_feature_qualifying_mark - Optional - Fields on which the mark of the highlight the qualifying result of that round earns will be placed, drawn over the race cell of that session and searched for in the same directory
- For generation of a constructor standings graphic, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - classification_label - Mandatory - Field on which the occasion of the season the standings stand at is placed as text: "Opening Classification" where the season's placements have been confirmed, "After Round <n>" where it stands after a round, "Final Classification" where the season has completed
    - race_name - Optional - Field on which the grand prix name of that round is placed as text, read from the track object definition, and which shall be emptied where the standings stand at a season boundary
    - result_status - Mandatory - Field on which the lifecycle label of the results of that round is placed as text, and which shall be emptied where the season's placements have been confirmed and no session has been run
    - For each row of ordinal <x>:
        - row_<x>_group - Mandatory - Field acting as a container for every other field of the row, which shall be removed in its entirety when the championship holds no team of that ordinal
        - row_<x>_position - Mandatory - Field on which the standing position of the team is placed as text
        - row_<x>_team_name - Mandatory - Field on which the name of the team is placed as text
        - row_<x>_team_image - Mandatory - Field on which an image representing the team (e.g. logo, badge, car) will be placed, searched for in the directory configured via "images config team-image-directory"
        - row_<x>_points - Mandatory - Field on which the total points accrued by the team are placed as text
        - row_<x>_gap_to_leader - Optional - Field on which the points separating the team from the first-placed team are placed as text
        - row_<x>_previous_position - Optional - Field on which the standing position the team held after the preceding round is placed as text
        - row_<x>_position_change_group - Optional - Field acting as a container for every other field of the position change, which shall be removed in its entirety when the position change of the team cannot be determined
        - row_<x>_position_change - Optional - Field on which the number of positions the team has gained or lost since the preceding round is placed as text, without sign
        - row_<x>_position_change_marker - Optional - Field on which an image marking the direction of the position change of the team will be placed, searched for in the directory configured via "images config marker-directory"
    - The following further fields, by which the results obtained in each round of the division by each driver who drove the team's cars are displayed alongside the classification they produced. The whole of this catalogue is optional, a template declaring none of it drawing a classification alone:
        - For each round of ordinal <z>:
            - round_<z>_group - Optional - Field acting as a container for the heading of the round, which shall be removed in its entirety when the division holds no round of that ordinal. It contains the fields of the round named below and no field of any row, for the reason given on the drivers graphic
            - round_<z>_number - Mandatory - Field on which the human-readable number of the round is placed as text. A round a template draws shall always be identified by its number, the image below standing in addition to it and never in its place
            - round_<z>_flag - Optional - Field on which the flag of the country of the round will be placed, searched for in the directory configured via "images config flag-directory". A round drawn as a column heading carries no track map, at a size no circuit outline survives
            - round_<z>_horizontal_crop_point - Optional - Field whose X coordinate and width the image will be cut by if round number Z is the final one the division holds, as the horizontal crop above defines
            - round_<z>_cancelled - Optional - Field drawn over the heading of round number Z, standing for its cancellation, kept and placed as on the drivers graphic. Decided 2026-12-08 (#814).
        - The graphic carries no grand prix name of any round of the grid, as the drivers graphic carries none.
        - For each row of ordinal <x>, each round of ordinal <z> and each car of ordinal <w>:
            - row_<x>_round_<z>_driver_<w>_group - Optional - Field acting as a container for every other field bearing that ordinal, which shall be removed in its entirety when no driver drove that car of the team in that round, and when the division holds no round of that ordinal
            - row_<x>_round_<z>_driver_<w>_name - Optional - Field on which the name of the driver who drove that car of the team in that round is placed as text. It is the only field of either graphic that names who drove a car in a round: a template declining it draws that the car ran and what it scored, and not that a reserve stood in for the driver seated on it. A name is a Discord display name of no length the league controls, and the room it asks for is charged once per round drawn
            - row_<x>_round_<z>_driver_<w>_sprint_qualifying_result - Optional - Field on which the result obtained by that driver in the sprint qualifying session of that round is placed as text
            - row_<x>_round_<z>_driver_<w>_sprint_race_result - Optional - Field on which the result obtained by that driver in the sprint race session of that round is placed as text
            - row_<x>_round_<z>_driver_<w>_feature_qualifying_result - Optional - Field on which the result obtained by that driver in the feature qualifying session of that round is placed as text
            - row_<x>_round_<z>_driver_<w>_feature_race_result - Optional - Field on which the result obtained by that driver in the feature race session of that round is placed as text
            - row_<x>_round_<z>_driver_<w>_sprint_race_background, row_<x>_round_<z>_driver_<w>_sprint_race_fastest_lap, row_<x>_round_<z>_driver_<w>_feature_race_background and row_<x>_round_<z>_driver_<w>_feature_race_fastest_lap - Optional - Fields on which the marks of the highlights that session's result earns will be placed, drawn as they are on the driver standings graphic and governed by the same rules
            - row_<x>_round_<z>_driver_<w>_sprint_qualifying_mark and row_<x>_round_<z>_driver_<w>_feature_qualifying_mark - Optional - Fields on which the marks of the highlights that car's qualifying result earns will be placed, drawn as they are on the driver standings graphic and governed by the same rules
- The constructor standings graphic has no field carrying the nationality of a driver, and none carrying the result of a team in a session.
- <w> is a value between 1 and the number of seats configured for the team of the row.
- <x> is the ordinal of the row counted from the top of the classification drawn, beginning at 1 and running without a gap. It is ordinarily the standing position recorded for the entry placed on it, but it is not that position and shall not be drawn in its place: the "row_<x>_position" field carries the position the standings recorded, read from the record and not from the ordinal.
    - The two part company where an entry the standings hold is not drawn. A reserve driver who took part in a race holds a standing position whether or not "results reserves toggle" is on, and is drawn only where it is; with the toggle off the recorded positions of the entries below them keep the gap the reserve left, so a classification drawn on three rows may carry the positions 1, 2 and 4. The textual standings show that same gap, and a graphic drawing 1, 2 and 3 beside a table showing 1, 2 and 4 would be a second rendering of one value.
- <z> is a value between 1 and the total number of rounds scheduled for the division.
- The rows a template declares shall be numbered continuously from 1, and so shall the rounds and the cars of a round. A gap in any of the three numberings is a fatal error.
- The graphic carries no image of the track, no date of any round, no name of a points configuration, and no result of any session beyond those of the fields above.

### Resolution of the data to be placed
- The graphic re-presents the values the textual standings show and never derives them by rules of its own, save for the gap to the leader, the previous position and the position change. The textual standings carry a position, a name and a points total and nothing besides; those three columns have no counterpart there and are worked out at generation, from the totals of the classification drawn and from the standings of the round preceding it, as stated below.
- The position and the points are those recorded in the standings of the round for which the graphic is drawn. Entries level on points are separated by the countback; two entries never share a position.
- The composition of the driver classification is that of the textual driver standings: every non-reserve driver of the division is drawn, at zero points as at any other, and a reserve driver is drawn only where "results reserves toggle" is on and the driver holds points or has taken part in a race.
- The composition of the constructor classification is that of the textual team standings: every non-reserve team of the division is drawn, at zero points as at any other.
- The name of a driver shall be resolved as the conventions above require of the name of a person.
- The flag image of a driver shall be searched for as it is for the lineup graphic. Where the nationality is absent the field shall be removed and a non-fatal error reported; where one is recorded, its image is resolved as the conventions above require.
- The image of a round shall be searched for as it is for the calendar graphic, the number of the round standing for the field in any error reported.
- The team of a row of the drivers graphic is the team of the division seating the driver at the moment of generation, which for a reserve driver is the reserve team. It is not the team whose car the driver drove in any single round.
- The name to be placed for a constructor, and the name to be normalized to search for its team image, shall be resolved as the conventions above require of the name of a team, the team being that which the standings record of the constructor carries.
- The gap to the leader is the points of the first-placed entry less those of the entry, rendered prefixed with a minus sign, and is empty for the first-placed entry and for any entry level on points with it. The first entry drawn shall have no gap, even where a reserve hidden from the drivers' standings leads.
- The previous position and the position change are read against the standings of the round preceding the one drawn, the change being the number of positions separating the two, placed without a sign and "0" where the entry has neither gained nor lost.
- The round preceding the one drawn is the most recent round of the division that holds standings. A round recorded as cancelled, and a round yet to be run, hold none and are stepped over, so that one cancelled round does not empty the column for every entry of the graphic drawn after it.
- The marker image of the position change shall be searched for in the configured marker directory under a filename equal to the direction of that change: "position_change_gained" where the entry stands higher than it did after the preceding round, "position_change_lost" where it stands lower, and "position_change_none" where it stands where it stood, and resolved as the conventions above require.
- The position change cannot be determined for the graphic of the first round of a division, nor for an entry the standings of the preceding round do not hold. In either case the "row_<x>_position_change_group" field shall be removed in its entirety; where the template declares no such group, the number shall be emptied and the marker removed. The previous position field is emptied in the same two cases.
- A result cell of either graphic carries the finishing position recorded in that session of that round for the driver the cell stands for, or "DNF", "DNS" or "DSQ" where that is the outcome recorded for them. A driver dropped to the bottom of a session by a disqualification carries "DSQ" and not the position that drop gave them.
    - The module places one cell per session, and a template drawing the cells of two sessions together in the room of one - a race result with its qualifying result raised beside it, or any other such pairing - is making an arrangement of its own and shall size it for the widest pair it may be asked to carry, which is an outcome beside an outcome. A pair drawn in less room than that overruns the cell beside it, which no check of the template can detect and which the graphic reports in no way.
- A result cell is emptied where the round holds no session of that type, where the round is yet to be run or comes after the round the graphic stands after, where the round is recorded as cancelled, or where the driver the cell stands for took no part in that session. A graphic drawn again for an earlier round therefore shows nothing of a round run since, its grid standing where its totals do.
- The rounds displayed are every round the division holds, and not only those already run. A round yet to be run keeps its group and is headed as any other, every result cell bearing its ordinal being emptied, so that the graphic shows the season entire and what remains of it. A round recorded as cancelled is treated the same way, its cells emptied, and is headed as any other and keeps its "round_<z>_cancelled" field where the template declares one. A graphic shows a round's cancellation as it stands when the graphic is drawn, a round cancelled since the round a graphic stands after included.
- The cells of a round of the constructors graphic stand for the cars of the team one by one, and are resolved against that round alone. They are resolved for a round that has been run and is no later than the round the graphic stands after; the cars of a round yet to be run, coming after that round or recorded as cancelled keep their groups and carry emptied cells:
    - the drivers who drove the cars of a team in a round are those whose result in a session of that round records that team;
    - a driver seated in the team is placed on the car of the ordinal of the seat they occupy in it, and a seated driver who drove no session of the round leaves that car free;
    - a driver not seated in the team is placed on the lowest-numbered car left free in that round;
    - a driver is never placed on two cars, nor on the cars of two teams, the results module constraining a driver to one team for the whole of a round;
    - the name placed on a car is that of the driver who drove it in that round, resolved as it is for the lineup graphic;
    - a car that no driver drove in a round has its "row_<x>_round_<z>_driver_<w>_group" field removed in its entirety; where the template declares no such group, the name and the result cells of that car are emptied.
- Where a value does not apply, the text of the corresponding field shall be emptied rather than filled with a dash.

### The highlighting of a result cell
- A result cell of a race session may be marked out by an image drawn beneath it, so that a league reading either standings graphic sees at a glance where the podiums, the points finishes and the fastest laps of the season fell. The whole of this is optional: a template declaring no highlight field is drawn exactly as a template that has none.
- A cell is drawn over three fields, each carrying an image independently of the others:
    - a background, carrying the mark of the highest highlight the race result earns;
    - a fastest lap layer, carrying the mark of the fastest lap where that result holds it;
    - a qualifying layer, carrying the mark of the highest highlight the qualifying result of that session earns.
- The three stand together and none stands in place of another, so that a race won from the front of the grid with the fastest lap is marked as all three.
- The marks are images of a single asset class, resolved as every other image of the module is. The class is a closed set of nine data, which are the whole of the vocabulary either graphic may ask for: "race_p1", "race_p2", "race_p3", "race_points" and "race_fastest_lap" for a race result, and "qualifying_p1", "qualifying_p2", "qualifying_p3" and "qualifying_points" for a qualifying one.
- Every datum of the marker class shall name the vocabulary it belongs to, one directory holding the marks of a standings result, the marks of an attendance total and the markers of a change of standing position alike. A datum whose name states only its value is ambiguous across the three.
    - A qualifying result earns the same four kinds a race result earns and takes a different image for each, so that the two may be told apart where both are drawn upon one cell.
    - A sprint session and a feature session are marked alike. Neither the class nor the datum records which of the two a cell belongs to.
- A result earns a background as follows, the first that applies being the one taken:
    - the result finished first, second or third in that session, each place taking a mark of its own;
    - the result was awarded points in that session under the points configuration used for it;
    - otherwise the result earns no background.
- A result earns the fastest lap layer where it was awarded the fastest-lap bonus of that session. A league whose points configuration awards no fastest-lap bonus for a session, or whose driver finished outside the position limit configured for it, marks no cell of that session.
- A result that was not classified earns no background, whatever position is recorded against it. A driver disqualified from first place is drawn as "DSQ" and shall not be marked as a winner.
- A qualifying result earns its layer by the same rules, and never the fastest lap layer, which is a matter of a race session alone.
- The qualifying layer of a session is drawn upon the cell of that session's **race** result, the raised qualifying figure sharing one run of text with the race result and having no position of its own.
- A highlight field a result earns nothing for shall be left as the template drew it, and neither filled nor removed. It carries no reference to a file and draws nothing.
- The class being closed, a league that supplies no file for a datum is given the module's own, and cannot suppress a mark by withholding one. A league that would not have a mark drawn shall supply a transparent image under that datum's name; a league that would have none of them drawn declines the fields in its template.
- The slots of this class stretch to the field they fill and are not fitted within it, the class carrying no fixed aspect. A template may therefore draw a cell of one shape where another draws a cell of another. The class is the only one whose slots may declare that they stretch.
- Where a background is drawn, the colour of the result itself may be set with it, so that a value stays legible upon the background beneath it. That colour is named by the template, the background being an image that cannot supply it.
- **The colour of a result follows the background of its cell and nothing else.** Neither the fastest lap layer nor the qualifying layer shall set it. Each occupies a corner of the cell while the result is drawn inboard of them, over the background, so the background is the only thing the result is read against.
    - Where the template draws a qualifying result raised beside the race result, the raised figure stands upon the background of the race cell and its colour shall be set with that background for the same reason. That colour states nothing of the qualifying result.

### Handling of mismatches between standings and template
- Divergences between the entries of a classification and the rows a template declares are treated as follows:
    - rows declared in excess of the entries of the classification shall have their "row_<x>_group" field removed in its entirety, taking every other field of the row with it, and no error reported;
    - entries in excess of the rows the template declares are a fatal error, naming the drivers or the teams that would have been dropped.
- The rounds a template declares are treated as follows:
    - rounds declared in excess of the rounds of the division shall have their "round_<z>_group" field removed in its entirety, together with the "row_<x>_round_<z>_group" field of every row and, on the constructors graphic, the "row_<x>_round_<z>_driver_<w>_group" field of every car of every row, and no error reported. Where the template declares no group for an ordinal, every field bearing it shall be removed one by one instead;
    - rounds of the division in excess of those the template declares are a fatal error, naming them. A results grid is for a calendar of roughly a dozen rounds, and a season outgrowing the template drawn for it is carried by a template redrawn to hold it.
- The cars a round of the constructors graphic declares are treated as follows:
    - cars declared in excess of the seats configured for the team of the row shall have their "row_<x>_round_<z>_driver_<w>_group" field removed in its entirety, and no error reported. Where the template declares no such group, every field bearing that ordinal shall be removed one by one instead;
    - drivers who drove the cars of a team in a round in excess of the cars the template declares for it are a fatal error, naming them and the round.
- Each of the following is likewise a fatal error, naming what was found to be at fault:
    - a mandatory field of the graphic that the template does not hold;
    - a template declaring no row at all;
    - a gap in the numbering of the rows, in the numbering of the rounds, or in the numbering of the cars of a round;
    - a field of the row catalogue of the other championship;
    - a mandatory field whose value cannot be determined at generation.
- A flag image is resolved as the conventions above require. As the acceptance of a nationality may be switched off entirely via "images config nationality-toggle", a graphic with no flags at all is a legitimate outcome and no error whatsoever.
- The fields that do not depend on the entries of a classification are verified at every moment the template is verified, a mandatory one that is absent being a fatal error. The fields that do depend on them cannot be verified against a classification when the template is configured or at placements review; at those moments it shall be verified only that the template declares at least one row, numbered continuously from 1 and holding every mandatory field of a row, that the rounds it declares, if any, are numbered continuously from 1 and each hold the field carrying its number, and that the cars each round declares, if any, are numbered continuously from 1. At generation they are verified against the classification being drawn.
- The number of rows a template declares is a ceiling upon the classification it can draw, and a division may field more teams, and more seats within them, than the template draws rows for, so a driver classification may grow past it as drivers are assigned. The drivers of the reserve team are no part of that classification, as stated above: seating a reserve grows it not at all, and is therefore never measured against this ceiling nor refused by it. It is verified against that ceiling at the moments the module is in a position to do so, and the input that would carry it past is rejected there rather than at generation:
    - at placements review, against the number of drivers each division of the season would place in its classification, a divergence being a failure of validation naming the division;
    - upon a command assigning a driver to a division, where that assignment would carry the classification of the division past the rows the configured drivers template declares, the command being rejected and the assignment not applied.
- The constructors template is bounded the same way, by the number of teams a division fields, the reserve team not being one of them. No assignment of a driver adds a team, so that ceiling is verified at placements review alone.
- The round columns of both templates are verified at placements review against the longest calendar the season holds, a divergence being reported as the row ceilings are.
- Every such report shall name the drivers template and the constructors template separately and never as one pair. They are two files, and a manager told only that "the standings template" is too small cannot know which to enlarge.

### Generation and posting
- Once the standings of a round are to be posted and the "standings" toggle of "images config toggle" is enabled, both graphics shall be generated following the rules above via modification of the SVG files, which shall then be converted to PNG and posted to the standings channel of the division as two messages: the driver standings first and the constructor standings after. Each message carries its graphic as an attachment and no message text; the heading and the lifecycle label are posted only by the textual standings, where a fallback to them is met.
- The ID of each of the two messages shall be persisted. The standings message ID is at present a single column of the driver standings snapshot, set upon the row of the top-ranked driver, the textual flow posting one message carrying both championships. A second column shall be added beside it, so that the two graphics may be deleted and replaced independently of one another. It is the only part of this section reaching outside the image module.
- Wherever the textual flow edits the standings message in place, the image flow shall instead delete it and post the new ones, persisting their IDs in the place of the old. The previous message shall only be deleted once the messages replacing it have been produced successfully, be it the graphics or, in the case of a fallback, the textual standings. Each deletion of a replaced message is a job of its own on the change queue, after the post of the new one: one Discord refuses stops the queue and is tried again, the replaced message standing meanwhile, and one a league admin discards is named, the message left for deletion by hand. Decided 2026-10-13.
- The graphics shall be generated anew, and the posts replaced, on every occasion on which the textual standings are currently reposted: upon the results of a round being first posted as provisional, upon the penalty phase being closed, upon the appeal phase being closed, upon the standings of a division being resynchronised by command, upon an amendment to a session being approved, upon a change to the points configuration of a season causing rounds to be recalculated, and upon that recalculation cascading to every round following the one modified.
- The standings of a round recorded as cancelled shall not be posted, the "standings" toggle notwithstanding.
- The standings shall also be posted again upon a round of the division being cancelled, by itself, with its division or with its season, and upon a round ending cancelled for every session of it being not held: the latest round of the division raced is drawn again, where its standings were posted, with every round recorded as cancelled shown cancelled, and posted in the place of its earlier posts, which are deleted once the new are posted. A division whose latest raced round's standings were not posted is left alone, its earlier post standing. A division with no round raced has its opening classification drawn again instead, where one stands, with every round recorded as cancelled shown cancelled, and posted in the place of its earlier posts, which are deleted once the new are posted (decided 2026-12-25, #930). A cancellation is not a posting the command asked for, nor one the "standings" toggle may withhold: the toggle decides whether the repost is a picture or the textual standings, as it does for any other, and a graphic that cannot be drawn then falls back to the textual standings. A repost a league admin discards is named, with the earlier post standing. Decided 2026-12-08 (#814).
- The standings of a division shall additionally be posted on the two occasions that bracket a season, in the same channel and drawn from the same two templates:
    - Upon the season's placements being first confirmed, an opening classification shall be posted, holding every driver and every team of the division upon nought points and the calendar of the division with no cell filled. Its heading names the occasion and not a round.
        - The order of the opening classification shall be alphabetical by the name of the team, and alphabetical by the name of the driver within a team. Nothing has been scored, so the countback of the standings separates nobody and the order is stated rather than derived.
        - The constructor standings shall be ordered alphabetically by the name of the team.
    - Upon the season completing, a final classification shall be posted, holding the classification of the last round of the division for which results were posted. A division which ran no round publishes none, and neither does a division that was cancelled (decided 2026-10-09).
- Neither the opening nor the final classification carries message text. The occasion is drawn upon the graphic, as it is upon the standings of a round, which carry no message text either. Where a fallback to the textual standings is met, the phrase naming the occasion shall head it, a table carrying no heading naming nothing.
- Neither the opening nor the final classification stands after a round: both are posted beside the standings of the rounds, and their message IDs are recorded against the division. Neither replaces a message or is reposted, save that the opening classification is posted again in the place of the earlier one upon a cancellation in a division with no round raced, as above (decided 2026-12-25, #930). Where the standings channel keeps only the latest, the first round's standings replace the opening classification, as the results specification sets out.
- The failure of either to generate or to post shall never prevent a season's placements from being confirmed nor the season from completing, and the failure of one division shall not prevent the others. Upon confirmation the posting of each division's opening classification shall be a job on the change queue: one whose text Discord refuses stops the queue until it is retried, and once a league admin discards it the confirmation names it. Upon the season completing, the posting of each division's final classification shall be a job in the same way, and once discarded the completion names it (decided 2026-10-09).
- The standings graphics replace the textual standings in the standings channel configured for the division and there alone.
- The results posted alongside the standings of a round are governed by the results section above, not by this one. The failure of one shall not prevent the other.
- The failure of one championship shall not prevent the other. Where one of the two falls back, its textual message shall carry the section of that championship alone, and the other shall be posted as a graphic.
- Non-fatal errors gathered during generation shall be reported in the logging channel of the server, naming the season, the division, the round and the championship they pertain to, and never in the standings channel of a division. Where the generation was triggered by a command, they shall additionally be reported alongside its output.
- Should a fatal error be met at any step of the generation or posting of the standings of a championship, the fallback behavior defined in the configuration section shall apply and the standings of that championship be posted in the traditional textual manner instead. The fallback applies to a posting no command triggered; where a command did, that command shall be rejected as the conventions above require and nothing posted in consequence of it. The error shall be reported in the logging channel and, where a command triggered the generation, to the user who invoked it. The failure of one division shall not prevent the others from being generated and posted as images.
    - Where the posting of a generated image fails for a reason of the Discord service rather than of the generation, the textual standings shall be posted in their place in the same try, and the logging channel shall record that the picture was refused, with the service's reason, and that it is to be posted again with the command that posts the standings.
    - The opening and the final classification are no exception: a graphic of either that Discord refuses shall be replaced by the textual standings in the same try, the logging channel recording the refusal and the service's reason as it does for the standings of a round. It is the text Discord refuses, not the picture, that stops the change queue, its job being tried again as text. Decided 2026-10-13.
    - The "images test standings" command is the one exception. A fatal error met by it shall be reported to the league manager who invoked it and no image posted.

### Test data
- The "images test standings" command shall generate two images, one from the drivers template and one from the constructors template, both drawn for the division named and both labelled "Final Results".
- The standings drawn shall be those standing after the round named, the grid holding the calendar the division actually configures, so that the rendering of a round yet to be run may be evaluated alongside those already run and the grid drawn at the width the league would see.
- Results shall be fabricated for every round of that calendar up to and including the round named, and for none after it, and for none of a round recorded as cancelled, which is drawn cancelled with its heading keeping its "round_<z>_cancelled" field and nothing fabricated under it. Decided 2026-12-08 (#814).
- The results fabricated for a round shall classify the field in an order of that round's own, no two rounds of the grid classifying it alike, so that the grid drawn carries the variety a season produces rather than the same classification repeated across it. The round which the fastest lap falls to shall vary likewise, and shall fall to the winner of a round and to a driver outside the podium alike, so that every ground the fastest lap may be drawn upon can be evaluated. It shall never fall to a driver disqualified: where it would, it falls to the driver just above.
    - The orders shall be derived from the round and the session and never drawn at random, a preview being required to draw the same picture on every invocation so that two renderings of one round may be compared against each other.
- The entries fabricated shall be the drivers of the division named and the teams they are seated upon.
- The entries of the drivers image shall include, insofar as the number of rows declared allows:
    - the first-placed driver, whose gap field is empty;
    - two drivers level on points, separated by the countback;
    - a driver conferred no points at all;
    - a driver of the reserve team;
        - The reserve shall have results in one round only, the round in which they stand in for a driver, which is the latest round run. Where they can stand in for nobody, fewer than two teams other than the reserve team seating a driver, or where no round has been run, they shall not be drawn. Decided 2026-12-23 (#911).
        - Where the only drivers seated in the division are reserves, every one of them shall be listed, with points and no result in any round. Decided 2026-12-23 (#911).
    - a driver who took no part in one of the rounds run;
    - a driver who did not finish a session, one who did not start one, and one disqualified from one;
    - a driver who gained positions since the preceding round, one who lost them, and one holding the position they held, so that each of the three marker images may be evaluated;
    - a driver whom the standings of the preceding round do not hold;
    - a driver holding no seat in the division, drawn as Unseated beside the fallback of the team class, where the division races at least three drivers. It is the racing driver on the fewest points above nought, other than the leader, whom no other driver is level with, so that the row neither leads nor stands on a tie or a nought; where no driver qualifies none is drawn, so a small division whose only such driver is the leader shows no unseated row.
- The entries of the constructors image shall include, insofar as the number of rows declared allows:
    - the first-placed team, whose gap field is empty;
    - two teams level on points, separated by the countback;
    - a team conferred no points at all;
    - a team conferred no points in one of the rounds run;
    - a team that gained positions since the preceding round, one that lost them, and one holding the position it held;
    - a team one of whose cars was driven in one round by a reserve standing in for the driver seated on it, so that the placing of a driver not seated in the team may be evaluated;
    - a team one of whose cars no driver drove in one round, so that the removal of the car may be evaluated.
- The cases listed above shall be drawn insofar as the driver count, the team count and the round count of the division named allow. None is fabricated into existence to reach one.
- Should the division named hold no team beyond the reserve team, the command shall be rejected with a clear error, as there is no classification to be drawn.

## Attendance image generation
- Two graphics serve the attendance module, and two templates draw them.
    - An attendance sheet graphic represents the attendance record of one division as it stands after one round. One graphic shall be generated per division and per posting, and shall replace the textual sheet.
    - A check-in graphic represents the call to check in for one single round of one division. One graphic shall be generated per round and per division, and shall be added to the check-in call rather than replace any part of it.
- Nothing is computed for either graphic, nothing is decided for either, and no command produces an attendance record or a check-in call that exists only as an image.
- The sheet adds to the textual sheet the flag of each driver, the badge of their team, and the points each round of the division conferred upon them, which are read from the record the module already persists for every round and not derived by rules of the graphic's own. It carries no Discord mention; the name of the driver stands in its place.
- The check-in graphic adds nothing the check-in call already carries and restates the heading of its embed. The embed, its roster, its status indicators and its three buttons remain exactly as the textual flow composes them, and are altered in no respect by the "rsvp" toggle: an image carries no button, and the roster of the embed changes with every press.
- The fields of the sheet are addressed by the ordinal of the row and by the ordinal of the round, as the standings graphic's are. Those of the check-in graphic are addressed by the ordinal of the session alone.
- For generation of an attendance sheet graphic, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - classification_label - Mandatory - Field on which the occasion of the season the sheet stands at is placed as text: "Opening Classification" where the season's placements have been confirmed, "After Round <n>" where it stands after a round, "Final Classification" where the season has completed
    - race_name - Optional - Field on which the grand prix name of that round is placed as text, read from the track object definition, and which shall be emptied where the sheet stands at a season boundary
    - limit_group - Optional - Field acting as a container for every other field of the point limit, which shall be removed in its entirety when neither the autoreserve nor the autosack functionality is enabled
    - limit_label - Optional - Field on which the name of the enabled functionality is placed as text: "RESERVE AT" where autoreserve is enabled, "SACKED AT" where autosack is
    - limit_value - Optional - Field on which the number of attendance points of the enabled functionality is placed as text, read from the configuration set via "attendance config autoreserve" or "attendance config autosack"
    - For each row of ordinal <x>:
        - row_<x>_group - Mandatory - Field acting as a container for every other field of the row, which shall be removed in its entirety when the sheet holds no driver of that ordinal
        - row_<x>_driver_name - Mandatory - Field on which the name of the driver is placed as text
        - row_<x>_driver_flag - Optional - Field on which an image representing the nationality of the driver will be placed, searched for in the directory configured via "images config flag-directory"
        - row_<x>_team_name - Optional - Field on which the name of the team of the driver is placed as text, "Unseated" where the driver holds no seat in the division
        - row_<x>_team_image - Optional - Field on which an image representing that team (e.g. logo, badge, car) will be placed, searched for in the directory configured via "images config team-image-directory"; for a driver holding no seat the fallback of that directory is drawn, and no error is reported of it
        - row_<x>_points - Mandatory - Field on which the total attendance points accrued by the driver are placed as text
        - row_<x>_points_background - Optional - Field on which the mark the driver's total earns against the point limit will be placed, drawn beneath that total and searched for in the directory configured via "images config marker-directory"
        - row_<x>_sanction - Optional - Field on which the annotation borne by a driver against whom a sanction stands is placed as text
    - The following further fields, by which the attendance points each round of the division conferred are displayed alongside the totals they produced. The whole of this catalogue is optional, a template declaring none of it drawing the totals alone:
        - For each round of ordinal <z>:
            - round_<z>_group - Optional - Field acting as a container for the heading of the round, which shall be removed in its entirety when the division holds no round of that ordinal. It contains the fields of the round named below and no field of any row, as it does on the standings graphics. A round the division holds but whose attendance has yet to be finalized keeps its group and is drawn with its cells emptied
            - round_<z>_number - Mandatory - Field on which the human-readable number of the round is placed as text. A round a template draws shall always be identified by its number, the image below standing in addition to it and never in its place
            - round_<z>_flag - Optional - Field on which the flag of the country of the round will be placed, searched for in the directory configured via "images config flag-directory". A round drawn as a column heading carries no track map, at a size no circuit outline survives
            - round_<z>_horizontal_crop_point - Optional - Field whose X coordinate and width the image will be cut by if round number Z is the final one the division holds, as the horizontal crop above defines
            - round_<z>_cancelled - Optional - Field drawn over the heading of round number Z, standing for its cancellation, kept and placed as on the standings graphics. Decided 2026-12-08 (#814).
        - The sheet carries no grand prix name of any round of the grid, as the standings graphics carry none.
        - For each row of ordinal <x> and each round of ordinal <z>:
            - row_<x>_round_<z>_points - Optional - Field on which the attendance points that round conferred upon the driver of the row are placed as text, which shall be removed when the division holds no round of that ordinal
- For generation of a check-in graphic, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - round_number - Mandatory - Field on which the human-readable number of the round the call pertains to is placed as text, read from the round object definition
    - race_name - Mandatory - Field on which the grand prix name of the round is placed as text, read from the track object definition
    - track_name - Optional - Field on which the name of the track of the round is placed as text, read from the round object definition
    - country_name - Optional - Field on which the country where the track of the round is located is placed as text, read from the track object definition
    - track_flag - Optional - Field on which the flag of the country of the round will be placed, searched for in the directory configured via "images config flag-directory"
    - track_image - Optional - Field on which the map of the track of the round will be placed, searched for in the directory configured via "images config track-image-directory". The check-in graphic is one of the two graphics that may declare a field of this class
    - round_format - Mandatory - Field on which the format of the round is placed as text
    - round_date - Mandatory - Field on which the date of the round is placed as text, read from the round object, formatted via the configuration introduced via "images config date-format"
    - round_time - Mandatory - Field on which the time of the round is placed as text, read from the round object, formatted via the configurations introduced via "images config time-format" and "images config time-zone"
    - deadline_date - Optional - Field on which the date beyond which the check-in can no longer be altered is placed as text, formatted as the date of the round is
    - deadline_time - Optional - Field on which the time beyond which the check-in can no longer be altered is placed as text, formatted as the time of the round is
    - The following further fields, by which the sessions the round is run over are named. The whole of this catalogue is optional, a template declaring none of it naming no session:
        - For each session of ordinal <x>:
            - session_<x>_group - Mandatory - Field acting as a container for every other field of the session, which shall be removed in its entirety when the round holds no session of that ordinal
            - session_<x>_name - Mandatory - Field on which the name of the session is placed as text
- <x> is the ordinal of the row counted from the top of the sheet, beginning at 1, or, on the check-in graphic, the ordinal of the session counted in the order in which the sessions of the round are run, beginning at 1.
- <z> is a value between 1 and the total number of rounds scheduled for the division.
- The rows a template declares shall be numbered continuously from 1, and so shall the rounds of the sheet and the sessions of the check-in graphic. A gap in any of the three numberings is a fatal error.
- The sheet carries no standing position, no RSVP status of any driver, no pardon and no justification of one, no date of any round and no result of any session.
- The check-in graphic carries no name of a driver, no name of a team, no RSVP status, no attendance point and no Discord mention. Neither does it carry the number of days, hours or notices the module is configured with, the moment beyond which the check-in is locked excepted.

### Resolution of the data to be placed
- The sheet re-presents the values the textual sheet shows and never derives them by rules of its own. A change to how the textual sheet renders any of them is a change to the graphic by the same stroke. The points each round conferred are the sole value the graphic carries that the textual sheet does not, and they are read from the record the module persisted for that round.
- The composition of the sheet is that of the textual sheet: every driver currently seated in the division, and every driver who has held a seat in it during the present season, full-time or Reserve, whether or not they still hold it — a Reserve driver from the round they were first distributed into a seat for. A driver moved to the reserve team or removed from their driving roles upon this posting is therefore drawn, as is a driver sacked at an earlier round.
- The rows are placed in the order the textual sheet lists them, which the attendance specification gives: most attendance points first after a round and on the final sheet, drivers level on points following the standings' final tiebreak (by team, then by driver, then by identifier), and alphabetical by team and then by driver within a team on the opening sheet, whose order is given with its posting, below. The sheet adds no order of its own. Two drivers level on totals stand level; the sheet is a record and not a classification, and carries no position.
- The total placed on a row is the total accrued by the driver in the division after the round the sheet stands after, and never a total across divisions.
- A round cell carries the attendance points that round conferred upon the driver of the row. It shall be emptied where the round conferred none, where the attendance of the round has yet to be finalized, where the round is yet to be run, where the round is recorded as cancelled, and where the driver holds no record for that round. The heading of a round recorded as cancelled is drawn as any other, and keeps its "round_<z>_cancelled" field where the template declares one, as it stands when the sheet is drawn. A pardon waives the points it excuses, so a round every penalty of which was pardoned carries an empty cell and the sheet carries no trace of the pardon.
    - An empty cell is zero points. The six cases are not distinguished from one another, and each of them confers none; not one of them is a value the graphic could not determine. Nothing is reported for an empty cell and no error of any kind is raised for one. A sheet drawn early in a season is therefore mostly empty, which is what a season mostly is.
- The rounds displayed are every round the division holds, and not only those already run, as they are on the standings grid.
- The sanction field carries "Moved to Reserve" for a driver moved to the reserve team and "Sacked" for a driver removed from their driving roles, for as long as the sanction stands against them (attendance specification, Updating attendance sheets), on every sheet drawn and not only the one posted with it. It is the annotation the textual sheet appends to them, the emphasis that message applies excluded. It shall be emptied for every other driver.
    - The two sanctions are told apart by the annotation, and a driver both moved to the reserve team and removed carries "Sacked". The sheet decides nothing of its own: it draws the kind the textual sheet shows.
- The sheet draws one point limit, that of whichever of the two functionalities is enabled, the two being mutually exclusive. Its label names the functionality and its value is the number configured for it via "attendance config autoreserve" or "attendance config autosack". Where autosack is enabled the limit is the autosack one, which supersedes the autoreserve one wherever both are somehow recorded.
    - Where neither functionality is enabled, the limit group shall be removed in its entirety; where the template declares no such group, the fields carrying the label and the value shall be emptied. Neither is an error, the graphic drawing what the league configured.
- A row carries the mark its total earns against that limit, drawn beneath the total:
    - A total that has reached the limit or passed it carries the mark of the limit reached.
    - A total within two points of the limit, and short of it, carries the mark of the limit approached.
    - A total of zero carries no mark, whatever the limit stands at.
    - Every other total carries no mark. A row carrying none shall be neither filled nor removed.
    - Where no functionality is enabled, no row carries a mark.
    - The two marks are of the closed set of the marker class and are searched for as every other image of that class is.
- The name of a driver shall be resolved as it is for the lineup graphic, and their flag image searched for as it is for the lineup graphic. Where the nationality is absent the field shall be removed and a non-fatal error reported; where one is recorded, its image is resolved as the conventions above require.
- The team of a row is the team of the division seating the driver at the moment of generation, which for a reserve driver is the reserve team. It is not the team whose car the driver drove in any single round. The team image shall be searched for as it is for the lineup graphic.
- The image of a round shall be searched for as it is for the calendar graphic, the number of the round standing for the field in any error reported.
- A round of the mystery format is drawn as the conventions above require, its race name field reading "Mystery Grand Prix" and its image resolved from the datum "Mystery". The sheet standing after such a round names it as it names any other.
- The check-in graphic re-presents the values the embed of the check-in call shows and never derives them by rules of its own.
- The format of the round is "Normal", "Sprint", "Endurance" or "Mystery", which is the text the embed carries.
- The name of the track is that recorded for the round, which is the value the embed carries as its location. The grand prix name and the country are read from the track object of the round. A round of the mystery format is drawn as the conventions above require, its track name, race name and country name fields carrying the values named there and its flag and track map alike resolved from the datum "Mystery". No mandatory field of this graphic is emptied for want of a track.
    - A template giving the country a card of its own, or the flag or the track map a plate, shall declare the removable group of those fields defined in the conventions above, so that a round carrying no track leaves none of them standing empty under a label naming what is not there.
- The name of a session is "Sprint Qualifying", "Sprint Race", "Feature Qualifying" or "Feature Race" for a round of the sprint format, and "Qualifying" or "Race" for a round of any other, as it is for the weather graphic. It carries no qualifier of the length of the session, so the short qualifying and long race of a round of the mystery format are named as those of any other round are.
- The date and the time of the round are read from the round object, which always records them, and are rendered as the conventions above require, where the embed renders the same moment as a Discord timestamp.
- The moment beyond which the check-in can no longer be altered is the scheduled time of the round less the number of hours configured via "attendance config rsvp-deadline", a configuration of 0 placing it at the scheduled time of the round itself. It is rendered as the date and the time of the round are. It is the deadline the module enforces upon full-time drivers; the later deadline a reserve driver is held to is carried by neither the graphic nor the embed.
- Where a value does not apply, the text of the corresponding field shall be emptied rather than filled with a dash. A field carrying an image is removed rather than emptied.

### Handling of mismatches between division and template
- Divergences between the drivers of a sheet and the rows a template declares are treated as follows:
    - rows declared in excess of the drivers of the sheet shall have their "row_<x>_group" field removed in its entirety, taking every other field of the row with it, and no error reported;
    - drivers in excess of the rows the template declares are a fatal error, naming the drivers that would have been dropped.
- The rounds a sheet template declares are treated as follows:
    - rounds declared in excess of the rounds of the division shall have their "round_<z>_group" field removed in its entirety, together with the cell of that ordinal on every row, and no error reported. Where the template declares no "round_<z>_group" for that ordinal, every field bearing it shall be removed one by one instead;
    - rounds of the division in excess of those the template declares are a fatal error, naming them.
- The sessions a check-in template declares are treated as follows:
    - sessions declared in excess of the sessions of the round shall have their "session_<x>_group" field removed in its entirety, taking every other field of the session with it, and no error reported;
    - sessions of the round in excess of those the template declares are a fatal error, naming the sessions that would have been dropped.
- Each of the following is likewise a fatal error, naming what was found to be at fault:
    - a mandatory field of the graphic that the template does not hold;
    - a sheet template declaring no row at all;
    - a gap in the numbering of the rows, in the numbering of the rounds, or in the numbering of the sessions;
    - a field of the catalogue of the other graphic of the module;
    - a mandatory field whose value cannot be determined at generation;
    - a sheet drawn for a division holding no driver at all.
- The flag of a driver, the image of a team and the flag of a round are each resolved as the conventions above require, the sheet drawing no track map. As the acceptance of a nationality may be switched off entirely via "images config nationality-toggle", a sheet with no flag of a driver upon it is a legitimate outcome and no error whatsoever; the flag of a round is unaffected by that switch, standing for the round and not for a driver.
- The fields that do not depend on the division are verified at every moment the template is verified, a mandatory one that is absent being a fatal error. The fields that do depend on it cannot be verified against a division when the template is configured or at placements review; at those moments it shall be verified only that a sheet template declares at least one row, numbered continuously from 1 and holding every mandatory field of a row, that the rounds it declares, if any, are numbered continuously from 1 and each hold the field carrying its number, and that the sessions a check-in template declares, if any, are numbered continuously from 1 and hold every mandatory field of a session. At placements review the rounds of a sheet template shall additionally be verified against the greatest number of rounds any division of the season holds, and the sessions of a check-in template against the largest number of sessions any round of the season holds, a divergence being a warning only. At generation they are verified against the division and the round being drawn.

### Generation and posting
- Once the attendance sheet is to be posted and the "attendance" toggle of "images config toggle" is enabled, the image shall be generated following the rules above via modification of the SVG file, which shall then be converted to PNG and posted to the attendance channel configured for the division via "attendance channel attendance" as the attachment of a message carrying no text. The heading of the textual sheet is posted only where a fallback to it is met.
- The sheet shall be generated anew, and the post replaced, on every occasion on which the textual sheet is currently posted: upon the post-race penalties of a round being approved and posted, and upon the attendance of a round being recalculated after an amendment approved via "results rounds amend".
- The previously posted sheet shall be deleted and the new one posted in its place, with its ID persisted, as the textual flow already does, so that at most one sheet exists in the channel at any moment, save for the final sheet of a season, which is excepted below. The previous message shall only be deleted once the message replacing it has been produced successfully, be it the image or, in the case of a fallback, the textual sheet.
    - The textual flow deletes the previous sheet before posting its successor, and shall be reordered to produce before it destroys. The order is what leaves a division holding the sheet it had when a posting fails, and it cannot hold for the image path while the textual path it falls back to breaks it.
- The sheet graphic replaces the textual sheet in the attendance channel configured for the division and there alone.
- Where no attendance channel is configured for the division, or the channel is inaccessible, nothing is posted and no image shall be generated, as the textual flow posts nothing.
- The sheet shall also be posted again upon a round of the division being cancelled, by itself, with its division or with its season, and upon a round ending cancelled for every session of it being not held: where a round's attendance was scored, the sheet standing is drawn again against the latest such round; where none was, the opening sheet is drawn again (decided 2026-12-25, #930). Either shows every round recorded as cancelled as cancelled, and is posted in the place of the earlier sheet, which is deleted once the new is posted. A division holding no sheet is left alone; and a division with no attendance channel set stops the queue at the repost, naming the command that sets one, as every sheet job does. The toggle decides whether the repost is a picture or the textual sheet, as it does for any other, and a graphic that cannot be drawn falls back to the textual sheet. Decided 2026-12-08 (#814).
- A round recorded as cancelled distributes no attendance points and produces no sheet, the "attendance" toggle notwithstanding. A sheet standing at a season boundary is not about a round and shall be posted whatever the state of any round.
- The attendance sheet shall additionally be posted on the two occasions that bracket a season, in the same channel and drawn from the same template:
    - Upon the season's placements being first confirmed, an opening sheet shall be posted, holding every driver holding a committed seat in the division upon nought attendance points, read from the seats of the division and not from the attendance record, which holds nothing. Its order shall be that of the opening classification of the standings: alphabetical by the name of the team, and alphabetical by the name of the driver within a team.
    - Upon the season completing, a final sheet shall be posted, holding the attendance record as it stands at the last round of the division for which results were posted.
- Neither sheet carries message text, the occasion being drawn upon the graphic. Where a fallback to the textual sheet is met, the phrase naming the occasion shall head it.
- The opening sheet takes the one message ID the division holds, so that the sheet of the first round replaces it and the division is never left holding a stale opening sheet beside a live one. The final sheet does not: it is posted beside the sheet of the last round and both stand, which is the one exception to at most one sheet existing in the channel at any moment.
- The failure of either to generate or to post shall never prevent a season's placements from being confirmed nor the season from completing, and the failure of one division shall not prevent the others. Upon confirmation the posting of each division's opening sheet shall be a job on the change queue: one Discord refuses stops the queue until it is retried, and once a league admin discards it the confirmation names it. Upon the season completing, the posting of each division's final sheet shall be a job in the same way, and once discarded the completion names it (decided 2026-10-09).
- The generation and the posting of the sheet shall never prevent the enforcement of the autosack and the autoreserve sanctions. The announcements of those sanctions are governed by the verdicts section above, not by this one, and the failure of one shall not prevent the other.
- Once a check-in call is to be posted and the "rsvp" toggle of "images config toggle" is enabled, the image shall be generated following the rules above via modification of the SVG file, which shall then be converted to PNG and posted as an attachment of the message carrying the mention of the division role, the embed of the call and its three buttons.
- The image shall be generated on every occasion on which a check-in call is currently posted: upon the horizon configured via "attendance config rsvp-notice" being reached, upon the call being advanced by the test mode, and upon it being posted at startup after that horizon passed while the bot was offline.
- The check-in graphic is a static graphic as the conventions above define one. One graphic is generated per round and per division, once, at the moment the call is posted. It shall not be generated anew upon a driver answering the call, upon the distribution of the reserves, nor upon any other change the embed carries: the embed alone is edited, in place, and the attachment survives every edit of it untouched. The message of a check-in call is never deleted and reposted while the call stands. **The one exception is a restyle of the dates:** the graphic draws the round's date and the moment check-in closes, so a change of the time zone, the clock format or the date format, while the "rsvp" toggle is enabled, draws it anew for each call standing that carries one in a season neither completed nor cancelled, before its deadline and after it, and swaps it in place on the message that carries it, the embed, the buttons and every answer untouched and the call keeping its place. A graphic that cannot be drawn leaves the old picture standing and is recorded in the logging channel, naming the call as the render notices do. A swap Discord refuses, or whose message Discord refuses to hand over, stops the queue for a retry or a discard like every other post and edit, the old picture standing meanwhile. A call posted as text has no picture to swap, and switching a toggle swaps none. Decided 2026-12-14 (#829).
- The last notice posted to the drivers who have yet to answer, the announcement of the distribution of the reserves, and the notice posted when no reserve is available shall remain message text and carry no graphic, the "rsvp" toggle notwithstanding.
- The deletion of the check-in messages of the preceding round at the posting of the call of the next is unchanged, and applies to the message carrying a graphic as it applies to one carrying none.
- The check-in graphic is added to the call in the RSVP channel configured for the division via "attendance channel rsvp" and there alone.
- Non-fatal errors gathered during generation shall be reported in the logging channel of the server, naming the season, the division and the round they pertain to, and never in the attendance channel nor the RSVP channel of a division, which are read by the drivers of the league and not by its staff. Where the generation was triggered by a command, they shall additionally be reported alongside its output.
- Should a fatal error be met at any step of the generation or posting of either graphic, the fallback behavior defined in the configuration section shall apply. The sheet of that division shall be posted in the traditional textual manner instead, and the check-in call posted without an attachment, carrying the role mention, the embed and the buttons as the textual flow composes them. The fallback applies to a posting no command triggered; where a command did, that command shall be rejected as the conventions above require and nothing posted in consequence of it. The error shall be reported in the logging channel and, where a command triggered the generation, to the user who invoked it. The failure of one division shall not prevent the others from being generated and posted as images.
    - The generation or the posting of a check-in graphic shall never prevent the check-in call itself from being posted, nor the attendance rows of the round from being opened.
    - Where the posting of a generated image fails for a reason of the Discord service rather than of the generation, the job shall stop the change queue and its next try posts the textual sheet.
    - At the confirmation of a season's placements, the posting of each division's opening sheet is instead a job on the change queue: one Discord refuses stops the queue until it is retried, and is tried again as the textual sheet (Constitution XIV, rule 8).
    - A check-in call is never posted as text alone, which would carry no button and no roster, leaving the drivers of the division a message they cannot answer. A call that its timer, a restart or the post-check-in command cannot post shall be reported in the logging channel of the server, naming the season, the division and the round, so that the staff of the league may post it again. This holds whether the call carried a graphic or none, the "rsvp" toggle notwithstanding. The call an amendment posts again is a job of the change queue: one Discord refuses stops the queue and is tried again whole, its stop notice saying what is left for the round. Decided 2026-10-10, 2026-10-11.
    - Where a check-in graphic or an attendance sheet is not drawn, or is drawn without a part, the logging channel's line shall name the season, the division and the round, or, for a sheet standing at a season boundary, the occasion. Decided 2026-11-18 (#551).
    - The "images test attendance" and "images test rsvp" commands are the one exception, having no textual counterpart to fall back to. A fatal error met by one of them shall be reported to the league manager who invoked it and no image posted.

### Test data
- The "images test attendance" command shall generate a sheet drawn for the division named, holding the calendar that division configures and standing after the round named, so that the emptying of the cells of a round yet to be run may be evaluated alongside those already finalized. Each round cell carries the points the attendance module's rule gives what the preview invents for the round (an answer to the check-in, an attendance, a pardon, a distribution), at the penalties the league configures, whether or not the module is enabled, or at the module's defaults where it configures none or where those it configures let no round confer a point, so that every mark is drawn. The point limit is fabricated alongside the records and not read from the configuration of the division: the most those penalties let one round confer, times the rounds run, and no more than ten, save where one round alone confers more, so that the marks are drawn however few rounds have been run.
- Attendance records shall be fabricated for every round of that calendar up to and including the round named, and for none after it, and for none of a round recorded as cancelled, which is drawn cancelled with its heading keeping its "round_<z>_cancelled" field and nothing fabricated under it. Decided 2026-12-08 (#814).
- The drivers drawn shall be the drivers of the division named, save a driver of the reserve team never distributed into a seat, who holds no record and is not drawn, as a posted sheet does not draw one.
- The drivers fabricated shall include, insofar as the number of rows declared allows:
    - a driver holding no attendance points at all, every round cell of whom is empty;
    - a driver holding points conferred by more than one round;
    - a driver holding the greatest total, the one driver standing at the point limit, having reached it in the latest round run up to the round named, carrying the annotation of a driver sacked and the mark of the limit reached, and drawn as Unseated beside the fallback of the team class, a driver sacked holding no seat; save where that round is the division's last, at which nobody is sanctioned (attendance specification, Updating attendance sheets): that driver is then drawn with their team, carrying the mark of the limit reached and no annotation, and a further driver is drawn who reached the point limit at the latest round run before it, holding no record after it, carrying the annotation of a driver sacked, standing from that round, and drawn as Unseated. Where no round was run before the last, no driver is drawn sacked;
    - a driver standing within two points of the point limit and short of it, carrying the mark of the limit approached, so that the two marks may be evaluated against one another and against a row carrying neither;
    - a driver a round of whom conferred points that a pardon waived in their entirety, so that the emptying of the cell of a pardoned round may be evaluated;
    - two drivers level on totals, two points short of the point limit (one where the limit is two), carrying the mark of the limit approached, so that the order the final tiebreak gives drivers level, by team and then by driver, may be evaluated;
    - a driver of the reserve team distributed into a seat for the latest of the rounds run, holding no record before it and drawn from it (attendance specification, Updating attendance sheets);
    - a driver who took no part in one of the rounds run and holds no record for it.
- The totals fabricated shall differ across the field, spanning the point limit and the ground beneath it, so that no two marks and no unmarked row are absent from a sheet a driver count of four or more allows.
- The annotation of a sanction shall fall on every driver the attendance module's rule would sanction, at the totals fabricated and the round each is judged at, and on no other: the preview asks it of the attendance module and decides none itself.
- The cases listed above shall be drawn insofar as the driver count, the round count of the division named and the penalties the league configures allow: where the penalties cannot make a total two points short of the point limit, the drivers level stand on the greatest total those penalties can make that is two points or more short of the point limit (one or more where the limit is two), and no driver need approach it. None is fabricated into existence to reach one.
- The sheet draws a driver's flag where the league accepts a nationality and draws none where it does not, as a posted sheet does.
- Should the division named hold no team beyond the reserve team, the command shall be rejected with a clear error, as there is no sheet to be drawn.
- The "images test rsvp" command shall generate one image, drawn for the division and round named, carrying that round's own format, track, schedule and deadline, the deadline being the one the attendance module's stored setting gives that round, whether or not the module is enabled, or its default where it holds none. It fabricates nothing: a server holding no season is rejected rather than drawn an invented one.

## Weather image generation
- A weather graphic represents the forecast of one single phase of one single round of one division. One graphic shall be generated per phase and per division, and shall replace the textual forecast of that phase. The mention of the division role shall remain message text, the graphic itself carrying none; the heading of the textual forecast is carried over neither to the message nor to the graphic, the description of the phase standing in its place.
- Nothing is computed for the graphic, nothing is drawn for it, and no command produces a forecast that exists only as an image.
- The graphic adds to the textual forecast an icon for the type of weather of each session and an icon for each concrete weather drawn, in the place of the emoji the textual forecast carries.
- Six templates serve the four postings of the module: one for phase 1, two for each of phases 2 and 3, and one for the notice posted for a round of the mystery format. Their fields are addressed by the ordinal of the session and by the ordinal of the slot, as the results graphic's are, and not by the name of a session.
- Phases 2 and 3 draw a session apiece, and a round of the sprint format holds four sessions where a round of every other format holds two. Each of those two phases is therefore drawn from two templates: the one configured via "images template weather-p2-sprint" or "images template weather-p3-sprint" for a round of the sprint format, and the one configured via "images template weather-p2" or "images template weather-p3" for a round of every other. The template is chosen by the format of the round at generation, and by nothing else.
- The two files of a phase are sized for the formats that can reach them, and the counts they are verified against differ accordingly. A round of the sprint format holds four sessions, of which the longest — the feature race — allows three weather slots; a round of every other format holds two sessions, of which an endurance race allows four. A sprint template is therefore verified against four sessions of three slots and a plain one against two sessions of four. Each count is the greatest the formats that template serves can demand, and neither is the greatest the module can produce.
- For generation of a weather graphic of any of the three phases, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - phase_description - Mandatory - Field on which the description of the phase the graphic stands for is placed as text
    - round_number - Mandatory - Field on which the human-readable number of the round the forecast pertains to is placed as text, read from the round object definition
    - race_name - Mandatory - Field on which the grand prix name of the round is placed as text, read from the track object definition
    - track_name - Optional - Field on which the name of the track of the round is placed as text, read from the track object definition
    - country_name - Optional - Field on which the country where the track of the round is located is placed as text, read from the track object definition
    - track_flag - Optional - Field on which the flag of the country of the round will be placed, searched for in the directory configured via "images config flag-directory"
    - rain_probability - Mandatory on the phase 1 template, optional on the other two - Field on which the likelihood of rain calculated for the round is placed as text
- The grand prix name is the mandatory of the two names a forecast carries and the track name the optional one. A circuit hosting two grand prix of one season identifies neither round on its own, and the name that identifies the round is the one a forecast shall carry. A weather template naming the track and not the grand prix shall be refused when the file is named and at placements review alike.
- The phase 1 template holds no field beyond those above.
- The phase 2 template may additionally have, for each session of ordinal <x>:
    - session_<x>_group - Mandatory - Field acting as a container for every other field of the session, which shall be removed in its entirety when the round holds no session of that ordinal
    - session_<x>_name - Mandatory - Field on which the name of the session is placed as text
    - session_<x>_slot_type - Mandatory - Field on which the type of weather drawn for the session is placed as text
    - session_<x>_slot_type_icon - Optional - Field on which an image representing that type of weather will be placed, searched for in the directory configured via "images config weather-icon-directory"
- The phase 3 template may additionally have the same four fields for each session of ordinal <x>, "session_<x>_slot_type" being optional on it and its group taking the fields of its slots with it when removed, and further:
    - session_<x>_summary - Optional - Field on which the whole sequence of weather drawn for the session is placed as a single line of text
    - For each slot of ordinal <y>:
        - session_<x>_slot_<y>_group - Mandatory - Field acting as a container for every other field of the slot, which shall be removed in its entirety when the session holds no slot of that ordinal
        - session_<x>_slot_<y>_label - Mandatory - Field on which the concrete weather drawn for the slot is placed as text
        - session_<x>_slot_<y>_icon - Optional - Field on which an image representing that concrete weather will be placed, searched for in the directory configured via "images config weather-icon-directory"
- For generation of the notice of a mystery round, the template may have the heading fields alone: "season_number", "division_name", "division_tier" and "round_number", carrying what they carry above.
- <x> is the ordinal of the session counted in the order in which the sessions of the round are run, beginning at 1. A round of the sprint format holds four sessions and a round of any other format two.
- <y> is the ordinal of the slot counted in the order in which the slots of the session are run, beginning at 1, and runs to the number of slots drawn for that session, which is at most the number of weather slots the type of that session allows.
    - A short qualifying allows two slots, a long sprint race one, a long race three and a full race four, so the fourth slot of a session is reached by the race of a round of the endurance format alone. A plain phase 3 template declares four all the same, and a template author sizing a row for four cells should know that on every other format the last of them is removed. A sprint phase 3 template declares three, the feature race of a sprint round being the longest session such a round holds, and its author should expect the third cell to be absent from the sprint qualifying, the feature qualifying and the sprint race alike.
- A session holds one slot at phase 2 and one to four at phase 3, so "session_<x>_slot_type" names the type of weather drawn for the session itself and "session_<x>_slot_<y>_label" the concrete weather of one of its slots. The two are told apart by the field catalogue of the phase and never by reading a structure out of the identifier.
- The sessions a template declares shall be numbered continuously from 1, and so shall the slots of each session. A gap in either numbering is a fatal error.
- The graphic carries no Discord mention, no number of the phase, no date and no time of the round, no name of a driver and no name of a team. The message carrying it holds the mention of the division role and nothing besides; the notice of a mystery round holds none. The intermediate values of the calculation of a phase remain in the logging channel and are carried by no graphic. The notice of a mystery round carries no name of a track and no session.

### Resolution of the data to be placed
- The graphic re-presents the values the textual forecast shows and never derives them by rules of its own. A change to how the textual forecast renders any of them is a change to the graphic by the same stroke.
- The description of the phase is fixed text: "Initial chance of rain" for phase 1, "Initial session forecast" for phase 2 and "Final session forecast" for phase 3. It is the same description the textual forecast is titled by, the two naming a phase alike.
- The likelihood of rain is that calculated in phase 1, rendered as the textual phase 1 message renders it, the percent sign included. The phase 2 and phase 3 graphics carry that same value.
- The name of the track is that recorded for the round, and is the name the textual forecast carries. The grand prix name and the country are read from the track object.
- The flag of the round shall be searched for in the configured flag directory under a filename equal to the country recorded by the track object, normalized as the conventions above require, and resolved as the conventions above require. The forecast draws no track map, the round standing upon it as a heading.
- The name of a session is "Sprint Qualifying", "Sprint Race", "Feature Qualifying" or "Feature Race" for a round of the sprint format, and "Qualifying" or "Race" for a round of any other. It carries no qualifier of the length of the session.
- The type of weather of a session is "Sunny", "Mixed" or "Rain". The phase 3 graphic carries the type phase 2 drew for that session.
- The concrete weather of a slot is one of "Clear", "Light Cloud", "Overcast", "Wet" and "Very Wet".
- The icon of a type of weather and the icon of a concrete weather shall both be searched for in the configured weather icon directory under a filename equal to that text, normalized as the conventions above require, so that "Sunny" yields "sunny" and "Very Wet" yields "very_wet", and both resolved as the conventions above require.
- The three types of weather and the five concrete weathers are a closed set the module itself defines and no league chooses, so the module shall ship a file for every one of them — "sunny.svg", "mixed.svg", "rain.svg", "clear.svg", "light_cloud.svg", "overcast.svg", "wet.svg" and "very_wet.svg" — in the packaged weather icon directory, beside the fallback of that directory, as it ships one for each direction of a change of standing position. A league draws every forecast without authoring an icon, and a league pointing the directory elsewhere still draws the packaged directory's own matching icon for a value missing from it, as the conventions above require of a closed-set class.
- The summary of a session is the whole sequence of its slots rendered as the textual phase 3 message renders it, the emphasis that message applies excluded. A session all of whose slots carry the same weather is summarised by that weather alone, and a session of a single slot by the weather of that slot.
- The sessions are placed in the order in which they are run, and the slots of a session in the order in which they were drawn.
- Where a value does not apply, the text of the corresponding field shall be emptied rather than filled with a dash.
- A template composing a fixed label around an optional field, or running two optional fields together with a separator between them, shall declare the removable group of those fields defined in the conventions above. A label and a separator are static chrome and survive the emptying of the value they introduce.

### Handling of mismatches between round and template
- Divergences between the sessions of a round and the sessions a template declares, and between the slots drawn for a session and the slots declared for it, are treated as follows:
    - sessions declared in excess of the sessions of the round shall have their "session_<x>_group" field removed in its entirety, taking every other field of the session with it, and no error reported;
    - sessions of the round in excess of those the template declares are a fatal error, naming the sessions that would have been dropped;
    - slots declared in excess of the slots drawn for a session shall have their "session_<x>_slot_<y>_group" field removed in its entirety, taking every other field of the slot with it, and no error reported;
    - slots drawn for a session in excess of those the template declares for it are a fatal error, naming that session.
- Each of the following is likewise a fatal error, naming what was found to be at fault:
    - a mandatory field of the graphic that the template does not hold;
    - a phase 2 or phase 3 template declaring fewer sessions than the format it serves runs, or a phase 3 template declaring for a session fewer slots than that session may be drawn;
    - a field of the catalogue of another phase, the fields of a slot on a phase 2 template included;
    - a mandatory field whose value cannot be determined at generation;
    - a gap in the numbering of the sessions, or in the numbering of the slots of a session.
- An icon image is resolved as the conventions above require.
- The fields that do not depend on the round are verified at every moment the template is verified, a mandatory one that is absent being a fatal error. The fields that do depend on it are verified against the formats the template serves, which are known at every moment:
    - a phase 2 or phase 3 template of a round of the sprint format shall declare four sessions, numbered continuously from 1 and holding every mandatory field of a session, and a phase 3 one shall declare at least three slots for each of them;
    - a phase 2 or phase 3 template of a round of every other format shall declare two sessions on the same terms, and a phase 3 one at least four slots for each of them;
    - a template declaring fewer than these is rejected when it is configured and fails validation at placements review, the round it could not draw being named. It is at those moments that the divergence is caught, and not at generation, a league running a round of the endurance format for the first time in a season being told at review and not at the horizon of the phase.
    - At generation they are verified against the round being drawn.

### Generation and posting
- Once the forecast of a phase is to be posted and the "weather" toggle of "images config toggle" is enabled, the image shall be generated following the rules above via modification of the SVG file of that phase, chosen for phases 2 and 3 by the format of the round, which shall then be converted to PNG and posted as an attachment of a message carrying the mention of the division role and nothing besides.
- The image shall be generated anew on every occasion on which the textual forecast is currently posted: upon a phase being run at its horizon, upon a phase being run again after an amendment to the round invalidated the forecasts of that round, upon a phase being advanced by the test mode, and upon a phase being run at startup after its horizon passed while the bot was offline.
- The chain of deletions of the textual flow is unchanged: the posting of the phase 2 forecast deletes the message of phase 1, the posting of the phase 3 forecast deletes the message of phase 2, and whichever message of the round still stands is deleted a day after the round, as the weather module specification sets out. The previous message shall only be deleted once the message replacing it has been produced successfully, be it the image or, in the case of a fallback, the textual forecast. Deletions shall be made in the same manner as the textual flow makes them, in the test mode and outside it alike; the image flow shall hold no rule about deletion that the textual flow does not.
- The weather graphic replaces the textual forecast in the forecast channel configured for the division and there alone. The channel onto which the calculations of each phase are logged shall remain textual in its entirety.
- The notice of a round of the mystery format is the posting made at the horizon of phase 1 for such a round, and states that the weather of the round is not pre-generated. It shall be drawn from the template of the mystery notice, and shall carry no mention of the division role, as its textual counterpart carries none. No phase is run for such a round, no forecast is computed for it, and nothing whatever is posted at the horizons of phases 2 and 3 on either pathway.
- The notice posted when an amendment invalidates the forecasts of a round shall remain message text, the "weather" toggle notwithstanding.
- The failure of one phase shall prevent neither the phases that follow it nor the same phase of the other divisions. A phase whose forecast fell back to the textual manner may be followed by a phase posted as an image, and the deletion of the message of the preceding phase is unaffected by the manner in which that message was posted.
- Non-fatal errors gathered during generation shall be reported in the logging channel of the server, naming the round as a league reads it, by its number and division ("round 3 in **Pro**"), and its phase, and the phase alone where the round cannot be read, and never in the forecast channel of a division. A mystery round's notice is named in that line as "the mystery round notice", never as a phase and never as the "mystery notice". Decided 2026-11-14. Where the generation was triggered by a command, they shall additionally be reported alongside its output.
- Should a fatal error be met at any step of the generation or posting of the forecast of a phase, the fallback behavior defined in the configuration section shall apply and the forecast of that phase be posted in the traditional textual manner instead. The fallback applies to a posting no command triggered; where a command did, that command shall be rejected as the conventions above require and nothing posted in consequence of it. The error shall be reported in the logging channel and, where a command triggered the generation, to the user who invoked it.
    - Where the posting of a generated image fails for a reason of the Discord service rather than of the generation, the job shall stop the change queue and its next try posts the textual forecast.
    - The "images test weather-p1", "images test weather-p2", "images test weather-p3" and "images test weather-mystery" commands are the one exception, having no textual counterpart to fall back to. A fatal error met by one of them shall be reported to the league manager who invoked it and no image posted.

### Test data
- Each of the four "images test weather-" commands shall generate one image, drawn for the league's own division and round named. The template exercised is that of the round's own format: the sprint template of the phase where the round is of the sprint format, and the plain template of the phase otherwise.
- The words of the forecast a preview draws are fabricated by the image module and composed in the shape in which the weather module hands a real forecast's over, so that a preview and a posting draw through one path: the description of the phase, the likelihood of rain as text, and for each session in run order its label, its type of weather and its slots. The preview reads no weather record of the league's.
- The "images test weather-p1" command shall carry a likelihood of rain of 37%, a sample figure shown as a real forecast shows it, rounded to the nearest whole percentage.
- The "images test weather-p2" command shall carry the description of Phase 2 and a type of weather for each session the round named is run over, dealt in turn from three types, so that a sprint round, which holds four sessions, shows each of the three and a round of two sessions shows two. Nothing is fabricated into existence to reach a case the format cannot hold.
- The "images test weather-p3" command shall carry the description of Phase 3 and, for each session the round named is run over, as many slots as its type admits, the five weather types of a slot dealt in turn across the round so that each icon appears at least once; every format but the mystery format holds at least five slots in all. A session whose slots all carry one weather shall show that weather alone as its summary, and any other its slots in order, separated by an arrow.
- The "images test weather-mystery" command shall generate the notice of the round named, which holds no session and carries no forecast.
- Should the template declare fewer sessions than the round named holds, or fewer slots than a session of it holds, the fatal error defined above shall be met and reported, naming the template of the phase that was at fault.

## Verdicts image generation
- A verdict graphic represents one single decision taken upon the drivers of one division: a penalty applied in the penalty phase, a correction applied in the appeal phase, or an attendance sanction enforced automatically. One graphic shall be generated per verdict and shall replace the textual announcement of that verdict. The mention of the driver the verdict pertains to shall remain message text.
- Nothing is computed for the graphic, nothing is decided for it, and no command produces a verdict that exists only as an image.
- The graphic adds to the textual announcement the flag of the driver and the badge of the team. It carries no Discord mention; the name of the driver stands in its place.
- One template serves the three kinds of verdict, the three being distinguished by the text placed on the stage field, on the session name field and on the verdict kind field alone.
- The graphic holds no field addressed by an ordinal, and declares no collection of any kind. The notice of a mystery round is the other graphic of which this is true; the two are the only ones, and they reach it from opposite directions - the notice because it says a forecast is not coming and so has almost nothing to draw, the verdict because its subject is a single decision upon a single driver.
- For generation of a verdict graphic, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - round_number - Mandatory - Field on which the human-readable number of the round the verdict pertains to is placed as text, read from the round object definition
    - race_name - Optional - Field on which the grand prix name of that round is placed as text, read from the track object definition
    - session_name - Mandatory - Field on which the name of the session the verdict pertains to, or "Round" for an attendance sanction, is placed as text
    - verdict_stage - Mandatory - Field on which the stage at which the verdict was issued is placed as text
    - driver_name - Mandatory - Field on which the name of the driver the verdict pertains to is placed as text
    - driver_flag - Optional - Field on which an image representing the nationality of that driver will be placed, searched for in the directory configured via "images config flag-directory"
    - team_name - Optional - Field on which the name of the team that driver drove for in that session is placed as text
    - team_image - Optional - Field on which an image representing that team (e.g. logo, badge, car) will be placed, searched for in the directory configured via "images config team-image-directory"
    - penalty - Mandatory - Field on which the sanction the verdict applies is placed as text, in the descriptive language the textual announcement carries
    - description - Mandatory - Field on which the description entered by the steward is placed as text
    - justification - Mandatory - Field on which the justification entered by the steward is placed as text
    - verdict_kind - Optional - Field on which the kind of card is placed as text, for a footer naming it
- The graphic carries no image of the track, no country name, no date of the round, no result of any session, no points, no lifecycle label, and no name of the steward who issued the verdict.

### The wrapping of free text
- The description and the justification are the fields a template is expected to declare as wrapping fields. Any text field of the graphic may be declared one.
- A field is a wrapping field where the template declares a "shape-inside" property upon it naming a rectangle of the template. That rectangle is the extent of the field: its width is the width the text is wrapped against and its height the height the text shall occupy. It carries neither fill nor stroke and is never itself drawn.
- The rectangle shall declare a width. It shall declare a height too, except where the field declares a "max-lines" that stands in for it. A wrapping field whose rectangle gives it no usable room is a fatal error: the field has been given nowhere to lay its text out, and drawing it as a single unwrapped line would put a steward's prose across the graphic with nothing reported.
- The text shall be broken first at the line breaks the steward entered, and each piece so obtained broken again at word boundaries into lines no wider than the rectangle. A line break the steward entered begins a new line of the field; a run of them leaves the blank lines between, each counting against the budget as a line of text does. The textual announcement keeps the paragraphs a steward wrote and the graphic shall keep them too.
- Each line is placed as a line of the field carrying the horizontal coordinate and the anchoring the field declares, and each line after the first is offset from the one above it by the line height in force.
- The line height a field declares is the "line-height" property upon it, whether declared on the field itself or inherited by it. A wrapping field upon which no such property resolves is a fatal error. A single word wider than the rectangle shall be broken within itself.
- The number of lines the rectangle admits is its height divided by the line height in force, except where the field declares a "max-lines", which is then the budget instead. Where the text wrapped at the font size the template declares occupies more lines than the budget, the font size of the field shall be reduced and the text wrapped again until it fits. Passing below the floor of half the font size the template declares raises a non-fatal error naming the field and the verdict, and stops nothing: the reduction continues past the floor until the text fits. The text is never truncated and no ellipsis is drawn.
- The line height in force follows the font size. Where the size of a field is reduced, its line height is reduced in the same proportion, and where the budget is the rectangle's rather than a declared "max-lines", the number of lines it admits is worked out anew at the reduced line height. A field set smaller therefore holds more lines rather than the same number more widely spaced, and the reduction can win room where otherwise it could only narrow the lines it was already limited to.
- Each wrapping field is reduced on its own. The graphic is not resized, and no other field follows the size of the field reduced.
- The "shape-inside" property shall be removed from the field once its lines are laid out.
- A field declaring an "inline-size" property and no "shape-inside" declares its box in CSS, as the conventions above define. It takes one line unless it declares a "max-lines", it is centred vertically on the y it declares rather than laid from a rectangle's top, and it is reduced to fit rather than truncated.
- The "penalty" field may be declared a wrapping field, as the description and the justification are. The descriptive rendering of a sanction is short today, and a template giving it a single unbounded line is relying upon its staying so.
- The faults above - a "shape-inside" naming a rectangle the template does not hold, a field upon which no line height resolves where one is needed, a box of no usable width, and a "max-lines" that is not a positive whole number - are read from the template alone and need no data whatsoever. Each shall therefore be verified at every moment a template file is verified, when it is configured, at the configuration review, at the placements review and before every generation alike, and shall be reported naming the field at fault and distinguishably from the other two. A league shall be told that its prose cannot be laid out at the moment it names the file, and not when a steward first writes a long verdict.
- The width of a text is measured against the font family, weight, style and size in force on the field — those it declares itself, and those it inherits — for which purpose the third dependency named at the head of this document is required. Where the font a field declares is not installed on the machine, the measurement shall be made against the font the converter would substitute for it and a non-fatal error reported naming the field and the font.
- The measurement need not agree exactly with the width the converter draws, which applies kerning and shaping the measurement need not. It shall err narrow, so that a line admitted by the measurement is a line the canvas holds.
- The graphic relies upon no limit on the length of the free text of a verdict. It is for the league to declare a rectangle the longest verdicts its stewards write will fit at a size worth reading.

### Resolution of the data to be placed
- The graphic re-presents the values the textual announcement shows and never derives them by rules of its own. A change to how the textual announcement renders any of them is a change to the graphic by the same stroke.
- The name of a driver shall be resolved as it is for the lineup graphic, and their flag image searched for as it is for the lineup graphic. Where the nationality is absent the field shall be removed and a non-fatal error reported; where one is recorded, its image is resolved as the conventions above require.
- The name of a session is "Sprint Qualifying", "Sprint Race", "Feature Qualifying" or "Feature Race" for a round of the sprint format, and "Qualifying" or "Race" for a round of any other, as it is for the results graphic. A verdict of an attendance sanction concerns the round as a whole and not any one session: its session name field reads "Round", and no error shall be reported. The field is mandatory and is neither emptied nor removed for a sanction, so that a removable group a template declares for it stays drawn and its label stands over "Round". The label "Attendance Sanction" does not go into the session name field: it stands on the stage field and on the verdict kind field. The textual announcement carries that label in its heading all the same, its single line having nowhere else to put it.
- The stage of a verdict is fixed text: "Post-Race Penalty" for a verdict issued in the penalty phase, "Appeal" for one issued in the appeal phase, and "Attendance Sanction" for one enforced by the attendance module.
- The verdict kind field follows the kind of card: "Attendance Sanction" on a sanction, "Stewards' Verdict" on a penalty or a correction, in that casing, the converter not changing it. The field is optional, so a template that declares none draws all the same and is not reported. The packaged template draws its footer from it, after the fixed words naming the bot.
- The sanction is the descriptive rendering the textual announcement carries, a time penalty, a disqualification, a sacking and a move to the reserve team alike, and never the compact rendering a results graphic places in a sanction column.
- The description and the justification are placed verbatim. Where the steward entered neither, the textual announcement carries a fixed text in the place of the one absent, which the graphic carries in turn, the emphasis that message applies excluded.
- A mention of a user appearing within any text the graphic places shall be replaced by the name of the driver it addresses, resolved as the name of a driver is resolved elsewhere. The justification the attendance module composes for a sacking and for a move to the reserve team is written around such a mention and shall carry the name alone. The graphic mentions nobody; it is the message the graphic is attached to that mentions the driver the verdict pertains to.
- The team is the team the driver drove for in the session the verdict pertains to, which for a reserve driver standing in for another is the team whose car they drove and never the reserve team. The name to be placed, and the name to be normalized to search for the team image, shall be resolved as they are for the results graphic: the name of the team of the division the result records.
- A verdict of an attendance sanction names no team. Its team name field shall be emptied and its team image field removed, and no error shall be reported. A template drawing a label above them shall declare the removable group of those fields defined in the conventions above, so that the label does not stand over nothing.
- The number of the round is read from the round object and the grand prix name from the track object of the round. A round of the mystery format is drawn as the conventions above require, its race name field reading "Mystery Grand Prix".
- Where a value does not apply, the text of the corresponding field shall be emptied rather than filled with a dash. A field carrying an image is removed rather than emptied.

### Handling of mismatches between verdict and template
- Every field of this graphic is independent of the data it is filled with, and the catalogue is therefore verified in its entirety at every moment the template is verified, when it is configured, at the configuration review, at the placements review and before every generation alike. No field of it can only be verified against a division, a round or a classification.
- Each of the following is a fatal error, naming what was found to be at fault:
    - a mandatory field of the graphic that the template does not hold;
    - a mandatory field whose value cannot be determined at generation;
    - a wrapping field whose "shape-inside" property names a rectangle the template does not hold;
    - a wrapping field upon which no line height resolves;
    - a wrapping field whose rectangle declares no usable width and height.
- A flag image and a team image are each resolved as the conventions above require. As the acceptance of a nationality may be switched off entirely via "images config nationality-toggle", a verdict with no flag at all is a legitimate outcome and no error whatsoever.
- The reduction of a field below half the size its template declares, and the substitution of a font a field declares, are non-fatal and reported as such.

### Generation and posting
- Once a verdict is to be announced and the "verdicts" toggle of "images config toggle" is enabled, the image shall be generated following the rules above via modification of the SVG file, which shall then be converted to PNG and posted as an attachment of a message carrying the mention of the driver the verdict pertains to and nothing besides.
- One graphic and one message are produced per verdict, a review applying several penalties posting one of each for every penalty it applies.
- The image shall be generated on every occasion on which a textual announcement is currently posted: upon the penalty review being approved with one or more penalties applied, upon the appeals review being approved with one or more corrections applied, and upon an autosack or an autoreserve sanction being enforced. A review approved with nothing staged announces nothing and generates nothing.
- The verdict graphic is a static graphic, declared as the conventions above require, upon the second of the two grounds those conventions admit: it draws a record of a decision taken and not a view of a state, and a correction of that decision arrives as a verdict of its own rather than as an edit of the one standing.
- A verdict's message is recorded once posted, so that an amendment can replace it and disabling the results & standings module remove it, as the results specification sets out under "A verdict that was not announced shall be reported". It is never edited.
- The verdict graphic replaces the textual announcement in the verdicts channel configured for the division via "results channel verdicts" and there alone. An attendance pardon is no verdict: it is recorded in the logging channel of the server and carries no graphic, the "verdicts" toggle notwithstanding.
- Where no verdicts channel is configured for the division, or the channel is inaccessible, the verdict is not skipped: its job stops the queue, as the textual flow's does, until it is retried or discarded (results specification, "A verdict that was not announced shall be reported"). Decided 2026-10-02 with the queue.
- The generation of a verdict shall never prevent the finalisation of a review nor the enforcement of a sanction: a graphic that cannot be drawn falls back to the textual announcement, as set out below. Its posting is a job on the change queue like any other: one that cannot be posted stops the queue until it is retried or discarded, the verdicts behind it waiting, and a verdict discarded is named for the league manager to post.
- Non-fatal errors gathered during generation shall be reported in the logging channel of the server, naming the season, the division, the round, the session and the driver they pertain to, and never in the verdicts channel of a division. Where the generation was triggered by a command, they shall additionally be reported alongside its output.
- Should a fatal error be met at any step of the generation or posting of a verdict, the fallback behavior defined in the configuration section shall apply and that verdict be announced in the traditional textual manner instead. The fallback applies to a posting no command triggered; where a command did, that command shall be rejected as the conventions above require and nothing posted in consequence of it. The error shall be reported in the logging channel and, where a command triggered the generation, to the user who invoked it.
    - Where the posting of a generated image fails for a reason of the Discord service rather than of the generation, its job is tried again as the textual announcement (Constitution XIV, rule 8).
    - The "images test verdict" command is the one exception, having no textual counterpart to fall back to. A fatal error met by it shall be reported to the league manager who invoked it and no image posted.

### Test data
- The "images test verdict" command shall generate one image for each of the cases below, each a verdict of the penalty phase drawn for the division and round named, and each reported to the league manager who invoked the command and never posted to the verdicts channel of a division:
    - five seconds added to the time of a driver;
    - ten seconds added to it;
    - three seconds removed from it;
    - a disqualification;
    - no further action. Decided 2026-09-24 (#138).
- These are the outcomes the module can record and issue. An outcome the module cannot issue shall never be drawn.
- Neither a verdict of the appeal phase nor a verdict of an attendance sanction shall be drawn. Corrected 2026-09-24: the cases formerly listed one of each, which the command no longer draws.
- The driver a fabricated verdict pertains to shall be one of the drivers of the division named, and the same driver for every case of one invocation, so that the cases are read as a set of verdicts upon one driver rather than as unrelated pictures.
- The session a fabricated verdict pertains to shall be one of those the round named is run over.
- The descriptions and justifications fabricated shall include, insofar as the number of cases allows:
    - one short enough to occupy a single line of the field;
    - one filling the field to the greatest number of lines it admits;
    - one exceeding that number by a little, so that the reduction of the font size may be evaluated;
    - one exceeding it by an order of magnitude, so that the reduction past the floor and the non-fatal error it reports may be evaluated;
    - one for which the steward entered neither a description nor a justification.

## Verdict banner image generation
- A verdict banner represents no decision. It is the header of a batch of verdicts: one graphic standing above the run of verdict graphics a single review produced, naming the round the decisions beneath it were taken upon. It replaces the written heading a batch is otherwise given, as every other aspect of this module replaces a text output.
- Nothing is computed for the banner and nothing is decided for it. It draws facts the league already holds and fabricates none of them.
- The banner names no session, a single review being free to sanction an entry of the qualifying session and an entry of the race alike. The round is the finest it is drawn to.
- The banner names no driver, no team and no sanction, each of those belonging to the verdict graphic it introduces.
- The banner holds no field addressed by an ordinal and declares no collection of any kind. It is the third graphic of which this is true, beside the verdict itself and the notice of a mystery round.
- For generation of a verdict banner, the template may have the following fields, among which the mandatory fields will be verified at template file setting and before generation:
    - season_number - Optional - Field on which the season number of the server is placed
    - division_name - Mandatory - Field on which the name given to the division at "division add" is placed
    - division_tier - Optional - Field on which the tier given to the division at "division add" is placed
    - round_number - Mandatory - Field on which the human-readable number of the round the verdicts pertain to is placed as text, read from the round object definition
    - race_name - Optional - Field on which the grand prix name of that round is placed as text, read from the track object definition
    - country_name - Optional - Field on which the country of that round is placed as text, read from the track object definition
    - track_flag - Optional - Field on which an image representing the country of that round will be placed, searched for in the directory configured via "images config flag-directory"
- The banner carries no image of the track, no date of the round, no result of any session, no points, no lifecycle label and no name of a steward.

### Resolution of the data to be placed
- The number of the round is read from the round object, and the grand prix name and the country from the track object of the round, as they are for the weather graphic and for the verdict graphics the banner stands above.
- The grand prix name, the country name and the country flag stand or fall together, all three being read from the one track record the circuit name of the round matches. A round matching no record determines all three to be nothing at once: each shall be emptied, its removable group removed where the template declares one, and no error reported for any of them.
- A round of the mystery format is drawn as the conventions above require, its race name field reading "Mystery Grand Prix" and its flag resolving as the conventions require of a concealed round.
- A template shall be free to declare any, all or none of the three. The template the bot ships declares the grand prix name and the flag and declines the country name.

### Handling of mismatches between round and template
- Every field of this graphic is independent of the data it is filled with, and the catalogue is therefore verified in its entirety at every moment the template is verified, when it is configured, at the configuration review, at the placements review and before every generation alike. No field of it can only be verified against a division, a round or a classification.
- Each of the following is a fatal error, naming what was found to be at fault:
    - a mandatory field of the graphic that the template does not hold;
    - a mandatory field whose value cannot be determined at generation.
- The flag is resolved as the conventions above require. A round the server holds no track record for draws no flag at all, which is a legitimate outcome and no error whatsoever.
- The substitution of a font a field declares is non-fatal and reported as such.

### Generation and posting
- Once a batch of verdicts is to be announced and the "verdict banner" toggle of "images config toggle" is enabled, one banner shall be generated following the rules above via modification of the SVG file, which shall then be converted to PNG and posted to the verdicts channel configured for the division as an attachment of a message carrying no message text.
- The message carries no text at all, as the calendar and the two classifications of the ends of a season carry none. The banner draws the season, the division and the round, so a heading above it would repeat the graphic rather than introduce it.
- **A league shall be told what that costs.** A message carrying no text cannot be found by a search of the text of a channel, so a manager looking for the verdicts of one round has the filename of the attachment to go on and nothing besides. The filename names the season, the division and the round as the conventions above require of every generated image. This was chosen knowingly at the introduction of the banner (decided 2026-09-09) and no heading shall be posted beside a banner that was drawn. A league to whom a searchable header matters more than a drawn one shall disable the toggle and be given the header in words.
- One banner is posted per **approval**, and not per function that posts a verdict beneath it. Approving a penalty review posts its penalty verdicts and then the attendance sanctions its scoring enforced, into the same channel and for the same round; one banner shall head the whole of that, and a second shall not be raised over the sanctions. Approving an appeals review posts a banner of its own, that being a later occasion and a separate run.
- **An amendment's cards go beneath the banner its rebuild raises.** The rebuild posts a banner over each round whose verdicts it reposts, and a sanction card goes beneath the banner of the round it falls due at, the old banner coming down. Where the rebuild posts no banner for that round, the card raises a banner of its own, so that it never reads as belonging to an earlier round; the round may then show two banners, the old one standing over its earlier card.
- **A banner shall be posted only where something is to follow it.** Its posting is a job on the change queue, planned ahead of the round's verdicts, or, where the approval announces no verdict, ahead of the round's first attendance sanction card, once that sanction has been applied. An approval with no penalty, no correction and no sanction owed plans no banner and posts none. A banner over sanction cards still to be posted when attendance is turned off is not posted, attendance then posting no card for it to head. A division with no verdicts channel set, or one since deleted, does not skip the banner: its job stops the queue until the channel is set right and the job retried, or the job is discarded, as a verdict's does. A banner posted ahead of verdicts every one of which a league admin then discards stands over none.
- **An attendance sanction is a verdict and shall be headed as one.** The sanctions of one round are enforced together and announced together, so one banner shall head them. Where they were enforced by a penalty approval that already raised one, they shall fall under it. Where they were enforced by an amendment, they shall fall under the banner its rebuild raises, as set out above. Where they were enforced by the approval of a change to a season's points (decided 2026-10-06), they shall fall under the latest banner recorded for the round at which they fall due, where that banner is the last one standing in the division's verdicts channel, and raise one of their own where it is not (decided 2026-12-14, replacing the rule of 2026-10-06 that raised one only where none was recorded): a card beneath a banner with another round's banner below it would read as that round's. Where they were enforced outside a review, by "attendance sync" or by a change to a mid-season attendance penalty, they shall fall under the round's banner by the same rule, and raise one of their own where it does not stand last; that banner is the heading job of the queue, and where it cannot be sent the queue stops until the job is retried or discarded, as the heading over a review's verdicts does; the cards go out beneath none only once it is discarded. The last banner standing is judged from the bot's own record of the banners it has posted, never from the channel: a banner removed by hand still counts, and a message posted by hand is not seen, both of which only cost the reader a little ease. A sanction announced with nothing above it names no round to a reader (corrected 2026-09-09).
- The banner is a static graphic, declared as the conventions above require, upon the same ground the verdict beneath it is: it draws a record of the moment a review closed.
- A header is posted once and is never edited. Its message ID is persisted against the round, so that an amendment may take it down with the run of verdicts it heads, and so that one heading an attendance sanction may be kept where that run is replaced beneath it.
- The generation of a header shall never prevent the posting of a verdict, nor the finalisation of a review, nor the enforcement of a sanction: a banner that cannot be drawn is replaced by the written heading, as set out below, and the failure reported.
- **The posting of a header is another matter** (decided 2026-10-05, replacing the rule that a channel refusing the heading shall still be given its verdicts). The heading over a round's verdicts, drawn or written, is a job of its own, and one that cannot be posted stops the queue until it is retried or discarded, the verdicts waiting behind it, as the results specification sets out under "A verdict that was not announced shall be reported". So is the heading an approval announcing no verdict raises over its attendance sanction cards, the cards waiting behind it (decided 2026-10-06). A heading discarded lets what it would have headed go out beneath none, and is named as not posted, in the reply and in the logging channel.
- **A batch of verdicts shall be headed however the league is configured**, the toggle choosing only whether the header is drawn or written (decided 2026-09-21, reversing 2026-09-09). Where the "verdict banner" toggle is disabled, where the image module itself is disabled, or where the template is unusable, the heading naming the season, the division and the round shall be posted as message text in the banner's place. A league not drawing banners could otherwise not tell where one batch ended and the next began, every other aspect of this module falling back to the text it replaces.
- Should a fatal error be met at any step of the generation of a banner while the toggle is enabled, that same heading shall be posted as message text in its place, so that the batch is still identified where the graphic cannot be drawn.
- The posting of the written heading shall be governed by every rule above that governs the banner: one per approval, only where a verdict follows it, and heading an attendance sanction as it heads a penalty verdict.
- **A header is an aid to reading a channel and is no record of a decision** (decided 2026-09-21). It exists so that a reader may tell at a glance which round the verdicts beneath it pertain to. It carries no repost nor amendment marking, a reposted batch being headed as any other is, and a batch that goes unheaded costs a league the ease of reading its channel and nothing of the decisions themselves.
- Non-fatal errors gathered during generation shall be reported in the logging channel of the server, naming the season, the division and the round they pertain to, and never in the verdicts channel of a division.

### The banner and the verdict are separate aspects
- The banner is toggled by a toggle of its own and is backed by a template of its own. A league may draw verdict graphics without banners, banners without verdict graphics, or both, or neither.
- An unusable banner template shall never prevent a verdict being posted.

### Test data
- The "images test verdict-banner" command shall generate one image for the division and round named, reported to the league manager who invoked the command and never posted to the verdicts channel of a division.
- It fabricates nothing whatsoever, the season, the division, the round, the grand prix and the country all being facts the server already holds.
- It shall draw upon a server that has signed up no driver at all, the banner naming nobody.

### The drawing of placements under review

- The confirmation of a season's placements draws nothing before it is pressed. The placements review draws the lineup and the calendar of every division upon the data of the season, and posts no question where one will not draw; the confirmation is made upon the evidence that nothing they were drawn from has changed since. Every other graphic of the season is answered for by the checks of the image configuration, which the review and the confirmation make alike, as set out under "Errors and the rejection of input".
- The images the review draws are the output of a command. They are shown to the manager judging the season and are not the postings of the season, which are drawn again once the placements are confirmed.
- The review's pictures are drawn and posted by jobs of the change queue, after the notice that graphics are being drawn, each among the report's own messages in the division block it belongs to, in the order the review lists them, and the question follows the report; the manager is told that the review is under way, and a drawing or a post Discord refuses stops the queue as any job's does, save a picture that will not draw, which stops nothing: its section is shown as text, as above. Decided 2026-10-13; the place of each picture, 2026-11-25 (#638).
- Before the review draws a division's lineup, a portrait shall be obtained for each driver of it who has none, wherever the league takes portraits from Discord at all and whichever of the two update triggers it has chosen. A driver who already has a portrait shall not have it obtained again for the review; keeping it current is the trigger's work. The review is the one moment a season is judged upon the evidence of a drawing, and a driver seated since the last update would otherwise be judged as the placeholder the league will not see. The obtaining shall be bounded in time, and shall never withhold the review's button for its own failure. Decided 2026-09-23.
