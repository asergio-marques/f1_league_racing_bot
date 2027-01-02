"""Every kind of post and of timed step, of every module, as the bot starts.

A kind is refused, and so the bot does not start, where it leaves part of its form out, takes the
name another goes by, whose records could not then be told apart, or would close a circle of kinds
of post waiting for each other, none of which would ever go up. A method left out is refused as
the class is made (`PostKind` and `TimedStep` are abstract); the rest is refused here.
"""
from __future__ import annotations

from leaguebot.framework.services.posting.post_kinds import PostKind, TimedStep
from leaguebot.framework.services.posting.say import SaidPost
from leaguebot.framework.services.queue.job_kinds import waiting_circle_of

#: The parts of each form that are values, which an abstract class does not hold a subclass to.
_POST_VALUES = ("kind", "place", "channel")
_STEP_VALUES = ("kind",)


class PostRegister:
    """The kinds of post (`posts`) and of timed step (`steps`), each by its name."""

    def __init__(self) -> None:
        self.posts: dict[str, PostKind] = {}
        self.steps: dict[str, TimedStep] = {}

    def add(self, kind: PostKind | TimedStep) -> None:
        """Make *kind* known, or refuse it (see the module)."""
        values = _POST_VALUES if isinstance(kind, PostKind) else _STEP_VALUES
        left_out = [part for part in values if not hasattr(kind, part)]
        if left_out:
            raise TypeError(f"{type(kind).__name__} leaves out {', '.join(left_out)}")
        if kind.kind in self.posts or kind.kind in self.steps:
            raise ValueError(f"two kinds are called {kind.kind!r}")
        if isinstance(kind, TimedStep):
            self.steps[kind.kind] = kind
            return
        after = {name: each.waits_for_kinds for name, each in self.posts.items()}
        circle = waiting_circle_of({**after, kind.kind: kind.waits_for_kinds}, kind.kind)
        if circle:
            raise ValueError(f"kinds of post wait for each other: {', '.join(circle)}")
        self.posts[kind.kind] = kind

    def every_post(self) -> dict[str, PostKind]:
        """Every kind of post by its name: those the modules added (`posts`), what is said in
        each channel one of them goes to (`say`), and what a kind says of its own (`says`)."""
        said = [SaidPost(kind.channel) for kind in self.posts.values()]
        own = [each for kind in self.posts.values() for each in kind.says]
        return {**self.posts, **{each.kind: each for each in [*said, *own]}}
