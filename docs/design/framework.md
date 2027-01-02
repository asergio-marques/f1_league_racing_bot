# The framework — why the code is shaped as it is

This file says how the framework's code is laid out and why: the machinery every part of the bot
runs on, which knows no league rule. It covers its folders and services, the change queue and the
settings it builds, the database code, the scheduler and the start-up sweep, the posting handlers
and the log writer, the hook types and the module service, and the failure paths. Every path is
under `src/leaguebot/` unless it says otherwise.

It cites rules rather than restating them. What applies to every part of the bot is
`architecture.md`'s, cited by the number of its rule, or by a section's heading where the whole
section is meant; this file says only how the framework's code carries it out. What core does with
the machinery, its own settings, timers, posts and start-up steps, is `core.md`'s, and each module's
is its own design file's. A constraint on one function lives in that function's docstring, pinned by
its test, and is named here only where the shape depends on it. Where this file and the code
disagree about what the code does, the code wins, and the file is corrected at close-out.

---

## How the code is laid out

Answers to `architecture.md`, "How the code is laid out", which sets the three layers [ARC-LAY-002].
The framework's code sits in `framework/cogs/`, `framework/db/`, `framework/models/`,
`framework/services/`, `framework/stores/` and `framework/utils/`.

### Services, and what each owns

The framework's services sit in four topic folders of `framework/services/`. The table names a
service by its file, not its folder.

| Folder | Services | Owns |
|---|---|---|
| `queue/` | `change_queue` (`ChangeQueue`), `standstill` (`Standstill`), `change_types`, `queue_records`, `queue_locks`, `queue_order`, `tries`, `stop_notice`, `discards`, `replies`, `job_kinds`, `discord_work`, `setting_change`, `queue_stop_view`, `typed_turns`, `audit_service`, `authority` | `queued_changes`, `queued_change_steps`, `stop_notices`, `ending_marks`; `audit_entries` (`audit_service`, the record of what changed) |
| `jobs/` | `scheduler` (`SchedulerService`), `start_up` | the job store, a file of its own |
| `posting/` | `output_router` (`OutputRouter`), `notice_handler`, `standing_post_handler`, `owned_channel_handler`, `long_posts`, `standing_posts`, `bulk_delete`, `retry_service`, `channel_tell_change`, `league_settings`, `one_shot_view` (`OneShotView`), `open_confirmations`; `post_kinds` (`PostKind`, `TimedStep`, `ChannelOf`), `post_register` (`PostRegister`), `comparer` (`Comparer`), `poster` (`Poster`), `wake_up` (`WakeUp`), `say` | `pending_messages`; `open_confirmations`; `posts`, `timed_steps` |
| `switches/` | `module_service` (`ModuleService`) | nothing: each switch is read through the reader its module signs up |

**What the framework asks of the league it does not decide.** `authority` declares the authority
tiers the change queue asks (who is a league admin, who a league manager) and `league_settings` the
league's settings the posting handlers and the change queue read (the claimed server, the roles, the
log channel, and the interaction channel, which the queue reads to tell a change's outcome where its
reply is lost), each as a protocol. Core's `ConfigService` fulfils both, so the rule stays in core
(`core.md`, "Services, and what each owns") and no framework service names a core type; only
`LeagueBot` does, for the type checker [ARC-LAY-005].

**The framework's models** (`framework/models/`) are plain data: the change queue's vocabulary
(`change.py`), the kinds of failure (`fault.py`), the refusal a member reads (`Refused`,
`refusal.py`), what a start-up step's error
carries for its rounds (`RoundsFailed`, `recovery.py`), the league's settings row as the framework
reads it (`league_settings.py`), a log line waiting to be delivered (`pending_message.py`) and the posts
the bot looks after with the timed steps it takes (`posts.py`).

**The framework's helpers** (`framework/utils/`) are the bot's type (`league_bot.py`), the
one-league claim and the base classes of the command tree, views and modals (`league_server.py`),
the hook types (`hooks.py`), the failure paths (`interaction_errors.py`, `fault_sorter.py`,
`answering.py`, the job
runner `job_runner.py`), the helper that starts background work and holds it (`background.py`), the
standard log lines, the words a reply uses to link to a logged line and to list the notices of the
pictures its work drew, the heading and body a job puts round those notices and the opening it puts
on every line it writes (`notices_block`, `job_notice_lines`, `framed_picture_lines` and its
`PictureLines`, all in `log_lines.py`), what a stop says of a picture never posted and what the log
is still owed of a job's pictures (`stop_fault`, `unposted_picture_lines`, beside them), a member as
the log channel names them (`member_names.py`), the log filters, `bounded_autocomplete`
(`autocomplete.py`), the guard that refuses a post made outside a job (`in_a_job.py`), the answer to
a press no view answers (`leftover_press.py`), the wait for the catch-up after a restart
(`catch_up_gate.py`), the channel cast and the check for a deleted channel (`channels.py`) and the
path resolution that keeps a path inside the project (`paths.py`).

**The framework's cogs** hold no command: the retry loop's (`framework/cogs/retry_cog.py`), and
`deletions_cog.py`, which hears from Discord that a message or a channel was deleted.

**`LeagueBot`** (`framework/utils/league_bot.py`) declares every attribute the builder attaches,
each hook among them [ARC-LAY-037]. The builder, which joins the framework, core and the modules, is
the entry point's (`core.md`, "The entry point").

### Stores

`framework/stores/` holds every write to the framework's tables:

| Store | Looks after |
|---|---|
| `queue_store` | the changes asked for and their jobs, and the numbering of the jobs, which SQLite keeps |
| `stop_notice_store` | the notice of each problem the log channel is told of |
| `ending_mark_store` | the marks of what is being ended |
| `audit_store` | the record of what was changed |
| `log_line_store` | the log channel's lines waiting for delivery |
| `open_confirmation_store` | the confirmations left open |
| `post_store` | the posts on the shared part |
| `step_store` | the moments reached |

`ChangeQueue` decides what is written of a change as it is asked for and carried out, and in which
save, and opens, commits and rolls back every one of its own. Where the queue has to know, the store
says whether the row was still there and still open to the write, since a change can be ended, or a
factory reset can replace the database, while the worker has it in hand. A pack, a restore and a
factory reset reach these tables through the framework's service functions, the pack's on its own
save.

**A store function whose name ends in `_sync` writes in a database file that is about to take the live
one's place** (the staged file of a restore, or the fresh copy a factory reset builds), on a plain
`sqlite3` connection its service opens and closes. A lent connection would stay idle on the file
afterwards, and nothing may hold it when it is swapped in or deleted.

---

## How modules and core fit together

Answers to `architecture.md`, "How modules and core fit together".

### The hook types

`framework/utils/hooks.py` declares `Hook`, whose subscribers are plain functions, and
`AwaitedHook`, whose subscribers are awaited one after another; each `call` returns what each
subscriber handed back, in the order they signed up. A subscriber that raises is not caught: the
caller's own failure path has it (the module docstring;
`test_a_hook_calls_its_subscribers_in_order_on_the_handed_connection`). The builder makes every
hook, signs the modules up and attaches it to the bot; a cog reads it off the bot and hands it on,
and a change type is handed it by the builder. Which hooks core declares, and who signs up to each,
is `core.md`'s ("The hooks core declares").

`StartingHook` is of another shape: it holds core's own steps, signed up by name, and each module's,
signed up as one function bound to the bot, under the module's switch key. The hook calls nothing:
`start_up` reads it and runs each step contained, a module's only where its switch is on, save a
step the module marks `runs_while_off` (see "Start-up"). `StartUpStep`, a name and what it runs, is
declared beside it.

### The module service

`ModuleService` (`framework/services/switches/module_service.py`) is a keyed hook: each module's
wiring signs up the reader of its own switch (`register_switch`), under its switch key, and the
service asks it by the key alone (`is_enabled`, or `is_enabled_on` on a connection the caller
holds). It reads no module's table or column and names no module [ARC-MOD-011]. A key nobody signed
up is a fault in the bot's assembly, `SwitchNotSignedUp`, never read as off
(`test_a_switch_no_module_signed_up_for_is_an_error_not_off`). Who asks for which switch, and by
what name, is `architecture.md`'s [ARC-MOD-010].

---

## How a change is carried out

Answers to `architecture.md`, "How a change is carried out", which designs the queue; the core
specification's section of the same name holds what a league is told, and `core.md`'s the change
types core registers.

### The queue's code

`ChangeQueue` (`framework/services/queue/change_queue.py`) asks, runs and finishes: the
dispatcher, a change's start and end, a step's run, its stop and Retry. Each other part is a class
of its own [ARC-CHG-045], made and handed to it by `make_change_queue`:

