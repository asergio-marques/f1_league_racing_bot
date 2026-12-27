"""The report `/images config view` replies with: the configuration and whether it holds together.

`/season placements-review` renders its aspect section from the same `AspectStatus` list, so the
two surfaces cannot drift [IMG-REP-002]. The report reads the configuration and the validity
checks it is handed, and looks nothing up on the bot. The driver portrait settings are worded by
`portrait_setting_lines`, as both season reviews word them.

The nationality switch governs a league whose image module is off, so the view states it then
too: `build_module_off_report` answers the module's refusal (`MODULE_OFF_REPLY`, the words
`_module_gate` refuses every other image command in) and beneath it the switch's state,
worded by `nationality_switch_line` as the Presentation section words it. The default (on where
no image configuration is held) is `nationality_accepted`'s, never restated here.
"""
from __future__ import annotations

from leaguebot.image.models.image_constants import (
    ASPECT_LABELS,
    ASSET_LABELS,
    PENDING_POSTING_ASPECTS,
    TEMPLATE_COLUMNS,
    TEMPLATE_LABELS,
)
from leaguebot.image.models.image_module import STATE_DISABLED, STATE_ENABLED, ImageConfig
from leaguebot.image.services.config.image_config_service import (
    ImageConfigService,
    nationality_accepted,
    portrait_setting_lines,
)
from leaguebot.image.services.render import image_render_service
from leaguebot.image.utils.date_formatting import format_name
from leaguebot.image.services.validity.image_validity_service import (
    ImageValidityService,
    plain_directory_reason,
    plain_directory_remedy,
    plain_reason,
    plain_remedy,
)

#: What `/images config view` and every other image command that needs the module answer while it
#: is switched off. Held here, in a service, so the image cog's gate and the module-off report
#: word the refusal alike.
MODULE_OFF_REPLY = "❌ The Image module is not enabled. Use `/module enable images` first."

_STATE_ICONS = {
    STATE_ENABLED: "✅",
    STATE_DISABLED: "❌",
}
_INVALID_ICON = "⚠️"


async def build_configuration_report(
    config_service: ImageConfigService, validity_service: ImageValidityService
) -> str:
    """Render the configuration and its validity.

    The layout is held for `/images config view`, which sends the report through
    `chunk_message(records=True)` and so divides a long one at its blank lines. A blank
    line is therefore set only where a part may begin: around the title, the rasteriser
    line, each section, the note on how deeply the templates were checked and the note
    on aspects not yet in effect. None falls inside a section's own entries, and each
    reason is indented beneath its output, as the portrait fault is beneath its setting,
    so that a section too long for one message is divided between its entries (outputs or
    templates) and never between an output and its reasons.
    `test_a_report_whose_outputs_alone_pass_the_limit_keeps_each_output_with_its_reasons`
    pins the indentation on the real report;
    `test_a_long_configuration_report_is_divided_only_between_its_sections` pins the
    cog's use of records mode.
    """
    config = await config_service.get_config()
    if config is None:
        return "❌ No image configuration exists for this server."

    template_reports = await validity_service.template_reports()
    directory_reports = await validity_service.directory_reports()

    lines: list[str] = ["**Image module configuration**", ""]

    if not image_render_service.converter_available():
        lines += [image_render_service.converter_absent_message(), ""]
    else:
        lines += [f"Rasteriser: ✅ {image_render_service.CONVERTER_NAME} found", ""]

    lines += [
        "**Templates**",
        f"  Directory: `{config.template_directory}`",
    ]
    for column in TEMPLATE_COLUMNS:
        report = template_reports.get(column)
        filename = getattr(config, column)
        if report is not None and report.valid:
            lines.append(f"  ✅ {TEMPLATE_LABELS[column]}: `{filename}`")
        else:
            if report is None:
                detail = "this has not been checked"
            else:
                detail = f"{plain_reason(report)}. {plain_remedy(report)}"
            lines.append(f"  ⚠️ {TEMPLATE_LABELS[column]}: `{filename}` — {detail}")

    # Never overstate what was checked [IMG-REP-034].
    lines += ["", f"  _{ImageValidityService.depth_summary(template_reports)}_", ""]

    lines.append("**Asset directories**")
    for column, directory_report in directory_reports.items():
        value = getattr(config, column)
        if directory_report.valid:
            lines.append(f"  ✅ {ASSET_LABELS[column]}: `{value}`")
        else:
            lines.append(
                f"  ⚠️ {ASSET_LABELS[column]}: `{value}` "
                f"— {plain_directory_reason(directory_report)}. {plain_directory_remedy(directory_report)}"
            )

    lines += [
        "",
        "**Presentation**",
        f"  Time zone: `{config.time_zone}`",
        f"  Clock: {format_name('time_format', config.time_format)}",
        f"  Date format: {format_name('date_format', config.date_format)}",
        f"  Fastest-lap colour: `{config.fastest_lap_colour}`",
        *portrait_setting_lines(config),
        nationality_switch_line(config),
        "",
    ]

    lines += await build_tier_colour_section(config_service, config)

    lines += await build_aspect_section(validity_service)
    return "\n".join(lines)


