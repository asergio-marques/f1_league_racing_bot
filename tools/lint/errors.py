"""The rules about errors: who handles one, and what a catch-all keeps and where it may sit."""
from __future__ import annotations

import ast
from collections import Counter

from lint.report import check, compare, outlived
from lint.source import all_nodes, call_name


# ── No cog or command handles its own errors ────────────────────────────────────────────────────


#: Where an `on_error` may be defined: the base classes that send every failure to
#: `report_failure`.
ON_ERROR_ALLOWED = frozenset({"framework/utils/league_server.py"})


def _own_error_handlers() -> Counter[tuple[str, str]]:
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in all_nodes():
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name in ("cog_app_command_error", "cog_command_error"):
            found[(path, f"{function}.{node.name}")] += 1
        elif node.name == "on_error" and path not in ON_ERROR_ALLOWED:
            found[(path, f"{function}.{node.name}")] += 1
        elif any(isinstance(d, ast.Attribute) and d.attr == "error" for d in node.decorator_list):
            found[(path, f"{function}.{node.name}")] += 1
    return found


@check("own-error-handlers", "ARC-ERR-013")
def no_cog_or_command_handles_its_own_errors() -> list[str]:
    """Every failure of a command, button or form goes to `report_failure` [ARC-ERR-013].
    `LeagueCommandTree.on_error` steps aside for a command or cog with a handler of its own, so
    one such handler would quietly switch `report_failure` off for everything it covers. The same
    holds for an `on_error` on a view or form outside the bases."""
    return compare(_own_error_handlers(), {})


# ── A catch-all handler keeps the full error details ────────────────────────────────────────────


def _is_broad(kind: ast.expr | None) -> bool:
    """Whether an `except` clause catches everything: bare, `Exception` or `BaseException`."""
    if kind is None:
        return True
    if isinstance(kind, ast.Name):
        return kind.id in ("Exception", "BaseException")
    if isinstance(kind, ast.Tuple):
        return any(_is_broad(element) for element in kind.elts)
    return False


def _keeps_the_details(handler: ast.ExceptHandler) -> bool:
    """Whether *handler* raises again, logs the traceback, or hands the error to a reporter."""
    for node in ast.walk(handler):
        if isinstance(node, ast.Raise):
            return True
        if isinstance(node, ast.Call):
            if call_name(node) in ("exception", "report_failure", "format_exc", "print_exc"):
                return True
            if any(keyword.arg == "exc_info" for keyword in node.keywords):
                return True
    return False


def _catch_alls_losing_details() -> Counter[tuple[str, str]]:
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in all_nodes():
        if isinstance(node, ast.ExceptHandler) and _is_broad(node.type) and not _keeps_the_details(node):
            found[(path, function)] += 1
    return found


KNOWN_CATCH_ALLS_LOSING_DETAILS: dict[tuple[str, str], tuple[int, str]] = {}


@check("catch-alls-keep-the-details", "ARC-ERR-027")
def a_catch_all_handler_keeps_the_error_details() -> list[str]:
    """A catch-all handler raises again or keeps the full error for the host's log
    [ARC-ERR-027]: `log.exception`, `exc_info=`, or `report_failure`, which logs it. One that
    logs only the message leaves nothing to find the fault by."""
    return compare(
        _catch_alls_losing_details(),
        KNOWN_CATCH_ALLS_LOSING_DETAILS,
    )


# ── A catch-all sits in one of the six places ───────────────────────────────────────────────────


