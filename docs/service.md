# The service

The service is the process that runs all day on the Mac. launchd starts it at login and again after a crash. It takes your messages from Telegram and from terminal chats, runs one chat at a time beside one coding session and one job, sends the replies, and runs your jobs at their times. This page says how it behaves, and what to do when something goes wrong. The commands are in the README.

## What it reads

| What | Where | When it is missing |
|---|---|---|
| The settings | `lamplighter.toml`, with its `[service]` section of your limits | The service does not start |
| Your settings and your paired phone | `<store>/owner.toml`, written by `lamplighter telegram pair`, which keeps the settings already there | No Telegram channel, and times in UTC. `status` and the log say so |
| The bot's token | The Keychain: service `lamplighter`, account `telegram` | No Telegram channel |
| The heartbeat's ping URL | The Keychain: service `lamplighter`, account `heartbeat` | No ping. `status` says `Heartbeat: not set up.` |
| The jobs | The `jobs` table of `<store>/state.db` | No jobs |

`owner.toml` holds `v = 2`, your `zone`, `default_mode` (the permission mode a new chat starts in: `auto`, the default, where your rules decide; `ask`, where every change asks; or `read_only`, where every change is refused), `notices_to_phone` (true unless you set it false: whether a notice that needs you is copied to the phone), `day_follows_zone` (false unless you set it true: whether the spending day below turns at your zone's midnight rather than UTC's), `stay_awake` (false unless you set it true: whether the Mac is kept from sleeping while it is on power), `paused_since` (when you paused all work, and left out while it is not paused), `trace_port` (the trace viewer's port on 127.0.0.1, in place of the one in `traces.phoenix_url`; it moves only an address on this Mac, and Phoenix's agent, `lamplighter traces viewer`, listens on it at its next start: an agent written before it ran the start script itself, so run `lamplighter service install` once to take it up), and the paired account as `telegram_user_id` under `[phone]`. A key the service does not know makes the file unreadable, so a misspelt setting is not silently left at its default. A file from before, with `v = 1` and the account and zone at the top, is still read, and is written in the new form the next time it is saved.

A token or URL of the wrong form counts as a missing one. The log says which item and that its form is wrong, never its value.

## One session at a time

Three workers run at once, one for each kind of work, and each runs one turn of one session at a time. The first has your chats, and what you write under a job's result, since you wait for its answer. The second has coding sessions and coding jobs, which work in a copy of a repository. The third has everything else that runs in the background: jobs, and the runs that try out a change to a skill or a check. So a job or a long coding turn never keeps a chat waiting. Each worker takes a session with a message waiting first, then any other session with work waiting, then the job runs by their due times, each group oldest first.

A chat and a job may both change the work folder, so each change there waits for the one before it: a command or a file change begins only once the last one's result is saved. One that had to wait is decided again first, so a pause or a change of mode made meanwhile holds. An undo that a kill cut off is finished before any background work begins.

A model that runs on this Mac answers one request at a time. So a chat's turn takes the Mac's models from its first call of one until the turn is over, and any other run's call that is on its way there is dropped. That run saves `model_gave_way`, does nothing more until the chat's turn is over, and then asks again. A dropped call does not count to a run's step limit. A run on a hosted model goes on beside the chat.

Chats take turns, and your answer to a question goes before them all. A chat that is working when you answer another chat's question stops after the step it is at, a model's reply or a tool call. The answered chat then has its turn, and the one that stopped goes on from where it was.

**Pause everything** holds all work but your chats: jobs, checks and coding work. Each run stops before its next step, and nothing new starts. A call of a model on this Mac is dropped at once. A call of a hosted model, a command or a message that is already going is let finish, and its result saved. A chat, a stop, an undo and your answer to a question all work as ever: a yes is saved at once, and what it allows runs once you resume. The pause is saved in `owner.toml`, so it lasts over a restart until you resume. Then the runs that were stopped go on first, and the jobs whose times went by are caught up as after a sleep.

With `stay_awake` on, the service keeps the Mac from sleeping on power, through `caffeinate -s`, so jobs run on time. The display may still sleep, and on the battery the Mac sleeps as ever. It lets go while all work is paused and in safe mode, where nothing would run.

The sender sends the outbox's rows in order, one at a time. A send that fails is tried again later, and one that keeps failing is given up and logged. Each row has an id worked out from what it answers, so a reply put in twice, as after a kill, is kept once.

