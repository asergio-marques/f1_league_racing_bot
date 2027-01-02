# Setting up the image module

Normally the bot posts things as text. Turn the image module on and it posts pictures instead — calendars, lineups, results tables, forecasts — built from drawing files you supply.

This guide is the **order to do things in**, from a fresh install to a season running on pictures. Every command is listed at the end, under [Commands](#commands), with its options. Two documents hold the detail for whoever draws the artwork:

- **[resources/README.md](../../resources/README.md)** — what comes with the bot, and how it finds your artwork.
- **[resources/defaults/templates/README.md](../../resources/defaults/templates/README.md)** — the sixteen drawing files, one by one, and the rules for drawing your own.

You do not need to read those first. Start here.

---

## A note on two words

**Template** — a drawing file the bot fills in. Think of a certificate with blanks: the design is fixed, the bot types the names and numbers into the gaps. There are sixteen, one per kind of picture. They all come with the bot; you can restyle them later.

**Aspect** — the bot's word for *a kind of output*, like the calendar or the results table. There are nine, and each has its own on/off switch. Unfortunately the word also turns up when talking about the shape of a picture, so in this guide "aspect" always means a kind of output, and artwork gets a plain **size** in pixels instead.

---

## Before you start

**You need Inkscape on the computer running the bot.** It is the program that turns the bot's filled-in drawing into the picture that gets posted. It is free, but nothing installs it for you, and without it the module does not work at all — it does not half-work.

If Inkscape is installed somewhere unusual, tell the bot where by setting `INKSCAPE` to the full path of the program, for example:

```
INKSCAPE="C:/Program Files/Inkscape/bin/inkscape.exe"
```

**You do need a season.** A preview draws your own league — that is the whole point of it — so it needs one to draw. A season still awaiting approval is enough, and is drawn exactly as it will be once approved. With no season at all the command is refused and tells you to run `/season setup`.

Every preview takes the name of a division, and the ones drawn for a single round take its number as well. Both are required: there is nothing sensible to draw without them.

**You do need teams for five of the twelve.** `lineup`, `results`, `standings`, `attendance` and `verdict` draw a roster, so the division has to hold teams beyond Reserve. The other seven — `calendar`, `rsvp`, `verdict-banner` and the four `weather-*` — draw no team and are happy with a division that has none.

Setting the season up is covered by [the core guide](configuring-the-core-bot.md). You do **not** need drivers seated: where a division has none, the bot invents them for the picture and says so.

**You need to be able to put files on the computer running the bot.** This one catches people out: **there is no command for uploading artwork.** You cannot attach a logo to a Discord message and have the bot save it. Every drawing file and every badge, flag and photo is copied onto the bot's computer by hand. The commands only *tell the bot which folder to look in*.

If somebody else hosts the bot for you, you will need their help for the artwork and template steps. Everything else you can do yourself from Discord.

**Who is allowed to run what.** Every `/images` command also has to be run in the bot's usual command channel by someone with the usual bot role.

| Commands | You need |
|---|---|
| `/module enable images` and `/module disable images` | The **league admin role** |
| Everything else under `/images` — folders, drawing files, the on/off switches, the display settings, `view` and `test` | The **manager role** |

---

## Step 1 — Switch it on and look at something

```
/module enable images
/images test calendar
```

The bot sends you back a picture. If your server has a season, name the division — `/images test calendar division:<your division>` — and you get **your** division's calendar, with your rounds, your circuits and your dates. Start typing the name and the bot completes it for you.

If your server has no season yet, set one up first — a preview draws your own calendar and has nothing to show without one.

The calendar is the one to start with because it needs the least: no teams, no drivers, no round number. The lineup, the results, the standings, the attendance sheet and the verdict also need a team beyond Reserve, and every kind but the calendar and the lineup needs a round number as well. If a preview refuses, it names exactly which of those is missing — a wrong division name, a round the division does not have, or a team list with nothing but Reserve in it.

The first time you switch the module on, it changes nothing the bot posts yet: all nine kinds of output start off and stay off until you turn them on, which is step 6. Switching it on again later finds them as you left them: any you had on are still on and post pictures again, and the reply says so. `/images config view` shows which.

Switching it on again judges the channels of every output you left on, as step 6 describes for one being switched on. Where one is gone or lacks a permission the module stays off and the reply names it and the outputs that post there: give the bot the permission, set the channel again or switch those outputs back to text with `/images config toggle` (allowed while the module is off), then run `/module enable images` again.

> If you get a message about Inkscape instead of a picture, stop and sort that out. Nothing below will work until you do.

---

## Step 2 — Check each kind of output has what it needs

This is the step people skip, and then wonder why nothing appears. A picture needs three things besides the image module: **the module that produces it**, **a channel to post it in**, and **the data to fill it**.

| Kind of output | Needs this module on | Posts to | Also needs |
|---|---|---|---|
| Calendar | — | `/division calendar-channel` | Rounds, and tracks in your track list |
| Lineup | — | `/division lineup-channel` | Teams added with `/team add` |
| Session results | `results` | `/results channel results` | A submitted session |
| Standings | `results` | `/results channel standings` | A scored round |
| Attendance sheet | `attendance` | `/attendance channel attendance` | Attendance being tracked |
| Check-in call | `attendance` | `/attendance channel rsvp` | — |
| Weather forecasts | `weather` | `/weather channel` | — |
| Verdicts | `results` | `/results channel verdicts` | — |
| Verdict banner | `results` | `/results channel verdicts` | — |

Turn a missing module on with `/module enable <name>`. Set each channel per division — they are per division, not per server, so a league with three divisions sets three of each.

`/images config view` tells you when a module is the thing standing in the way, in as many words.

**Two bits of data worth sorting early**, because they show up on several pictures:

- **Driver nationalities**, which is where the little flags come from. A driver holds one nationality, set when a signup that gave one is approved or, with the signup module off, by a manager with `/driver nationality`, and every graphic draws it; the name they are drawn under when Discord cannot supply one comes from the signup they made for the season the graphic belongs to, or from their latest signup where they made none to it, so a driver who changed it between seasons is drawn as they were that season. The bot turns a nationality into a **country** and looks the flag up under that, so `British` draws `united_kingdom.svg`. A driver who answered the question with `other` gets the "Other" flag; a driver with no nationality recorded at all is drawn without a flag instead, and, while the nationality switch is on, the bot reports each such flag as emptied. A fake driver made with `/test-mode roster add` is drawn with the nationality its approved signup gave, the league admin answering the wizard for it, or the one `/driver nationality` set while the signup module is off, so a test roster exercises the flags as a real league does — see [Testing with test mode](test-mode.md). Whether a nationality is accepted at all is your league's call, made once and fixed for each season: see *Deciding whether nationalities are accepted* in step 3, which is best settled before you confirm the configuration.
- **Your team list**, which the lineup picture is built around entirely. See the warning in step 5.

> **A driver's name is cleaned before it is drawn.** Pictures use each driver's server display name, and anything in it a picture cannot show the way a message does is left out: emoji, Discord formatting, a role mention, `@everyone` or `@here`. A display name made of nothing else falls back to the name they signed up under, then their username. There is nothing for you to do about it. Division and team names, which you type yourself, are refused instead when they hold any of these.

---

## Step 3 — Set how dates, times and colours look

Four settings, and the nationality switch below, none of which need any artwork, so they are easy to get out of the way.

**Every command in this guide that sets something is acknowledged first and answered after:** you are told at once that the change is under way, and that message is updated with the reply, advice included. A request the bot can refuse on the spot is refused as before. If the save fails, nothing is saved, the reply says so and tells you to run the command again, and the queue goes on. Advice that follows a saved setting, such as a colour checked against your templates, can fail without undoing it: the reply then says the setting is saved and was not checked, and `/images config view` shows how it stands. The same holds for the daily portrait job: if it cannot be scheduled the setting is stored and the job is scheduled the next time the bot starts with the image module on, or when the module is next switched on, and if it cannot be removed the reply says it does nothing while the setting is off. The same holds when `/module enable images` cannot schedule it, or `/module disable images` cannot remove it: the module stays as the command left it.

| Command | What it sets | Starts as |
|---|---|---|
| `/images config time-zone` | The time zone shown on pictures. Start typing and it suggests names | `UTC` |
| `/images config time-format` | 24-hour or 12-hour clock | 24-hour |
| `/images config date-format` | Eleven formats, picked from a dropdown that shows each one written out. Short: `Sun 14 Jun 2026`, `14 Jun 2026`, `14/06/2026`, `06/14/2026`, `2026-06-14`. Written out: `Sunday 14th June 2026`, `14th June 2026`, `Sunday 14 June 2026`, `14 June 2026`, `June 14, 2026`, `Sunday, June 14th, 2026` | `Sun 14 Jun 2026` |
| `/images config fastest-lap-colour` | The colour marking the fastest lap. A `#` and six characters | `#A020F0` (purple) |

When you change the fastest-lap colour, the bot also tells you whether it will be easy to read against the background behind the fastest lap, and warns you if not. Where several shapes make up that background, you are told the figure for the hardest to read. It saves your choice either way — it is your league's look, not the bot's. Setting the colour the league already has changes nothing and measures nothing.

**Changing the zone or a format posts your calendars again.** Once the setting is saved, the calendar of every division still racing whose calendar is posted is posted again in the new style, as a picture where it can be drawn while the calendar output is on, and your reply says the calendars are being posted again. A division cancelled or finished keeps the old style until you run `/division calendar-sync` for it. Once they are up, your reply gains the **⚠️ Image notices** of the calendars, and of the check-in pictures drawn again. Setting what the league already has posts nothing. A calendar Discord refuses stops the queue for Retry or Discard, as every calendar does; if you discard one, the log names the division and tells you to run `/division calendar-sync`. If the bot could not find the calendars, the setting is still saved and the reply says to run `/division calendar-sync` for each division still racing.

> **Everyone sees the same time zone.** When the bot posts times as text, Discord shows each driver the time in their own local zone. A picture cannot do that. Whatever zone you pick here is printed on the picture for everybody, with its short name after the time. Set it to the zone your league actually races in. This is the one thing a picture tells drivers *less* clearly than the text it replaces. Each time is worked out for its own date, so a season that crosses a clock change stays right with nothing for you to do.

### Deciding whether nationalities are accepted

```
/images config nationality-toggle enable:True
```

This one switch decides whether your league accepts a nationality at all. It is **on by default**, as it always was. A driver holds one nationality: where the signup module is on, the driver gives it in the wizard, which asks for it first; where the module is off, the wizard is not there and a league manager provides it with `/driver nationality` (see [Configuring the core bot](configuring-the-core-bot.md), step 10).

- **On.** The signup wizard asks the nationality first, and a driver holding none is drawn without a flag and reported as an emptied flag, whether or not the signup module is on.
- **Off.** The wizard starts at the platform, no picture draws a flag for any driver, even one who holds a nationality, nothing is reported, and `/test-mode roster sign-up-bulk` and `/driver nationality` refuse a nationality.

Three things to know before you rely on it:

- **Set it before you run `/season config-review`.** The switch is fixed from the moment a season's configuration is confirmed until that season ends, and refused in between with *"The nationality switch is fixed for Season N now that its configuration has been confirmed."* It works with no season running or while the season is in configuration. What one season stated cannot be changed afterwards, and each season keeps whether it accepted a nationality.
- **It works whether or not the module is on, and test mode makes no difference to it.** `/module disable images` keeps its value, and a league that switches the module on later is drawn by it. Asking for the state it already holds changes nothing and says so.
- **`/images config view`, `/season config-review` and `/season placements-review` show it** as *Nationality switch: on* or *off*, and so does `/signup config view`, which names this command. They show it **with the module off** too: the view is refused as every image command is, and under the refusal says *Nationality switch: `on` — `/images config nationality-toggle` sets it, whatever the module's state.*, while both reviews post an **Image output** message holding that line alone. A league that has never configured images reads `on`.

**A fifth colour setting exists, and it is not here.** If you want each of your tiers drawn in its own colour, that needs a mark in a drawing file first — see *Giving each tier its own colours* at the end of step 5. Do not switch it on before then: with slots unset the pictures come out in the drawing's own colours, and your season cannot be approved until you set them.

The default date style includes the day of the week, which is usually the bit people actually look for.

**The written-out styles are longer, and a date field has to hold them.** `Sunday, June 14th, 2026` is over twice the width of `2026-06-14`, so a drawing whose date field was drawn tight around a short style will shrink the text to fit it. Nothing is cut off and nothing fails — but if a calendar suddenly looks cramped after you change this, that is why. Draw the field wider, or pick a shorter style.

---

## Step 4 — Put in your own artwork

There are eight folders of artwork, and **the bot is already looking in all of them.** They sit under `resources/league/` on the bot's computer, they start empty, and copying a correctly named file into one is the whole job — there is no command to run afterwards.

Anything you have not supplied is drawn from what the bot ships, so every picture works from the very first post. Most of what you get that way is a plain grey placeholder; the markers, the weather symbols, the five tyre compounds and two reserved flags are the bot's own proper artwork, because you never chose those and are not expected to draw them.

| Folder to put your files in | Holds | Size to draw at |
|---|---|---|
| `resources/league/tracks` | Circuit maps — calendar and check-in only | 120 × 120 |
| `resources/league/teams` | Team badges | 120 × 120 |
| `resources/league/drivers` | Driver photos | 120 × 120 |
| `resources/league/flags` | Country flags — drivers **and** rounds | 120 × 80 |
| `resources/league/markers` | Standings movement markers — up, down and unchanged | 64 × 64 |
| `resources/league/markers` — same folder | Marks on a standings result cell and on an attendance total | any — these stretch |
| `resources/league/weather` | Weather symbols | 64 × 64 |
| `resources/league/tyres` | Tyre compounds | 64 × 64 |
| `resources/league/division-logos` | Division logos — **optional**, and used only if you ask for one in a drawing file of your own | any — see below |

**`resources/league/` is yours and the bot never touches it.** Updating the bot cannot overwrite what is in it. That also means nothing is backing it up — keep your original artwork somewhere of your own.

**Never put your files in `resources/defaults/`.** That folder is the bot's, and updating the bot replaces it wholesale, taking anything you put there with it.

**If you want your artwork somewhere else entirely**, there is a command per folder — `/images config track-image-directory`, `/images config team-image-directory`, and so on for all eight. Most leagues never need one. Two things if you do use them: the folder has to sit inside the bot's own project folder, and anything outside it is refused with your existing setting left alone; and a folder that does not exist yet is accepted anyway, with a warning, because files put there later are picked up on their own.

### Division logos, if you want them

This folder is unlike the other seven, and you can skip it entirely — nothing the bot ships uses it.

**You have to ask for it in a drawing file.** None of the sixteen drawings the bot ships has anywhere to put a logo, so copying files into `resources/league/division-logos` on its own changes nothing. Open a drawing file of your own, add an image box with the id `division_logo` wherever you want the logo to sit, and that is what turns the folder on. Any of the sixteen kinds of picture can carry one, and you choose which — brand your standings and leave your calendar plain if that is what you want. Adding a box to a drawing file belongs to step 5 below; come back here once you have.

**One file per division, named for the division.** `Division 1` needs `division_1.svg`, `Tier 2 — Pro` needs `tier_2_pro.svg` — the same naming rule as everything else.

**A division you draw no logo for gets nothing, and the bot will not mention it.** Every other folder tells you when it fell back to a placeholder. This one does not, because having no logo is normal rather than a gap, and being told on every picture you post would be noise. The catch is that a **typo is silent in exactly the same way**: if a logo does not appear, check the filename against the division's name before you look anywhere else.

> **Renaming a division breaks the link.** The filename comes from the name, so renaming `Division 1` to `Div 1` means the bot starts looking for `div_1.svg` and your logo quietly disappears. Rename the file to match.

**Draw it at whatever shape suits you.** A drawing holds one division logo, in its `division_logo` box, and that box may be any shape. This is the one folder with no size in the table, and the shape rule in step 5 applies neither to it nor to the markers.

### Which pictures use which folder

Worth knowing before you start drawing, because it decides how much artwork you actually need:

- **Country flags** appear on nearly everything — beside a driver's name, and above a round on the standings, the attendance sheet and the weather forecasts.
- **Circuit maps** appear on the **calendar** and the **check-in call** only. Everywhere else a round is a narrow column heading, too small for a circuit outline to read, so it gets the flag.

On those two pictures a round can carry the flag, the map, both, or neither — that is decided by the drawing file, not by a setting, so it belongs to step 5 rather than here. The packaged calendar and check-in files show both.

One flag serves every circuit in the same country, so three American rounds need one file, not three.

### Naming the files

The bot works out the filename from the thing it is drawing. It trims the name, makes it lowercase, drops any accents, turns each **run** of spaces and punctuation into a *single* underscore, and drops any underscore left at the start or the end.

So a team whose shorthand is **Golf GP** needs a file called **`golf_gp.svg`**, a track called **São Paulo** needs **`sao_paulo.svg`**, and a team whose shorthand is **Juliett-Kilo** needs **`juliett_kilo.svg`** — one underscore between each word, and none trailing.

**What the name is taken from** varies by folder, and this is the part that trips people up:

| Folder | The filename comes from |
|---|---|
| Circuit maps | The track's **name** — not its short track ID |
| Team badges | The team's **shorthand** — the short name you type, not the full name drawn beside the badge. The `fallback.svg` beside them is also what a driver holding no seat gets on the drivers' standings and the attendance sheet, where the team reads `Unseated`: that one draws no notice |
| Country flags | The **country** — `united_kingdom.svg`. Never the nationality: `british.svg` is not looked for. A driver who answered `other` needs `other.svg`; one with nothing recorded draws no flag and needs no file |
| Driver photos | The driver's **Discord user ID number**. The ID never changes, where a nickname or a username can, so a photo named this way does not vanish when a driver renames themselves. **You may not have to supply these at all** — see *Letting the bot fetch driver photos* below |
| Arrows and weather | Fixed names the bot already uses — these come complete, just replace the pictures |
| Tyre compounds | Fixed names the bot already uses — `soft.svg`, `medium.svg`, `hard.svg`, `intermediate.svg`, `wet.svg`. These come complete, just replace the pictures. The `fallback.svg` beside them is not a sixth compound: it is what a driver with no tyre recorded gets |
| Standings marks | Fixed names the bot already uses — `race_p1.svg`, `race_p2.svg`, `race_p3.svg`, `race_points.svg`, `race_fastest_lap.svg`, and `qualifying_` versions of the first four. These come complete, just replace the pictures |
| Division logos | The **division's name** — `Division 1` needs `division_1.svg`. Nothing ships here but an empty picture, so a division you draw no logo for simply has none |

> **Guinea-Bissau, the Democratic Republic of the Congo and Dominica each need their own flag file now.** `Guinean`, `Congolese` and `Dominican` used to cover two countries apiece in English and could only ever resolve one — Guinea, Congo and the Dominican Republic. A driver from the other country of each pair has a nationality of their own to select — `Bissau-Guinean`, `Congolese (Kinshasa)` and `Dominican (Dominica)` — so if your league has such a driver, add `guinea_bissau.svg`, `democratic_republic_of_the_congo.svg` or `dominica.svg` alongside the flags you already supply.

> **`Palestinian` is selectable, and draws `palestine.svg`.** A driver may state it as `Palestinian`, `Palestine` or `State of Palestine`; all three record the same nationality and resolve the same one file. Add `palestine.svg` to your flag folder if your league has such a driver — like every other country flag, the artwork is your league's to supply, and without it the driver falls back to the generic flag.

### Doing one, start to finish

Say your league has a team whose shorthand is **Golf GP** — its full name might be *Golf Grand Prix Team*, but the badge is named after the shorthand — and you have its badge ready.

1. **Save it as an SVG at 120 × 120**, unless you have changed the shape of the team-badge blanks in your own drawings — in which case match whatever shape you gave them. 120 × 120 is what the drawings that ship with the bot use. Keep it simple — no filters, no clipping, and no lettering (fonts differ from one machine to the next, so draw any text as shapes). Gradients are fine. If the badge does not fill that shape, add see-through space around it until it does. The bot never pads or crops pictures for you, and a picture of the wrong shape is fitted into the blank with its edge colour smeared across the rest.
2. **Do not put any words in the artwork.** Text inside a badge can come out in the wrong typeface on a different computer. Keep lettering as shapes, or leave it out.
3. **Work out the filename**: `Golf GP` becomes `golf_gp.svg`.
4. **Copy it onto the bot's computer**, into `resources/league/teams`. That is the whole of it — the bot is already looking there, and there is no command to run. Do not put it in `resources/defaults/teams`: that folder is the bot's and is replaced when you update it. This is the by-hand step — there is no command for it.
5. **Check it worked** by running the matching preview — `/images test lineup`, say — which draws with *your* folders and tells you every file it could not find. The log channel records the same thing for real posts.

Every folder works the same way. Only the folder and the source of the name change.

> **The previews use your artwork.** They look in the folders you configured, exactly as a real post does, and fall back to the grey placeholder only where a file is genuinely missing. The reply names each one it fell back on, and the file it was looking for, under **⚠️ Image notices**, so a missing badge is something you can see and fix rather than guess at. Each kind of notice is headed in plain words (*Font substituted*, *Text set smaller*, *Artwork not supplied by the league*, *Packaged artwork stretched*, *Field left empty*, *Crop point off the canvas*, *Tier colours not applied*), repeats are counted, and a notice standing alone names its field. The log channel keeps the same block, opening with you and the preview's command.

### Letting the bot fetch driver photos

Driver photos are the one folder you can leave empty and still get real pictures. Instead of
finding and cropping a photo for every driver on the grid, you can have the bot take each
driver's profile picture from your Discord server.

**It is off until you switch it on.** Run `/images use-pfp toggle`. That is the whole of the
setup — the bot updates the photos it needs just before it draws a lineup, so the next lineup
you post has them.

**To also refresh the whole grid overnight**, run `/images use-pfp daily-toggle`. A box opens
asking for a time of day; type it and confirm. **That time is UTC**, not your local time, and
the box says so. It starts at `03:00`, and most spellings work — `3`, `03:00`, `3am`, `1530`.
Running the command again turns the daily refresh off, and needs no time. Switching the image module off stops the daily refresh too, and switching it on again starts it again at the time you set, if you still have it on. A refresh whose time came while the bot was stopped is skipped, not made late.

The confirmation is recorded in the log channel whichever way it ends. Press **⏰ Enable daily updates** and the daily refresh is on; press **Keep it**, or leave it unanswered until it lapses, and the log says that nothing was done from this confirmation and to run the command again if it is still needed, naming who opened it. The confirmation closes in place, with no buttons, saying what became of it ("✅ Confirmed. The outcome follows.", "↩️ Kept. Nothing was done from this confirmation." or that it lapsed, that nothing was done from it and to run the command again if it is still needed), and only you, who opened it, may answer it. One left open when the bot stops is recorded as lapsed at the next start. Pressing **⏰ Enable daily updates** twice saves once. If the module, the photo feature or the daily refresh changes while the box or the confirmation is open, nothing is stored and the bot tells you why. If the bot stores the setting but cannot set the overnight job going, it says so: the setting is kept and the job starts the next time the bot starts with the image module on, or when the module is next switched on, so a restart or a switch-on is what you are waiting for, not a fault in your settings.

You can have both on at once. One of the two must stay on while the feature is enabled: if
you try to switch off the last one, the bot refuses and changes nothing, because neither on
would mean no photo is ever fetched — which is what `/images use-pfp toggle` already does.

**The placements review fetches any photo still missing, whichever of the two you chose.**
`/season placements-review` shows you each lineup as your league will see it, so before
drawing one it brings down the photo of every driver in it who has none yet. That way a
driver you seated this morning is not judged as the grey placeholder just because the
overnight refresh hasn't run yet. A driver who already has a photo keeps it: keeping photos
current is the job of the method you chose. The review is the only place that overrides
your choice of *when* to fetch, and it never overrides *whether*: with the feature off, no
photo is fetched at any point.

**A few things worth knowing before you turn it on:**

- **Your own files always win.** A photo you put in `resources/league/drivers` yourself is
  never replaced. You can hand-pick photos for some drivers and let the bot fetch the rest.
- **It uses the picture the driver shows on your server** — their server profile picture if
  they set one, otherwise their ordinary Discord picture.
- **A driver with no picture of their own gets the grey placeholder**, exactly as before.
  Discord's coloured default is not a photo, and the bot does not treat it as one.
- **The pictures arrive square**, because that is how Discord stores them. The circle you see
  in Discord is the app's own cropping, not part of the file.
- **They are trimmed to fit your portrait blanks**, keeping the middle and taking the same
  amount off each side. Square blanks — what the bot's own drawing uses — take the picture
  whole. Re-shape your portrait blanks later and every fetched picture is redrawn to match at
  the next refresh, with nothing for you to do.
- **A driver who removes their Discord picture** loses the fetched photo too, and goes back to
  the placeholder at the next lineup.
- **A driver deleted when the season ends** — one who never raced — takes their fetched photos
  with them. A photo you put there yourself stays.

`/season placements-review` shows all three settings, so you can confirm what is on before a season
starts. `/images config view` shows them at any time while the module is on.

### The stand-in picture, and where it comes from

If the bot cannot find the right file, it uses a `fallback.svg` — the plain grey placeholder — and notes in the log which one was missing.

**You do not have to supply one.** The bot looks in two places, in this order: the folder you configured, and then the folder the bot ships for that kind of picture. So a folder holding eight of your ten team badges still draws every picture — the two without a badge get the bot's placeholder, and the log names them. Put a `fallback.svg` in your own folder only when you would rather your placeholder was used than the bot's.

The bot's folder is consulted for a **stand-in and nothing else**. A file sitting there under one of your teams' names is never drawn for you: you get what you supplied, or a placeholder, and never someone else's artwork by accident.

**What the bot named, the bot supplies** — the one exception, because you never chose those
pictures in the first place. Where one of them is missing from your folder the bot draws its
**own correct picture** for that value, not the grey placeholder: its folder is searched for
your missing value by name, and only then for a placeholder. Two kinds of thing qualify:

- **the markers, the weather symbols and the tyre compounds**, every one of them, since every
  value those three can ever be asked for is the bot's own. There are five compounds — soft,
  medium, hard, intermediate and wet — and a qualifying submission naming anything else is
  sent back rather than recorded, so the bot can always draw the right one;
- **two reserved filenames** — `mystery.svg` and `other.svg` — inside folders that are
  otherwise yours: a round whose circuit is kept secret, and a driver who chose no
  nationality in particular.

Your own file always wins where you supply one; this only ever fills a gap. It does **not**
extend to the rest of those folders — a country you have not drawn a flag for still gets the
grey placeholder, because that flag is yours to supply.

**If neither folder has one, the bot gives up on the picture and posts the text instead.** It will not post a card with a hole in it. Since a `fallback.svg` ships in every folder the bot brings, you reach this only by pointing a kind of picture at a folder of your own *and* deleting the bot's.

Three filenames are spoken for: `fallback.svg`; `mystery.svg`, in **both** the track folder and the flag folder, used for a round whose track — and so whose country — is kept secret; and `other.svg`, in the flag folder, for a driver who chose no nationality in particular. All of them come with the bot. Replace the pictures if you like, but keep the names.

> **The markers folder has two stand-ins, not one.** It holds the 64 × 64 movement markers alongside the standings and attendance marks, which stretch to whatever cell holds them, and no single placeholder can be right for both shapes. So a missing `position_change_gained.svg`, `position_change_lost.svg` or `position_change_none.svg` draws `position_change_fallback.svg`, and a missing standings or attendance mark draws `standings_attendance_fallback.svg`. A plain `fallback.svg` you put there is still read, but only after whichever of the two matches.
>
> Name yours for the shape it stands in for. Your folder's stand-in is checked *before* the bot's own copy of the missing file, so one unnamed `fallback.svg` in `resources/league/markers` would be drawn for a missing arrow and a missing podium plate alike — in preference to the bot's correct artwork for either.

---

## Step 5 — The drawing files

Sixteen of them, one per kind of picture, and they all come with the bot. You can leave every one alone to begin with and restyle them later.

That folder is `resources/defaults/templates`, and `/images config template-directory` moves it. **It does not behave like the artwork folders in step 4, and the order matters:**

1. Put the drawing files in your new folder first — at least the ones your switched-on outputs need. Copying all sixteen is the simplest thing to do.
2. *Then* run `/images config template-directory`.

The command checks every drawing your switched-on outputs need before it stores anything, exactly as `/season placements-review` does. If any is missing or unusable it **refuses** the change, tells you which ones and why, and leaves your existing folder in force. A drawing for an output you have switched **off** is not required — that output posts as text and draws nothing — and switching it on later checks its own drawings at that point. An empty artwork folder is harmless — the bot falls back to what it ships — but there is nothing behind a missing drawing file, so a half-filled folder would stop every picture being produced at all. That is why this one is checked and the other eight are not.

It must still sit inside the bot's own project folder.

To use your own drawing file, put it in that folder and name it:

```
/images template calendar          filename: my_calendar.svg
```

| Command | File it uses by default |
|---|---|
| `/images template calendar` | `calendar_template.svg` |
| `/images template lineup` | `lineup_template.svg` |
| `/images template results-qualifying` | `results_qualifying_template.svg` |
| `/images template results-race` | `results_race_template.svg` |
| `/images template standings-drivers` | `standings_drivers_template.svg` |
| `/images template standings-constructors` | `standings_constructors_template.svg` |
| `/images template attendance` | `attendance_template.svg` |
| `/images template rsvp` | `rsvp_template.svg` |
| `/images template weather-p1` | `weather_p1_template.svg` |
| `/images template weather-p2` | `weather_p2_template.svg` |
| `/images template weather-p3` | `weather_p3_template.svg` |
| `/images template weather-p2-sprint` | `weather_p2_sprint_template.svg` |
| `/images template weather-p3-sprint` | `weather_p3_sprint_template.svg` |
| `/images template weather-mystery` | `weather_mystery_template.svg` |
| `/images template verdicts` | `verdicts_template.svg` |
| `/images template verdict-banner` | `verdict_banner_template.svg` |

**The bot checks the file before it accepts it.** If the name does not end in `.svg`, if the file is not in that folder, if it is damaged, or if it is missing something the picture needs, the command says no and keeps your old file. It tells you which of those it was. You cannot break things by naming the wrong file — the bot simply refuses it.

Before you edit a drawing file, read [What a drawing file has to hold](../../resources/defaults/templates/README.md#what-a-drawing-file-has-to-hold). It explains how the blanks are labelled so that the bot can find them, and where each picture's blanks are listed.

> **Changing the lettering is a drawing-file job.** There is no command for the font. Open the drawing,
> find `font-family`, and change it. You can put it on a single blank, on a group of them, or on the
> drawing as a whole, whichever suits — a blank that names no font of its own uses the one from whatever
> it sits inside, just as your drawing program treats it, and a blank that names its own wins. The files
> that come with the bot name theirs once, on the drawing as a whole, so a single edit changes all the
> lettering in the file.
>
> **List more than one, best first.** `Inter, 'Segoe UI', 'DejaVu Sans', Arial, sans-serif` means "Inter if
> this machine has it, otherwise Segoe UI, otherwise DejaVu Sans", and so on down the list. That list is the
> whole of the arrangement — there is nothing else to set up, and the bot works out how much room a name
> needs using the very same font the picture ends up drawn in. Finish the list with a general word like
> `sans-serif` and the machine has the last word, which it answers differently on Windows and on Linux; so
> if you want your pictures to come out the same wherever they are drawn, name a font that is installed on
> every machine that will draw them. Either way the picture still gets drawn, and the log channel tells you
> which font actually stood in.

> **The lineup drawing works as it comes, like all the others.** It numbers its team blocks — block 1 draws whichever team is first in the division, block 2 the second, and so on — so the same file suits any league. The team's full name and its badge are the only things that change from block to block. The one that comes with the bot has room for eleven teams of two drivers each, plus ten reserves.
>
> **If your league does not put reserves on its lineup, draw none.** A drawing file with no reserve block at all is perfectly good: the picture then never shows reserves, however many your division is carrying, and the bot does not complain — leaving the block out is how you say you do not want it. Ten is only what the shipped file guesses; draw more if your league carries more. What you cannot do is draw *some* and then carry more reserves than you drew room for, which is refused like any other overflow.
>
> Teams appear **alphabetically by full name, ignoring case**. A team you add or rename may therefore stand in another block in the next season's lineup; the team list is fixed while a season has divisions, so nothing already on the picture moves.
>
> **Your divisions can differ however you like** — different teams, different numbers of them, different numbers of seats. One drawing file serves them all, and season review no longer asks them to match. It only speaks up when a division has more teams, or a team more drivers, than your drawing has room for, and then it names them.

> **Deciding how a round is pictured is a drawing-file job.** On the calendar and the check-in call, the flag blank and the circuit-map blank are separate and both optional: keep both, drop one, or drop both, and the calendar decides it round by round. The files that come with the bot keep both, so you can see each and delete what you do not want. The other pictures get the flag and have no map blank to give them — a drawing file that adds one is refused.

> **Your calendar needs a cancellation overlay on every round.** When you cancel a round, the bot reposts the calendar with that round covered, so a calendar drawing must say what "covered" looks like. Give every round an element with the id `round_<x>_cancelled` — usually a group holding a panel the size of the round's card and a word across it. Put it **last** in the round's group so it lies over everything else, and keep it inside the round's own space, above its crop point. The bot leaves it on a cancelled round and removes it from every other, so leave it visible in your file. The calendar that comes with the bot draws an almost opaque panel with **CANCELLED** across it; copy that if you want a starting point. It is **required**: a calendar drawing missing it for any round is refused when you name it and at every review, so a calendar of your own made before this change needs one added before the bot will accept it again.

> **A standings grid or an attendance sheet may veil a cancelled round's heading too.** Give a round's heading an element with the id `round_<z>_cancelled` — a group or a shape that covers the heading's number and flag — and the bot keeps it on a round that has been cancelled and removes it from every other; the number and flag are filled all the same. It is **optional**: a template without it draws a cancelled round as it draws one not yet raced, and is accepted. Where you draw it is checked as the calendar's is: **last** in the round's group so it lies on top, inside `round_<z>_group`, and big enough and near enough to cover the heading. A grid is cut across, so the overlay must be **left** of that round's `round_<z>_horizontal_crop_point`, not above it. The three drawings that come with the bot veil every round with a dark panel and a red cross. Whenever you cancel a round, a division or the season, the latest standings and attendance sheet are posted again with the cancellation drawn on them.
>
> **Where you put it is checked too.** The bot never moves, resizes or restacks your overlay — it only keeps it or removes it — so it refuses a drawing whose overlay is drawn before the round's other fields (it would end up underneath them), sits outside `round_<x>_group`, falls at or below that round's crop point, or is too small or too far off to cover the round's fields. That last one is the mistake that catches people: copying round 1's overlay into every other round and forgetting to move it. The refusal names the round and what is wrong. An overlay drawn as freehand paths declares no box for the bot to measure, so only the first three are checked on one.

> **A picture of your own inside a drawing file must actually be on the machine.** Your league's
> crest in a corner, a sponsor strip, a watermark — draw whatever you like, and the bot leaves all
> of it alone. The one thing it does check is the *link*: if such a picture points at a file that is
> not there, the drawing is refused and you are told which one and what it was looking for. That is
> because the converter says nothing whatever about a link it cannot follow — it puts a broken-image
> mark where your picture should be and reports success — so without the check the first anyone
> would know of it is your league looking at the result. Point it at a path inside the bot's own
> project folder; a path written without a leading slash is read from there.

> **The blanks for one kind of picture all have to be the same shape as each other.** The shape itself is yours to pick — draw every flag blank on a drawing at 2:1 and the bot is content. What it refuses is a drawing where they disagree: twenty-three flag blanks at 2:1 and one square. It names the odd one out, what shape it is, and what shape the rest are. The reason is that you supply one file per country, and it goes into every flag blank there is — so if two blanks differ, that file does not fill one of them and no artwork of yours could put it right.
>
> Two things follow. **The bot does not compare one drawing against another**, so if you change a blank's shape, change it in every drawing that uses it — flags appear on fifteen of the sixteen. And **the bot's own stand-in pictures keep their original shape** (flags 3:2, the rest square), so after you re-shape a kind, anything you have not drawn yourself is drawn whole with its edge colour carried across the room left over, and the bot reports it among the notices of the graphic. The sizes are in [Authoring your own assets](../../resources/README.md#authoring-your-own-assets).

> **The weather drawings have a minimum.** Phases 2 and 3 each have two versions — one for sprint weekends, one for everything else — because a sprint weekend has more sessions to show. If a file does not have room for enough sessions, the bot refuses it straight away and tells you how many it needs. Having room to spare is fine; the extra is simply hidden.
>
> **A forecast must have a blank for the grand prix name.** `race_name` is required on all five phase drawings; the circuit name, `track_name`, is optional beside it. A drawing that names only the circuit is refused when you name the file and again at `/season placements-review` — a circuit that hosts two grand prix in one season does not tell your drivers which round they are looking at. The shipped files carry both, the grand prix on the headline and the circuit beneath it.

> **You do not need a spare picture of your own.** When the bot cannot find the file for a particular team, circuit or flag, it uses a stand-in — yours if you put a `fallback.svg` in that folder, and otherwise the one that comes with the bot. So a folder holding eight of your ten team badges still draws every picture: the two without a badge get the stand-in, and the bot tells you which ones. Add a `fallback.svg` of your own only if you would rather your stand-in was used than ours.

> **Spare rows can be cut off the bottom, if you tell the drawing where to cut.** A standings, attendance or results drawing with fifty rows gives a division of twenty thirty rows of empty space. To avoid that, give each row a blank called `row_<x>_vertical_crop_point` — a zero-height shape whose **`y` is the height you want the picture to end at when that row is the last one filled** — and put anything you draw *below* the rows, such as a caption or a legend, in a group called `footer_group`. The bot then cuts the picture at that row and carries the caption up to sit beneath it.
>
> The lineup drawing does this on its **teams** — `team_<x>_vertical_crop_point` — so a division fielding five teams is not drawn on a canvas built for eleven. Its reserve block sits inside `footer_group` alongside the caption, which is what keeps the reserves under the last team instead of stranded at the bottom.
>
> Put the **last** row's crop point at the height the file itself declares, so a full division is still drawn whole. The two go together and both are optional: leave them out and your drawing works exactly as it always did, at full height. The drawings that come with the bot have both. Anything lying wholly below the rows and outside `footer_group` is cut off, so put it in the group or move it above the rows. Something that *crosses* the cut, though, is not cut off — see the next note.

> **A line ruled *down* the rows is a different case, and the bot shortens it for you.** The separators between the round columns of a standings grid or an attendance sheet have to run past every crop point. Draw one ending where you want it on a full-size picture — just above the caption band — and on a short one its lower end comes up by exactly what the cut removed, so it ends in the same place relative to the band.
>
> **The same cut sideways, for the round columns.** A sheet drawing a column per round is built for a long season; a division running fewer left the surplus columns' width standing empty. Give each round a `round_<z>_horizontal_crop_point` and the bot narrows the picture to the rounds the division actually holds. This one is a shape with a **width**, because two positions matter: its `x` is the right edge of that round's column, and where its width ends is where the canvas should end. Everything drawn past that `x` is carried in — on the attendance sheet that is the sanction divider, its heading, every row's sanction text and the points-limit plate, all of which keep their place beside the last round. Make the last round's crop point *end* at the width the file declares. The drawings that come with the bot have these on all twelve of their columns.
>
> It does not matter much how your editor wrote it: a line, a rectangle, or a rule drawn with the pen tool as a single straight stroke all work, and so does one sitting inside a group the editor has positioned. Three things are left alone. Anything inside `footer_group`, because that group moves as a whole. Anything you have scaled or rotated, where the numbers in the file are no longer the numbers on the canvas. And a pen stroke that draws more than one straight vertical line — a curve, a diagonal, a rule with a foot on it — which the bot will not guess at. Any of those simply reaches the bottom of a shortened picture, as everything did before.

> **The standings grids mark out their race cells, and the marks are files you can replace.** Both standings drawings show where the season's results fell: a gold, silver or bronze plate behind a podium finish, a green tint behind any other points finish, a small purple triangle in the **top-left** corner for the fastest lap, and a gold, silver, bronze or green triangle in the **top-right** for where the driver **qualified**, each a shade darker than the plate of the same placing. The drawings that come with the bot do this already.
>
> **To change how a mark looks, replace its file.** They live in `resources/league/markers`, beside the movement markers and the attendance marks:
>
> | File | Drawn for |
> |---|---|
> | `race_p1.svg` `race_p2.svg` `race_p3.svg` `race_points.svg` | The race result — a plate behind the number |
> | `race_fastest_lap.svg` | The fastest lap — top-left corner |
> | `qualifying_p1.svg` `qualifying_p2.svg` `qualifying_p3.svg` `qualifying_points.svg` | The qualifying result — top-right corner |
>
> Drop your own in under one of those names and it is drawn; leave the folder empty and the bot's own marks are used. There is no command and no colour setting for this — it is artwork, like your team badges.
>
> **The qualifying mark sits on the race cell**, in the corner nearest the small raised number it stands for. That number shares one run of text with the race result and has no fixed position, so nothing can go *behind* it — a corner of the cell can, which is what makes qualifying markable at all. A cell showing all three marks at once is a win from pole with the fastest lap.
>
> **These marks stretch to fit the cell**, unlike the rest of your artwork, where the size in the table above is a rule. A cell is a slightly different shape on the drivers drawing than on the constructors one, so draw something that survives being squashed a little — a rectangle or a corner shape does, a circle turns into an ellipse. The movement markers sharing the folder are unaffected and are still drawn at 64 × 64: it is the slot in the drawing that stretches, not the folder. **Only a marks or markers blank may be told to stretch.** If you draw your own file and tell a driver photo, badge, flag or circuit blank to stretch, the bot refuses the drawing file and names the blank — a photo blank set to stretch would draw every face in your league distorted, and no artwork could put that right.
>
> **The numbers on top stay in the drawing file.** A picture cannot colour text laid over it, so the ink is still a `.highlight_p1_text` rule in the drawing's stylesheet, with `.highlight_p1_sup_text` for the small qualifying number raised beside the result — which sits on the plate and would otherwise stay grey. Name no rule and the number keeps the colour it already has.
>
> **Only the plate decides the ink.** Neither corner mark does. They sit in a corner and the numbers sit inboard over the plate, so the plate is the only thing you read them against — a fastest lap on a gold plate still takes the gold plate's dark ink, and would be unreadable if it took the mark's.
>
> **Don't want one of these marks? Supply an empty picture.** Deleting the file does *not* turn a mark off — these nine names are the bot's own, so an absent file just means the bot draws its version, the same way the markers and weather icons work. What does turn one off is a **fully transparent SVG** saved under that name:
>
> ```svg
> <svg xmlns="http://www.w3.org/2000/svg" width="128" height="56" viewBox="0 0 128 56"/>
> ```
>
> Put that in `resources/league/markers/race_points.svg` and points finishes stop being marked, while podiums and fastest laps carry on. Do it for all nine and nothing is marked at all.
>
> **To remove the feature outright**, take the `..._background` and `..._fastest_lap` slots out of the drawing file. The grid then draws exactly as it did before any of this existed — which is also why an older drawing of your own keeps working untouched.
>
> **What counts as a points finish is whatever your points configuration pays for**, so this follows your league rather than a fixed top ten. The fastest lap is only marked where your configuration actually awards a fastest-lap bonus for that session and the driver finished inside any position limit you set: a league that awards none marks nothing, which is right rather than broken. A driver disqualified from a win is drawn `DSQ` and gets no gold.
>
> **A qualifying position counts as a points one if your configuration pays for it.** A league that awards no qualifying points sees no qualifying mark below the podium, and one awarding none at all sees no qualifying mark whatever — the same rule as the race, applied to the session before it.

> **The attendance sheet marks a driver closing on the limit.** If you have set an auto-reserve or an auto-sack threshold, the sheet draws a wash behind that driver's total: **amber** for anyone **within two points** of the limit, **red** once they have **reached** it. Both are drawn at the same weight and told apart by colour. A total of zero is never marked, however low you set the limit, and setting no limit marks nobody.
>
> They are two more files in `resources/league/markers`, and they work exactly as the standings marks above do — replace one to redraw it, save a fully transparent SVG under its name to switch it off:
>
> | File | Drawn for |
> |---|---|
> | `attendance_limit_near.svg` | A total within two points of the limit |
> | `attendance_limit_reached.svg` | A total that has reached it |
>
> **The sheet shows one limit, because you can only set one.** Auto-reserve and auto-sack refuse each other, so the sheet has a single plate that names whichever you set — `RESERVE AT 5`, `SACKED AT 8` — and the marks are measured against that same number. Set neither and the plate leaves the picture entirely rather than standing there empty. If you have re-laid an attendance drawing of your own, it wants one `limit_group` holding `limit_label` and `limit_value`, and a `row_<x>_points_background` slot behind each total; the older pair of `autoreserve_*` and `autosack_*` blocks is no longer read.

> **The standings drawings got wider.** They are now 1828 px across, from 1200 and 1128. The old columns could not hold the widest thing a cell can be asked to show — a `DSQ` with another outcome raised beside it — so it ran over into the next round, and nothing said so; each session column is 54 px wide now. The last 100 px of that is the team column, which a team's full name needed (#381) — the results, lineup and attendance drawings gained the same 100 px for the same reason. If you have re-laid a standings drawing of your own, give your columns the same room; nothing can check this for you.

> **The two standings drawings and the attendance sheet name an occasion now, not a round.** Those
> three used to carry a `round_number` slot with the word `ROUND` drawn beside it as artwork. They
> now carry one slot, `classification_label`, holding the whole phrase: `After Round 10` after a
> round, `Opening Classification` when the season is approved, `Final Classification` when it
> completes. The word had to stop being artwork — artwork has no id, so the bot could not reach it,
> and a heading it cannot reach can only ever say one of the three.
>
> **If you have re-laid any of those three, rename the slot before your next season.** Give the text
> the id `classification_label`, delete the `ROUND` lettering next to it, and give it room for a
> phrase rather than a two-digit number. It is required on all three, and `round_number` is no
> longer read on any of them — `/images config template-directory` checks every drawing your switched-on outputs
> need at once and refuses the whole change while one still declares the old slot, so you find out then rather than
> at season approval. The results, check-in, weather and verdict drawings keep `round_number` unchanged; those are always
> about one round.
>
> Two slots empty themselves on these three when the season is at one of its ends. `race_name` is
> blank on both — no grand prix has been run at the opening, and the final sheet is about the season
> rather than the last race — and on the standings, `result_status` is blank at the opening too,
> there being no results yet for it to name. Neither is reported as a problem: that is the picture
> drawing what is true.

**Make room for your biggest season.** Where the drawing file sets the limit — table rows, calendar rounds, reserve seats — the bot will refuse to go past it rather than quietly leaving someone off. The one exception is a reserve block you left out altogether, which is a decision rather than a limit and is honoured in silence. If your calendar drawing has room for 22 rounds, `/round add` will stop you at 23. Spare room costs nothing, as unused slots are hidden.

> **Marking the background behind the fastest lap.** The bot tells you how readable the fastest-lap colour is only against the shapes your race results drawing marks for it. Add the class `fastest-lap-background` to every shape that lies behind the fastest-lap times of the rows — the canvas, and any band behind a row. The shipped race drawing marks its canvas and its row bands. Leave off a plate that sits behind something else, such as the block at the top right of the shipped drawing. Where you mark several shapes, the bot measures the colour against each and reports the lowest. A marked shape needs a plain colour (`fill="#14171C"`, or one in the stylesheet); a gradient or a missing fill makes the reading "could not be measured". With a colour per division on, only a division whose colour for that shape cannot be read goes unmeasured, and the others are still reported. A drawing that marks nothing is also told the contrast could not be measured. The colour itself is saved either way.

### Giving each tier its own colours

You can run **one** drawing file across every tier and have each of them drawn in its own colour, instead of keeping a separate set of files per division. Like division logos, nothing the bot ships uses this and it stays off until you turn it on.

Do it in this order. Turning it on before the colours are set leaves pictures in the drawing's own colours and holds up your season's approval.

**1. Mark the drawing file.** Pick the elements you want to follow the tier and add a class naming a *slot*:

```xml
<rect fill="#3DD6F5" class="colour-fill-accent"/>
<path fill="none" stroke="#3DD6F5" class="colour-stroke-accent"/>
<stop stop-color="#3DD6F5" class="colour-stop-accent"/>
```

`colour-fill-` paints the fill, `colour-stroke-` the stroke, `colour-stop-` a gradient stop. `accent` is a name you invent — anything up to 64 characters of lower-case letters, digits, `-` or `_`. Put the class on a group and everything inside it follows.

**The slot needs a colour to fall back on.** The class only takes effect once a colour is set and the feature is on; a class on its own draws black in an editor. Either leave the literal on the element, as above, or — better if you are slotting more than one or two colours — declare the default once in the drawing's stylesheet and let the class carry it everywhere:

```xml
<style>
  .colour-fill-accent { fill:#3DD6F5 }
  .colour-fill-ink    { fill:#F4F7FA }
</style>
...
<text class="colour-fill-ink">Driver Name</text>
```

That states each colour once instead of on every element. No drawing that comes with the bot marks a slot. Either way the file still opens in Inkscape drawing its own colours.

> **Every slot you mark is one you must then set, for every division.** Slotting your whole palette means ten colours per tier before anything posts. Mark what you actually want to vary.

**2. Set a colour for every division, for every slot you marked.**

```
/images config per-tier-set-colour division:Division 1 slot:accent colour:#3DD6F5
/images config per-tier-set-colour division:Division 2 slot:accent colour:#A78BFA
```

The division name completes as you type. Set it even for the tier you want left in the colour the drawing already carries — give it that colour explicitly. There is no command to clear one.

**Ten commands a tier is tedious, so two commands take them in bulk.**

```
/images config per-tier-bulk-colour division:Division 2
```

opens a form. Paste one `slot colour` per line — `accent #A78BFA` — and they all go in together. Lines starting with `#` are ignored, so you can paste the tool's output whole without tidying it first. If the image module is switched off while the form is open, the submission stores nothing and says so; the same goes for the pasted form of the import below.

```
/images config colour-xml-import
```

does several tiers at once. Attach an XML file, or leave `file` off and paste the payload into the form:

```xml
<palettes>
  <division name="Division 1">
    <colour slot="accent">#3DD6F5</colour>
    <colour slot="ink">#F4F7FA</colour>
  </division>
  <division name="Division 2">
    <colour slot="accent">#A78BFA</colour>
  </division>
</palettes>
```

> **A slot you leave out keeps the colour it had.** Both are merges. Pasting three colours corrects those three; it does not wipe the other seven.

> **One bad tier does not spoil the rest.** Each `<division>` is taken on its own: a block with a colour it cannot read, no name, or the same name twice (spelt differently if you like: "Division 1" and "Division-1" are one tier) is skipped and reported, and the others still import. A tier is never left half-set. A file that is not valid XML at all is refused outright.

Both tell you exactly what went in and what did not. A division name with no letter or digit in it cannot be stored under, so it is refused (a block in an import is passed over like any other bad block). Colours that are all held already change nothing, and the bot says so.

**Choosing the other nine, once you have picked the accent.** If you have slotted a whole palette, the grounds and the inks want to agree with the tier's accent without becoming coloured themselves. Two rules make that reliable, and both were arrived at by rendering the alternatives rather than by eye:

- **Give every colour your accent's hue.** Not an offset from it, and not a rotation by however far the accent moved from the drawing's own — a fixed angular offset does not mean the same thing at different points of the colour wheel. Turning the greys by the same angle as a cyan-to-violet accent lands them in *red*, which is not a colour anyone chose.
- **Keep each colour's own lightness, and cut its colourfulness to about a third.** The lightness steps are what the sheets are built on; changing them is what makes text hard to read. Colourfulness is different: greys that keep their original amount of it look neutral in blue and tinted in violet, because the eye reads a cool grey as plain and a warm one as coloured. A third is the setting that looks as neutral in any hue as the drawings do in blue.

`tools/tier_palette.py` does both for you — see *Working out a tier's palette* below.

**3. Turn it on.**

```
/images config per-tier-colour-toggle enable:True
```

It tells you straight away if any slot is still unset, and for which tier.

> **A slot left unset holds up your season.** The picture is still drawn, with that slot in the colour the drawing itself carries. It is reported by `/images config view` and by `/season placements-review`, counts against every output that uses that drawing, and will refuse the approval of a season. That is deliberate: otherwise a tier would quietly go without its colours.

**Names, not divisions.** A colour is remembered against the division's *name*, so it survives into next season — but renaming a division loses its colours, exactly as it loses its logo.

**Check it before you trust it.** `/images test` draws a preview for a division you name, in that tier's colours. Use it on two different tiers and compare.

**A change of tier colours is not measured against the fastest-lap colour again.** The contrast you were told in step 3 was measured when you changed the fastest-lap colour, in the colours the tiers had then. Changing a tier's colours afterwards does not repeat it, and setting the fastest-lap colour to the value it already holds changes nothing. To measure again, change the fastest-lap colour: with per-tier colours on, the bot measures the background in every tier's colours and names the tier it is hardest to read on — or tells you it is the same for every tier.

### Working out a tier's palette

Ten colours per tier is a lot to choose by hand, and choosing them badly is easy. `tools/tier_palette.py` takes one accent and works out the rest, applying the two rules above:

```
python3 tools/tier_palette.py --division "Division 2" --accent "#A78BFA"
```

It reads the palette out of **your own drawing** — the `.colour-fill-…` rules its stylesheet declares — so it works with whatever slots you invented and whatever colours you drew them in. It prints the `/images config per-tier-set-colour` commands ready to paste, one per slot.

**Do several tiers at once** by repeating the pair, and it writes the XML for `colour-xml-import` instead:

```
python3 tools/tier_palette.py \
    --division "Division 1" --accent "#3DD6F5" \
    --division "Division 2" --accent "#A78BFA" > palettes.xml
```

One `--accent` per `--division`, in the same order. With one division it prints the block for `per-tier-bulk-colour`; with several, the XML. `--format` overrides that — `commands` gives you one slash command per slot, which is what you want when changing only a colour or two.

Pass `--template` to read a drawing other than the first it finds, and `--chroma` to make the greys more or less colourful than the default third — `--chroma 0` leaves them perfectly neutral and lets the accent carry the tier alone, which is the safest choice if your accent is an unusual hue.

It changes nothing by itself. It prints commands; you run the ones you want.

> **Keep your accent colours cool if you use the packaged marks.** The bot's own podium, fastest-lap and attendance-warning artwork is gold, amber and red, and it reads as a warning because nothing else on the picture is warm. A tier whose accent is amber or red will pass every check here and still make those marks look like decoration.

---

## Step 6 — Choose which outputs become pictures

```
/images config toggle aspect:<which output>
```

Nine switches. `aspect` is a dropdown, so you pick rather than type; its nine entries are **Calendar**, **Lineup**, **Session results**, **Standings**, **Attendance sheet**, **Check-in call**, **Weather forecasts**, **Verdicts** and **Verdict banner** — the same names `/images config view` and `/season placements-review` use for them. All start off the first time the module is switched on; switching it on again later keeps each as you left it. Each one swaps that output between a picture and the text the bot has always posted.

Switching the **Calendar** output on or off posts the calendars already up again in the form the switch gives them, a picture or text, for each division still racing, as a change of the zone does, and your reply gains the notices of the calendars drawn. A cancelled or finished division's calendar stays as it was until `/division calendar-sync`. A calendar already posted is posted again too when you amend one of its rounds with `/round amend`, or cancel one.

It is a **toggle**, not an on/off setting: run it on something that is off and it comes on, run it again and it goes back to text. The bot reads the output's state when you run the command and asks for the opposite one, so two presses made before the first was carried out ask for the same thing: the second is refused as a repeat while the first waits, and answers that nothing changed if it still got through.

**Switching one on checks its drawings first, and refuses if they are not right.** You are told what is wrong and the output stays off. That is on purpose: an output switched on over a broken drawing posts text where your league expects a picture, and it holds up your season's approval as well. Switching one **off** is never refused — text needs no drawing, so you can always go back to it.

**It checks the channels it posts to as well.** Before an output comes on, every channel it posts to that you have set is looked at, counting the output as a picture: it must still be on the server and give the bot every permission its use needs there, Attach Files included. The lineup and the calendar post to the division's own channel and to the bot command channel. Where one is gone or lacks something, you get a line for each such channel, saying what it lacks, and the output stays off. Give the bot those permissions or set those channels again, then run the command again. Where the bot cannot tell, nothing changes and you are asked to run it again. The channels of a module that is off, of a cancelled division and of a finished season are passed over.

**Going back to text works even while the module is off,** and so does `/images config nationality-toggle`, the second command allowed then; `/images config view` is refused but states the nationality switch beneath its refusal. Switching one on does not: switch the module on first. Switching off judges nothing.

**What you leave switched off costs you nothing.** A missing or broken drawing behind an output you have not switched on does not stop a season being approved: nothing would ever post it. `/season placements-review` still names it, as a ⚠️ rather than a ⛔, so you know it is there before you decide to switch that output on.

This comes last on purpose. Switching something on before its drawing file is big enough is what causes problems; by now everything is in place.

Two of the nine *add* a picture rather than replacing anything, so switching them on takes nothing away from what your drivers read today.

- **The check-in call.** The message, the roster and the buttons all stay exactly as they were. Changing the zone or a format later draws each standing call's picture again on the same message, except in a season that is completed or cancelled, whose calls are left as they are; if one cannot be drawn, the old picture stays and the log channel names the call. Your reply gains the notices of the pictures drawn again, those of one that could not be drawn included.
- **The verdict banner.** It draws the header above the run of verdicts a review produced, naming the season, the division and the round — and the grand prix and its flag where your track list has a record for that round's circuit; a mystery round's banner reads `Mystery Grand Prix` under the mystery flag. Leave it off and you still get the header, written as plain text instead of drawn. **You only ever see one where something follows it** — approve a review with nothing staged, or finish a round where nobody was penalised and nobody hit an attendance threshold, and no header is posted.

**Verdicts and the verdict banner are two separate switches, and you want to know why before you use them.** The banner heads the batch; the verdict pictures are the decisions inside it. You can have either without the other. Keeping them apart also means a banner drawing that will not load can never stop a verdict being posted.

> ⚠️ **The banner is a picture with no words beside it, so Discord's search will not find it.** Decide
> this before you switch it on. The bot posts the banner as an attachment on an otherwise empty
> message, because the drawing already says the season, the division and the round and a heading above
> it would only repeat them. The cost is that searching your verdicts channel for "Round 8" no longer
> finds that round's verdicts — the only handle a search has is the attachment's filename, which reads
> `season5_division1_round8_verdict_banner.png`. Switching the aspect off is what changes this: you
> get the same header written as text, which your league can search. If searchable verdicts matter
> more to you than a drawn header, leave the banner off — you lose the picture, not the header.

**Attendance sanctions get a header too.** The sackings and reserve moves the bot enforces itself go to the same verdicts channel, so they are headed like anything else. Approving a penalty review posts its verdicts and then enforces that round's attendance sanctions, and one header covers the lot — you read one over one run, not two. A round with no penalties at all raises one of its own for whatever it sanctions. A points amendment's, an `/attendance sync`'s and a mid-season attendance penalty change's sanctions go beneath the latest header recorded for the round they fall due at, where that is the last header standing in the verdicts channel, and raise one of their own where it is not, so that a card never sits beneath another round's header. The bot judges this from the headers it recorded: one deleted by hand still counts, and a message posted by hand is not seen. An amendment's go beneath the header its rebuild raises for that round, the old header coming down; where the rebuild raises none for that round, the card raises a header of its own, so that it never reads as belonging to an earlier round, and the round may then show two headers, the old one standing over its earlier card.

**Standings is the other odd one out: it posts two pictures where the text posts one message.** The driver standings go first and the constructor standings after, each posted as a picture with no message text, the lifecycle label drawn on it. Both are drawn again and replaced on every occasion the standings were reposted before — a round first posted as provisional, a penalty or appeal phase closed, an amendment approved, a points change recalculating a round, and `/results standings sync`.

> ⚠️ **A results, standings or attendance picture carries no text beside it, so Discord's search will not find it.** The bot posts each as an attachment on an otherwise empty message, because the drawing already says the season, the division, the round and the session, and the lifecycle label is drawn on it. The cost is that searching your results, standings or attendance channel for "Round 8" no longer finds that round's posts, and the only handle a search has is the attachment's filename. A table that cannot be drawn is posted as text, headed as the text form is, and that one can be searched. If searchable posts matter more to you than a drawn table, leave the aspect off.

> **A season is bracketed by two more drawings of each.** Approving a season draws an opening
> standings pair and an opening attendance sheet for every division; completing it draws a final
> pair and a final sheet. These two are unlike every other picture the module draws in one respect:
> **they carry no message text at all**, because the phrase naming the occasion is on the picture
> itself. Each is a job on the change queue (the opening ones when the season is approved, the final ones when it is completed): a standings drawing Discord will not take is posted as its text at once, as every standings picture is, while a sheet Discord will not take stops the queue until it is retried, as every sheet does; once a league admin discards one, the confirmation or the completion names it. They also post with the module switched off, as the ordinary text tables headed by that
> same phrase — they belong to the results and attendance modules, and the pictures are only how
> they are dressed.
>
> `/results standings sync` leaves both standings pairs alone, except that where the league keeps
> only the latest standings it takes the opening classification down. Neither pair replaces anything
> on the standings side, with one exception: a cancellation before any round is raced draws the opening
> classification again, with the cancelled rounds veiled, and deletes the earlier one. On the
> attendance side the opening sheet replaces the previous one as usual, and a cancellation before
> any round is scored draws it again in the same way, but the **final sheet is posted beside the
> last round's and both stay** — the one place the module leaves two sheets in a channel on purpose.

> **A picture Discord refuses is handled by what it is.** A refused calendar or attendance sheet picture stops the change queue, and the next try posts its text. A refused forecast picture is replaced by its text in the same try, and nothing stops; should the text fail too, the next try draws the picture again. A refused lineup, results table or standings picture, the opening and final classifications included, is replaced by its text in the same try, and nothing stops; the log channel records that the picture was refused, with Discord's reason. In every case the new message is posted before the old one is deleted. For a calendar, a lineup, an attendance sheet, a results table or a forecast, that deletion is a job of its own on the change queue; a standings picture's replaced messages are deleted by a job of their own too, one per picture, after the new one: a deletion Discord refuses stops the queue, the old picture standing meanwhile, and one a league admin discards is named in the log for you to delete by hand. The season review's pictures are posted on the queue as well, after a notice that the graphics are being drawn; a picture that will not draw stops nothing, but the review then posts no approval question and tells you privately which picture failed.

> **Both pictures carry the whole season as a grid** — every round the division holds, run or not, with a result cell per session and, on the constructors picture, a car per driver who drove. The grid stands where the picture does: a picture for an earlier round leaves the columns of the rounds after it empty, even when it is posted again once those rounds have been run. The classification beside the grid — positions, points, gaps — resolves the same way it always has, and the race cells are coloured for podiums, points finishes and fastest laps as described under Step 5. `/images test standings` shows you exactly this, with a different classification invented for each round so you can judge the colours across a whole grid rather than down one row.

> **Either championship can fail on its own.** The one that failed is posted as text — that section by itself, not the whole table — and the one that drew is left alone, so you never read the same championship twice in one round.

When you switch something on, the bot tells you if it would not work as things stand.

> **If a picture fails, only that picture fails.** The division falls back to its usual text post and the log channel explains why; other divisions still get their pictures. Nothing is ever held up waiting for a picture — results, penalties, forecasts and standings all happen exactly as they would with the module off, and the picture is drawn afterwards.
>
> `/division calendar-sync` is the exception: a calendar it cannot draw is refused with the reason, nothing is posted, and the calendar already there stays.
>
> A calendar or lineup that could not be drawn says what puts it right, in its line in the log channel, which names the division and the problem. For a calendar, fix the calendar template, then run `/division calendar-sync` while the season is still being raced. For a lineup, which reads `Lineup posted as text`, fix the lineup template: there is no command that posts a lineup again, so the picture is posted with the next change to the division's drivers. A lineup picture Discord refused gets the same line, with Discord's reason as its problem: there is nothing to fix, and the picture is posted with the next change to the division's drivers. Where the line says the fault is in the bot, nothing in your template is wrong: the detail is in the host's log, and the same step posts the picture once the host has cleared it. Where it says Inkscape is not installed, the host must install it first. What the bot noticed while drawing a lineup — artwork it fell back on, say — is reported once per division in the log channel, headed `Image render notices — lineup — Pro:`, the line opening with the member and the command or change it was written for, whether the lineup was posted or shown by `/team lineup`. A `/team lineup` whose drawing errors gets the bot's usual failure reply rather than the error itself.
>
> **Where a picture's post stops the change queue**, you need not wait for the text to go out to learn what is wrong. The ❌ stop notice says why the picture could not be drawn, with what to correct, or that Discord did not take it, and what became of the text sent in its place or what a further try does (see [When a job stops the queue](configuring-the-core-bot.md#when-a-job-stops-the-queue)). What the picture was drawn without is still reported in the log channel if the post is retried, discarded or no longer due.
>
> **A command that draws tells you its notices, with a link to the log message holding them.** `/division calendar-sync`, `/round amend` in a season being raced, the **✅ Approve** button under `/season placements-review`, `/season complete`, the three cancellations, the season reviews, the approval of a round's penalty review, appeals review or amendment and of a points amendment, `/results rounds sync`, `/results standings sync`, `/attendance sync`, `/attendance post-check-in`, a mid-season change of an attendance penalty, which posts the sheets again, `/driver assign`, `move`, `release` and `sack`, `/driver assign-bulk`, the **✅ Confirm placements** button mid-season and `/round rearm` of one round end their reply with **⚠️ Image notices**, each picture under its name with a *see them in the log* link and its notices beneath; a picture retried as text keeps the notices of the try that failed. Where the pictures are drawn after the reply, it gains them once they are up: `/round rearm` of a division, `/season rearm` and a refused cancellation (a round at a time), `/results standings keep` (a division at a time), a moved results or standings channel, a change of the time zone, clock format, date format or Calendar output, the points configuration button pressed for a round's last session, and `/test-mode advance`. Where the reply has no room left, they come in a further message only you can see. This lasts while Discord lets the reply be updated, fourteen minutes and not across a restart; after that the log channel alone has them. `/team lineup` is the exception: it shows its pictures alone, and what they were drawn without is in the log channel.

**Drawing takes time, and the bot says so.** A picture takes a few seconds to draw, and several jobs draw a batch of them one after another — `/season placements-review` draws a lineup and a calendar for every division, closing a penalty review redraws every session's results, both championships, a verdict per penalty and the attendance sheet, and approving a season draws every lineup, calendar, opening classification and sheet. Before a batch starts you get a short message saying the pictures are being drawn, and it disappears once they are all posted. Where the change is carried out on the change queue, as approving a season is, posting the message and deleting it are jobs like any other: one Discord refuses stops the queue until it is retried or discarded, and the reply names one discarded. You do not need to do anything with it, and nothing is lost when it goes: anything that went wrong is reported to you and to the log channel separately.

**The message appears where you gave the command**, not where the pictures land. A batch may post into your results, standings and verdicts channels at once, and putting the notice in each of them would tell three roomfuls of drivers something only you are waiting for. So a command you type is answered in the bot interaction channel, and the results flow — which you drive by pressing buttons in the round's results channel — is answered there.

**What the pictures are called.** Each one is named for what it shows, so a folder of them saved off Discord still makes sense months later: `season1_division1_round10_standings_drivers.png`, `season1_division1_round10_feature_qualifying_results.png`, `season1_division1_lineup.png`. The division is named by its tier where the picture knows it and by its name otherwise. There is no round in a lineup or calendar filename, because those stand for the whole season rather than one round of it. `/images test` names what it sends you the same way.

---

## Step 7 — Check your work

```
/images config view
```

Lists every setting and whether it is usable, and each of the nine outputs as ✅ on, ❌ off, or ⚠️ on but broken. Drawing files and artwork folders only ever show ✅ or ⚠️ — never ❌, since there is always something to fall back on. If something is broken it names the exact drawing file at fault — which weather phase, or which half of the results or standings pair. It also says whether driver photos are taken from Discord, and when they are refreshed, on the line *Driver portraits from Discord*: that is where to check them once the season is under way and its reviews are closed.

**Anything that is not ✅ tells you why, on the lines beneath it — and what to do about it.** A ⚠️ says what is broken. A ❌ says the output is switched off, that the bot posts that thing as text instead, and hands you the `/images config toggle` command with the right choice already filled in — and then, if there is anything else standing in the way, lists it: a drawing at fault, a module the output draws its data from that is itself switched off, or the missing rasteriser. That list is exactly what you would see if you switched the output on, so nothing catches you out afterwards.

**Each line names the command that fixes that line.** A broken drawing points at `/images template …` for *that* drawing — `weather-p3-sprint`, not "weather". A bad artwork folder points at the `/images config …-directory` command that sets it. A module that is switched off points at `/module enable module_name:…`. The rasteriser is the one thing no command of yours installs, so that line tells you to ask whoever runs the bot instead of sending you looking.

> **"The drawing is missing something the bot has to fill in" — but what?** Run the `/images template …` command it names, on the file you already have. That reply is the one place that still names the exact field, because you are looking at that one drawing at the moment you can fix it.

> **It is written for you.** Both this report and `/season placements-review` say what is wrong in terms of your drawings and your folders — you will not find a field id in either, and the precise fault goes into the bot's log for whoever runs it. Both do print the folder paths you set yourself, under **Asset directories**, because that is your own configuration read back rather than a diagnostic. The one exception to the rest is naming a drawing file with an `/images template …` command: that reply *does* name the field or the path, because you are looking at that one file at the moment you can fix it.

```
/images test calendar        division:<name>
/images test lineup          division:<name>
/images test results         division:<name>  round:<number>
/images test standings       division:<name>  round:<number>
/images test attendance      division:<name>  round:<number>
/images test rsvp            division:<name>  round:<number>
/images test weather-p1      division:<name>  round:<number>
/images test weather-p2      division:<name>  round:<number>
/images test weather-p3      division:<name>  round:<number>
/images test weather-mystery division:<name>  round:<number>
/images test verdict         division:<name>  round:<number>
/images test verdict-banner  division:<name>  round:<number>
```

One command per kind, sent only to you. The calendar and the lineup take a division alone; every other kind also takes a round number. **Both are required**, and your server needs a season for them to name.

**What is real and what is made up.** Your division, your rounds, your circuits, your teams, your drivers and your artwork are all real. What the bot invents is only what a round that has not been run yet cannot have: the finishing order, the forecast, the attendance points, the steward's verdict. The attendance sheet's points are your attendance penalties applied to invented answers, attendances, pardons and a reserve sent in, as the attendance module scores them, whether or not it is enabled; where you have configured none, or your penalties let no round confer a point, the module's defaults stand in so that every mark is drawn. Where the division is large enough, one driver has a round a pardon waived in full, drawn empty, and one reserve is drawn, from the round they were sent in; a reserve never sent in is not drawn. The sheet's point limit is invented too, rather than taken from what you configured it to be: the most your penalties let one round confer, times the rounds run, and no more than ten (save where one round alone confers more). A preview is worth nothing unless the sheet carries a driver on the limit, two level two points short of it (one point short where the limit is two) and rows marked neither way, as far as your penalties let a total be made two points short, and your own limit may be one no driver could reach in the rounds drawn. The driver on the limit is drawn sacked, as the attendance module would sack them; at a division's last round that module sacks nobody, so that driver is drawn seated with the mark of the limit reached, and a driver sacked at an earlier round is still shown sacked, where a round was run before it. If your division has no drivers seated at all, the bot invents those too and says so in the reply, so that you can still judge the drawing.

**The standings preview shows you every case at once**, as far as your division's size allows, so you can judge each one before a season ever produces it. The points are invented along with the finishing order: both tables carry two entries level on points — second and third, split as a countback splits them — and one on no points. A round before them is invented as well, so one entry has gained places, one has lost them and the rest hold theirs, and every movement marker gets drawn. If your division has a reserve seated, they appear in the drivers' table as a driver that earlier round did not hold, with results in one round only, the latest run, where they stand in for a driver who sat it out, while another team runs a car short and scores nothing. A reserve who can stand in for nobody (fewer than two teams besides Reserve have a driver), or a preview with no round run, leaves them off; where reserves are your only seated drivers, all of them are listed, with points and no results. A large enough field also carries a disqualification beside the retirement and the non-starter, in the results preview as well as on the standings grid.

Several kinds send more than one picture: the results send one per session of that round's format — two for a normal round, four for a sprint — the standings send both championships, and the verdict sends one per kind of penalty, because how long text wraps is the only thing worth judging by eye there.

**When a preview refuses**, it names the reason: no division of that name, no round of that number, no team beyond Reserve, or a forecast asked of a mystery round (use `weather-mystery` for those, and only for those).

**A cancelled division still previews.** It is offered in the division list and draws like any other, deliberately — a preview posts nothing where a driver can see it, so a division you have withdrawn is a perfectly good one to check a drawing against, and often the most convenient.

`/season placements-review` shows the same summary and names anything that would stop the season. **The review withholds its Approve button** while something is broken, and tells you privately what to fix — the program that draws the pictures missing, a drawing for an output you have switched on that will not load, a tier colour a drawing wants, or your portrait settings. A button already standing when something breaks refuses on the same faults when pressed, so fix it and run the review again.

It also lists your eight **asset directories** with the path each is set to, and marks any it cannot read. This is the one place in the review those paths appear, and it is worth a glance: a folder that has been moved or renamed draws placeholders everywhere, which looks exactly like artwork you never supplied. `/images config view` says what is wrong with a folder it cannot read; the review only tells you which one.

**The review draws the calendar and the lineup for real.** With `calendar` or `lineup` switched on, that division's block in the review carries the picture instead of the text — the same picture the season will post once you approve it. That is the point of looking: what you sign off is what your league gets. With the switch off you see the text, as before.

**Mid-season, the review draws every division's lineup.** When you confirm the drivers of a window opened during the season, each division one of them joins gets its lineup posted again. The review draws the lineup of every division, with the new drivers already in it, although they appear in no other lineup until you confirm; a division none of them joins is drawn too, but confirming does not post it again. A lineup of any division that will not draw — a template with too few seats for the new team size, say — takes the confirm button away just as at the start of the season, and so does anything wrong with the module's configuration: a missing Inkscape, a broken drawing behind a switched-on output, an unset colour slot or the portrait settings.

> **A picture the review cannot draw takes the Approve button away.** You are told what is wrong, that block falls back to its text so you still see the whole season, and the review ends with a note that the image module is not correctly configured instead of the button. There is no command that approves around it, so there is nothing to type instead of pressing the button. Fix what the review names and run `/season placements-review` again.

> **Judge the finished picture, not the drawing file in a web browser.** They disagree on exactly the things worth checking — wrapped text, typefaces and missing images. The previews send you the finished picture for this reason.

---

## Checklist before a season

Worth running through just before you approve.

- [ ] `/images config view` shows Inkscape as installed
- [ ] Every folder shows as found — no ⚠️ next to a folder
- [ ] All sixteen drawing files show ✅
- [ ] Every output you want is switched on, and none shows ⚠️
- [ ] The module behind each output is enabled — results, attendance or weather
- [ ] Every division has the channel set for each output you switched on
- [ ] The lineup drawing has room for your largest division's teams, and enough seats in each block for your biggest team
- [ ] Your calendar drawing has room for your longest division's rounds
- [ ] Your attendance drawing has room for that many rounds too, and the check-in drawing has room for a sprint weekend's sessions
- [ ] The time zone is the one your league actually races in
- [ ] The nationality switch is as you want it for the season, since it is fixed once the configuration is confirmed
- [ ] You have looked at each output with its `/images test` command, against a real division of your season, and been happy with it
- [ ] Your artwork is on the bot's computer, correctly named
- [ ] If you turned per-tier colours on, every slot your drawings mark has a colour for every division
- [ ] If you are letting the bot fetch driver photos, `/season placements-review` shows it switched on with at least one update method
- [ ] `/season placements-review` reports nothing blocking, and still offers the **Approve** button

---

## If something looks wrong

| What you see | Usually means |
|---|---|
| A broken-image symbol where a picture should be | The drawing file points at a picture using a plain file path instead of a proper link. Most drawing programs get this right; hand-edited files often do not |
| Text in the wrong typeface, or breaking in odd places | The typeface the drawing file asks for is not installed on the bot's computer, so a different one was swapped in. Install it, or use one that is there |
| Any value running over whatever is next to it | That blank has no width set on it, so the bot has nothing to fit it to. A blank that declares its width is set smaller until it fits instead |
| A value sitting on top of what is *below* it | That blank is allowed two lines but was not left the room for a second one. Either give it that room in the drawing, or allow it one line only |
| A label you wanted in capitals showing in mixed case | The bot cannot force capitals. Type the label in capitals in the drawing file |
| No picture at all, and text posted instead | Something went badly wrong for that one picture — most often a folder you pointed the bot at that has neither the artwork nor a `fallback.svg`, with the bot's own copy deleted too. The log channel names it |
| One division posting text while the rest post pictures | The same thing, affecting only that division. The log channel says why |
| The bot refusing to add a round or assign a driver | It would go past what your drawing file can show. Make the drawing bigger, or switch that output off |
| Grey placeholders where your own artwork should be | Either the filename does not match, or it is in a folder the bot is not looking in. The log channel names what it could not find |
| A preview showing grey placeholders | The bot could not find that file in your folder — the reply names which one, and what it was looking for |
| A picture refused over a linked image | Something in your drawing file points at a picture file that is not on the machine. You are told which element and which file — put the file there, correct the path, or delete the element |
| A preview refusing outright | It names why: unknown division, no such round, no team beyond Reserve, or a forecast asked of a mystery round |
| Nothing posted at all, and nothing in the log | Usually the channel for that output is not set, or the module behind it is off. Check step 2 |
| Approval refusing over the image module | Pressing **Approve** checks again what the review checked — the program that draws the pictures, the drawings of every output you have switched on, the tier colours and the portrait settings — and refuses, naming each fault, if one broke after the review was posted. Fix it and run `/season placements-review` again |

Smaller problems — a swapped typeface, a field set very small to fit, a placeholder used — are reported with the picture and written to the log channel. They never appear in a channel your drivers read.

**Nothing on a picture is ever cut short.** A value too long for the room the drawing gives it is
wrapped, if the field allows a second line, and then set in a smaller size until it fits. It is
never trimmed and never ends in an ellipsis: a circuit shortened to "Autodromo Enzo e Dino Ferra…"
names no circuit, and you could not tell whether your data or your drawing was at fault. You are
told instead — a field that had to drop below half the size the drawing asks for is named in the
log channel, which is your cue to shorten the value or give the field more room.

---

## Commands

Every command is run in the bot's usual command channel, with the module on, save where a row says otherwise. A preview needs a season to draw.

| Command | Options | Who | What it does |
|---|---|---|---|
| `/images config toggle` | `aspect` | League manager | Switches one kind of output between a picture and text. Going back to text works while the module is off |
| `/images config view` | — | League manager | Shows every setting and what is wrong with it, to you alone |
| `/images config time-zone` | `zone` | League manager | Sets the time zone times are drawn in |
| `/images config time-format` | `clock` | League manager | Chooses a 12-hour or a 24-hour clock |
| `/images config date-format` | `style` | League manager | Chooses how dates are written |
| `/images config fastest-lap-colour` | `colour` | League manager | Sets the colour of the fastest lap, as `#` and six characters |
| `/images config nationality-toggle` | `enable` | League manager | Sets whether nationalities are accepted. Works while the module is off. Can be changed only until the season's configuration is confirmed |
| `/images config per-tier-colour-toggle` | `enable` | League manager | Sets whether each division is drawn in its own colours |
| `/images config per-tier-set-colour` | `division`, `slot`, `colour` | League manager | Sets one colour of one division |
| `/images config per-tier-bulk-colour` | `division` | League manager | Opens a box to set several colours of one division, one `slot colour` to a line |
| `/images config colour-xml-import` | `file` (optional) | League manager | Imports the colours of several divisions, from a file or a box |
| `/images config template-directory` | `directory` | League manager | Sets the folder for the drawing files. Refused unless every drawing your switched-on outputs need is there and usable |
| `/images config track-image-directory` | `directory` | League manager | Sets the folder for circuit maps |
| `/images config team-image-directory` | `directory` | League manager | Sets the folder for team badges |
| `/images config flag-directory` | `directory` | League manager | Sets the folder for country flags |
| `/images config driver-image-directory` | `directory` | League manager | Sets the folder for driver photos |
| `/images config marker-directory` | `directory` | League manager | Sets the folder for the arrows and marks of the standings and the attendance sheet |
| `/images config weather-icon-directory` | `directory` | League manager | Sets the folder for weather symbols |
| `/images config tyre-directory` | `directory` | League manager | Sets the folder for tyre compounds |
| `/images config division-logo-directory` | `directory` | League manager | Sets the folder for division logos |
| `/images template calendar` | `filename` | League manager | Names the drawing file for the calendar |
| `/images template lineup` | `filename` | League manager | Names the drawing file for the lineup |
| `/images template results-qualifying` | `filename` | League manager | Names the drawing file for the results of a qualifying session |
| `/images template results-race` | `filename` | League manager | Names the drawing file for the results of a race |
| `/images template standings-drivers` | `filename` | League manager | Names the drawing file for the drivers' standings |
| `/images template standings-constructors` | `filename` | League manager | Names the drawing file for the constructors' standings |
| `/images template attendance` | `filename` | League manager | Names the drawing file for the attendance sheet |
| `/images template rsvp` | `filename` | League manager | Names the drawing file for the check-in call |
| `/images template weather-p1` | `filename` | League manager | Names the drawing file for the first forecast |
| `/images template weather-p2` | `filename` | League manager | Names the drawing file for the second forecast, except on a sprint weekend |
| `/images template weather-p2-sprint` | `filename` | League manager | Names the drawing file for the second forecast of a sprint weekend |
| `/images template weather-p3` | `filename` | League manager | Names the drawing file for the final forecast, except on a sprint weekend |
| `/images template weather-p3-sprint` | `filename` | League manager | Names the drawing file for the final forecast of a sprint weekend |
| `/images template weather-mystery` | `filename` | League manager | Names the drawing file for the notice of a mystery round |
| `/images template verdicts` | `filename` | League manager | Names the drawing file for the verdicts |
| `/images template verdict-banner` | `filename` | League manager | Names the drawing file for the header above a run of verdicts |
| `/images use-pfp toggle` | — | League manager | Switches on or off taking driver photos from Discord |
| `/images use-pfp prerender-toggle` | — | League manager | Switches on or off updating the photos a picture needs just before it is drawn. On to begin with. Refused until `/images use-pfp toggle` is on |
| `/images use-pfp daily-toggle` | — | League manager | Switches on or off updating every photo once a day, asking you for the time, in UTC. Refused until `/images use-pfp toggle` is on |
| `/images test calendar` | `division` | League manager | Previews a division's calendar, to you alone |
| `/images test lineup` | `division` | League manager | Previews a division's lineup, to you alone |
| `/images test results` | `division`, `round` | League manager | Previews a round's results, one picture for each session, to you alone |
| `/images test standings` | `division`, `round` | League manager | Previews both championships at a round, to you alone |
| `/images test attendance` | `division`, `round` | League manager | Previews the attendance sheet at a round, to you alone |
| `/images test rsvp` | `division`, `round` | League manager | Previews a round's check-in call, to you alone |
| `/images test weather-p1` | `division`, `round` | League manager | Previews a round's first forecast, to you alone |
| `/images test weather-p2` | `division`, `round` | League manager | Previews a round's second forecast, to you alone |
| `/images test weather-p3` | `division`, `round` | League manager | Previews a round's final forecast, to you alone |
| `/images test weather-mystery` | `division`, `round` | League manager | Previews the notice of a mystery round, to you alone |
| `/images test verdict` | `division`, `round` | League manager | Previews five penalty verdicts, from added seconds to no further action, to you alone |
| `/images test verdict-banner` | `division`, `round` | League manager | Previews a round's verdict header, to you alone |

`/module enable images` and `/module disable images`, which switch the module on and off, are a league admin's: see [Step 1](#step-1--switch-it-on-and-look-at-something).
