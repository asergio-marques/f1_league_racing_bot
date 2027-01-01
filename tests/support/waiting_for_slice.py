"""The tests that wait for a later slice of #1206, each with the number of its slice.

Weather puts up and takes down its posts through the shared part since slice 2. What a command of
core's or of results' does with them is still pinned here as steps of that command's own chain, in
its order, by its job names and in its reply, and its right form is known only once that command has
moved: results' in slice 6, core's in slice 7. Until then these cases fail, and `tests/conftest.py`
marks each as an expected failure, strictly.

**The list only gets shorter.** A case that passes again fails the run until its line goes, and so
does a line that names no test of its file. A slice that moves a command rewrites its cases and
deletes their lines, and slice 8 deletes this file with the last of them.

The list bites only once weather's old changes are gone (`waiting`): before that the cases pass and
are left unmarked.
"""
from __future__ import annotations

from importlib.util import find_spec

#: For each slice, by test file, the cases that wait for it, each named as pytest names it.
WAITING_FOR_SLICE: dict[int, dict[str, tuple[str, ...]]] = {
    6: {
        "tests/results/test_submission_all_cancelled.py": (
            "test_a_channel_never_set_is_named_with_its_command_in_the_round_s_log_line[forecast]",
            "test_a_discarded_notice_is_named_in_the_round_s_log_line",
            "test_a_round_ending_cancelled_plans_its_jobs_in_today_s_order",
            "test_a_round_ending_cancelled_posts_the_round_cancelled_notices_in_check_in_forecast_and_results[every module on]",
        ),
    },
    7: {
        "tests/core/test_division_cancel_change.py": (
            "test_a_division_cancelled_after_one_of_its_rounds_leaves_that_round_s_kept_timers_alone[called_off]",
            "test_a_division_cancelled_reposts_in_order",
            "test_a_forecast_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named",
            "test_a_forecast_up_is_deleted_after_the_division_s_note",
            "test_a_past_mystery_round_s_notice_deleted_with_its_division_still_reads_as_given[ended as not held]",
            "test_a_past_mystery_round_s_notice_deleted_with_its_division_still_reads_as_given[raced]",
            "test_a_refused_cancellation_s_reply_gains_the_notices_of_the_forecast_its_re_arming_posts",
            "test_a_stop_after_the_division_is_cancelled_tells_it_and_reposts_its_calendar_on_restart",
            "test_a_subscriber_s_planned_steps_are_planned_in_the_save_in_order",
            "test_the_division_is_told_in_the_division_s_words",
            "test_the_jobs_run_in_today_s_order",
        ),
        "tests/core/test_round_amend_change.py": (
            "test_a_discarded_catch_up_is_named_whatever_became_of_the_save[discarded]",
            "test_a_discarded_catch_up_is_named_whatever_became_of_the_save[refused]",
            "test_a_discarded_forecast_post_of_an_amendment_is_named_in_its_reply",
            "test_a_discarded_phase_run_says_it_is_drawn_when_the_bot_next_starts",
            "test_a_late_clean_up_deletes_whichever_phase_is_still_standing[a mystery round's notice]",
            "test_a_late_clean_up_deletes_whichever_phase_is_still_standing[phase 3 never posted]",
            "test_a_late_clean_up_is_named_by_the_phase_still_standing",
            "test_a_late_clean_up_s_forecast_deletion_is_named_as_the_clean_up_names_it[a mystery round's notice]",
            "test_a_late_clean_up_s_forecast_deletion_is_named_as_the_clean_up_names_it[phase 3]",
            "test_a_module_s_job_of_the_amendment_is_named_as_today_when_it_stops_the_queue[delete_forecast superseded]",
            "test_a_module_s_job_of_the_amendment_is_named_as_today_when_it_stops_the_queue[delete_forecast withdrawn]",
            "test_a_module_s_job_of_the_amendment_is_named_as_today_when_it_stops_the_queue[draw_forecast of a mystery round notice]",
            "test_a_module_s_job_of_the_amendment_is_named_as_today_when_it_stops_the_queue[notify_invalidation]",
            "test_a_module_s_job_of_the_amendment_is_named_as_today_when_it_stops_the_queue[rerun_phase of a mystery round notice]",
            "test_a_module_s_part_of_the_save_runs_on_its_connection_before_the_renumbering",
            "test_a_module_turned_off_before_its_job_drops_it",
            "test_a_mystery_notice_an_amendment_finds_owed_is_posted_at_once[its horizon passed while its save stood stopped]",
            "test_a_mystery_notice_an_amendment_finds_owed_is_posted_at_once[made a mystery round inside its first horizon]",
            "test_a_mystery_round_changed_to_another_type_after_its_notice_takes_the_notice_down[weather on]",
            "test_a_mystery_round_changed_to_another_type_after_its_notice_takes_the_notice_down[weather switched off since the notice]",
            "test_a_mystery_round_moved_inside_its_first_horizon_is_armed_its_results_and_clean_up[weather on]",
            "test_a_mystery_round_moved_with_a_leftover_invalidation_notice_is_told_only_once[its notice not yet posted]",
            "test_a_mystery_round_moved_with_a_leftover_invalidation_notice_is_told_only_once[its notice owed at once]",
            "test_a_mystery_round_moved_with_a_leftover_invalidation_notice_is_told_only_once[its notice posted]",
            "test_a_mystery_round_s_notice_discord_will_not_delete_stops_the_queue_keeping_it[discarded]",
            "test_a_mystery_round_s_notice_discord_will_not_delete_stops_the_queue_keeping_it[retried]",
            "test_a_mystery_round_whose_date_is_moved_keeps_its_notice[moved earlier]",
            "test_a_mystery_round_whose_date_is_moved_keeps_its_notice[moved later, before its first horizon again]",
            "test_a_mystery_round_whose_save_is_discarded_is_armed_again_with_its_mystery_notice",
            "test_a_phase_drawn_at_once_is_not_armed_as_well",
            "test_a_phase_drawn_at_once_supersedes_the_earlier_forecast_by_a_delete_job",
            "test_a_phase_drawn_at_once_whose_forecast_discord_refuses_stops_the_queue",
            "test_a_phase_that_fell_due_while_the_save_stood_stopped_is_drawn_at_once",
            "test_a_phase_whose_race_passed_while_a_job_before_it_stood_stopped_is_not_drawn",
            "test_a_round_amended_again_while_its_invalidation_notice_stands_replaces_the_notice[one message-a mystery round made a Normal round]",
            "test_a_round_amended_again_while_its_invalidation_notice_stands_replaces_the_notice[one message-its track changed]",
            "test_a_round_amended_again_while_its_invalidation_notice_stands_replaces_the_notice[two messages-a mystery round made a Normal round]",
            "test_a_round_amended_again_while_its_invalidation_notice_stands_replaces_the_notice[two messages-its track changed]",
            "test_a_round_amendment_that_fails_after_the_save_still_leaves_its_line",
            "test_a_second_invalidation_notice_discord_refuses_leaves_the_first_standing",
            "test_a_superseded_forecast_that_will_not_delete_is_named_as_superseded_once_discarded",
            "test_a_withdrawn_forecast_discord_will_not_delete_stops_the_queue_keeping_its_record[discarded]",
            "test_a_withdrawn_forecast_discord_will_not_delete_stops_the_queue_keeping_its_record[retried]",
            "test_a_withdrawn_forecast_left_recorded_does_not_stop_the_notice_being_replaced",
            "test_amending_a_round_arms_no_check_in_while_attendance_is_disabled",
            "test_amending_a_round_rearms_it_at_the_configured_horizons",
            "test_amending_two_fields_amends_once",
            "test_an_amendment_lists_the_notices_its_calendar_was_drawn_with[a check-in call and a forecast too]",
            "test_an_amendment_lists_the_notices_its_calendar_was_drawn_with[the calendar alone]",
            "test_an_amendment_saved_before_the_update_posts_its_notice_with_no_change_lines",
            "test_an_amendment_stopped_across_the_update_reads_each_module_s_windows_afresh",
            "test_an_invalidation_notice_an_amendment_cannot_delete_stops_the_queue_by_its_name[in two messages, replaced by a second notice]",
            "test_an_invalidation_notice_an_amendment_cannot_delete_stops_the_queue_by_its_name[its updated forecast up]",
            "test_an_invalidation_notice_an_amendment_cannot_delete_stops_the_queue_by_its_name[replaced by a second notice]",
            "test_an_invalidation_notice_discord_refuses_stops_the_queue",
            "test_an_invalidation_notice_whose_record_fails_is_removed_before_it_is_posted_again",
            "test_each_module_job_left_undone_is_named_in_today_s_words[clean-up-invalidation-notice]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[clean-up-mystery-notice-and-a-forecast]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[clean-up-mystery-notice]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[clean-up-one-forecast]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[clean-up-two-forecasts]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[delete-a-part-of-a-forecast]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[delete-forecast-at-the-clean-up]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[delete-forecast-in-parts]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[delete-invalidation-notice]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[delete-mystery-round-notice]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[delete-superseded-forecast-with-no-link]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[delete-withdrawn-forecast]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[draw-forecast]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[draw-mystery-round-notice]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[notify-invalidation]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[post-forecast]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[post-mystery-round-notice]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[rerun-mystery-round-notice]",
            "test_each_module_job_left_undone_is_named_in_today_s_words[rerun-phase]",
            "test_no_phase_is_drawn_for_a_round_whose_race_passed_while_its_save_stood_stopped",
            "test_the_clean_ups_that_fell_due_while_the_save_stood_stopped_are_run_once_it_is_discarded",
            "test_the_invalidation_notice_names_the_round_and_each_thing_changed[format and date]",
            "test_the_invalidation_notice_names_the_round_and_each_thing_changed[moved past round 4, which renumbers it]",
            "test_the_invalidation_notice_names_the_round_and_each_thing_changed[track and date]",
            "test_the_invalidation_notice_names_the_round_and_each_thing_changed[track, date and format]",
            "test_the_invalidation_notice_notifies_the_division_s_role[no role]",
            "test_the_invalidation_notice_notifies_the_division_s_role[role set, forecasts as pictures]",
            "test_the_invalidation_notice_notifies_the_division_s_role[role set]",
            "test_the_invalidation_notice_promises_no_updated_forecast_where_none_will_follow[made a mystery round]",
            "test_the_invalidation_notice_promises_no_updated_forecast_where_none_will_follow[race passed]",
            "test_the_jobs_run_in_today_s_order[attendance on]",
            "test_the_jobs_run_in_today_s_order[both off]",
            "test_the_jobs_run_in_today_s_order[weather and attendance on]",
            "test_the_jobs_run_in_today_s_order[weather on]",
            "test_the_results_job_is_not_armed_twice_when_weather_is_on",
            "test_under_test_mode_with_weather_on_an_amended_round_is_armed_with_its_result_submission",
        ),
        "tests/core/test_round_cancel_change.py": (
            "test_a_channel_never_set_is_named_not_notified_and_stops_nothing[forecast]",
            "test_a_discarded_deletion_of_an_earlier_forecast_part_is_named",
            "test_a_forecast_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named[discarded]",
            "test_a_forecast_discord_will_not_delete_stops_the_queue_and_once_discarded_is_named[retried]",
            "test_a_module_turned_off_before_its_notice_drops_the_notice",
            "test_a_notice_channel_deleted_stops_the_queue_and_goes_through_once_it_is_set_again[forecast note, past the race]",
            "test_a_notice_discord_refuses_stops_the_queue_and_once_discarded_is_named_not_notified[forecast]",
            "test_a_notice_discord_refuses_stops_the_queue_and_once_discarded_is_named_not_notified[results]",
            "test_a_notice_given_at_the_cancellation_is_not_given_again_when_its_kept_timer_fires[its mystery notice up]",
            "test_a_notice_given_at_the_cancellation_is_not_given_again_when_its_kept_timer_fires[its phase 1 forecast up]",
            "test_a_notice_stops_where_the_league_s_server_is_not_in_the_cache[forecast note]",
            "test_a_round_cancelled_reposts_in_order",
            "test_a_round_cancelled_with_nothing_raced_reposts_the_opening_posts_in_order",
            "test_a_stop_after_the_round_is_cancelled_still_tells_the_modules_takes_its_call_down_and_reposts_its_calendar_on_restart",
            "test_each_enabled_module_says_its_piece_in_its_own_channel_as_a_job_of_its_own[every module, forecast out and start passed]",
            "test_each_enabled_module_says_its_piece_in_its_own_channel_as_a_job_of_its_own[weather alone, mystery notice out]",
            "test_each_enabled_module_says_its_piece_in_its_own_channel_as_a_job_of_its_own[weather alone, two forecasts out]",
            "test_the_round_keeps_its_phase_1_call_and_start_timers_and_loses_the_rest",
        ),
        "tests/core/test_round_rearm_change.py": (
            "test_a_discarded_catch_up_of_a_re_arming_is_named_in_the_log[bot]",
            "test_a_discarded_catch_up_of_a_re_arming_is_named_in_the_log[manager]",
            "test_a_manager_s_re_arming_replies_and_logs_what_it_armed[still to be run]",
            "test_a_manager_s_re_arming_s_reply_names_the_pictures_it_drew_with_notices",
            "test_a_raced_round_s_clean_ups_already_due_run_at_once",
            "test_a_re_arming_arms_the_round_as_it_stands_and_catches_up_the_phases_and_the_call_that_fell_due[bot]",
            "test_a_re_arming_arms_the_round_as_it_stands_and_catches_up_the_phases_and_the_call_that_fell_due[manager]",
            "test_a_re_arming_posts_a_mystery_round_s_owed_notice_once[posted]",
            "test_a_re_arming_posts_a_mystery_round_s_owed_notice_once[refused and discarded]",
        ),
        "tests/core/test_rounds_rearm_change.py": (
            "test_a_division_s_re_arming_adds_each_round_s_image_notices_to_its_reply[division]",
            "test_a_division_s_re_arming_adds_each_round_s_image_notices_to_its_reply[season]",
        ),
        "tests/core/test_season_abort_change.py": (
            "test_a_discarded_deletion_of_a_forecast_s_earlier_part_is_named_with_its_link",
            "test_a_discarded_job_is_named_with_what_to_do_by_hand[flush_forecasts]",
            "test_a_forecast_posted_in_two_parts_is_deleted_whole_when_the_season_is_aborted",
            "test_test_mode_that_cannot_be_switched_off_stops_the_queue[the flush]",
            "test_the_jobs_run_in_order",
        ),
        "tests/core/test_season_cancel_change.py": (
            "test_a_channel_never_set_is_named_and_a_calendar_posted_as_text_is_not",
            "test_a_discarded_deletion_of_a_forecast_is_named_once[a forecast in one message-the last save discarded too]",
            "test_a_discarded_deletion_of_a_forecast_is_named_once[a forecast in one message-the season ended]",
            "test_a_discarded_deletion_of_a_forecast_is_named_once[the earlier part of a forecast in two-the last save discarded too]",
            "test_a_discarded_deletion_of_a_forecast_is_named_once[the earlier part of a forecast in two-the season ended]",
            "test_a_discarded_deletion_of_a_forecast_is_named_once[the last part of a forecast in two-the last save discarded too]",
            "test_a_discarded_deletion_of_a_forecast_is_named_once[the last part of a forecast in two-the season ended]",
            "test_a_discarded_job_is_named_with_what_to_do_by_hand_beneath_the_success_line[flush_forecasts]",
            "test_a_notice_discord_refuses_stops_the_queue_and_once_discarded_is_named_not_notified",
            "test_a_season_cancelled_after_one_of_its_rounds_leaves_that_round_s_kept_timers_alone[called_off]",
            "test_a_season_cancelled_reposts_each_running_division_in_order_before_end",
            "test_a_stop_part_way_is_finished_on_restart_telling_nobody_twice",
            "test_a_test_mode_forecast_whose_flush_deletion_is_discarded_is_named_in_the_reply_and_the_log",
            "test_each_division_s_forecast_is_deleted_after_its_own_note",
            "test_every_division_still_running_is_told_in_the_season_s_words",
            "test_test_mode_that_cannot_be_switched_off_stops_the_queue[the flush]",
            "test_the_jobs_run_in_order",
            "test_the_test_mode_clearing_still_deletes_a_finished_division_s_forecast[deleted]",
            "test_the_test_mode_clearing_still_deletes_a_finished_division_s_forecast[invalidation notice deleted]",
            "test_the_test_mode_clearing_still_deletes_a_finished_division_s_forecast[invalidation notice refused and discarded]",
            "test_the_test_mode_clearing_still_deletes_a_finished_division_s_forecast[refused and discarded]",
        ),
        "tests/core/test_season_complete_change.py": (
            "test_a_discarded_deletion_of_a_forecast_s_earlier_part_is_named_with_its_link",
            "test_a_discarded_forecast_whose_server_was_not_found_is_named_by_its_message_and_channel",
            "test_a_discarded_job_is_named_with_what_to_do_by_hand_and_the_line_says_incomplete[flush_forecasts]",
            "test_a_forecast_posted_in_two_parts_is_deleted_whole_when_the_season_is_completed",
            "test_a_forecast_that_will_not_delete_stops_the_completion_and_once_discarded_is_named_with_its_link[in one message]",
            "test_a_forecast_that_will_not_delete_stops_the_completion_and_once_discarded_is_named_with_its_link[in two messages, the last refused]",
            "test_a_module_s_job_of_the_season_s_end_is_named_as_today_when_it_stops_the_queue[delete_forecast]",
            "test_a_mystery_round_notice_that_will_not_delete_is_named_as_the_mystery_round_notice",
            "test_each_forecast_posted_under_test_mode_is_deleted_by_a_job_of_its_own",
            "test_test_mode_is_switched_off_in_the_save_before_the_season_is_archived",
            "test_test_mode_that_cannot_be_switched_off_stops_the_queue[the flush]",
            "test_the_jobs_run_in_order",
        ),
    },
}


def waiting() -> bool:
    """Whether the cases listed wait now: weather's old changes are deleted, and no slice after it
    has yet moved the command each case runs."""
    return find_spec("leaguebot.weather.services.forecast_changes") is None


def slices_by_case() -> dict[str, int]:
    """The slice each case listed waits for, by the case's node id."""
    return {
        f"{file}::{case}": number
        for number, files in WAITING_FOR_SLICE.items()
        for file, cases in files.items()
        for case in cases
    }
