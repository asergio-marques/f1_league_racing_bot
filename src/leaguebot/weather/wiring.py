"""Weather's part of the builder: what the entry point asks of each module as it builds the bot.

It signs weather up to the hooks core declares, registers weather's switch reader, change types and
settings, the handlers of its kinds of timed job with the steps `/test-mode advance` runs for them,
and names the steps its start-up runs, each a function of the forecast recovery service handed the
database's path and the change queue. It is under the entry point's rules, not a
service's [ARC-LAY-021]: it reads the bot as the builder does, so each function below is handed
the bot and reads a service off it when it signs up or, where a lambda reads it, when it runs,
which the tests that replace a service on the bot after registering rely on. It holds no rule of
weather's and no database code of its own. Nothing imports it but the entry point.
"""
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

from leaguebot.weather.models.switch import SWITCH_KEY
from leaguebot.image.services.render.image_drawing import as_image_drawing

if TYPE_CHECKING:
    from leaguebot.core.models.amendment import AmendmentPart
    from leaguebot.framework.services.switches.module_service import ModuleService
    from leaguebot.framework.utils.hooks import StartUpStep
    from leaguebot.framework.utils.league_bot import LeagueBot


def register_switch(modules: "ModuleService") -> None:
    """Sign weather up with `ModuleService` for the reader of its own switch, keyed by `SWITCH_KEY`,
    the key `is_enabled` asks it by."""
    from leaguebot.weather.services.draw_guard import weather_enabled_on

    modules.register_switch(SWITCH_KEY, weather_enabled_on)


def sign_up(bot: "LeagueBot") -> None:
    """Sign weather up to each hook only weather joins. The hooks several modules join are signed
    up by the entry point, in the order they are called, through the functions below."""
    sign_up_round_kinds(bot)
    sign_up_to_test_mode_flushed(bot)


def sign_up_round_kinds(bot: "LeagueBot") -> None:
    """Sign weather's kinds of round job up with core's round jobs, each with its advance phase.

    The phases are those its test-mode steps hold (`ADVANCE_KINDS`), inverted, so the register
    and the steps cannot drift. The kinds must be exactly `WEATHER_JOB_KINDS`, the set weather's
    switch-off cancels, so that what is registered and what is switched off cannot drift either:
    a kind in one and not the other fails here, at build.

    Phase 1, which also carries a mystery round's notice, is marked as kept when a round is called
    off: it falls due at the moment the forecast would have posted, and posts the note in its
    place."""
    from leaguebot.weather.services.forecast_leads import WEATHER_JOB_KINDS
    from leaguebot.weather.services.test_mode_steps import ADVANCE_KINDS

    phases = {kind: phase for phase, kind in ADVANCE_KINDS.items()}
    if set(phases) != set(WEATHER_JOB_KINDS):
        raise RuntimeError(
            f"weather's advance kinds {sorted(phases)} are not its switch-off's "
            f"{sorted(WEATHER_JOB_KINDS)}"
        )
    bot.round_jobs.sign_up_kinds(phases, kept_when_called_off=frozenset({"weather_p1"}))


def sign_up_to_amendment_step_failure(bot: "LeagueBot") -> None:
    """Sign weather's words for a step of its own left undone up to the hook an outcome gives a
    step its words through."""
    from leaguebot.weather.services import forecast_changes

    bot.amendment_step_failure.subscribe(forecast_changes.forecast_failure)


def sign_up_to_test_mode_flushed(bot: "LeagueBot") -> None:
    """Sign weather's clearing of the forecasts test mode posted up to the hook that clears what
    test mode posted: asked on the save's connection, it hands back weather's own job."""
    from leaguebot.weather.services import forecast_changes

    bot.test_mode_flushed.subscribe(forecast_changes.test_mode_flushed_on)


def sign_up_to_round_leads(bot: "LeagueBot") -> None:
    """Sign weather's forecasts up to the hook a round's leads are read through. It checks its own
    switch."""
    from leaguebot.weather.services import weather_config_service

    bot.round_leads_read.subscribe(partial(
        weather_config_service.round_leads, bot.module_service, bot.db_path
    ))


def sign_up_to_review_sections(bot: "LeagueBot") -> None:
    """Sign weather's section up to the hook a season review gathers its lines through: handed
    which review is gathered, the season and its divisions, it checks its own switch."""
    from leaguebot.weather.services import weather_config_service

    bot.review_sections_read.subscribe(partial(
        weather_config_service.review_section, bot.module_service, bot.db_path
    ))


