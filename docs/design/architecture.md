# The bot's architecture

This file says how the bot's code is laid out, and why. It covers what applies to core and to
every module. The framework's design file (`framework.md`), core's (`core.md`) and each module's
(`results_module.md` and the rest) are to cover their own part only, and point back here rather than
repeat it.

It describes the shape the code is to have. Parts of the code do not have it yet: where the linter
holds a rule, it lists what does not match today (see "How the rules are checked"), and the rest of
the work is tracked on GitHub. Once the code has been brought to it, where this file and the code
disagree about what the code *does*, the code wins and this file is corrected.

It holds no rule a league would notice, except where the shape of the code decides something a
league sees, such as the names of commands or what waits and what is refused; each of those is
written into its specification too, when the work that builds it lands. The rest live in the
specifications under `docs/specs/`, and this file points to them rather than repeat them.

**Every binding rule is a numbered line,** stated once: `ARC`, the code of its section, and a
number. The prose beneath a group of rules gives their reasons, the mechanism and the options
rejected, and states no rule of its own. A number is permanent. A new rule takes the number after
the highest of its section, wherever in the section it stands. A number is never given to another
rule, and one withdrawn is dealt with as CLAUDE.md, "Specification rules", has it. The other design
files, docstrings and tests cite a rule by its number.

*Held by* names the test, the linter's check, the contract in `.importlinter` or the type check that
fails where the code breaks the rule. What the linter checks, no test does. "In part" and "for" say
how much of the rule it sees, and "none" that nothing but a reader holds it. A test is named by its
file and its function, the file being under `tests/`, in the folder of the part it tests where two
share a name. A check of the linter's is named as it reports itself.

---

## How the code is laid out

### The package and its three layers

- [ARC-LAY-001] The bot shall be one package, `leaguebot`, imported as it is installed and from one
  place, never through `src`.
  *Held by:* the linter, ruff's `TID251` and `one-import-root`; for the tests' own import,
  `tests/conftest.py`, which refuses to run on another checkout's bot.

The package is installed into the virtualenv through a `pyproject.toml` and started with `python -m
leaguebot`. The tests then import the bot exactly as it runs, from one place; when the tests and the
bot see the code from two different roots, an import can work under test and fail in the bot. Folder
names like `results` or `image` also cannot clash with an installed library of the same name.

*Rejected:* keeping each folder as a top-level package of its own. *Rejected:* setting the path in
the start command instead of installing.

- [ARC-LAY-002] The code shall sit in three layers, each depending only on those below it: `utils`,
  the framework, then core and the modules.
  *Held by:* the contracts of [ARC-LAY-003] and [ARC-LAY-004], which the linter's
  `contracts-of-the-layers` keeps whole.
  - [ARC-LAY-003] `utils` shall import nothing of the bot.
    *Held by:* `.importlinter`, `utils-imports-nothing-of-the-bot`.
  - [ARC-LAY-004] The framework may use `utils`, and shall import nothing of core or of any module.
    *Held by:* `.importlinter`, `the-framework-uses-no-league-rule`.
- [ARC-LAY-005] The bot's type (`LeagueBot`) alone, under `TYPE_CHECKING`, may name what core and
  the modules hold.
  *Held by:* the linter's `bot-type-imports`.
- [ARC-LAY-006] The framework shall hold no league rule, and no command.
  *Held by:* none.
- [ARC-LAY-007] What the framework needs of the league it shall ask through a protocol of its own,
  which core fulfils and the builder hands over. It shall read no service of core's on the bot.
  *Held by:* the linter's `core-services-in-the-framework`.
  - [ARC-LAY-008] Where it must let core or a module act at a moment of its own, it shall call a
    hook.
    *Held by:* none.

```
leaguebot/
    utils/        helpers that know nothing of the bot or the league
    framework/    the bot's own machinery, which holds no league rule
    core/         core's league rules and commands
    results/
    attendance/
    signup/
    weather/
    image/
    steward/      once it is built
    __main__.py   the entry point: builds everything and starts the bot
```

- **`utils`** holds helpers that would serve any program: reading a time a person typed, the list of
  time zones, the running version, fitting text to Discord's limits. It may use a library.
- **`framework`** holds what makes the bot run, whatever the league's rules: the bot object
  (`LeagueBot`), the base classes for the command tree, buttons and forms, the database connection
  and the migrations, the change queue, the scheduler's timers and the start-up sweep, the hooks,
  the modules' switches, the failure paths (`report_failure`, the job runner, the bot's error
  handler for events, `bounded_autocomplete`, the helper that starts background work), and the
  handlers for each kind of post: the log writer, the notice handler, the standing-post handler and
  the bot-owned channel handler. Its cogs are the machinery's, such as the loop that retries a late
  log line.
- **What the framework asks of the league** is which server is the league's, which channel is the
  log, who holds which role and who may act on a change. Core's settings service answers, as the
  image module answers core's drawing protocol [ARC-MOD-003]. The moments at which it calls a hook
  are its own: the bot starting, a timed event falling due. A service of core's read on the bot
  would be a dependency that the import checks could not see.
- **Core and every module** hold league rules only: their commands, their services and their data.
  Each may use the framework and `utils`. Core is a part like a module, with no switch: what every
  module shares as machinery is the framework's, and what core holds besides is the league's own
  rules (seasons, divisions, rounds, drivers, teams, the settings), which the modules use
  [ARC-MOD-001].

So a file's place says what it is: a helper anything could use, the bot's machinery, or a rule of
the league. A layer's contract keeps it so: `utils` cannot come to depend on the bot, nor the
framework on a league rule, without the checks failing.

- [ARC-LAY-009] A helper that only one module uses shall stay in that module's `utils/`.
  *Held by:* none.
  - [ARC-LAY-010] No helper shall be made more general than its callers need.
    *Held by:* none.
- [ARC-LAY-011] A file holding both machinery and a league rule shall be split between them.
  *Held by:* none.

The image module, for one, keeps its SVG, font and colour tooling in its own `utils/`: `utils` and
the framework hold what more than one part needs. Where a file is split, the machinery goes to the
framework and the rule to the part that owns it, rather than the whole to either.

*Rejected:* core holding all three, its shared helpers, the bot's machinery and its own league
rules, side by side, where nothing says which may depend on which and a helper can come to import a
rule unnoticed. *Rejected:* one shared package for the helpers and the machinery together, with no
contract between them, which grows into a place for anything. *Rejected:* moving a module's own
technical helpers into `utils` because they know nothing of the bot, which makes a shared package
serve one caller. *Rejected:* the framework reading core's settings on the bot as it runs, a
dependency on a league rule that no import check can see. *Rejected:* the settings moved into the
framework, which would put league rules (the roles, test mode) in the layer meant to hold none.

### The folders

- [ARC-LAY-012] Core and each module shall have a folder of its own, holding one folder for each
  kind of code: `cogs/`, `services/`, `stores/`, `models/`, `utils/`. The framework has the same, with
  `db/`. `stores/` holds its files directly, and so does the `utils` layer.
  *Held by:* the linter's `files-in-their-folders`.
- [ARC-LAY-013] The framework's and core's services shall sit in topic folders. A module's sit in
  `services/` unless its design file groups them.
  *Held by:* the linter's `services-in-topic-folders`.
- [ARC-LAY-014] The tests shall follow the same folders, beside `tests/support/`.
  *Held by:* none.

Core and each module are a **part**. A part's **cogs** are its commands, and the buttons and forms
they post; its **services** are its rules, and what they read of the database; its **stores** are its
writes to the database; and its **models** are plain data.
Which module owns a file is then plain from where it sits. `tests/` has a folder for core, one for
each module and one for each layer, and `tests/support/` holds the helpers the tests share. The
checks that read the code rather than run it are the linter's, in `tools/lint/`.

*Rejected:* grouping by layer first (`services/results/`, `cogs/results/` and so on), which spreads
one module over four folders. *Rejected:* grouping only the services by module. *Rejected:* staying
flat with a list of which file belongs where, which is the arrangement that misfiled core's driver
and team code under signup. *Rejected:* leaving the tests in one flat folder.

What kind of code a file holds is plain from where it sits as well, so a rule about one kind (no
service imports a cog) is written once for every part and the framework, and the checks tell a
service from a cog by its folder. `utils` itself has no kind folders: every file in it is a helper,
one file to a topic.

*Rejected:* a module's files side by side in its folder, where a file's kind is known only from its
name, and several files are named for neither.