def nationality_switch_line(config: ImageConfig | None) -> str:
    """The nationality switch's line as `/images config view` states it, `on` or `off`: on where
    the league holds no image configuration (*config* None), as `nationality_accepted` has it."""
    return f"  Nationality switch: `{'on' if nationality_accepted(config) else 'off'}`"


async def build_module_off_report(config_service: ImageConfigService) -> str:
    """What `/images config view` answers while the image module is off: the module's refusal and,
    beneath it, the nationality switch's state, which governs a league whose module is off, with
    the command that sets it. Reads the stored configuration, and may be handed a league that
    holds none."""
    config = await config_service.get_config()
    return (
        f"{MODULE_OFF_REPLY}\n{nationality_switch_line(config).strip()}"
        " — `/images config nationality-toggle` sets it, whatever the module's state."
    )


async def build_tier_colour_section(config_service: ImageConfigService, config) -> list[str]:
    """The per-tier colours, listed here rather than behind a command of their own.

    The `config` group holds twenty of Discord's twenty-five subcommands and a third
    per-tier command would spend one of the five left to say what this section already
    says. What is *missing* is not repeated here: a shortfall is a reason against the
    aspect it would stop, and the aspect section below prints it in the same words
    `/season placements-review` uses.
    """
    palettes = await config_service.get_all_tier_colours()
    state = "on" if config.per_tier_colour_enabled else "off"

    lines = ["**Per-tier colours**", f"  Enabled: `{state}`"]

    if not palettes:
        lines += [
            "  No tier has a colour set.",
            "",
        ]
        return lines

    for slug in sorted(palettes):
        drawn = ", ".join(f"`{slot}` = `{colour}`" for slot, colour in palettes[slug].items())
        lines.append(f"  {slug}: {drawn}")

    if not config.per_tier_colour_enabled:
        lines.append("  _Stored, but not drawn while this is off._")
    lines.append("")
    return lines


async def build_aspect_section(validity_service: ImageValidityService) -> list[str]:
    """The nine aspects in their three states, each with its reasons beneath it [IMG-REP-018]."""
    statuses = await validity_service.aspect_statuses()

    lines = ["**Output aspects**"]
    for status in statuses:
        icon = _STATE_ICONS.get(status.state, _INVALID_ICON)
        lines.append(f"  {icon} {ASPECT_LABELS[status.aspect]}")
        for reason in status.reasons:
            lines.append(f"      ↳ {reason}")

    # Named individually rather than as a blanket claim over all nine, and gone
    # entirely once every aspect posts.
    if PENDING_POSTING_ASPECTS:
        pending = ", ".join(ASPECT_LABELS[aspect] for aspect in PENDING_POSTING_ASPECTS)
        lines += [
            "",
            f"_Recorded but not yet in effect: **{pending}** — posting for these is "
            "wired in a later update. Use the matching `/images test` command to see what they produce._",
        ]
    return lines
