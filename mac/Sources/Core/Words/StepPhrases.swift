// The app's words for each step label it knows. The contract names its labels
// by example only, so a label that is not here is shown by its tool's name.

import Words

/// The words of one label.
struct StepPhrase: Sendable {
    /// One count and many of a thing.
    typealias Counted = (one: AppWords, many: AppWords)

    /// What one call of it did, with nothing more to say of it.
    let doneOne: AppWords
    /// The verb in the past, before a target.
    let pastVerb: AppWords
    /// The words before what a done call asked for: "Searched for".
    let beforeAsked: AppWords
    /// The verb, and what is counted, for several calls.
    let manyVerb: AppWords
    let manyCalls: Counted
    /// The verb while it works, alone or before its target.
    let atWork: AppWords
    /// The words before what the call at work asked for: "Searching for".
    let atWorkOnAsked: AppWords
    /// The words of a call that never began, as one the owner did not allow:
    /// "Didn't run", alone or before its target.
    let didNot: AppWords
    /// The words before what such a call asked for: "Didn't search for".
    let didNotOnAsked: AppWords
    /// What its result's size counts.
    let thing: Counted
    /// What a run that did it changed, after a count: "edited" in "9 files
    /// edited". Nil for a label that changes nothing.
    let changedWord: AppWords?
    /// One act of it.
    let act: Counted
    /// The kind of work it is.
    let kind: StepKind

    /// The words, where most labels say the same thing in several of them.
    init(
        doneOne: AppWords, pastVerb: AppWords, beforeAsked: AppWords? = nil, manyVerb: AppWords,
        manyCalls: Counted, atWork: AppWords, atWorkOnAsked: AppWords? = nil,
        didNot: AppWords, didNotOnAsked: AppWords? = nil,
        thing: Counted? = nil, changedWord: AppWords? = nil, act: Counted? = nil, kind: StepKind
    ) {
        self.doneOne = doneOne
        self.pastVerb = pastVerb
        self.beforeAsked = beforeAsked ?? pastVerb
        self.manyVerb = manyVerb
        self.manyCalls = manyCalls
        self.atWork = atWork
        self.atWorkOnAsked = atWorkOnAsked ?? atWork
        self.didNot = didNot
        self.didNotOnAsked = didNotOnAsked ?? didNot
        self.thing = thing ?? manyCalls
        self.changedWord = changedWord
        self.act = act ?? manyCalls
        self.kind = kind
    }
}

/// The words of every label this app knows.
let stepPhrases = [accountPhrases, artifactPhrases].reduce(ownToolPhrases) { all, more in
    all.merging(more) { own, _ in own }
}