## The terminal

`lamplighter chat` attaches to the service when it runs, and `lamplighter code <repo> [--base REF]` only through it. The code command starts a coding chat on a new session and prints its id. The first line you type is the task, and it alone asks for the copy, as `/code` does on Telegram. A stop typed before it asks for nothing. Once that line is saved, carry the session on later with `lamplighter chat --session <id>`. With the service down a chat refuses a coding session, as it has no coding lane and would work outside the copy. While a run of the session is working, in either lane, an attached chat shows no prompt until the run ends. `lamplighter code list` reads the copies itself, and asks the service which session's open run holds each one: with the service down none does. In safe mode, and while the service is starting, before it has read the runs a kill left open, it is refused. `lamplighter code diff <id>` reads only the copy, so it works with the service down: it shows the change of the copy's newest save from its base, or why that save did not go through, with every character a reader could not see written as its code point, and says so when the change was cut for length. `lamplighter code discard <id>` goes through the service only, so that no run works in a copy as it goes. It is refused while an open run holds the copy; as `code list` is, in safe mode and before the service has read the runs a kill left open; and with no `[code]` table or a git that refuses coding sessions. Otherwise it shows the size of the copy's newest save and asks you to type the id again: anything else discards nothing. The coding lane then discards the copy between its turns, after checking again that no run holds it and that its newest save is still the one you were shown: the same commit, or for a save that did not go through, the same reason, so the command may wait for a coding turn to end. Once you have typed the id, the discard goes ahead even if you leave. Each session in the copy can take no more messages: its next run is refused, since its copy is gone. A stop of the service ends a discard still waiting or part way, and the command then says to run it again: a discard of a copy already discarded finishes what a cut-off one left, and otherwise does nothing more. `lamplighter review <repo> <number> [--base BRANCH]` starts a review of that pull request on a new session, through the service only, as `/review` does on Telegram: the service puts the session's first line, `[Review pull request #<number> of <repo>.]`, so the review starts at once, with no line of yours, and the chat shows no prompt until the review's first reply. It is made against the branch `--base` names, or the repository's default branch. A number must be a whole number from 1, in plain digits. The service refuses a repository not in your code settings and a base that git does not take as a branch's name, before any session is made, and refuses the command in safe mode, as it does `lamplighter code`. A repository with no remote or no GitHub name is refused when the review starts, which closes its session, as a refused coding session's is. `lamplighter code --workspace <id>` starts a new coding session in an existing copy, through the service only, and takes no repository or `--base`, since the copy's own request names them. The service refuses an id it made no copy for, a copy discarded or never finished, and a copy an open run holds: carry that session on where it was started instead. A copy a model on this Mac worked in is refused when your main model is elsewhere: open its chat in the Mac app and give that chat another model, which sends the copy with it. As `code list` is, it is refused before the service has read the runs a kill left open, and as `code discard` is, with no `[code]` table or a git that refuses coding sessions. The new session's first line asks for the copy with the request in the copy's record, so the coding lane hands it the copy as it is, with its saves. If another session's run took the copy after the check, the first line waits for that run to end. A command in a copy can leave a process running that quits its process group, out of reach of the kill at the command's end. So after each coding turn the coding lane kills every process still behind that copy's wall, a discard does so before it removes the copy, and a create does so before it removes what a failed or cut-off create left, which it keeps while some may still run. When some may still run after 5 seconds of kills, the turn stands and the log says so, and a discard removes the copy all the same and says so, and the run of that discard at each start ends them again. At each start, once it has read which runs a kill left open, and before the coding lane's first turn, the service kills what is left behind the wall of each copy not discarded, as no run is going yet, and logs each copy where some may still run. It then runs again the discard of each copy that was discarded, which finishes what a kill or a failure cut off and otherwise does nothing, and logs one line for each ready copy no open run holds. The status says how many there were, or that they are not counted yet, which it also says when the copies could not be read. A copy waits there between its session's messages, so nothing is removed for being unused. At the same point, before it reads the copies, it clears each run of the tests that a stop of the service cut off: it kills what is left behind that run's wall, then removes its wall files and its folder under `checks`, and logs each run where some may still run, whose folder it keeps for the next start. A folder a copy's cache fill left there is removed the same way, which does no harm, as a fill makes its folder again. Chats, Telegram and the sender run meanwhile. Safe mode does none of this, and its status says nothing of the copies.

## Telegram

