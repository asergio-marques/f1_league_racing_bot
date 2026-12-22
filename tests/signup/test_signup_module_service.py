"""Unit tests for SignupModuleService — T031."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from leaguebot.framework.db.database import get_connection

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


async def _add_slot(db_path, day_of_week, time_hhmm):
    """Add the slot at *day_of_week* and *time_hhmm*, as `/signup time-slot add` leaves the table."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO signup_availability_slots (day_of_week, time_hhmm) VALUES (?, ?)",
            (day_of_week, time_hhmm),
        )
        await db.commit()


async def _remove_slot(db_path, rank):
    """Remove the slot at chronological *rank* (from 1), as `/signup time-slot remove` leaves
    the table."""
    async with get_connection(db_path) as db:
        rows = await (await db.execute(
            "SELECT id FROM signup_availability_slots ORDER BY day_of_week, time_hhmm"
        )).fetchall()
        await db.execute("DELETE FROM signup_availability_slots WHERE id = ?", (rows[rank - 1][0],))
        await db.commit()


async def _delete_wizard(svc, db_path, discord_user_id):
    """Delete the driver's wizard in a save of the test's own, as the channel's deletion does."""
    async with get_connection(db_path) as db:
        await svc.delete_wizard_on(db, discord_user_id)
        await db.commit()


async def _save_record(svc, db_path, record):
    """Save *record* in a save of the test's own, as the submission's record does; gives its id."""
    async with get_connection(db_path) as db:
        record_id = await svc.save_record_on(db, record, now=NOW)
        await db.commit()
    return record_id


async def _save_wizard(svc, db_path, wizard):
    """Save *wizard* in a save of the test's own, as a signup job's record does."""
    async with get_connection(db_path) as db:
        await svc.save_wizard_on(db, wizard)
        await db.commit()


#: The window is opened and closed only inside a save the caller holds (#439, slice 6b, C66, C68).

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
async def db_path(tmp_path):
    """The real schema, migrated. It was once built by hand here, and drifted from the
    migrations the moment signups came to belong to a season (issue #220)."""
    from leaguebot.framework.db.database import get_connection, run_migrations

    path = str(tmp_path / "signup_test.db")
    await run_migrations(path)
    async with get_connection(path) as db:
        await db.execute(
            "INSERT INTO server_configs (server_id, manager_role_id, "
            "interaction_channel_id, log_channel_id) VALUES (1, 0, 0, 0)"
        )
        await db.commit()
    return path


# ---------------------------------------------------------------------------
# Slot tests
# ---------------------------------------------------------------------------