def sign_up_to_amendment_judged(bot: "LeagueBot") -> None:
    """Sign weather's part of judging an amendment up to the hook a round's amendment is judged
    through, handed the database's path, and the horizons and whether weather is on where the
    amendment is asked outside a save. In a save, which awaits nothing but its own connection, the
    module reads both on the save's connection.

    Outside a save, whether weather is on is asked of the module switch's reader
    (`bot.module_service`) as the judgement is asked for, so that what the confirmation promises of
    the redraw is what the switch says."""
    from leaguebot.weather.services import forecast_amendment, weather_config_service

    async def judged(*handed: Any, **context: Any) -> AmendmentPart:
        outside_a_save = handed[0] is None
        windows = await weather_config_service.windows_read(bot.db_path) if outside_a_save else None
        weather_on = await bot.module_service.is_enabled(SWITCH_KEY) if outside_a_save else None
        return await forecast_amendment.amendment_judged(
            *handed, db_path=bot.db_path, windows=windows, weather_on=weather_on, **context,
        )

    bot.amendment_judged.subscribe(judged)


def sign_up_to_round_amended(bot: "LeagueBot") -> None:
    """Sign weather's withdrawal of the forecasts an amendment withdraws up to the hook an amended
    round declares, inside the save."""
    from leaguebot.weather.services import phase_withdrawal

    bot.round_amended.subscribe(phase_withdrawal.round_amended_on)


def sign_up_to_round_armed(bot: "LeagueBot") -> None:
    """Sign weather's posts and its forecasts' timers up to the hook an amended round's arming again
    declares."""
    from leaguebot.weather.services import forecast_amendment

    bot.round_armed.subscribe(forecast_amendment.round_armed)


def sign_up_to_round_clean_ups_due(bot: "LeagueBot") -> None:
    """Sign weather's clean-up up to the hook the clean-ups due a day after a round are read
    through."""
    from leaguebot.weather.services import forecast_changes

    bot.round_clean_ups_due.subscribe(forecast_changes.amendment_clean_ups)


def sign_up_to_amendment_steps(bot: "LeagueBot") -> None:
    """Sign weather's steps for an amendment up to the hook the steps each module defines for it
    are read through."""
    from leaguebot.weather.services import forecast_changes

    bot.amendment_steps.subscribe(partial(
        forecast_changes.amendment_steps,
        now=lambda: bot.change_queue.now(), drawing=as_image_drawing(bot.image_drawing), seasons=bot.season_service,
        modules=bot.module_service,
    ))


def sign_up_to_cancellation_notices(bot: "LeagueBot") -> None:
    """Sign weather's forecast note up to the hook the notices told of a division are read
    through."""
    from leaguebot.weather.services import cancellation_notice

    bot.cancellation_notices.subscribe(cancellation_notice.notices_on)


def sign_up_to_cancellation_steps(bot: "LeagueBot") -> None:
    """Sign weather's steps up to the hook the steps a cancellation plans are read through: its
    forecast note, and the two deletions a cancellation plans for the forecasts standing."""
    from leaguebot.weather.services import cancellation_notice, forecast_changes

    bot.cancellation_steps.subscribe(partial(
        cancellation_notice.notify_forecast_steps,
        modules=bot.module_service,
        seasons=bot.season_service,
    ))
    bot.cancellation_steps.subscribe(partial(
        forecast_changes.cancellation_steps, now=lambda: bot.change_queue.now(),
        drawing=as_image_drawing(bot.image_drawing),
    ))


def sign_up_to_deletes(bot: "LeagueBot") -> None:
    """Sign weather's deleting of the forecasts of the rounds deleted up to the hook a round
    deleted declares, on the delete's connection, inside its save."""
    from leaguebot.weather.services import forecast_cleanup_service

    bot.rounds_deleted.subscribe(forecast_cleanup_service.rounds_deleted_on)


def sign_up_to_pack(bot: "LeagueBot") -> None:
    """Sign weather's clearing of its own rows tied to the server the bot leaves up to the hook the
    bot packed declares, on the pack's connection."""
    from leaguebot.weather.services import forecast_cleanup_service

    bot.bot_packed.subscribe(forecast_cleanup_service.bot_packed_on)