#: The functions whose catch-all is one of the six places and is not recognised by its shape, for
#: good, and why: the failure paths of place 1, the stated exceptions, place 3's guards around
#: reporting and writing a log line, and the handlers of the fifth and sixth places, work a
#: specification gives a fallback for and a graphic's drawing riding on a post [ARC-ERR-014]. A
#: handler that re-raises, that calls `report_failure`, or that sits directly in the body of a loop
#: needs no entry.
CATCH_ALLS_ALLOWED = {
    ("framework/utils/interaction_errors.py", "where_recorded"):
        "place 3, around finding where a failure is recorded, for the reply that tells of it",
    ("framework/services/queue/change_queue.py", "ChangeQueue._work_lane"):
        "the lane's worker, a failure path: the error goes to the host's log and the worker pauses",
    ("framework/services/queue/change_queue.py", "ChangeQueue._work"):
        "the dispatcher, a failure path: a fault in starting the lanes goes to the host's log",
    ("framework/services/queue/change_queue.py", "ChangeQueue._run_step"):
        "the queue's catch of a step that raises, a failure path: it stops the lane or ends the job",
    ("framework/services/queue/change_queue.py", "ChangeQueue._start"):
        "the queue's catch of a check that raises, a failure path: it stops the lane or ends the "
        "change",
    ("framework/utils/autocomplete.py", "bounded_autocomplete.decorate.wrapper"):
        "the autocompletes' failure path: no choices, and the error to the host's log",
    ("framework/services/queue/replies.py", "Replies.acknowledge"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/change_queue.py", "ChangeQueue._acknowledge_saved"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/change_queue.py", "ChangeQueue._finish"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/change_queue.py", "ChangeQueue._tell_finished"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/change_queue.py", "ChangeQueue._name_job"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/stop_notice.py", "StopNotice.post"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/change_queue.py", "ChangeQueue._tell"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/replies.py", "Replies.tell_origin"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/replies.py", "Replies.update"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/change_queue.py", "ChangeQueue._taken_down_now"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/services/queue/change_queue.py", "ChangeQueue._end_on_check_fault"):
        "a failure path: a hook that raises leads to the lane's stop",
    ("framework/services/queue/change_queue.py", "ChangeQueue._refuse"):
        "a failure path: a hook that raises leads to the lane's stop",
    ("framework/services/queue/change_queue.py", "ChangeQueue._step_failed"):
        "a failure path: a hook that raises leads to the lane's stop",
    ("framework/services/queue/discards.py", "Discards._discard_follow_ons"):
        "a stated exception: a hook that raises must not hold a Discard, the queue's last way past a stop",
    ("framework/services/queue/stop_notice.py", "StopNotice.follows_without"):
        "a stated exception: the Discard is refused all the same, whatever the reader does",
    ("results/services/round_amendment/amend_end_changes.py", "_names_step.run"):
        "a stated exception: a tie ordered by user id is the lesser fault than a round not put back",
    ("image/utils/svg_document.py", "_contained"):
        "place 4, around work run in a worker thread: the error is handed back as plain text and "
        "raised again on the loop, so that nothing parsed leaves the thread with it",
    ("framework/utils/job_runner.py", "run_job"):
        "place 1, the failure path of timed work: the traceback goes to the host's log and one "
        "line to the log channel, the runner never raising; and place 3, around reporting that "
        "failure, where the report itself might fail",
    ("framework/utils/interaction_errors.py", "report_failure"):
        "place 3, around reporting a failure, where the report itself might fail",
    ("framework/utils/league_server.py", "on_event_error"):
        "place 3, around reporting a Discord event's failure, where the report itself might fail",
    ("framework/utils/log_lines.py", "refuse"):
        "place 3, around telling the member of a refusal, which is still recorded",
    ("framework/utils/log_lines.py", "record_abandoned"):
        "place 3, around recording that a confirmation ended",
    ("framework/services/posting/output_router.py", "OutputRouter._tell"):
        "place 3, around telling the member that the log channel failed, the router's own containment",
    ("framework/services/posting/output_router.py", "OutputRouter._enqueue_if_configured"):
        "place 3, around keeping for retry a log line that could not be posted, the router's own "
        "containment",
    ("framework/services/posting/retry_service.py", "attempt_delivery"):
        "place 3, around writing a line to the log channel: a line that cannot be delivered stays "
        "kept and counted for the next try",
    ("framework/services/posting/retry_service.py", "_post_own_line"):
        "place 3, around writing the worker's own line to the log channel: one that cannot be "
        "posted falls back to the host's log",
    ("framework/services/posting/output_router.py", "OutputRouter.strip_view"):
        "a stated exception: the queue's own telling, of an outcome, a stop or a press, never "
        "undoes what it tells",
    ("framework/utils/log_lines.py", "record_refusal"):
        "place 3, around recording a refusal already answered",
    ("framework/utils/log_lines.py", "name_of_member"):
        "place 3, around naming a member in a line: one who cannot be looked up is named by mention "
        "alone",
    ("framework/services/jobs/scheduler.py", "SchedulerService._remove_job"):
        "a stated exception: every cancel is a clean-up, so a job that will not go is logged and "
        "left",
    ("results/services/points/points_amendment_faults.py", "approval_faults"):
        "a stated exception: an attendance switch that cannot be read never refuses an amendment",
    ("core/services/seasons/approval_checks.py", "judged_presence"):
        "a stated exception: a channel check that cannot tell must not refuse a season",
    ("core/services/seasons/season_fingerprint_service.py", "take_fingerprint"):
        "a stated exception: a fingerprint that cannot be taken is empty, which refuses an approval",
    ("core/cogs/bot_cog.py", "_clean_up"):
        "a stated exception: a factory reset's clean-up that stops part-way says so, in its last "
        "report and its closing line",
    ("core/services/seasons/season_review_changes.py", "season_review_post_change.draw_and_post"):
        "place 5, a picture that cannot be drawn is withheld and its fault is a line of the job",
    ("core/services/drivers/template_capacity_service.py", "TemplateCapacityService._ask_drawing"):
        "a stated exception: a capacity guard that cannot run lets the placement through",
    ("core/services/seasons/approval_checks.py", "ask_drawing"):
        "a stated exception: a capacity check that cannot run lets the season through",
    ("core/services/seasons/approval_checks.py", "team_name_problems"):
        "a stated exception: a team-name check that cannot read the teams finds nothing wrong, and "
        "the review and the approval carry on with the names unchecked",
    ("core/services/rounds/round_add_changes.py", "calendar_round_refusal"):
        "a stated exception: a round guard that cannot run lets the round through, at the ask "
        "and as the change starts",
    ("core/services/seasons/approval_checks.py", "image_configuration_faults"):
        "a stated exception: templates that cannot be read refuse the season, and a per-tier "
        "colour or portrait check that cannot be read stands aside",
    ("core/services/seasons/season_review_report.py", "image_section"):
        "a stated exception: an image section that cannot be read is stated as such, and the "
        "review goes on",
    ("core/services/rounds/calendar_post_service.py", "post_division_calendar"):
        "place 5, a calendar that cannot be drawn is posted as text and its fault is the job's line",
    ("attendance/services/sheet/attendance_sheet.py", "_sheet_attachment"):
        "place 6, the drawing of the sheet's graphic, which then posts as text, its fault a line "
        "of the job",
    ("attendance/services/sheet/attendance_sheet.py", "_round_grid"):
        "place 6, the track registry the sheet's graphic draws its flags from: a registry that "
        "cannot be read draws the headings without flags, its fault a line of the job",
    ("attendance/services/check_in/rsvp_service.py", "_checkin_attachment"):
        "place 6, the drawing of the check-in call's graphic, which then posts without it, its "
        "fault a line of the job",
    ("core/services/rounds/calendar_post_service.py", "render_for_command"):
        "place 5, a commanded calendar that cannot be drawn is refused, its fault the review's line",
    ("image/services/render/image_drawing.py", "ImageDrawing.aspect_wanted"):
        "a stated exception: a gate that cannot be read answers text, so no picture's text is lost",
    ("core/services/drivers/lineup_posting.py", "LineupPoster._refresh_lineup_post"):
        "place 5, a lineup that cannot be drawn is posted as text and its fault is the job's line",
    ("results/services/publishing/results_post_service.py", "produce_session_results"):
        "place 5, a results table that cannot be drawn is posted as text and its fault is the "
        "job's line",
    ("results/services/publishing/results_post_service.py", "produce_standings"):
        "place 5, a standings table that cannot be drawn is posted as text and its fault is the "
        "job's line",
    ("results/services/review/verdict_announcement_service.py", "_send_verdict"):
        "place 5, a verdict picture that cannot be drawn is announced as text and its fault is "
        "the job's line",
    ("image/services/render/image_render_service.py", "ImageRenderService.render"):
        "place 5, a tier's colours that cannot be read are drawn in the template's own, with a "
        "render notice",
    ("image/services/render/image_render_service.py", "_draw"):
        "place 5, the graphic's own assembling: a tier's colours that cannot be applied are drawn "
        "in the template's own, with a render notice; data that cannot be assembled or a template "
        "that cannot be filled comes back as a problem, from which the caller falls back to text, "
        "a refusal the league can put right in its words and a fault in the bot by its kind; a "
        "caller that asks `raise_faults` (the preview, `/team lineup`, the review's lineup) has a "
        "fault in the bot raised to it instead",
    ("image/services/render/image_drawing.py", "ImageDrawing.artwork_signature"):
        "a stated exception: artwork that cannot be read is signed as such, and the rest still is",
    ("image/services/render/image_drawing.py", "ImageDrawing.attach_forecast"):
        "place 6, around the drawing alone of a graphic that rides on a post: a fault is handed "
        "back as a line for the log channel, and the forecast goes out as text; and place 3, "
        "around reading the round to name the line of a switch that could not be read, which "
        "must not fail the line",
    ("image/services/render/image_drawing.py", "ImageDrawing.attach_check_in_call"):
        "place 6, around the drawing alone of a graphic that rides on a post: a fault is handed "
        "back as a line for the log channel, and the call goes out without the picture",
    ("image/services/render/image_drawing.py", "ImageDrawing.draw_attendance_sheet"):
        "place 6, around the drawing alone of a graphic that rides on a post: a fault is handed "
        "back as a line for the log channel, and the sheet goes out as text",
    ("image/services/render/image_drawing.py", "ImageDrawing.draw_banner"):
        "place 6, around the drawing alone of a graphic that rides on a post: a fault is handed "
        "back as a line for the log channel, and the batch is headed in words",
    ("image/services/render/image_drawing.py", "ImageDrawing._weather_gate"):
        "place 6, around reading the switch of a graphic that rides on a post: a switch that "
        "cannot be read is a reason like any other, handed back as a line for the log channel, "
        "and the forecast goes out as text",
    ("framework/services/posting/poster.py", "Poster._drawn"):
        "place 6, around the drawing alone of a graphic that rides on a post: a fault goes to the "
        "host's log and the post goes up as text",
    ("results/services/submission/result_submission_service.py", "_ConfigSelectView._put_back"):
        "a stated exception: a put-back after a press already answered logs the error in full and "
        "leaves the message as the press's edit left it, for a report would answer the press twice",
    ("image/services/portraits/driver_portrait_service.py", "refresh_portraits.fetch"):
        "place 2, a task of its own for each member: one portrait that cannot be obtained goes to the "
        "host's log and the others are still fetched",
    ("image/services/portraits/driver_portrait_service.py", "refresh_before_render"):
        "a stated exception: a portrait never fails the picture it is for, so the pre-render refresh "
        "logs the fault on the host and the picture is drawn with the portraits it has",
    ("image/services/portraits/driver_portrait_service.py", "portrait_aspect"):
        "a stated exception: a portrait never fails the picture it is for, so a shape that cannot be "
        "read is logged on the host and read as 1:1, the render reporting a template it cannot read",
    ("image/services/portraits/driver_portrait_service.py", "discard_portraits"):
        "a stated exception: the command or season's end that discards a portrait has committed, so a "
        "portrait that cannot be removed is logged on the host and the command stands completed",
    ("image/services/aspects/image_verdict_post.py", "_round_context"):
        "a stated exception: an optional field is not worth a failed picture, so one that cannot "
        "be read is logged on the host and the verdict is drawn without it",
    ("image/services/aspects/image_verdict_post.py", "_driver_flag"):
        "a stated exception: an optional field is not worth a failed picture, so one that cannot "
        "be read is logged on the host and the verdict is drawn without it",
    ("results/services/review/verdict_announcement_service.py", "team_name_for_entry"):
        "a stated exception: an optional field is not worth a failed picture, so one that cannot "
        "be read is logged on the host and the verdict is drawn without it",
    ("results/services/review/verdict_announcement_service.py", "team_key_for_entry"):
        "a stated exception: an optional field is not worth a failed picture, so one that cannot "
        "be read is logged on the host and the verdict is drawn without it",
    ("image/services/aspects/image_verdict_post.py", "_mention_names"):
        "a stated exception: an optional field is not worth a failed picture, so one that cannot "
        "be read is logged on the host and the verdict is drawn without it",
}