Only the account in `owner.toml` is answered. Messages from anyone else are dropped and counted in `status`.

| You send | What happens |
|---|---|
| A message | It goes to your current session, or to the session of the message you reply to |
| A photo, or an image sent as a file | It goes to the session a message would, with its caption as your words. An album is one message. A caption is never read as a command. An image of more than 20 MB is not read, as Telegram gives a bot no larger file. When one cannot be opened, or has not downloaded after four tries, you are told, and none of that message is read |
| `/new` | A new session, from your next message on |
| `/code <repo> <task>` | A new coding session, as `/new` makes one, whose first message is the task, in a copy of the repository named `<repo>` in your code settings. Your next messages go to it. With no code settings, or a name not in them, it is refused and takes no more messages: each message after is answered that it was not read, until `/new`, another `/code` or a `/review` |
| `/review <repo> <number>` | A new review session, as `/new` makes one, for that pull request of the repository named `<repo>` in your code settings, against the repository's default branch. The service fetches the pull request, makes a copy at its head that the review only reads, runs its tests when the branch is the repository's own and not a fork's, and starts the review with the change, each hidden character shown. The review is its reply, and it asks you before it writes or comments on a pending review on GitHub. Your next messages go to it. A repository with no remote or no GitHub name is refused, and the session takes no more messages, as a refused `/code` does. Words of another shape, or a name not in your code settings, are answered with why, and leave your current session as it was |
| `/status` | The status text |
| `/workspaces` | The list of copies, as `lamplighter code list` gives it, with the session whose open run holds each one. In safe mode it lists none, since which runs hold a copy is read only once the service runs them |
| `/stop` | Stops the run that is working |

A question for your yes comes with the buttons `Yes` and `No`. Pressing a button answers it. A typed `yes` or `no` answers nothing: you are told to use the buttons, since a typed word is easy to send by mistake. Any other message sets the question aside, and the run carries on with your message.

Some questions need their four-digit code, not a press: an action that cannot be undone, and anything others can see. One question may be for several changes of a reply: it lists each, and one yes runs them all. Such a question has only the `No` button and shows the code. Type the code as a message to say yes once. A forwarded code is outside text and never counts. A question that sets up a job, or gives Lamplighter more power in another way, is answered yes only in the app on the Mac: here it has the `No` button and no code.

## Jobs

Each job is one row of the `jobs` table in `state.db`. The README lists what it holds. The service reads the jobs at each tick, every 15 seconds.

- A job is checked by the same rules however it is saved: from a chat, from the app or from a form.
- A change names the job as it was when you looked at it. If it has changed since, nothing is saved and you are told.
- A job is read against the clock. A pause with a date is over when that day starts in the job's zone, and a job with a last day has ended when that day is over there. Nothing is written when the day comes.
- A repository or a model that a job names may be gone from your settings. The job stays readable, and each occurrence is refused with that reason until you change the one or the other.

Each time a job is due, the ledger in `state.db` gets one row for that occurrence, and the job runs in a session of its own. Its first message tells the model that nobody is watching. Your yes to the job, when you set it up, holds for each of its runs: they read, write drafts and other changes that only you see and an undo puts back, and run commands in the work folder, without asking again. That holds for a tool you said to ask first about, and in an account an organization runs, since the job names the tool. A command can't write in any `.git` folder then. To let a job commit, give it a repository to code in, or add a rule for the command. What the yes doesn't cover, such as a message to someone, is put aside while the run goes on, and the run's reply says so. Once the reply is out, a short follow-up in the same session asks you about what was put aside, all at once, and waits up to `wait_hours`. After your yes it makes the changes and says how they went. A read is never asked about: one that may not run, such as a search with a private detail in it, is left out, and the reply says what is missing. The reply goes to the job's `channel`: Telegram, or the terminal, where it waits until a chat attaches to the session. The reply of a job's run holds what the model wrote on its way as well, but for a text that a later one tells again, each line of it with the same numbers and names. The app still shows such a text among the run's steps.