def sign_up_to_division_lines_read(bot: "LeagueBot") -> None:
    """Sign weather's line up to the hook the placements review gathers each division's module
    lines through, handed the database's path."""
    from leaguebot.weather.services import forecast_channel

    bot.division_lines_read.subscribe(partial(forecast_channel.division_lines, bot.db_path))


def sign_up_to_channel_uses_read(bot: "LeagueBot") -> None:
    """Sign weather up to the hook a channel being set is asked of each module through, handed the
    module service, which answers whether weather is on, and the database's path."""
    from leaguebot.weather.services import forecast_channel

    bot.channel_uses_read.subscribe(
        partial(forecast_channel.channel_uses, bot.module_service, bot.db_path)
    )


def sign_up_to_setting_channels_read(bot: "LeagueBot") -> None:
    """Sign weather up to the hook the factory reset asks each module through for every channel it
    holds, handed the database's path."""
    from leaguebot.weather.services import forecast_channel

    bot.setting_channels_read.subscribe(partial(forecast_channel.setting_channels, bot.db_path))


def sign_up_to_held_messages_read(bot: "LeagueBot") -> None:
    """Sign weather up to the hook the test-mode purge asks each part through for the messages it
    holds a record of, handed the database's path."""
    from leaguebot.weather.services import forecast_cleanup_service

    bot.held_messages_read.subscribe(partial(forecast_cleanup_service.held_messages, bot.db_path))


def sign_up_to_division_channel_faults_read(bot: "LeagueBot") -> None:
    """Sign weather's lines naming its forecast channel not set, not on the server or missing a
    permission it needs up to the hook a division's channel faults are read through, handed the
    module service, the database's path and the image module's drawing, which says whether a
    picture could attach a file."""
    from leaguebot.weather.services import forecast_channel

    bot.division_channel_faults_read.subscribe(
        partial(
            forecast_channel.division_channel_faults, bot.module_service, bot.db_path,
            drawing=as_image_drawing(bot.image_drawing),
        )
    )


def sign_up_to_picture_channels_read(bot: "LeagueBot") -> None:
    """Sign weather's forecast channels up to the hook the channels a picture posts to are read
    through, handed the module service, which answers whether weather is on, and the image
    module's drawing, which the answer does not ask."""
    from leaguebot.weather.services import forecast_channel

    bot.picture_channels_read.subscribe(
        partial(
            forecast_channel.picture_channels, bot.module_service,
            as_image_drawing(bot.image_drawing),
        )
    )


def sign_up_to_fingerprint_areas_read(bot: "LeagueBot") -> None:
    """Sign weather's rows of its own configuration up to the hook a season's fingerprint is taken
    through; it reads its channels by division, as the season service reads them."""
    from leaguebot.weather.services import fingerprint_areas

    bot.fingerprint_areas_read.subscribe(
        partial(fingerprint_areas.fingerprint_areas, bot.season_service)
    )


def sign_up_to_pending_steps_read(bot: "LeagueBot") -> None:
    """Sign weather's pending steps up to the hook `/test-mode advance` reads them through."""
    from leaguebot.weather.services import test_mode_steps

    bot.pending_steps_read.subscribe(test_mode_steps.pending_steps)


def sign_up_to_round_progress_read(bot: "LeagueBot") -> None:
    """Sign weather's progress of a round up to the hook `/season status` reads each module's
    progress through."""
    from leaguebot.weather.services import round_progress

    bot.round_progress_read.subscribe(round_progress.round_progress)


def sign_up_to_season_end_steps(bot: "LeagueBot") -> None:
    """Sign weather's deletion of a forecast up to the hook the steps a season's end defines are
    read through."""
    from leaguebot.weather.services import forecast_changes

    bot.season_end_steps.subscribe(partial(
        forecast_changes.season_end_steps, now=lambda: bot.change_queue.now(),
        drawing=as_image_drawing(bot.image_drawing),
    ))


