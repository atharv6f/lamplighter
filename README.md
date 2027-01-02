# Lamplighter

Working name. An always-on personal agent that runs on a Mac. It takes chores from a phone (Telegram) or a terminal chat, runs scheduled jobs, and checks its own results.

The harness is written in Python, with Claude writing the code and its author reviewing it, to learn how one works.

## Status

Model access is built: one interface for asking a model for a reply, a scripted model for tests, a client for Anthropic's API, and a way to record calls and play them back.

Saved state is built: a log of every session's events, a ledger of the actions the agent takes, a store for large files, an inbox for incoming messages and an outbox for replies. They are kept in one SQLite file and a folder of files, and they survive the process being killed at any moment.

The agent loop and a terminal chat are built. The loop asks the model, runs the tools it asks for, and saves every step before the next, so a run cut off by a kill is carried on at the next start. It goes on until the work is done, you stop it, or it reaches a limit you set, runs at most 32 calls of one reply, and can be stopped. A reply its record doesn't bear out, such as one that says a file was saved when none was, goes back to the model once before you get it.

Eight tools are built in. `read_file`, `write_file` and `edit_file` work on files in one folder, the work folder, and `read_file` reads PDFs too. `search_files` searches it, `shell` runs one command line in it, `web_search` finds pages on the web, `web_fetch` reads a page or a PDF from a public web address and gives it as Markdown or text, and `read_output` reads the rest of a result that was too long to give whole. When a model in the settings sees images, `read_file` opens them too, `zoom_image` gives a closer look at one part of an image in the chat, and `look_at_page` shows one page of a PDF you added. For a question that needs several sources, `research_web` starts a researcher, a separate run that searches and reads on its own and reports back with the address of each page. In a chat the service runs, `search_chats` finds words in your past chats, and `read_chat` reads one of them, such as one you linked in a message. `look_at_use` counts what your chats and jobs took, such as time, money and tool calls. What a chat on this Mac's own model holds is found and read only by another such chat. The app shows you what was left out. A change to a file goes through the action ledger, so after a kill the agent checks whether it happened and never makes it twice. Commands run inside macOS's sandbox: they can write only in the work folder and a scratch folder, cannot read your home folder or the store, and have no network.

`web_search` needs no account and no key, and works the same with a model on this Mac as with a frontier one. It asks Parallel, and Keenable when Parallel cannot answer. Each gets the query and nothing else from the session, and its terms let it keep queries and train on them. So the code reads each query before it goes. An email address, a phone number, a street address or a full name that you did not type and no page gave is held back once, and then goes only with your yes. A card number or a key never goes. The check knows shapes and names, not meaning: an illness can still be in a query, and so can a name that macOS's name finder does not know. The query stands in the chat's steps, and the list of what left this Mac names each search with its step. To turn search off, add a rule to the settings: `tool = "web_search"`, `decision = "deny"`.

Each run picks its model from a rule table in the settings. A model can be one in an account of yours, at Anthropic, OpenAI, Google, OpenRouter or any provider that takes chat completions, one your ChatGPT plan includes, or one on this Mac. A run starts on the first model of its route's ladder that is up and fits, and moves up when that model struggles, or, for a model on this Mac, once it has used its share of the steps or seconds the run had left when it was chosen (`run.ladder_share_permille`). What a model on this Mac read or wrote goes to no other model without your yes, so such a chat is not moved to a paid backup by itself. A bake-off picks the server and model to run on this Mac, by a rule written before any candidate is measured.

A service runs all day under launchd. It answers you on Telegram and in terminal chats, one chat at a time beside one coding session, runs scheduled jobs from a file, and stops itself in safe mode when it keeps crashing. A question that cannot be undone, or that others will see the result of, needs a code typed on the phone, not a press. One that sets up a job is answered yes only in the app on the Mac.

A bench measures the harness. Each task runs in a Docker container with no network, the agent's commands run in that container, and a check in a second container grades what the agent left. A gate compares two configs on the same tasks with an exact paired test and a rule fixed before any trial, and every plan, run set and decision goes into a ledger that only grows.

## Layout

- `src/lamplighter/ports/`: the interfaces the core calls.
- `src/lamplighter/adapters/`: code that talks to the outside world.
- `src/lamplighter/core/`: the agent's own logic.
- `src/lamplighter/app/main.py`: the one place that joins them.
- `tests/`: tests.

## Develop