A job may send by itself to a place you agreed to, such as one Slack channel or one email address. You name the place when the job is set up or changed, and Lamplighter asks the account what the place is called before it asks you, and again after your yes. An email address has no other name to ask for, so you are shown the address itself and no name that somebody gave it. It makes no such look where you said to ask first in that account. A job can name 10 places at most. The job holds the tool, the place, its name and the most messages for one run, 1 unless you say more. The message goes out in the follow-up, after the reply, and only when the run did all it was asked and its check found no fault. Before that the text is read twice. The model the job ran on goes through everything the text says, beside all that the job read: what it rests on, and whether these people were meant to be told it. Then code looks for what a model may miss, such as a door code, a number nobody wrote, an amount of money, a link or a call to everybody. For an account an organization runs, it also looks for words that only another account gave. A text that is held is written once more, and one that is held again is put to you with the reason. So is one that the job's run wrote, when it is held and the model then drops it. After a run that could not finish, or whose check found a fault, nothing goes out by itself, and the question says why. A first text that is held only for a word that stands nowhere in what was read does not count for this, so three texts are read at most. You are asked as for any other change when the call says more than the place and the text, which for an email is the subject and the body, when the limit is reached, when you said no to a text for that place, when the text is six hours old, when you wrote in that chat, when the job was paused or its words changed since, or when it read more than 40,000 characters. New words for the job take its places away, and so do another skill and taking the account away. Your own rules and the modes Ask and Read only still count. Each run is told the places in its first line. Today Slack's messages and new emails can go out this way. An email goes to that one address: with a copy to somebody, or as the answer to another email, it asks.

You can reply under a job's result, and the model is told that your message is about that job. Your reply starts an ordinary chat run in the job's session: it has your chats' accounts, limits and tools, and not the job's. A job's session has the permission mode the job gave it. When your reply starts, the session moves to your default mode if that one is tighter, and a repair of the job after it runs in the job's mode again. A mode you set there yourself stays. A reply under a job kept on this Mac stays on the model on this Mac. A message you send while the job still works joins the job's run. A message you send while a follow-up asks you something ends the follow-up without making the changes, your message is answered, and what is still undone is asked about again after that.

A chat can start on a job or on a saved fact. The app sends only which one it is, and the service looks it up. The model is told that your message is about it, and a fact's own words. A chat on a job or fact kept on this Mac is kept there too, unless you send it to another model, which the app asks first. A job or fact that is gone starts no chat.

When the Mac was off or asleep through several occurrences, only the newest runs, as a catch-up, and only when it is at most `catch_up_hours` late. The others are written to the ledger as skipped, with the reason. A job never runs twice at once: an occurrence that comes due while the last one is still open is skipped as `overlap`. A question that waits for your yes after the reply doesn't hold the next occurrence back. When the next one asks about the same thing, its question takes the older one's place. A coding job's question holds the job's copy, so the next run ends it as it starts, and asks again if it still needs to.

A job kept on this Mac runs only on a model there. A job is kept when a chat on such a model set it up, or when a run of it starts on one. Giving it a model elsewhere asks for your yes. When none of the models it may run on is answering, the occurrence is refused, and the job's session says so. A model that is gone is told at once. One that is only slow to say it is up, as on a Mac that builds something beside it, gets 15 seconds, before a chat's run and before the start of a job kept on this Mac alike.

A job can name one skill for its runs. Each of them is then told to load that skill first, as a message is when you pick a skill for it. A repair is told again, since a long first attempt may have been summed up without the skill's text. When no skill of that name is in use, the occurrence is refused and the notice names the skill, since a run without it would do the work another way and not say so. A rehearsal you ask for is refused the same way.

A job's runs may call only the connector tools it was given, and those tools are loaded from the start, since nobody is there to load them. Their servers' descriptions are outside text, so such a run starts as having read outside text, and a question it asks is marked so. The other tools of their sets, and every other server, stay out of its runs. Before a run starts, each server whose tools the job names must be reviewed, not held back, and offer at least one of them. A tool you switched off since the job was saved is left out of its runs. Each server that needs a sign-in must have one that lasts through the run: its seconds from the start, and one wait for your yes. When any of these fails, the occurrence is refused, and the notice says which tools are missing, which server to review, or which server to sign in to again. A server that cannot be reached at that moment does not stop the run, since it may answer by the time of the call.

### New email

A job can start when new email comes into a Gmail account that it uses. The service asks Gmail every five minutes, and no model runs while there is nothing new. It asks Google's own address, and only for an account that signs in at Google itself.

