"""Restoring the base, as `tests/e2e/README.md` has every spec but `00-base` begin."""
from __future__ import annotations

import re

from .. import base
from ..check_start import check_up
from ..run import Run, opened
from ..steps import Said, Spec, Step
from ..tester import CannotDo, Tester

RESTORED = "Started on a restored database."
#: The name the saved base goes by where something is wrong with it.
NAME = "the saved base,"


async def restore(spec: Spec, step: Step, you: str) -> None:
    """Restore the backup, on a bot that is up: `/test-mode backup restore`, **♻️ Restore**, and a restart. *you*
    is the tester as the log names them."""
    run = spec.run
    backup = run.folder.bot / "bot.bkup.db"
    await step.command("/test-mode backup status")

    def tells(text: str) -> list[str]:
        told = re.fullmatch(
            r"📦 \*\*Saved backup\*\*\n  Taken: <t:(\d+):F>\n  Size: (\d+) KB\n  Readable: yes\n  Locked: (?!no$).+", text,
        )
        if told is None:
            return ["does not tell of a backup that can be read and is locked"]
        size, taken = backup.stat().st_size // 1024, backup.stat().st_mtime
        return [] if int(told[2]) == size and abs(int(told[1]) - taken) <= 1 else [
            f"does not tell of the backup there is, of {size} KB and taken at {taken:.0f}"
        ]

    await step.expect(replies=[tells])
    await step.command("/test-mode backup restore")

    def asks(text: str) -> list[str]:
        told = re.fullmatch(
            r"⚠️ \*\*Restore the backup taken <t:(\d+):R>\?\*\*\n"
            r"Everything the bot holds now — seasons, rounds, drivers, results and every scheduled job — is replaced "
            r"by what that backup holds\. A copy of the current database is kept beside it first\.\n"
            r"\*\*The bot must be restarted afterwards\*\* to pick it up\.", text,
        )
        if told is None:
            return ["does not ask whether to restore the backup"]
        taken = backup.stat().st_mtime
        return [] if abs(int(told[1]) - taken) <= 1 else [f"puts the backup at {told[1]}, not at {taken:.0f}"]

    seen = await step.expect(replies=[Said(asks, buttons=("♻️ Restore", "Keep it"))])
    if not seen.replies:
        raise CannotDo("There is no question to answer")
    await step.press(seen.replies[0], "♻️ Restore")
    await step.expect(
        replies=[
            "✅ The backup is staged. **Restart the bot** and it will come back on the restored database — under a "
            "service it will restart itself; from a terminal, stop it and run it again. Once it is back, reload "
            "Discord (Ctrl+R on desktop) before using the `/driver` and `/signup` commands, which the restart may "
            "change.\n"
            "Until it is restarted, the bot takes nothing: every command, button and form is refused, and no timed "
            "work runs.\n"
            "The database being replaced was copied to `bot.prerestore.db` first, so this can be walked back by hand "
            "if it was not what you wanted.",
        ],
        log=[f"{you} | /test-mode backup restore | Success\n"
             "  restore: staged; the bot must be restarted to come back on it"],
        changed=[(seen.replies[0], "♻️ Staging the restore…")],
    )
    step.wrong += check_up(await run.bot.restart(), run.bot, run.discord)
    said = any(line.endswith(RESTORED) for line in run.bot.log_since_start())
    step.check(said, f"The host log does not say {RESTORED}")
    step.passed_over.append("Reloading Discord: the fake one always offers the commands as last synced")
    await step.expect()


async def prove(made: Run) -> list[str]:
    """Open a copy of the base that *made* saved, as a spec after it will, with a new server and a new bot, and
    restore it there. Returns what went wrong."""
    folder = made.folder.within("proof")
    try:
        # The checkout may have moved on since *made* began: what counts is the copy of the bot that is run.
        state = base.open_copy(made.folder.base, folder, {**made.tested, "contents": folder.contents()})
    except base.BaseRefused as refused:
        return [str(refused)]
    async with opened(folder, state) as run:
        run.nobody = made.nobody
        spec = Spec(NAME, run, Tester(run.discord, "#bot-commands"), "bot-log", 2)
        async with spec.going():
            async with spec.step(1, "opened again") as step:
                step.wrong += check_up(await run.bot.start(), run.bot, run.discord)
                await step.expect()
            async with spec.step(2, "restored") as step:
                me = run.discord.state.tester
                await restore(spec, step, f"`{me.display_name}` (<@{me.id}>)")
    if not run.wrong:
        folder.trim()
    return run.wrong