def register_change_types(bot: "LeagueBot") -> None:
    """Make the queue known weather's kinds of change: the forecast and its clean-up, the
    withdrawal of the forecasts a switch-off leaves, the module's switch and its two settings.
    Beside them, the queue's register is given weather's timed step, the draw of each phase, and
    its kinds of post, the forecast, the notice that the forecasts no longer stand and the
    mystery round's notice."""
    from leaguebot.framework.services.queue.setting_change import setting_change
    from leaguebot.weather.services.draw_step import DrawStep
    from leaguebot.weather.services.forecast_post import ForecastPost
    from leaguebot.weather.services.mystery_notice_post import MysteryNoticePost
    from leaguebot.weather.services.withdrawn_notice_post import WithdrawnNoticePost
    from leaguebot.weather.services.forecast_changes import (
        forecast_change,
        forecast_clean_up_change,
    )
    from leaguebot.weather.services.forecasts_withdrawn import forecasts_withdrawn_change
    from leaguebot.weather.services.module_switch_settings import (
        module_off_weather,
        module_on_weather,
    )
    from leaguebot.weather.services.weather_settings import (
        deadline_setting,
        forecast_channel_setting,
    )

    bot.change_queue.post_register.add(DrawStep())
    bot.change_queue.post_register.add(ForecastPost(as_image_drawing(bot.image_drawing)))
    # Before the mystery round's notice: due at one moment, it goes up first.
    bot.change_queue.post_register.add(WithdrawnNoticePost())
    bot.change_queue.post_register.add(MysteryNoticePost(as_image_drawing(bot.image_drawing)))
    bot.change_queue.register(
        forecast_change(
            now=lambda: bot.change_queue.now(), drawing=as_image_drawing(bot.image_drawing),
            seasons=bot.season_service, modules=bot.module_service,
        )
    )
    bot.change_queue.register(
        forecast_clean_up_change(now=lambda: bot.change_queue.now(), drawing=as_image_drawing(bot.image_drawing))
    )
    bot.change_queue.register(
        forecasts_withdrawn_change(
            now=lambda: bot.change_queue.now(), drawing=as_image_drawing(bot.image_drawing),
        )
    )
    bot.change_queue.register(
        setting_change(deadline_setting(modules=bot.module_service, seasons=bot.season_service))
    )
    bot.change_queue.register(
        setting_change(
            forecast_channel_setting(
                modules=bot.module_service,
                seasons=bot.season_service,
                channel_uses_read=bot.channel_uses_read,
                drawing=as_image_drawing(bot.image_drawing),
            )
        )
    )
    bot.change_queue.register(
        setting_change(
            module_on_weather(
                modules=bot.module_service, seasons=bot.season_service,
                channel_uses_read=bot.channel_uses_read,
                drawing=as_image_drawing(bot.image_drawing),
            )
        )
    )
    bot.change_queue.register(
        setting_change(
            module_off_weather(modules=bot.module_service, round_jobs=bot.round_jobs)
        )
    )


def register_scheduler_callbacks(bot: "LeagueBot") -> None:
    """Sign up the handlers of weather's kinds of job through `register_timer`, the three phases
    and the clean-up, and beside them the step `/test-mode advance` runs for each, signed up on the
    bot's `advance_steps`.

    Each asks the change queue and holds the queue it was handed here (`timer_callbacks`). The bot
    keeps the one queue `build` made; a test that replaces the queue must register these handlers
    again."""
    from leaguebot.weather.services.forecast_changes import advance_steps, timer_callbacks

    scheduler = bot.scheduler_service
    callbacks = timer_callbacks(bot.change_queue, bot.db_path)
    for phase, handler in callbacks.phases.items():
        scheduler.register_timer(f"weather_p{phase}", handler)
    scheduler.register_timer("cleanup", callbacks.clean_up)
    for kind, advance in advance_steps(bot.change_queue, bot.db_path).items():
        bot.advance_steps.register_step(kind, advance)


def start_up_steps(bot: "LeagueBot") -> "tuple[StartUpStep, ...]":
    """Weather's start-up steps, named and in the order they run in weather's turn of the start-up
    sweep (the entry point signs them up to `bot.starting` under weather's switch key). Each
    recovery is looked up when its step runs, so a step stands for that function and no other, and
    is handed the bot's database path and its change queue, which a service does not look up on
    the bot."""
    from leaguebot.weather.services import forecast_recovery

    return (
        # The forecasts due to come down while the bot was stopped.
        ("missed forecast clean-ups",
         lambda: forecast_recovery.recover_missed_forecast_clean_ups(
             bot.db_path, queue=bot.change_queue)),
    )
