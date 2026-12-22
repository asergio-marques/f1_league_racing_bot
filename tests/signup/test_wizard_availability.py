"""Unit tests for the availability step of the signup wizard — issue #126.

A driver picks their time slots from one menu that lists each by its day and time (#863). What is
kept is each slot's lasting id, never its number in the list, which shifts whenever the slot list
changes, and nothing a driver reads ever shows the stored form.

A pick is judged by `judge_button`, pure: it gives the answers to save, or the refusal and the
step its line names, and saves and posts nothing itself; `signup.answer`'s jobs save and post what
it gives. A typed answer is refused by `judge_answer`, a slot's number included.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest


def _slots():
    """Mon 19:00 (#1), Wed 20:00 (#2), Fri 21:00 (#3) — the issue's worked example."""
    from leaguebot.signup.models.signup_module import AvailabilitySlot

    return [
        AvailabilitySlot(
            id=surrogate,
            slot_id=AvailabilitySlot.make_slot_id(day, time_hhmm),
            slot_sequence_id=ordinal,
            day_of_week=day,
            time_hhmm=time_hhmm,
            display_label=AvailabilitySlot.make_label(day, time_hhmm),
        )
        for surrogate, ordinal, day, time_hhmm in (
            (41, 1, 1, "19:00"),
            (42, 2, 3, "20:00"),
            (43, 3, 5, "21:00"),
        )
    ]


@pytest.fixture
def wizard():
    """A driver's wizard asking for their availability, the three slots above frozen into it,
    nothing answered yet."""
    from leaguebot.signup.models.signup_module import ConfigSnapshot, SignupWizardRecord, WizardState

    return SignupWizardRecord(
        id=1,
        discord_user_id="7",
        wizard_state=WizardState.COLLECTING_AVAILABILITY,
        signup_channel_id=99,
        config_snapshot=ConfigSnapshot(
            nationality_required=False,
            time_type="TIME_TRIAL",
            time_image_required=False,
            selected_track_ids=[],
            slots=_slots(),
        ),
        draft_answers={},
        current_lap_track_index=0,
        last_activity_at=None,
    )


def _judge(wizard, *slot_ids: str):
    """Judge the driver closing the menu with the slots *slot_ids* ticked, in that order."""
    from leaguebot.signup.services.wizard_answers import judge_button

    return judge_button(wizard, "availability", list(slot_ids))


# ---------------------------------------------------------------------------
# Judging the pick
# ---------------------------------------------------------------------------


class TestAvailabilityConversion:
    def test_no_display_ordinal_is_ever_stored(self, wizard):
        """The stored answer must not be the position — that is the whole defect. The driver picks
        Friday alone, the third slot of the list: its lasting id is what is kept."""
        from leaguebot.signup.services.wizard_answers import Accepted

        judged = _judge(wizard, "Fri_21_00")
        assert isinstance(judged, Accepted)
        assert judged.answers["availability_slot_ids"] == ["Fri_21_00"]
        assert wizard.draft_answers == {}, "judging saves nothing: its job does"

    def test_the_slots_are_kept_chronologically_whatever_order_they_were_picked_in(self, wizard):
        """The driver ticks Friday, then Monday, then Wednesday: they are kept Monday, Wednesday,
        Friday, as the review panel shows them."""
        stored = _judge(wizard, "Fri_21_00", "Mon_19_00", "Wed_20_00").answers
        assert stored["availability_slot_ids"] == ["Mon_19_00", "Wed_20_00", "Fri_21_00"]


class TestAvailabilityRejection:
    def test_a_slot_the_question_did_not_offer_is_refused(self, wizard):
        """The pick names Monday, which the wizard offers, and Saturday, which it does not: the
        whole pick is refused, nothing is kept, and the refusal names the Availability step."""
        from leaguebot.signup.services.wizard_answers import Refused

        judged = _judge(wizard, "Mon_19_00", "Sat_18_00")
        assert isinstance(judged, Refused)
        assert judged.reply == "That option is no longer available."
        assert judged.step == "Availability"
        assert wizard.draft_answers == {}

    @pytest.mark.parametrize("fake", [False, True], ids=["a real driver", "a fake driver"])
    def test_a_slot_s_number_typed_is_refused(self, wizard, fake):
        """The number 1, Monday's in the league's list, is typed by a real driver, or by a league
        admin for a fake one: it is refused, asking for a pick from the menu, and nothing is
        kept."""
        from leaguebot.signup.services.wizard_answers import Refused, judge_answer

        judged = judge_answer(wizard, SimpleNamespace(content="1", attachments=[]), fake=fake)
        assert isinstance(judged, Refused)
        assert judged.reply == "❌ Please pick the time slots you can attend from the menu."
        assert judged.step == "Availability"
        assert wizard.draft_answers == {}


# ---------------------------------------------------------------------------
# Review panel
# ---------------------------------------------------------------------------


def _record(slot_ids):
    from leaguebot.signup.models.signup_module import SignupRecord

    return SignupRecord(
        id=1,
        discord_user_id="7",
        discord_username="driver#1",
        server_display_name="Driver",
        nationality=None,
        platform="PC",
        platform_id="driver",
        availability_slot_ids=slot_ids,
        driver_type="Full-time",
        preferred_teams=[],
        preferred_teammate=None,
        lap_times={},
        notes=None,
    )


class TestReviewPanel:
    def test_review_panel_labels_resolve_by_slot_id(self):
        """A signup holding Monday and Friday shows both by day and time, in that order."""
        from leaguebot.signup.services.wizard_service import WizardService

        labels = {s.slot_id: s.display_label for s in _slots()}
        panel = WizardService._format_review_panel(_record(["Mon_19_00", "Fri_21_00"]), labels)
        assert "**Availability:** Monday 19:00 UTC, Friday 21:00 UTC\n" in panel

    def test_answer_for_a_removed_slot_named_not_printed(self):
        """A slot that no longer exists has no label; the storage form is not shown."""
        from leaguebot.signup.services.wizard_service import WizardService

        labels = {s.slot_id: s.display_label for s in _slots() if s.day_of_week != 5}
        panel = WizardService._format_review_panel(_record(["Fri_21_00"]), labels)
        assert "**Availability:** Unknown slot" in panel
        assert "Fri_21_00" not in panel

    def test_no_labels_available_names_every_slot_unknown(self):
        from leaguebot.signup.services.wizard_service import WizardService

        panel = WizardService._format_review_panel(_record(["Fri_21_00", "Mon_19_00"]))
        assert "**Availability:** Unknown slot, Unknown slot" in panel

    def test_no_availability_reads_none(self):
        from leaguebot.signup.services.wizard_service import WizardService

        panel = WizardService._format_review_panel(_record([]), {})
        assert "**Availability:** None" in panel

    @pytest.mark.parametrize(("driver_type", "teams", "shown"), [
        pytest.param(
            "Reserve Driver", [], "Not collected", id="reserve",
            marks=pytest.mark.xfail(
                strict=True, reason="#884: a reserve's panel reads No Preference"
            ),
        ),
        pytest.param("Full-Time Driver", [], "No Preference", id="full-time, no picks"),
        pytest.param("Full-Time Driver", ["Alpha", "Beta"], "Alpha, Beta", id="full-time, picks"),
    ])
    def test_the_teams_line_tells_never_asked_from_no_preference(self, driver_type, teams, shown):
        """The panel of a reserve, never asked for preferred teams, reads "Not collected"; a
        full-time driver's who picked none reads "No Preference", and one's who picked Alpha and
        Beta names them in that order."""
        import dataclasses

        from leaguebot.signup.services.wizard_service import WizardService

        record = dataclasses.replace(_record([]), driver_type=driver_type, preferred_teams=teams)
        panel = WizardService._format_review_panel(record, {}).splitlines()
        assert f"**Preferred teams:** {shown}" in panel

    def test_the_names_a_driver_gave_are_shown_as_written(self):
        """A driver known on the server as "*Max*", username "_max_", signs up with the platform
        ID "__max__" and picks "_lewis_ (lewis_44_)" as teammate. The panel shows each of the four
        in code, so that Discord formats none of them; a second driver, who named no teammate, is
        shown "No Preference" as plain text."""
        import dataclasses

        from leaguebot.signup.services.wizard_service import WizardService

        named = dataclasses.replace(
            _record([]), discord_username="_max_", server_display_name="*Max*",
            platform_id="__max__", preferred_teammate="_lewis_ (lewis_44_)",
        )
        panel = WizardService._format_review_panel(named, {}).splitlines()
        assert "**Driver:** <@7> (`_max_`)" in panel
        assert "**Display name:** `*Max*`" in panel
        assert "**Platform ID:** `__max__`" in panel
        assert "**Preferred teammate:** `_lewis_ (lewis_44_)`" in panel

        alone = WizardService._format_review_panel(_record([]), {}).splitlines()
        assert "**Preferred teammate:** No Preference" in alone