/// What Lamplighter's own tools do.
private let ownToolPhrases: [String: StepPhrase] = [
    "searched_files": StepPhrase(
        doneOne: "Searched files", pastVerb: "Searched", beforeAsked: "Searched for",
        manyVerb: "Ran", manyCalls: ("search", "searches"), atWork: "Searching",
        atWorkOnAsked: "Searching for", didNot: "Didn't search", didNotOnAsked: "Didn't search for",
        thing: ("file", "files"),
        act: ("search", "searches"), kind: .search),
    "read_file": StepPhrase(
        doneOne: "Read 1 file", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("file", "files"), atWork: "Reading", didNot: "Didn't read",
        act: ("read", "reads"), kind: .read),
    "zoomed_image": StepPhrase(
        doneOne: "Zoomed in on 1 image", pastVerb: "Zoomed in", manyVerb: "Zoomed in on",
        manyCalls: ("image", "images"), atWork: "Zooming in", didNot: "Didn't zoom in",
        act: ("zoom", "zooms"),
        kind: .image),
    "looked_at_page": StepPhrase(
        doneOne: "Looked at 1 page", pastVerb: "Looked at", manyVerb: "Looked at",
        manyCalls: ("page", "pages"), atWork: "Looking at a page", didNot: "Didn't look at a page",
        act: ("look", "looks"),
        kind: .image),
    "edited_file": StepPhrase(
        doneOne: "Edited 1 file", pastVerb: "Edited", manyVerb: "Made",
        manyCalls: ("edit", "edits"), atWork: "Editing", didNot: "Didn't edit",
        thing: ("file", "files"),
        changedWord: "edited", kind: .edit),
    "wrote_file": StepPhrase(
        doneOne: "Wrote 1 file", pastVerb: "Wrote", manyVerb: "Made",
        manyCalls: ("write", "writes"), atWork: "Writing", didNot: "Didn't write",
        thing: ("file", "files"),
        changedWord: "written", kind: .edit),
    "ran_command": StepPhrase(
        doneOne: "Ran 1 command", pastVerb: "Ran", manyVerb: "Ran",
        manyCalls: ("command", "commands"), atWork: "Running", didNot: "Didn't run", kind: .run),
    "read_web_page": StepPhrase(
        doneOne: "Read 1 web page", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("web page", "web pages"), atWork: "Reading", didNot: "Didn't read",
        act: ("read", "reads"),
        kind: .web),
    "pressed_on_page": StepPhrase(
        doneOne: "Pressed on a web page", pastVerb: "Pressed", beforeAsked: "Pressed",
        manyVerb: "Made", manyCalls: ("press on a web page", "presses on a web page"),
        atWork: "Pressing on a web page", atWorkOnAsked: "Pressing",
        didNot: "Didn't press on a web page", didNotOnAsked: "Didn't press", kind: .web),
    "read_output": StepPhrase(
        doneOne: "Read more of an output", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("part of an output", "parts of an output"),
        atWork: "Reading more of an output", didNot: "Didn't read more of an output",
        act: ("read", "reads"), kind: .read),
    "read_web_pages": StepPhrase(
        doneOne: "Read web pages", pastVerb: "Read", beforeAsked: "Read web pages:",
        manyVerb: "Read", manyCalls: ("set of web pages", "sets of web pages"),
        atWork: "Reading web pages", atWorkOnAsked: "Reading web pages:",
        didNot: "Didn't read web pages", didNotOnAsked: "Didn't read web pages:", kind: .web),
    "searched_web": StepPhrase(
        doneOne: "Searched the web", pastVerb: "Searched", beforeAsked: "Searched the web for",
        manyVerb: "Ran", manyCalls: ("web search", "web searches"),
        atWork: "Searching the web", atWorkOnAsked: "Searching the web for",
        didNot: "Didn't search the web", didNotOnAsked: "Didn't search the web for", kind: .web),
    "researched_web": StepPhrase(
        doneOne: "Researched on the web", pastVerb: "Researched", beforeAsked: "Researched:",
        manyVerb: "Researched", manyCalls: ("question", "questions"),
        atWork: "Researching on the web", atWorkOnAsked: "Researching:",
        didNot: "Didn't research on the web", didNotOnAsked: "Didn't research:", kind: .web),
    "searched_chats": StepPhrase(
        doneOne: "Searched past chats", pastVerb: "Searched",
        beforeAsked: "Searched past chats for", manyVerb: "Ran",
        manyCalls: ("search of past chats", "searches of past chats"),
        atWork: "Searching past chats", atWorkOnAsked: "Searching past chats for",
        didNot: "Didn't search past chats", didNotOnAsked: "Didn't search past chats for",
        kind: .search),
    "read_chat": StepPhrase(
        doneOne: "Read a past chat", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("part of past chats", "parts of past chats"), atWork: "Reading a past chat",
        atWorkOnAsked: "Reading", didNot: "Didn't read a past chat", didNotOnAsked: "Didn't read",
        act: ("read", "reads"), kind: .read),
    "looked_into": StepPhrase(
        doneOne: "Looked into a question", pastVerb: "Looked into",
        beforeAsked: "Looked into:", manyVerb: "Looked into",
        manyCalls: ("question", "questions"), atWork: "Looking into a question",
        atWorkOnAsked: "Looking into:", didNot: "Didn't look into a question",
        didNotOnAsked: "Didn't look into:", kind: .search),
    "reviewed_change": StepPhrase(
        doneOne: "Reviewed the change", pastVerb: "Reviewed", manyVerb: "Ran",
        manyCalls: ("review", "reviews"), atWork: "Reviewing the change",
        didNot: "Didn't review the change", kind: .read),
    "ran_tests": StepPhrase(
        doneOne: "Ran the tests", pastVerb: "Ran", manyVerb: "Made",
        manyCalls: ("test run", "test runs"), atWork: "Running the tests",
        didNot: "Didn't run the tests", kind: .run),
    "pushed_branch": StepPhrase(
        doneOne: "Pushed the branch", pastVerb: "Pushed", manyVerb: "Made",
        manyCalls: ("push", "pushes"), atWork: "Pushing", didNot: "Didn't push", kind: .run),
    "loaded_skill": StepPhrase(
        doneOne: "Used a skill", pastVerb: "Used", beforeAsked: "Used the skill",
        manyVerb: "Used", manyCalls: ("skill", "skills"), atWork: "Reading a skill",
        atWorkOnAsked: "Reading the skill", didNot: "Didn't read a skill",
        didNotOnAsked: "Didn't read the skill", kind: .skill),
    "opened_account": StepPhrase(
        doneOne: "Opened an account", pastVerb: "Opened", manyVerb: "Opened",
        manyCalls: ("account", "accounts"), atWork: "Opening an account",
        didNot: "Didn't open an account",
        kind: .account),
    "remembered_fact": StepPhrase(
        doneOne: "Remembered a fact", pastVerb: "Remembered", beforeAsked: "Remembered:",
        manyVerb: "Remembered", manyCalls: ("fact", "facts"), atWork: "Remembering a fact",
        atWorkOnAsked: "Remembering:", didNot: "Didn't remember a fact",
        didNotOnAsked: "Didn't remember:", kind: .memory),
    // The two ends of a call that put no fact in use. While it works, it is
    // still called as one that will.
    "held_fact": StepPhrase(
        doneOne: "Put a fact forward for your OK", pastVerb: "Put forward",
        beforeAsked: "Waits for your OK in Memory:", manyVerb: "Put forward",
        manyCalls: ("fact for your OK", "facts for your OK"), atWork: "Remembering a fact",
        didNot: "Didn't remember a fact",
        kind: .memory),
    "saved_no_fact": StepPhrase(
        doneOne: "Didn't save a fact", pastVerb: "Didn't save", beforeAsked: "Didn't save:",
        manyVerb: "Didn't save", manyCalls: ("fact", "facts"), atWork: "Remembering a fact",
        didNot: "Didn't remember a fact",
        kind: .memory),
    "recalled_facts": StepPhrase(
        doneOne: "Looked in memory", pastVerb: "Looked in",
        beforeAsked: "Looked in memory for", manyVerb: "Ran",
        manyCalls: ("memory search", "memory searches"), atWork: "Looking in memory",
        atWorkOnAsked: "Looking in memory for", didNot: "Didn't look in memory",
        didNotOnAsked: "Didn't look in memory for", kind: .memory),
    "forgot_fact": StepPhrase(
        doneOne: "Forgot a fact", pastVerb: "Forgot", manyVerb: "Forgot",
        manyCalls: ("fact", "facts"), atWork: "Forgetting a fact", didNot: "Didn't forget a fact",
        kind: .memory),
    "looked_at_jobs": StepPhrase(
        doneOne: "Looked at your jobs", pastVerb: "Looked at",
        beforeAsked: "Looked at the job", manyVerb: "Made",
        manyCalls: ("look at your jobs", "looks at your jobs"),
        atWork: "Looking at your jobs", atWorkOnAsked: "Looking at the job",
        didNot: "Didn't look at your jobs", didNotOnAsked: "Didn't look at the job", kind: .read),
    "looked_at_use": StepPhrase(
        doneOne: "Looked at your usage", pastVerb: "Looked at", manyVerb: "Made",
        manyCalls: ("look at your usage", "looks at your usage"),
        atWork: "Looking at your usage", didNot: "Didn't look at your usage", kind: .read),
    "proposed_job": StepPhrase(
        doneOne: "Set up a job", pastVerb: "Set up", manyVerb: "Set up",
        manyCalls: ("job", "jobs"), atWork: "Setting up a job", didNot: "Didn't set up a job",
        kind: .edit),
    "set_up_check": StepPhrase(
        doneOne: "Set up a check", pastVerb: "Set up", manyVerb: "Set up",
        manyCalls: ("check", "checks"), atWork: "Setting up a check",
        didNot: "Didn't set up a check", kind: .edit),
    "changed_check": StepPhrase(
        doneOne: "Changed a check", pastVerb: "Changed", beforeAsked: "Changed the check",
        manyVerb: "Made", manyCalls: ("change to your checks", "changes to your checks"),
        atWork: "Changing a check", atWorkOnAsked: "Changing the check",
        didNot: "Didn't change a check", didNotOnAsked: "Didn't change the check", kind: .edit),
    "set_reminder": StepPhrase(
        doneOne: "Set a reminder", pastVerb: "Set a reminder:", manyVerb: "Set",
        manyCalls: ("reminder", "reminders"), atWork: "Setting a reminder",
        didNot: "Didn't set a reminder", kind: .calendar),
    "changed_job": StepPhrase(
        doneOne: "Changed a job", pastVerb: "Changed", beforeAsked: "Changed the job",
        manyVerb: "Made", manyCalls: ("change to your jobs", "changes to your jobs"),
        atWork: "Changing a job", atWorkOnAsked: "Changing the job", didNot: "Didn't change a job",
        didNotOnAsked: "Didn't change the job", kind: .edit),
    "offered_from_now_on": StepPhrase(
        doneOne: "Offered to do it from now on", pastVerb: "Offered", manyVerb: "Made",
        manyCalls: ("offer to do it from now on", "offers to do it from now on"),
        atWork: "Offering to do it from now on", didNot: "Didn't offer to do it from now on",
        kind: .read),
    "looked_at_lamplighter": StepPhrase(
        doneOne: "Looked in Lamplighter", pastVerb: "Looked in Lamplighter", manyVerb: "Made",
        manyCalls: ("look in Lamplighter", "looks in Lamplighter"),
        atWork: "Looking in Lamplighter", didNot: "Didn't look in Lamplighter", kind: .read),
    "changed_lamplighter": StepPhrase(
        doneOne: "Made a change in Lamplighter", pastVerb: "Changed", manyVerb: "Made",
        manyCalls: ("change in Lamplighter", "changes in Lamplighter"),
        atWork: "Making a change in Lamplighter", didNot: "Didn't make a change in Lamplighter",
        kind: .edit),
    "ran_job": StepPhrase(
        doneOne: "Started a job", pastVerb: "Started", beforeAsked: "Started the job",
        manyVerb: "Started", manyCalls: ("job", "jobs"), atWork: "Starting a job",
        atWorkOnAsked: "Starting the job", didNot: "Didn't start a job",
        didNotOnAsked: "Didn't start the job", kind: .run),
    "proposed_skill": StepPhrase(
        doneOne: "Wrote a new skill", pastVerb: "Wrote", beforeAsked: "Wrote the new skill",
        manyVerb: "Wrote", manyCalls: ("new skill", "new skills"),
        atWork: "Writing a new skill", atWorkOnAsked: "Writing the new skill",
        didNot: "Didn't write a new skill", didNotOnAsked: "Didn't write the new skill",
        kind: .skill),
    "changed_skill": StepPhrase(
        doneOne: "Changed a skill", pastVerb: "Changed", beforeAsked: "Changed the skill",
        manyVerb: "Made", manyCalls: ("change to your skills", "changes to your skills"),
        atWork: "Changing a skill", atWorkOnAsked: "Changing the skill",
        didNot: "Didn't change a skill", didNotOnAsked: "Didn't change the skill", kind: .skill),
    "asked_you": StepPhrase(
        doneOne: "Asked you a question", pastVerb: "Asked", beforeAsked: "Asked you:",
        manyVerb: "Asked you", manyCalls: ("question", "questions"), atWork: "Asking",
        atWorkOnAsked: "Asking you:", didNot: "Didn't ask", didNotOnAsked: "Didn't ask you:",
        kind: .question),
    // What only they can finish, such as a payment.
    "handed_over": StepPhrase(
        doneOne: "Left 1 thing for you", pastVerb: "Left for", beforeAsked: "Left for you:",
        manyVerb: "Left", manyCalls: ("thing for you", "things for you"),
        atWork: "Leaving something for you", atWorkOnAsked: "Leaving for you:",
        didNot: "Didn't leave something for you", didNotOnAsked: "Didn't leave for you:",
        kind: .question),
    "asked_for_folder": StepPhrase(
        doneOne: "Asked for a folder", pastVerb: "Asked for", manyVerb: "Asked for",
        manyCalls: ("folder", "folders"), atWork: "Asking for a folder",
        atWorkOnAsked: "Asking for", didNot: "Didn't ask for a folder",
        didNotOnAsked: "Didn't ask for", kind: .read),
]