def _is_a_report(statement: ast.stmt) -> bool:
    """Whether *statement* is a call of `report_failure`, awaited or not, standing on its own or
    returned: the handler's way of reporting the failure it caught."""
    value = statement.value if isinstance(statement, (ast.Expr, ast.Return)) else None
    if isinstance(value, ast.Await):
        value = value.value
    return isinstance(value, ast.Call) and call_name(value) == "report_failure"


def _catch_alls_outside_the_places_among(nodes) -> Counter[tuple[str, str]]:
    """The catch-all handlers among *nodes*, each ``(file, function, node)``, that are in none of
    the six places, counted by file and function: a handler of `Exception`, `BaseException` or
    nothing, that does not end by raising again, does not hold a call of `report_failure` as a
    statement directly in its body, does not sit directly in the body of a `for` or `async for`,
    and whose function is not in `CATCH_ALLS_ALLOWED`."""
    nodes = list(nodes)
    in_a_loop = {
        id(statement)
        for _path, _function, node in nodes
        if isinstance(node, (ast.For, ast.AsyncFor))
        for statement in node.body
    }
    found: Counter[tuple[str, str]] = Counter()
    for path, function, node in nodes:
        if not isinstance(node, ast.Try) or id(node) in in_a_loop:
            continue
        for handler in node.handlers:
            if not _is_broad(handler.type) or (path, function) in CATCH_ALLS_ALLOWED:
                continue
            if handler.body and isinstance(handler.body[-1], ast.Raise):
                continue
            if any(_is_a_report(statement) for statement in handler.body):
                continue
            found[(path, function)] += 1
    return found