class TestSlotIdFormat:
    """The durable slot identity is "Mon_19_00" — see AvailabilitySlot's docstring."""

    def test_slot_id_format(self):
        from leaguebot.signup.models.signup_module import AvailabilitySlot
        assert AvailabilitySlot.make_slot_id(1, "19:00") == "Mon_19_00"
        assert AvailabilitySlot.make_slot_id(5, "21:30") == "Fri_21_30"
        assert AvailabilitySlot.make_slot_id(7, "09:05") == "Sun_09_05"

    def test_slot_id_covers_every_weekday(self):
        from leaguebot.signup.models.signup_module import AvailabilitySlot
        assert [AvailabilitySlot.make_slot_id(d, "12:00") for d in range(1, 8)] == [
            "Mon_12_00", "Tue_12_00", "Wed_12_00", "Thu_12_00",
            "Fri_12_00", "Sat_12_00", "Sun_12_00",
        ]

    async def test_get_slots_populates_slot_id(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        await _add_slot(db_path, 5, "21:00")
        slots = await svc.get_slots()
        assert slots[0].slot_id == "Fri_21_00"


class TestChronologicalRanking:
    async def test_slots_ordered_by_day_then_time(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        # Add out of order
        await _add_slot(db_path, 3, "19:00")   # Wed 19:00
        await _add_slot(db_path, 1, "20:00")   # Mon 20:00
        await _add_slot(db_path, 1, "14:30")   # Mon 14:30
        slots = await svc.get_slots()
        assert len(slots) == 3
        # Ordered chronologically regardless of insertion order
        assert slots[0].day_of_week == 1 and slots[0].time_hhmm == "14:30"
        assert slots[1].day_of_week == 1 and slots[1].time_hhmm == "20:00"
        assert slots[2].day_of_week == 3
        # Sequence IDs must reflect chronological order
        assert [s.slot_sequence_id for s in slots] == [1, 2, 3]

    async def test_slot_ids_chronological_when_added_out_of_order(self, db_path):
        """Wednesday added first, then Monday → Monday gets #1, Wednesday gets #2."""
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        await _add_slot(db_path, 3, "18:00")   # Wed 18:00 added first
        await _add_slot(db_path, 1, "17:00")   # Mon 17:00 added second
        slots = await svc.get_slots()
        assert slots[0].day_of_week == 1 and slots[0].slot_sequence_id == 1
        assert slots[1].day_of_week == 3 and slots[1].slot_sequence_id == 2

    async def test_display_ordinals_recomputed_after_remove(self, db_path):
        """Display ordinals are always 1..N chronologically, so a removal renumbers them.

        That is intended: the ordinal is a display convenience, recomputed on read. What
        must not move with it is a driver's recorded availability — see
        ``TestDurableSlotIdentity``.
        """
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        await _add_slot(db_path, 1, "14:30")   # Mon 14:30 → seq 1
        await _add_slot(db_path, 1, "20:00")   # Mon 20:00 → seq 2
        await _add_slot(db_path, 3, "19:00")   # Wed 19:00 → seq 3
        # Remove seq_id 2 (Mon 20:00); remaining: Mon 14:30, Wed 19:00
        await _remove_slot(db_path, 2)
        # Add Fri 18:00; new chronological order: Mon 14:30(1), Wed 19:00(2), Fri 18:00(3)
        await _add_slot(db_path, 5, "18:00")
        slots = await svc.get_slots()
        assert len(slots) == 3
        assert slots[0].day_of_week == 1 and slots[0].time_hhmm == "14:30" and slots[0].slot_sequence_id == 1
        assert slots[1].day_of_week == 3 and slots[1].time_hhmm == "19:00" and slots[1].slot_sequence_id == 2
        assert slots[2].day_of_week == 5 and slots[2].time_hhmm == "18:00" and slots[2].slot_sequence_id == 3


class TestDurableSlotIdentity:
    """Issue #126: changing the slot list must not change what a driver said.

    The ordinals shift — that is what ``test_display_ordinals_recomputed_after_remove``
    pins — but the identity a driver's answer is stored against must not.
    """

    async def _friday_league(self, db_path):
        """Mon 19:00 (#1), Wed 20:00 (#2), Fri 21:00 (#3) — the issue's worked example."""
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        await _add_slot(db_path, 1, "19:00")
        await _add_slot(db_path, 3, "20:00")
        await _add_slot(db_path, 5, "21:00")
        return svc

    async def test_removing_a_slot_does_not_change_other_slot_ids(self, db_path):
        """A driver picks Friday (#3). Monday is removed. They are still on Friday."""
        svc = await self._friday_league(db_path)
        slots = await svc.get_slots()
        chosen = next(s for s in slots if s.slot_sequence_id == 3).slot_id
        assert chosen == "Fri_21_00"

        await _remove_slot(db_path, 1)   # remove Mon 19:00

        remaining = await svc.get_slots()
        # Friday's display ordinal has moved from 3 to 2 …
        assert [s.slot_sequence_id for s in remaining] == [1, 2]
        # … but the answer still names the same time, and still matches a live slot.
        assert chosen in {s.slot_id for s in remaining}
        assert next(s for s in remaining if s.slot_id == chosen).display_label == (
            "Friday 21:00 UTC"
        )

    async def test_adding_an_earlier_slot_does_not_shift_stored_answers(self, db_path):
        """Inserting a slot before the one a driver chose must not move their answer."""
        svc = await self._friday_league(db_path)
        chosen = next(
            s for s in await svc.get_slots() if s.slot_sequence_id == 3
        ).slot_id

        await _add_slot(db_path, 1, "08:00")   # a new Monday morning slot, earliest of all

        after = await svc.get_slots()
        assert [s.slot_sequence_id for s in after] == [1, 2, 3, 4]
        # Friday is now #4, yet the stored answer resolves to Friday as before.
        assert next(s for s in after if s.slot_id == chosen).time_hhmm == "21:00"
        assert next(s for s in after if s.slot_id == chosen).slot_sequence_id == 4

    async def test_a_re_added_slot_recovers_its_own_answers(self, db_path):
        """Remove a slot and put it back: answers naming it mean the same time again."""
        svc = await self._friday_league(db_path)
        await _remove_slot(db_path, 2)   # remove Wed 20:00
        assert "Wed_20_00" not in {s.slot_id for s in await svc.get_slots()}

        await _add_slot(db_path, 3, "20:00")
        assert "Wed_20_00" in {s.slot_id for s in await svc.get_slots()}


class TestSnapshotStoresTheDurableIdentity:
    """A frozen wizard snapshot stores each slot by identity, not by position.

    The order is rebuilt from the frozen copy's own chronological order, so the menu lists
    the slots as the league's list does, and no number is stored anywhere — which is what
    issue #126 was.
    """

    async def _saved_snapshot(self, db_path, slots):
        from leaguebot.signup.models.signup_module import (
            ConfigSnapshot, SignupWizardRecord, WizardState,
        )
        from leaguebot.signup.services.signup_module_service import SignupModuleService

        svc = SignupModuleService(db_path)
        await _save_wizard(svc, db_path, SignupWizardRecord(
            id=0, discord_user_id="snap",
            wizard_state=WizardState.COLLECTING_AVAILABILITY,
            signup_channel_id=888,
            config_snapshot=ConfigSnapshot(
                nationality_required=False,
                time_type="TIME_TRIAL",
                time_image_required=False,
                selected_track_ids=[],
                slots=slots,
            ),
            draft_answers={},
            current_lap_track_index=0,
            last_activity_at="2026-01-01T00:00:00",
        ))
        return svc

    async def test_no_display_ordinal_is_persisted(self, db_path):
        import json

        from leaguebot.framework.db.database import get_connection
        from leaguebot.signup.services.signup_module_service import SignupModuleService

        svc = SignupModuleService(db_path)
        for day, time_hhmm in ((1, "19:00"), (3, "20:00"), (5, "21:00")):
            await _add_slot(db_path, day, time_hhmm)
        await self._saved_snapshot(db_path, await svc.get_slots())

        async with get_connection(db_path) as db:
            cursor = await db.execute(
                "SELECT config_snapshot_json FROM signup_wizard_records "
                "WHERE discord_user_id = 'snap'"
            )
            stored = json.loads((await cursor.fetchone())[0])
        assert [s["slot_id"] for s in stored["slots"]] == [
            "Mon_19_00", "Wed_20_00", "Fri_21_00",
        ]
        assert all("slot_sequence_id" not in s for s in stored["slots"])

    async def test_display_ordinals_rebuilt_on_read(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService

        svc = SignupModuleService(db_path)
        for day, time_hhmm in ((1, "19:00"), (3, "20:00"), (5, "21:00")):
            await _add_slot(db_path, day, time_hhmm)
        await self._saved_snapshot(db_path, await svc.get_slots())

        snap = (await svc.get_wizard("snap")).config_snapshot
        assert [s.slot_sequence_id for s in snap.slots] == [1, 2, 3]
        assert [s.slot_id for s in snap.slots] == [
            "Mon_19_00", "Wed_20_00", "Fri_21_00",
        ]

    async def test_ordinals_rebuilt_chronologically_however_stored(self, db_path):
        """The order in the stored JSON must not decide the order the slots are read in: they
        come back chronologically, numbered from 1."""
        from leaguebot.signup.services.signup_module_service import SignupModuleService

        svc = SignupModuleService(db_path)
        for day, time_hhmm in ((1, "19:00"), (3, "20:00"), (5, "21:00")):
            await _add_slot(db_path, day, time_hhmm)
        scrambled = list(reversed(await svc.get_slots()))
        await self._saved_snapshot(db_path, scrambled)

        snap = (await svc.get_wizard("snap")).config_snapshot
        assert [(s.slot_sequence_id, s.slot_id) for s in snap.slots] == [
            (1, "Mon_19_00"), (2, "Wed_20_00"), (3, "Fri_21_00"),
        ]

    async def test_a_snapshot_written_before_durable_ids_still_reads(self, db_path):
        """An in-flight wizard from before this change carries no slot_id — derive it."""
        import json

        from leaguebot.framework.db.database import get_connection
        from leaguebot.signup.services.signup_module_service import SignupModuleService

        legacy = {
            "nationality_required": False,
            "time_type": "TIME_TRIAL",
            "time_image_required": False,
            "selected_track_ids": [],
            "team_names": [],
            "slots": [
                {"id": 1, "slot_sequence_id": 1,
                 "day_of_week": 1, "time_hhmm": "19:00"},
                {"id": 2, "slot_sequence_id": 2,
                 "day_of_week": 5, "time_hhmm": "21:00"},
            ],
        }
        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO signup_wizard_records (created_at, discord_user_id, "
                "wizard_state, signup_channel_id, config_snapshot_json, "
                "draft_answers_json, current_lap_track_index, last_activity_at) "
                "VALUES ('2026-01-01T00:00:00+00:00', 'legacy', 'COLLECTING_AVAILABILITY', 888, ?, '{}', 0, "
                "'2026-01-01T00:00:00')",
                (json.dumps(legacy),),
            )
            await db.commit()

        snap = (await SignupModuleService(db_path).get_wizard("legacy")).config_snapshot
        assert [(s.slot_sequence_id, s.slot_id) for s in snap.slots] == [
            (1, "Mon_19_00"), (2, "Fri_21_00"),
        ]


class TestWindowState:
    async def _make_config(self, db_path):
        """Helper: insert a signup_module_config row for server 1, in a save of the test's own."""
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        async with get_connection(db_path) as db:
            await db.execute(
                "INSERT INTO signup_module_config (id, signup_channel_id, signups_open)"
                " VALUES (1, 100, 0)"
            )
            await db.commit()
        return SignupModuleService(db_path)

    async def test_default_window_closed(self, db_path):
        svc = await self._make_config(db_path)
        assert await svc.get_window_state() is False

    async def test_set_open_then_closed(self, db_path):
        svc = await self._make_config(db_path)
        # Opened and closed in saves of the caller's, as the jobs do (#439, slice 6b, C66, C68).
        async with get_connection(db_path) as db:
            await svc.set_window_open_on(
                db, button_message_id=999, selected_tracks=["01", "03"], now=NOW
            )
            await db.commit()
        assert await svc.get_window_state() is True
        cfg = await svc.get_config()
        assert cfg.signup_button_message_id == 999
        assert cfg.selected_tracks == ["01", "03"]

        async with get_connection(db_path) as db:
            await svc.set_window_closed_on(db, now=NOW)
            await db.commit()
        assert await svc.get_window_state() is False
        cfg2 = await svc.get_config()
        assert cfg2.signup_button_message_id is None


# ---------------------------------------------------------------------------
# T053 — SignupRecord CRUD
# ---------------------------------------------------------------------------


def _make_record(user_id: str = "u1") -> "SignupRecord":
    from leaguebot.signup.models.signup_module import SignupRecord
    return SignupRecord(
        id=0,
        discord_user_id=user_id,
        discord_username="TestUser",
        server_display_name="Test User",
        nationality="gb",
        platform="Steam",
        platform_id="SteamUser",
        availability_slot_ids=[1, 2],
        driver_type="REALISTIC",
        preferred_teams=["Ferrari"],
        preferred_teammate="partner1",
        lap_times={"01": "1:23.456"},
        notes="none",
    )


class TestSignupRecordCRUD:
    """T053: SignupRecord save/get/clear lifecycle."""

    async def test_save_and_get_roundtrip(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        rec = _make_record()
        await _save_record(svc, db_path, rec)
        fetched = await svc.get_record("u1")
        assert fetched is not None
        assert fetched.discord_username == "TestUser"
        assert fetched.platform == "Steam"
        assert fetched.availability_slot_ids == [1, 2]
        assert fetched.lap_times == {"01": "1:23.456"}

    async def test_get_missing_returns_none(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        assert await svc.get_record("ghost") is None

    async def test_a_second_signup_is_kept_beside_the_first(self, db_path):
        """Records are never overwritten (issue #220): the latest is what a review reads."""
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        await _save_record(svc, db_path, _make_record())
        second = _make_record()
        second.platform = "PSN"
        await _save_record(svc, db_path, second)

        fetched = await svc.get_record("u1")
        assert fetched is not None
        assert fetched.platform == "PSN"
        from leaguebot.framework.db.database import get_connection
        async with get_connection(db_path) as db:
            cursor = await db.execute(
                "SELECT COUNT(*) AS n FROM signup_records WHERE discord_user_id = 'u1'"
            )
            assert (await cursor.fetchone())["n"] == 2

    async def test_saving_a_stored_record_updates_it_in_place(self, db_path):
        """A correction amends the signup it was asked of."""
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        record_id = await _save_record(svc, db_path, _make_record())
        stored = await svc.get_record("u1")
        stored.platform = "PSN"

        assert await _save_record(svc, db_path, stored) == record_id
        fetched = await svc.get_record("u1")
        assert fetched.id == record_id
        assert fetched.platform == "PSN"


# ---------------------------------------------------------------------------
# T053 — SignupWizardRecord CRUD
# ---------------------------------------------------------------------------


def _make_wizard(user_id: str = "w1") -> "SignupWizardRecord":
    from leaguebot.signup.models.signup_module import SignupWizardRecord, WizardState
    return SignupWizardRecord(
        id=0,
        discord_user_id=user_id,
        wizard_state=WizardState.COLLECTING_NATIONALITY,
        signup_channel_id=777,
        config_snapshot=None,
        draft_answers={"nationality": "gb"},
        current_lap_track_index=0,
        last_activity_at="2025-01-01T00:00:00",
    )


class TestSignupWizardRecordCRUD:
    """T053: SignupWizardRecord save/get/delete/get_by_channel lifecycle."""

    async def test_save_and_get_roundtrip(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        from leaguebot.signup.models.signup_module import WizardState
        svc = SignupModuleService(db_path)
        wizard = _make_wizard()
        await _save_wizard(svc, db_path, wizard)
        fetched = await svc.get_wizard("w1")
        assert fetched is not None
        assert fetched.wizard_state == WizardState.COLLECTING_NATIONALITY
        assert fetched.draft_answers == {"nationality": "gb"}
        assert fetched.signup_channel_id == 777

    async def test_get_missing_returns_none(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        assert await svc.get_wizard("ghost") is None

    async def test_get_by_channel(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        await _save_wizard(svc, db_path, _make_wizard())
        fetched = await svc.get_wizard_by_channel(777)
        assert fetched is not None
        assert fetched.discord_user_id == "w1"

    async def test_get_by_channel_wrong_channel_returns_none(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        await _save_wizard(svc, db_path, _make_wizard())
        assert await svc.get_wizard_by_channel(9999) is None

    async def test_delete_wizard(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        svc = SignupModuleService(db_path)
        await _save_wizard(svc, db_path, _make_wizard())
        await _delete_wizard(svc, db_path, "w1")
        assert await svc.get_wizard("w1") is None

    async def test_get_all_active_wizards_excludes_unengaged(self, db_path):
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        from leaguebot.signup.models.signup_module import SignupWizardRecord, WizardState
        svc = SignupModuleService(db_path)
        await _save_wizard(svc, db_path, _make_wizard(user_id="active1"))
        inactive = SignupWizardRecord(
            id=0, discord_user_id="inactive1",
            wizard_state=WizardState.UNENGAGED,
            signup_channel_id=None, config_snapshot=None,
            draft_answers={}, current_lap_track_index=0,
            last_activity_at="2025-01-01T00:00:00",
        )
        await _save_wizard(svc, db_path, inactive)
        active = await svc.get_all_active_wizards()
        ids = [w.discord_user_id for w in active]
        assert "active1" in ids
        assert "inactive1" not in ids


# ---------------------------------------------------------------------------
# T053 — ConfigSnapshot isolation
# ---------------------------------------------------------------------------


class TestConfigSnapshotIsolation:
    """T053: config_snapshot in wizard is independent of live config."""

    async def test_snapshot_isolated_from_config_changes(self, db_path):
        """Changing live settings does not affect an already-saved snapshot."""
        from leaguebot.signup.services.signup_module_service import SignupModuleService
        from leaguebot.signup.models.signup_module import (
            SignupModuleSettings, ConfigSnapshot, AvailabilitySlot,
            WizardState, SignupWizardRecord,
        )
        svc = SignupModuleService(db_path)
        # Add a slot and capture a snapshot with nationality_required=True
        await _add_slot(db_path, 1, "20:00")
        slot = (await svc.get_slots())[0]
        snapshot = ConfigSnapshot(
            nationality_required=True,
            time_type="TIME_TRIAL",
            time_image_required=True,
            selected_track_ids=["01", "02"],
            slots=[slot],
        )
        wizard = SignupWizardRecord(
            id=0, discord_user_id="snap1",
            wizard_state=WizardState.COLLECTING_NATIONALITY,
            signup_channel_id=888,
            config_snapshot=snapshot,
            draft_answers={},
            current_lap_track_index=0,
            last_activity_at="2025-01-01T00:00:00",
        )
        await _save_wizard(svc, db_path, wizard)
        # The snapshot is serialised to JSON — live config no longer influences it.
        fetched = await svc.get_wizard("snap1")
        assert fetched is not None
        snap = fetched.config_snapshot
        assert snap is not None
        assert snap.nationality_required is True
        assert snap.selected_track_ids == ["01", "02"]
        assert len(snap.slots) == 1
        assert snap.slots[0].day_of_week == 1



# ---------------------------------------------------------------------------
# A signup's end (#439, slice 5)
# ---------------------------------------------------------------------------


async def _wizard_row(db_path, user_id: str) -> dict:
    from leaguebot.framework.db.database import get_connection

    async with get_connection(db_path) as db:
        cursor = await db.execute(
            "SELECT wizard_state, signup_channel_id "
            "FROM signup_wizard_records WHERE discord_user_id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()
    assert row is not None, user_id
    return dict(row)


async def test_ending_a_wizard_on_the_save_handed_commits_nothing_and_keeps_its_channel(db_path):
    """`end_wizard_on` writes on the connection it is handed and commits nothing: rolled back,
    the wizard is as it was. Committed by the caller, the wizard is unengaged and keeps its
    signup channel, which the hold and the channel's deletion still read. A driver with no wizard
    is nothing to end."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.signup.services.signup_module_service import SignupModuleService

    svc = SignupModuleService(db_path)
    await _save_wizard(svc, db_path, _make_wizard())

    async with get_connection(db_path) as db:
        await svc.end_wizard_on(db, "w1")
        await db.rollback()
    assert await _wizard_row(db_path, "w1") == {
        "wizard_state": "COLLECTING_NATIONALITY", "signup_channel_id": 777,
    }

    async with get_connection(db_path) as db:
        await svc.end_wizard_on(db, "w1")
        await svc.end_wizard_on(db, "ghost")
        await db.commit()
    assert await _wizard_row(db_path, "w1") == {
        "wizard_state": "UNENGAGED", "signup_channel_id": 777,
    }
    assert await svc.get_wizard("ghost") is None


@pytest.mark.xfail(strict=True, reason="#884: the correction choices' message is not recorded")
async def test_a_signup_taking_the_wizard_row_over_in_a_new_channel_clears_its_review_panel_id(
    db_path,
):
    """Driver w1's wizard row, in signup channel 777, records review panel message 9001, and
    correction choices posted at noon as message 9002. Saved again in channel 777, as a
    correction going on does, it still records all three. Saved for a new signup in channel 778,
    it records none of them: no panel or choices of the old channel can be pressed as the new
    signup's latest."""
    from dataclasses import replace

    from leaguebot.framework.db.database import get_connection
    from leaguebot.signup.services.signup_module_service import SignupModuleService

    svc = SignupModuleService(db_path)
    wizard = _make_wizard()
    await _save_wizard(svc, db_path, wizard)
    async with get_connection(db_path) as db:
        await svc.set_review_panel_on(db, "w1", 9001)
        await svc.set_correction_choices_on(db, "w1", "2026-12-01T12:00:00+00:00", 9002)
        await db.commit()

    await _save_wizard(svc, db_path, replace(wizard, draft_answers={"nationality": "fr"}))
    assert await svc.get_review_panel_message_id("w1") == 9001
    kept = await svc.get_wizard("w1")
    assert (kept.correction_offered_at, kept.correction_choices_message_id) == (
        "2026-12-01T12:00:00+00:00", 9002
    )

    await _save_wizard(svc, db_path, replace(wizard, signup_channel_id=778))
    assert await svc.get_review_panel_message_id("w1") is None
    cleared = await svc.get_wizard("w1")
    assert (cleared.correction_offered_at, cleared.correction_choices_message_id) == (None, None)


async def test_the_drivers_mid_signup_are_listed_oldest_first_with_the_channel_they_have(db_path):
    """Four drivers: 1 pending completion with a channel, 2 awaiting admin approval with no wizard,
    3 assigned (not mid-signup) and 4 pending completion whose wizard has no channel. Asked for
    the two mid-signup states, the service gives drivers 1, 2 and 4 in profile order, each with
    their state and channel (None where they have none); asked for no state, it gives nothing."""
    from leaguebot.framework.db.database import get_connection
    from leaguebot.core.models.driver_profile import DriverState
    from leaguebot.signup.services.signup_module_service import SignupModuleService

    pending = DriverState.PENDING_SIGNUP_COMPLETION
    review = DriverState.PENDING_ADMIN_APPROVAL
    async with get_connection(db_path) as db:
        await db.executemany(
            "INSERT INTO driver_profiles (discord_user_id, current_state) VALUES (?, ?)",
            [("1", pending.value), ("2", review.value), ("3", DriverState.ASSIGNED.value),
             ("4", pending.value)],
        )
        await db.executemany(
            "INSERT INTO signup_wizard_records (created_at, last_activity_at, discord_user_id, signup_channel_id) VALUES ('2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', ?, ?)",
            [("1", 501), ("3", 503), ("4", None)],
        )
        await db.commit()
    svc = SignupModuleService(db_path)

    assert await svc.drivers_mid_signup({pending, review}) == [
        ("1", pending, 501), ("2", review, None), ("4", pending, None),
    ]
    assert await svc.drivers_mid_signup(set()) == []


async def test_a_driver_with_no_account_has_no_signup(db_path):
    """A signup on the books, asked for a driver with no account: there is no signup to give."""
    from leaguebot.signup.services.signup_module_service import (
        SignupModuleService,
        driver_signup_on,
    )

    await _save_record(SignupModuleService(db_path), db_path, _make_record("u1"))
    async with get_connection(db_path) as db:
        assert await driver_signup_on(db, []) is None


async def _seed_signed_up(db_path) -> None:
    """Two seasons, the first completed and the second in setup, and what each account left with
    signup: 101 an approved signup to the second season, 102 a signup to it that was rejected,
    103 an approved signup to the first season only, 104 a wizard begun and abandoned, which left
    no signup, and 105 nothing."""
    async with get_connection(db_path) as db:
        await db.execute(
            "INSERT INTO seasons (id, start_date, status) VALUES (1, '2025-01-01', 'COMPLETED'), "
            "(2, '2026-01-01', 'SETUP')"
        )
        for season_id, account, approved in ((2, "101", 1), (2, "102", 0), (1, "103", 1)):
            await db.execute(
                "INSERT INTO signup_records (season_id, discord_user_id, created_at, approved) "
                "VALUES (?, ?, '2025-12-01T00:00:00', ?)",
                (season_id, account, approved),
            )
        await db.execute(
            "INSERT INTO signup_wizard_records (discord_user_id, wizard_state, last_activity_at, "
            "created_at) VALUES ('104', 'COLLECTING_NATIONALITY', '2025-12-01T00:00:00', "
            "'2025-12-01T00:00:00')"
        )
        await db.commit()


@pytest.mark.parametrize("module_on", [True, False], ids=["signup on", "signup off"])
async def test_an_account_has_signed_up_where_it_holds_any_signup(db_path, module_on):
    """Accounts 101 to 105 as `_seed_signed_up` leaves them, with signup switched on or off. Asked
    on a connection which of them has signed up, signup answers 101 (approved), 102 (rejected)
    and 103 (an earlier season's): any signup record kept counts, whatever its season or verdict.
    104, who abandoned a wizard, and 105 have not. The answer is the same with the module off."""
    from leaguebot.signup.services.signup_module_service import signed_up_on
    from tests.support.season_league import set_module_flag

    await _seed_signed_up(db_path)
    await set_module_flag(db_path, "signup", module_on)
    async with get_connection(db_path) as db:
        answer = await signed_up_on(db, ["101", "102", "103", "104", "105"])

    assert set(answer) == {"101", "102", "103"}


async def test_the_builder_signs_signup_up_to_say_who_has_signed_up(tmp_path):
    """The bot as the builder makes it, `season_league`'s season in Placements under test mode.
    Account 9000000000000000001 holds a rejected signup record and 9000000000000000002 holds
    none; no driver profile holds either. Asked through the bot's own `signed_up_read` hook on a connection,
    signup alone answers, naming 9000000000000000001 and not 9000000000000000002."""
    from tests.support.season_league import season_league

    league = await season_league(tmp_path, test_mode=True)
    await league.write(
        "INSERT INTO signup_records (discord_user_id, created_at, approved) "
        "VALUES ('9000000000000000001', '2025-12-01T00:00:00', 0)"
    )
    async with get_connection(league.db_path) as db:
        answers = await league.bot.signed_up_read.call(
            db, ["9000000000000000001", "9000000000000000002"]
        )

    assert [set(answer) for answer in answers] == [{"9000000000000000001"}]