/// What it does in the owner's mail, calendar, notes and messages.
private let accountPhrases: [String: StepPhrase] = [
    "searched_mail": StepPhrase(
        doneOne: "Searched Gmail", pastVerb: "Searched", beforeAsked: "Searched Gmail for",
        manyVerb: "Ran", manyCalls: ("Gmail search", "Gmail searches"),
        atWork: "Searching Gmail", atWorkOnAsked: "Searching Gmail for",
        didNot: "Didn't search Gmail", didNotOnAsked: "Didn't search Gmail for", kind: .mail),
    "read_email": StepPhrase(
        doneOne: "Read 1 email", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("email", "emails"), atWork: "Reading an email", didNot: "Didn't read an email",
        act: ("read", "reads"),
        kind: .mail),
    "saved_email_draft": StepPhrase(
        doneOne: "Saved 1 draft", pastVerb: "Saved", beforeAsked: "Saved a draft:",
        manyVerb: "Saved", manyCalls: ("draft", "drafts"), atWork: "Saving a draft",
        atWorkOnAsked: "Saving a draft:", didNot: "Didn't save a draft",
        didNotOnAsked: "Didn't save a draft:", changedWord: "saved", kind: .mail),
    "sent_email": StepPhrase(
        doneOne: "Sent 1 email", pastVerb: "Sent", beforeAsked: "Sent an email:",
        manyVerb: "Sent", manyCalls: ("email", "emails"), atWork: "Sending an email",
        atWorkOnAsked: "Sending an email:", didNot: "Didn't send an email",
        didNotOnAsked: "Didn't send an email:", changedWord: "sent", kind: .mail),
    "starred_email": StepPhrase(
        doneOne: "Starred 1 email", pastVerb: "Starred", manyVerb: "Starred",
        manyCalls: ("email", "emails"), atWork: "Starring an email", didNot: "Didn't star an email",
        changedWord: "starred",
        act: ("star", "stars"), kind: .mail),
    "checked_calendar": StepPhrase(
        doneOne: "Checked Calendar", pastVerb: "Checked", manyVerb: "Made",
        manyCalls: ("Calendar check", "Calendar checks"), atWork: "Checking Calendar",
        didNot: "Didn't check Calendar",
        kind: .calendar),
    "added_event": StepPhrase(
        doneOne: "Added 1 event", pastVerb: "Added", beforeAsked: "Added to Calendar:",
        manyVerb: "Added", manyCalls: ("event", "events"), atWork: "Adding an event",
        atWorkOnAsked: "Adding to Calendar:", didNot: "Didn't add an event",
        didNotOnAsked: "Didn't add to Calendar:", changedWord: "added", kind: .calendar),
    "saved_drive_copy": StepPhrase(
        doneOne: "Put 1 copy in Google Drive", pastVerb: "Put a copy in",
        beforeAsked: "Put a copy in Google Drive:", manyVerb: "Put",
        manyCalls: ("copy in Google Drive", "copies in Google Drive"),
        atWork: "Putting a copy in Google Drive",
        atWorkOnAsked: "Putting a copy in Google Drive:",
        didNot: "Didn't put a copy in Google Drive",
        didNotOnAsked: "Didn't put a copy in Google Drive:", changedWord: "copied",
        act: ("copy", "copies"), kind: .account),
    "searched_notion": StepPhrase(
        doneOne: "Searched Notion", pastVerb: "Searched", beforeAsked: "Searched Notion for",
        manyVerb: "Ran", manyCalls: ("Notion search", "Notion searches"),
        atWork: "Searching Notion", atWorkOnAsked: "Searching Notion for",
        didNot: "Didn't search Notion", didNotOnAsked: "Didn't search Notion for", kind: .account),
    "read_notion_page": StepPhrase(
        doneOne: "Read 1 Notion page", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("Notion page", "Notion pages"), atWork: "Reading a Notion page",
        didNot: "Didn't read a Notion page",
        act: ("read", "reads"), kind: .account),
    "added_notion_page": StepPhrase(
        doneOne: "Added 1 Notion page", pastVerb: "Added", manyVerb: "Added",
        manyCalls: ("Notion page", "Notion pages"), atWork: "Adding a Notion page",
        didNot: "Didn't add a Notion page",
        changedWord: "added", kind: .account),
    "searched_slack": StepPhrase(
        doneOne: "Searched Slack", pastVerb: "Searched", beforeAsked: "Searched Slack for",
        manyVerb: "Ran", manyCalls: ("Slack search", "Slack searches"),
        atWork: "Searching Slack", atWorkOnAsked: "Searching Slack for",
        didNot: "Didn't search Slack", didNotOnAsked: "Didn't search Slack for", kind: .account),
    "read_slack": StepPhrase(
        doneOne: "Read Slack messages", pastVerb: "Read", manyVerb: "Made",
        manyCalls: ("read of Slack", "reads of Slack"), atWork: "Reading Slack messages",
        didNot: "Didn't read Slack messages",
        kind: .account),
    "saved_slack_draft": StepPhrase(
        doneOne: "Saved 1 Slack draft", pastVerb: "Saved", manyVerb: "Saved",
        manyCalls: ("Slack draft", "Slack drafts"), atWork: "Saving a Slack draft",
        didNot: "Didn't save a Slack draft",
        changedWord: "saved", kind: .account),
    "sent_slack_message": StepPhrase(
        doneOne: "Sent 1 Slack message", pastVerb: "Sent", manyVerb: "Sent",
        manyCalls: ("Slack message", "Slack messages"), atWork: "Sending a Slack message",
        didNot: "Didn't send a Slack message",
        changedWord: "sent", kind: .account),
]