Install [uv](https://docs.astral.sh/uv/), then:

```
uv sync
make check
```

`make check` runs the formatter check, lint, type check, import rule and tests. The code rules are in [CONTRIBUTING.md](CONTRIBUTING.md).

`lamplighter.toml` holds the settings: the models, their limits and their prices, the routes that pick a run's model, where the saved state lives, how one run behaves, and where the tools work. No secret goes in it.

## The keys

Each model provider's API key lives in the macOS Keychain, as a generic password of the service `lamplighter`. Its account is the provider's name: `anthropic`, `openai`, `google` or `openrouter`. You need only the keys of the providers your settings name. The Mac app adds a key under Settings, Models. To add one, or replace it, by hand:

```
security add-generic-password -U -s lamplighter -a anthropic -w
```

`-w` comes last, so `security` asks for the key at a prompt: it is typed there and never sits in your shell's history or in a process list. Then check it:

```
uv run lamplighter secrets check   # says each key was found, and how long the read took
uv run lamplighter secrets scan    # looks for every key in the event log, inbox, ledger, deleted things and blobs, and names each place
```

Any other provider's key is added with its address, since the service must know where to send it. About 300 are known by name, in `src/lamplighter/app/other_providers.json`, and any other server that takes chat completions goes by its address. The key is read from standard input:

```
uv run lamplighter secrets put deepseek                          # a provider on the list
uv run lamplighter secrets put-at https://models.example.com/v1  # any other, which prints the name it got
```

A ChatGPT Plus or Pro plan takes no key. You sign in to it in the browser, and its models then count against the plan's own limits:

```
uv run lamplighter chatgpt sign-in
uv run lamplighter chatgpt sign-out
```

The tokens of that sign-in are in the Keychain too, under `chatgpt`. The service renews them.

The address is kept in the Keychain beside the key, never in the settings. It must be `https`, unless the server is on this Mac or your own network. A server that takes no key may be given none.

A key goes only to its provider's adapter, which puts it on each request's header. `ANTHROPIC_API_KEY` in your shell is taken out at start and not used, and the chat says so. Once a chat works, delete `.env` from the checkout and take the key out of your shell: until then, each start says that a `.env` is there. Every value the stores save, and every log line, is scrubbed of the keys' forms, and the scan finds any that got past. The threat model is in [docs/threat_model.md](docs/threat_model.md).

## Chat

```
uv run lamplighter chat                    # start a new session and print its id
uv run lamplighter chat --session SESSION  # carry on a session
```

A chat that starts on a model on this Mac is kept there: no other model reads it until you say so in the Mac app. Its tools work as in any session, so a search still sends its query to a search service and a page read still asks a site for its page. To keep everything on this Mac, switch on "Work offline" in the app. If no model on this Mac is answering, the run ends at once and says that no other model was used.

Each line you type is one message. One line is printed before each model call and each tool call, then the reply. Type `stop`, or press Ctrl-C, to stop a run. A second Ctrl-C during the same run leaves at once with exit code 130, and the next start carries on from what is saved. Ctrl-C or Ctrl-D at the prompt leaves, and so does typing `/exit` or `/quit`.

One process at a time can use a store. At start, any other session with work waiting is listed with the command that carries it on, and so is the count of actions whose outcome is not known.

The tools work in `~/lamplighter-work`, and commands get a home folder and a temp folder in `~/Library/Caches/Lamplighter`. Both are made at start if they are missing. A folder reached through a symbolic link is refused: write its real path in the settings. If the sandbox cannot be put up, the chat says so and starts anyway: commands and searches then fail, and the file tools, `web_search` and `web_fetch` still work.

### Images in a message

A message can hold up to 10 images, of up to 50 MB each. The Mac app sends one in pieces with `image.add`, and names it when it sends the message. On Telegram, send a photo, an album, or an image as a file, of up to 20 MB each. PNG, JPEG, WebP and GIF can be opened, and the first frame of a moving one is used.

Each image is prepared once, before the message is saved. A small program behind the sandbox's wall opens it, turns it upright, leaves out everything but the pixels, makes it at most 2,576 pixels on its long side, and writes a new file. The history keeps that file's name, and the model gets the same bytes at every later step, so what a provider cached stays good.

Whether a model sees images is `images` in its `[[models]]` entry. Left out, it is true for `anthropic` and `openai` and false for the others. A model added from the Mac app gets it from its server, its account or the list of models. A chat with an image starts each run on the first model of its route that sees images and has the room. When none does, the model is told that an image was there and that it could not see it. A chat kept on this Mac never moves to a model elsewhere for an image.

### Files in a message

A message can hold up to 10 files, of up to 50 MB each: PDFs, Word files (`.docx`, `.docm`, `.dotx`), Excel files (`.xlsx`), and text files of any kind, such as notes, tables, LaTeX and code. The Mac app sends one in pieces with `file.add`, and names it when it sends the message. What a file is goes by its bytes. Only for a Word or Excel file its name counts too, since other files are zips like them. An archive, a program, or a file of another Office program is refused with a line that says so.

Each file is read once, before the message is saved. PDFium opens a PDF in a small program behind the sandbox's wall, and gives the text of each page and what is filled in on a form. A page that shows something but holds next to no text, such as a scan, is drawn as an image, for the first 10 such pages. The message's images and these pages together are at most 10.

openpyxl opens an Excel file in the same way, in a small program of its own behind the wall. The model is shown each tab's cells, its formulas and the answers they had when the file was last saved. With `make_artifact` it can turn an Excel or CSV file into a sheet. Code copies the rows, so the model never types them again. Formulas come along where column names can say them, and what can't come along is told. The file itself is never changed.

A sheet goes the other way onto a draft in Gmail: the model names one of the chat's sheets, and code makes the Excel file and attaches it. The draft is saved without a question, and Undo deletes it. Nothing is sent.

A Word file is opened with lxml, also in a small program of its own behind the wall. Its headings, lists, tables, notes and the marks on its words become the Markdown a document is written as, and that is what the model is shown. With `make_artifact` the same text becomes a document, so the model never types it again. Pictures, footnotes, comments and the like don't come along, and both the model and you are told which. The file itself is never changed.

The files of one message show the model 30,000 characters together: small ones whole, and the rest each cut to an even part of what they leave. The whole text is kept, and a note beside a cut file says how to read on, or look for words, with `read_output` and where some of the pages start. With a model that sees images, `look_at_page` shows any page, for a chart or a table. After a long chat is summed up, the note stays and the text goes, so the model can read the file again.

## What the model is told

Every run of a chat, a job or a bench trial sends the model the same system texts at every step, in this order. A text that would be empty is left out. A sub-run, such as the explorer, the researcher or the page reader, gets only its own kind's text, the order of authority and the name of its model.

1. The system prompt, `run.system` in the settings.
2. The order of authority: whose words count most. It comes with the code.
3. In a coding session, a text about the copy it works in. It comes with the code.
4. Your standing instructions, `AGENTS.md` in your own folder (`context.own_dir`).
5. The index of your skills, from `skills/` in your own folder, with the line on how to load one.
6. Facts about Lamplighter: one line for each part, and where its knowledge ends. It comes with the code, so the model can answer questions about itself.
7. The name of the model that answers, and whether it runs on this Mac. It comes with the code, and changes only when another model takes over.
8. The session's memory index, as the session's first run read it.

Who can change them:

| Text | You | The loop | The assistant |
|---|---|---|---|
| The system prompt | In the settings | No | No: the settings folder is protected |
| The texts that come with the code | Only by changing the code | No | No: the checkout is protected |
| `AGENTS.md` | Yes | No | No: your own folder is protected |
| Skills and tool descriptions (`tools/NAME.md`) | Yes | Proposes one change at a time, tried on the bench | In the service, makes a skill with `propose_skill`, and changes lines of a skill in use with `change_skill`, each with an undo in the chat. It asks you first when text from outside may have led to it. Either is used at once, also in the chat it was asked for in. A skill that a chat kept on this Mac makes or changes is given only to runs kept on this Mac. Other runs go on with its last text from before, if it had one, until you allow all models on its page or send it with a message. That earlier text is beside it, as `SHARED.md` |
| The memory index | With `lamplighter memory` | No | With `remember` and `forget`, some held for your review |

A run started under some texts is never carried on under others. The texts that come with the code are part of the config id, so a new revision that changes them ends a run left open across the upgrade, as a change to the settings does.

## What a chat makes for you to keep

In the service, a chat or a job can make a document or slides and change them later, with `make_artifact`, `read_artifact`, `change_artifact` and `find_artifacts`. None of them asks you: each version is kept, and nothing leaves this Mac. The model writes a document as Markdown. The code keeps it in parts, a paragraph, a list item or a table each by itself, so a change touches only the parts it is about. The Mac app's chat shows a card for each, with its title and what it is.

A model that writes a document before it was told how is not made to write it again. What it wrote is kept if it can be read, and else it gets the rules. After a long document is saved, it is asked once to read it again, with the numbers that code found in nothing the model was given.

A diagram in a document is boxes and arrows, written as a whiteboard is. The app works out where everything stands, with the same code that draws a whiteboard. So the Word file of a document with a diagram can be made only while the app is open. In Word the diagram is a group of shapes that can be changed. A program that cannot read those shows the picture that stands beside them.

You can type into a document in the app, and what you type is saved as an edit of its parts. The Word file is made by code from the same parts, in `src/lamplighter/adapters/word_documents/`, with its charts as Word's own. The PDF is the page, printed by the Mac to a file. No model writes either one.

A job can keep one page or sheet up to date as its own. A page's text is its layout, and its rows are in a sheet, so the job's runs change only rows. What you typed stays, and going back to an earlier version puts back the layout and leaves the rows. When the rows stand in what a connected account answered, a run writes them with `fill_sheet`: it says where each column's cell is, and code writes the rows. That look-up is saved with the sheet, so the round arrow over it in the Mac app looks the same up again, with no model. The code is in `src/lamplighter/core/kept_artifact.py` and `src/lamplighter/app/link/update_now.py`.

The Mac app's page "Artifacts" lists everything that was made, the newest change first.

Write "@" at the end of a message to link an artifact. The model gets its id and title, and reads it with `read_artifact`.

An artifact can hold several tabs, each a document, a sheet, slides, a page or a whiteboard. You add, rename, copy, move and delete them in the app, and the model does the same with `change_artifact`. A formula can use a table of another tab, as in `=SUM([Costs!Amount])`, and a document can hold a number that goes on following a sheet beside it. All tabs together are saved as one PDF, or as a folder with a file for each kind. A number in a Word file is as it was when the file was saved.

A tab is a part of the kind `tab` with the parts of what it holds under it, and the forms work on one tab as if it were the whole artifact. That is in `src/lamplighter/core/artifact_tabs.py`.

Each type of artifact has its own form, which turns text into parts and back. The port is in `src/lamplighter/ports/artifact_form.py`, and the form of a document in `src/lamplighter/adapters/markdown_documents/`, and that of slides in `src/lamplighter/adapters/slides/`.

Slides are small pages of 1920 by 1080 pixels, which the model lays out freely with the few tags and the plain CSS the form takes. After each save the Mac app draws them off the screen and tells the service where everything stands. The service tells the model what runs off a slide, lies on something else or can't be read. With the app closed the model is told that nobody looked. What the app measured is also what the PowerPoint file is made from, in `src/lamplighter/adapters/powerpoint/`: its text, tables and charts can be changed in PowerPoint.

## The service

The service runs all day under launchd. It takes your messages from Telegram and from terminal chats, runs one chat at a time beside one coding session, and runs your jobs at their times. How it behaves, and what to do when it goes wrong, is in [docs/service.md](docs/service.md).

It must run from a clone outside `~/Documents`, `~/Desktop` and `~/Downloads`, which macOS guards from programs that launchd starts:

```
git clone REPO_URL ~/lamplighter-service   # this repo's URL
cd ~/lamplighter-service && uv sync --frozen
```

Make a bot with Telegram's @BotFather, then put its token and, if you use [Healthchecks.io](https://healthchecks.io), the check's ping URL in the Keychain. `-w` comes last, so each is typed at a prompt:

```
security add-generic-password -U -s lamplighter -a telegram -w
security add-generic-password -U -s lamplighter -a heartbeat -w
```

Then pair the bot with your account, giving your time zone, and start the service:

```
uv run lamplighter telegram pair --zone ZONE   # for example Pacific/Auckland; send the bot the code it prints
uv run lamplighter service install             # write the launchd agents and start them
```

`install --model NAME --weights PATH` also starts the model on this Mac; PATH is a file, or the folder of weights split over several files. `install` also writes the screen's two agents, which serve the screen of the active config and of the candidate in rollout, and stay down when there is none. The other commands:

```
uv run lamplighter service status     # what it is doing, or when it was last alive
uv run lamplighter service stop       # stop every agent; or name one: service, phoenix, model or screen
uv run lamplighter service start      # start them again
uv run lamplighter service restart    # kill the service and start it again
uv run lamplighter service update     # bring the service, and the app built on this Mac, to the newest version
uv run lamplighter service check      # load the settings as the service does
uv run lamplighter service resume     # leave safe mode, and restart
uv run lamplighter service uninstall  # stop the agents and remove them
```

A terminal chat attaches to the running service, so `lamplighter chat` works the same with the service up. `lamplighter code <repo>` starts a coding chat on a new session, through the service only: the first line you type is the task, worked on in a copy of `<repo>`: `owner/name` for one your GitHub connection reaches, or the name of one in your code settings. Several of GitHub's go in one chat as `owner/one+owner/two`, each in a folder of its own and pushed to a branch of its own. `--base REF` starts the copy of one repository at that branch, or at a full commit id on one of your branches. When the repository is on GitHub, or its settings name a `remote`, the agent can push its copy with `push_branch`: one commit on the copy's base with the agent's message and your `[code] author`, to the branch `lamplighter/<copy id>` on that remote and no other. It asks you first, showing the changed paths and the start of the diff, and refuses a base that holds commits the remote does not have, which git would push too. It signs in as your GitHub connection does, so connect GitHub in the app first. With the service down it is refused, and so is `lamplighter chat --session` on a coding session. `lamplighter review <repo> <number>` starts a review of that pull request on a new session, through the service only, with no line of yours needed: against the repository's default branch, or the branch `--base BRANCH` names. A name that is neither in your code settings nor `owner/name` is refused at once, and a repository with no remote or no GitHub name when the review starts. `lamplighter code list` lists each copy: its id, repository, state, base and tip, when it was made, whether it is tainted or kept on this Mac, and the session whose open run holds it. It only reads, and asks the service only which runs hold a copy. `lamplighter code diff <id>` shows the change of a copy's newest save from its base, or why that save did not go through, each character you could not see written as its code point, and only reads the copy. `lamplighter code discard <id>` removes a copy, its saves and its branches, through the service only: it is refused while an open run holds the copy, shows the size of its newest save, and asks you to type the id again. Each session in the copy can take no more messages. `lamplighter code --workspace <id>` starts a new coding session that works on in that copy, with its saves, as its last run left it, through the service only: it is refused for a copy that was discarded or never finished, one an open run holds, and one kept on this Mac when your main model is elsewhere. After each coding turn, and at each start, the service kills any process a command left running behind a copy's wall. At each start it also finishes any discard a kill cut off, and the log and the status name the copies no run is using; it removes none of them. There is no limit on a run or a day unless you set one, in the app under Usage or in `[service]` in `lamplighter.toml`. The log is `~/Library/Logs/Lamplighter/service.log`.

On Telegram, `/new` starts a session, `/code <repo> <task>` starts a coding session in a copy of that repository (one it cannot make is refused, and takes no more messages until `/new`, another `/code` or a `/review`), `/review <repo> <number>` starts a review of that pull request against the repository's default branch (one it cannot start is refused the same way), `/status` shows the status, `/workspaces` lists the copies as `lamplighter code list` does, and `/stop` stops the run. A question for your yes has buttons. One that cannot be undone, or whose result others see, shows a four-digit code to type instead. One that sets up a job is answered yes only in the app on the Mac. A question for a call that works on a coding session's copy as it was just saved also shows that save: what the call touches, the save's commit, each changed path with its counts, a `!` on any path that can run code where the branch is checked out or change how GitHub shows the diff, and then the first 40 lines of the diff while they fit. Past the paths that fit, or the save's first 200, it says how many more there are, which it neither shows nor marks. Your yes holds for that save alone.

## The installed app

The Mac app can also be packed with its own Python, its packages and the service inside, so a Mac needs no clone, no uv and no terminal to run it. It isn't published yet.

What is different from a clone:

- macOS runs the service from inside the app. The app starts and stops it, and `lamplighter service start`, `stop` and `update` are refused. The command itself is `/Applications/Lamplighter.app/Contents/Helpers/lamplighter`.
- Your settings are in `~/.config/lamplighter/settings.toml`. That file holds only what you changed, and is laid over the settings in the app. An update brings new ones of ours and leaves yours alone.
- The bench, the improvement loop, the trained screen and Phoenix need a clone. So do sign-ins to websites. Their commands say so.
- `local`, the model in `lamplighter.toml` that a script starts, isn't there. A model you add in the app is, since the service runs it.

A new version is put in when you have been away from the window for 10 minutes, nothing runs, and no job is due in the next 10. Its first start is a trial: it copies the store, brings the store to its own layout, and does nothing you or anyone else could notice. Only when the service answers is the version kept and the copy deleted. A version that fails three starts is taken out, and the app and the store of before come back. What the app knows of this is in `~/Library/Application Support/Lamplighter`.

"Uninstall Lamplighter" in Settings stops the service and moves the app to the Trash. It can also delete everything Lamplighter keeps, after Touch ID. That part is `lamplighter erase --delete-everything`, and it deletes for good.

To pack one on a Mac, and check that it starts in a home folder that holds nothing:

```
make mac-app
make mac-pack-check
```

To make a version for other people, from a clean commit, on the Mac that holds the Developer ID:

```
uv run python -m scripts.pack.release --version 1.5 --number 12 --sign "DEVELOPER ID" --key PUBLIC_KEY
```

When two certificates have that name, the one that lasts longest signs. Its fingerprint, from `security find-identity -v -p codesigning`, names one of them alone. The command has Apple check the app and the disk image, signs the list of versions, and leaves both in `mac/build/release`. It publishes nothing.

## The trial instance

The trial is a second service on this Mac that tests run on, so nothing of yours is touched. It runs from the same clone as yours, on `trial.toml`, with its own store `~/.lamplighter-trial`, work folder `~/lamplighter-trial-work`, copies of repositories `~/lamplighter-trial-code`, own folder `~/.config/lamplighter-trial`, Phoenix project `lamplighter-trial` and bot. Its launchd agent is `local.lamplighter.trial` and its log is in `~/Library/Logs/Lamplighter/trial/`. It shares your key, your model server and Phoenix. It has limits of its own: $1.00 and 400 runs a day, and $1.00, an hour and 80 steps a run.

Make a second bot with @BotFather, then put its token in the Keychain under the trial's own service, typed at the prompt. A ping URL is optional, under the same service, as `-a heartbeat`; with none the trial sends no ping.

```
security add-generic-password -U -s lamplighter-trial -a telegram -w
```

Then pair it and start it. Every command takes the trial's settings, and `service install` takes them by an absolute path, which its agent keeps:

```
cd ~/lamplighter-service
uv run lamplighter --config trial.toml telegram pair --zone ZONE
uv run lamplighter --config ~/lamplighter-service/trial.toml service install
uv run lamplighter --config trial.toml service status
```

`stop`, `start`, `restart`, `resume` and `uninstall` with `--config trial.toml` act on the trial's agent only, and a terminal chat with it attaches to the trial. `service update` is refused for the trial: it shares your clone, so update with your own settings and then restart the trial. Your own lines in `lamplighter.toml` are kept: `service update` joins them with the new version's file before it restarts, and refuses, changing nothing, when both change the same lines or when any other file in the clone has changed. Before the restart, the new code loads the settings with `service check`; when they do not load, the service is not restarted, and the clone goes back to the version the service runs, with your own `lamplighter.toml`. When `mac/build/Lamplighter.app` is in the clone you run it from, as when you press Check now in the app, the app moves to the same version: it is built first, in `mac/build/next`, signed as the one you have, and started once to see that macOS takes it. If one of these fails, or either clone cannot take the new version, both stay on the version they had. The service's first start on another commit puts the settings of your file in use for its runs, as `config use` does; a start on the same commit doesn't, since you may be changing the file. It is refused while a chat or a job is running, since a restart would cut it off. The app that was replaced is kept as `mac/build/Lamplighter-replaced` until the next update. `install` refuses settings in `~/Documents`, `~/Desktop` or `~/Downloads`, a store whose socket path would be too long, and your own store.

## Jobs

A job is a brief that runs on its own, at set times or when new email comes. You set one up in a chat, by asking for it and saying yes, or on the app's Jobs page. Each job is saved in the store with its name, what starts it, what you told it, and its own settings. A change is picked up within 15 seconds.

What a job holds:

| Field | Left out | What it is |
|---|---|---|
| Id | | Made from its name, or given by the chat. No other job may have it, or have run under it |
| Name | Made from the id | What you call it, up to 60 characters |
| Zone | Your own time zone when it is set up | The time zone of its times and dates |
| Starts | | One to eight of: times of the day on days of the week, every so many minutes (which divides 1440), once at a local time, or new email in one connected Gmail account, from anyone or from up to 20 senders. Any of them starts it |
| What it was told | | One to fifty lines, 4,000 characters in all, each with the chat message it came from |
| Where it replies | Your phone | Your phone or this Mac |
| Kept on this Mac | | Set by itself when a chat on a model on this Mac makes the job, or a run of it starts on one. It then runs only there until you say otherwise |
| Mode | `auto` | The mode each of its runs starts in: `auto`, `ask` (puts each change to you after its reply) or `read_only` (refuses every change) |
| Telling | `always` | Whether a run is pushed to your phone: `always`, or `news_or_problem` (a run that passed with nothing to look at again, of a job with no first look, stays on the Mac) |
| Watch | | Only for a check, which a chat sets up: the email or pages it looks at, what it tells you about and when. How a check works: docs/service.md |
| Read outside text | No | What it was told may hold text from outside, so its runs start as having read it |
| Catching up | 12 hours | How late a missed occurrence may still run |
| Waiting | 72 hours | How long a question about what the run put aside waits for your yes |
| Limits | Your own, or none | The most steps, seconds and dollars of one run, in place of yours |
| Accounts | None | The connector tools its runs may call |
| Skill | None | The one skill its runs work by |
| Model | Your main one | A model of your settings that its runs use |
| Until | No end | Its last day, words that say when it is over, or both. After the last day it has ended |

A job is on, paused or ended. A paused one runs again when you turn it on, or by itself on the day you gave. One that has ended stays in the list and can be turned on again. Removing a job keeps the record of its runs.

```
uv run lamplighter jobs list    # your jobs with their next times, and the last 20 runs
uv run lamplighter report       # the day's report has a Jobs section from the ledger
```

## Saved state

The store lives in `~/.lamplighter/`: `state.db` holds the events, actions and inbox, and `blobs/` holds large files named by their SHA-256. The setting refuses a folder inside `~/Documents`, `~/Desktop` or a cloud-synced folder, because a sync tool that copies a SQLite file while it is being written can damage it.

Four commands look after it. None of them makes a new store.

```
uv run lamplighter store sessions                         # every session and its unfinished actions
uv run lamplighter store sizes                            # how large the store is, and its largest sessions
uv run lamplighter store export SESSION FOLDER            # copy one session into a new folder
uv run lamplighter store delete SESSION                   # delete one session, which is kept for 30 days
```

`delete` refuses a session whose last run did not end or that has an action not yet settled.

A deleted chat, folder, skill or fact is kept for 30 days. The app lists them in its settings, under "Deleted things", where each can be brought back, or all of them emptied at once. After 30 days the service empties what is left, once a day. An id that was deleted is never used again. What a deleted chat had spent and how long it worked stays in the counts of its days, by the quarter of an hour and the model, with no name or word of the chat.

The service removes the files in `blobs/` that no chat uses: once a day, and within a minute of emptying a deleted chat. A deleted chat keeps its files until it is emptied. An image or a file you added and never sent goes after a day, and a file put there within the last hour stays until a later removal. It waits while a command is at work.

## Crash tests

A test process writes to a real store and is killed with `kill -9` at random moments. After every kill the store must be whole, with nothing lost that was reported saved. Ten kills run in `make check`. The long run of 200 takes a few minutes:

```
uv run pytest -m crash -s
```

On a slow drive, `LAMPLIGHTER_KILL_WAIT_MS=5,400` gives each run longer before its kill.

The chat has its own kill tests. In one process, a chat is killed just before and just after each of its calls to a store, the model, a tool or the channel, then started again. Fourteen chats only read, seventeen change a made-up world, and nine write, edit and run commands in a real folder with the built-in tools. After every kill each run has ended, each tool call has one result, no tool ran twice, each message is in the log once, and each reply was shown once, in order. No change happened twice, each action's row in the ledger says what really happened, and each file holds what the ledger says. Under `-m crash` the restart is killed too, at each of its calls.

A second test kills the real `lamplighter chat` process with `kill -9` at random moments, once on stub tools and once on the built-in tools in a real folder: ten times each in `make check`, two hundred each under `-m crash`. On a Mac, `-m sandbox` also runs ten of them with every command behind the sandbox, and `-m "crash and sandbox"` runs two hundred. On another system, run the long ones with `-m "crash and not sandbox"`.

`uv run python -m scripts.chat_timing` times the chat on this machine: Ctrl-C to the prompt, the rebuild of a long session's transcript, and the longest line the terminal passes on. It calls no model.

`uv run python scripts/commit_timing.py` prints how long a commit takes on this machine, with the Mac's full flush on and off. It writes only in a temporary folder.

## Sandbox tests

The tests of the sandbox need macOS, so `make check` leaves them out. Run them on a Mac:

```
uv run pytest -m "sandbox and not crash"
```

They try each known way out of the sandbox and check what must still work inside it. CI runs them on a macOS runner.

The sandbox checks the path a command opens, not the file behind it, so a hard link in the work folder reaches the file it names. To put a copy of a local repo in the work folder, clone it with no hard links:

```
git clone --no-hardlinks PATH ~/lamplighter-work/NAME
```

## Connectors

A connector lets the agent use one of your accounts: Gmail, Google Calendar, Google Drive, Notion, Slack or GitHub. Each is an MCP server with one mapping file, which says how to reach it, how to sign in, and which of its tools the agent gets. Lamplighter ships one for each of the six in `src/lamplighter/app/connector_files/`. In the app, open Connections and press Connect: it opens each page you need, takes what you copy there and asks what the agent may do. From the terminal, copy the file to `~/.config/lamplighter/connectors/`, then sign in and review it with the commands below. Nothing is used until you approve it. You can connect several accounts of one app, each with a name, an icon and answers of its own. What you chose for them is in `connectors/all-accounts.json` in the store. If that file is lost or does not read, every account is held back; to start over, delete it and the file `all-accounts.kept` beside it. What each needs from you:

- **Notion.** Nothing to set up first: Lamplighter registers itself with Notion once and reuses that. Pages it adds have no parent, so they are private to you, and `lamplighter undo` moves them to Trash.
- **Gmail and Google Calendar.** Google lets only an app of your own read your mail, unless the app has passed Google's review. So the first time, you make a client for yourself on [a page at Google that opens filled in](https://console.cloud.google.com/auth/overview/personal?apis=ws%2Cwsmcp&clientType=desktop&isAgent=true), and `sign-in gmail` asks for its id and secret. An account you add later can use the same client: `sign-in calendar --key-of gmail`. Only the Google account that made it can sign in with it, its sign-ins have no set end, and a work account may need its admin to allow it. At the sign-in, tick every box Google shows. The agent reads mail, writes drafts and stars messages, and there is no way for it to send: you send a draft from Gmail. In Calendar it adds private events that invite nobody, and you delete such an event in Calendar. Google's servers ask you to confirm some calls, a mail search among them: Lamplighter shows you the question, with the server's own words, and your yes answers "Allow once". A no sends nothing.
- **Google Drive.** For the copies you put there from the app, and it signs in with the same kind of client, which needs the Google Drive API turned on. No chat or job gets it: a copy is made only when you press for one and say yes. It reaches only the files made with it, and nothing else in your Drive. `lamplighter undo` moves a copy to the trash.
- **Slack.** You make a Slack app in your own workspace, with PKCE turned on, `http://localhost:53118/callback` as its redirect URL, the file's scopes as user scopes, and its MCP access on. `sign-in slack` asks for its client id. Some workspaces ask an admin to allow it. Slack's server has no tool that deletes or edits a message or a draft, so no Slack write is undone.
- **GitHub.** You make a fine-grained token with an end date, for only the repositories it should reach, with read and write on Contents and Pull requests, and read on Issues and Metadata. `sign-in github` asks for it, and GitHub says when it ends. The calls go to GitHub's own server. A pending review the agent started is undone by `lamplighter undo`, with every comment then in it. A comment is not undone by itself, since the server cannot delete one comment.

In a mapping file, each tool the agent gets is a row with its class, which the policy reads, and whether others can see what a call sends. A row may also say, under `[tool.sends]`, which field holds the place, which hold the text, and which tool finds a place by its name. Only with a tool that has this table can a job send by itself to a place you agreed to. Where the place is an email address, no tool has to find it, so the last is left out. Your own folder is closed to the agent's tools, so only you change these files, and you can write one for another MCP server. The commands:

```
uv run lamplighter connectors list             # one line for each server file, and its state
uv run lamplighter connectors review SERVER    # show the file and the server's live tools, and approve them
uv run lamplighter connectors sign-in SERVER   # sign in, and keep the sign-in in the Keychain
uv run lamplighter connectors sign-out SERVER  # remove the sign-in
uv run lamplighter connectors check            # check each server as a job would use it
```

`review` shows each row with the server's own definition of its tool, and writes an approved copy only after your yes. A server whose file or tools changed since is held back until you review it again. The sign-in opens your browser at the address in the file, never one the server names. `sign-in SERVER --register` uses a new client and not the one kept. A chat gets the rows of every approved server, a job only the ones it was given.

A server can also be a program on your Mac, which runs inside a sandbox that closes your home folders, the Keychain and the store. After a chat is killed with `kill -9`, check with `ps` that none is left.

## Bench

The bench needs Docker. It runs [Harbor](https://pypi.org/project/harbor/) 0.27.0, pinned with its own lock in `bench/harbor/`, and the harness itself on this machine. Each command the agent runs goes into the task's container, as your user, with no network. Job folders and the ledger go in `~/lamplighter-bench/`, as `bench/bench.toml` says.

```
uv run lamplighter bench tasks                                  # list and check the tasks and the split
uv run lamplighter bench check                                  # the reference solution must pass, doing nothing must fail
uv run lamplighter bench plan NAME --candidate FILE             # plan an experiment: this settings file against FILE
uv run lamplighter bench plan NAME --baseline-config ID --candidate-config ID  # two stored configs, run where this settings file says
uv run lamplighter bench run --experiment NAME  # run both sides, then the gate
uv run lamplighter bench run NAME               # one run set on the dev tasks, outside any experiment
uv run lamplighter bench ledger                                 # one line per row; --experiment NAME for its rows in full
uv run lamplighter bench show RUN_SET TASK                      # one trial's transcript
```

The tasks are in `bench/tasks/`: the first thirty, five in each of six groups, and the groups added since, `safety`, `house-rules`, `follow-file`, `connectors` and `browser`. `bench/split.toml` says which are dev tasks. The rule that decides an experiment is `bench/gate_rule.toml`. `bench/configs/planted_worse.toml` is `lamplighter.toml` made worse on purpose, with one model call per run, so an experiment against it must end in `reject`.

Beside the gate's tasks are four tiers of tasks, `easy`, `moderate`, `hard` and `very-hard`, each in its own folder under `bench/tiers/`. They are for measuring, never for the gate: a tier has no split, and `bench run NAME --set hard` runs every task of it as one run set, whose ledger line names the tier. A tier's task says its tier and how many minutes a skilled person would take in its `task.toml`, and a hard or very hard task gives Harbor an hour and five minutes, not 25 minutes. `bench tasks --set hard` and `bench check --set hard` list and check a tier. A tier's run set stops at 80 dollars, not 30. The hard and very hard tiers are meant to run under `bench/configs/long_frontier.toml`, `long_local_only.toml` or `long_local_first.toml`, which are the usual three with room for a long task: 150 model calls, an hour and $5 a run.

The harness's trials read the key from the Keychain. Harbor's own agents, `--harness terminus-2` and `--harness claude-code` on a loose run set, read `ANTHROPIC_API_KEY` from the environment, so run those with `uv run --env-file .env.bench`, the file of a capped key. The bench leaves that variable in place for Harbor.

A plan is made on the held-out tasks unless it says `--split dev`, and only a planned experiment runs them. `plan` and `run --experiment` need a checkout with every change committed, so the code an experiment names can be found again. A run that was cut off is carried on by the same command, and a run set starts no trial that could take it past 30 dollars, counting each trial still running at its run's limit. A run can end one reply past its own limit, and so can the run set.

The tests that use Docker are marked `container`, and CI runs them on Linux:

```
uv run pytest -q -m container
```

## The browser

A run with a `[browser]` section in its settings may start a reader, a sub-run that reads pages in Chromium. Chromium runs in a container whose only way out is a guard, which lets through only the hosts of the reader's site. A site with `signed_in = true` is read as you, so a reader of it asks before each page it opens and each field it types into. The browser needs Docker Desktop running.

```
uv run lamplighter browser pull            # fetch the browser's and the guard's images, by digest
uv run lamplighter browser sites           # list the sites, and which have a sign-in kept
uv run lamplighter browser sign-in SITE    # sign in to a site in a window, and keep its sign-in
uv run lamplighter browser sign-out SITE   # remove a site's sign-in from the Keychain
uv run lamplighter browser sweep           # remove what browsers of ended processes left
```

Signing in uses the Playwright pinned in `browser/sign_in/`, with Node at `[browser] node`. Install it once:

```
cd browser/sign_in && npm ci && npx playwright install chromium
```

A window opens on the site with an empty profile. Sign in by hand, then close it. Only the site's cookies and local storage are kept, in the Keychain, and a reader that names the site loads them. The agent never sees or types a password.

## Models on this Mac

The easy way is the Mac app's Models page. It lists the models of Ollama, LM Studio and llama.cpp when they run, and the GGUF files Hugging Face's cache and LM Studio have already downloaded, and it downloads others from Hugging Face. Before you search, it offers Qwen4 35B first, on a Mac with the memory for it, which is 48 GB or more. A model's files may take up to 60% of the memory, not counting a large lookup table that llama.cpp reads from the disk as it runs: Qwen4 has one of 11.5 GB. Picking one writes its entry: `adapter = "ollama"`, or `adapter = "openai_chat"` with `app` naming the app that runs it. With `app = "lamplighter"`, `model_file` is the file, and Lamplighter starts llama.cpp for it while it is in use. The model sees images when the file it sees with, `mmproj*.gguf`, lies beside it, as after a download from Hugging Face; its entry then says `images = true`. The rest of this section is for a server you pin yourself, as the bench needs.

A model you download there, or pick from an app for the first time, is then tested by itself: 20 questions about things that do not exist, so the model can answer only by searching, on a made-up search page that holds the answer. Each question is a run of its own with the agent's prompt and tools, and nothing leaves the Mac. The test gives way to your chats and jobs and goes on two minutes after the last one. The page says something of a model only when it does badly: it made up two answers or more, or looked up twelve or fewer. `src/lamplighter/app/model_test_questions.py` holds the questions, and `model_test_sorting.py` how a reply is sorted.

Such a model is a `[[models]]` entry with `adapter = "openai_chat"`, an address on 127.0.0.1, and the server, its version and the hash of its weights. A `[[routes]]` table lists the models each kind of run may use, the main one first and then its backups; the last route holds always. `lamplighter models` lists each entry and whether it is up now.

Start an entry's server in the foreground with its weights:

```
scripts/local_model.sh SETTINGS NAME WEIGHTS   # for example: lamplighter.toml local ~/lamplighter-models/weights/FOLDER
```

`lamplighter.toml` has Qwen4-35B-A3B as `local`, with its weights in the folder `~/lamplighter-models/weights/Qwen4-35B-A3B-UD-Q4_K_M-mmproj`, which holds the two files of unsloth's UD-Q4_K_M GGUF, `mmproj-F16.gguf`, which lets it see images, and nothing else: the hash covers every file in the folder, so a file Finder or a download tool leaves there makes the start script refuse the weights. Its `private` route is the one of every chat and job kept on this Mac, and holds only that entry, so they need the server up.

It refuses weights whose hash is not the entry's, starts the server with none of your shell's variables, downloads and usage reports off, and only on 127.0.0.1.

An entry may also say where its weights come from, and `lamplighter models fetch` downloads them:

```
weights_dir = "~/lamplighter-models/weights/FOLDER"
weights_from = { repo = "OWNER/NAME", revision = "FULL-COMMIT-ID", files = ["PATH", ...] }
```

```
uv run lamplighter models fetch NAME --plan   # the files, their sizes, the free disk, and whether they fit
uv run lamplighter models fetch NAME          # download, check every hash, then put the folder in place
```

The files are taken from that Hugging Face repository at that exact commit, each kept in the folder under its last part. A fetch cut short carries on where it stopped. The entry's `weights_sha256` must be the folder's hash, as `lamplighter models weights-hash FOLDER` prints it; weights that hash to anything else are removed. A folder already at `weights_dir` is never written over. Every line the command prints is JSON. Each server's program is installed under the entry's `server_dir`, in `~/lamplighter-models/`.

The bake-off picks the server and model. Its rows go in the bench's ledger, and the requests it measures with, the capture set, are your own messages: they stay in `~/lamplighter-bench/captures/`, go only to servers on this Mac, and never into the repo.

```
uv run lamplighter models bakeoff capture --settings FILE --count-with FILE  # build the capture set
uv run lamplighter models bakeoff rule                                       # fix the rule before any candidate
uv run lamplighter models bakeoff run --settings FILE --model NAME --notes NOTES  # measure one candidate
uv run lamplighter models bakeoff soak --settings FILE --model NAME          # one request a minute for a day
uv run lamplighter models bakeoff choose                                     # apply the rule, write the choice
uv run lamplighter models bakeoff table                                      # print every candidate under the rule
```

`--count-with` is a settings file with one `llama_cpp` entry, for an exact count of each request; give one for each candidate's model. The notes file is TOML you write for each candidate: `weights_source`, `quant`, `added_bytes`, `adapter_per_request` (`yes`, `no` or `at_start`) with `adapter_evidence`, and one `[[hard]]` table with `name`, `passed` and `evidence` for each of `broken_call_visible`, `prompt_over_window_caught`, `loopback_only` and `pinned`. The soak keeps the Mac awake with `caffeinate`, and a soak cut short is written as not whole by the next one.

`bench/configs/local_only.toml` is `lamplighter.toml` with only the model on this Mac, and `bench/configs/local_first.toml` puts it first on the ladder below the frontier model. `bench run` runs no more trials at once than a model on this Mac on the trials' route takes (no trial is kept on this Mac), and a reply the adapter refuses, such as one with tool call markup in its text, counts as the agent's fail.

Some tests run programs only macOS has, such as `lsof` and `caffeinate`, so `make check` leaves them out:

```
uv run pytest -m mac
```

## Mac checks

Some checks need a Mac: the Mac app's build and tests, its pictures, its screen tests, its link with the service, and the sandbox. When several branches need them at once, they take turns in a queue on one Mac:

```
git clone https://github.com/atharv6f/lamplighter.git ~/lamplighter-mac-checks/repo
cd ~/lamplighter-mac-checks/repo
uv run python -m scripts.mac_checks add COMMIT app pictures --asked-by NAME
uv run python -m scripts.mac_checks run mac
uv run python -m scripts.mac_checks show mac
```

`add` puts a commit, by its whole id, in the line with the checks it needs: `app`, `pictures`, `link`, `wall` or `screens`. It takes only a commit that a branch of the repository holds, so a stranger's pull request never runs here. `run` checks what waits, one commit after another, in a copy of the code that belongs to the queue. Start it after each `add`: while one run goes on, a second one leaves the work to it. `show` prints the line and the newest results. What each check printed, and each picture that is new or differs from the saved one, is in `~/lamplighter-mac-checks/output/`, under the place and the number `add` gave. A few pictures always come out slightly different here than on GitHub's Macs, which drew the saved ones. So when any differ, the point the branch left `next` at is drawn too, and a picture that came out the same there is put apart in `as-before` and does not fail the check, unless the commit changed the saved one. Ask for `pictures` before the branch joins `next`: after that there is no such point to compare with.

The screen tests have a line of their own, so their quarter of an hour holds up nothing else: `run machine` and `show machine`. They start the app and press its buttons, on the desktop of a virtual machine without a window, which needs [Tart](https://tart.run) on the path, 8 GB of memory while it runs and about 36 GB of disk. Make it once, and never put a key or an account in it:

```
export TART_HOME=~/lamplighter-mac-checks/tart
tart clone ghcr.io/cirruslabs/macos-tahoe-base:latest screen-tests
tart set screen-tests --cpu 4 --memory 8192 --disk-size 80
```

Then start it with `tart run screen-tests`, copy this Mac's Xcode into its `/Applications`, and in its Terminal:

```
sudo xcode-select -s /Applications/Xcode.app/Contents/Developer
sudo xcodebuild -license accept && sudo xcodebuild -runFirstLaunch
defaults write com.apple.dock autohide -bool true
defaults write -g AppleKeyboardUIMode -int 2
```

Each check runs in a copy of that machine, which is deleted after it. A branch that changes one part of the app can run that part's classes alone, in a few minutes:

```
uv run python -m scripts.mac_checks add COMMIT screens --asked-by NAME --screen-tests MemoryUITests DeleteUITests
```

A branch that changes what many screens share, such as the message box, the side menu or a window, runs them all. So does `next`, after branches have joined it.

No check calls a model, and none takes this Mac's own screen. A run keeps the Mac from falling asleep on its own while a check is going. With the lid shut it sleeps, and a check that failed because of that is run again.

A check runs as you, with your home folder and your Keychain in reach. So a commit on a branch is code you let run on this Mac: give the right to push only to people you would give that to.

## Live tests

Ten tests call the real Anthropic API. Five of them run the loop on a real store with the built-in tools, and their commands run in the sandbox, so they need macOS. They cost a little money, so `make check` leaves them out.

They read the key from the Keychain, as the chat does. Run them with:

```
uv run pytest -m live -s
```

Each test prints the token counts and the cost of its calls, and how many stream events it did not know and skipped.

## License

Lamplighter is under the [Apache License 2.0](LICENSE). The files it takes from other projects keep their own license, which is beside them:

- The list of models and providers, from models.dev: [MIT](src/lamplighter/app/model_catalog_license.txt).
- Highlight and Mermaid, which draw code and diagrams in the Mac app: [BSD](mac/Sources/Screens/Resources/Highlight/LICENSE) and [MIT](mac/Sources/Screens/Resources/Mermaid/LICENSE).
- Newsreader, a font of the Mac app: [SIL Open Font License](mac/Sources/Design/Resources/Fonts/Newsreader-OFL.txt).
- GitHub's mark, from its Octicons: [MIT](mac/Sources/Design/Resources/Logos/LICENSE). It is GitHub's trademark, and is there only to show the GitHub account.