- All the mail that is new at a look starts one run. The run's first line names each message by its id, and holds no sender, subject or word of it: the run reads the mail with the job's own tools, as text from outside. A look names at most 40 messages, and says about how many more there were.
- Each job has a mark for each account, up to where its mail was looked at. The mark moves in the write that starts the run, so a crash at any point loses no mail and starts no second run for it.
- Each account starts at most one run of a job every five minutes. Several jobs on one account each have their own run, so a daily limit is what bounds the cost of a busy inbox.
- Mail that comes while a run of the job is open, while the job is paused, while it could not run, or after one of the day's limits is reached, waits. It starts the next run. Mail from before the job was set up never counts.
- What you sent, drafts, spam and the trash are not new mail, so a job that writes a draft does not start itself.
- A run that new email started reads a web page only when its address stood in the job's words, the mail or a search's result. A stranger chose that it runs and what it reads, so an address that the model makes up must not carry your mail out.
- When it can't look, you are told: at once when only you can mend it, such as a Gmail API that is off, and after a day for a network that is down. An ended sign-in is told as for any job.
- A list of senders says what you want to hear of, and not whom to trust. Anyone can write any name in an email's From line.
- A job that new email starts has no wake test and no pages to watch, since either could use the mail up with no run to read it.

### Asking for a job

In a chat you can ask Lamplighter to set up a job, and it may propose one with its `propose_job` tool. That always asks for your yes, whatever the rules in `lamplighter.toml` say, and the yes is given in the app on the Mac. A job can do things later with nobody watching, so it is never left to a rule or a slip of the thumb.

- The job carries the session's marks, which the service puts in and the model is never asked for. A job from a chat kept on this Mac is kept there too, and one from a session that has read text from outside starts its runs as having read outside text, so its questions ask as that session's would. The job also keeps which chat set it up, so its page in the app can open that chat.
- The proposal may name one skill for the job, and a chat can change a job's skill or take it away. The skill must be in use, and a job that gets another one always takes your yes.
- Its replies come on this Mac, unless you ask for them on your phone.
- It names the connected accounts its runs use, and a run can use no other. The job is saved with each account's tools as they are then, and the question shows them. In a run a read goes ahead by itself. A change that no rule of yours allows, such as a draft, is asked about once the run's reply is out.
- A job with times says its days too, all seven for every day, so the question shows them.
- A job that could not be saved, such as one with an id used before, is refused before you are asked, so no yes is for nothing.
- An id that a job has run under is never used again, even after that job is removed, so a new job never mixes with an old job's rows.
- The brief can be about 3,300 characters, since it is shown whole in the question. The form on the Jobs page takes 4,000.
- The bench never says yes to a job.

The card says what the job does by the first sentence of its brief, then when it runs, what it may use and where it sends. The whole brief, the check and the wake test stand behind **Show the full text**, and the card takes a yes only once it holds them to their end.

The job is saved in one transaction, after its check and its wake test are written to the checks folder.

### Checks that live in a chat

A check watches one thing and tells you when it matters. Example: "I'm away for two weeks. If Rosa or the building office emails about the lease, tell me." It is a job with a `watch` and no page of its own. You set it up in a chat with `set_up_check`, it speaks in that chat, and all checks are listed at the foot of Jobs.

- A check reads email of one account, or web pages, and not both. Code works out the job's times, tools and brief from `watch`, so what its card says and what is read can't drift apart. `change_job` and the job form refuse a check.
- The model may ask you three questions in a row at most, in any chat. A fourth is refused, and it goes on with its best guess.
- **Start** is a plain press and no touch. A look can only read what is connected and tell you, and it changes nothing.
- `change_check` works only in the check's own chat. A change that makes it tell you more, sooner or for longer is made at once, with Undo, unless the chat asks before each change. One that reads something new or can tell you less asks first. A mail that talks the model into something can then never quietly silence a check.

Each look is a run in a session of its own, which is shown nowhere. It has read tools only. A look at email has the mail of its account, and also the calendars when it looks for anything that can't wait. A look at pages has one tool for the web, which opens the check's own pages and the addresses they link to, and nothing else. Your yes to the check covers these reads, as a job's does. One that would still need you, since its app asks about a read that others see, is refused and never asked. A look at email also starts when new email comes, as "New email" above says. It ends with `end_look`, which holds what it found. A look that never calls it has failed.

What a look found is saved in the `findings` table before the occurrence is settled, with ids made from the occurrence, so saving it twice saves it once. At each tick code decides what is told now:

