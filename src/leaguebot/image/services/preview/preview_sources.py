"""What a preview is handed by the modules whose data it draws.

A preview draws a picture with the league's own values where a league has them, and invents the
rest. What another module owns is not image's to fetch: image declares here what it asks, and the
module implements it, handed to image by the builder as `bot.preview_sources`
(docs/design/architecture.md, "How modules and core fit together"). A method hands back a worked
answer, never a row or a service of the module's: image does no arithmetic over what a module
decides. It may read the points of the cases a module hands it, to choose among them and to set a
limit it fabricates, but every cell and total it draws is the module's own scoring.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Collection, Mapping, Protocol, Sequence

from leaguebot.image.models.results_drawing import ResultsDrawing
from leaguebot.image.models.standings_drawing import RoundHeading, StandingsDrawing


class SampleSession(Protocol):
    """A session a round is run over, as the module that owns the sessions names it."""

    @property
    def value(self) -> str: ...

    @property
    def is_qualifying(self) -> bool: ...


class SampleCheckIn(Protocol):
    """One way a driver's round can go for attendance, as the module that owns the rule names it."""

    @property
    def key(self) -> str: ...

    @property
    def points(self) -> int: ...

    @property
    def pardoned(self) -> bool: ...

    @property
    def distributed(self) -> bool: ...


class PreviewSources(Protocol):
    """What the previews ask of the modules that own what they draw."""

    async def check_in_deadline(self, scheduled_at: datetime) -> datetime:
        """The moment the check-in of a round run at *scheduled_at* locks, as the league has
        configured it: the stored deadline's hours before the round, else the module's own
        default, whether or not the module is on."""
        ...

    def attendance_sheet_order(
        self,
        totals: Mapping[int, int],
        seats: Mapping[int, tuple[int, str]],
        names: Mapping[int, str],
    ) -> list[int]:
        """The keys of *totals* in the order the attendance sheet lists its rows: most points
        first, drivers level on points by team, then by name, as the module's textual sheet after
        a round lists them. *seats* maps a driver to ``(team rank, team name)``, rank 0 a named
        team and 1 the reserve team; a driver absent from it holds no seat. *names* is by the
        same keys."""
        ...

    def attendance_sanctions_judged_at(
        self, round_number: int, live_round_numbers: Collection[int]
    ) -> bool:
        """Whether the attendance module sanctions anyone after the round numbered
        *round_number*, *live_round_numbers* being the numbers of the division's rounds not
        cancelled: never at the division's last round, nor after a cancelled one."""
        ...

    def attendance_sanctions(
        self,
        totals: Mapping[int, int],
        reserves: Collection[int],
        *,
        autoreserve_threshold: int | None,
        autosack_threshold: int | None,
        round_number: int,
        live_round_numbers: Collection[int],
    ) -> dict[int, str]:
        """The sanction the attendance module's rule owes each driver of *totals* (their totals
        as at the round numbered *round_number*), by key: ``"AUTOSACK"`` or ``"AUTORESERVE"``.
        A driver owed none is absent, and so is every driver where that round sanctions nobody
        (`attendance_sanctions_judged_at`). *reserves* are the keys of the Reserve team's
        drivers."""
        ...

    async def attendance_cases(self) -> Sequence[SampleCheckIn]:
        """The ways a driver's round can go, each with the points the attendance module's rule
        gives it at the penalties the league configured, whether or not the module is on, or at
        the module's defaults where the league's penalties let no full-time round confer a point
        (so that every mark can be drawn)."""
        ...

    async def attendance_scored(
        self, chosen: Mapping[int, Mapping[int, str]]
    ) -> dict[int, tuple[dict[int, int], dict[int, int]]]:
        """Each driver's chosen cases scored by the attendance module's rule: *chosen* maps a
        driver's key to ``{round ordinal: case key}``, and the answer to ``(points per ordinal,
        running total per ordinal)``, folded in ordinal order. An ordinal not chosen holds no
        record."""
        ...

    def sample_sessions(self, round_format: str) -> Sequence[SampleSession]:
        """The sessions a round of *round_format* is run over for results, in the order they
        are run."""
        ...

    def tyre_compounds(self) -> Sequence[str]:
        """The tyre compounds a qualifying result may record."""
        ...

    def qualifying_row(
        self,
        *,
        position: int,
        driver_user_id: int,
        team_instance_id: int,
        outcome: str,
        tyre: str | None,
        best_lap: str | None,
    ) -> Any:
        """One row of a sample qualifying classification, as the module records one, not yet
        scored: see ``score_rows``."""
        ...

    def race_row(
        self,
        *,
        position: int,
        driver_user_id: int,
        team_instance_id: int,
        outcome: str,
        total_time_ms: int | None,
        laps_behind: int | None,
        ingame_time_penalties_ms: int,
        fastest_lap: str | None,
    ) -> Any:
        """One row of a sample race classification, as the module records one, not yet
        scored: see ``score_rows``.

        *total_time_ms* is the time the game reports, its in-game penalty already added, or
        None where the game reports none; the module stores the row from it as it stores a
        submitted one.
        """
        ...

    def score_rows(
        self,
        rows: Sequence[Any],
        *,
        is_qualifying: bool,
        points_map: Mapping[int, int],
        fastest_lap_points: int | None,
    ) -> list[Any]:
        """The sample classification *rows* with the points the module would award them.

        The module scores them by its own rule over a made-up configuration: *points_map* pays
        each finishing position and *fastest_lap_points* the fastest lap's bonus (none where
        None, and none in a qualifying), with no limit on the position that earns it.
        """
        ...

    def results_drawing(
        self,
        *,
        session: SampleSession,
        is_sprint: bool,
        result_status: str | None,
        division_name: str,
        round_number: str | int,
        race_name: str,
        driver_rows: Sequence[Any],
        driver_names: Mapping[int, str],
        team_names: Mapping[int, str],
        team_keys: Mapping[int, str],
        nationalities: Mapping[int, str | None],
        division_tier: str | int | None,
        season_number: str | int | None,
        fastest_lap_colour: str | None,
        nationality_collected: bool,
    ) -> ResultsDrawing:
        """What a session's results graphic draws, composed as a posting composes it from the
        sample classification, as scored by ``score_rows``, and the names handed in; the points
        each driver's cell shows are the module's to derive from the rows."""
        ...

    def standings_drawings(
        self,
        *,
        drivers: Sequence[Any],
        racing_teams: Sequence[Any],
        reserve_team_names: Collection[str],
        names: Mapping[int, str],
        flags: Mapping[int, str | None],
        team_key_of: Mapping[str, int],
        reserve_driver: Any,
        unseated: int | None,
        driver_points: Mapping[int, int],
        team_points: Mapping[int, int],
        round_session_results: Mapping[int, Mapping[str, Sequence[Any]]],
        rounds: Sequence[RoundHeading],
        previous_positions: Callable[..., dict[int, int]],
        shared: Mapping[str, Any],
    ) -> tuple[StandingsDrawing, StandingsDrawing]:
        """Both championships' graphics as they would stand over the sample totals and grid,
        ordered, gapped and moved by the module's own rules: the drivers', then the
        constructors'. *unseated* is the driver key drawn holding no seat, or none. *rounds*
        heads the grid and *shared* carries what both drawings share: the division's and the
        round's names, the status, the tier and season, the race and whether nationality is
        collected. *previous_positions* names a fictitious reference round for the movements,
        given the keys in standing order and the keys new to the classification."""
        ...

    def sanction_text(self, penalty_type: str | None, time_seconds: int | None) -> str:
        """A sanction as the announcement words it, from the record's own two fields."""
        ...