| Part | Its one job |
|---|---|
| `QueueLocks` | the locks, their one order, and which job is in hand [ARC-CHG-046] |
| `QueueOrder` | which save is next, and which job is next in a lane; it reads only |
| `StopNotice` | posts, edits, replaces and closes the one notice of each problem |
| `Discards` | carries out Discard, or refuses it; for a post or a save, compares that queue's posts in the same save |
| `Replies` | holds the member's reply and updates it with what really happened |
| `Tries` | when a job is tried next, when its notice is due and when admins are mentioned; it holds nothing |
| `FaultSorter` | which of the five kinds a failure is, its words and what fixes it |

It also makes the parts of "Posts kept as they should be": `PostRegister`, `Comparer`, `WakeUp`, and
the `Poster` whose jobs it registers.

The three kinds of job besides a change with its chain of steps are `job_kinds`' (`SaveJob`,
`PostJob`, `DiscordJob`), and the work on Discord a job does, a role given or taken and a channel
made, locked or deleted, is `discord_work`'s, which `TeamRoleService` calls too. *Rejected:* one
class for all of it, one state machine around one lock order, which had grown past reading; and
mixins, which split the file and leave that one state machine. The price of the parts is that the
lock order is no single class's to state: `QueueLocks` states it, and each part takes its locks
from there and reaches into no other's state.
`framework/services/queue/change_types.py` holds the types a change is made of, `Step` and
`ChangeType` with the contexts a check, a step, an outcome and the refusal and discard hooks are
handed, `StepView` among them, and `drawn_notices_of` and `drawn_notices_in`, which gather the
notices of the pictures a change's jobs drew, of the jobs of one name and of every job, for its
outcome (a job discarded, dropped or whose message is gone is listed from what was kept, and from that
alone, so that none is listed twice), with `image_notices_section`, `with_image_notices` and
`tell_image_notices`, which word those of every job as the section, at the end of a reply or as a
note added to one; and the decisions that govern them (a post's id saved with its mark, a step's
four kinds, a job that ends on a fault); `framework/services/queue/queue_records.py` holds the
bookkeeping over the queue's tables, what is in hand, what was ever asked, the stop notices still
standing, the posts still waiting to go up, the marks of what is being ended, the job numbering and
the emptying of a restored database, which a check, a recovery, a restore, a factory reset and the
test-mode purge (which spares the notices) call without a queue.
The queue file keeps the constants the class reads: `SAVE_TRIES`, how often a save that meets a
busy database is tried at once; `CONVERSATION_LANES_AT_ONCE`; and `WORKER_PAUSE_AFTER_FAULT`; with
`_confine` and `QUEUE_TABLES`. The schedule of a failed job's tries is `Tries`', and
`UPDATABLE_FOR`, how long a reply may be updated, is `replies`'. The plain
data is in `framework/models/change.py`: `StepKind` (`SAVE`, `ACT`, `DELETE`, `EDIT`), `Verdict`,
`StepResult`, `DrawnNotices` (one picture's notices, as a reply lists them), `NoticeBlock` (a
picture's notices marked as such, so the job that drew it can open them), `DrawnKept` and
`drawn_kept` (what a post job's earlier tries kept on their stops), `PictureMissed` and
`TextOutcome` (a picture never posted, and what became of the text standing in for it),
`StepFailedOnDiscord`, `GuildUnavailable`, `note_left_standing` and `left_standing` (which note on a
failure the messages its post left standing, and read them back), the lane names and the keys a job
that drew puts on its result (`RESULT_NOTICES`, `RESULT_DRAWN`, `RESULT_PICTURES`, `DRAWN_LINES`,
`DRAWN_LINKED`, `DRAWN_PICTURES`, `DRAWN_MISSED`, `DRAWN_TOLD`, gathered in `DRAWN_KEYS`). The
engineering decisions that govern the queue are in its module docstring, and those that govern a
step's kinds, its record and a fault's ending in `change_types`', each pinned by a test in
`tests/framework/test_change_queue.py`, `test_change_queue_lanes.py`,
`test_change_queue_controls.py` or `test_change_queue_drawn.py`. Among them:

- **One save at a time across lanes**, under an in-process lock (`QueueLocks.writing`) held for
  the save alone, with a fixed lock order. *Rejected:* one worker for every lane, which holds a
  conversation behind the league's Discord calls; and SQLite's own busy wait, which gives up where
  a save is held longer (`queue_locks`' docstring; `test_two_lanes_saves_never_overlap`).
- **A job is a change with one step** [ARC-CHG-039], one row of `queued_changes` with one of
  `queued_change_steps`, so it keeps a change's numbering, lines, notice and dispatcher.
  *Rejected:* a table of its own for jobs, which would need its own numbering, stops and restart.
- **One worker does every save**, oldest turn first across the lanes, and what a save came to is
  told off that worker, which waits for nothing on Discord [ARC-CHG-041]. A save gets its turn once
  nothing it waits for is left. One that gives way (`SaveJob.gives_way`, a timed step's), once it
  has failed, is tried only where no other save is due, as what the others change is judged first
  (`QueueOrder.next_save`). The price is that a long save holds every other save.
- **A job waits for another by name**, until no unfinished post that holds its lane, save or work
  on Discord has that name; a save also waits for a named job while that job is being tried,
  whatever it holds up, so that the record of a deletion waits for the edit whose own deletion it
  may have heard of (`queue_store.waiting`). Names, and what a job is about, are plain words the
  framework reads no meaning into [ARC-CHG-047]. The builder refuses two kinds of post that wait
  for each other [ARC-CHG-043].
- **Work on Discord a save needs first is a job of its own** that the save waits for, and what was
  done is undone by a further job where the save is refused, fails or is discarded, so that the
  save never calls Discord.
- **When a job is tried follows from the kind of its fault** [ARC-CHG-044]: a minute after it first
  fails and then every five, for as long as it takes, a fault of the bot's own once more and then
  at a restart or a Retry. A member's save is not tried later at all: it is undone and they are
  told. *Rejected:* giving up after an hour, which left a queue stopped long after its cause was
  put right. A failed post on the shared part is also due at once where its channel has changed
  since its last try (`queue_store.free_post`).
- **One notice for each problem**, kept in `stop_notices`: a lane's for its stuck post, a channel's
  for its failed edits, a job's for any other. A mention that falls due later goes on a new notice
  that replaces the old, as Discord notifies nobody of an edit. *Rejected:* a notice for each job,
  which floods the log channel where one cause stops many.
- **A failed post's job keeps what it left standing.** The messages noted on a failure are added
  to `new`, beside their `channel_id` and whatever else the job keeps, and a try that removes an
  earlier one's messages takes them out again, so a Discard's line links each message still standing
  and none already gone. An edit whose message is gone stops the queue, where it would otherwise
  complete, while an extra message of it is left standing
  (`test_messages_a_failed_post_left_standing_are_kept_beside_what_the_job_already_kept`,
  `test_an_edit_whose_message_is_gone_still_stops_where_an_extra_message_is_left_standing`).
  A deletion job keeps the links it formed itself (`standing_links`), since its messages may stand
  in several channels, and the Discard uses them as they are. Otherwise the Discard forms those
  links once, for its log line, and saves them in its discard mark as
  `standing`, which `StepView.left_standing` hands the change's outcome, so that a reply can name
  the messages the log does (`test_a_discarded_post_s_line_names_each_message_it_left_standing`).
  An outcome that does not read it gives none of these links; some name the messages by their
  ids, from `new` (`review_posting.not_done`). *Rejected:* each outcome forming links from `new`,
  a second place to form them.
- **A post's id is saved with its mark** (`Step.record`). *Rejected:* a `SAVE` job after each post
  to write its id, which doubles the jobs a change numbers and stops on (`change_types`' docstring).
- **A change starts only if it is still queued:** the claim that sets it running is conditioned
  on its state in the statement, so a change ended while its check ran does not start
  (`test_a_change_discarded_while_its_check_runs_does_not_start`).
- **The queue is held from the entry point's `hold()` until the start-up sweep has asked its own**
  (`sweeping()`, whose leaving, or `release()`, lets the asks go ahead; releasing twice is
  harmless). Every `ask` and `ask_after` made outside the sweep waits before its check, so nothing a
  member does or Discord reports lands on a lane ahead of a recovery asked a moment later. An
  interaction not yet answered is deferred, privately, before the ask waits, for Discord's three
  seconds. A kind that declares a `turn_channel` puts it in `_held_turns` while its ask waits, which
  `held_turn_channels()` returns, so `turn_waiting` counts a typed answer held there as waiting and
  a second message typed meanwhile is turned away. *Rejected:* the held channels in `_held`, which
  holds the kept replies. A queue never held asks at once, as every test queue does. A command that
  wears `after_the_catch_up` [ARC-TIM-019] waits through `wait_out_the_hold`. The decorator
  (`framework/utils/catch_up_gate.py`) is worn below the tier guard, and hands the command a
  response that follows up in the place of the one the deferral used; each cog gives it the way to
  its own queue, a helper never reading the queue off the bot.
- **A change saved ahead of another is the asker's, or the bot's** (`ChangeQueue.ask_after`). Asked
  with another change to be carried out before it, a request is checked as `ask` checks it and, where
  it passes, the two are saved in one transaction, so that a request the queue refuses leaves the
  other unsaved. The change ahead names no member where it is the bot's (the take-down of a season's
  review, which `season_review_changes` saves ahead of the confirmation that follows it) and names
  the member who asked where it is a member's, so that its own audit and refusal name them.
  *Rejected:* asking the change ahead first and taking it back on a refusal, which a stop between
  the two would leave queued and carried out (`ask_after`'s docstring;
  `tests/framework/test_change_queue_ask_after.py`).
- **A request can be judged without being asked** (`ChangeQueue.refused_now`): its check is run
  now, a refusal is told and logged as `ask` would, and nothing is saved, so that a command offering
  a panel refuses before the panel and asks only at the press, where the check runs again. It does
  not wait for the hold, since it reads and writes no lane, and the press's ask still waits
  (`refused_now`'s docstring).
- **A kept reply is the same entry held in memory**, let go once it can no longer be updated.
  *Rejected:* a second table of replies (`ChangeQueue.keep_reply`'s docstring;
  `test_a_kept_reply_no_later_change_takes_over_is_let_go_once_it_cannot_be_updated`).
- **A reply links to the log line its job named, from the queue's memory.** A job that drew a
  picture names the one line of its result that holds the picture's notices (`StepResult.linked`);
  once the job's save has committed and its lines are delivered (`OutputRouter.deliver_queued`
  returns each delivered line's link), the queue keeps the link for the job on the change's held
  reply (`Held`) and hands it to the outcome as `StepView.log_link`, so the log message is written
  before the reply that points at it. A restart loses it with the reply it feeds, and a log channel
  that refuses costs the link alone. An outcome lists the notices through `drawn_notices_of` or
  `drawn_notices_in` and `drawn_notices_section`, so every reply words them alike [ARC-ERR-012], in
  a section headed "Image notices", whichever change's reply it ends (the image specification's
  [IMG-PST-025]). `with_image_notices` puts it at the end of an outcome, and `tell_image_notices`
  is the `ChangeType.tell_origin` of a change that draws after the reply of the change that asked
  for it [IMG-PST-040]. *Rejected:* saving the link with the job, a column for a reply that cannot
  outlive the restart (`test_an_outcome_links_to_the_line_its_job_named`).
- **A follow-on is lent the reply of the change that asked for it,** and what its
  `ChangeType.tell_origin` words is added to that reply while it can be updated [COR-QUE-008]. Only
  a kind with the hook is lent one. A follow-on of a change that was itself lent a reply is lent
  that same one, as of the first acknowledgement (`Replies.to_lend`), so a member's
  reply reaches a change asked two changes on; the change between them declares the hook even
  where it draws nothing
  (`test_a_reply_lent_to_a_follow_on_is_passed_to_the_one_it_asks`). A reply gone with the channel
  its change took down is left alone by the follow-on too (`Held.gone`,
  `test_a_follow_on_s_note_leaves_a_reply_gone_with_its_channel_alone`).
- **A reply that is not a change's can be lent to one** (`ChangeQueue.lend_reply`, `ask`'s *lent*,
  `send_lent`). A command that words and sends its own reply after asking (`/test-mode advance`)
  lends it with the ask, which registers it on the change under the asking lock
  (`QueueLocks.asking`), once the save has committed and before the worker can choose the change,
  so the change cannot finish unnoted. A note that arrives before the reply is sent goes with it,
  and one that arrives while it is being sent is added once it is. A refused send raises to the
  command's own failure report, and a change refused or dropped at the ask is lent nothing.
  *Rejected:* registering by the change's id after the ask, which leaves a moment in which the
  change can finish; and making the command's reply the change's own, which would change its words
  and its refusals (`test_a_reply_lent_to_an_ask_is_noted_once_the_change_is_done`).
- **A note added to a reply stays in it** (`Held.notes`): the change's own later updates, a stop
  and the outcome after a retry, carry it again, so a follow-on on another lane that finishes
  between two of them is not overwritten. One that the new words leave no room for is sent on its
  own then. *Rejected:* keeping only the notes that arrive before the first update, which loses one
  added to a stop's words
  (`test_a_note_added_to_a_reply_is_kept_when_its_change_updates_it_again`).
- **A note the reply has no room for is sent on its own** (`Replies._add_note`), a private
  follow-up to the same member, the reply left as it stands. *Rejected:* rewriting the reply with
  the note: an update sends every part after the first as a new message, so a long reply noted
  twice would repeat its tail
  (`test_a_note_that_does_not_fit_the_reply_is_sent_on_its_own`).
- **The lines about a command's posts stand in a message of their own where the reply has no room
  for them** (`Held.beneath`), a private follow-up edited as the posts change, for the same reason
  (`test_a_long_reply_is_not_sent_again_as_its_post_changes`).
- **A picture's lines are opened by the job that drew it** [ARC-ERR-012], and image marks a post
  aspect's notice block. A drawing knows no member and no change, so image hands its notices back
  grouped by kind, and its line saying why a picture was not drawn, never opened. A post aspect's
  drawing (results, attendance and weather) comes back with its notices headed, as a `NoticeBlock`
  (`ImageRenderService.format_notices`), and the job that posted it opens every line it hands back,
  block or not, once, through `framed_picture_lines` (`job_notice_lines`), with `named | what |`, a
  line already so opened being left as it is. It joins only its blocks in one line, so that they
  reach the log in one message and the reply links to it once: the mark tells a block from the job's
  other lines, and opening needs no mark. What `ImageDrawing` draws for core's jobs (the calendar,
  the lineups of record and a review's pictures) comes back as the grouped lines alone
  (`grouped_notice_lines`), with no heading and no mark, which the jobs head and open in one go
  through `drawn_notices_line`. The lineup a command draws hands back no notices: its drawing opens
  its own log message through `drawn_notices_line`. A preview's runner opens the one message
  holding its blocks through `job_notice_lines` (`preview_runner._log_notices`). The framing is done
  before `StepFailedOnDiscord.carrying` keeps the lines, because a `str` subclass does not survive
  being saved in a result; a job that drew several pictures keeps each one's label and notices
  (`RESULT_PICTURES`, `DRAWN_PICTURES`), so a stop loses neither which picture a notice belongs to
  nor the block's opening
  (`test_an_outcome_gathers_every_picture_s_notices_once_a_stopped_job_kept_each_label`).
- **What a job's pictures said outlives its post** (`DrawnKept`). A job hands it over in finished
  words, on its failure (`StepFailedOnDiscord.carrying`) or on its result (`StepResult.drawn`),
  which the queue keeps where the save that marks the job fails; its keys are `DRAWN_KEYS`, so that
  a job reading its kept result for a post half made does not take them for one. The queue words a
  stop from it (`stop_fault`): after the kind of fault, each picture never posted, then the job's own
  clause [COR-QUE-089]. A reason is marked as told in the save that keeps where the stop notice
  landed, or in that of a failed Retry's line, so that a Discard, or a job ended with nothing more
  to post, writes only what nothing has said (`unposted_picture_lines`)
  (`test_a_stop_says_why_the_picture_failed_and_what_became_of_its_text`,
  `test_a_discard_tells_a_reason_that_first_arose_on_a_silent_try`).

The stop notice's buttons are one persistent view, `QueueStopView`, registered as the queue starts.
A message typed into a conversation's channel is answered through `typed_turns`. A line told to a
channel as a change of its own is `channel.tell` (`channel_tell_change`); a line longer than a
message holds is posted as several, and where one of them fails those already sent are taken down
and the retry posts the whole line. It is also how the queue tells the interaction channel the
outcome of a change that deleted the channel its reply, or its message to the member, stood in
(`ChangeType.reply_taken_down`; `architecture.md`, "One queue"). The press of a change that deleted
the channel it stood in is not followed up on: where the log channel fails, neither the stop notice
nor the delivery of a job's lines falls back on a follow-up to the press
(`Replies.answerable_in_place`),
which could only fail.

### The standstill

A staged restore swaps the league's database in at the next start, wiping what the bot did after
the staging, and the copy of the live state is taken at the staging, so from staging until the
restart the bot must do nothing (the core specification [COR-SAV-017]).
`Standstill` (`framework/services/queue/standstill.py`) is the one service that makes it so. The
builder makes it over the scheduler and the change queue and attaches it as `bot.standstill`; it is
handed what it drives and never reaches either through the bot. It holds a reason and nothing else:
`stand_still(reason, limit=...)` holds the scheduler, then stands the queue still, `restate(reason)`
changes what every refusal after it says while the bot stays still as it is, and `resume()`
lets the queue go, then the scheduler. The reason is restated because the same standstill serves
two moments: while staging waits for the job in hand and copies, a restore is being prepared and
the bot may carry on, and once the restore is staged, or a staged file that cannot be removed keeps
the bot still, nothing is to be expected before a restart.

- **The queue stands still on request** (`ChangeQueue.stand_still`). The dispatcher starts no lane,
  no lane takes another job, and no retry is timed, so what is in hand finishes and nothing
  follows. The save worker stands still as the lanes do. The call waits up to its limit for the
  lanes to end and says whether they did; it never cancels the job in hand, which would leave a
  change half done, so a caller that gives up on a late finish resumes. *Rejected:* cancelling the
  lanes.
- **An ask is answered by who made it.** A member's request that carries its interaction, admitted
  just before the standstill, is refused with the standstill's reason and recorded: saved, it would
  be lost at the restart and leave the member on "thinking...". A typed message (a kind that
  declares a turn channel) is dropped, with a line on the host. Anything else, an event or the
  bot's own bookkeeping, waits through the queue's hold and goes on at the resume with its check
  run again. The flag is read once before the hold and again under the asking lock, so an ask that
  was saving when the queue stood still has saved, and every later one meets the flag. *Rejected:*
  saving an asked change under the flag, whose job would be wiped at the swap.
- **A resume lifts only its own hold.** `stand_still` holds the queue as the start-up does, but
  where the start-up's hold is in place already it is left for the sweep to lift, so a standstill
  taken and given up during start-up releases nothing early. The scheduler's `hold` and `release`
  work alike: a scheduler not running or already paused (by start-up, or by a hold) is left as it
  is, and `release` resumes only one `hold` paused. A hold is not a `paused()` block, which it
  outlasts; the jobs that fell due meanwhile run at the release under the usual misfire grace. A
  hold taken inside a `paused()` block takes the block's pause over, so the block's end resumes
  nothing; but a `release` that comes while the block is still open hands the pause back, and the
  block's end resumes, because its copy still needs the jobs still. *Rejected:* letting the
  block's end resume under a hold, which would run jobs under a staged restore, and a release that
  resumes inside an open block, which would run them in the middle of the copy.
- **`admits` refuses while the bot is still** (`framework/utils/league_server.py`): a command, a
  press or a form it would otherwise let through (from the league's server, in a direct message,
  or, while no server is claimed, a command from any) is answered with the reason and recorded as
  one refusal line through `refuse`, the one way the bot records a refusal; an autocomplete is
  offered nothing and recorded nowhere. Someone on another server is refused as ever, in the host's
  log alone. The refusal names a press by `control_named` (`interaction_errors.py`), which the
  leftover-press answer shares.
- **The retry loop for log lines keeps running**; the lines kept for retry are carried across a
  restore's swap by `retry_service.carry_pending_lines_sync`, so what the loop delivers meanwhile
  is not posted twice (the core specification [COR-SAV-022]).

When to ask for the standstill, how long to wait, and how to undo it where staging fails is core's
(`core.md`, "Staging stands the bot still, in one function"). The service and the refusal are pinned
in `test_standstill.py`, and the constraints a later reader might tune away here:

| Constraint | Stated in | Pinned by |
|---|---|---|
| Standing still never cuts off the job in hand: it waits up to its limit and says whether the lanes went quiet, the queue still either way | `ChangeQueue.stand_still` | `test_standing_still_waits_for_the_job_in_hand_and_runs_no_other`, `test_standing_still_gives_up_after_its_limit` |
| An ask that was saving as the queue stood still has saved, and every later one meets the flag under the asking lock | `ChangeQueue.stand_still` | `test_an_ask_past_the_hold_meets_the_flag_under_the_asking_lock` |
| A resume lifts only the hold the standstill put in place, leaving the start-up's to the sweep | `ChangeQueue.resume` | `test_resuming_leaves_the_start_up_hold_in_place` |
| The scheduler's release resumes only what its hold paused, and a `paused()` block's end resumes nothing under a hold | `SchedulerService.hold`, `release` | `test_release_resumes_only_a_scheduler_the_hold_paused`, `test_a_held_scheduler_stays_held_after_a_paused_block` |
| A hold taken inside an open `paused()` block takes its pause over, and a release while it is still open hands the pause back to the block | `SchedulerService.hold`, `release` and `paused` | `test_a_hold_taken_inside_a_paused_block_outlasts_it`, `test_a_release_inside_a_paused_block_leaves_the_resume_to_the_block` |

### Settings

Every settings command, core's and each module's, declares a `Setting`, and `setting_change` builds
its change type, so the line, the audit entry, the answer for a value already held and the answer
for a fault are formed in one place. `setting_change`'s docstring holds the shape and its rejected
alternatives, each pinned by a test in `tests/framework/test_setting_change.py`. Which settings
overtake a stop is `Setting.repairs_the_bot` [ARC-CHG-028], set by each setting's declaration; a
step that carries the save's line writes it only once it has succeeded (`carries_line`). Core's
settings are listed in `core.md`, "A league's settings".

Work that must stop the lane is asked for by a step after the save [ARC-CHG-032], as a follow-on
that carries the posts (`dated_pictures.redraw_after`, the standing pictures drawn again after a
restyle of their dates), as the hub's refresh and the carry of a moved channel's posts are asked.

A setting may run steps before its save (`Setting.before`, each a `Before`), for work the save waits
on, such as a module's kept channels checked before it is switched on. Each is a step of the
change, so a restart resumes at it. A fault in one ends the setting as a fault in its save does,
with nothing saved and nothing audited. A step may end the setting refused by returning a `HALTED`
result carrying the reply and the reason, from which `setting_change` forms the one ⛔ line, the step
writing none. What the steps found is handed to the save under `FOUND` in its payload, read from
the steps the queue keeps rather than from memory, so a restart between a step and the save
hands it the same. The docstring of `setting_change` holds why the steps before the save keep the
queue's last-judgement invariant.

A step that changes something on Discord declares an undo (`Before.undo`), itself an `ACT` step.
The undos of the steps that returned run, last step first, where a later step halts or faults and
where the save does, planned as jobs of the change in the place of the rest, so a restart finishes
them; a step that fails part-way takes back its own partial work before it raises, and its undo is
not run. The pattern a module follows is a step that records what is there, a step that changes it
whose undo restores the record, and the save, the record being the record step's result among the
steps the queue keeps (`StepContext.steps`) rather than in memory. Where Discord refuses a
take-back, whether the undo's or a step's own part-way one, the step raises `StepFailedOnDiscord`
with a notice of what was left and how to put it right; `setting_change` carries the notice into
the failure line and the reply, and names the kind of fault from its cause, or from its reason
where it chained none, never `StepFailedOnDiscord`.

### The clock

The bot's clock is `ChangeQueue.now` [ARC-TIM-028]: the builder hands services, change types and the
log writer `now=lambda: bot.change_queue.now()`. In the running bot it is the wall clock in UTC; a
test hands the queue a clock of its own. A job is handed that clock as it starts
(`StepContext.now`), and a step judges by it, such as the age of a message it deletes.

---

## The database

Answers to `architecture.md`, "The database". The database code is `framework/db/database.py`:
`get_connection`, which lends idle connections again, `close_connections`, `run_migrations`, and
the helpers `sole_row` and `inserted_id`. The schema's one baseline is
`framework/db/migrations/001_baseline.sql`; `run_migrations`' docstring says how a migration is
applied and when one is refused.

The framework owns nine tables (`TABLE_OWNER` in `tools/lint/tables.py`). Core reaches them
only through the framework's services (`queue_records`, `audit_service`, `retry_service`,
`open_confirmations`, `poster`) [ARC-DAT-008, ARC-DAT-009]; how it does so is `core.md`'s ("Core's
tables"). `schema_migrations` is the migrations' own record, written by `run_migrations` alone.

| Table | One row is | Held to it by |
|---|---|---|
| `queued_changes` | one change asked of the queue: one with a chain of steps, or a save, a post or work on Discord (`work`) | CHECKs on `origin`, `state` and `work`; `queued_changes_one_running`, one running change with a chain of steps to a lane; `queued_changes_one_waiting_post`, one waiting job to a post |
| `queued_change_steps` | one job: a step of a change, the only one of a save, a post or work on Discord | `UNIQUE (change_id, position)` |
| `stop_notices` | one problem the log channel is told of | `name` its primary key |
| `ending_marks` | one name being ended | `name` its primary key |
| `audit_entries` | one recorded change | — |
| `pending_messages` | one log line the log channel has not yet taken | — |
| `open_confirmations` | one private confirmation noted open and not yet ended | — |
| `posts` | one time a post is issued | a CHECK on `state` |
| `timed_steps` | one moment reached | `PRIMARY KEY (kind, subject, due_at)`; a CHECK on `state` |

### Who writes each table

The store that holds every write to each table [ARC-DAT-027]; the linter reads this table and holds the
code to it.

| Table | Written by | What it writes |
|---|---|---|
| `queued_changes` | `queue_store` | a change asked for, its state, and its acknowledgement; a save's turn; a post put back to wait, and the saves it tells; a waiting change dropped; the unfinished post jobs on a deleted round dropped, stopped and running ones included; a waiting deletion made to wait for one more job; a failed edit ended by a pack; every change deleted from a restored database |
| `queued_change_steps` | `queue_store` | a change's jobs, their results and their tries; every job deleted from a restored database |
| `stop_notices` | `stop_notice_store` | a notice recorded where it landed, with what it says; a job's deleted as its tries start afresh, a lane's or a channel's once no job of theirs is stopped or as a new problem starts there, and every one from a restored database or a packed one |
| `ending_marks` | `ending_mark_store` | a name marked as being ended, and its mark lifted; every mark deleted from a restored database or a packed one |
| `posts` | `post_store` | a post issued as waiting, and reworded; recorded up, and what it shows after an edit or a move; recorded discarded, gone (whole or in part), coming down, left or closed; put last; forgotten; every post of a deleted round deleted; every post deleted, from a packed database |
| `timed_steps` | `step_store` | a moment marked as reached; a step recorded done or discarded; a mark forgotten, as its moment moves or a save withdraws what its step did; a discarded mark forgotten, as it is brought back or the bot starts; every moment of a deleted round deleted; every moment reached deleted, from a packed database |
| `audit_entries` | `audit_store` | an entry for a member's change or the bot's own |
| `pending_messages` | `log_line_store` | a line queued in the save it belongs to, or kept because it could not be posted; its tries; a line delivered, cleared, or carried into a restored database |
| `open_confirmations` | `open_confirmation_store` | a confirmation noted open, and its row dropped as it ends, lapses or is cleared |

### What a connection is held to

| Constraint | Stated in | Pinned by |
|---|---|---|
| SQLite's busy timeout is five seconds, sized for the longest legitimate write; an autocomplete, and the read that words a failure's reply (`where_recorded`), ask for a shorter one (`AUTOCOMPLETE_TIMEOUT_SECONDS`) | `framework/db/database.py`, `_BUSY_TIMEOUT_SECONDS` | `test_connections_carry_an_explicit_busy_timeout`, `test_a_failure_reply_waits_a_second_at_most_for_the_database` |
| The database runs in WAL with `synchronous` left at FULL, durability chosen over speed | `_enable_wal` | `test_migrations_leave_the_database_in_wal_mode`, `test_connections_keep_full_durability` |
| Four idle connections are kept to be lent again | `_IDLE_CONNECTIONS_KEPT` | `test_no_more_than_four_idle_connections_are_kept` |

---

## Timed work and restarts

Answers to `architecture.md`, "Timed work and restarts". What each kind of job does when missed is
the core specification's [COR-RST-014, COR-RST-015]; a round's timers are armed by core's `RoundJobs`
(`core.md`, "Core's round jobs").

### The scheduler

`SchedulerService` (`framework/services/jobs/scheduler.py`) is the one place a job is armed, found
or removed, and the only file that imports APScheduler. It names no round, module or kind of job:
it arms a job at the id, kind and moment it is handed, through its generic calls (`arm_at`,
`run_now`, `arm_daily`, `arm_every`, `jobs` and `remove`). **Its job store is a SQLite file of its
own**, apart from the league's database, for the reason its module docstring gives: the store
writes synchronously on the event loop's thread.

Every job runs through one module-level callable, `_one_off_timer_job`, which looks up the handler
signed up for the job's kind (`register_timer`, a keyed hook) and hands it the job's key: a round's
id, a one-off timer's key, or nothing for a standing job. **It runs the handler through the job
runner** (`run_job`, named for the kind and the key), handing it the service's `report`, the log
channel's `post_log`, which the builder gives the service and which the service holds for its life,
so that a handler that fails before it asks for its change is reported by one line. Two things share
the name of a runner here, and are kept apart: `_one_off_timer_job` is the callable the job store
pins, and the job runner is what it calls. A kind with no handler is passed over with a warning, and
so is a service not yet started: a fault in the bot's assembly, not in a job. **A job runs in an
empty context** (`_JobScheduler`), so it can never take an interaction for its own
(`test_a_job_scheduled_from_an_admitted_interaction_finds_no_member_to_warn`). A one-off timer is
armed by `arm_once` [ARC-TIM-013].

### Start-up

When Discord first reports the bot ready, `start_up` (`framework/services/jobs/start_up.py`) runs
once per process, as the sweep of everything that came due while the bot was stopped. What runs
before it, from reading the settings to connecting, is the entry point's (`core.md`, "Start-up").

- **It starts the scheduler paused**, so the job store can be read while no job runs, and resumes
  it last, in a `finally`, so a queue that fails to start does not hold the jobs paused.
- **It runs core's own steps, then turns to each module in turn.** Inside the queue's `sweeping()`
  it runs core's steps in the order they signed up, one at a time. Then, for each module in sign-up
  order, it reads the module's switch (`ModuleService.is_enabled`, by the switch key), passes the
  module over, with a line in the host's log, where it is off, save for any step the module marks
  `runs_while_off`, which runs whatever the switch says, and otherwise runs the module's own steps
  in the module's own order ([ARC-TIM-023] says when a step may be so marked). Each enabled module
  catches up its own missed events in its turn: no pass interleaves the events of different modules
  by time (`architecture.md`, "What is due, and what was missed").
- **Each step, each switch read, each module's list of steps and the queue's start is contained**:
  one that raises is logged with its traceback and reported to the log channel by one line
  (`start_up_failure_line`), and the rest carry on, the module's later steps included. Where the
  error carries `rounds_called` (the protocol `RoundsFailed`, `framework/models/recovery.py`: each
  round a step failed for, named as core names it), the line names them, and never asks for a
  module's own error type, so each module's `RecoveryFailed` is its own; an error carrying none is a
  step that failed as a whole, and its line names no round. A module whose switch or list cannot be
  read is passed over; a switch not signed up is a fault in the assembly and is reported, never read
  as off.
- **The hold is released when the sweep has asked its own**, on leaving `sweeping()`, and again in
  an outer `finally`, so a scheduler that cannot start does not leave every request waiting for the
  rest of the run.
- **The entry point's notes are posted first.** `start_up` takes the lines the entry point owes the
  log channel, an abandoned restore among them, and posts each once, contained like a step, before
  the scheduler starts (`architecture.md`, "Start-up", step 2).
- **The comparison of the posts ends the sweep** (`ChangeQueue.compare_all`), asked as a save of
  the bot's own inside `sweeping()`, after the last module's steps, so that it judges what they
  changed. The same save forgets the discarded moments of each timed step a start brings back
  (`TimedStep.again_at_start`).
- **The queue's start follows the sweep.** `ChangeQueue.start` registers the stop notice's view,
  makes every stopped job due at once, delivers lines never tried, posts any stop notice not
  saved, and starts the dispatcher.
- **A guard of its own** makes a second ready, after a network drop, run nothing.

Each is pinned by a test in `tests/framework/test_start_up.py`; `ChangeQueue.start`'s docstring
says what the queue's start does. Which steps are signed up, and in what order, is `core.md`'s
("Start-up").

| Constraint | Stated in | Pinned by |
|---|---|---|
| The scheduler starts paused and is resumed last, so a start-up step's work is asked before any timer that would act on the same thing can fire | `framework/services/jobs/start_up.py` | `test_no_job_runs_until_start_up_has_ended` |
| The queue is held from before the bot connects until the sweep has asked its own, and released whatever the sweep does | `ChangeQueue.hold`, `release` and `sweeping`, `start_up`'s docstring | `test_a_request_during_the_sweep_waits_until_the_sweep_has_asked_its_own`, `test_the_sweep_releases_held_requests_before_the_queue_starts` |
| A held typed answer counts as waiting, so a second is turned away | `turn_waiting`, `ChangeQueue.held_turn_channels` | `test_a_second_message_typed_while_the_first_is_held_is_turned_away` |
| The module path of the callable every job runs is pinned (`_one_off_timer_job`), since the job store keeps it | `framework/services/jobs/scheduler.py`'s docstring | `test_every_stored_job_names_the_runner_by_its_pinned_module_path` |

The retry loop for log lines is no step (`architecture.md`, "Start-up"): it is `RetryCog.retry_loop`
(`framework/cogs/retry_cog.py`), started by `LeagueBot.setup_hook`
(`test_login_starts_the_retry_loop_once`).

---

## Posting to Discord

Answers to `architecture.md`, "Posting to Discord", which lays out the four handlers and their
files (`notice_handler`, `standing_post_handler`, `owned_channel_handler` and the log writer,
`OutputRouter`). What core posts through them is `core.md`'s ("Posting to Discord").

The framework posts two things of its own beside a message said once (below):

| Post | Kind | Channel | Posted by | Found again by |
|---|---|---|---|---|
| A log line | log line | the log channel the league's settings name (`LeagueSettings`) | `OutputRouter.post_log`, or `queue_log_on` in a step's save, delivered with the link of each line handed back | `pending_messages`, until delivered |
| The stop notice | log line with buttons | the log channel | `StopNotice.keep` → `OutputRouter.post_notice`; edited through `edit_notice`, and replaced for a late mention, the old one going through `delete_notice` | `stop_notices.message_id`, or the queue's memory until that save lands (lost at a restart) |

A text too long for one message is posted as several [ARC-PST-020]. `long_posts` serves the three
handlers that post: it is handed each handler's own send, edit and delete of one message and calls
Discord through nothing else. It sends the messages `messages_of` divides the text into, in order,
the buttons, the picture and the embed on the last, and gives them all back [ARC-PST-021]. Where one
fails, those already sent are deleted at once, one failed delete never stopping the next, and a
message still standing is noted on the failure [ARC-PST-022]. An edit posts any extra messages
first, then edits, and gives back the ids that now stand and those no longer needed, for the
caller's next job to delete; a failure after the extras are up, a message found gone included,
takes them down.

The job that deletes a replaced standing post [ARC-CHG-020] is built by `standing_posts`
(`replaced`, `delete_replaced_step`), which also removes a copy a failed `record` left
(`remove_kept`, deleting as a standing post's delete does unless the post's job hands it the delete
of its own kind). Its docstring holds the shape.

`replaced` takes one id or the list of a post's messages and plans one job either way. The job
keeps only the messages Discord refused, with a link to each, and whatever names a deletion left
undone names them all (`left_behind`;
`test_a_replaced_post_of_several_messages_is_deleted_by_one_job_keeping_only_those_refused`).

The jobs that may delete many messages of one channel (a replaced post of several messages, a
review's and a table's parts, a signup's and a season review's messages) go through
`bulk_delete.delete_several`. The factory reset batches its own (`core.md`), and a job with only a
few to delete, such as the check-in's take-down (a cancellation, an amendment or a switch-off),
deletes them one by one. `delete_several` is handed a handler's single delete and its bulk delete:
the notice, standing-post and bot-owned channel handlers each give the pair, and the caller passes
the one its messages need. They go in as few requests as Discord takes where they are young enough
and the bot already holds Manage Messages there, one by one otherwise. Its docstring holds the
trade-offs: age judged by the message's id against the queue's clock, Manage Messages used where
held and never asked for, and a refused batch tried again one by one so that a failure names only
what Discord refused.

The posts named here are looked for in the channel they were posted in [ARC-PST-007]. The calendar,
the lineup and the attendance sheet keep that channel beside the id (`*_message_channel_id`), the
calendar and the sheet a list of ids, their post jobs hand it back as `old_channel_id` and
`replaced` plans the delete in `posted_in` of it. A review's sheet and lineup, a results table, a
round's standings, a classification, the Sign Up button and the closed notice call `posted_in`
themselves. In results a replaced table or standing goes through `_deletes` from
`PostedTable.old_channel_id`, while the switch-off's erase (the purge), a resubmission's withdrawals
and the cancelled change's old tables call `posted_in` on the recorded channel directly; signup
passes it straight into the payload of its delete. Where none was recorded the delete falls back to
the present channel, and no constraint pairs an id with its channel; `posted_in`'s docstring holds
the reasons, and `test_replaced_plans_one_delete_of_the_old_message_in_the_channel_it_was_posted_in`
pins the fallback.

**The log writer contains its own faults** [ARC-PST-002], in `OutputRouter._read_config`,
`_try_send` and `_enqueue_if_configured`
(`test_a_database_fault_reading_the_log_channel_is_contained`). `log_destination` alone raises,
being a query rather than a line posted (its docstring). A line the log channel failed to take waits
in `pending_messages` until the retry loop delivers it (`retry_service`).

**A member's name is put in code by whoever writes the text** [ARC-PST-011], through `as_written` in
`utils/messages.py`; `member_named` forms a name before its mention. Only the writer knows where a
name begins and who reads the text: the log writer is handed a finished string, so it cannot tell a
name from the words around it. A text formed for a log line keeps its code marks wherever it is kept
or copied, the host's log included. *Rejected:* escaping the name's Markdown, which puts backslashes
into a name a manager copies to search for, and into the host's log, which renders none; it is kept
only for a name no code fence fits.

**A log line's mentions are wrapped by the log writer**
(`test_every_mention_in_a_log_line_is_written_as_code`), save one already inside a code span, so
that a nickname holding a mention is shown whole
(`test_a_mention_already_in_code_is_left_as_it_stands_in_a_log_line`). A reason is handed to it
with its mentions bare: `reply_reason` leaves bare a code span of a reply that is nothing but a
mention (`bare_mentions`). The writer and `bare_mentions` read spans with the one pattern
(`CODE_SPAN`, in `utils/messages.py`). The stop notice's mention is decided by
`StopNotice._admins_to_notify`, and when it is due by `Tries.mention_due`.

**`OneShotView`** (`framework/services/posting/one_shot_view.py`) is the base of a private panel
offering one decision [ARC-PST-018]. Whatever ends it (a press, its lapse, a newer panel on the same
thing or a change to what it was drawn from) closes it in place: its text becomes what became of it
with no buttons, through the press's response where that is unanswered and through the edit it was
bound to (`bind`) where it is not, since a press the handler has deferred can no longer edit the
message through its response. A press claims the panel first, so a second arriving before the first
has closed it is refused and does nothing, and a lapse after a claim does nothing (the core
specification [COR-PAN-004]). The view is handed the queue, the router, the member, the command's
name, what it is about (`about`) and the lapse's detail, and optionally the text its lapse says
where "This confirmation lapsed." does not fit it (`lapse_text`, as for the two panels that offer
another choice), and looks nothing up on the bot. A `ConfirmOrKeepView` is handed what to do again
in place of both. An edit Discord refuses leaves the outcome standing and
writes one line to the log channel (`buttons_not_removed_line`; "How a change is carried out"): a
reply is not a job, so the refusal stops no lane. *Rejected:* deleting the panel, which leaves its
member no word of what became of it, and a message beside it, which leaves the buttons standing: a
button that outlives its decision offers what the bot can only refuse.

**One panel is open on one thing** (core specification [COR-PAN-020]). Each panel
names what it decides, `about`: the act and its target, never the member, so that a newer panel
replaces the older whoever opened it. `about` is required, so that no panel is built without it
being decided. The key carries as much as makes two panels two decisions: a setting holding one
value is keyed by the setting alone, and `/round amend` by the round and the changes asked. `_OPEN`
holds the panel open on each key, in memory alone since a restart ends every private panel already,
and a pack and a factory reset forget it (`forget_open_panels`). `bind` puts the panel there. Where
an unclaimed panel holds the key, that panel is claimed at once, before anything is awaited, so that
no press or lapse of it can win after; one a press has claimed is left to its press. The older then
closes by its own bound edit, in a task started in the context it was bound in, so that a log
channel that cannot take the line warns the member whose panel the line records, not the one whose
command replaced it. One line names both members (`replaced_line`), written by `_record_replaced`,
with no lapse and no cancel. `end` takes the panel out of the store only where the store still holds
that panel, so that an older one ending late leaves the newer there. *Rejected:* a key that names
the member too, which leaves one manager's panel to lapse after another has decided the thing; and a
store in the database, for panels a restart ends anyway.

**`close_open` is how a change closes a panel drawn from what it alters** [ARC-PST-018]. It claims
and closes the unclaimed panel on a key and hands back its lines (`closed_line`, and
`buttons_not_removed_line` where Discord refuses the edit or the connection to it fails) rather than
post them, since it is called inside a job, which never posts to the log channel. The caller gives
the panel's text, the command that closed it and the words beneath the line, so that the framework
holds none of a module's text.

**A confirmation is noted open on the queue, so that a stop cannot lose its lapse**
(`open_confirmations.py`). `confirmation.open` is asked as the panel is bound and `confirmation.end`
as it closes, each one job of the league's lane, whose save writes or deletes a row of
`open_confirmations`, asked in the background as the bot's own with no interaction, so that no
acknowledgement lands on the panel (the core specification [COR-RST-027]). The end is asked once the
open's ask has returned and the press is answered. At the next start `confirmation.lapsed_at_start`,
asked by a core start-up step inside the sweep, writes one lapse line for each row in its own save
and deletes the rows ("When the bot stops"). Every row it finds is an earlier run's, because the
queue's hold keeps this run's opens behind the sweep, so no run token is kept. All three are
discardable, with no `on_fault`: a fault stops the league's lane like any job's, and what a Discard
costs differs by job. A discarded open leaves no row, so that confirmation's lapse at a stop goes
unrecorded; a discarded end leaves the row, which the next start records as lapsed though the
confirmation was answered, replaced or closed by a change, and its stop notice says so
(`Step.discard_warning`); a discarded lapse job leaves its rows, since the Discard does not run its
save, and the next start records them, the core specification's [COR-RST-026] saying the same.
`ChangeType.bookkeeping` keeps the three notes out of the queue's repeat check. A pack clears the
table in its one transaction, and a restore in `empty_queue_in`'s one commit. A panel whose act ends
the queue's own record (a pack, a factory reset) ends with `end(note=False)`, so that it asks no end
note into a database the act has cleared or replaced; and `pending_job_on` and `drop_queued_on` take
the keys of the open notes a pack passes over and drops, a note still queued and not stopped, since
a stopped job holds its lane whatever is passed over [ARC-CHG-002], save a failed edit of a post,
which `pending_job_on` does not count and a pack ends (`end_failed_edits_on`), since it offers
Retry alone and one stuck on a bug would keep a pack out for good. *Rejected:* a write made off the
queue, which would be a further exception to "every write is a change"; a timer in memory, which a
restart drops unrecorded.

**A panel whose buttons are the act's and "Keep it" is a `ConfirmOrKeepView`; where the press asks
the queue one change it is an `AskOnConfirmView`** (`one_shot_view.py`). They hold the pair every
such panel would otherwise write by hand (check who pressed, claim, close, ask the queue, record the
cancel), so that a fix to the pair is made once. What the act's button and "Keep it" read and do is
the core specification's [COR-PAN-006, COR-PAN-011]. Each panel names its act (`confirm_label`)
and what to do again (`again`, a sentence with no full stop), and keeps its question specific to
what it asks; the act's button is danger unless the panel passes another `confirm_style`. An
`AskOnConfirmView` asks the change through the press, so that the queue's acknowledgement and the
outcome land on the panel. The queue keeps the change under `ask_what`, which is the `what` unless
the change is named apart from the command that asked it, and names a refusal of the press, and a
fault in it, `refusal_what`, which is the `ask_what` unless that too is named apart: the results
disable logs its cancel and lapse as `/module disable` and its queued act as `/module disable
results`, and the confirmed `/signup close` is kept as "Closing signups", as the unconfirmed and the
timed close are, while its refusal names the command. A refusal of another member's press names the
command. The payload asked is `_payload_at_press`'s, which a panel adds to where only the press can
know a value, as the purge adds the time of the press by the queue's clock. Four of the six
destructive commands judge their request through `ChangeQueue.refused_now` before any panel is
offered, and the press's ask judges it again; the others refuse through their own checks, some when
the command runs (as `/signup close` and the purge do), and at the press's ask. The log lines of a
cancel, a lapse and a replacement are written by `_record_cancel`, `_record_lapse` and
`_record_replaced`, which a panel with no log channel to write to replaces. Where the press carries
out its act itself and asks no change, the panel subclasses `ConfirmOrKeepView` with its own
`_on_confirm`, as the pack's, the reset's and a restore's do. Where the press asks one change but
first reads what the fixed ask cannot carry, as `/round amend`'s reads the round again for its
number and division and refuses where it has gone (`_ConfirmView`'s docstring), the panel subclasses
`ConfirmOrKeepView` with its own `_on_confirm` too. The shared panels are the six destructive
commands', the results disable's, the config removal's, `/round amend`'s, the restore's, the
purge's, the attendance penalty change's, the points amend review's, `/signup close`'s and the
daily portraits'. A panel offering three choices (the
approval's backup question) or a session picker with Continue (`_AmendSessionsView`) cannot take the
pair and keeps its own as a `OneShotView`, with closing words of its own.

**The closing words of a confirm-or-keep panel are composed by the shared panel.** "Keep it", the
lapse and the line beneath a cancel or a lapse say that nothing was done from that confirmation and
claim nothing of how things stand (core specification [COR-PAN-014]). A panel is
handed only `again` for them, and no closing text of its own; `again` also names the target where
the core specification asks for it, as for a round's or a division's cancellation. The backup
question and the session choice write their own words to the same rule. *Rejected:* reading the
state as the panel closes and saying what it finds; `ConfirmOrKeepView`'s docstring gives the
reasons.

**A press no view answers is answered by the view store** (`framework/utils/leftover_press.py`). A
one-shot panel stops once answered and every view is lost at a restart, so a button outlives its
view and Discord would say "This interaction failed" with nothing recorded. `LeagueViewStore`
overrides discord.py's `dispatch_view`, a private seam of the library: it calls the library's own
dispatch, then repeats its two lookups, by message id and then by none, counting an item whose view
has stopped as no match, and starts `answer_leftover_press` in the background where nothing
matched. The answer admits the press as `LeagueView` does, then answers it as the core
specification says [COR-PAN-027, COR-PAN-028, COR-PAN-029, COR-PAN-031]: a private panel's text
becomes the refusal, and
Discord's refusal of that edit, or a public message, whose buttons others may hold live, is
answered privately. While the change queue is held the answer waits for the start-up, which
registers the live views as it goes, and a press still unanswered when the wait ends is told privately
to try again and recorded, the message left as it stands.
The store is handed the queue by the entry point (`hand_the_queue`), as a service is handed what it
uses. `install_leftover_press` replaces the connection state's store in `create_bot`, before any
view is added. *Rejected:* an `on_interaction` listener, which hears the presses a live view
answers too and cannot tell a stopped view from a live one. `test_leftover_press.py` runs a press
through the real `parse_interaction_create`, so that a library whose dispatch moved fails a test,
not a league.

**The framework's posts off the queue** are the exceptions of [ARC-PST-004], in `OutputRouter`,
`Replies.update`, which edits a member's acknowledgement or a command's reply lent to a
change, and `typed_turns`. A handler's post made outside a job is refused
(`posts_in_a_job`, raising `PostedOutsideAJob`, `framework/utils/in_a_job.py`).

### Posts kept as they should be

A module on this part does not post: it says what should be up, and the framework compares that with
what is up and puts the difference right. It writes a `PostKind` for each kind of post and a
`TimedStep` for each moment at which something is to be done, and its wiring adds them to the
`PostRegister`, which stops the bot from starting where one leaves part of its form out, takes
another's name, or would close a circle of kinds waiting for each other (`post_kinds.py`,
`post_register.py`). A queue, a subject and a fact are plain words to the framework [ARC-LAY-006].
*Rejected:* code for each event that changes a post, which left one up, missing or doubled wherever
nobody had written it for the event.

- **The comparison is made inside the save** (`ChangeQueue._compare_in`): after its writes, before it
  commits, on its connection, and the jobs are saved with the change. It is made after a save job, a
  saving step of a command made of steps, what a post records as it goes up, and a Discard. A save
  that names the queues it touched has those alone compared. The reply of a save job, or of a command
  made of steps, which keeps its own words, speaks of the posts it asked for in lines beneath.
  *Rejected:* a pass after the commit, which a stop could lose (`comparer.py`).
- **A kind reads once** for the queues in hand, and then answers subject by subject without the
  database. *Rejected:* a read for each subject (`post_kinds.py`).
- **A post's last issue says what may happen to it** (the states of `posts`): one discarded or
  deleted by hand comes back only for a fact that needs a new post, and an earlier one still up is
  not taken down until the last is up (`comparer.py`).
- **Four jobs put a post right** (`Poster`): put up, move, edit and take down. Each looks again as it
  runs, by the comparer's rule. A put up and a move read their channel then; an edit and a deletion
  work in the channel recorded with the post. A post is recorded as waiting before anything is sent
  (`PostJob.before`), and as up or taken down in the save that marks the job done
  (`PostJob.record`); a Discard saves what `PostJob.discarded` gives with it. An edit and a deletion
  hold nothing up.
- **Each message is sent under a tag** of its job, its place and how often that place has been
  deleted again, so that a try made in the few minutes Discord knows the tag is the same message to
  it, while a part the bot took down again, whose old tag Discord refuses, gets a new one. What
  Discord gives back under a tag is recorded with the facts first sent under it. The tag guards no
  later try, so the job keeps each message it does not know Discord took after a lost answer, with
  its tag, channel, time and facts. After a stop a put up or a move keeps one such note, standing
  for the whole post, and an edit keeps none. A refusal, and a connection never made, leave nothing
  in doubt. The log channel is told of one the job ends without getting back, and of a second copy
  that may stand [COR-QUE-102, COR-QUE-104] (`poster.py`).
- **A picture that fails becomes text in the same try**, where it cannot be drawn or Discord refuses
  it for its own sake (`FaultSorter.picture_alone`); where the text fails too, the next try draws it
  afresh. No queue holds a picture [ARC-PST-014].
- **A move** posts the recorded facts in the new channel, notifying nobody, as a new issue, so that
  the old one comes down as any post replaced does. What is left of a post somebody deleted a part
  of is copied message by message, not remade from its facts, and stays recorded as deleted in part,
  so that the deleted part is not brought back.
- **A deletion by hand is heard from Discord** (`deletions_cog.py`) and recorded by a save of the
  bot's own. The bot's own deletions are told apart by the record, what it takes down being marked
  as coming down first. Where one message of a post in several is deleted, the rest stands until the
  post is replaced or due to come down.
- **A message said once** (`say`) is a post of its own, whose facts are what was said, so that it is
  never worked out again from what the league now holds. A kind of post that names one
  (`PostKind.says`) has it go unsent once it no longer holds (`say.py`).
- **Nothing on this part is timed by the scheduler** [ARC-TIM-031]. `WakeUp` works out the earliest
  moment any kind has, the dispatcher sleeps no longer than that, and one save marks all that is due
  in `timed_steps`; each marked step is then a save of its own. Nothing is marked while the queue
  stands still or is held. A mark holds the time it was due, so that a moment moved later falls due
  again (`wake_up.py`). *Rejected:* a timer for each event, which every amendment, cancellation,
  restart and restore had to move, and which was lost or left running wherever one did not.

A bug in working out one post, one kind's reading or one step's moments leaves that alone, holds up
no save and no other, and is told once: again only after it has worked in between, or after a restart
(`comparer.py`, `wake_up.py`) [ARC-ERR-016]. The shared behaviour is held by
`tests/framework/test_compare_in_the_save.py`, `test_comparer.py`, `test_poster.py`,
`test_post_edits.py`, `test_post_moves.py`, `test_posts_deleted_by_hand.py`, `test_wake_up.py`,
`test_say.py`, `test_post_register.py` and `test_every_post_kind.py`.

---

## Errors and failures

Answers to `architecture.md`, "Errors and failures", which names each failure path and every
stated exception; each docstring there named carries its reason.

| Starting point | The code |
|---|---|
| A command, button or form | `LeagueCommandTree.on_error`, `LeagueView.on_error`, `LeagueModal.on_error` (`framework/utils/league_server.py`), each calling `report_failure` (`framework/utils/interaction_errors.py`) |
| A Discord event | `on_event_error` (`framework/utils/league_server.py`), attached by the builder with `setattr` |
| An autocomplete | `bounded_autocomplete` (`framework/utils/autocomplete.py`) |
| A change | `ChangeQueue._start` and `_run_step`, leading to `_stop`, or to `on_fault` or `on_check_fault` where the type gives one |
| A scheduled job | `_one_off_timer_job` (`framework/services/jobs/scheduler.py`), running the handler through `run_job` (`framework/utils/job_runner.py`), which logs the fault on the host and reports it to the log channel by `job_failure_line` |
| Working out a post, a kind's posts or a step's moments | `Comparer.compare` and `WakeUp.next_due`, which leave it alone and give it back (`Unworked`); the queue tells the log channel in the save |
| A start-up step, a module's switch read, a module's list of steps, the queue's start | `start_up`, each run through `run_job` and reported to the log channel by `start_up_failure_line` |
| The retry loop | `RetryCog.retry_loop`, running each cycle through `run_job` with a report that never queues, and `retry_service.attempt_delivery` |
| A background task | `start_background` (`framework/utils/background.py`), running the work through `run_job`, with a report unless the log channel is what failed or a line of the work's own closes it |

**The job runner never raises**: a fault in its report is logged on the host and dropped, since the
fault may be the one the report would write to, and a cancellation is no failure and passes through
(`test_a_report_that_raises_is_logged_and_the_runner_still_does_not_raise`). A caller gives it no
report where the work's own failure is what the log channel just refused (the router's member
warnings, the retry worker's own line), or where a line of its own closes the work (the factory
reset's clean-up). `start_background` holds each task in a set of its own until it ends, for the
reason `architecture.md` gives [ARC-TIM-025], and a task cancelled is neither logged nor reported
(`test_a_started_task_is_held_until_it_ends`,
`test_a_cancelled_task_is_neither_logged_nor_reported`).

**The retry loop guards each kept line in its own try**, as the core specification's [COR-LOG-024]
requires of a line that faults, so that one line's database fault neither stops the lines after it
nor the loop (`test_one_entry_that_raises_does_not_stop_the_rest_or_the_loop`). A cycle's fault,
whole or for some lines, goes through `run_job` with a report that posts through `post_own_line` and
never queues; the ids of the lines that faulted stay in the host's log. The catches of
`attempt_delivery` and of `_post_own_line` (which `post_own_line` calls) are of the third place
[ARC-ERR-017]: a line that cannot be delivered stays kept and counted for the next try, and the
worker's own line falls back to the host's log.

**`describe_fault`** (`framework/utils/interaction_errors.py`) words the kind of a fault in plain
words [ARC-ERR-007], taking them from `plain_words` (`framework/utils/fault_sorter.py`), which
`FaultSorter`, by which the queue sorts, uses too [ARC-CHG-044], so that there is one set of words:
that the bot could not read or write its database, that Discord refused or failed a request, that
Discord could not be reached or did not answer (an `aiohttp.ClientError`, a `ConnectionError` or a
`TimeoutError`, and no other `OSError`, which can be the host's own), or that the bot hit an
internal fault. `UPLOAD_FAULTS` beside it names what sending a file can raise; a picture file that
cannot be opened is kept out of the handlers that catch them, so that it is not blamed on Discord.
`failure_line`, `event_failure_line`, `job_failure_line` and `start_up_failure_line` each print it
in place of the exception, so that a command's, a button's, a form's, a setting's, a change's, an
event's, a timed job's and a start-up step's lines read alike and no Python class reaches the log
channel (core specification [COR-FLT-004]); the detail is the host's log's
(`test_a_job_failure_line_names_the_job_and_the_kind_of_fault`). `BOT_FAULT` sits beside it: the
words a line that sends a manager to the host uses for a fault in the bot, which a picture's remedy
reuses (core's `picture_remedy`; the framework holds no rule of what a picture's fault asks, and so
holds neither the converter's absence nor the sources).

`report_failure` never raises: its reply and its line are each tried on their own. Its docstring
gives the reason for the reply's words. Before the reply it asks `where_recorded` where the fault is
recorded [COR-FLT-014], which asks `OutputRouter.log_destination` where the log goes. The cost is
one read ahead of the reply, of the settings row the league's server check reads before every
interaction. A locked database could hold it past the three seconds an unanswered interaction has,
so it waits `AUTOCOMPLETE_TIMEOUT_SECONDS` at most
(`test_a_failure_reply_waits_a_second_at_most_for_the_database`). Where there is no log channel, or
the read raises, the reply names the host's log, which holds the fault either way
(`test_a_failure_with_no_log_channel_to_record_it_names_the_host_s_log`). *Rejected:* posting the
line first and wording the reply from its result, since `post_log` returns None both for a line kept
for retry and for one dropped, and a slow Discord post would use up the three seconds; and
`asyncio.wait_for`, which does not bound an aiosqlite read (`framework/utils/autocomplete.py`). The
tree steps aside for a command with its own error handler
(`test_a_command_with_its_own_error_handler_is_left_alone`). `on_event_error` drops the listener's
own arguments, which can hold a member's message, and never raises
(`test_the_event_error_handler_never_raises`).

**The framework's refusal and fault types**, each caught by name:

| Type | Where | What it is |
|---|---|---|
| `Refused` | `framework/models/refusal.py` | a refusal whose text the member reads; subclasses `ValueError` |
| `SwitchNotSignedUp` | `framework/services/switches/module_service.py` | a fault in the bot's assembly [ARC-MOD-012] |
| `StepFailedOnDiscord` | `framework/models/change.py` | a step's failure on Discord, carrying what the job keeps (the lines a picture was drawn with, each picture's label and notices, the index of the line holding them, for the try that posts, and the pictures never posted) and a clause for the stop notice |
| `GuildUnavailable` | `framework/models/change.py` | the league's server missing from the cache: a failure on Discord's side |