- A topic is told right away or at the time you gave. One you must act on before that time is told at once.
- From 10 PM to 7 AM only what is due by the end of the next day is told, unless you said otherwise. The rest waits for 7.
- A check that reads email from anyone tells two things a day at most as they come. The rest comes in one message at 7 the next morning, except what would be too late by then.

The service writes what was found into the check's chat as one whole run, in one write, with no model. It waits while that chat has an open run, but the notification and the Jobs list don't wait. After a kill at any point the next tick sees what is there and does the rest.

A failed look loses no mail: the next one gets everything since the last good look. A look at email is tried again after 5 minutes, then after an hour, then every 6 hours. The chat gets one message after two failures in a row, and the next only after a good look came between.

When a look says that the words of the check's end hold, its card asks "This looks finished", with **End it** and **Keep going**. Only you end it, since a mail's author could otherwise switch a check off. A check stops while its chat is deleted, and goes on when the chat is brought back.

### Changing a job

You can change a job on its page or in a chat, which asks with a card that shows only what differs: each thing as it is and as it becomes, and of the brief only the sentences that go and come, or the new one whole when it keeps none of the old.

- **Its model.** "Runs on" on the job's page gives it another model with one press, and in a chat you say which. The next run uses it. A run going on keeps the model it has. A job kept on this Mac is given a model elsewhere only after you were told whom what it has done is sent to.
- **Undo the last change.** The job's page has it in its menu, and the chat that made the change has it under the reply. It puts back what the last change moved, asks first with what comes back, and is a change too, so undoing again brings the newer setup back. Whether the job is paused or over stays as it is. It says no when the job could then never run: its old model or skill is gone, or its old time has passed. Where the older setup lets the job use or send to more than it may now, it takes the same stronger yes as any such change.

### When a chat offers to keep going

When you ask a chat much the same on the same weekday in three weeks, the chat can offer to do it every week. The offer is one line under the last reply, with **Keep going with this** and **Not now**. A yes is a message of yours, and the job it leads to asks on its own card, as any job does.

A model on this Mac writes what next week's request would be, what it would need from you, and what would end it. Code decides from that. Nothing is offered when it would need something new from you each time. What ends gets an offer with its end, such as "until your parcel has arrived". With no model on this Mac nothing is offered, and no words of a chat leave the Mac for it.

There is at most one offer a day, never the same one twice, and none for four weeks after three noes. No offer shows at all until you've marked four repeats in `lamplighter offers` and wanted three in four of them. That command shows what your chats would have offered.

## Reminders

A reminder is for what you do yourself, and a job is work Lamplighter does. `set_reminder` puts one in your own Reminders app, in your usual list. It asks nothing first, unless the chat's mode asks before each change or the chat uses a skill someone else wrote, and **Undo** under the reply takes it out again. The words that say when must be yours or stand in what was read, and the day must fit them.

macOS asks once whether Lamplighter Reminders may use your reminders. That is a small app inside the Mac app, since macOS lets a program into Reminders by the app it belongs to. Without the Mac app the tool isn't there.

## Copies of a document in other apps

**Send or save**, over a document in the Mac app, puts a copy in Google Docs or Notion or into an email, after a question that shows where it goes, and opens one in Word or Pages on this Mac. A copy never changes the document here.

What you then change in Google Docs, Word or Pages can come back. Lamplighter looks at the newest copy when you open the document and when you return to the app, and it asks Pages only when you press **Look for changes**. It shows each change beside what the document says now. Nothing goes in until you press **Take them in**, and then only what is ticked, as one new version. A change to a part that you changed here too starts unticked. A changed chart or diagram isn't read back.

Pages keeps a document of its own, so it is asked for it by a small app inside the Mac app, Lamplighter Pages. macOS asks once whether that app may control Pages. The files that Word and Pages open are in `~/Library/Application Support/Lamplighter/Opened`, and one that nobody changed for 30 days is removed when another is made.

## Limits

There is no limit on what a run or a day may use unless you set one, in the app's settings under Usage or in `[service]` in `lamplighter.toml`. One set in the app holds at once, and one written in the file after a restart. Your limits are in no config, so putting an earlier config back in use never changes them.

| Key | What it limits |
|---|---|
| `daily_dollars` | What model calls may cost in one day |
| `daily_runs` | The runs started in one day |
| `run_dollars` | What one run may cost |
| `run_seconds` | How long one run may work, its model calls and tool calls together. The time it waits for you does not count |
| `run_steps` | The model calls one run may make |

