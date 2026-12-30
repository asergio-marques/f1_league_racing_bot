"""A Discord server on this machine, for the end-to-end specs to run the bot against (#1224).

It speaks the part of Discord's REST and gateway protocols that the bot uses, so the bot and discord.py
run as they are. Two rules hold throughout, because no run on the real Discord comes after this one to
catch what it gets wrong:

- **What it does not know fails the run.** A request, a field or a gateway message it has no answer for is
  named, answered with an error and recorded as a fault. It is never answered with a guess. What the bot
  comes to need is added when a spec's script first needs it.
- **It refuses what Discord refuses**, where the bot depends on it, with Discord's own status and code.

Not imitated: Discord's rate limits, which the bot leaves to discord.py, and a dropped connection, since
this server never drops one. A bot that tries to resume a session fails the run by name.
"""