The topic folders (`framework/services/queue/`, `core/services/seasons/` and so on) are there
because the framework and core each hold too many services for a flat folder to be read. The
framework's are `queue/` (the change queue, its types and records, the stop view, the typed turns,
the setting change, the audit writers, the standstill), `posting/` (the four handlers for each kind
of post, the log writer among them, the retry queue, the standing posts, the channel notice, the
delete of several messages of one channel, the posting of a long text as several), `switches/` (the
module service, which holds the keyed hook the modules' switch readers sign up on) and `jobs/` (the
scheduler's timers and the start-up sweep). Core's are `seasons/` (with the readers of a season's
confirmation and review), `cancellations/`, `rounds/` (divisions, rounds and their amendments,
tracks, the calendar post, and the arming of a round's timed work through the framework's
scheduler), `drivers/` (drivers, teams, placements, the lineup and the changes to them), `settings/`
(which answers the framework's questions of the league), `test_mode/`, `upkeep/` (backup, pack,
factory reset and the in-memory state) and `modules/` (the hub and its About option, and what core
asks of the modules, such as the drawing protocol and the check a switch-on runs on the channels its
module kept, and the one an output's switch to a picture runs on the channels it posts to, and the
redraw of the pictures already standing that a restyle of their dates asks, `dated_pictures.py`). A
folder is not a kind: every check reads a file's kind from the first folder below its part or the
framework, so `core/services/seasons/season_service.py` is a service of core.

*Rejected:* keeping the services flat, where unrelated topics lie side by side in one folder too
long to read.

### The entry point and each module's wiring

- [ARC-LAY-015] The entry point alone shall import every module at run time, and nothing shall
  import it.
  *Held by:* for the second half, `.importlinter`, `nothing-imports-the-entry-point`.
- [ARC-LAY-016] The builder shall make every service and hook, load every cog and persistent view,
  and call every module's wiring, all before the bot connects.
  *Held by:* in part: `test_entry_point.py::test_build_returns_every_service_complete`.
  - [ARC-LAY-017] Every hook shall be made before any module signs up on it.
    *Held by:* none.
  - [ARC-LAY-018] A hook several modules join shall be signed up by one function of each module's
    wiring, which the builder calls by name, so that it alone fixes the order the subscribers are
    called in.
    *Held by:* in part: `test_entry_point.py::test_the_builder_signs_every_module_up`, for the hooks
    it covers.
- [ARC-LAY-019] Each module shall have one wiring file, holding its sign-ups to every hook it joins,
  its switch reader, its change types, its timed jobs and its start-up steps.
  *Held by:* for the file, the linter's `modules-have-a-wiring`; for the hooks one module joins, the linter's
  `hooks-signed-up-in-wirings`.
  - [ARC-LAY-020] Nothing but the entry point shall import a module's wiring.
    *Held by:* `.importlinter`, `nothing-imports-a-module-s-wiring-but-the-entry-point`.
  - [ARC-LAY-021] A wiring may look services and the queue up on the bot, as the builder does.
    *Held by:* the linter's `services-handed-to-services` and `queue-handed-to-services`.
- [ARC-LAY-022] The entry point and a module's wiring shall hold no rule and no database code.
  *Held by:* for the database code, the linter's `database-code-in-services`.

A module's wiring (`<module>/wiring.py`) sits beside its kind folders, and is the module's part of
the builder. Core and the framework have none: core's part is the builder's own, and the framework
is wired by the builder.

The entry point (`__main__.py`) sits above core, the modules and the layers below them. It holds the
builder, which also makes the change queue and orders the steps of the start-up: core's own and then
each module's, in the order it names the modules. `main` then holds the queue and starts the bot.
That is how core can offer hooks without importing a module.

A wiring also holds its timed jobs' steps for `/test-mode advance` and its part of the in-memory
state cleared. It is a kind of its own, under the entry point's rules and not a service's, and the
work it signs up is its services'. It imports its own module and core, and another module only where
its module may [ARC-MOD-002], what it needs of another module being handed it by the builder
(results' share of attendance, handed to its change types) or read on the bot as core's (image's
drawing, as core's drawing protocol). It offers the builder a function for each step of the build
the module has a part in, and only those: one for its hooks no other module joins (`sign_up`), its
switch, its change types, its timed jobs, its start-up steps (`start_up_steps`, one function
returning them by name in the module's own order, signed up to the hook for the bot starting by the
builder, which names the modules' order), and each hook several modules join that it joins. The
builder makes a hook one module joins before any module's `sign_up` runs, and a hook several modules
join in the step that calls their functions, so that no subscriber's order depends on which module
wires first.

*Rejected:* a module's wiring as a service: looking services and the queue up on the bot, it would
do what the services' rules refuse, and handed them instead, it would bind them as it is wired,
where the tests that replace a service on the bot rely on its reading them when it runs. *Rejected:*
each subscriber declaring its own position on a hook, which changes the sign-up-order rule and
spreads one hook's order over every module's folder. *Rejected:* the sign-ups written in the entry
point, which would then hold every module's registrations and grow with each module.

### What each kind of code may do

- [ARC-LAY-023] A cog shall turn a command, button or form into a call to one service, and reply,
  save where a service's workflow answers a press itself. It shall hold no database code and no
  league rule.
  *Held by:* for the database code, the linter's `database-code-in-services`.
- [ARC-LAY-024] A cog shall hold one command group. Split into files, it stays one cog, its
  subgroups declared together in the group's own file, in the order a league sees them.
  *Held by:* in part:
  `test_results_command_tree.py::test_every_results_command_is_bound_to_the_cog_that_is_loaded`, and
  for the order
  `test_results_command_tree.py::test_the_results_subgroups_are_sent_in_their_listed_order` and its
  counterparts in attendance and image.
- [ARC-LAY-025] A module's commands, its test mode tools among them, shall sit under its own
  top-level group, `/test-mode roster sign-up-bulk` alone excepted.
  *Held by:* in part: `test_module_command_names.py::test_no_old_name_is_left`, for the commands
  that were moved.
- [ARC-LAY-026] Every command shall wear the guard of its tier. A tier is a role the league
  configures, never a permission of the server, but for `/bot init` and the four single settings
  [COR-WHO-006, COR-WHO-007]. `/bot factory-reset`, the server owner's, stands outside both tiers
  [COR-WHO-019].
  *Held by:* `test_command_tiers.py::test_every_command_sits_at_the_tier_the_register_gives_it`.
- [ARC-LAY-027] A service shall hold the league's rules, and shall import no cog.
  *Held by:* `.importlinter`, `nothing-below-the-cogs-imports-a-cog`.
  - [ARC-LAY-028] A gate that a service's workflow walks shall be callable with no interaction.
    *Held by:* none.
- [ARC-LAY-039] A store shall import no service and no cog.
  *Held by:* `.importlinter`, `a-store-uses-no-service` and
  `nothing-below-the-cogs-imports-a-cog`.
  - [ARC-LAY-040] A store shall be imported only by the services of the part it belongs to, or of the
    framework where it is the framework's.
    *Held by:* the linter's `stores-used-by-their-services`.
- [ARC-LAY-029] Buttons shall live beside the code that posts them: with the cog where a command
  does, with the service where a service does.
  *Held by:* none.
- [ARC-LAY-030] A helper shall import no service and no store.
  *Held by:* `.importlinter`, `utilities-use-no-services`; for the `utils` layer, `.importlinter`,
  `utils-imports-nothing-of-the-bot`; for the stores, the linter's `stores-used-by-their-services`.
- [ARC-LAY-031] A job or a service shall reach the league's server through `league_guild` alone,
  `/bot init` excepted, which runs before the bot has a server to find.
  *Held by:* none.
- [ARC-LAY-032] A model shall be plain data, using no Discord, no database, no service, no store and
  no cog.
  *Held by:* `.importlinter`, `models-use-no-discord-and-no-database`; for the stores, the linter's
  `stores-used-by-their-services`.
- [ARC-LAY-033] The framework's database code shall import nothing else of the bot's.
  *Held by:* in part: `.importlinter`, `the-database-code-imports-nothing-else-of-the-bots`, which
  does not name the `utils` layer.

- **Cogs.** With no league rule in a cog, every rule a league relies on can be tested by calling a
  service with no Discord interaction involved. When a group grows too large for its cog, its
  workflows move into services before the cog is split. The split composes the cog class from one
  file per subgroup, each subgroup's class taking its own subgroup as a class attribute. A group's
  children are kept in the order they join it and Discord is sent them in that order, so declaring
  them in one file fixes the order whichever subgroup's file a process imports first. The cog holds
  the one group as a class attribute, and discord.py binds a cog's group to the cog together with
  every child beneath it, wherever the child was declared. What matters is that the cog holds the
  parent group, not which class declares the subgroup. A class that has one subclass and shares no
  behaviour is the price, accepted for keeping each file to one subgroup. Under its own group
  (`/weather channel`, not `/division weather-channel`), a module's command says in its name which
  module owns it, and the module's code stays in its folder. A module's tools for test mode sit
  there too, and work only while test mode is on. discord.py binds a subcommand only to the cog that
  declares its group (`steward_module.md` §5), so a module's command under core's group would have
  to be written in core's cog, or bound to the module by hand.

  *Rejected:* core's cog holding a module's commands and handing the work to the module through a
  hook, which puts part of every module in core. *Rejected:* a module binding its own commands to
  core's groups as it loads, which works, but leaves a module's commands under names that are
  core's. *Rejected:* a cog for each subgroup, bound to the group by hand, which fights the library
  for no gain (`steward_module.md` §5). *Rejected:* each subgroup's class declaring its own, which
  holds the order only while nothing imports a subgroup's file before the cog.

  `/test-mode roster sign-up-bulk` is the one exception: it sits in core's `roster` group and is
  written in core's cog, the signup part handed to signup through two hooks
  (`fake_signups_ready_read`, `fake_signups_approved`). A roster's tool belongs with the roster,
  which core owns, and the command creates drivers, which only core does; what it asks of signup is
  a read and a signup's own record, which a hook carries without part of signup moving into core.
  Its two hooks are therefore named for what the roster asks of signing up, not for a moment of
  core's, and with nothing signed up to the first core refuses; that is the price, accepted for this
  command alone, and core still holds none of signup's rules. It is the one command under
  `/test-mode` whose work is chiefly a module's, rather than a moment of core's the modules join as
  `/test-mode advance` and `toggle` are; a further one needs the same reasons.

- **Services.** A service may use discord.py: it can post to a channel and build the buttons it
  posts, and a workflow, to which a cog hands a button's press, takes the pressed interaction and
  answers the member through it. The gates it walks are `approval_checks`, and the stage and in-hand
  checks, which the change judges again in its own check. Keeping Discord out of the services
  entirely would need a separate posting layer, which a bot this size has no use for.

- **Stores.** A store is a file of plain functions, each named for what it does to the rows
  (`close_window`) and given the connection to do it on. It decides nothing: whether a value is
  already held, what the audit record says and what the member is told are its service's, which
  reads what it needs first and hands it over. So a store needs nothing of a service, and the import
  runs one way. A store hands back what only the write can tell, such as the id of a new row or how
  many rows went. It is held to the rules on the clock and the change queue as a service is.

  Only the services of its own part use a store, so another part still asks the owner's service
  [ARC-DAT-008], and image's stores are no way round the drawing it hands out [ARC-MOD-016].

  *Rejected:* the stores among the services, where a file's place would not say whether it may
  write. *Rejected:* one store for each part, which in core and results would hold every write to
  many unrelated tables in one file too long to read. *Rejected:* a class of writers shared by the
  parts, which would not know what a value means, so that each caller would still decide it.

- **Buttons.** A service that reached into a cog for a view would import the cog.

- **Shared helpers** are of two kinds: the framework's (the base classes, the failure paths,
  autocomplete), and `utils`. The framework learns what the league decides through protocols of its
  own: its helpers read the league's settings on the bot, declared there by the framework's own
  protocol type, never by core's service type, and a service that asks another protocol of the
  league, as the change queue asks the authority tiers, is handed it by the builder directly. Each
  handler for a kind of post is a service in the framework, not a helper. Some helpers a service may
  call reach the bot, each for one thing. `league_guild(bot)` (`league_server.py`, among the
  framework's helpers) finds the league's server through the framework's settings protocol.
  `report_failure`, `refuse` (through `record_refusal`) and `record_abandoned` write a failure, a
  refusal, or a cancellation or a lapse, through the bot's log writer [ARC-ERR-003, ARC-ERR-008].
  Handing the settings or the router instead to every service that calls them would add a parameter
  to each, for no rule gained.

- **A module's own helpers** are under the same rules as the shared ones.

- **The framework's database code** opens connections, lends them again, closes them and applies
  migrations.

- **The entry point** calls the framework's database code to close the connections as the bot stops.

### Services on the bot

- [ARC-LAY-034] Every service object shall be made by the builder, handed the services it needs, and
  be complete once made.
  *Held by:* `test_entry_point.py::test_build_returns_every_service_complete`.
- [ARC-LAY-035] A service or a store shall not look a service, the router or a hook up on the bot,
  save through the helpers named for it.
  *Held by:* the linter's `services-handed-to-services`.
- [ARC-LAY-036] A service, a store or a helper shall not reach the change queue through the bot.
  *Held by:* the linter's `queue-handed-to-services`.
- [ARC-LAY-037] Every attribute attached to the bot shall be declared on `LeagueBot`.
  *Held by:* the type check, for an attribute set by assignment; the linter's
  `attributes-set-by-name`, for one set with `setattr`; for one declared and never attached,
  `test_entry_point.py::test_build_returns_every_service_complete`.
  - [ARC-LAY-038] Its one behaviour shall be `setup_hook`.
    *Held by:* `test_league_bot.py::test_setup_hook_is_the_bot_types_one_behaviour`.

The bot object keeps a typed attribute for each service object. Most services are plain functions
and need none. Nothing is wired into a service after the bot starts. A test can call the builder to
get the real set of services. A service that needs Discord itself, to post or to find a channel, is
given the bot for that and nothing more, and a service that is a plain function is handed the
services it needs by whoever calls it. Looking services up on the bot is what lets a hand-made fake
bot in a test decide which code runs.

*Rejected:* a separate container object holding the services, since the services still need the bot
itself for Discord, so it would add a second object without removing the first.

*Rejected:* leaving the services as they were, where a hand-made fake bot has decided which code
path ran and a service wired in two steps has failed between the steps.

Because the services stay on the bot, the bot's type (`LeagueBot`) names every service object, and
every hook core and the modules declare. It does so for the type checker only, under
`TYPE_CHECKING`, and nothing runs because of it. That is the price of keeping them on the bot
[ARC-LAY-005]. `.importlinter` lists it as a stated exception rather than a breach. The one thing of
core's that the bot carries for the framework is `league_settings`, typed as the framework's own
settings protocol, which the builder sets to core's configuration service, so that the framework
reads the league's settings through the protocol and never through `config_service`.

---

## How modules and core fit together

### The dependency table

- [ARC-MOD-001] A module may depend on core, and core shall use no module.
  *Held by:* `.importlinter`, `core-uses-no-module`; the linter's `module-services-in-core`.
- [ARC-MOD-002] A module shall use another only where the dependency table allows it. The table is
  written once, in `module_dependencies.py`. Every module may use the image module without an entry
  in it.
  *Held by:* `.importlinter`, `results-uses-no-other-module-but-image`,
  `attendance-uses-no-other-module-but-results-and-image`, `signup-uses-no-other-module-but-image`
  and `weather-uses-no-other-module-but-image`, held to the table by the linter's
  `contracts-between-modules`.

The table is read wherever it matters: when a module is turned on, when one is turned off, and when
a warning names what will be switched off with it. It starts with one entry, attendance needing
results [ATT-MOD-007]. Stewarding adds a second [STW-MOD-007].

### Hooks

- [ARC-MOD-003] Core shall reach a module only through a hook, through a change it asks for by its
  kind, or, for the image module, through the protocol core declares.
  *Held by:* the linter's checks of [ARC-MOD-001].
  - [ARC-MOD-004] The part whose moment it is shall declare the hook, naming no module and no
    module's operation, the roster's two hooks for signing fake drivers up alone excepted.
    *Held by:* none.
  - [ARC-MOD-005] Only core shall call the subscribers of a hook it declares as a list.
    *Held by:* none.
  - [ARC-MOD-006] A subscriber shall work on the connection it is handed, where it is handed one.
    *Held by:* in part: the linter's `awaits-inside-a-save`.
  - [ARC-MOD-007] A subscriber of a hook that asks a question (its name ends in `_read`) shall write
    nothing.
    *Held by:* none.
  - [ARC-MOD-008] A module shall define the steps it hands back to a change of core's. Steps of one
    name shall be one step.
    *Held by:* for the names,
    `test_hook_step_merge.py::test_two_parts_defining_one_step_name_differently_are_refused`
    and `test_a_change_gathering_two_different_steps_of_one_name_is_refused_as_it_is_built`.

A hook, a list of subscribers or one keyed by kind, is the framework's machinery; a moment that
concerns the league is core's, which declares its hook on that machinery, and one that concerns the
machinery alone (the bot starting, a timed event falling due, a module's switch read) is the
framework's. What this section says of core declaring and calling a hook holds for the framework's
moments as well. Where something in core has to let the modules act (a round's amendment judged, a
round amended or its timed work armed again, a round's timed work read as leads, a round, a division
or a season cancelled, a round's results made final, placements confirmed at a season's approval, a
seat committed for a driver in the ongoing states, a season's approval saved, a season's
configuration confirmed, a review gathering its lines, the placements review gathering each
division's lines, a division's channel faults read, a channel's uses read as a command sets it or as
a module is switched on (weather, results, attendance and signup answer it only while the module is
on), the channels a picture posts to read as an output is switched to one or the image module is
switched on (core answers it for the lineup and the calendar, and weather, results and attendance
each for their own outputs, only while on), the pictures' time zone, clock format or date format
changed or the calendar output switched (each part answers with the jobs that draw again what it
owns: core with the calendars of the divisions still racing, attendance, only while on, with the
standing check-in calls' pictures), the factory reset and the test-mode purge gathering the channels
each module holds, the purge asking each part for the messages it holds, a driver's signup name and
username read for a season, which the modules that draw a driver ask through core's reader, the
divisions a driver's accounts raced in read, the accounts holding a signup read, the faults in the
way of signing fake drivers up read and the fake drivers signed up and approved, a driver's standing
in a division read for the season's history, a season's fingerprint taken, a season's pending
test-mode steps read, a round's progress read for the season's status, a season's confirmation
judged, a division's final round read, a season ending, a season, division, round or driver deleted,
a driver merged into another or turned down, a driver's account changed, a base role changed, a
division's rounds changed, the bot packed, test mode turned on, the bot's in-memory state cleared,
the hub's panel gathering its options, a module's switch read), core declares a hook. The builder,
or the module's wiring it calls, signs each module up to it, and core calls whoever signed up. A
module turned on or off is not a hook but a change of the module's own [ARC-MOD-022].

Core declares the moment and what it hands over: what the moment concerns, where it concerns
anything (the rows, the round, the driver's accounts, the time its subscribers judge at, the jobs
the scheduler holds), and, where core holds one open, the connection its subscribers read and write
on (the save's own where the moment falls inside one, so that what they write is part of the save),
and, where core holds none, at most the database's path, each subscriber opening its own connection.
Each module signs up a function of its own, and core calls each in the order they signed up. A
subscriber may hand something back, which the hook gathers in that order; what core does with them,
if anything, is the moment's: a value to read or to keep, a line to write, a step to plan or to
register, a refusal to give. So a module's part of the moment is the module's own code, and a module
added later signs up without core changing, save that core names it where it shows which modules are
on (below). A link the dependency table allows between two modules is not one of core's hooks: there
the module depended on may name what it asks of its dependant, as results does of attendance
(below). Where a module reaches such a moment, either the moment is its own and its dependants are
reached through what the builder hands it, or a core function writes the change and calls the hook
itself.

*Rejected:* a hook as one object of named operations the builder fills in, one for each module's
part, which leaves core knowing what each module does at that moment. *Rejected:* only writing the
dependencies down as a table, which leaves each module's switch-off code in core. *Rejected:*
registering a module object for each module, more machinery than a handful of modules need.

### A module's switch

- [ARC-MOD-009] A keyed hook shall take one function for each key, on an object the builder makes,
  never on a registry kept at module level.
  *Held by:* none.
- [ARC-MOD-010] A module's switch shall be read through the reader its module signs up, asked for by
  the module's name.
  *Held by:*
  `test_module_service.py::test_each_switch_is_answered_by_the_reader_its_module_registered`.
  - [ARC-MOD-011] The framework's module service shall name no module.
    *Held by:* the linter's `module-service-names-no-module`.
  - [ARC-MOD-012] Asking for a switch nobody signed up for shall raise `SwitchNotSignedUp`.
    *Held by:* `test_module_service.py::test_a_switch_no_module_signed_up_for_is_an_error_not_off`.
- [ARC-MOD-013] A module shall check its own switch where its own work starts, the image module's
  nationality switch excepted, and work that finishes what the module announced while on
  [ARC-TIM-015, ARC-TIM-023].
  *Held by:* for attendance, `test_attendance_module_gate.py`; for the rest, none.

A kind of timed job takes its one handler [ARC-TIM-002], and a kind of a round's job its one
`/test-mode advance` step. Each keyed hook is an object the builder makes and each module's wiring
signs its own up on, as nothing is wired in after the bot starts [ARC-LAY-034].

A module's switch read is a keyed hook too, which the module's own work may also call. Core asks for
it by the module's name (`is_enabled`, or `is_enabled_on` on a connection the caller holds), because
core names the modules and shows which are on in the reviews (the core specification's "Modules"),
and keeps the dependency table. The key is the name the module's switch is asked by: `images` for
the image module, the module's own name for the rest. The framework's module service holds the keyed
hook and asks it by the key alone (`ModuleService.is_enabled`, as the start-up sweep does to pass a
disabled module over), and keeps no reader for any module: core asks by the module's name, which it
already holds, a module asks for its own switch by a key constant of its own, and a module asking
another's asks by that module's name as a literal and never imports its constant. A module added
later signs its switch up and nothing more; core knows its name for the switch and nothing more. A
module that never signed up is a fault in the bot's assembly. `SwitchNotSignedUp` is a `LookupError`
of its own type, so that no reader that stands aside takes it for an answer [ARC-ERR-022].

A hook does not replace the switch a module checks where its work starts. It only means core no
longer needs to know what the module does: for its switch, core knows the module's name, and nothing
else. The image module's nationality switch is the exception, being a league's setting and not a
module's work: it is read, set and recorded whatever the module's own switch says, for it governs
what the other modules ask of a driver in a league whose image module is off.

### The image module

- [ARC-MOD-014] The image module shall draw what it is handed, and import no other module.
  *Held by:* for the imports, `.importlinter`, `image-uses-no-other-module`.
  - [ARC-MOD-015] It shall post nothing. The two drawings that run in no job, a lineup a command
    draws and an `/images test` preview, shall each write their own notices to the log channel.
    *Held by:* for the two drawings' notices,
    `test_image_drawing_lineup.py::test_a_lineup_drawn_for_a_command_reports_its_notices_to_the_log_channel_in_one_message`
    and `test_image_cog_test_commands.py::test_the_notices_are_logged_as_well_as_shown`; for the
    rest, none.
  - [ARC-MOD-016] Another module shall reach it only through the drawing it is handed and the models
    image declares.
    *Held by:* in part: `.importlinter`,
    `results-attendance-and-weather-do-not-reach-image-s-services`, for image's drawing service,
    configuration and aspects.
  - [ARC-MOD-017] What a preview draws it shall read through a protocol of its own
    (`PreviewSources`), each part of which the owner of the data fulfils.
    *Held by:* `.importlinter`, `image-uses-no-other-module`.
  - [ARC-MOD-018] The part that posts a picture shall add the remedy to its line about a fault in
    it.
    *Held by:* none.

The image module is used by the others to draw their posts, and a module that finds it turned off
posts text instead, as the image module specification says [IMG-MOD-009, IMG-PST-007]. The image
module hands back the picture, or none, and the lines saying what the drawing had to report, so the
module that posts keeps the posting and chooses the kind of post (a standing post for a session's
table and the standings, a notice for a verdict and the batch's heading), and the lines reach the
log channel as lines of the job that posts. The two drawings that run in no job each write
their notices through the log writer they are handed (`ImageDrawing.draw_lineup_for_command`,
and `preview_runner` for a preview). The one `ImageDrawing` the builder hands every other
module carries each picture's gate, drawing and discard. The remedy for a fault names the
posting part's own command, which image, only drawing, does not know. Image's render and its
configuration are image's alone, so that the one gate and the fall back to text are the image
module's to keep and no module reaches round them. The builder joins the parts of `PreviewSources`
and hands them in. The image module implements the protocol core declares, and the builder
hands it in, as results reaches attendance [ARC-MOD-019]. Core's own graphics (the calendar,
the lineup) are asked for through it, with the capacity guards, the artwork signature and the checks
that a calendar or a lineup is wanted, and both season reviews' image section is asked for through
it too, with the faults that refuse a confirmation or an approval (the rasteriser, the templates,
the per-tier colours, the portrait settings), rather than drawn or read by importing the module.
With the module off the reviews ask it for the switch's line alone (`nationality_review_lines`),
through the same protocol and under the same catch-all as the module's review section
(`review_section`; the reviews' image section, under "Errors and failures"), because the
switch governs with the module off. Whether a driver's nationality is accepted at all is asked of it
too, as the nationality switch it reads whatever the module's switch says, by signup, by the bulk
sign-up of test mode and by the check of `/driver nationality`, each handed the drawing, so that no
module reads the switch's table but image. A picture's composer does not ask it: results and
attendance ask the drawing for each driver's flag, with the switch already applied. That is not the
object of named operations rejected above: a hook is a moment several modules take part in, and this
is a question one module answers.

### A module and one that depends on it

- [ARC-MOD-019] A module shall reach one that depends on it only through what the builder hands it.
  *Held by:* the contracts of [ARC-MOD-002].
  - [ARC-MOD-020] What it is handed shall read its own module's switch before it writes, except
    where a specification has it act whatever the switch says. A change type shall not read that
    switch: it asks `enabled` where its job serves the other module alone.
    *Held by:*
    `test_attendance_after_review.py::test_every_method_does_nothing_while_attendance_is_off`, for
    the first half.

Results reaches attendance through a protocol, handed in by the builder. What attendance does after
a round's review (recording the round's attendance and its pardons, recalculating after an
amendment, posting the sheet, finding the drivers a change sanctions, warning of the sanctions a
change would apply, saying which pardons an amendment's review may offer, checking, saving, changing
the roles of and announcing one driver's sanction, redrawing a lineup, reading the check-in of a
round ended as not held, naming what would stop a points amendment's recalculation) is a protocol
results declares, `AttendanceAfterReview`, and attendance implements it on its own functions. The
builder makes it once, attaches it to the bot and hands it to results, whose change types take it,
so results imports nothing of attendance. Of its methods, `enabled` reports attendance's switch,
`sync_hint` only words the hint naming the "attendance sync" command and reads no switch,
`change_sanction_roles` acts whatever the switch says, as [ATT-SAN-039] requires, and so do the six
reads that only read attendance's tables (`pardons_of_on`, an amendment's snapshot of the round's
pardons; `attendance_row_of`, a driver's attendance row; `latest_scored_round`, a division's latest
scored round; `recorded_pardons`, a round's recorded pardons, and `recorded_pardons_on`, the same
on a save's own connection; `called_to_check_in`, the drivers called to a round's check-in), having
no write to withhold. Every other method checks the switch itself, on the connection it is handed
where it writes, and does nothing while the module is off.
The placement service, which a sanction moves seats through, the team-role service that gives and
takes its roles and the lineup poster that posts the lineups it touches are handed to attendance's
implementation by the builder and not looked up on the bot.

*Rejected:* results calling attendance's functions directly and checking the switch itself, which is
the dependency the table forbids and leaves each caller to remember the switch.

### Turning a module on and off

- [ARC-MOD-021] A module's service shall hold the code that turns it on and off, and `/module` only
  the command, the confirmation and what the dependency table takes with it.
  *Held by:* none.
  - [ARC-MOD-022] A switch-on or a switch-off shall be a change of the module's own: a `Setting`
    where it only saves, a change type of its own where it posts or removes on Discord.
    *Held by:* in part:
    `test_league_bot.py::test_a_module_s_switch_is_its_own_settings_signed_up_by_the_builder`.
  - [ARC-MOD-023] Where one module's switch-off takes another's with it, the dependent module shall
    offer its own as a function on the connection it is handed, and the builder shall hand it to the
    change that cascades.
    *Held by:* none.
  - [ARC-MOD-024] Turning a module on shall be all or nothing: what it kept is checked and what it
    must put back is put back before the save, and undone where the save does not follow
    [COR-MOD-020]. A timed job that its own specification arms again later may alone fail after the
    save.
    *Held by:*
    `test_module_enable_disable.py::test_a_switch_on_whose_kept_channels_cannot_be_checked_leaves_the_module_off`,
    `test_module_disable_signup.py::test_a_restore_discord_refuses_part_way_leaves_signup_off_and_takes_back_what_it_set`.
  - [ARC-MOD-025] What is put back shall be put back in two steps, one that records what stands
    there and one that restores and can be undone.
    *Held by:*
    `test_module_disable_signup.py::test_a_restore_run_again_after_a_stop_takes_back_to_the_first_record`,
    for signup, the one module that puts anything back.
  - [ARC-MOD-026] Turning a module off shall keep its settings [COR-MOD-012]. Its timed jobs are
    removed, or find the switch off as they fire, save the deletion of a held signup channel and a
    round's start. What a module has up through the shared part comes down by the comparing in the
    switch-off's save, and its timed steps find the switch off.
    *Held by:* in part:
    `test_module_enable_disable.py::test_re_enabling_attendance_keeps_the_league_s_settings`,
    `test_weather_off_and_over.py::test_switching_weather_off_replaces_what_is_up_with_one_note_a_division`.
  - [ARC-MOD-027] An output switched to a picture shall have the channels it posts to checked before
    the save.
    *Held by:*
    `test_picture_channels.py::test_the_check_refuses_naming_what_each_channel_lacks_and_each_channel_gone`.

The code that turns a module on and off sits next to the code that sets up what turning it off must
remove. Kept apart, a switch-off comes to miss what setup added, as signup's switch-off came to
leave behind the permission its setup gives the league admin role on its channel. What a league sees
of a module turned on or off is set by the core specification [COR-MOD-007, COR-MOD-012,
COR-MOD-019] and by each module's, not here.

A module saved as on with a channel it cannot use, or a permission it could not put back, would look
ready and fail later, in the middle of a season. Where a timed job is not armed after the save, the
league is told. A module's settings are kept so that turning it off to look into a fault does not
cost a league its setup. What it produced is another matter, for its own specification: results
turned off once placements are confirmed takes the season's results with it [RES-MOD-020]. Of the
two timed jobs that act whatever the switch says, the deletion of a held signup channel finishes
what the module announced, and a round's start is the round's own. A module starts off
[COR-MOD-004]. *Rejected:* modules on by default, which would have a new league answer for features
it never chose.

The two changes are of the kinds `module.on:<name>` and `module.off:<name>`, by which core's
`/module` command asks for them. One that is a `Setting` may have work after its save that nothing
waits on, as the removal of its timed jobs is. Results' switch-off is handed attendance's.

A module that keeps channels while it is off has its switch-on check them. The switch-on is a
`Setting` with a step before its save, which core's check (`core/services/modules/kept_channels.py`)
supplies and which the module hands its own reader of the channels it kept, with its own needs of
the bot in each: core names no module in it, and each module's reader is built from the one
statement of its channels that its confirmation faults also read (a table of them, or, for the one
channel of weather and of signup, the constants it is named and set by, signup's needs being stated
once and read by `/signup open` for the part it needs to post). The channel hook is read as the
switch-on runs and a module answers it only while it is on, so a channel it kept does not count
against another setting while it is off, and the switch-on claims it again, clearing what another
setting took meanwhile (core_specification.md [COR-MOD-015, COR-MOD-017] and [COR-CHN-010]).
Signup's channel is the server's, not a division's, so its reader answers with no division.
*Rejected:* an `After` step that undoes the switch-on, and the check in `check()`; the reasons are
in `setting_change`'s docstring.

An output's channels are checked in the same way as a module's, by a step before the save
(`core/services/modules/picture_channels.py`), which the image module hands the outputs the change
switches on, read on the connection the step holds, and which asks the hook of the channels a
picture posts to. Core answers its own channels for the lineup and the calendar alone, and each
module answers for its own, only while it is on, as its channel uses are answered. Every need is
asked as if the output were a picture, Attach Files among it, whatever the output's switch holds
now, so the answers fix the need and do not ask the drawing what a picture could attach: the step's
connection is held, and nothing but it may be awaited [ARC-DAT-006]. The step judges every channel
strictly (`channel_presence`) and once however many outputs post to it, so that a channel gone or
lacking a permission refuses, and a channel it cannot read ends the setting on a fault with nothing
saved. The image module's switch-on makes the same check of the outputs already on, since the
configuration is kept while the module is off. An output left as text has no channel judged
[IMG-MOD-035], nor has a module that is off, a cancelled division or a finished season
[IMG-SET-018]. The check names no module, and the image module calls it, never the hook.

What a switch-off took off the server is put back by two further steps before the save, after the
check: a record step, which keeps what it found there, and a restore step, which is undone where the
switch-on does not go through, so that nothing is half-set (the undo is framework.md's, "Settings").
The record is a step of its own so that a restore run again after a stop takes back to the first
record. The steps of signup's switch-on are in signup_module.md.

### What the parts state of themselves

- [ARC-MOD-028] Each part shall state once what its channels need of the bot, and every check of a
  channel shall read that statement.
  *Held by:* none.
- [ARC-MOD-029] Each part shall answer `channel_uses_read` with the channels it uses, so that no
  channel serves two purposes [COR-CHN-005].
  *Held by:* `test_channel_registry.py::test_a_channel_in_use_is_found_whatever_uses_it`, for the
  parts there are.
- [ARC-MOD-030] Every store of league state in memory shall be cleared by a pack and a factory
  reset, or be named as holding none.
  *Held by:* in part: for a store missed, the linter's `stores-in-memory`; for the clearing,
  `test_in_memory_state.py`.
- [ARC-MOD-031] A name that starts with an underscore shall be used only inside its own module.
  *Held by:* the linter's `private-names`.
  - [ARC-MOD-032] What a module offers the others shall be public, and its docstring shall say what
    it promises.
    *Held by:* none.

A channel is judged when a command sets it, at a confirmation, as a module is switched on, and
before a repost. Judged from one statement (`channel_needs`, in each part's own services, from the
named permissions in `core/models/channel_needs.py`), those checks cannot disagree about what a
channel needs.

The registry (`channel_registry_service`) asks `channel_uses_read` as a command sets a channel or a
module is switched on. State that a league's pack or factory reset left in memory would answer for
the next league.

The underscore is PEP 8's convention, extended to the files of one module.

---

## How a change is carried out

### One queue

- [ARC-CHG-001] Every change to the bot's data shall go through the one queue, whoever or whatever
  asks. A command that only reads does not.
  *Held by:* the linter's `saves-outside-a-change`.
  - [ARC-CHG-002] Beside the presses on a stop notice and a restore's swap at start-up, three are
    excepted: `/bot pack`, the factory reset's wipe, and the portrait register.
    *Held by:* in part: the linter's check of [ARC-CHG-001], which names the pack and the portrait
    register.
  - [ARC-CHG-003] The queue shall be kept in the database.
    *Held by:*
    `test_change_queue.py::test_a_change_cut_off_by_a_stop_carries_on_from_the_first_step_not_done`.

The queue is one durable list of jobs, so that a change waiting on it survives a stop. What asks for
a change may be a person (a command, a button, a form, a typed answer), a timer, a Discord event (a
member leaving), or a handler or start step the start-up sweep calls. Carrying out changes on the
spot is what left data half-changed when two presses overlapped, the bot stopped part-way or a step
failed, and what let a success be reported over a change only half done.

*Rejected:* putting only the championship changes, or only the long approvals, through the queue,
which leaves every other change with the same risks. *Rejected:* each command writing its own audit
record, which is how some settings came to have none.

Three changes stay off the queue, each with its reason. `/bot pack` is refused while any lane holds
a job, save the queued note that its own confirmation panel is open and an edit of a post that has
failed (the core specification's [COR-PAK-003]), so it cannot be a job itself, and it saves in one
transaction, dropping that note and ending such edits in it (`pack_service`'s docstring). A failed
edit offers Retry alone, so one stuck on a bug would otherwise keep a pack out for good, and a pack
forgets the post anyway. The factory reset's wipe puts a freshly migrated database in place of the
one the queue lives in (`wipe` in `factory_reset_service`); its clean-up of Discord is an exception
of its own [ARC-PST-004] (`clean_discord`'s docstring). The third is the image module's portrait
register (`driver_portraits`, saved by `_record` and `_disown`): a portrait is fetched from Discord
and its file written in a refresh the render budget or a stop may cut off, and in a queued job that
draws a lineup, so the register is written around the file, the row claimed before it and the key
recorded after, and each write commits on its own connection, apart from any change, including where
a queued job discards a portrait; a queued job would make the file's write wait on a record of it.

What whoever asked is told, and when, is the core specification's. The design allows for Discord
letting a reply be updated for only 15 minutes after the member acts (the life of an interaction's
token): an outcome that comes later goes to the log channel instead, and whatever the specifications
ask to be recorded of a change goes there however long the change takes.

*Rejected:* making whoever asked wait for the result, which shows them nothing until the end, and
nothing at all if the change takes longer than those 15 minutes.

A change one of whose jobs deletes the channel its reply stood in may say so
(`ChangeType.reply_taken_down`, which reads what became of the change and answers with the channel
and the line to tell instead). The queue leaves such a reply alone, at the end and at a stop alike,
rather than edit a message that went with its channel and log the refusal as a fault, and where the
reply cannot be updated otherwise it asks the interaction channel to be told the line as a
follow-on, `channel.tell`, in the save that marks the change done. A change holding no reply may
give the hook too, where it deletes the channel its message to the member stood in. The queue stays
blind to the modules: it reads the hook and the interaction channel in the settings' own protocol,
and knows nothing of the change that answered.

### Checked twice

- [ARC-CHG-004] A change shall be checked when it is asked for, and again as it starts.
  *Held by:*
  `test_change_queue.py::test_a_member_s_request_failing_its_check_is_refused_at_once_and_nothing_is_queued`,
  `test_setting_change.py::test_a_setting_its_check_refuses_when_it_runs_is_refused_and_says_why`.
  - [ARC-CHG-005] What a check refuses shall be read from the database and the queue, never from a
    flag kept in memory, save state that a specification lets a restart lose.
    *Held by:* none.
  - [ARC-CHG-006] A change the bot asked shall be dropped where its work is no longer due, and shall
    be stuck where its check refuses it for any other reason [ARC-CHG-023].
    *Held by:* `test_change_queue.py::test_a_bot_change_no_longer_due_is_dropped`,
    `test_change_queue.py::test_a_bot_change_its_check_refuses_stops_the_queue_and_is_checked_at_each_try`.
  - [ARC-CHG-007] What a round's amendment keeps for its later steps shall be read with a fallback,
    for a record kept by an earlier version of the bot.
    *Held by:*
    `test_round_amend_change.py::test_an_amendment_stopped_across_the_update_reads_each_module_s_windows_afresh`.

Whatever can be checked is checked (the channel exists, the bot may post there, the text fits, the
change is allowed in the season's current stage). It is checked again when the worker takes the
change up, since changes ahead of it may have moved the season on. A request a person made that
fails is refused, and the queue goes on. A change type may ask, for a member's change its check
refuses as it starts, a change of its own in the refusal's save (`ChangeType.on_refused`), as a step
asks a follow-on: a season's approval and a mid-season placements confirmation use it to tell the
review's channel of a refusal its member can no longer be told of. It may likewise ask one where a
league admin discards a member's change stopped at its check before any job of it started
(`ChangeType.on_discarded`), saved with the Discard. A refusal callback that raises stops its lane
at the change's first job, as a check that raises does (save in a member's settings change or `/bot
init`, described below), and the change is checked again at each try; a discard callback that raises
is logged on the host and the Discard goes ahead without it, Discard being the queue's last way past
a stop. *Rejected:* planning a step on the refused change, which would leave a refused change with
jobs to run. A change a timer, an event, or a handler or start step the sweep calls asked for, whose
work is no longer due, is dropped for the reason that a job fired after its work was cancelled does
nothing [ARC-TIM-001]. Where its check refuses it for another reason (a channel unset, the bot's
permission lost), it has nobody to refuse, so it is stuck like a job that fails [ARC-CHG-023], at
its first job and with the check's reason, and is checked again at each try. So does any change,
a member's included, whose check raises as it starts, save a member's settings change or `/bot
init`: a change type that gives `ChangeType.on_check_fault` has such a change ended in one save as a
failure and the lane goes on [ARC-CHG-024], while a bot's change of the same type still stops its
lane. Meanwhile the log channel records what failed, as the core specification has it do
[COR-QUE-042, COR-QUE-073]. This `steward_module.md` §4 designs for a cycle's close, made bot-wide.

A check that must refuse a press while the same approval is already in hand reads the queue
(`unfinished`, or `in_hand` where the refusal names the job it waits on), which give the changes of
the kinds asked for that are queued, running or stopped on a failure, leaving out the one whose
check is running (`CheckContext.change_id`). Read from the database and the queue, a refusal holds
across a restart. Where a specification lets a restart lose the state a change reads, that state may
be held in memory: the change it feeds reads it, and finds its work no longer due after a restart,
as results' penalty-review staging does. A bot's request that this check finds no longer due (a
review reopened for a round that has since gone final) is dropped, not stopped: only an unusable
submission channel stops its lane there, a deleted one being replaced (`results_module.md`, "A
submission channel deleted by hand"). Where a league should read why, the check gives the verdict a
line (`Verdict.not_due`'s `line`), and the queue writes it to the log channel in the save that ends
the change, as results' carry of a moved channel's posts does.

What an amendment keeps is read with a fallback because the queue outlives an update of the bot: an
amendment stopped before the update is carried on after it, from a record the earlier version wrote.

### All or nothing

- [ARC-CHG-008] What must be all or nothing shall be saved in one step, its posts coming after.
  *Held by:* none.

A points amendment's approval is such a change [RES-CHG-052], and so is a stewarding cycle's close
(`steward_module.md` §4). A round's approval is one such step: the penalties or corrections, the
recalculated points, the round's attendance, the standings snapshots and the round's new status are
saved together, and a fault in any of them rolls the whole step back and stops its lane there
[RES-REV-092].

### Lanes

- [ARC-CHG-009] A lane shall carry out one job at a time: its changes with a chain of steps in the
  order asked, save the overtaking of [ARC-CHG-028], and its posts in the order they fell due. A
  save stands apart [ARC-CHG-041].
  *Held by:* `test_change_queue_lanes.py::test_changes_run_in_the_order_asked_within_a_lane`;
  `test_queue_order.py::test_the_posts_of_a_queue_go_up_by_due_time_then_place_then_part`;
  `test_schema_rules.py::test_the_queue_holds_one_running_change_per_lane`.
  - [ARC-CHG-010] A change type shall give its lane from its payload, and a follow-on shall take its
    own kind's lane.
    *Held by:* `test_change_queue_lanes.py::test_a_change_takes_its_type_s_lane`,
    `test_change_queue_lanes.py::test_a_follow_on_takes_its_own_kind_s_lane`.
  - [ARC-CHG-011] No call to Discord shall be made under the write lock.
    *Held by:* `test_change_queue_lanes.py::test_no_discord_call_is_made_under_the_write_lock`.
  - [ARC-CHG-012] A save shall ask again, under the lock, whether its job is still due and its
    conversation still stands.
    *Held by:*
    `test_change_queue_lanes.py::test_a_save_finds_its_job_no_longer_due_where_a_league_save_landed_after_its_check`.

The queue is divided into lanes: the *league lane* (`"league"`), one for each division
(`"division:<id>"`), one for the hub (`"hub"`) and a *conversation lane* for each channel the bot
opens for a conversation (`"channel:<id>"`). Which lane carries what is the core specification's
[COR-QUE-018, COR-QUE-019, COR-QUE-020]; a job gives its lane from its payload, so that the same
request always lands on the same lane. A conversation lane writes only its conversation's own
tables, held at run time [ARC-DAT-012]: the sessions a round's submission collects are its own until
its review opens, and so are a resubmission's drafts, while the swap of the round's results is the
league's. What a conversation hands the league waits on the league lane in order with the league's
other changes, and what that work posts back into the conversation goes by the conversation's lane
[ARC-CHG-013], so that a broken channel stops only that conversation.

Of a lane's changes with a chain of steps, nothing overtakes the one at its head, not even one whose
job is stopped, save a change of a kind marked `ChangeType.overtakes_a_stop` [ARC-CHG-028]:
`QueueOrder` takes, of each lane, its running change or else its oldest queued one, or such an
overtaking change queued, or already running past the stop, behind a stopped head not yet due for a
try. Its posts and its work on Discord are chosen apart from those changes, which they neither hold
nor are held by. Posts go up by the time each was due, then the place of its kind, then its part,
all saved with the job, so that a restart changes nothing. A stuck post holds the later posts of
its lane; an edit, a deletion and work on Discord neither hold a post nor are held by one. A job
that waits for another by name steps aside until no unfinished post that holds its lane, save or
work on Discord has that name, so that it never blocks the one it waits for, on whatever lane that
stands.

Lanes run side by side: every lane that is not a conversation's at once, and at most three
conversation lanes with them, the rest waiting oldest change first. One worker besides does every
save, oldest turn first across the lanes, a save getting its turn when nothing it waits for is left.
SQLite lets one writer in at a time, so one write lock, taken round each save and released at its
commit, keeps that single writer in the process, and a long save makes another lane's save wait in
Python rather than fail on SQLite's busy timeout. The question asked again under the lock
(`still_due`, and `conversation_open` for the conversation) is asked in the save of a save step,
and of a step with a record, since another lane's save may have landed between the check and the
save. The tests run the lanes one at a time, taking the runnable lane head with the lowest change
number, so a test's outcome does not depend on timing. A change's posts hold its lane's worker while
they are sent, so a long run of posts delays what is behind it on that lane; that is the price of
one job at a time to a lane. Job numbers are one sequence across the lanes, so that "job #N" names
one job anywhere. The specifications call the league lane "the queue" and a conversation lane "a
conversation's lane".

- [ARC-CHG-013] What a conversation hands the league it shall ask of the league lane as a follow-on,
  and league work shall post into a conversation by asking a change of that conversation's lane.
  *Held by:* none.
  - [ARC-CHG-014] A change that ends a conversation shall mark it ended in its own save, and do
    nothing else to the lane.
    *Held by:*
    `test_change_queue_lanes.py::test_a_conversation_s_waiting_change_is_dropped_once_the_league_has_ended_it`,
    for the dropping.

A conversation ends by the league's hand or its own, and its waiting turns are then dropped. Which
changes end a conversation, and the exception a round's cancellation makes for the pastes waiting in
its submission, are the core specification's [COR-QUE-024, COR-QUE-025]. Each change of an ended
conversation's lane is found no longer due when its turn comes (`conversation_open`), and dropped
with a line saying so; a closing change asked back by the league needs only its channel to stand. A
cancellation marks the submission closed and leaves its row, so `conversation_open` still holds and
each waiting paste reaches its turn, where its judging job refuses it; the conversation ends when
its channel's deletion removes the row. A job of that lane already stopped stays stopped, with its
notice, and the bot makes no try of its own on it (`_choose` clears its `next_try_at`): a Retry runs
a try that finds it no longer due and clears the stop, a Discard drops it (unless the job cannot be
discarded). A refused deletion of the conversation's channel stops the lane that asked: a
conversation ending itself stops its own, a league change ending it stops the league.

- [ARC-CHG-015] A request repeating the last change saved on its lane, and not yet started, shall be
  turned away, but for a kind that may be repeated. The bot's own bookkeeping notes, posts and work
  on Discord are passed over in finding that change; a post already waiting is one job
  [ARC-CHG-042].
  *Held by:*
  `test_change_queue.py::test_a_request_repeating_the_last_change_asked_for_before_it_starts_is_refused_saying_so`.

A change is named by what it does, what it acts on and the values it sets (approving a round's
appeals, reposting a division's calendar, setting a division's channel to a given one), and that
name is its key. The key is compared with the last change saved on the request's own lane, whatever
became of it. The bookkeeping notes (`ChangeType.bookkeeping`, such as a confirmation's) are passed
over so that a note landing between two identical requests leaves them one request. A member's
request is refused, a bot's dropped (the core specification's [COR-QUE-015] holds what a member is
told, and when a request is queued again). A change of a kind that may be repeated, such as a
repost, is never turned away as a repeat, since it reads what it posts when it runs. A change that
can only be done once, such as approving a round's appeals, is refused by the checks once it has
been done, since the round has moved on. The rule turns a repeat away only while the first has not
started; a change that must also be refused while the first is under way, or stopped, asks the queue
(`unfinished` or `in_hand`) in its own check.

### The kinds of job

- [ARC-CHG-039] Besides a change with its chain of steps, a job shall be a save, a post or work on
  Discord, each one row of the queue with one step.
  *Held by:* `test_schema_rules.py::test_a_job_s_kinds_of_work_match_the_enum`.
  - [ARC-CHG-040] A save job shall be checked and written in one transaction, which awaits nothing
    but its connection [ARC-DAT-006].
    *Held by:* in part: `test_queue_saves.py::test_a_save_is_checked_again_in_its_own_transaction`.
  - [ARC-CHG-041] Every save job shall be carried out by one worker, which waits for nothing on
    Discord. While a change with a chain of steps is acknowledged, which holds the asking lock, a
    request not yet saved still waits, and so does a save whose work on Discord a lane has yet to
    finish.
    *Held by:*
    `test_queue_order.py::test_saves_are_done_oldest_first_whichever_queue_they_were_asked_in`,
    `test_queue_saves.py::test_a_save_goes_through_while_discord_is_slow_to_take_a_post_of_its_queue`,
    `test_queue_saves.py::test_a_save_goes_through_while_discord_is_slow_to_be_told_of_an_earlier_one`,
    `test_queue_saves.py::test_a_save_goes_through_while_discord_is_slow_to_take_an_acknowledgement`,
    `test_queue_saves.py::test_a_save_waiting_to_be_done_goes_through_while_a_change_s_acknowledgement_is_slow`,
    `test_queue_saves.py::test_a_save_goes_through_while_discord_is_slow_to_take_a_retry_s_line`.
  - [ARC-CHG-042] At most one job shall wait for each post.
    *Held by:* `test_schema_rules.py::test_only_one_job_waits_for_each_post`,
    `test_queue_posts.py::test_a_post_already_waiting_is_not_added_again`.
  - [ARC-CHG-043] No two kinds of post shall wait for each other.
    *Held by:*
    `test_queue_posts.py::test_kinds_of_post_that_wait_for_each_other_stop_the_bot_from_starting`.
- [ARC-CHG-044] A failure shall be sorted into its kind by `FaultSorter` alone, and when its job is
  tried, and when its notice and mention are due, shall follow from that kind (`Tries`), save that
  the notice of a change with a chain of steps is due at its first failure.
  *Held by:*
  `test_fault_sorter.py::test_a_failure_is_sorted_into_its_kind_with_the_words_to_show`,
  `test_tries.py::test_the_next_try_falls_after_one_minute_then_every_five_and_a_bug_is_tried_once_more`,
  `test_tries.py::test_the_notice_is_due_at_once_save_for_a_short_temporary_fault`.
- [ARC-CHG-045] `ChangeQueue` shall ask, run and finish; the choice of the next job (`QueueOrder`,
  which only reads), the stop notice (`StopNotice`), Discard (`Discards`), the held reply
  (`Replies`), the locks (`QueueLocks`) and the schedule of tries (`Tries`, which holds nothing and
  reads no database) shall each be a class of its own.
  *Held by:* none.
- [ARC-CHG-046] The queue's locks shall be `QueueLocks`', taken in one order: a lane's, then the
  asking lock, then the save worker's, then the writing lock. The save worker shall choose under
  its own and never take the asking lock, and no one shall hold its own across a call to Discord.
  *Held by:* in part: `test_change_queue_lanes.py::test_two_lanes_saves_never_overlap`,
  `test_queue_saves.py::test_a_save_goes_through_while_discord_is_slow_to_take_an_acknowledgement`,
  `test_queue_saves.py::test_a_save_goes_through_while_discord_is_slow_to_take_a_retry_s_line`,
  `test_queue_saves.py::test_a_save_waiting_to_be_done_goes_through_while_a_change_s_acknowledgement_is_slow`.
- [ARC-CHG-047] The framework shall read no meaning into a job's name, what it is about or what it
  waits for; of the lanes' names it knows only the league's and a conversation's [ARC-LAY-006].
  *Held by:* none.

A save, a post or work on Discord is filled in as a `SaveJob`, a `PostJob` or a `DiscordJob` and
registered and asked for as a change type is (`job_kinds`), so a job keeps a change's numbering,
lines, notice and dispatcher. A save that first needs something done on Discord, such as a channel
made, asks it as a job of its own that it waits for; where the save is then refused, fails, is
dropped or is discarded, what was done is undone by a further job, so that the save worker never calls Discord. A
save may be marked as refused while what it is about is being ended (`queue_records.mark_ending`),
the mark saved with the change that begins the ending. *Rejected:* a second table of jobs, which
would need its own numbering, stops and restart; and one worker for saves and posts together, which
lets a stuck post or a slow Discord hold up a save.

### Steps, each saved with its mark

- [ARC-CHG-016] A step's changes, its audit record and its mark shall commit together or not at all.
  A step marked done shall not run again.
  *Held by:* `test_change_queue.py::test_the_audit_record_and_the_log_line_are_saved_with_the_step`,
  `test_change_queue.py::test_a_step_marked_done_is_not_run_again_after_a_restart`.
- [ARC-CHG-017] A restored state shall bring back no queue [COR-SAV-023].
  *Held by:* `test_backup_service.py::test_a_restored_state_brings_back_no_queue`.

A change is made of steps, and each step is a job with a number of its own, which every line about
the job carries (the core specification's [COR-QUE-002] says it is never reused; the database issues
the numbers, and a restore and a factory reset, which put another database in place of the live one,
write the live one's highest number into it first). A member's request is acknowledged once, though
it is made of jobs that run one after another. The worker opens each saving step's connection and
hands it down, and what commits on it includes the change's audit record where it has one. After a
restart, the worker carries on from the first step not marked done.

*Rejected:* starting a cut-off change again from the top.

Restoring a saved state empties the queue that comes back with it, so a change under way when the
state was saved is not resumed. A restore waiting for its restart is the other side of it: the swap
replaces whatever the bot did after the staging, so the bot stands still from before the staging
copies anything until the restart, the scheduler held and the queue taking nothing (`framework.md`,
"The standstill").

### Posts are remembered

- [ARC-CHG-018] A posting step shall save its message id with its mark, in its `record`.
  *Held by:* `test_change_queue.py::test_a_posting_step_saves_what_its_record_writes_with_its_mark`.
  - [ARC-CHG-019] A `record` shall commit nothing, and a save step shall carry none.
    *Held by:* for the second half, `test_change_queue.py::test_a_save_step_cannot_carry_a_record`.
  - [ARC-CHG-020] The message a post replaces shall be deleted by a step of its own, after it
    [COR-QUE-079].
    *Held by:* none.
  - [ARC-CHG-021] A post shall be found by its kept id, never by scanning a channel, the buttons of
    a driver's signup channel alone excepted.
    *Held by:* none.
  - [ARC-CHG-022] A part that keeps a message's id shall answer `held_messages_read` with it,
    whatever its switch and in any season. The framework answers for every message in `posts`, so a
    module keeps none of a post on the shared part and answers nothing for it.
    *Held by:*
    `test_test_mode_purge.py::test_every_column_that_records_a_message_is_held_from_the_purge`.

A posting step sends the post first. A step that is not a save may carry a `record`, which the
worker runs on the connection of the save that marks the step done, before the mark, so the id and
the mark commit together or not at all. A save step needs none, as it writes in its own run. A
`record` runs also where a deletion or an edit finds its message already gone, so that a row tied to
that message is still closed. *Rejected:* a save step after each post to write its id, which doubles
the jobs a review numbers and stops on, for no gain. The step that deletes a replaced message reads
the old message's id, which the posting step saved beside the new one, so the new post stands before
the old one goes. Three windows remain. If the bot stops after a post is sent but before its id is
saved, the step runs again after the restart and sends a second copy, and the first copy is left
behind. The old and new messages stand together between a post and the deletion after it: until the
change finishes on restart, if the bot stops in between, or for as long as the deletion's stop lasts
[ARC-CHG-023]. And a conversation's job may send its message just as the league ends that
conversation: the job's save then finds the conversation no longer due and records nothing, so the
message stands untracked until the ended conversation's channel is deleted. That one arises only in
a conversation's own channel, which the ending takes down. The design accepts all three. The third
is a conversation's post, which no rule of replacement covers. A `record` that raises is not a stop
of the bot: its save is rolled back, its lane stops at the job like any failure, and what the step
returned is kept on the job (`StepContext.kept`, which a step's next try reads, and which the first
try finds empty), so the next try removes the copy already sent before it posts again. Where one
message of a post of several fails, those already sent are taken down at once [ARC-PST-022], and
only one that could not be deleted is kept on the job, for the next try to remove. Scanning the
channel to spot a copy left behind is not done: `steward_module.md` §7 rejects scanning a channel
as guesswork, and that reasoning carries over.

Whoever keeps an id answers `held_messages_read` so that the test-mode purge leaves the post (the
core specification's [COR-PRG-003]). A guard test holds every column whose name records a message id
to a reader (`test_every_column_that_records_a_message_is_held_from_the_purge`), so a module that
adds one, stewarding included, answers for it or fails the suite.

The buttons a driver's signup channel carries are found by reading the channel back. The channel is
short-lived and holds one driver's dialogue, so a read finds every message the bot posted in it
without a guess about which are its own; the read edits only the bot's own messages that carry a
signup button, and nothing else. Which jobs read it, and which take a button down by the id its own
press carries and read nothing, is `signup_module.md`'s. The ids of the latest review panel and of
the latest correction choices are kept, but to tell a press on a replaced message apart, not to find
its buttons. *Rejected:* keeping each message's id to find its buttons by, which would add a stored
id for every question and every earlier set of choices.

A deletion that is a step of a chain stops its lane where it fails, like any other step. A deletion
that follows a post which was discarded deletes nothing, since the post left no new message for the
old one to give way to. A deletion that is discarded leaves both messages standing.

### Posts compared in the save

A module on the shared part does not post for an event: it says what should be up, and the framework
puts the difference right (`framework.md`, "Posts kept as they should be").

- [ARC-CHG-048] What should be up shall be compared with what is up inside each save, after its
  writes and before it commits, and the jobs that put the difference right saved with the change, as
  a message said once is saved with the change that says it.
  *Held by:*
  `test_compare_in_the_save.py::test_a_change_and_the_posts_it_asks_for_are_saved_together_or_not_at_all`,
  `test_compare_in_the_save.py::test_a_saving_step_of_today_s_commands_compares_too`,
  `test_compare_in_the_save.py::test_what_a_post_records_as_it_goes_up_is_compared_too`,
  `test_say.py::test_a_message_is_said_only_with_the_change_that_says_it`.
- [ARC-CHG-049] A kind of post and a timed step shall read what they need of the queues in hand once,
  and then say what is wanted without the database.
  *Held by:* none.
- [ARC-CHG-050] The `Comparer` shall write nothing, and a post on the shared part shall be sent,
  edited, moved and deleted only by the `Poster`'s jobs, each of which looks again as it runs.
  *Held by:* for the looking again,
  `test_poster.py::test_a_post_no_longer_wanted_by_the_time_it_runs_is_not_posted`,
  `test_post_edits.py::test_an_edit_no_longer_needed_by_the_time_it_runs_is_not_made`.
- [ARC-CHG-051] `WakeUp` shall mark what has been reached and carry none of it out: each marked
  moment of a timed step shall be a save of its own.
  *Held by:* `test_wake_up.py::test_a_stop_between_a_moment_s_mark_and_its_step_loses_no_step`.

Comparing in the save leaves no stop between a change and the posts it owes, and makes "is anything
still waiting?" true at every moment a check asks it. A read for each subject costs half as much
again as one read for each kind, and a `wanted` with no database cannot await in the middle of a
save [ARC-DAT-006]. A job that looks again does what is true when it runs, so a change made while it
waited costs no second job.

*Rejected:* a comparison after the commit, which a stop could lose. *Rejected:* each event's own
code asking its posts and deletions, which left a post up, missing or doubled wherever nobody had
written it for the event.

### A job that fails is stuck until it is cleared

- [ARC-CHG-023] A job that fails shall be stuck until it is cleared, save as beneath. A change with
  a chain of steps shall stop the later such changes of its lane, and a post its later posts; a
  save and work on Discord shall hold only what waits for them by name, and an edit or a deletion
  shall hold nothing.
  *Held by:*
  `test_change_queue.py::test_a_fault_stops_the_change_and_keeps_what_earlier_steps_saved`,
  `test_queue_posts.py::test_a_stuck_post_holds_the_later_posts_of_its_queue_and_of_no_other`,
  `test_queue_saves.py::test_a_save_of_the_bot_s_own_that_fails_is_tried_again_and_holds_only_what_names_it`,
  `test_discord_work.py::test_a_refused_role_holds_only_what_names_it_and_is_tried_again`,
  `test_queue_order.py::test_a_failed_edit_or_deletion_holds_back_no_post_even_one_that_waits_for_its_name`.
  - [ARC-CHG-024] A league's setting shall end on a fault and let its lane go on, except one that
    recalculates and posts as `/attendance sync` does.
    *Held by:*
    `test_setting_change.py::test_a_fault_before_or_in_the_save_saves_nothing_says_to_run_it_again_and_the_lane_goes_on`.
  - [ARC-CHG-025] So shall `/bot init`.
    *Held by:* `test_bot_cog.py::test_bot_init_ends_on_a_fault_without_stopping_the_queue`.
  - [ARC-CHG-026] So shall roles moved after a driver's, a team's or a division's change, and the
    permissions and buttons of a signup's channel that Discord refuses.
    *Held by:* for the roles,
    `test_role_moves.py::test_the_role_step_takes_then_gives_and_a_refusal_ends_the_job`; for the
    rest, none.
  - [ARC-CHG-027] So shall the swap of `/driver` and `/signup` after a change of test mode.
    *Held by:*
    `test_driver_commands_swap.py::test_a_swap_discord_refuses_ends_on_a_fault_and_the_toggle_stands`.
  - [ARC-CHG-028] A setting that repairs the bot, or that points it at a channel, shall overtake a
    stopped change.
    *Held by:* `test_league_bot.py::test_every_channel_setting_overtakes_a_stopped_job`.
  - [ARC-CHG-029] A message already gone shall fail no job that deletes or edits it.
    *Held by:*
    `test_change_queue_retries.py::test_a_message_already_gone_completes_a_delete_without_a_line`,
    `test_change_queue_retries.py::test_a_message_already_gone_completes_an_edit_with_a_line`.
  - [ARC-CHG-030] A stop that cannot be recorded shall be logged on the host, and the job tried
    again.
    *Held by:*
    `test_change_queue.py::test_a_fault_while_recording_a_stop_is_logged_and_the_job_is_tried_again`.

A job may fail from Discord or from the bot: a post refused, a fault in the bot's own code, a check
that raises as a change starts. Nothing behind a stopped change on its lane's chain runs: a change
that makes the stopped job's work no longer due cannot overtake it either. The other lanes carry on.
The change keeps its state and the stop is the job's own record (when it first failed, how often it
has been tried, when it is next due, the kind of its fault), so it survives a restart. What the
job's earlier steps saved stays saved, which is why anything that must be all or nothing is saved in
one step; the failed step's own save is rolled back, so a try runs it afresh. A member's save job is
not stuck: a busy database is tried at once a few times, and it is then undone and its member told
to ask again [COR-QUE-092], since nobody should wait on later tries for an answer. Every job of a
round's review is a job that stops its lane, one a module cannot step over (the results and
attendance specifications say which, and what each stop leaves [ATT-SAN-031, ATT-SAN-034]). A new
change asked for meanwhile is acknowledged as usual, joins the back of its lane and says that the
lane is stopped; one that overtakes a stop says it runs past it, the stop standing
(`held_behind_text`).

**A league's setting** [ARC-CHG-024]. A change to one of a league's settings is one atomic save of
its value and its audit record (its line with them, or in the save of the step after it that carries
the line — the arming of the daily portrait job, a role's grant to every driver where it replaces
one gone from the server while the season's configuration is fixed, the old hub stood down and the
new one's permissions set once its channel is moved, or the signup channel's permissions set (the
new channel's first, the old one's cleared last)), after any step before the save, and the work
after it that the setting does not need (checking it against the templates, arming or removing a
timed job, granting a role to every driver, asking the hub's panel to be posted again as the bot's
own change, asking the posts of a moved results or standings channel to be carried as the bot's own
change, asking the standing posts that draw a date to be posted or drawn again as core's own change
once the pictures' dates are restyled or the calendar output is switched, asking each division's
standings channel to be put right as the bot's own change once the league's standings setting is
switched, closing the open review of a season's points amendment once its staging or the amendment
mode has changed, posting the signup information in the new signup channel where a window is open,
or carrying the closed notice to it where signups are closed) is work nothing later depends on. The
redraw is core's change and the image module posts nothing in it; its jobs are posts made in a job,
and stop the lane as those do. Which posts it touches, and when, is the core and attendance
specifications' [COR-CAL-012, ATT-CAL-071]. Work the save waits on may come before it (a module's
kept channels checked before it is switched on, the channels an output switched to a picture posts
to, and what it put back on Discord): it saves nothing, and a fault in it, or a refusal by it, ends
the setting with nothing saved and no audit record, what a step before the save changed on Discord
being undone so that nothing is half-set (framework.md, "Settings"). A fault in any of these leaves
nothing half-done and nothing behind it on the lane waits on it. A fault in a step before the save
saves nothing, and one in the save is rolled back whole, so nothing is saved and the member can
simply ask again; a fault in a step after the save leaves the setting saved, so asking again with
the same value saves nothing and repeats no step, and the reply says what was not done, or what to
do by hand, where the step has anything to say. So such a step carries `Step.on_fault`: where it
raises, the queue does not stop the lane but marks the job done with what `on_fault` returns, in a
save of its own with its lines, and the change carries on to its next step or finishes. A change
type may likewise give `ChangeType.on_check_fault` for a check that raises as a **member's** change
starts: the change is ended as REFUSED in one save, with the failure line in place of a refusal's,
and the reply it returns. What the member is told and what the log channel records of either is the
core specification's [COR-QUE-042, COR-QUE-043]; the full detail goes to the host's log. An
undiscardable step carries no `on_fault` because it is a step a stop must hold.
`framework/services/queue/setting_change.py` builds both callbacks for every settings command once.
*Rejected:* a step that catches its own fault, which would leave its partial writes on the save's
connection and could not catch what fails after it returns, the queue's own audit and line writes
and the commit; stopping the lane for a setting, which would hold every other change for a fault
that either the member cures by asking again (a save rolled back) or that nothing later on the lane
depends on (a step after it).

One kind of setting stops its lane: a change that recalculates and posts as `/attendance sync` does
follows the sync's rule whatever starts it, a setting included. Its cards, lineups and sheets are
the sync's own jobs and stop the lane where Discord refuses them, for a league manager to Retry or a
league admin to Discard, since a sanction card lost is worse than a lane held; its check, its reads
before the save, its save and the roles' job, which the sync's also ends on a fault, end on a fault
as above. Such a change still declares the tables it writes, as every setting does. What a league
sees of the exception is the core specification's [COR-QUE-042, COR-QUE-046], not this file's.

**`/bot init`** [ARC-CHG-025], a change type of its own, ends on a fault rather than stopping the
lane, both in its one SAVE step (`Step.on_fault`) and in a check that raises as a member's `/bot
init` starts (`ChangeType.on_check_fault`): no league admin role is set while no server holds the
league, before a first `/bot init` or after a pack, so nobody could clear a stop on it if it held
the lane (`core/services/settings/bot_init_change.py`). A fault in its save writes no line, its
claim rolled back with it; a fault in its check writes the failure line where a server holds the
league. While none does, there is no log channel, and the host's log holds either alone. *Rejected:*
stopping the lane on a fault in `/bot init`, as any other job does, which would leave a stop nobody
yet holds the role to clear.

**A member's roles, moved after their driver's, their team's or their division's change**
[ARC-CHG-026]. A `/driver`, `/team` or `/division amend` change saves the driver's, the team's or the
division's rows and their audit record in one step, and the role changes Discord makes after it are
work that save does not need and nothing later on the lane waits on. Each such step carries
`Step.on_fault`, so a role Discord refuses is reported and the queue goes on; what the member and
the log channel are told is the core specification's. The move of a held signup channel's
permissions after a driver's account changes is likewise work the save does not need and nothing
later on the lane waits on, but its step carries no `Step.on_fault`: it catches Discord's refusal of
the permissions itself and ends with the problem in its result, so the queue goes on, and any other
fault in it stops the lane as any job's does; what the member and the log channel are told is the
core specification's [COR-ACC-020]. *Rejected:* stopping the lane on a refused role, as other jobs
do, which would hold every change behind one lost permission until it was given back or the job
discarded.

Taking a driver's signup buttons down is the same kind of work: the signup is saved before it, and
nothing later on the lane waits on it. Its step catches `discord.HTTPException` by name, as the
permissions' move does, and carries no `Step.on_fault`; it returns the refusal as a line naming the
channel, and a message found gone as a line of its own, so the lane goes on and nothing behind it is
held for a button. Which jobs do this is `signup_module.md`'s. Any other fault in it stops the lane
as any job's does.

Every other job, and a bot's own change whose check raises, keeps the rule.

**The settings a league repairs itself with overtake a stopped head on the league lane**
[ARC-CHG-028]. They are of two kinds. The first is the four that let a league back into the bot: the
log channel, the interaction channel, the manager role and the league admin role, which the core
specification's [COR-QUE-055] and [COR-SRV-007] name as a league's way back in when one of them is
wrong or gone. The second is every setting that points the bot at a channel, the hub, the signup
channel, a division's lineup, calendar, results, standings, verdicts, RSVP and attendance channels
and the weather forecast channel among them: a stop notice for a channel gone tells the league to
set a channel and press Retry, and a stop that cannot be discarded would hold the lane for good if
that setting waited behind it. No stopped job, its own remedy's or another's, may hold either kind
up. Each change type gives `overtakes_a_stop=True` (`Setting.repairs_the_bot`, set on each such
setting and read once by `setting_change`, never a list of kinds kept by the queue). Where a lane's
head is stopped and not yet due for a try, and a queued change behind it is of such a kind,
`QueueOrder.heads` and `_choose` take that change instead: the lane still works one change at a time,
and the choice is still deterministic, but a repair jumps the queue behind a stop rather than wait
with everything else. The stopped head itself stays stopped, and every ordinary change still waits
its turn behind it. Every other setting, the module switches and the base and driver roles among
them, keeps the plain rule, one change at a time in the order asked.

- [ARC-CHG-031] A change that can stop its lane shall claim no channel.
  *Held by:* none.
- [ARC-CHG-032] Work that must stop the lane where Discord refuses it shall not be a step of a
  setting, save as [ARC-CHG-024] has it: the setting asks for it as a change of the bot's own.
  *Held by:* none.
- [ARC-CHG-033] A step shall not catch its own fault in order to go on, save where [ARC-ERR-016],
  [ARC-ERR-019] or [ARC-ERR-020] allows it: it shall carry `Step.on_fault`. A permission, a role, a
  button or a picture that Discord refuses is excepted: a step may catch the refusal by name, and
  shall say so in its result or in a line.
  *Held by:* none.
- [ARC-CHG-034] A step shall be marked undiscardable only where a Retry can always clear it, and
  shall then carry no `on_fault`.
  *Held by:* for the second half,
  `test_change_queue.py::test_a_step_cannot_both_end_on_a_fault_and_be_undiscardable`.

An overtaking change and its lane's stopped head are both RUNNING at once, which the schema's
one-RUNNING-per-lane rule (`queued_changes_one_running`) would otherwise refuse: `queued_changes`
marks every change of such a kind `overtook_a_stop` as it starts, and the index excludes it, so the
rule still holds between every other pair of changes on a lane. *Rejected:* a lane of the repair
settings' own, beside the league's — it would let two lanes write the league's configuration at
once, each save re-judging the other's collisions, for no gain once overtaking a stop does the same
job on the one lane. A channel setting's save re-checks nothing even though an overtaking change
runs ahead of its stopped head's remaining jobs, because no change that can stop a lane gives a
channel a job: a change that claims one of the channels a channel setting's check reads
(`channel_registry_service.find_channel_use`'s: core's own and those its `channel_uses_read`
subscribers name) is a `Setting` or `/bot init`, and neither ever stops a lane, each ending on a
fault instead (the docstrings of `setting_change.py` and `bot_init_change.py` say so); every command
that sets such a channel keeps to this as it moves onto the queue. So no stopped head ever has a
remaining job that claims a channel, an overtaking change runs to its own end before the head is
tried again, and a channel setting's check as the change starts is still the save's last judgement
of the state, as is the reading a module's switch-on makes of its kept channels before its save: a
module's channels are not counted while it is off, and its switch-on claims them again, so a
switch-on must stay a change that never stops its lane, its steps before the save and its save
ending on a fault, and the undos of those steps ending on a fault too. That invariant is the one a
later reader could tune away: a change that can stop its lane and claims a channel would need the
save to re-check, or would need to be barred from being overtaken.

**The swap of the `/driver` and `/signup` commands after a change of test mode** [ARC-CHG-027].
Switching test mode on or off, a test season's completion, abort and cancellation each end with the
server showing the `/driver` and `/signup` the flag calls for, the member groups or the test-mode
groups (`swap_test_mode_commands`, `core/services/test_mode/driver_commands.py`). The swap is an ACT
step after the commit, and carries `Step.on_fault` as role moves do: where Discord refuses it, or
the league's server is missing from the cache, the queue does not stop the lane but marks the job
done, for the reply and log line to say so. The change it follows stands, and nothing behind it on
the lane waits on it: the swap is Discord work the save does not need, as a role move is, so a
stopped lane would hold every change for a lost command definition. The remedy it names is a
restart, never the change run again, which would flip test mode or, after a season's end, be
refused. What the member and the log channel are told of it is the core specification's
[COR-QUE-052], as are the moments of the swap and the restart named after a factory reset or `/bot
init` ([COR-TST-021, COR-TST-024]). Off the queue, start-up and `!sync` run the same swap and catch
a refusal or a missing server as `discord.HTTPException` or `GuildUnavailable` by name, posting it
through `start_up_failure_line`. *Rejected:* stopping the lane on a refused swap, as other jobs do,
which would hold the lane for work nothing waits on; and the swap run off the queue after the
outcome, which would need an exception of its own stated here and machinery of its own (a catch-all
reporting through `post_log`), and leave the swap unrecorded on the change's job.

- [ARC-CHG-035] Work outside the queue shall leave alone what a change is in hand on, stopped
  included.
  *Held by:* in part:
  `test_amendment_revert.py::test_the_sweep_skips_an_amendment_whose_stage_is_in_hand`.

No other change with a chain of steps on its lane overtakes a stopped one, so what runs outside the
queue asks the queue what is in hand (`unfinished` or `in_hand`). Where Discord answers that a
message is already gone, a job that deletes it is done, and one that edits it is done too, with a
line in the log channel saying the message was gone [ARC-CHG-029].

### Clearing a stopped job

A job is cleared in one of three ways, which the core specification's [COR-QUE-059, COR-QUE-060,
COR-QUE-061] holds, with the schedule, who may press each button and the lines written; what follows
is the mechanism. *The bot's own tries:* it runs the job again, at the times `Tries` gives from the
kind of the fault and of the one before it; a post not on the shared part is run again by its owning
module, as text where it would have been a picture [ARC-PST-013]. A try that fails writes no line of
its own. Where the channel of a job is known and the league has not yet granted the permission it
lacked, nothing is sent. *Retry,* a button a league manager or admin presses at any time but while
that job is being tried: the job is made due at once. *Discard,* a button a league admin presses,
drops that one job, which the log records with what was not done and what is left to do by hand, and
the request's later jobs run on, each checking again whether it is still due. A change that had not
yet begun, because its check failed, is dropped whole, unless its first job cannot be discarded.
Where a discarded job leaves a review without what it stands on, the change's closing job asks, as a
bot's request in a save of its own, for the review to open again (core specification [COR-QUE-064];
the results specification says which jobs [RES-REV-019, RES-REV-069, RES-REV-093, RES-REV-123,
RES-REV-130]).

Which jobs cannot be discarded, and what the member and the log channel are told when Discard is
pressed on one, the core specification's [COR-QUE-067, COR-QUE-068] holds; what follows is the
mechanism. Such a step is marked `Step.undiscardable`, a reader rather than a flag: it gives what
would follow from dropping the job, in the job's own terms, so that the refusal can name the round
or the season. Discard on the job is refused as any refused press is, and saves nothing else: no
discarded mark, no Discard line, no audit record, no follow-on, and the job stays stuck. Retry, and
the bot's own tries, clear it as they clear any job. A Retry can always clear such a step
[ARC-CHG-034] because, once its work is no longer owed, its `still_due` drops it or it completes
doing nothing, so that a job no league can discard is never one that can only fail. The notice keeps
both buttons, and it is the button that refuses. *Rejected:* a discard that drops the job and names
the loss, which leaves a league with nothing it can do to put it right. A change stopped at its
check, before any job of it ran, sits on the change's first job, so its Discard is refused where
that job cannot be discarded, and drops the whole change where it can.

Both buttons are on the stop notice, which `StopNotice` keeps in `stop_notices`: one for each
problem, which is the stuck post of a lane, the failed edits of a channel, or any other job. The
notice of a failed edit is posted with Retry alone, as dropping an edit does nothing a league could
want, its button under the same fixed identity, so that the one registered view answers it after a
restart. A notice is edited only where what it says changes, and closed once no job of it is
stopped. A temporary fault is given one only when the second try fails, so that a short network
fault says nothing, and the admins are mentioned once for each problem, late for a temporary one: on
a new notice that takes the old one's place, since Discord notifies nobody of an edit. The notice of
a change with a chain of steps is posted at its first failure, with its mention, and is not edited.
*Rejected:* one notice for each job, which floods the log channel where one cause stops a dozen
edits.

Retry and Discard work directly on the queue's own records, and are not changes put on the queue:
the lane may be stopped, so a change put on it could not run. Each press is saved with its own record
(the line, and for a Discard the audit record), and a press that is refused is recorded as well. A
press made while the worker of that job's lane is trying that job's change, its check included, is
refused, to be made again once the try has ended: each press is taken under the lock the workers
hold as they choose a change, and a press saved during a try could outlive the stop that try clears,
so that a later failure of the job would be read as the press's.

A Discard that is not refused at once is acknowledged, then waits for the stopped lane's own lock as
well, which a setting running past the stop may hold, reads the job again under both and saves. It
lets the asking lock go and delivers its lines under the lane's alone, so that the lane's worker
cannot write the change's reply before them and no other lane's request waits for the log channel.
*Rejected:* delivering under the asking lock, which holds every lane's requests behind a slow log
channel; and under no lock, where the reply can be written before the lines it links to. A press on
a save takes the save worker's own lock where this says the asking lock [ARC-CHG-046], and a Discard
of one tells its lines with the worker's lock let go, so that the save worker waits for nothing on
Discord: a save goes whole, so no worker is left to write its reply before them.

**A stopped job keeps what its pictures said** on its result, beside what else a failure kept: the
lines and notices of each picture drawn, each picture never posted with why and what became of the
text standing in for it, and which of those reasons the log channel has been told. The job words
them, as the framework may not import core [ARC-LAY-004], and hands them over with its failure or,
where the save that marks it fails, with its result, so that the try that posts tells them. Each
failed try forms the stop's words afresh from what is kept, as each failure overwrites the last
[COR-QUE-089]. A job that will post nothing more (discarded, found no longer due, or the message it
edits gone) writes what nothing has told in the save that ends it [ARC-CHG-037]. *Rejected:* keeping
every line of a job whose save fails, which the try that posts would write twice; and dropping what
was kept with the job, which loses the notices.

After a restart each stopped job is tried at once, one stopped on a fault in the bot and tried for
the last time included, as the restart may bring the correction; no notice already standing is
posted again and nobody is mentioned again. A job of a conversation that has ended gets no try. A
change a stop cut off with no job failed carries on from its first step not done. *Rejected:*
leaving a stopped job for a press after a restart, and giving up after an hour, each of which leaves
a league's queue stopped long after the cause is put right.

*Rejected:* one lane for all the league does, where one refused post holds check-ins; and a job
tried once and handed to the league. A conversation runs apart from a stop on the league lane, or on
another conversation's, only because its work is its own, and what a conversation hands the league
goes to the league lane's back. The exceptions [ARC-CHG-024] to [ARC-CHG-027] are not a job
stepping aside: the job is ended, not stopped, and nothing it leaves undone is waited on.
[ARC-CHG-028] is the one true overtake: the settings a league repairs itself with run ahead of their
own lane's stopped head, by design, because a league locked out of the bot has no other lane to wait
apart on, and a channel stop's remedy has to be able to run. It is kept narrow:
`ChangeType.overtakes_a_stop` is read once from `Setting.repairs_the_bot` for those settings alone
(`test_every_channel_setting_overtakes_a_stopped_job` holds the set to the channel settings and the
two roles, and fails on a channel the registry gains without one), the stopped head stays stopped,
and everything else on the lane's chain still waits behind it. *Rejected:* a queue for each module,
which leaves the conversations of one module waiting on each other and the league's work split
across queues with no one order; and the league dropping a stopped conversation's job when it ends
the conversation, which would let a change overtake a stop.

Where the stop's own save raises [ARC-CHG-030], nothing is marked stopped: the lane's catch-all
(`ChangeQueue._work_lane`, one for each lane) puts the error in the host's log, that lane's worker
pauses and looks again, and the job runs again, so that its failure is recorded then. Where the save
committed and only the notice's post raised, the stop stands and the notice is posted again (see
"Posting to Discord").

### The record of a change

- [ARC-CHG-036] A change's audit record and its log lines shall be saved by the change itself, in
  the save of the step they record, and written by no command, `/bot pack` and the factory reset
  excepted.
  *Held by:* for a step's own,
  `test_change_queue.py::test_the_audit_record_and_the_log_line_are_saved_with_the_step`; for the
  rest, none.
  - [ARC-CHG-037] A log line shall be put on its retry queue in the save it records.
    *Held by:*
    `test_change_queue.py::test_a_log_line_is_delivered_after_its_save_and_leaves_the_retry_queue`.
- [ARC-CHG-038] A league's setting shall be declared as a `Setting`, naming the tables it writes,
  `/bot init` and a module's switch that posts or removes on Discord [ARC-MOD-022] excepted.
  *Held by:* for the tables,
  `test_setting_change.py::test_a_setting_writing_a_table_it_does_not_declare_saves_nothing`.

The specifications ask, for every change to the league's configuration, an audit record and a
log-channel line (the core specification's "The record of what changed"), and for any other change,
whatever audit record and log line its own specification asks for. A step hands them back, or a
service it calls writes the audit record on the save's connection (`record_change_on`). A log line
put on the retry queue in that save (`OutputRouter.queue_log_on`) cannot be lost to a stop, and is
delivered once the save has committed (`OutputRouter.deliver_queued`, which hands back the link of
each line delivered, for a reply to point at the notices of a picture its work drew; a refused try
of a post keeps them with its lines for the try that posts), under the lock the retry loop shares,
so the queue and the retry loop never both send it. The queue is handed the router and writes
through it, not through the bot, since a service does not use the bot to look up other services
[ARC-LAY-035].

A command declares a `Setting` (its check, any steps before its save, its save on a connection, its
reply and the tables it writes) and `setting_change` builds the change type, so that the line,
whether an audit record is written, the answer for a value already held and the answer for a fault
are decided in one place. A setting's value, its audit record and its line are one save, after any
steps before it (a module's kept channels checked before it is switched on, the channels an output
switched to a picture posts to, and what it puts back, which save nothing and end the setting on a
fault, or refused, with no audit record, what they changed on Discord undone), save where a step
after it arms the daily portrait job, grants a role to every driver where it replaces one gone from
the server while the season's configuration is fixed, stands the old hub down and sets the new one's
permissions once its channel is moved, or sets the new signup channel's permissions and then clears
the old one's: there the value and the audit record share the save and the line follows in that
step's own save, so that a fault of the bot's own in that step — a failed arming, a failed grant,
the guild or the new hub's channel gone missing — records no success, while a permission edit
Discord refuses, which the step reports rather than raises, or a base role gone from the server,
records a success with that fault named beneath it. *Rejected:* a bespoke change type for each
command, which forms the line, the audit and the fault answer a score of ways. `/bot init` is a
change type of its own because it claims the server, where a setting writes one column of a server
already claimed (`core/services/settings/bot_init_change.py`).

---

## The database

### Connections and saves

- [ARC-DAT-001] All database code shall be in services and stores, or in the framework's database
  code.
  *Held by:* the linter's `database-code-in-services`.
- [ARC-DAT-002] Connections shall be lent, by `get_connection` alone.
  *Held by:* `test_database.py::test_a_connection_returned_cleanly_is_lent_again`, for the lending.
  - [ARC-DAT-003] Nothing outside the database code shall leave anything set on a connection.
    *Held by:* the linter's `lent-connections`.
  - [ARC-DAT-004] No connection shall be handed back up to a caller.
    *Held by:* none.
  - [ARC-DAT-005] A function handed a connection shall commit nothing on it.
    *Held by:* in part: the linter's `saves-outside-a-change`.
  - [ARC-DAT-029] A store shall open no connection: it writes on the one it is handed.
    *Held by:* the linter's `database-code-in-services`.

Connections are lent again, not opened for every operation: opening one starts a thread and makes
SQLite read the whole schema before its first statement, and a change opens a great many.
`get_connection` therefore keeps a few connections idle and lends them to the next caller for the
same database, and each block still has one connection to itself. Checking a connection out never
waits: it takes an idle one or opens one, because some code opens a second connection while its
first is still open (a service reading through another service inside its own block), so two callers
at once always have two. A connection is lent again only when it was given back clean and nothing on
it differs from a new one; any other is closed, which rolls back what it held. A connection that a
save confined to its tables is closed on return, never lent. What outside code could leave on a
connection (a SQL function, an authoriser, a `row_factory`, a PRAGMA, an ATTACH or a temporary
table), the next caller would inherit. The migrations and a restore keep out of this: the migrations
use a connection of their own, so nothing holds the database open when they finish and a factory
reset can delete the fresh copy it migrated, and a restore runs before any connection has been lent.
The entry point closes the idle connections as the bot stops, since each holds a thread that would
keep the process alive. The cap, the closing of cursors on return and the reliance on the connection
library's internals are in `get_connection`'s docstring, each pinned by a test.

*Rejected:* one connection held for the bot's life, since a service reading through another service
inside its own block needs a second connection while its first is open, and one connection cannot be
two. *Rejected:* a capped pool whose checkout waits for a free connection, since that second read
would wait on the block that asked for it, and neither would finish.

A saving step's connection is the queue's, opened and handed down [ARC-CHG-016], so what it is
handed on to commits nothing. When one module has to change another module's table in the same step,
it calls that module's service with the connection it was handed, so the step still happens all at
once.

- [ARC-DAT-006] While a save is open, only that save's own connection shall be awaited: neither
  Discord nor a second connection.
  *Held by:* in part: the linter's `awaits-inside-a-save`, which counts a call of a store as a write,
  and does not see a write made through another helper in a function that opens its own connection.

SQLite lets one writer in at a time, so a post made in the middle of a save holds up every other
save in the bot for as long as Discord takes to answer, and a second connection that tried to write
would be kept waiting by the first until it gave up and failed. The rule holds as much for a save
run on a connection it was handed as for one a function opens itself. A function given a save's
connection, or run as a change type's save step or as a step's record, awaits only that connection,
a cursor from it, or a call it hands the connection on to; one that takes a connection optionally
may open its own where it is handed none. A read it needs is given a form that takes the connection.
Save first, then post, then record what was posted in a save of its own.

### Whose table it is

- [ARC-DAT-007] Every table shall have one owner, core or a module.
  *Held by:* the linter's `tables-have-an-owner`.
  - [ARC-DAT-008] Its owner alone shall write it.
    *Held by:* the linter's `tables-written-by-their-owner`.
  - [ARC-DAT-027] A table, and a module's own column on a core table, shall be written by one store at
    most: the one named for it in the design file of the table's owner or, for such a column, of the
    module.
    *Held by:* the linter's `table-writers`.
  - [ARC-DAT-009] Its owner alone shall read it. Another part asks the owner, on the connection it
    was itself handed, where it has one.
    *Held by:* the linter's `tables-read-by-their-owner`.
  - [ARC-DAT-010] A module's own columns on a core table shall be read and set by that module alone.
    *Held by:* the linter's `own-columns`.
  - [ARC-DAT-011] A module's design file shall list its tables, who writes each, its columns on core
    tables, its stored copies with what recomputes or writes each, its links that are there to stop
    a delete, and any column kept unread.
    *Held by:* for its tables, who writes each and its columns on core tables, the linter's
    `table-writers`; for the rest, none.

A table's writer is the store whose own SQL changes it, and a store looks after a group of tables that
belong together. Each design file names them under "Who writes each table", in one form: the table, its
store, and what is written; a column a module keeps on a core table is written `table.column`, in that
module's file. A table nobody writes, seeded by the baseline, says so. The linter reads that section and
holds the code to it, so the list lives in one place. A service of the owner's that wants a row
changed calls the store's function for it, and any other code asks such a service, so that what a value
such as "closed" means is written once.

*Rejected:* holding a table to its module alone, which lets any file of the module change any of its
rows, so that a change to what a row means has to be found and made in each. *Rejected:* several files
to a table, each writing what its own topic records there, which needs a judgement for each write of
whose it is, and still leaves one value written in several places. *Rejected:* a list of writers kept
in the linter, a second one beside the design files' that could disagree with it.

A module asks core through core's services, which it may import, and core asks a module through a
hook, or the image module through its protocol [ARC-MOD-003]. A query that would join another
owner's table is split at that line, each half asked of its owner on one connection, so that both
halves read inside the same save. The checks hold the owner of every table, failing on a table added
without one, on a statement that changes a table outside its owner, and on one that reads it there.
Results records a round's attendance through `AttendanceAfterReview` [ARC-MOD-019], so the
attendance tables are written by attendance's code, on the connection results' step was handed.
Where a module keeps its own columns on a core table (weather on rounds, sessions and a division's
forecast channel, attendance on rounds, and the weather and signup on/off flags on the settings
row), that module's design file names those columns as an exception. Core does not set those columns
either; the rest of the row is core's. The other modules keep their on/off flag in their own
settings table. A round's status is core's, though results moves it through the stages of a round's
results: results asks core's service to set it, so a round can still be cancelled while results is
switched off.

*Rejected:* letting any module read any table, with the owner's design file naming the columns
others read, which costs nothing today but leaves a change to a table reaching readers in other
modules that only the tests would find. *Rejected:* closing only the modules' tables and leaving
core's open to every module, on the ground that modules depend on core, which leaves a change to a
core table reaching readers in every module. *Rejected:* moving each module's columns off core's
tables now, which touches every reader of those columns before go-live for a cleaner line of
ownership.

- [ARC-DAT-012] A conversation's change type shall declare the tables it writes, and be held to them
  as it runs.
  *Held by:* for the holding,
  `test_change_queue_lanes.py::test_a_conversation_lane_s_save_may_not_write_another_table`; for the
  declaring, none.

The tables a conversation's change type declares (`ChangeType.writes`) are its conversation's own
rows, never the league's. A change type that declares `writes`, on whichever lane it runs, has the
connection of every save made for it, a saving step's or a record's, given an SQLite authoriser
(`_confine` in `framework/services/queue/change_queue.py`) that refuses an insert, update or delete
on any table but those. The queue's own tables are always allowed (`QUEUE_TABLES`: the job's mark,
its audit records, its log lines and the changes it asks for), so the mark, the lines and a
follow-on pass, and an empty `writes` allows those alone. A write the authoriser refuses raises in
the step, rolls its save back whole and stops the lane at that job, so it never lands; in a league's
setting, `/bot init`'s save, a role move or the `/driver` and `/signup` swap, whose steps end on a
fault [ARC-CHG-024 to ARC-CHG-027], it ends the job instead and the lane goes on. A change type
whose `writes` is `None`, the default, is not restricted; most league change types leave it so, and
a league change type may declare the tables it writes and be confined to them likewise, as replacing
a round's results with its resubmission drafts does.

*Rejected:* trusting each step to keep to its tables, which a lane's own tests would never catch
once the flows are many; and a separate connection for each lane, which SQLite would not make a
second writer.

### Where a rule goes: the schema or a service

- [ARC-DAT-013] A rule of identity or reference shall go in the schema.
  *Held by:* none.
  - [ARC-DAT-014] A fixed list shall live in its enum. A CHECK may repeat it only where the list is
    not expected to grow, tied to it by a test.
    *Held by:* `test_schema_rules.py::test_a_change_s_states_match_the_enum` and the tests beside
    it, one for each CHECK.
  - [ARC-DAT-015] A trigger shall only keep one module's tables in step, fill in a value left out,
    or refuse a row that contradicts itself.
    *Held by:* none.
- [ARC-DAT-016] A rule that compares one setting with another shall be judged by the service that
  saves the setting.
  *Held by:* none.

- A rule about identity or reference is a key or a unique index: a round belongs to one division;
  the bot holds at most one live season.
- The tests that tie a CHECK to its enum are in `tests/core/test_schema_rules.py`, which also ties
  the image defaults to their Python constants.
- The season's stage triggers are of the kind that refuses a row contradicting itself.
- Everything else is service code.

A command may judge a rule that compares one setting with another too, to refuse before anything is
asked, but a change ahead on the queue may have moved the other setting since, so the service judges
it again as the change starts, in its check ([ARC-CHG-004]; the `Setting` docstring). A timing that
must stay shorter than another, or two thresholds that must not overlap, are examples.

### Stored copies

- [ARC-DAT-017] A stored copy of a derived figure shall have one function that recomputes it, in one
  transaction on the connection it is handed, with a named test for each caller.
  *Held by:* none.
  - [ARC-DAT-018] A stored copy that cannot be recomputed shall be written with what it copies, in
    one save, with a named test for each writer.
    *Held by:* none.

A running total kept beside the rows it sums is a copy of a derived figure.

*Rejected:* a recompute whose steps each open and commit a connection of their own, which a stop
leaves right up to one round and stale from the next, with nothing a league can run to repeat it
(attendance's `_recalculate_forward` docstring).

A random draw's outputs, held once as the draw's record and again where another reader wants them,
are no function of any other row, so there is no recompute to run. Weather's draws are such copies
(`weather_module.md`).

### Deletes

- [ARC-DAT-019] Each part shall delete its own rows, through the hook of the delete, in the same
  save and before core's.
  *Held by:* `test_deletes.py::test_every_delete_leaves_no_orphan`,
  `test_deletes.py::test_a_merge_leaves_nothing_naming_the_driver_absorbed`.
  - [ARC-DAT-020] A module's link to a core table shall take no action of its own.
    *Held by:* `test_schema_rules.py::test_no_module_table_cascades_from_a_core_table`.
  - [ARC-DAT-021] A link within one owner's tables shall delete by itself only where the linked rows
    plainly belong to what is deleted, and never where it is there to stop a delete.
    *Held by:* none.

Deleting a season, division, round or driver removes what hangs off it, and a list of other modules'
tables kept by hand in core, not updated when a module added a table, has made a delete fail or
leave rows behind. For each kind of delete (a season, division, round or driver deleted, and a
driver merged into another) core declares a hook. With each module's rows deleted or re-pointed
first, on the connection core's delete is handed, no link is left pointing at a row that is gone. As
a link from a module's table to a core table takes no action, nothing a module keeps is removed by
the database on core's behalf. A test fills a database with one row in every table, fails when a new
table is not filled, and runs every kind of delete against it. Within one owner's tables, links are
changed to delete automatically one at a time. A placed driver's link is there to stop their
division being deleted (the core specification's [COR-DIV-018]).

*Rejected:* letting the schema delete a module's rows from core's, by a cascade on the module's
link, which removes them without the module's code taking part. *Rejected:* letting the database
delete linked data almost everywhere, which can quietly remove history. *Rejected:* only writing
down how each link should behave, which would never run a delete.

### The schema

- [ARC-DAT-022] Each migration shall run in one transaction with foreign keys off, and be checked
  before it commits.
  *Held by:* `test_database.py::test_a_migration_failing_part_way_leaves_nothing_and_no_record`,
  `test_database.py::test_a_migration_leaving_a_dangling_key_is_refused`.
  - [ARC-DAT-023] A check about the schema shall read the schema the migrations build, never a
    migration's text.
    *Held by:* none.
  - [ARC-DAT-024] What going live changes for the schema shall be listed in one place, the
    `run_migrations` docstring.
    *Held by:* none.
- [ARC-DAT-025] A column nothing reads shall be removed, save one a specification keeps as history.
  *Held by:* in part: the linter's `columns-nothing-reads`, which takes a column as read where its
  name stands anywhere it could be read.
- [ARC-DAT-026] A stored record shall keep the account it was written under, and shall be matched to
  its driver through core's account helpers (`driver_service`), never by comparing the stored
  account.
  *Held by:* none.

Switching the foreign keys off for a migration, and checking them before it commits, is SQLite's own
procedure for changing a table ("Making Other Kinds Of Table Schema Changes", in its ALTER TABLE
documentation). With the keys switched on, rebuilding a table would silently delete the rows linked
to it by a cascade, empty the links set to be emptied, and fail on the rest. The rules for the
schema baseline itself are CLAUDE.md's.

What going live changes is listed in one place so that nothing is missed on the day, and a check
reads the schema as built so that the day itself changes nothing about it.

Once the bot is live, a CHECK, or a key declared inside a table, can only be changed by rebuilding
the table, so which rules go in the schema is settled before more tables are added.

A stored value nobody reads still has to be written, and goes stale without anyone noticing.

The copies of a season's signup configuration and slots are kept as a league's history without a
reader.

A driver owns every account they have raced under, so an account read from a stored record is not
always the one the driver uses now. The comment above the account helpers in `driver_service` gives
the three rules they apply.

---

## Timed work and restarts

The bot is mostly driven by the clock: weather phases, check-in calls and deadlines, results
channels opening, clean-ups. It also has to carry on correctly after it has been stopped. The whole
bot does this in the shape `steward_module.md` §3 designs for stewarding: the database holds the
moment work is due, a job only wakes the bot, the scheduler drops no job for being late, and a sweep
at start-up runs before the scheduler does. §3's heartbeat and downtime extension stay stewarding's
own.

*Rejected:* using this shape for stewarding only, which leaves the bot with three different ways of
recovering: the entry point's own steps, the results module's "results posted" flag, and
stewarding's own design. *Rejected:* reporting half-done work for a league manager to repair by hand
instead of finishing it.

### What is due, and what was missed

- [ARC-TIM-001] The database shall hold the moment work is due. A job only wakes the bot, and its
  handler reads the row again.
  *Held by:* none.
  - [ARC-TIM-002] A missed event shall be caught up by the handler that would have run it on time,
    which decides what becomes of it against its due moment and the `now` it is handed.
    *Held by:* none.
  - [ARC-TIM-003] Where a skipped event needs a record, the handler shall write it on its own
    module's record of the event, by a change on the queue.
    *Held by:* none.

A timed event is a row with the moment it is due. The scheduled job (APScheduler) calls its kind's
handler, the same one the start-up sweep calls for a missed event, so a job run on time and one
caught up take one path. The handler acts only if the row still says the work is due, so a job that
fires after its work was changed or cancelled does nothing. The job store is a convenience: if it
were lost, the bot could rebuild every job from the database.

What becomes of a job missed while the bot was down may be that it runs late, that it is skipped, or
whatever else its module's specification asks. A skip is recorded on the module's own table, or its
own columns on a core table, so that the late job, or the change it asks for, finds nothing due. A
job armed with no limit on how late it may run (`misfire_grace_time=None`) is never dropped by the
scheduler on its own, and the scheduler's default grace never decides. What each kind does when
missed is a rule a league notices, so it belongs to the specifications (the core specification's
[COR-RST-014, COR-RST-015], and the stewarding specification's [STW-RST-001] to [STW-RST-003]).

- [ARC-TIM-031] Core, a module and the entry point shall set no timer: each says what falls due, and
  the framework wakes for it.
  *Held by:* the linter's `no-module-timers`, which lists the breaches left.

Each kind of post and timed step on the shared part says every moment something of it is due. The
queue sleeps no longer than until the earliest, and one save marks all that has been reached, in
`timed_steps`, with the moment it was due (`framework.md`, "Posts kept as they should be"). A moment
that moves later falls due again, and one marked by the clock, by `/test-mode advance` or before a
restore is carried out alike. So no amendment, cancellation, restart or restore has a timer to move.
Where it says otherwise of arming, firing or a job store, the rest of this section holds for the work
still on timers, which is what the linter's list names.

*Rejected:* a timer for each event, which every amendment, cancellation, restart and restore had to
move, and which was lost or left running wherever one did not.

The framework marks what has fallen due in one pass, across every module, in the order it fell due:
it reads no module's rule to do so, each kind saying its own moments. Work still on timers is caught
up by each module in its turn, and the order a rule gives holds within the module, as
[STW-RST-001]'s does for stewarding. *Rejected:* a pass over that work which interleaves the modules'
missed events, which would need core to read each module's due moments, though no rule orders one
module's recovery against another's (the core specification's [COR-RST-007]), and would put a
module's rule in core. *Rejected:* declaring for each kind of job whether a missed one runs late or is skipped,
for the sweep to apply, which puts a module's rule in core.

The handler judges lateness since the scheduler does not, and a job caught up by the sweep and the
same job fired late take that one judgement. A skip that needs no record is the change, or its step,
found no longer due and dropped, as any change the bot asks is when its work is not due (the host's
log says so, and the log channel too where the check gave the verdict a line).

### The scheduler

- [ARC-TIM-004] Jobs shall be armed, found and removed only through the framework's scheduler.
  *Held by:* the linter's `scheduler-reached-around`.
  - [ARC-TIM-005] The scheduler alone shall import APScheduler, and shall name no round, module or
    kind of job.
    *Held by:* for the import, `.importlinter`, `only-the-scheduler-imports-apscheduler`; for the
    names, the linter's `scheduler-names-no-round-or-module`.
  - [ARC-TIM-006] Every job shall be armed with no lateness limit.
    *Held by:* the linter's `jobs-without-a-lateness-limit`.
  - [ARC-TIM-007] A job shall be named from its kind and its subject, so that arming it again
    replaces it.
    *Held by:* for one-off timers,
    `test_scheduler_one_off.py::test_a_one_off_timer_armed_again_for_the_same_key_replaces_the_earlier`;
    for the rest,
    `test_scheduler_generic_calls.py::test_a_generic_call_arms_one_job_under_the_id_kind_and_key_handed`.
- [ARC-TIM-008] A module shall answer what it wants of a round's timed work as `RoundLead` records,
  and core's `RoundJobs` shall arm them, save a lead marked `without_timer`, which arms nothing and
  is read for the date check and `/test-mode advance` alone.
  *Held by:* none.
  - [ARC-TIM-009] A module shall build its leads and its own reads of the same moments from one
    function.
    *Held by:* none.
  - [ARC-TIM-010] Core shall name no kind of a round's timer, and none of a module's windows.
    *Held by:* for the kinds, the linter's `timer-kinds-in-core`.
  - [ARC-TIM-011] Only a season's approval, a round's amendment and a round's re-arming shall arm
    leads.
    *Held by:* none.
- [ARC-TIM-012] A standing job still armed with the scheduler shall be armed and removed by its own
  module: a sweep as an interval job, a daily one as a cron job that follows the module's switch.
  *Held by:* none.

A round's job is named from the round and the event (the `_round_job_suffix` docstring in core's
round jobs), so arming it again does not add a second. The scheduler holds the timers, the job store
and the one callable every job names, and arms a job at the id, kind and moment it is handed
(`arm_at`, `run_now`, `arm_daily`, `arm_every`), lists the jobs it holds (`jobs`) and removes one
(`remove`). With APScheduler imported there alone, the library's conventions hold for every job. A
round's timed work is armed by core's round jobs (`RoundJobs`), through those calls, and `RoundJobs`
is handed to the services that arm or cancel a round's jobs by the builder, a module's wiring or a
cog. A `RoundLead` is the kind its timer is stored under, its offset from the round's moment, its
label and a few marks, which name no module, and `RoundJobs.arm_leads` arms each under the id,
moment, name and key every round's timer has, the clean-up's moment being the one figure
`clean_up_moment` gives. A module's own reads of the same moments are its recovery, its amendment's
rules and its test-mode steps: built from one function with its leads, its catch-up and core's
arming cannot drift apart. `arm_leads` only arms, judging a lead armed while ahead against the `now`
it is handed; `run_lead_now` runs at once a lead whose moment has passed. Which leads are run at
once, and which core drops where test mode leaves them to `/test-mode advance`, are marks on a lead,
never a check of its kind, and core's rule of when test mode leaves one (`results_left_to_advance`)
is core's own. Results answers its submission as a lead for every round, whatever its switch (the
core specification's [COR-CNF-036]), since it is the round's one way off Not run. The re-arming of a
round is a change of its own (`round_rearm_change`, `season.round.rearm`), built from the steps of
the amendment (`round_amend_change`). The bot asks a re-arming after a refused cancellation, and a
league manager's `/round rearm` asks one for a round; for a division, or for a league admin's
`/season rearm`, `season.rounds.rearm` asks one for each round owing work, arming no lead itself. A
re-arming asked by command judges its scope from the round when it runs, and takes the round's
standing jobs down before it arms. The arming step the amendment and the re-arming share runs at
once the lead marked so of a round still to be run whose moment has passed, save under test mode.
Every path arms through these calls. Each module that arms timers signs its kinds up with `RoundJobs`
at build, each with the phase `/test-mode advance` numbers it by, and `RoundJobs` knows a job is a round's, and
which phase it is, by that register alone. Results signs its kind up with no advance phase, since
the advance reads its phase from the round's state. A restart arms nothing, the job store keeping
the jobs and the start-up sweep catching up those missed, and neither does test mode, whose advance
brings forward work already armed or found due in the database. A round's next-day clean-up of its
check-in is a lead of attendance, armed with the rest; what weather takes down that day is a moment
of its posts, its lead arming nothing. In
the amendment and the re-arming of a round still to be run, whether a module's work is armed, and
with what, is that module's answer through `round_armed`: each module that arms timers hands back its
steps and the leads it owes, and the arming step arms what each hands back, so
that core holds no module's rule about which jobs a moved round still to be run owes. What a module
keeps from its part of the amendment's judgement, its own windows included, core stores as it is
given and hands the merged record back to every module, each reading only its own, reading it for
none itself. The re-arming of a round raced, or ended cancelled because every session was entered as
not held, arms the clean-up leads alone: core asks the modules for their leads and arms those marked
as clean-ups, and a module that is off answers no clean-up, so core reads no module's switch and no
module's window.

A standing sweep is an interval job that re-reads its rows each time it runs. It is the shape where
work is not yet due while other work is in hand and must be looked at again later, as results' sweep
that undoes an abandoned amendment is. Its module arms it at start-up, replacing itself, through the
scheduler's `arm_every`, with a function of its own.

A standing job at a time of day is the shape of a refresh that is not tied to any round, as the
image module's daily portrait refresh is: armed at start-up where its module is on and at the moment
the module is switched on, and removed when the module is switched off, by functions of its module's
through the scheduler's `arm_daily` and `remove`. When the bot is packed, the job survives because
the module's subscriber of `bot_packed` hands back its id, and the pack keeps the ids every part
hands back, so that core names no module's job. With no lateness limit [ARC-TIM-006], the scheduler
never skips or runs it on its own account, and its handler judges a run missed for itself, against
the moment the job was due and the `now` it is handed, and skips it, as the core specification's
"When the bot stops" has it.

### A delay

- [ARC-TIM-013] A delay still timed by the scheduler shall be a one-off timer that asks a change, its
  callback registered before the scheduler starts.
  *Held by:* `test_entry_point.py::test_every_kind_is_registered_before_the_scheduler_starts`.
  - [ARC-TIM-014] A timer shall be disarmed by a job after the save that ended its work, never
    inside that save.
    *Held by:* none.
  - [ARC-TIM-015] The change it asks shall judge its module's switch in its own check, the deletion
    of a held signup channel alone excepted.
    *Held by:* for signup, `test_wizard_changes.py::test_expiry_is_not_due_while_signup_is_off`,
    `test_wizard_changes.py::test_a_held_channel_is_deleted_while_signup_is_off`; for the rest,
    none.
- [ARC-TIM-016] A lapse shall be held in memory only where it changes nothing but the record of its
  own abandonment.
  *Held by:* none.

The queue holds no delay of its own. Where something must happen a set time after a job (a season
review's, a correction's or an amendment's five minutes running out, a signup left unanswered for a
day, a held signup channel's 24 hours, the review channel's lock warning taken down after eight
seconds), a job of its own, after the one whose record saved the row the timer is keyed to, arms a
one-off timer through the scheduler (`SchedulerService.arm_once`, named from its kind and its row,
so that arming it again replaces it). One missed while the bot was down fires when it starts
[ARC-TIM-006]. The builder, or the module's wiring it calls, registers each kind's callback
(`register_timer`). When the timer fires, its callback reads the row again and asks its change of
the queue, as the bot's, or asks nothing where the work is no longer due; a callback that raises
goes to the failure path of scheduled jobs, the job runner [ARC-ERR-004].

Which lane a timer's change runs on is the core specification's ([COR-QUE-020], where a
conversation's own timers run on its lane); the callback asks its change as any request is asked,
and the change type gives the lane from the payload (`ChangeType.lane`).

Disarming reaches the scheduler, which is not the database, so a save that disarmed inside itself
and then rolled back would leave the work owed with no timer to wake it. The change's own job after
the save disarms (`disarm_timers`), and a timer that still fires after a failed disarm asks a change
whose check finds the work no longer due [ARC-TIM-001]. Where a timer must outlive the change that
disarms the others (a held channel's deletion, armed by the job that closes the conversation), the
disarm names the timers it takes and leaves that one. *Rejected:* disarming in the save, which lets
a rolled-back save lose a timer.

The switch is read where the work is judged, so that a timer left standing from before the
switch-off, or one a start-up step asks, does nothing and the host's log says so. The exception is
work the module announced while on and which nothing could arm again later: a held signup channel's
24 hours, whose deletion runs while the module is off, as the signup specification says
[SGN-MOD-028] (the docstring of the deletion's change names it, and a test pins it). The start-up
sweep honours the same exception: a module marks such a step with `runs_while_off`
(`framework/utils/hooks.py`), and the sweep runs it whatever the module's switch says, posting
nothing. Signup's catch-up of the holds past `held_until` is such a step; one that ends, expires or
releases a conversation is never so marked, and the module's other steps are passed over.

A lapse held in memory is dropped unrecorded by a restart, save for a private confirmation on
`OneShotView`. Where a lapse writes nothing a restart would need (signup's pending reason awaiting a
typed answer), a timer in memory is enough: the lapse is not a change on the queue, and what the
restart drops is the abandoned request, which the member asks again. A `OneShotView` notes itself
open on the queue, so that the next start records its lapse (`framework.md`, "Posting to Discord").
A lapse that changes a record a league relies on is a one-off timer that asks a change
[ARC-TIM-013].

### Start-up

- [ARC-TIM-017] Start-up shall run once in a process, in the seven steps listed beneath.
  *Held by:* for running once, `test_start_up.py::test_start_up_runs_once_on_a_second_ready`; for
  the order of some steps, `test_entry_point.py::test_migrations_run_before_the_bot_connects`,
  `test_start_up.py::test_the_sweep_releases_held_requests_before_the_queue_starts` and
  `test_start_up.py::test_no_job_runs_until_start_up_has_ended`.
  - [ARC-TIM-018] Settings shall be read once, in the entry point, never on import. A module's own
    host setting is read when it is used.
    *Held by:* none.
  - [ARC-TIM-019] No command that changes something, or that must read what the catch-up leaves,
    shall act before the catch-up has ended: the queue holds it, or it wears `after_the_catch_up`
    [COR-RST-021].
    *Held by:* for the wait,
    `test_start_up.py::test_the_sweep_s_off_queue_commands_wait_for_the_catch_up`; for the rest,
    none.

discord.py can report the bot as "ready" more than once in a single run, after a network drop, so
start-up work does not belong in the handler for that event. Steps 1 to 4 run in the entry point,
before the bot connects; steps 5 to 7 are one function, `start_up`, which the handler awaits and
which runs once per process. Start-up:

1. reads the settings (the token, the database's path and the job store's, an unset job store
   resolved beside the database) from the environment and the `.env` file. A module's own host
   setting (`INKSCAPE`, for the rasteriser) stays the module's; the entry point's `.env` load is
   what supplies it;
2. swaps in a saved state waiting to be restored, before anything opens the database or the job
   store (the core specification's [COR-SAV-010, COR-SAV-013]). Where the swap abandons a restore,
   whose two files were not both there and readable, the entry point hands the start-up a line
   saying so, which `start_up` posts to the log channel once, before its first step, the wording
   being core's and the framework importing nothing of it;
3. applies the migrations, before connecting to Discord;
4. runs the builder: the services, the cogs, the hooks and the kinds of timed job;
5. runs the start-up sweep once, when Discord first connects, its last act being to ask the
   comparison of every post (`ChangeQueue.compare_all`) as a save of the bot's own. The queue has been held since before
   the connection (`ChangeQueue.hold`), so every other change, whether a member or a Discord event
   asks for it, waits, a member's interaction deferred meanwhile, until the sweep has asked its own
   (`ChangeQueue.sweeping`, whose exit, or `release`, lifts the hold, harmlessly if already lifted),
   so none overtakes a recovery asked for a missed event;
6. starts the queue, which carries on with any change a stop cut off, tries at once each job that
   was stopped on a failure, and posts again any stop notice that never landed;
7. only then lets scheduled jobs run.

The retry loop for undelivered log lines is not one of these steps: it starts from
`LeagueBot.setup_hook`, once per run at login [ARC-LAY-038]. Its `before_loop` waits for the bot to
be ready, so it may run beside the sweep, which is safe because it delivers only log lines already
owed, with its own lines about them, and asks for no change.

Tests can then run the whole start-up in order, instead of checking its order by searching the
source code.

### The sweep

- [ARC-TIM-020] The sweep shall run core's steps, then each enabled module's in turn, and then ask
  the comparison of every post, one failure stopping none of the rest.
  *Held by:*
  `test_start_up.py::test_the_posts_are_compared_once_after_the_last_module_s_steps`,
  `test_start_up.py::test_the_sweep_runs_core_s_steps_then_each_enabled_module_s_in_turn`,
  `test_entry_point.py::test_the_builder_orders_the_start_up_steps`,
  `test_start_up.py::test_a_failing_sweep_step_is_reported_to_the_log_channel_and_the_rest_carry_on`.
  - [ARC-TIM-021] It shall hold no module's rule, and a step shall make a change only by asking it
    of the queue.
    *Held by:* none.
  - [ARC-TIM-022] A step that recovers several rounds shall go through every one, and raise once at
    the end, naming each that failed.
    *Held by:*
    `test_bot_check_in_call_recovery.py::test_a_call_that_cannot_be_asked_is_reported_once_and_the_next_round_s_still_is`,
    `test_recover_submission_channels.py::test_a_round_that_cannot_be_recovered_is_reported_and_the_others_still_are`,
    for the steps there are.
  - [ARC-TIM-023] A step shall run while its module is off only where it finishes work the module
    announced while on.
    *Held by:* none.
  - [ARC-TIM-024] A change cut off by a stop shall be finished by the queue, not by the sweep.
    *Held by:*
    `test_change_queue.py::test_a_change_cut_off_by_a_stop_carries_on_from_the_first_step_not_done`.

The sweep, the framework's, runs the steps core signed up for the bot starting, one at a time, then
turns to each module in the order the builder named them and reads its switch
(`ModuleService.is_enabled`). A disabled module is passed over, with a line in the host's log, save
for a step it marks `runs_while_off`, which runs all the same; an enabled module's turn runs its own
start-up steps, one at a time, in the order its wiring gives. A timed event that was missed is
caught up in its module's turn; a module's start-up work that is no missed event (a review posted
again, an interrupted submission reopened, the hub's panel posted again, as the core specification's
[COR-RST-008, COR-RST-012] lists) is a step of the same turn. Each step is kept separate, as are
each switch read, each module's list of steps and the queue's start: one that fails is logged with
its traceback and reported to the log channel in one line, naming the rounds it failed for where the
error carries them (`RoundsFailed`, `framework/models/recovery.py`), so that the framework names no
module's error type; the rest carry on. What attendance takes down as it is switched off is work of
the kind [ARC-TIM-023] allows, carried out by the steps of a change rather than of the sweep; what
weather takes down follows from the comparing. The step for putting a round's review back, which
results' wiring offers, calls the results service that decides it, and that decision is asked of the
queue as a change like any other.

The framework holds the order of the turns and nothing of what happens in one: it does not read a
module's due moments, interleave one module's events with another's or decide what becomes of a
missed one. Each module writes the handler for every kind of timed job it has, signed up by the
builder, or the module's wiring it calls, with the kind as it registers the kind with the scheduler,
and its start-up steps, offered by its wiring. The handler holds its module's logic, what becomes of
a missed event included; neither the entry point nor a module's wiring holds the module's rules in
it. What an earlier step changed is seen by a later one's change when the queue runs it, not by the
later step.

Approving a season, for example, is one change: its lineups, calendars and sheets are its later
steps, and a restart carries on with them.

*Rejected:* a separate record of work still owed after a save, beside the queue, as two mechanisms
that would have to agree.

### Background and slow work

- [ARC-TIM-025] Work started in the background and not waited for shall be started through the one
  helper, which keeps hold of it and reports its failure. The change queue holds its own workers.
  *Held by:* in part: the linter's `dropped-tasks`, for a task nobody keeps;
  `test_background.py::test_a_task_that_raises_is_logged_and_reported`.
- [ARC-TIM-026] Slow work shall run off the bot's loop.
  *Held by:* for image, `test_image_sweeps_off_the_loop.py`; for the rest, none.
- [ARC-TIM-030] A command, button or form whose work may outlast the three seconds Discord allows
  shall defer before that work begins.
  *Held by:* in part: for commands,
  `test_season_setup_defers.py::test_round_add_defers_before_touching_the_database`; for a button,
  `test_review_outcomes_recorded.py::test_a_press_is_deferred_privately_before_its_checks_run`; for
  a form, ahead of the queue's acknowledgement and not of what the form reads before it asks,
  `test_round_import_cog.py::test_the_modal_defers_before_doing_the_work` and
  `test_driver_assign_bulk.py::test_a_submission_defers_before_it_replies`.

Python only keeps a weak hold on a task nobody stores (asyncio's documentation says so), so such a
task can vanish part-way, and its failure goes unseen.

Slow work is drawing a graphic, checking the templates or reading a large file. Off the bot's main
loop, it lets commands and buttons keep being answered while it runs.

Discord takes no first answer later than three seconds after a command, a press or a form, so one that
answers too late looks as though it failed when its work was done. Deferring is itself that first
answer, and a form can only be opened as one: a command that opens a form cannot defer, and the form
defers instead when it is sent in. A change asked of the queue is acknowledged only once its check
has run and it is saved. Where the check is quick, that acknowledgement can be the first answer; where it
may be slow, as one that reads a template is, the command defers first and the acknowledgement
follows.

### The clock

- [ARC-TIM-027] A service or a store shall take the time as `now`, and shall not read the clock.
  *Held by:* the linter's `wall-clock`.
  - [ARC-TIM-028] Whatever hands a service its `now` shall read the change queue's clock, which is
    the bot's.
    *Held by:* none.
  - [ARC-TIM-029] Every time inside the bot shall be in UTC, and be stored from that `now` in ISO
    8601 with its offset, never by SQLite's clock.
    *Held by:* for SQLite's clock, the linter's `sqlite-clock`,
    `test_schema_rules.py::test_no_column_defaults_to_sqlites_clock`; for UTC, in part, the linter,
    ruff's `DTZ`.

What hands a service its `now` is a cog, a change type, the start-up sweep, or the queue as it hands
each job the time it starts (`framework.md`, "The clock"). As each reads the change queue's clock
(`ChangeQueue.now`), a test moving it moves every reading. A stored time has one form, a round's
moment included, so that no reader handles a naive time and no equality test of a naive time with an
aware one, which Python answers as unequal without an error, can arise. *Rejected:* keeping a
round's moment without an offset and making it aware where it is read, which leaves every reader to
remember the conversion. How tests treat `now` is CLAUDE.md's.

---

## Posting to Discord

### A handler for each kind of post

- [ARC-PST-001] A standing post, a notice and a post in a channel the bot owns shall each go through
  the handler for its kind, and a log line through the log writer, as [ARC-ERR-009] has it.
  *Held by:* in part: the linter's `posts-through-handlers`, for a handler, not for which.
  - [ARC-PST-002] A handler shall send, edit or delete and nothing else, and raise what Discord
    raises. A text too long for one message is several sends and edits, and a post that fails
    part-way the deletes of what it sent. The log writer alone contains its failures.
    *Held by:* `test_notice_handler.py::test_a_notice_handler_raises_what_discord_raises`,
    `test_owned_channel_handler.py::test_the_owned_channel_handler_raises_what_discord_raises`,
    `test_standing_post_handler.py::test_delete_standing_deletes_and_raises_what_discord_raises`.
- [ARC-PST-020] A post's text shall be divided for Discord's limit by its handler alone.
  *Held by:* the linter's `texts-divided-by-handlers`.
- [ARC-PST-021] A handler shall give back every message of a post.
  *Held by:*
  `test_long_posts.py::test_a_long_text_is_posted_as_several_and_every_message_is_given_back`.
- [ARC-PST-022] A post that fails part-way shall be taken down before it is tried again.
  *Held by:*
  `test_long_posts.py::test_a_later_message_refused_takes_down_those_already_sent_and_raises_what_discord_raised`,
  `test_long_posts.py::test_an_edit_that_fails_after_its_extra_messages_takes_them_down`.
- [ARC-PST-023] Core, a module and the entry point shall post, edit and delete in a channel only
  through the shared part: a kind of post, or a message said once.
  *Held by:* the linter's `posts-through-the-shared-part`, which lists the breaches left.
- [ARC-PST-024] Core, a module and the entry point shall handle no failure from Discord: the
  framework posts, and sorts what goes wrong.
  *Held by:* the linter's `discord-failures-left-to-the-framework`, which lists the breaches left.

The two rules above hold a module to saying what should be up: a handler called by a module puts
back in that module the deciding of what to post and of what a failure means, which is what leaves a
channel wrong. What they say of posting does not reach the four kinds [ARC-PST-004] excepts, which
no kind of post could carry. Where a rule elsewhere in this file has a module post through a handler
or catch a refusal by name, as [ARC-CHG-026] and [ARC-CHG-027] do, it holds for the code the
linter's lists name, and no new code takes that shape.

The posts the bot makes fall into four kinds, and each kind has its own ways of failing and of being
changed later:

| Kind | Examples | What sets it apart |
|---|---|---|
| **Log line** | configuration changes, outcomes, failures | sent to the log channel and retried by its own handler, not by the change queue; what a log line may hold is the core specification's [COR-LOG-007]. The queue's stop notice is a log line with buttons, which the router posts without putting it on that retry |
| **Standing post** | calendar, lineup, standings, results table, attendance sheet, forecast | each new one replaces the last, and the old message is deleted after the new one is up |
| **Notice** | a cancellation notice, a verdict, a round's check-in call (edited in place as drivers answer, and its picture swapped in place when the dates are restyled) | its id is kept wherever it might later be edited or deleted |
| **Bot-owned channel** | a results submission channel, a driver's own signup channel | deleted whole with its channel; only a post the bot must find again, such as a prompt it replaces, has its id kept; some of a driver's signup channel's buttons are found by reading it back, the exception [ARC-CHG-021] states |

On the shared part a module says what should be up and builds its text and pictures, and the
framework's `Poster` posts them and records the ids; the module names no kind of handler. Any other
code that makes a post builds its own text, pictures and buttons, and saves the message ids it is
handed back. It hands its text over whole, as one string or as the pieces of one, each a
passage that stays together: the handler divides it, through `messages_of` (`utils/messages.py`), as
the core specification's [COR-CHN-031] has it. The caller of the notice, standing-post and bot-owned
channel handlers states who the post may mention (a required argument, so that no post leaves it to
Discord's default), and the handler hands back every message posted, or its id, and, when asked,
edits or deletes a post, deletes several messages of one channel in one request, or deletes a
bot-owned channel whole.

The three handlers post a long text the same way, through
`framework/services/posting/long_posts.py`. It never calls Discord: each handler hands it its own
send, edit and delete of one message, so the handlers stay the only ways to post. The messages go
in order, the buttons, the picture and the embed on the last, and each notifies only those it
names whom the post may notify. Where one fails, those already sent are deleted at once, what
Discord raised is raised, and a message that cannot be deleted is noted on it for the queue to
keep, as the core specification's [COR-CHN-032] asks. An edit posts any extra messages first,
then edits, and gives back the messages that now stand and those no longer needed, which its
caller deletes in the job after [ARC-CHG-020]. *Rejected:* each module dividing its own text,
which a module has only to forget once for its post to stop the queue where no retry succeeds.
*Rejected:* `long_posts` calling Discord itself, a fifth way to post. *Rejected:* leaving the
messages sent until the next try, which leaves half a post standing for as long as the queue is
stopped. A `NotFound` is raised with the rest, so that the queue's own handling of a message already
gone, and a caller's reason of its own wrapped in `StepFailedOnDiscord`, work as they would for a
call made directly. The log writer switches a line's mentions off itself and splits a long one.
Whatever keeps the log channel from taking a line, it is kept: a line posted on its own (`post_log`)
is put on the retry queue where it cannot be posted, its channel gone, refused or no text channel
included, and a line a change saves is on that queue before it is sent [ARC-CHG-037]. A waiting line
is delivered to the log channel as it is when it is tried, so that a channel set again after the old
was deleted takes the lines that waited for it. The two kinds [ARC-PST-012] excepts go to the host's
log where they cannot be posted: were the retry worker's own lines queued, a row stuck while the
channel is unreachable would queue a warning about itself on every try. The stop notice is posted
again its own way. `send_log_text`, the retry's own send, raises what Discord raises to the retry
worker, which counts it. Retrying is the change queue's, except for log lines. Each handler is a
service in the framework, in a file of its own:

| Handler | File | Its functions |
|---|---|---|
| Log writer | `framework/services/posting/output_router.py` | the router, and `send_log_text`, which divides a line and sends it mentioning nobody, for the retry of a late one |
| Notice handler | `framework/services/posting/notice_handler.py` | `send_notice`, `edit_notice`, which changes one message's embed, buttons and attachments, `delete_notice` and `delete_notices`, which deletes several messages of one channel in one request |
| Standing-post handler | `framework/services/posting/standing_post_handler.py` | `post_standing`, `edit_standing`, `delete_standing` and `delete_standings`, which deletes several messages of one channel in one request |
| Bot-owned channel handler | `framework/services/posting/owned_channel_handler.py` | `post_in_owned_channel`, `edit_in_owned_channel`, `set_owned_buttons`, which changes one message's buttons alone, `delete_in_owned_channel`, `delete_several_in_owned_channel`, which deletes several messages of one channel in one request, and `delete_owned_channel` |

Every function of the three handlers runs in the jobs of a change, so a post off the queue cannot go
through one.

One shared part posts for every module and knows none of their rules: a module says what should be
up, and comparing decides what is sent. *Rejected:* one gateway each module calls to post, edit and
delete, which would leave the deciding in the code of each event. *Rejected:*
one handler per channel, which repeats the same rules a dozen times.

### Every post is made in a job

- [ARC-PST-003] Every post, edit and deletion, and every channel made or deleted, shall be a job of
  a change, its function wearing `posts_in_a_job`, save those named off the queue with their reason.
  *Held by:* the linter's `posts-in-a-job`.
  - [ARC-PST-004] Four kinds are excepted: a log line and the stop notice; a reply to a command or a
    press; the factory reset's clean-up; and the turn-away with its mark.
    *Held by:* in part: the linter's check of [ARC-PST-003], which names the factory reset's
    functions, knows a reply by the shape of its call, and passes over the router whole.

As a job of a change, each post is recorded, is tried again on the queue's schedule, and stops its
lane where it fails [ARC-CHG-023]. A post on the shared part is a job of its own, saved by comparing
with the change it follows, and holds back only the later posts of its queue. The rule has two halves:

- **The decorator,** `posts_in_a_job` (`framework/utils/in_a_job.py`), raises before the post is
  made where it is called outside a job. The worker holds the running job's number in a context
  variable around a job's `run` and `record` and nothing else, so a change's check and a job's
  `still_due`, which run outside the job, see none, and code that is not a step cannot claim to be
  one. The raise is a fault in the bot's own code: it stops the lane at the step that made it, as
  any such fault does, and is never taken for a refusal by Discord to be tried again as one.
  *Rejected:* a flag on the bot or on the queue, which one lane's job would set for every other
  lane's code to see; and the job's number passed down to each posting function, which a caller
  outside a job could invent.
- **The check.** A test fails on any function that posts without the decorator, unless it is named
  off the queue with its reason (`POSTS_OFF_THE_QUEUE`). The router
  (`framework/services/posting/output_router.py`) alone is exempt from it whole
  (`JOB_CHECK_ALLOWED`): it writes log lines, the stop notice and the turn-away, and nothing else,
  and what it posts off the queue are the exceptions below. The other handlers are held to it. The
  check of posting outside the handlers passes over the four handler files (`POSTING_ALLOWED`) and
  over a function named off the queue, which runs outside a job and so cannot go through a handler.
  Two functions whose sends look like posts and are not are named in `NOT_A_POST` with their
  reasons. One is the owner's own `!sync` command (`guild_sync` in the entry point): it deletes the
  owner's message and posts a note that deletes itself, which is a prefix command's reply. The other
  is the queue's edit of a member's own acknowledgement, or of a command's reply lent to a change
  (`Replies.update`), which answers the member and posts in no channel.

The four kinds excepted, each with its reason:

- **A log line,** delivered by the router and sent again by its own retry, and **the stop notice,**
  which says that a lane is stopped and so cannot wait on one, with its buttons taken off once the
  job clears (`OutputRouter.strip_view`), which cannot wait on the lane either.
- **A reply** to a member's command or press, and the queue's update of its acknowledgement with the
  outcome included: it answers the member and posts in no channel. A press's own edit of the message
  pressed is a reply too, though the message is one a job posted where a channel reads it: the
  results picker's choice (`_ConfigSelectView`) replaces the text of a message in the submission or
  amendment channel and takes its buttons down. It is the interaction's own response to the press,
  Discord's one answer to it, and the buttons come down with it. A second press made before they are
  down is refused by the view itself [RES-SUB-034]: the first press claims the choice before its
  edit, so the message names that press's choice, and the press puts the message back, buttons and
  all, where the queue then refuses the choice or fails on it. The `_ConfigSelectView` docstring
  says when the claim is released.
- **The factory reset's clean-up, its progress and its closing report.** The reset empties the
  database the queue lives in and leaves no log channel or roles for Retry and Discard, and its
  progress and closing report are the reply to the owner's own command.
- **The turn-away.** A message typed into a conversation's channel while an earlier turn there waits
  is answered at once with a note mentioning its author alone, and deleted
  (`OutputRouter.turn_away`). Each is tried once; a refusal of either is logged on the host and
  lost, never tried again, and the note stays. Queued, the note would come after the very turn it
  explains, and could stop a lane for a courtesy. Beside it, the ⏳ mark a typed message is given at
  once while its turn waits is a reaction made off the queue for the same reason, a refusal logged
  and the turn going ahead (`framework/services/queue/typed_turns.py`); taking it off is a job, the
  turn's last, so a mark that cannot be taken off stops the lane and is tried again.

### What every post keeps

- [ARC-PST-005] A message the bot may later edit, delete or replace shall have its id kept, every
  part of a divided one included: by the framework, in `posts`, for a post on the shared part, and by
  the module that owns it for any other.
  *Held by:* none.
  - [ARC-PST-006] Where switching a module off takes its output down, every post of that output
    counts as one that may be deleted.
    *Held by:* none.
  - [ARC-PST-007] The id shall be kept beside the channel it was posted in, the hub's alone
    excepted.
    *Held by:*
    `test_schema_rules.py::test_every_posted_message_id_keeps_the_channel_it_was_posted_in`.
  - [ARC-PST-008] It shall sit on a row that no recalculation deletes or rewrites.
    *Held by:* none.
- [ARC-PST-009] Every post shall state who it may mention.
  *Held by:*
  `test_notice_handler.py::test_send_notice_cannot_be_called_without_saying_who_it_may_notify`,
  `test_standing_post_handler.py::test_a_standing_post_cannot_be_made_without_saying_who_it_may_notify`.
  - [ARC-PST-010] A log line shall notify nobody, the stop notice's mention of the league admin role
    excepted.
    *Held by:*
    `test_output_router_log_message.py::test_every_mention_in_a_log_line_is_written_as_code`,
    `test_output_router.py::test_a_notice_s_role_mention_is_the_only_one_left_unwrapped`.
  - [ARC-PST-011] A member's name shall stand in code in every text the members at large cannot read
    [COR-CHN-026].
    *Held by:* for a name before its mention, the linter's `member-names-in-code`.

Every post keeps three things, whichever handler sends it:

- **Its message ids.** For a post on the shared part the framework records them in `posts` and
  takes down what they replace. Otherwise the owning module saves every id the handler hands back in
  the posting step, and asks the handler to delete the messages it replaces in the step after. Either
  way each table keeps one writer. A message nobody recorded can never be found again, to be edited or deleted. Its channel
  is kept with it, since the channel a post belongs to can move before the post is next edited,
  replaced or deleted, and a message looked for in another channel is not found there. The schema is
  held to it: a column keeping a posted message's id has the column keeping its channel beside it,
  and the one column that does not, the hub's message id, is named with its reason, that it is
  cleared when the hub channel moves, so it is never looked for anywhere but the present channel
  (`test_every_posted_message_id_keeps_the_channel_it_was_posted_in`). A row whose identity is the
  posting or the thing posted keeps the ids through a recalculation, where a reordering or a rebuild
  of another row would carry them off or drop them.
- **Who it may mention.** A log line's mentions are wrapped so that they name without notifying. The
  stop notice's mention of the league admins' role goes through `OutputRouter.post_notice`. Who it
  mentions is the core specification's rule, and when the queue asks it is said under "Clearing a
  stopped job". Only the writer of a text knows where a name begins and who reads it, so the log
  writer cannot put a member's name in code for it (`framework.md`, "Posting to Discord").
- **What happens if it fails:** a post made in a job stops its lane, is tried again on the queue's
  schedule, and is named in the log channel; a post off the queue fails as its exception above says
  (a log line that keeps failing, in the host's log). The edits that take a signup's buttons down
  are not posts, and a refused one does not stop the lane [ARC-CHG-026]. A log line the log channel
  cannot take is also told to the member it records (the core specification's [COR-LOG-025] holds
  who is told and when): the router finds the interaction through `framework/utils/answering.py`,
  which records the one a task is answering, or takes the one the change queue holds, and the host's
  log alone records the failure where none can still be answered.

- [ARC-PST-012] While the bot serves a server, every log line shall be kept until it is delivered, the
  factory reset's closing line and the retry worker's own excepted [COR-LOG-021].
  *Held by:*
  `test_output_router_log_message.py::test_a_line_whose_log_channel_cannot_be_fetched_is_kept_and_the_member_warned`,
  `test_retry_worker.py::test_its_own_line_the_log_channel_cannot_take_is_not_queued`.

The factory reset's closing line is not queued (the core specification's [COR-FAC-013] holds the
rule for what it says and when). It is posted after the reset has wiped the database, so it is
neither queued nor told to anyone, for two reasons. A queued row would sit in the fresh database of
a bot serving no server (`OutputRouter.post_log`'s docstring). And the member's notice says the line
is kept and delivered later (the core specification's [COR-LOG-025]), which this one never is, so
the core specification's [COR-FAC-013] has a line that cannot be posted written to the host's log.
The cog learns the log channel from the router before the wipe, and hands it to the router's
`post_log`, which posts the line there and queues nothing.

### A post that fails

- [ARC-PST-013] A failed post shall be made again on the queue's schedule: one on the shared part by
  the framework, from the facts its record holds, its picture drawn afresh, and any other by its
  owning module, as text. On the shared part, a picture that cannot be drawn or that Discord refuses
  for its own sake shall become text in the same try.
  *Held by:* for the shared part,
  `test_poster.py::test_a_picture_that_fails_goes_up_as_text_in_the_same_try`,
  `test_poster.py::test_a_post_whose_picture_and_text_both_fail_is_tried_as_a_picture_again`.
  - [ARC-PST-014] No queue shall hold a picture.
    *Held by:* none.
- [ARC-PST-015] A job that posts to a channel the league sets shall read which it is as the job
  runs.
  *Held by:* for results,
  `test_review_posting.py::test_a_post_repointed_to_a_new_channel_lands_there_on_retry`; for the
  rest, none.
- [ARC-PST-016] A job that posts and cannot be discarded shall post only text bounded by
  construction.
  *Held by:* none.

A post that fails is a job that fails [ARC-CHG-023]. The queue runs the post again, and the text is
written at the moment it is finally sent, and whoever keeps the post's ids saves the new one. A file kept for a later try would have to outlive its
job, and could be stale by the time it went out. The old retry queue is kept for log lines only.

The stop notice is the one log line that must keep its buttons, so it is not put on that queue,
which would send it again without them. It is posted through the router after the stop is saved, the
message it lands as is kept in `stop_notices`, and the worker posts it again while none has landed,
at the times a job is tried (`Tries.repost_due`). The member is told where it fails, as for any log
line the log channel cannot take.

*Rejected:* the retry queue re-sending its stored text and writing the new message's id back itself.
*Rejected:* no longer retrying these posts. *Rejected:* keeping the retry queue for posts beside the
change queue, as two mechanisms for one job.

A post that cannot be dropped and cannot be made stops its lane for good, so the text of one is
bounded before it is posted: text built from what a member typed or a league configured goes
through a handler, which posts it as as many messages as it needs [ARC-PST-020], or is limited
where the quoted part is accepted at a length (a wrong answer quoted back in a refusal). A text
nothing bounds, such as a league's own long configuration set into an embed, is a fault waiting for
the league that writes it.

The remedy for a post whose channel has gone is to set another, so a job that read its channel as it
was asked would fail at every try after it.

### Panels, and channels

- [ARC-PST-017] Every view and form shall derive from the league's own base classes.
  *Held by:* the linter's `league-views`.
  - [ARC-PST-018] A private panel offering one decision shall be a `OneShotView`, closed by any
    change that alters what it was drawn from.
    *Held by:* none.
- [ARC-PST-019] The image module shall name no channel.
  *Held by:* none.

A view or form on discord.py's own class would skip the check that the press comes from the league's
server [ARC-SRV-001]. A private panel's one decision, and how it is claimed, closed and recorded, is
`OneShotView`'s (`framework/services/posting/one_shot_view.py`, and `framework.md`, "Posting to
Discord"). A change closes the panels drawn from what it alters with `close_open`.

Which channels exist, and what may go in each, is for the specifications [COR-CHN-001, COR-CHN-002,
COR-CHN-004] [COR-WHO-026]. No channel serves two purposes [ARC-MOD-029]. A picture goes on the
message of the part that posts it.

---

## Errors and failures

### One failure path for each starting point

- [ARC-ERR-001] Whatever fails in the end shall be logged in full on the host and, an autocomplete
  excepted, reported in one line to the log channel, save while the bot serves no server, when there
  is no log channel and the host's log holds it alone [COR-FLT-013], the factory reset's closing
  line, posted in the log channel found before the wipe, excepted [COR-FAC-013]. Reporting it shall
  never raise.
  *Held by:* the tests of the rules beneath, [ARC-ERR-002] to [ARC-ERR-006]; while no server is
  served, `test_bot_cog.py::test_a_bot_pack_that_fails_says_where_its_fault_is_recorded` and, for
  the log writer,
  `test_output_router_log_message.py::test_post_log_returns_none_when_the_server_has_no_config`; for
  the factory reset's closing line,
  `test_bot_cog.py::test_a_factory_reset_that_goes_ahead_posts_one_line_once_its_clean_up_ends`.
  - [ARC-ERR-002] A change shall be reported by the queue.
    *Held by:*
    `test_change_queue.py::test_a_fault_is_reported_to_the_member_the_log_channel_and_the_host`.
  - [ARC-ERR-003] A command, button or form shall go through `report_failure`.
    *Held by:*
    `test_interaction_errors.py::test_a_failed_command_tells_the_member_and_the_log_channel`,
    `test_interaction_errors.py::test_a_failed_button_tells_the_member_and_the_log_channel`,
    `test_interaction_errors.py::test_a_failed_form_tells_the_member_and_the_log_channel`.
  - [ARC-ERR-004] A timed job, a repeating loop and a start-up step shall go through the job runner.
    *Held by:*
    `test_job_runner.py::test_a_job_that_raises_is_logged_with_its_traceback_and_reported_once`,
    `test_scheduler_one_off.py::test_a_failing_job_keeps_its_traceback`.
  - [ARC-ERR-005] A Discord event shall go through the one event error handler, never a method of
    the bot.
    *Held by:*
    `test_interaction_errors.py::test_a_failed_event_goes_to_the_host_log_and_the_log_channel`.
  - [ARC-ERR-006] An autocomplete shall go through `bounded_autocomplete`.
    *Held by:* for the helper,
    `test_autocomplete_helper.py::test_a_raising_callback_returns_no_choices`.
- [ARC-ERR-007] A line or a reply about a failure shall name the kind of fault, never the exception
  [COR-FLT-003, COR-FLT-004]. The line of a picture that Discord refused is excepted, and gives
  Discord's reason [RES-OUT-052].
  *Held by:* for the queue's and the shared lines,
  `test_change_queue.py::test_a_stop_notice_names_its_fault_in_plain_words_never_the_exception`,
  `test_interaction_errors.py::test_a_job_failure_line_names_the_job_and_the_kind_of_fault`.

A job the bot is trying again is reported as it first fails (on its notice, which for a temporary
fault waits for the second failure [ARC-CHG-044]) and at each Retry that fails, and not at the bot's
own later tries. A change that succeeds is
recorded in the log channel as its specification asks; a failure always is, save while the bot
serves no server [ARC-ERR-001]. A command that asks for a change meets two in turn: `report_failure`
if the request itself fails, and the queue once the change is under way.

- **Changes**, from whatever starting point, are reported by the queue: the outcome to whoever asked
  while their reply can still be updated, and otherwise to the log channel, and to the log channel
  as the change's specification asks. A reply that went with a channel the change deleted is not a
  failure: the queue does not edit it, and where an interaction channel is set (otherwise a warning
  on the host) tells it the line the change gave in its place.
- **Commands, buttons and forms** go through `report_failure`
  (`framework/utils/interaction_errors.py`), called by the `LeagueCommandTree`, `LeagueView` and
  `LeagueModal` base classes. What the member and the log channel are told is the core
  specification's "When a command fails". A results amendment runs as changes on the queue, and a
  fault in one stops its lane and is reported as any change's is, by the queue, but for the `names`
  job of its lapse and its cancel, which goes ahead without the names [ARC-ERR-026].
- **Scheduled jobs and repeating loops** go through `framework/utils/job_runner.py`.
- **Discord events** (a message, a member leaving) go through a function in
  `framework/utils/league_server.py` beside the base classes, which the builder attaches to the bot.
  `LeagueBot` declares the bot's attributes, and its one behaviour is `setup_hook`, which, once per
  run and at login, starts what the builder hands it (the retry loop for undelivered log lines).
- **Autocompletes** go through `bounded_autocomplete` (`framework/utils/autocomplete.py`), which
  answers with no choices and keeps the error for the host's log. It writes nothing to the log
  channel: an autocomplete changes nothing, and Discord gives it no message to answer with.
- **Background tasks** go through the helper that starts them [ARC-TIM-025].
- **The start-up sweep** goes through the job runner, one step at a time, like a scheduled job.

The kinds of fault are `describe_fault`'s to word (`framework/utils/interaction_errors.py`): that
the bot could not read or write its database, that Discord refused or failed a request, that Discord
could not be reached or did not answer, or that the bot hit an internal fault. A dropped connection
or a timeout is the third; no other fault of the operating system is, as it can be the host's own.

### Refusals, and the lines they leave

- [ARC-ERR-008] A refusal shall go through `refuse`, save one that is recorded nowhere or on the
  host alone [COR-LOG-005, COR-LOG-016], and a cancel or a lapse through `record_abandoned`, each
  standard line being formed there alone.
  *Held by:* for the lines,
  `test_log_lines.py::test_refuse_replies_to_the_member_and_logs_one_line`,
  `test_log_lines.py::test_record_abandoned_writes_each_standard_form_and_never_raises`.
- [ARC-ERR-009] Every line for the log channel shall go through the log writer.
  *Held by:* the linter's `log-channel`.
  - [ARC-ERR-010] A log line or a reply too long for one message shall be divided by
    `chunk_message`, a list of records only between its records; a post is divided by its handler
    [ARC-PST-020].
    *Held by:* for the dividing,
    `test_chunk_message.py::test_records_are_divided_only_between_records`.
  - [ARC-ERR-011] Code inside a job shall return its lines (`StepResult`) and never call `post_log`.
    *Held by:* none.
  - [ARC-ERR-012] A picture's notices shall be worded, and opened with the member and the change,
    through the framework's shared helpers.
    *Held by:* in part:
    `test_log_lines.py::test_a_job_opens_each_line_of_its_own_once_with_member_and_change`.

A refusal is not a failure, and has helpers of its own. A command, button or form that refuses
answers the member itself through `refuse` (`framework/utils/log_lines.py`), which replies, seen by
the member alone, and writes the refusal's one line to the log channel; a confirmation cancelled or
left to lapse is recorded through `record_abandoned`, beside it. One replaced by a newer one, or
closed by a change to what it was drawn from, ends in one line naming both members (`replaced_line`,
`closed_line`), posted by the panel or returned among the lines of the job that closed it
(`framework.md`, "Posting to Discord"). Formed in one place, every refusal, cancel and lapse names
its member alike, as the core specification's [COR-LOG-010] asks. `log_lines` lives apart from
`interaction_errors` because `record_abandoned`, which a scheduled lapse calls with no interaction
to name its member from, reaches the league's server through `league_guild`, and
`framework/utils/league_server.py`, which defines that, imports `interaction_errors`. `refuse` sits
beside it so that each standard line is formed in one place. Like `report_failure`, neither raises,
and `refuse` attempts its reply and its line each on its own.

The log writer's calls are `OutputRouter.post_log`, `queue_log_on` and `deliver_queued` for a line a
change's step saves, `post_notice` for the stop notice, and `send_log_text` for the retry of a late
one. It divides a record too long for one message on its line breaks where it can, and at the limit
where one line alone is too long; a reply too long for one message is sent in parts through
`chunk_message` (`utils/messages.py`), which does the dividing for each of them. That is how a
record meets the core specification's [COR-LOG-015] on length. `chunk_message` has a second mode for
a list of records (`records=True`): the text is blocks joined by blank lines, and is divided only
between blocks, so that no record is split across two messages; a block too long for one message is
divided between its entries, a line with the lines indented beneath it, and only a line too long
alone is cut at the limit. *Rejected:* dividing an over-long block by line, which can part a line
from the lines indented beneath it, such as an output from its reasons. A reply that lists records
or sections, such as `/signup unassigned list` or `/images config view`, divides through it. A
post's text is divided by its handler, between its pieces (`messages_of`), on the same building
blocks [ARC-PST-020]. A line that a job's work has to report is returned as a line of the job so
that the log channel records it once, among the job's own lines and with its subject, and a notice
or a fault carries the name of what was being drawn or done.

### A command's own errors

- [ARC-ERR-013] No cog or command shall handle its own errors, and cogs shall share no base class of
  the bot's.
  *Held by:* for the first half, the linter's `own-error-handlers`.

Every failure a command does not catch itself reaches `report_failure` through the command tree. The
tree steps aside for any command or cog that has its own error handler (`LeagueCommandTree.on_error`
in `framework/utils/league_server.py`), so one added handler would quietly switch `report_failure`
off for everything it covers.

*Rejected:* a `LeagueCog` base class. It would hold two lines of code, and an error handler added to
it would switch off the one failure path for every command.

### Where a catch-all may stand

- [ARC-ERR-014] A catch-all handler shall stand only in one of these places, or as an exception
  stated beneath, whose docstring says why:
  *Held by:* the linter's `catch-alls-in-their-places`, which passes any catch-all standing directly
  in a loop.
  - [ARC-ERR-015] on one of the failure paths above;
    *Held by:* the linter's check of [ARC-ERR-014].
  - [ARC-ERR-016] around one item of a list, where one failing must not stop the rest, never where
    the operation is all or nothing;
    *Held by:* the linter's check of [ARC-ERR-014].
  - [ARC-ERR-017] around reporting a failure or a refusal, or writing a log line, where that itself
    might fail;
    *Held by:* the linter's check of [ARC-ERR-014].
  - [ARC-ERR-018] around a clean-up that raises the error again, or work in another thread whose
    error is raised again on the loop;
    *Held by:* the linter's check of [ARC-ERR-014].
  - [ARC-ERR-019] around work a specification gives a fallback for;
    *Held by:* the linter's check of [ARC-ERR-014].
  - [ARC-ERR-020] around the drawing alone of a graphic that rides on a post, or reading its switch.
    *Held by:* the linter's check of [ARC-ERR-014].

A catch-all is `except Exception`. Of the six places:

1. **On a failure path** [ARC-ERR-015] includes a command, button or form that catches everything
   around its own work only to hand the error to `report_failure` itself, adding context to `what`
   (the round a `/round amend` confirmation was amending) or stating `outcome` (what became of a
   change it undid, in place of "may have been partly done"), and then returns. One failure still
   makes one line, and the base classes are spared a second report. The change queue's worker is a
   failure path too, and the fallback where a stop cannot be recorded: the lane's catch-all
   (`ChangeQueue._work_lane`, one for each lane) puts the error in the host's log, that lane's
   worker pauses and looks again, and the job runs again, so that its failure is recorded then;
   beside it, the dispatcher's own catch-all (`ChangeQueue._work`) puts a fault in starting the
   lanes in the host's log and pauses before it looks again. The queue's catches of a step that
   raises (`ChangeQueue._run_step`), of a check that raises as the change starts
   (`ChangeQueue._start`), and of a hook that raises in either (`ChangeQueue._step_failed`,
   `_end_on_check_fault` and `_refuse`, each leading to the lane's stop) are failure paths as well:
   the catches of a step and of a check each stop the lane, or, for a step of a league's setting,
   `/bot init`'s save, a role move or the `/driver` and `/signup` swap that gives `Step.on_fault`,
   end the job instead, or, for a member's change of a type that gives `ChangeType.on_check_fault`,
   end the change, and the lane goes on [ARC-CHG-024 to ARC-CHG-027], and a hook's catch always
   leads to the stop. Either way the fault is logged on the host and recorded in the log channel as
   a failure, once — save a fault in `/bot init`'s save, which writes no line, and a fault in its
   check while no server holds the league, when there is no log channel to record it in; the host's
   log holds either alone;
2. **An item of a list** [ARC-ERR-016]: divisions, drivers, posts. Inside a queued change, each item
   is a job: one that fails stops its lane until it is cleared, and a league admin who discards it
   lets the items after it go ahead. Outside one, the failure goes to the failure path of whatever
   started the work. A task of its own for each item, awaited together, is this place's too, each
   task catching its own item's failure and the batch going on
   (`driver_portrait_service.refresh_portraits`, one fetch for each member, a fault going to the
   host's log). A points amendment's save is an operation that is all or nothing [RES-CHG-052];
3. **Around a report** [ARC-ERR-017]: keeping a line for retry
   (`OutputRouter._enqueue_if_configured`), the retry worker's tries to deliver a kept line and to
   post its own (`retry_service.attempt_delivery`, `_post_own_line`: a line that cannot be delivered
   stays kept and counted for the next try, and the worker's own line falls back to the host's log),
   recording a refusal already answered (`log_lines.record_refusal`) and naming a member in a line
   (`log_lines.name_of_member`) are this place's too, a line that can be neither posted nor kept
   being logged on the host and dropped, a refusal's record that fails not being answered a second
   time, and a member who cannot be looked up being named by mention alone, because a line to the
   log channel must not fail the work it records; so is finding where a failure is recorded for the
   reply that tells of it (`where_recorded`), a read that fails being logged on the host and the
   reply naming the host's log, because it must not cost the member that reply (their docstrings
   say so);
4. **Raised again** [ARC-ERR-018]: work run in another thread has its error handed back across the
   thread and raised again, afresh, on the loop that waited for it (`off_the_loop`, in
   `image/utils/svg_document.py`, whose worker catches what the function raises and nothing parsed
   may leave the thread with it);
5. **A specified fallback** [ARC-ERR-019], as a picture that cannot be drawn is posted or shown as
   text [IMG-PST-007]: the handler returns the fault as a line of its job, or of the posting it
   hands back, so that the fallback is recorded where the job's lines go, as the season review's
   `draw_and_post` (`core/services/seasons/season_review_changes.py`) does;
6. **A graphic that rides on a post** [ARC-ERR-020], which goes out without it [IMG-PST-011]. It
   differs from the fifth place in holding no post: the catch holds the drawing, or the reading of
   its switch, only, so that a graphic never prevents the post it rides on. The full error goes to
   the host's log, and the fault is returned as a line of the job that posts, so that the league is
   told its graphic could not be drawn. The weather forecast's gate (`ImageDrawing._weather_gate`)
   is of this place, the only gate that says why no picture was drawn: a switch it cannot read (a
   switch nobody signed up for aside) is handed back as the reason of a line of the forecast's job,
   because that line already names why a picture that was due was not drawn.

- [ARC-ERR-021] A reader or a check that cannot answer shall let through what it serves, where it is
  one of those listed beneath. Templates that cannot be read refuse the season instead.
  *Held by:* in part: the linter's check of [ARC-ERR-014], which names each function but does not
  see what it answers.
  - [ARC-ERR-022] A switch nobody signed up for shall pass it by name,
    `ImageDrawing.aspect_attaches_files` alone excepted.
    *Held by:* none.
  - [ARC-ERR-023] A check of who may do something shall never stand aside: where it cannot be made,
    nothing is granted.
    *Held by:* for signup's review and the points configuration's picker,
    `test_button_tiers.py::test_a_signup_review_refuses_when_the_config_cannot_be_read`,
    `test_button_tiers.py::test_the_points_configuration_select_refuses_when_it_cannot_read_the_config`;
    for the rest, none.
  - [ARC-ERR-024] A portrait or an artwork that cannot be had shall be done without.
    *Held by:* in part: the linter's check of [ARC-ERR-014], which names each function.
  - [ARC-ERR-025] A fingerprint that cannot be read shall refuse the approval it guards.
    *Held by:*
    `test_season_fingerprint.py::test_a_fingerprint_that_could_not_be_taken_differs_from_everything`.
  - [ARC-ERR-026] A telling or a clean-up that fails shall neither undo nor hold what it follows.
    *Held by:* in part: the linter's check of [ARC-ERR-014], which names each function.

Beyond the six places, a stated exception has a catch-all of its own, and each is of a kind, with
that kind's reason.

**A reader or a check that stands aside.** A check that cannot run must not block what it guards,
and a reader that cannot answer must not refuse what it serves, so each answers as if nothing were
found and lets the work through. A switch nobody signed up for is a fault in the bot's assembly,
which none of these takes for an answer, so each lets that type through [ARC-ERR-022].

- The helper through which a placement's capacity guards count the seats and ask the image module
  (`TemplateCapacityService._ask_drawing`) lets the placement through, and the one through which the
  season's own capacity checks do (`approval_checks.ask_drawing`: the review's and the approval's
  `lineup_problems`, and the review's calendar and attendance warnings) lets the season through; the
  round guard that `/round add` and the round imports share (`calendar_round_refusal`, in
  `core/services/rounds/round_add_changes.py`), which the change types' checks call when the change
  is asked for and again as it starts, lets the round through. A check that cannot run must not
  block a placement, a season or a round.
- The season's reading of the image module's configuration faults
  (`approval_checks.image_configuration_faults`): a fault reading the templates is stated as a fault
  of its own, which refuses the season, because a check that never ran is not a pass; a fault
  reading the per-tier colours or the portrait settings stands aside and lets the season through,
  because a reader that cannot answer must not be the thing that refuses a season. The reviews' own
  image section (`season_review_report.image_section`, which takes whether the module is on and asks
  for the module's review section or, with it off, for the nationality switch's line alone) states
  the section as unreadable in the review, because a review must never fail for this.
- The season's team-name check (`approval_checks.team_name_problems`) finds nothing wrong, so each
  review and confirmation that checks the names carries on with them unchecked: the check only keeps
  a team's names from breaking the rules a team's names are held to (core specification
  [COR-TEA-015]), so a check that cannot run must not be the thing that refuses a season.
- Results' reader of an attendance switch (`points_amendment_faults.approval_faults`) and core's
  reader of whether a channel can be used as its posting needs (`approval_checks.judged_presence`,
  which `channel_on_server`, the check of a command setting a channel
  (`channel_registry_service.unusable_refusal`), `approval_checks.channel_fault` and signup's
  `confirmation_refusals` ask) stand aside, reading the switch as off and the channel as present,
  because a reader that cannot answer must not refuse an amendment, a season or the channel a
  manager chose. The strict reader beneath it (`approval_checks.channel_presence`) answers only what
  Discord proves, a channel found, gone, or found and lacking a permission its use needs, and raises
  on anything else, so that a caller which can refuse for a check that could not be made is not
  forced to treat it as passed. The check made before an output is switched to a picture
  (`picture_channels.picture_channels_check`) is such a caller: it refuses a channel gone or lacking
  a permission and ends the setting on a fault where it cannot tell, so that nothing is saved on a
  guess.
- The image module's gate (`ImageDrawing.aspect_wanted`, which every aspect's picture asks but the
  weather forecast's, whose own gate is of the sixth place) answers that the league does not draw
  the aspect, with no line to the log channel, so the text goes out, because a gate that cannot be
  read must not lose a league its text. Its pre-flight question, whether the aspect attaches files
  (`ImageDrawing.aspect_attaches_files`, asked by the checks of results' reposting and attendance's
  recalculation and by each module's judging of its channels at a confirmation, and
  `calendar_attaches_files` and `lineup_attaches_files`, which core asks for its own two channels),
  answers no too, and is the one reader that takes a switch nobody signed up for as an answer: it is
  asked by a command's pre-flight ahead of the jobs that draw, and the picture's own gate, asked
  when the job draws, raises that fault there and stops the job, where a manager sees it with the
  rest of the queue.
- The verdict picture's five readers of an optional field (the round's context, the driver's
  flag and the names a mention stands for: `_round_context`, `_driver_flag` and
  `_mention_names`, in `image_verdict_post.py`; the team's name and its shorthand:
  `team_name_for_entry` and `team_key_for_entry`, in results' `verdict_announcement_service.py`)
  leave the field out, so that the verdict is drawn without it: an optional field is not worth a
  failed picture. None of them reads a module's switch: `_driver_flag` reads the nationality switch,
  a league's setting, which answers its default where it cannot be read.

**A portrait or an artwork that cannot be had is done without.** A portrait never fails the picture
or the command it serves: the pre-render refresh (`driver_portrait_service.refresh_before_render`)
draws the picture with the portraits it has, a template whose shape cannot be read
(`portrait_aspect`) is read as 1:1 and the render reports the template, and a portrait that cannot
be removed by a command or a season's end that has committed (`discard_portraits`) leaves that
command completed. The artwork signature (`ImageDrawing.artwork_signature`) signs a configured
directory it cannot resolve as `[column, value, "unresolvable"]`, with a warning to the host's log
alone, and signs the rest all the same, because a fault that escaped it would empty the whole
fingerprint and the review would read as changed in every area.

**A fingerprint that cannot be read.** A season's fingerprint that cannot be taken
(`season_fingerprint_service.take_fingerprint`, a module's fault in handing over its areas included)
is signed as an empty one, which differs from every fingerprint, another empty one included, and so
refuses an approval whose review was read, because a fingerprint that could not be read must not
wave one through. A switch nobody signed up for is let through by name, as it is by the readers that
stand aside, for it is a fault in the bot's assembly and not a fingerprint that could not be read.

**A telling or a clean-up that must not undo or hold what it follows.**

- The callback a change type may give for a Discard of a change before it started
  (`ChangeType.on_discarded`) is not a failure path: the catch-all around it
  (`Discards._discard_follow_ons`) puts the error in the host's log alone, with no line to the
  log channel, and asks no follow-on, because a Discard is the queue's last way past a stop and a
  callback that raises must not hold it. The reader that says what dropping an undiscardable job
  would leave (`Discards._undiscardable_refusal` and `StopNotice.follows_without`) names the job in
  place of the reason, and the Discard is refused all the same, its refusal recorded in the log
  channel as any refused press is, because an undiscardable job is never dropped for want of its
  reason.
- The queue's own telling, of a change's outcome, of its stop or of a press on a stop notice
  (`ChangeQueue._acknowledge_saved`, `_name_job`, `_tell`, `_finish`, `_tell_finished` and
  `_taken_down_now`, `Replies.acknowledge`, `tell_origin` and `update`, `StopNotice.post`, and
  `OutputRouter.strip_view` beside them): what the queue was doing stands, the change, its stop or
  the press alike, and a stop notice not posted is posted again, because telling what happened must
  never undo it.
- The `names` job an amendment's lapse and its cancel share (`amend_end_changes._names_step`)
  completes with no names, so the revert goes ahead with a full tie ordered by user id, because a
  tie so ordered is the lesser fault than a round not put back.
- The factory reset's Discord clean-up (`bot_cog._clean_up`) says in the reset's last report and
  closing line that its clean-up stopped, because a reset must not end in silence.
- The scheduler's removal of one job (`SchedulerService._remove_job`): every cancel is a clean-up,
  so a job that will not go is logged on the host and left, a teardown list going on past it.
- The results picker's put-back after a press the bot has already answered
  (`_ConfigSelectView._put_back`, which also closes the picker in place where its session was
  entered meanwhile) leaves the message as the press's own edit left it, because a report would
  answer the press twice or stand in place of the fault the press is reporting.

- [ARC-ERR-027] A catch-all shall keep the full error for the host's log.
  *Held by:* the linter's `catch-alls-keep-the-details`.
- [ARC-ERR-028] Beyond a catch-all that hands everything to `report_failure`, a command shall catch
  only the errors it expects, by name, to turn them into a refusal or hand them to `report_failure`.
  *Held by:* none.

A command that hands an error it expects to `report_failure` does so with context or an outcome, as
`/test-mode backup save` does with a backup fault, saying that the previous backup is unchanged.

*Rejected:* narrowing the capacity guards' catch to the errors they expect by name, in the capacity
service's guards or the season's own capacity checks alike: a fault of any other kind would then
block a placement, a round or a season, when a check that cannot run must not.

*Rejected:* treating a calendar gate that cannot be read as a picture that could not be drawn: it
would add a line to the log channel and refuse `/division calendar-sync` for a fault in reading a
switch.

*Rejected:* treating a lineup gate that cannot be read as a picture that could not be drawn: it
would add a line to the log channel for a fault in reading a switch.

*Rejected:* narrowing the artwork signature's catch to the errors it expects by name: a fault of any
other kind would empty the whole fingerprint, and the review would read as changed in every area.

### Refusals raised by name

- [ARC-ERR-029] A refusal shall be raised and caught by name, never as a bare `ValueError`, save in
  the three exceptions beneath.
  *Held by:* in part: `test_refusals_by_name.py`, `test_transition_refusals_by_name.py`.
  - [ARC-ERR-030] The catch shall stand around the call that refuses, and shall itself parse no
    stored value and call no hook, `/bot pack` alone excepted.
    *Held by:* none.

A refusal whose words the refusing code writes is raised as `Refused`
(`framework/models/refusal.py`), its text what the member reads, or as a refusal type of its own,
caught by name; a refusal the command words itself from fields the error carries has a type of its
own, not a `ValueError` (`PackRefused`). A stored value is a payload's ids or a row, and a hook is
not to be called through what the catch's lines call either: a save that calls a hook judges inside
the catch and calls the hook after it. A parse inside the call that refuses is harmless, as a catch
that names a refusal's type cannot take a parse's `ValueError`. A bare `ValueError` is a fault,
which Python raises for a bug (`int()` of a stored id, a bad enum value read from the database).
`Refused` subclasses `ValueError` so that a caller with no cause to tell the two apart still catches
it as a `ValueError`.

There are three exceptions. Where a command, or a change's check or save, parses what the member
typed (a round's format), a catch may take that parse's own `ValueError` as the refusal, its try
holding the parse alone. The driver state machine's refusal of a transition the table does not allow
is `InvalidDriverTransition`, a fault that a save expecting the race catches by name. And `/bot
pack` is the one catch around a hook: its refusals are judged in the transaction that clears the
server, so that no change can start between the judging and the clear, and the modules' hook is
called in that transaction after them; `PackRefused` is raised by `pack_service` alone, so no hook's
fault can be taken for it (`pack_service.pack` says so).

---

## One bot, one league, one server

- [ARC-SRV-001] The server shall be checked once, where a command, button, form or event arrives,
  and nowhere after. `!sync` alone skips the check.
  *Held by:* for a command, a button and a form reaching the check,
  `test_standstill.py::test_a_command_press_or_form_while_the_bot_stands_still_is_refused_and_recorded`
  and the linter's check of [ARC-PST-017]; for what the check refuses,
  `test_leftover_press.py::test_a_leftover_press_the_league_would_not_admit_gets_that_refusal`; for
  an event, the linter's `listeners-ask-the-server`; for the rest, none.
- [ARC-SRV-002] No table but the settings row shall carry a server id, and no service shall take one
  to scope its work.
  *Held by:* for the tables,
  `test_schema_rules.py::test_no_server_id_is_left_outside_server_configs`.

The bot serves one league on one Discord server. `framework/utils/league_server.py` explains how, in
its docstring. Below the check, nothing in the bot is told which server it is on, because the
database only ever holds the one league. Where a service is handed a server id, it is to claim the
server at `/bot init`, or to write a link. A scope that can never differ is a check that can never
fail, and misleads whoever reads it, so the guard stands at the one place a second server can
arrive.

The `!sync` command, which only the bot's owner may use, only refreshes Discord's list of commands
and touches no league data.

---

## Where the other rules already live

These rules bind every module but are written down elsewhere. They are linked here, not copied, so
they cannot drift apart. The paths are today's, and move with the code:

- **The base classes** for commands, buttons and forms: `LeagueCommandTree`, `LeagueView` and
  `LeagueModal`, in `framework/utils/league_server.py`.
- **The base of a private panel offering one decision**: `OneShotView`, in
  `framework/services/posting/one_shot_view.py`, which closes the panel in place whatever ends it.
- **The answer to a press no view answers**: `LeagueViewStore` and `answer_leftover_press`, in
  `framework/utils/leftover_press.py`, installed by the builder before any view is added.
- **The failure path for commands, buttons and forms**: `report_failure`, in
  `framework/utils/interaction_errors.py`.
- **The coverage floor for each module, and the single schema baseline until go-live**: CLAUDE.md,
  under "Testing". The detail is in the CI workflow and the `run_migrations` docstring.
- **The type check**: CLAUDE.md and `mypy.ini`.
- **Staging files by name, and moving files with `git mv`**: CLAUDE.md, under "Working conventions".

---

## How the rules are checked

The rules about how the code is written are checked by the linter, `python tools/lint`, by hand and
in CI on every pull request. What it checks, no test does, and it has no tests of its own: the tests
check how the bot works. It runs three things, and a breach of any fails it: ruff, for the general
rules `ruff.toml` selects; import-linter, for which code may import which; and our own checks, for
what neither sees. Each of ours prints the number of the rule it holds, of this file or of a
specification, where it has one.

*Rejected:* our own checks alone, which would write the import rules as hand-made walks rather than
declared contracts, and copy general rules a ready-made linter keeps up to date. *Rejected:* running
the checks in the test suite, which puts them beside tests of the bot and needs tests of their own.
*Rejected:* ruff's formatter, a commit touching nearly every file.

- **`ruff.toml`** selects the general rules, over `src/`: no time without its timezone, no
  background task nobody keeps, no import through `src`. No comment in the code can excuse a line.

- **`.importlinter`** says which code may import which. Our own checks hold that the contracts
  themselves are whole: that each layer's contract forbids exactly what lies above it, the entry
  point included.

- **`tools/lint/`** holds our own checks, one file to a subject. Who writes each table it reads from
  the design files [ARC-DAT-027]. The check of stores in memory, which are no stores of the
  database's, covers a container set up empty at the top of a file, in a class's body or on `self`,
  a name rebound through `global` and a function whose answers are kept, and passes over a lock or
  an event, which holds nothing. It does not see an attribute that starts as anything else, such as
  `None`, and is given its value later. The check of unread columns names those a specification
  keeps, `KEPT_UNREAD`. What a check passes over, it names for good with a reason. The check of
  awaits mid-save reads a function that opens its connection and one handed it. The log channel's
  check lists the ten places that may name the channel. The posting check passes over the four
  handler files (`POSTING_ALLOWED`) and a function named in `POSTS_OFF_THE_QUEUE`, which fails too
  on an entry with no reason or no function. The dividing check refuses a call of a function that
  divides a text for Discord's limit (`chunk_message`, `messages_of`, `paginate_fenced`) unless its
  parts are answered to a member privately, and a handler given each part of a loop as its text, and
  passes over the two files that divide a text by design (`DIVIDING_ALLOWED`): the log writer's and
  `long_posts`. The router is exempt from the job check (`JOB_CHECK_ALLOWED`), and `NOT_A_POST`
  names the two calls that are not posts. The lookup check covers every service and hook `LeagueBot`
  declares but the change queue and what the bot itself holds; a helper the cogs use may, as a cog
  does, and so may the bot's handler of an event's error (`on_event_error`), which the builder
  attaches to the bot as its `on_error`, and the helpers a service calls that are in
  `LOOKUPS_ALLOWED`. The scan of reads covers core's tables too, and sees tables, not columns, so a
  module's read of its own columns on a core table is named for good, `READS_OF_OWN_COLUMNS`; a
  table whose name is spliced into an f-string after `FROM` or `JOIN` cannot be told, so each counts
  unless its function was read by hand and found to name only its own module's tables,
  `SPLICED_READS_READ_BY_HAND`, which holds the count exactly, the tuples of table names those
  functions iterate checked to name their own module's tables alone. The column check reads the
  entry point and every other module's wiring too, and counts the column's name in any string
  outside a docstring, in SQL or as a row's key, and each attribute named for it, read or set. The
  change queue's own default clock is the one reading of the wall clock allowed
  (`WALL_CLOCK_ALLOWED`). Of the catch-alls, one that raises again, calls `report_failure` as a
  statement directly in its body, or sits directly in the body of a `for` loop, is in a place by its
  shape; `CATCH_ALLS_ALLOWED` names for good the failure paths of place 1, the stated exceptions,
  place 2's task of its own for each item, place 3's guards around reporting and writing a log line,
  the fourth place's hand-off across a thread, and the fifth and sixth places' handlers. The check
  of timer kinds in core counts a weather phase or a check-in timer anywhere in its code, and
  weather's clean-up or results' submission where it stands as a timer's kind; a docstring is not
  counted. A check that the code breaks today lists each breach, under the work that removes it; one
  with no such list, as the job check, the dividing check and the check of cogs handling their own
  errors, is absolute. The check of a save outside a queued change counts each function's
  `.commit()` and `.executescript()` calls, and a function writing on a handed connection commits
  nothing and is not counted. It allows for good the migrations run at start-up (`run_migrations`
  and `_enable_wal`, the journal mode set on the database file itself), the queue's own records, the
  retry queue for log lines, `/bot pack`, the image module's portrait register, and
  `backup_service._write_empty_database`, which writes the scheduler's empty file and not the
  league's. The connection-state check refuses, outside the database code, a SQL function added with
  `create_function`, an authoriser, an assignment to `row_factory` or `isolation_level`, and a
  PRAGMA, ATTACH or temporary table (`lent-connections`); the few functions that set up a connection
  of their own, opened with `sqlite3.connect` and never lent, are named for good.

- **`tests/core/test_schema_rules.py`** checks the schema the migrations build: its keys, its
  cascades and its defaults.

Nothing checks this file. Whoever changes a rule, or renames or deletes a test or a check named
here, keeps its holder and its number right, as CLAUDE.md has it ("Testing", "Specification rules").

How the checks run, and how to work with the lists of today's breaches they hold, is CLAUDE.md's,
under "Testing".

Not every rule has its check, and each says so. The rules about how things are built (the hooks, the
one builder, start-up, the sweep) cannot all be checked by reading the code.
