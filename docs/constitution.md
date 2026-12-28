# F1 League Bot Constitution

This is what the bot stands for, whatever it is asked to do. It is short and general on purpose. The details live elsewhere: the specifications say what the bot does, and the design files say how it is built. Both are expected to agree with what is written here.

## The league and its people

### [PRI-001] The league decides, the bot carries it out

The bot never makes the league's choices for it. The league chooses who runs things, what is expected of its drivers and what happens when they fall short. When the bot acts on its own, it is following a rule the league set beforehand. When something could reasonably go more than one way, it leaves the choice to the league rather than guessing.

Leagues are run differently, and the bot doesn't insist on one way of doing things.

### [PRI-002] The league says who can do what

Everything the bot can do needs a certain level of trust, and it refuses anyone who doesn't have it. The league hands out that trust itself; running the Discord server doesn't automatically mean running the league. Anything that could wipe out a league, or destroy what it is built on for good, is kept for the most trusted people.

It makes no difference how somebody gets to an action: a button asks for the same trust as a command. And if the settings that control access break, there is always a way to repair them.

### [PRI-003] Everyone is treated the same

Two drivers in the same situation get the same rule and the same result. Rules are known before they matter, and when one changes, it changes for everyone. If the bot is slow, nobody pays for it: what counts is when they acted.

Nobody is punished until the facts are settled. Nobody judges themselves, whether that means letting themselves into the league or handing out or lifting their own punishment. When something is left to chance, the draw is recorded so that it can be checked.

### [PRI-004] One person, one driver

Each person is one driver in the league, even if they change Discord account or leave and come back. Their history stays with them.

### [PRI-005] Members' information is looked after

The bot only asks for what it needs to run the league, and members can find out what it keeps about them. That information isn't shown to people who don't need it, and isn't sent anywhere else unless the league has chosen that and told its members.

A member's history in the league always stays linked to them, so that it can be checked. Personal details that aren't part of that history, such as nationality, are theirs to give or keep to themselves.

## Making changes

### [PRI-006] Nothing happens in secret

Every change to the league leaves a record: who made it, what it was before and what it is now. Attempts that were refused or went wrong are recorded too. This applies to everyone, however much the league trusts them.

The record names who made each decision, so that the people running the league can trace it if somebody complains. Nobody else sees that name. When the bot announces a decision, it says what was decided and any reason given, but not who decided it. That way the people running the league stand together, and nobody is singled out for criticism.

### [PRI-007] Say no early, and say why

The bot checks a request before it changes anything, and turns it down as soon as it knows it won't work. It explains what is wrong and how to fix it, in everyday words rather than codes or technical errors. If several things are wrong, it lists them all at once. If there is too much of something to fit, it says so instead of quietly leaving some out. When the fault is the bot's own, it says that too, and doesn't blame the person who asked.

### [PRI-008] No half-finished changes

A change is either completed, undone, or paused until someone decides what to do with it. If something goes so wrong that none of those is possible, the bot says so and says what may be left over. It never says that something worked when it didn't.

If the bot stops, nothing the league has settled is lost. When it starts again it picks up where it left off, and catches up on whatever still matters. A problem in one place doesn't spread to things that have nothing to do with it.

### [PRI-009] Plans change

Real leagues move races, swap tracks and cancel rounds. They can do that in the middle of a season without starting over and without anyone fixing data by hand. When the plan changes, everything that depended on it is updated too.

### [PRI-010] History is kept

Once a season is over, its record is kept for good and never changed. While a season is running, mistakes can be corrected, and every correction goes on record.

## How the bot is put together

### [PRI-011] One bot, one league

Each league runs its own bot. The bot works for that league only, and everything it stores belongs to that league.

### [PRI-012] Divisions are separate

What happens in one division doesn't affect another. Each has its own calendar, its own results and its own drivers.

### [PRI-013] Modules are optional

The bot always includes what every league needs. Everything else is a module that the league can turn on if it wants it. A module does nothing until it is turned on. Turning it off keeps its settings, and anything that doesn't depend on it carries on.

### [PRI-014] Every fact has one source

Each fact is worked out in one place, and everything else reads it from there. Work it out again from the same information and the answer is the same.

Messages and pictures only show facts; they never decide them. If a picture can't be made, the league still gets the information: the bot sends it as text, or tells someone what needs fixing.

### [PRI-015] Everything in its place

The league chooses where each kind of message goes, and the bot doesn't post anywhere else. If the league picks a new place, the messages still in use move there too. A private answer goes only to the person it is meant for, and a reason given in confidence stays private. The bot only notifies the people a message concerns. Messages that are out of date are replaced, removed or marked, and buttons that no longer do anything are taken away.

### [PRI-016] The league chooses how it looks

A league can change how the bot's pictures look without touching the bot's code. What comes with the bot is only a starting point and uses no real team's or league's branding. Updating the bot never overwrites what a league has made for itself.

## Working on the bot

### [PRI-017] Decide, write it down, then build

The bot doesn't grow by accident. Whoever maintains it agrees on what a change will do before building it, and sorts out any clash with what is already there. The decision is written down along with the reasons for it, so that the next person to look after the bot doesn't have to guess.

### [PRI-018] Try it before a league relies on it

Every change to what the bot does comes with tests that show it works, and new versions are normally tried out from start to finish before leagues get them. The tests check how the bot works, and nothing else. The bot can also run a practice season, which follows the same rules as a real one and is kept apart from it.

### [PRI-019] Write each rule once

Each rule is written in one document, and the others point to it. The specifications say what the bot does, the design files say how it is built, and the guides explain how to use it. This document holds only the principles. A rule about a single module doesn't belong here.

## How this document works

By default, the constitution comes first: if another document disagrees with it, the other document is the one to fix. But the constitution can be wrong too. If following it would lead to the wrong result, the answer is to say so and change it openly, not to ignore it or work around it.

Each principle has an identifier of its own, such as PRI-008, which never changes. A new principle takes the next one, and the identifier of one that is removed is never used again.

Changing it takes an ordinary pull request, approved by the project's maintainers. The pull request explains why, and updates any other document that is no longer true because of it. There is no version number or list of past changes here, because git already keeps both.

Every pull request is expected to respect these principles. If one goes against a principle on purpose, it says so and explains why a simpler way wouldn't work.