#: Today's catch-alls in none of the six places, under the issue that removes each: a module's
#: design pass for its own files, its wiring's included, and the failure path of timed jobs, loops
#: and background tasks. Each pass judges its own, to a failure path, a place by its reason or a stated exception, or narrows it.
KNOWN_CATCH_ALLS_OUTSIDE_THE_PLACES: dict[tuple[str, str], tuple[int, str]] = {
}


@check("catch-alls-in-their-places", "ARC-ERR-014")
def a_catch_all_handler_sits_in_one_of_the_six_places() -> list[str]:
    """A catch-all handler (`except Exception`) is allowed in six places only [ARC-ERR-014]: on a
    failure path, where `report_failure` is called; around a list worked item by item, where it sits
    directly in the loop's body; around reporting a failure; around a clean-up that raises the error
    again; around work a specification gives a fallback for; and around the drawing of a graphic
    riding on a post, which falls back to text. The shape tells the first, second and fourth; the
    failure paths of place 1 the shape does not tell, the stated exceptions, place 3's guards around
    reporting and writing a log line, and the fifth and sixth places' handlers are named for good in
    `CATCH_ALLS_ALLOWED`. Any other is a breach, listed with the issue that will fix it."""
    return compare(
        _catch_alls_outside_the_places_among(all_nodes()),
        KNOWN_CATCH_ALLS_OUTSIDE_THE_PLACES,
    )


@check("catch-alls-allowed-still-there", "ARC-ERR-014")
def every_catch_all_allowed_for_good_still_exists() -> list[str]:
    """Each function named in `CATCH_ALLS_ALLOWED` still holds a catch-all."""
    held = {
        (path, function)
        for path, function, node in all_nodes()
        if isinstance(node, ast.ExceptHandler) and _is_broad(node.type)
    }
    return outlived("CATCH_ALLS_ALLOWED", CATCH_ALLS_ALLOWED, held)
