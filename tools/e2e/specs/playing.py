"""How the script of a spec after `00-base` goes: it restores the base in its first step, plays its parts one after
another, and saves a checkpoint after each (`base.save_checkpoint`), from which a run can go on while the script of a later
part is being worked on."""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence

from ..base import save_checkpoint
from ..check_start import check_up
from ..steps import Step
from .restoring import restore
from .season import Season


async def begin(season: Season, step: Step) -> None:
    """Start the bot and restore the base, the first thing each spec has done."""
    step.wrong += check_up(await season.run.bot.start(), season.run.bot, season.run.discord)
    await step.expect()
    await restore(season.spec, step, season.you)


async def play[Played: Season](season: Played, parts: Sequence[tuple[int, Callable[[Played], Awaitable[None]]]]) -> None:
    """Play the *parts* of a spec, each by the step it ends with, from step 1, or from the checkpoint the run started
    from, to the last that can be done."""
    run, spec = season.run, season.spec
    after = run.after or 0
    async with spec.going():
        if after:
            spec.done.append(after)
            run.wrong += check_up(await run.bot.start(), run.bot, run.discord)
        for last, part in parts:
            if last > after:
                await part(season)
                await spec.settled()
                run.wrong += [f"{spec.name}: {each}" for each in season.not_as_left(last)]
                if last < spec.last:
                    save_checkpoint(run, last)
    if spec.reached_its_end and run.bot.running:
        await run.bot.stop()
        spec.nothing_more()
