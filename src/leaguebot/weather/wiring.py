"""Weather's part of the builder: what the entry point asks of each module as it builds the bot.

It signs weather up to the hooks core declares, registers weather's switch reader, change types,
kinds of post, timed step and settings, and signs up the steps `/test-mode advance` runs for it.
Weather sets no timer and has no start-up step of its own. It is under the entry point's rules, not a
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
    from leaguebot.framework.utils.league_bot import LeagueBot


def register_switch(modules: "ModuleService") -> None:
    """Sign weather up with `ModuleService` for the reader of its own switch, keyed by `SWITCH_KEY`,
    the key `is_enabled` asks it by."""
    from leaguebot.weather.services.draw_guard import weather_enabled_on

    modules.register_switch(SWITCH_KEY, weather_enabled_on)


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


def sign_up_to_cancellation_notices(bot: "LeagueBot") -> None:
    """Sign weather's notes of a cancelled division and season up to the hook the notices told of a
    division are read through, handed the log channel's queue."""
    from leaguebot.weather.services import cancellation_note_post

    bot.cancellation_notices.subscribe(partial(
        cancellation_note_post.notices_on,
        log_line=lambda db, line: bot.output_router.queue_log_on(db, line),
    ))


def sign_up_to_deletes(bot: "LeagueBot") -> None:
    """Sign weather's deleting of its records of the rounds deleted up to the hook a round
    deleted declares, on the delete's connection, inside its save."""
    from leaguebot.weather.services import weather_records

    bot.rounds_deleted.subscribe(weather_records.rounds_deleted_on)


def sign_up_to_pack(bot: "LeagueBot") -> None:
    """Sign weather's clearing of its own rows tied to the server the bot leaves up to the hook the
    bot packed declares, on the pack's connection."""
    from leaguebot.weather.services import weather_records

    bot.bot_packed.subscribe(weather_records.bot_packed_on)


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


def register_change_types(bot: "LeagueBot") -> None:
    """Make the queue known weather's kinds of change: the module's switch and its two settings.
    Beside them, the queue's register is given weather's timed step, the draw of each phase, and
    its kinds of post, the forecast, the notice that the forecasts no longer stand, the
    mystery round's notice and the note of a round called off or not held."""
    from leaguebot.framework.services.queue.job_kinds import job_type
    from leaguebot.framework.services.queue.setting_change import setting_change
    from leaguebot.weather.services.draw_step import DrawStep
    from leaguebot.weather.services.test_mode_steps import advance_job
    from leaguebot.weather.services.forecast_post import ForecastPost
    from leaguebot.weather.services.cancellation_note_post import CancellationNotePost
    from leaguebot.weather.services.mystery_notice_post import MysteryNoticePost
    from leaguebot.weather.services.withdrawn_notice_post import WithdrawnNoticePost
    from leaguebot.weather.services.module_switch_settings import (
        module_off_weather,
        module_on_weather,
    )
    from leaguebot.weather.services.weather_settings import (
        deadline_setting,
        forecast_channel_setting,
    )

    bot.change_queue.post_register.add(DrawStep())
    bot.change_queue.register(
        job_type(advance_job(bot.change_queue.wake_up, now=lambda: bot.change_queue.now()))
    )
    bot.change_queue.post_register.add(CancellationNotePost())
    bot.change_queue.post_register.add(ForecastPost(as_image_drawing(bot.image_drawing)))
    # Before the mystery round's notice: due at one moment, it goes up first.
    bot.change_queue.post_register.add(WithdrawnNoticePost())
    bot.change_queue.post_register.add(MysteryNoticePost(as_image_drawing(bot.image_drawing)))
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
            module_off_weather(modules=bot.module_service)
        )
    )


def register_advance_steps(bot: "LeagueBot") -> None:
    """Sign up the step `/test-mode advance` runs for each of weather's kinds, the three phases
    and the clean-up, on the bot's `advance_steps`.

    Each asks the change queue and holds the queue it was handed here (`advance_steps`). The bot
    keeps the one queue `build` made; a test that replaces the queue must register these steps
    again."""
    from leaguebot.weather.services.test_mode_steps import advance_steps

    for kind, advance in advance_steps(bot.change_queue, bot.db_path).items():
        bot.advance_steps.register_step(kind, advance)