A run that reaches a limit stops before its next model call, its work so far is saved, and it says which limit it was. A run past `daily_runs` does not start. A job may have limits of its own, which hold in place of yours, higher or lower.

With no limit a run ends when the model gives its answer, when you stop it, when a model call fails and no other model can take over, or when it makes the same call, or goes round the same few calls, again and again and gets the same results. It also ends when one tool has refused its calls four times in a row, it was told so, and it calls that tool again. The answer then says what could not be done.

A day is the UTC day unless `day_follows_zone` and a zone are set in `owner.toml`, and its count starts again at the next midnight. The count is worked out from the saved events of the day that holds now, so changing the setting moves the day's start and resets nothing. A day can pass its limit by at most the model calls that were already in flight.

## Status

`lamplighter service status`, or `/status` on Telegram, shows what the service is doing: since when it is up, what is running, the question waiting for you, the next jobs, today's spend and runs, against your limits if you set any, the heartbeat, and whether Phoenix and the model on this Mac answer. On Telegram a job kept on this Mac is named `a job kept on this Mac`.

When the service is not running, `service status` says when it was last alive, from its heartbeat file, and the state of each launchd agent.

## The heartbeat

With a ping URL in the Keychain, the service pings it every 5 minutes. A service of [Healthchecks.io](https://healthchecks.io) then tells you when the pings stop, which is how you hear that the Mac is off or the service is down.

## Safe mode

When the service has started three times within 10 minutes, or five times within an hour, it starts in safe mode. It keeps taking your messages into the inbox, but runs nothing: no run, no job, no resend. Each message you send gets a note that it is in safe mode, and the heartbeat pings its fail URL, so you hear of it.

To leave safe mode, read the log, fix the cause, and run `lamplighter service resume`.

## The log

`~/Library/Logs/Lamplighter/service.log`, kept to 5 MB with three old files. Every line is scrubbed of the API key, the bot's token and the ping URL. A line names a session, an occurrence or a kind of failure, never a message's text or a Telegram id. When a run finds the model on this Mac down, the line says which part of the check failed. What Python itself writes when it crashes goes to `service.out.log` beside it.

## Traces

Every run is sent to Phoenix, the trace viewer, on this Mac as soon as its steps end, with nothing to switch on. `uv run lamplighter traces export` sends whatever is not there yet. Open the viewer from the app's Developer page, or at `traces.phoenix_url`.

A run is one trace, named by what started it, such as `chat message` or `job`. Under it is each step with the model it asked and the tools it ran. A model call shows the exact messages it was sent, the tools it could use, and its reply. A tool call shows its input and its result. The Metadata card gives the cost, the tokens, and the share of tokens read from the cache, as `lamplighter report` counts them. Phoenix's own "Total Cost" is worked out from a price list of its own, and is $0 for a model that is not on it.

A chat is a session there, and its page shows every turn of the chat. The session has the chat's name and eight characters that tell it from another chat of the same name, such as `Flights to Lisbon (3fa2b91c)`. A job's run has the job's name and the day, such as `Morning news, Dec 24 (90ab12cd)`. Each folder of chats is a project. A chat in no folder is in the project `Chats`, and a job's run in no folder is in `Jobs`. With `project` set under `[traces]`, everything goes to that one project.

Phoenix can't rename or move what it holds. So a chat that you rename or move, and each chat of a folder that you rename, is deleted there and sent again. What you noted on it in Phoenix goes with it. A folder's old project is deleted once nothing is left in it. If Phoenix stops just then, the empty project stays, and you can delete it there. Traces sent before Phoenix had folders stay in the project `lamplighter` until their chat is renamed or moved. `uv run lamplighter traces reset`, then `traces export`, sends every chat again to where it belongs now.

A trace holds what you and the agent said, so:

- It is sent only to `127.0.0.1`. With any other address set, nothing is sent.
- It is scrubbed of the same secrets as the log before it is sent.
- Deleting a chat deletes its traces the next time Phoenix answers. A chat you bring back within the 30 days is sent again. The export you made of the chat stays.
- The viewer refuses a request made to any name but `127.0.0.1` or `localhost`, and its page may load nothing from other hosts.

Text the store no longer holds cannot be shown. The span then says so in its place.

## Stopping it

`lamplighter service stop service` stops the service politely: it stops taking messages, cancels the run in flight, and gives the sender 5 seconds. Everything it saved is safe after a kill too, so the next start carries on from where it was.
