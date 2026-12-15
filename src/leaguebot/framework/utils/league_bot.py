"""The bot, as the league's code sees it: a `commands.Bot` with its services named and typed.

`__main__.py` builds one bot and hangs every service on it — `bot.season_service`,
`bot.output_router` and the rest — and every cog, view and service reaches them back through
that one object. discord.py's `commands.Bot` declares none of them, so to a type checker each
read would be an error, and silencing it with `# type: ignore[attr-defined]` makes the expression
`Any`, which spreads: nothing a service returned would be checked, and a read of an attribute a
model does not have would reach `main` unseen.

**`LeagueBot` declares them, and does one thing besides.** It is a subclass rather than a
`Protocol` so that `create_bot()` builds the real thing and the checker holds every assignment
in `__main__.py` to its declaration. Its one behaviour is `setup_hook`, which starts the retry
loop once per run, at login; it should not grow another. It is a type, and the services it names
are still built and attached by `__main__.py`, in the order that file explains. An attribute is
declared here before `__main__.py` attaches it —
`tests/framework/test_league_bot.py` holds the two lists equal, in both directions.

**`bot_of` is where a `discord.Client` becomes the league's bot.** An interaction knows only
that its client is some `discord.Client`, and the one this bot is handed is always the
`LeagueBot` that `__main__.py` built. The cast says so once, here, rather than at every
`interaction.client` in the code. It is a cast and not an `isinstance` check because the
tests hand their own stand-in clients through the same paths. Annotating each handler's
parameter as `discord.Interaction[LeagueBot]` instead was rejected: the type is covariant
with a `discord.Client` default, so every caller passing a plain interaction would then fail
the check in turn.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING, cast

import discord
from discord.ext import commands

if TYPE_CHECKING:
    from leaguebot.attendance.services.check_in.attendance_config_service import AttendanceService
    from leaguebot.core.services.settings.config_service import ConfigService
    from leaguebot.core.services.drivers.driver_service import DriverService
    from leaguebot.image.services.config.image_config_service import ImageConfigService
    from leaguebot.image.services.preview.preview_sources import PreviewSources
    from leaguebot.image.services.render.image_render_service import ImageRenderService
    from leaguebot.image.services.validity.image_validity_service import ImageValidityService
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.core.services.drivers.placement_service import PlacementService
    from leaguebot.core.services.drivers.lineup_posting import LineupPoster
    from leaguebot.core.services.drivers.team_role_service import TeamRoleService
    from leaguebot.core.services.drivers.template_capacity_service import TemplateCapacityService
    from leaguebot.core.services.rounds.round_jobs import RoundJobs
    from leaguebot.framework.services.jobs.scheduler import SchedulerService
    from leaguebot.core.services.modules.hub_service import HubOptions
    from leaguebot.core.services.test_mode.test_mode_service import AdvanceSteps
    from leaguebot.core.services.seasons.season_service import SeasonService
    from leaguebot.signup.services.signup_module_service import SignupModuleService
    from leaguebot.core.services.drivers.team_service import TeamService
    from leaguebot.signup.services.wizard_service import WizardService
    from leaguebot.framework.services.queue.change_queue import ChangeQueue
    from leaguebot.framework.services.queue.standstill import Standstill
    from leaguebot.core.services.modules.image_drawing import ImageDrawing
    from leaguebot.results.services.module.attendance_hook import AttendanceAfterReview
    from leaguebot.framework.services.posting.output_router import OutputRouter
    from leaguebot.framework.utils.hooks import AwaitedHook, Hook, StartingHook
    from leaguebot.framework.services.posting.league_settings import LeagueSettings


class LeagueBot(commands.Bot):
    """The league's bot: every attribute `__main__.py` attaches, declared with its type."""

    db_path: str
    #: The version and date of the copy of the bot this process loaded; see `utils/version.py`.
    running_version: str | None
    running_version_date: datetime | None
    #: The queue's moment when the bot came up, taken once by `build`. The wiring hands it, as a
    #: callable, to a module's handler of a timed job and to its start-up catch-up, which tell a
    #: start missed while the bot was down from one met while it is up (`ask_round_start`).
    came_up_at: datetime

    config_service: ConfigService
    #: The league's settings as the framework asks them (`LeagueSettings`): the builder hands it
    #: the configuration service, which is the one that answers. The server lookup reads this, not
    #: `config_service`, so that what moves to the framework never reads a core service.
    league_settings: LeagueSettings
    season_service: SeasonService
    scheduler_service: SchedulerService
    #: Core's round jobs, over `scheduler_service`: the one way a round's timed work is armed,
    #: cancelled and read. Handed to every change and cog that does; only cogs, wirings and the
    #: builder read this attribute.
    round_jobs: RoundJobs
    output_router: OutputRouter
    change_queue: ChangeQueue
    #: Holds the scheduler and the change queue still while a restore waits for its restart; the
    #: server lookup refuses what it is asked meanwhile (`admits`).
    standstill: Standstill
    driver_service: DriverService
    team_service: TeamService
    placement_service: PlacementService
    #: The team roles and the helpers that give and take them, handed to `placement_service` and
    #: to every change and hook that moves a role.
    team_role_service: TeamRoleService
    #: Whether the image templates could draw a placement's driver, handed the image module's
    #: drawing and given to `placement_service` and the test roster's changes.
    template_capacity_service: TemplateCapacityService
    #: Posts a division's lineup, handed the image module's drawing and given to every change that
    #: posts one and to `attendance_after_review`.
    lineup_poster: LineupPoster
    module_service: ModuleService
    signup_module_service: SignupModuleService
    wizard_service: WizardService
    attendance_service: AttendanceService
    #: Attendance's share of a round's review, handed to results' change types.
    attendance_after_review: AttendanceAfterReview
    #: Core's drawing protocol, the image module's own implementation, handed to
    #: `template_capacity_service` and `lineup_poster`.
    image_drawing: ImageDrawing
    image_config_service: ImageConfigService
    #: What the image module's previews ask of the modules that own what they draw; the builder
    #: hands it the modules' own implementations.
    preview_sources: PreviewSources
    image_validity_service: ImageValidityService
    image_render_service: ImageRenderService
    #: The moment the timers a round wants set are read (the season's approval, for its date check
    #: and its arming; the season review; and a clean-ups-only re-arm): each module signs
    #: up a function handing back the `RoundLead` records of its own timers, handed nothing, and
    #: core arms them (`RoundJobs.arm_leads`) under its own naming, so that it names no module's
    #: kind of timer. The builder makes it and signs them up in the order core reads them;
    #: `read_round_leads` gathers what they hand back.
    round_leads_read: AwaitedHook
    #: The moment a season's confirmation is judged (the placements review, the approval and the
    #: configuration's faults): each module signs up a function handing back what it refuses the
    #: confirmation on, or nothing where its module is off, handed the season and which
    #: confirmation is judged, and the league's server where the caller has it (None where it
    #: does not). The builder makes it and signs them up, so that core's review,
    #: approval and configuration check read no module's service (architecture.md, "A hook core
    #: declares is a list of subscribers"); `read_refusals` gathers what they hand back.
    confirmation_refused: AwaitedHook
    #: The faults a module finds in a season's configuration, as lines for a manager to read, or
    #: nothing where it is off: signup signs up the lines for the signup channel and the league's
    #: two roles, handed the season and the server. The configuration gate reads it, so that core
    #: holds no rule of signup's.
    configuration_faults_read: AwaitedHook
    #: A season configuration's faults, as lines for a manager to read: the reader the builder
    #: makes, handed the season and the server, that asks the configuration gate
    #: (`approval_checks.configuration_faults`) with the services it names on the bot as they
    #: stand when it is asked, so that `/season config-review` reads no module's service itself.
    configuration_faults: Callable[[int, discord.Guild | None], Awaitable[list[str]]]
    #: A driver's name read (the placements review and its confirmation naming the unsettled
    #: signups, and every picture naming a driver): signup signs up a function handing back, for the
    #: profile ids and the season it is given, a `SignupNames`: the name, username and nationality
    #: each gave in their signup, and whether the league collects a nationality at all. The builder
    #: makes it and signs signup up, so that core reads no signup record (architecture.md, "A hook
    #: core declares is a list of subscribers").
    driver_names_read: AwaitedHook
    #: A division's channel faults read (the placements review and the confirmations judging each
    #: channel a division posts to): each module signs up a function handing back, by division id,
    #: the lines naming its own channels that are not set or not on the server, nothing where its
    #: module is off, handed the divisions judged (id to name) and the server. The builder makes it
    #: and signs them up in the order a division's lines read (weather, results, attendance), so
    #: that core reads no module's table (architecture.md, "A hook core declares is a list of
    #: subscribers").
    division_channel_faults_read: AwaitedHook
    #: The moment a season review gathers its lines (`/season placements-review` and
    #: `/season config-review`): each module signs up a function handing back its own section
    #: of the review, or nothing, as its own switch decides, handed which review is gathered, the
    #: season and the divisions the review shows. The builder makes it and signs them up in the
    #: order the review lays the sections out in, so that core's review reads no module's
    #: service (architecture.md, "A hook core declares is a list of subscribers");
    #: `read_review_sections` gathers what they hand back.
    review_sections_read: AwaitedHook
    #: The moment the placements review gathers the lines of each division's configuration message
    #: that belong to a module: each module signs up a function handing back, by division id, the
    #: lines naming its channels, handed the season and the divisions the review shows. Results'
    #: and weather's lines come whatever the switch, attendance's only while it is on. The builder
    #: makes it and signs them up in the order the review lays the lines out (results, attendance,
    #: weather), so that core's review reads no module's table (architecture.md, "A hook core
    #: declares is a list of subscribers"); `read_division_lines` gathers what they hand back.
    division_lines_read: AwaitedHook
    #: The moment a channel is being set, which the registry asks of each module so that a channel
    #: does one job: each module signs up a function handing back the uses of the channel its own
    #: settings hold in the live season, as `ChannelUse`s, given the channel (the database's path
    #: is bound as it signs up), only while its module is on: a switched-off module's channels
    #: are free to another setting, and its switch-on claims them again (`kept_channels`). The
    #: builder makes it and signs them up in the order a division's channels read (weather,
    #: results, attendance, signup), and hands it to every command that sets a channel, so that
    #: core's registry reads no module's table (architecture.md, "A hook core declares is a list
    #: of subscribers").
    channel_uses_read: AwaitedHook
    #: The moment an output is about to be switched to a picture (`/images config toggle`, and the
    #: image module's switch-on judging the outputs already on): each part signs up a function
    #: handing back, as `PictureChannel`s, the channels its own outputs asked for post to, handed
    #: the connection, the divisions of the live season that are not cancelled (id to name) and the
    #: aspects switched on, only while its module is on, and each need counted as for a picture.
    #: Core's answers the lineup and calendar alone. The builder makes it and signs them up in
    #: the order a division's channels read (core's, weather, results, attendance), so that
    #: core's check reads no module's table (architecture.md, "A hook core declares is a list of
    #: subscribers"); `picture_channels_check` gathers what they hand back.
    picture_channels_read: AwaitedHook
    #: The moment the factory reset and `/test-mode purge` gather the channels they clean up:
    #: each module signs up a function handing back, as `DiscordTargets`, every channel it holds
    #: in any season (the database's path is bound as it signs up), whatever its switch: those
    #: its settings name and those it posted to, and apart from them those it created. The
    #: builder makes it and signs them up in the same order, so that core's reset and purge read
    #: no module's table (architecture.md, "A hook core declares is a list of subscribers").
    setting_channels_read: AwaitedHook
    #: The moment `/test-mode purge` gathers the messages it must leave: each part, core first,
    #: signs up a function handing back, as a frozenset of ids, every message it holds a record
    #: of in any season, whatever its module's switch (the database's path is bound as it signs
    #: up), reading its own tables only. The builder makes it and signs them up in the order a
    #: division's channels read (core's, weather, results, attendance, signup), so that core's
    #: purge reads no module's table (architecture.md, "A hook core declares is a list of
    #: subscribers"); the purge's preview and its change take the union.
    held_messages_read: AwaitedHook
    #: The moment a season's fingerprint is taken (a review's post, and every check that compares
    #: the season with its review): each module signs up a function handing back the rows of its
    #: own configuration, by the area each belongs to, whatever its switch, handed the connection
    #: the fingerprint holds open and the season's id. The builder makes it and signs them up in
    #: the order a division's channels read (weather, results, attendance, then signup and
    #: images), so that core's fingerprint reads no module's table (architecture.md, "A hook core
    #: declares is a list of subscribers"); `take_fingerprint` digests what they hand back.
    fingerprint_areas_read: AwaitedHook
    #: The step `/test-mode advance` runs for each kind of a round's job, one for each kind: the
    #: builder makes it and each module signs up its own beside the handler it signs up with the
    #: scheduler, as the module service holds each module's switch reader (architecture.md, "How
    #: modules and core fit together"). A kind with none is a fault in the bot's assembly.
    advance_steps: AdvanceSteps
    #: The swap of `/driver` and `/signup` that a change switching test mode on or off, and
    #: start-up, run: the builder makes it from the (member, test-mode) groups of the cogs of each,
    #: before it registers the change types that carry it, so that a service never imports a cog.
    driver_swap: Callable[[LeagueBot], Awaitable[list[discord.app_commands.AppCommand]]]
    #: Every option the hub's panel can carry, one for each key: the builder makes it and signs
    #: each option up on it (core's About, and any module's), so that nothing is registered at
    #: import (architecture.md, "How modules and core fit together"). The panel, its start-up view
    #: and a press are handed it.
    hub_options: HubOptions
    #: The moment `/test-mode advance` asks which steps of the season's rounds are still pending
    #: and which it passes over: each module signs up a function handing back, as `ModuleSteps`,
    #: its own steps of the rounds it is handed (the active season's, as core reads them), judged
    #: at the moment given, nothing where its module is off. The builder makes it and signs them up
    #: (weather, attendance, results), so that core reads no module's table and orders what
    #: they hand back by its own step order (architecture.md, "A hook core declares is a list of
    #: subscribers").
    pending_steps_read: AwaitedHook
    #: The marks `/test-mode review` shows after each round's number, track and date: each module
    #: signs up a function handing back its own marks of the rounds core hands it, by round, as
    #: (label, mark) pairs, given the database's path, the rounds, the moment the review judges at
    #: and the jobs the scheduler holds (None where there is none). The builder makes it and signs
    #: up weather, results and attendance, in the order the review lays their marks out, so that
    #: core lays out the divisions and rounds and reads no module's table (architecture.md, "A hook
    #: core declares is a list of subscribers").
    review_marks_read: AwaitedHook
    #: Where each round stands in each module, which `/season status` lays out: each module signs
    #: up a function handing back its own progress of the rounds core hands it, by round, as a
    #: `RoundProgress` (its heading, its word for where the round stands and its steps, each keyed
    #: by the kind of job it is armed under), given the database's path, the rounds, the moment the
    #: status judges at and the jobs the scheduler holds as (round, kind) pairs. The builder makes
    #: it and signs up weather, attendance and results, in the order the status lays their lines
    #: out, so that core lays out the divisions and rounds and reads no module's table
    #: (architecture.md, "A hook core declares is a list of subscribers").
    round_progress_read: AwaitedHook
    #: The base role changed (`/bot base-role`), awaited from an `After` step once the queue has
    #: saved it, given the server, the role replaced and the role now set, and handing no
    #: connection: each subscriber opens its own (signup's move of the signup channel's overwrite
    #: from the one role to the other). The builder makes it and signs signup up, so core never
    #: reaches into the signup module itself (architecture.md, "A hook core declares is a list of
    #: subscribers").
    base_role_changed: AwaitedHook
    #: Whether each of Phases 1 to 3 has been drawn, by round and phase, for the rounds core hands
    #: it: the module that draws them signs up a function handing it back, whatever its switch,
    #: given the round ids and, inside a save, the save's connection (the database's path is bound
    #: as it signs up, for the rest). The builder makes it and signs weather up, so that core reads
    #: no column of weather's own (architecture.md, "A hook core declares is a list of
    #: subscribers"). `/season status` is the one asker left.
    phases_drawn_read: AwaitedHook
    #: The moments of a round amended, each module signing up its part: as the amendment is
    #: judged, each module's part of the judgement (`amendment_judged`), asked when the amendment is
    #: offered and again inside the save on its connection, each answering an `AmendmentPart` of
    #: what it refuses, warns of, notes and keeps for the save; inside the save, each
    #: module's part of the amendment on the save's connection (each hands back what the arming
    #: reads of it, kept in the save's result), then, as the round is armed again, the posts each
    #: module owes (`round_armed`) and the clean-ups due a day after the round
    #: (`round_clean_ups_due`), each handing back the steps it plans. The builder makes them and
    #: hands them to the amendment and the re-arming of a round (architecture.md, "A hook core
    #: declares is a list of subscribers").
    amendment_judged: AwaitedHook
    round_amended: AwaitedHook
    round_armed: AwaitedHook
    round_clean_ups_due: AwaitedHook
    #: The steps each module defines for the amendment of a round and its arming again, by name
    #: (each subscriber hands back its definitions), and the words an outcome gives a step left
    #: undone (each is handed the discarded step and the change's steps, and hands back a thing and
    #: what to do, `()` for a step of its own with nothing to name, or None for a step not its own).
    amendment_steps: Hook
    amendment_step_failure: Hook
    #: The moment the bot's in-memory state is cleared (`/bot pack`, `/bot factory-reset`): each
    #: module that holds league state in memory signs its clear up. The builder makes it and
    #: signs them up, so that core's clear reaches no module and no cog (architecture.md, "A hook
    #: core declares is a list of subscribers").
    in_memory_state_cleared: Hook
    #: The moments of a cancellation of rounds (a round's, a division's or a season's), each module
    #: signing up its part: what stands in the way (each hands back a refusal or None), the rounds
    #: called off, inside the save (each hands back the steps it plans), the notices told of a
    #: division, inside the save for each division told (each hands back the steps it plans for
    #: its own notice), and the steps a module plans (each hands back its step definitions by
    #: name). The builder makes them and hands them to the three cancellations and results' not-
    #: held round end (architecture.md, "A hook core declares is a list of subscribers").
    cancellation_refused: AwaitedHook
    rounds_called_off: AwaitedHook
    cancellation_notices: AwaitedHook
    cancellation_steps: Hook
    #: The rounds a closer made FINAL (results turned off, a season cancelled), given the closing's
    #: connection and the rounds' ids: each module signing up its part inside the save (results
    #: marks the drivers who raced them as former drivers). The builder makes it and hands it to
    #: the two closers; a round made CANCELLED is never handed.
    rounds_made_final: AwaitedHook
    #: Test mode turned on, given the save's connection and the current season's id: each module
    #: signing up its part, seeding what it seeds for a season under test (results' points
    #: configurations), and handing back a `TestModePart`: the names it seeded, which the toggle's
    #: reply and log line name, and the audit entries of its writes, which the toggle's save writes
    #: after its own. The builder makes it and hands it to the toggle's change
    #: (`test_mode_toggle_change`).
    test_mode_turned_on: AwaitedHook
    #: A season's approval saved, given the save's connection and the season's id: each module
    #: signing up what it keeps for the season from this moment (results' snapshot of the server's
    #: points configurations). The builder makes it and hands it to the approval, which calls it
    #: inside its save, after the rounds' sessions are made and before the placements are
    #: committed.
    season_approved: AwaitedHook
    #: Placements confirmed (the season's approval), given the save's connection and a division's
    #: id and name: each module signing up its own opening post, handing back the jobs it plans
    #: for that division (results' opening standings, then attendance's opening sheet). The
    #: builder makes it and hands it to the approval, which plans the jobs it is handed for each
    #: division in today's order, inside its save. `placements_confirmed_steps` carries the step
    #: definitions each module hands back for its own job, by name.
    placements_confirmed: AwaitedHook
    placements_confirmed_steps: Hook
    #: A season's configuration confirmed (the confirmation's save), given the save's connection,
    #: the season's id and the queue's clock: each module signing up what it keeps for the season
    #: from this moment (signup's settings and slots). The builder makes it and hands it to the
    #: confirmation, which calls it inside its save.
    configuration_confirmed: AwaitedHook
    #: A driver turned down (`/driver reject`'s save), given the save's connection and the
    #: driver's profile id: each module signing up what it lets go of from them (signup's
    #: withdrawal of their signup's approval). The builder makes it and hands it to the change,
    #: which calls it inside its save, and to the season's wind-down, which calls it for each
    #: approved driver it returns.
    driver_turned_down: AwaitedHook
    #: A driver's current account changed (`/driver reassign`'s save), given the save's
    #: connection, the account replaced and the new one: each module signing up what it moves
    #: from the one to the other (signup's held signup channel), handing back the jobs it plans
    #: after the save. The builder makes it and hands it to the change, which plans the jobs it is
    #: handed, in the order the modules signed up. `driver_account_changed_steps` carries the step
    #: definitions each module hands back for its own jobs, by name.
    driver_account_changed: AwaitedHook
    driver_account_changed_steps: Hook
    #: The pictures' time zone, clock format or date format changed, or the calendar picture
    #: output switched (`/images config time-zone`, `time-format`, `date-format` and `toggle`), given
    #: the database's path and the cause (`dated_pictures.RESTYLED` or `CALENDAR_SWITCHED`): each
    #: part signing up what it redraws of the pictures already standing, handing back the jobs it
    #: plans (core's reposts the calendars of the divisions still racing). The builder makes it,
    #: and hands it to the image module's settings, which ask the jobs as a change of core's own
    #: after the save. `picture_dates_restyled_steps` carries the step definitions each part
    #: hands back for its own jobs, by name, which core's change carries.
    picture_dates_restyled: AwaitedHook
    picture_dates_restyled_steps: Hook
    #: A division's final round read (the completion's first save), given the connection and the
    #: division's id: each module signing up its own read, handing back the round its final
    #: classification is drawn against, or None (results' last round with results). The builder
    #: makes it and hands it to the completion, which asks it for each division the completion
    #: still has after its own divisions still CANCELLED are left out.
    final_round_read: AwaitedHook
    #: The divisions a driver's accounts raced in (`/driver reassign`'s check and its save), given
    #: the connection and the accounts: each module signing up its own read, handing back the
    #: ids of the divisions it holds a result or a standing under any of them (results'). Core
    #: joins the answers to the divisions the driver holds a seat in; with no subscriber the
    #: driver raced in none. The builder makes it and hands it to the change.
    divisions_raced_read: AwaitedHook
    #: The accounts that have signed up (`/test-mode roster`'s add, add-bulk, sign-up-bulk, remove
    #: and clear), given the connection and the accounts: each module signing up its own read,
    #: handing back the accounts it holds any signup record of, in any season, approved or not
    #: (signup's). Core refuses to remove or clear a fake driver who has signed up, and never
    #: gives a new one an ID that holds a signup; with no subscriber no account has signed up.
    #: The builder makes it and hands it to each of those changes.
    signed_up_read: AwaitedHook
    #: What stands in the way of signing fake drivers up (`/test-mode roster sign-up-bulk`'s ask
    #: and its save), given the connection: each module signing up its own read, handing back the
    #: faults that stand, in words (signup's: off, or else unconfigured, or else signups not open
    #: and no availability slot). Core gathers them into the refusal; with no subscriber core
    #: refuses, nothing being able to sign a driver up. The builder makes it and hands it to the
    #: change.
    fake_signups_ready_read: AwaitedHook
    #: Fake drivers created and signed up (`/test-mode roster sign-up-bulk`'s save), given the
    #: save's connection, the drivers (`FakeSignUp`) and the queue's clock: each module signing up
    #: its own signup for them, recording it and moving each driver through the signup to
    #: Unassigned by core's `transition_on`, handing back the audit records of what it did (signup's
    #: start and approval). The builder makes it and hands it to the change, which writes them under
    #: the admin; nothing is turned into a refusal after it.
    fake_signups_approved: AwaitedHook
    #: A driver's standing in a division for the history written at a season's end (the
    #: completion's and the cancellation's second save), given the connection, the division's id
    #: and the accounts the driver has held: each module signing up its own read, handing back
    #: the driver's last standing as (position, points) or None, and the division's winner's
    #: points or None (results'). Core takes the first answer that is not None and writes the
    #: history itself; with no subscriber the history records no position, no points and no gap.
    #: The builder makes it and hands it to both changes.
    season_standing_read: AwaitedHook
    #: A season completed (the completion's first save), given the connection and a division's id,
    #: name and the round its final classification is drawn against: each module signing up its
    #: own final post, handing back the jobs it plans for that division (results' final standings,
    #: then attendance's final sheet). The builder makes it and hands it to the completion, which
    #: plans the jobs it is handed for each division with a final round, in today's order, inside
    #: its first save. `season_completed_steps` carries the step definitions each module hands
    #: back for its own job, by name.
    season_completed: AwaitedHook
    season_completed_steps: Hook
    #: The moments of a season's end, each module signing up its part: what stands in the way of
    #: the completion and of the cancellation (each hands back a refusal or None); the jobs that
    #: close what a module holds open, given the cause and the season's number where it has one
    #: (each hands back the steps it plans); inside its saves, the drivers returned (each module's
    #: part on the save's connection); the jobs planned for each driver returned (each hands back
    #: the steps it plans for the driver); the steps a module defines for it (each hands back its
    #: step definitions by name); the jobs that clear what test mode posted (each hands back the
    #: steps it plans); and the drivers deleted, given their accounts (each hands back how many
    #: things of theirs it removed). The builder makes them and hands them to the season's end
    #: (architecture.md, "A hook core declares is a list of subscribers").
    season_end_refused: AwaitedHook
    season_end_closes: Hook
    drivers_returned: AwaitedHook
    driver_returned_jobs: Hook
    season_end_steps: Hook
    test_mode_flushed: AwaitedHook
    drivers_deleted: AwaitedHook
    #: A season, a division or a round deleted: each module deletes its own rows on the delete's
    #: connection, given the ids deleted (the rounds', the divisions', then the season's id). The
    #: builder makes them and hands them to the deletes (architecture.md, "The database").
    rounds_deleted: AwaitedHook
    divisions_deleted: AwaitedHook
    season_deleted: AwaitedHook
    #: A driver deleted, given the profile ids, and a driver merged into another, given the kept
    #: profile's id and the absorbed one's: each module deletes or re-points its own rows on the
    #: connection of the save that does it. The builder makes them and hands them to the deletes
    #: and the merge. Image's `drivers_deleted` is another hook, called after the save.
    profiles_deleted: AwaitedHook
    profiles_merged: AwaitedHook
    #: The bot packed (`/bot pack`): each module clears its own rows tied to the server the bot
    #: leaves, on the pack's connection, given nothing else. The builder makes it and hands it to
    #: the pack. `in_memory_state_cleared` is another hook, called after the save.
    bot_packed: AwaitedHook
    #: Starts the retry cog's loop. The builder sets it, so that `setup_hook` reaches the loop
    #: without importing the cog, which nothing below the cogs may do.
    start_retry_loop: Callable[[], None]
    #: The start-up's steps: core's own, then each module's, signed up by the builder, which
    #: `start_up` sweeps once, each module in its turn if it is enabled (architecture.md,
    #: "Start-up runs once, in one function").
    starting: StartingHook

    async def setup_hook(self) -> None:
        """Start the retry loop: discord.py runs this once per run, at login, before connecting.

        A built bot that never logs in starts no loop and so leaves no failed task; and unlike
        ``on_ready``, which fires again after a drop, this runs once (architecture.md,
        "Start-up runs once").
        """
        self.start_retry_loop()


def bot_of(interaction: discord.Interaction) -> LeagueBot:
    """The bot *interaction* reached, as the league's bot rather than a bare `discord.Client`."""
    return cast(LeagueBot, interaction.client)
