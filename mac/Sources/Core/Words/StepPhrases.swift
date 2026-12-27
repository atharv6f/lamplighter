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
        thing: Counted? = nil, changedWord: AppWords? = nil, act: Counted? = nil, kind: StepKind
    ) {
        self.doneOne = doneOne
        self.pastVerb = pastVerb
        self.beforeAsked = beforeAsked ?? pastVerb
        self.manyVerb = manyVerb
        self.manyCalls = manyCalls
        self.atWork = atWork
        self.atWorkOnAsked = atWorkOnAsked ?? atWork
        self.thing = thing ?? manyCalls
        self.changedWord = changedWord
        self.act = act ?? manyCalls
        self.kind = kind
    }
}

/// The words of every label this app knows.
let stepPhrases = ownToolPhrases.merging(accountPhrases) { own, _ in own }

/// What Lamplighter's own tools do.
private let ownToolPhrases: [String: StepPhrase] = [
    "searched_files": StepPhrase(
        doneOne: "Searched files", pastVerb: "Searched", beforeAsked: "Searched for",
        manyVerb: "Ran", manyCalls: ("search", "searches"), atWork: "Searching",
        atWorkOnAsked: "Searching for", thing: ("file", "files"),
        act: ("search", "searches"), kind: .search),
    "read_file": StepPhrase(
        doneOne: "Read 1 file", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("file", "files"), atWork: "Reading", act: ("read", "reads"), kind: .read),
    "zoomed_image": StepPhrase(
        doneOne: "Zoomed in on 1 image", pastVerb: "Zoomed in", manyVerb: "Zoomed in on",
        manyCalls: ("image", "images"), atWork: "Zooming in", act: ("zoom", "zooms"),
        kind: .image),
    "looked_at_page": StepPhrase(
        doneOne: "Looked at 1 page", pastVerb: "Looked at", manyVerb: "Looked at",
        manyCalls: ("page", "pages"), atWork: "Looking at a page", act: ("look", "looks"),
        kind: .image),
    "edited_file": StepPhrase(
        doneOne: "Edited 1 file", pastVerb: "Edited", manyVerb: "Made",
        manyCalls: ("edit", "edits"), atWork: "Editing", thing: ("file", "files"),
        changedWord: "edited", kind: .edit),
    "wrote_file": StepPhrase(
        doneOne: "Wrote 1 file", pastVerb: "Wrote", manyVerb: "Made",
        manyCalls: ("write", "writes"), atWork: "Writing", thing: ("file", "files"),
        changedWord: "written", kind: .edit),
    "ran_command": StepPhrase(
        doneOne: "Ran 1 command", pastVerb: "Ran", manyVerb: "Ran",
        manyCalls: ("command", "commands"), atWork: "Running", kind: .run),
    "read_web_page": StepPhrase(
        doneOne: "Read 1 web page", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("web page", "web pages"), atWork: "Reading", act: ("read", "reads"),
        kind: .web),
    "pressed_on_page": StepPhrase(
        doneOne: "Pressed on a web page", pastVerb: "Pressed", beforeAsked: "Pressed",
        manyVerb: "Made", manyCalls: ("press on a web page", "presses on a web page"),
        atWork: "Pressing on a web page", atWorkOnAsked: "Pressing", kind: .web),
    "read_output": StepPhrase(
        doneOne: "Read more of an output", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("part of an output", "parts of an output"),
        atWork: "Reading more of an output", act: ("read", "reads"), kind: .read),
    "read_web_pages": StepPhrase(
        doneOne: "Read web pages", pastVerb: "Read", beforeAsked: "Read web pages:",
        manyVerb: "Read", manyCalls: ("set of web pages", "sets of web pages"),
        atWork: "Reading web pages", atWorkOnAsked: "Reading web pages:", kind: .web),
    "searched_web": StepPhrase(
        doneOne: "Searched the web", pastVerb: "Searched", beforeAsked: "Searched the web for",
        manyVerb: "Ran", manyCalls: ("web search", "web searches"),
        atWork: "Searching the web", atWorkOnAsked: "Searching the web for", kind: .web),
    "researched_web": StepPhrase(
        doneOne: "Researched on the web", pastVerb: "Researched", beforeAsked: "Researched:",
        manyVerb: "Researched", manyCalls: ("question", "questions"),
        atWork: "Researching on the web", atWorkOnAsked: "Researching:", kind: .web),
    "searched_chats": StepPhrase(
        doneOne: "Searched past chats", pastVerb: "Searched",
        beforeAsked: "Searched past chats for", manyVerb: "Ran",
        manyCalls: ("search of past chats", "searches of past chats"),
        atWork: "Searching past chats", atWorkOnAsked: "Searching past chats for",
        kind: .search),
    "read_chat": StepPhrase(
        doneOne: "Read a past chat", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("part of past chats", "parts of past chats"), atWork: "Reading a past chat",
        atWorkOnAsked: "Reading", act: ("read", "reads"), kind: .read),
    "made_artifact": StepPhrase(
        doneOne: "Made something new", pastVerb: "Made", beforeAsked: "Made",
        manyVerb: "Made", manyCalls: ("new thing", "new things"),
        atWork: "Making something new", atWorkOnAsked: "Making", kind: .edit),
    // The end of a call that asked how one is written. While it works, it is
    // still called as one that makes something.
    "read_how_to_make": StepPhrase(
        doneOne: "Read how to make it", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("guide", "guides"), atWork: "Making something new", kind: .read),
    "changed_artifact": StepPhrase(
        doneOne: "Changed something made earlier", pastVerb: "Changed", manyVerb: "Made",
        manyCalls: ("change to something made earlier", "changes to something made earlier"),
        atWork: "Changing something made earlier", kind: .edit),
    "read_artifact": StepPhrase(
        doneOne: "Read something made earlier", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("thing made earlier", "things made earlier"),
        atWork: "Reading something made earlier", act: ("read", "reads"), kind: .read),
    "looked_for_artifacts": StepPhrase(
        doneOne: "Looked for things made earlier", pastVerb: "Looked for",
        beforeAsked: "Searched what was made earlier for", manyVerb: "Ran",
        manyCalls: ("search of what was made", "searches of what was made"),
        atWork: "Looking for things made earlier",
        atWorkOnAsked: "Searching what was made earlier for", kind: .search),
    "looked_into": StepPhrase(
        doneOne: "Looked into a question", pastVerb: "Looked into",
        beforeAsked: "Looked into:", manyVerb: "Looked into",
        manyCalls: ("question", "questions"), atWork: "Looking into a question",
        atWorkOnAsked: "Looking into:", kind: .search),
    "reviewed_change": StepPhrase(
        doneOne: "Reviewed the change", pastVerb: "Reviewed", manyVerb: "Ran",
        manyCalls: ("review", "reviews"), atWork: "Reviewing the change", kind: .read),
    "ran_tests": StepPhrase(
        doneOne: "Ran the tests", pastVerb: "Ran", manyVerb: "Made",
        manyCalls: ("test run", "test runs"), atWork: "Running the tests", kind: .run),
    "pushed_branch": StepPhrase(
        doneOne: "Pushed the branch", pastVerb: "Pushed", manyVerb: "Made",
        manyCalls: ("push", "pushes"), atWork: "Pushing", kind: .run),
    "loaded_skill": StepPhrase(
        doneOne: "Used a skill", pastVerb: "Used", beforeAsked: "Used the skill",
        manyVerb: "Used", manyCalls: ("skill", "skills"), atWork: "Reading a skill",
        atWorkOnAsked: "Reading the skill", kind: .skill),
    "opened_account": StepPhrase(
        doneOne: "Opened an account", pastVerb: "Opened", manyVerb: "Opened",
        manyCalls: ("account", "accounts"), atWork: "Opening an account",
        kind: .account),
    "remembered_fact": StepPhrase(
        doneOne: "Remembered a fact", pastVerb: "Remembered", beforeAsked: "Remembered:",
        manyVerb: "Remembered", manyCalls: ("fact", "facts"), atWork: "Remembering a fact",
        atWorkOnAsked: "Remembering:", kind: .memory),
    // The two ends of a call that put no fact in use. While it works, it is
    // still called as one that will.
    "held_fact": StepPhrase(
        doneOne: "Put a fact forward for your OK", pastVerb: "Put forward",
        beforeAsked: "Waits for your OK in Memory:", manyVerb: "Put forward",
        manyCalls: ("fact for your OK", "facts for your OK"), atWork: "Remembering a fact",
        kind: .memory),
    "saved_no_fact": StepPhrase(
        doneOne: "Didn't save a fact", pastVerb: "Didn't save", beforeAsked: "Didn't save:",
        manyVerb: "Didn't save", manyCalls: ("fact", "facts"), atWork: "Remembering a fact",
        kind: .memory),
    "recalled_facts": StepPhrase(
        doneOne: "Looked in memory", pastVerb: "Looked in",
        beforeAsked: "Looked in memory for", manyVerb: "Ran",
        manyCalls: ("memory search", "memory searches"), atWork: "Looking in memory",
        atWorkOnAsked: "Looking in memory for", kind: .memory),
    "forgot_fact": StepPhrase(
        doneOne: "Forgot a fact", pastVerb: "Forgot", manyVerb: "Forgot",
        manyCalls: ("fact", "facts"), atWork: "Forgetting a fact", kind: .memory),
    "looked_at_jobs": StepPhrase(
        doneOne: "Looked at your jobs", pastVerb: "Looked at",
        beforeAsked: "Looked at the job", manyVerb: "Made",
        manyCalls: ("look at your jobs", "looks at your jobs"),
        atWork: "Looking at your jobs", atWorkOnAsked: "Looking at the job", kind: .read),
    "proposed_job": StepPhrase(
        doneOne: "Set up a job", pastVerb: "Set up", manyVerb: "Set up",
        manyCalls: ("job", "jobs"), atWork: "Setting up a job", kind: .edit),
    "changed_job": StepPhrase(
        doneOne: "Changed a job", pastVerb: "Changed", beforeAsked: "Changed the job",
        manyVerb: "Made", manyCalls: ("change to your jobs", "changes to your jobs"),
        atWork: "Changing a job", atWorkOnAsked: "Changing the job", kind: .edit),
    "ran_job": StepPhrase(
        doneOne: "Started a job", pastVerb: "Started", beforeAsked: "Started the job",
        manyVerb: "Started", manyCalls: ("job", "jobs"), atWork: "Starting a job",
        atWorkOnAsked: "Starting the job", kind: .run),
    "proposed_skill": StepPhrase(
        doneOne: "Wrote a new skill", pastVerb: "Wrote", beforeAsked: "Wrote the new skill",
        manyVerb: "Wrote", manyCalls: ("new skill", "new skills"),
        atWork: "Writing a new skill", atWorkOnAsked: "Writing the new skill", kind: .skill),
    "changed_skill": StepPhrase(
        doneOne: "Changed a skill", pastVerb: "Changed", beforeAsked: "Changed the skill",
        manyVerb: "Made", manyCalls: ("change to your skills", "changes to your skills"),
        atWork: "Changing a skill", atWorkOnAsked: "Changing the skill", kind: .skill),
]

/// What it does in the owner's mail, calendar, notes and messages.
private let accountPhrases: [String: StepPhrase] = [
    "searched_mail": StepPhrase(
        doneOne: "Searched Gmail", pastVerb: "Searched", beforeAsked: "Searched Gmail for",
        manyVerb: "Ran", manyCalls: ("Gmail search", "Gmail searches"),
        atWork: "Searching Gmail", atWorkOnAsked: "Searching Gmail for", kind: .mail),
    "read_email": StepPhrase(
        doneOne: "Read 1 email", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("email", "emails"), atWork: "Reading an email", act: ("read", "reads"),
        kind: .mail),
    "saved_email_draft": StepPhrase(
        doneOne: "Saved 1 draft", pastVerb: "Saved", beforeAsked: "Saved a draft:",
        manyVerb: "Saved", manyCalls: ("draft", "drafts"), atWork: "Saving a draft",
        atWorkOnAsked: "Saving a draft:", changedWord: "saved", kind: .mail),
    "starred_email": StepPhrase(
        doneOne: "Starred 1 email", pastVerb: "Starred", manyVerb: "Starred",
        manyCalls: ("email", "emails"), atWork: "Starring an email", changedWord: "starred",
        act: ("star", "stars"), kind: .mail),
    "checked_calendar": StepPhrase(
        doneOne: "Checked Calendar", pastVerb: "Checked", manyVerb: "Made",
        manyCalls: ("Calendar check", "Calendar checks"), atWork: "Checking Calendar",
        kind: .calendar),
    "added_event": StepPhrase(
        doneOne: "Added 1 event", pastVerb: "Added", beforeAsked: "Added to Calendar:",
        manyVerb: "Added", manyCalls: ("event", "events"), atWork: "Adding an event",
        atWorkOnAsked: "Adding to Calendar:", changedWord: "added", kind: .calendar),
    "searched_notion": StepPhrase(
        doneOne: "Searched Notion", pastVerb: "Searched", beforeAsked: "Searched Notion for",
        manyVerb: "Ran", manyCalls: ("Notion search", "Notion searches"),
        atWork: "Searching Notion", atWorkOnAsked: "Searching Notion for", kind: .account),
    "read_notion_page": StepPhrase(
        doneOne: "Read 1 Notion page", pastVerb: "Read", manyVerb: "Read",
        manyCalls: ("Notion page", "Notion pages"), atWork: "Reading a Notion page",
        act: ("read", "reads"), kind: .account),
    "added_notion_page": StepPhrase(
        doneOne: "Added 1 Notion page", pastVerb: "Added", manyVerb: "Added",
        manyCalls: ("Notion page", "Notion pages"), atWork: "Adding a Notion page",
        changedWord: "added", kind: .account),
    "searched_slack": StepPhrase(
        doneOne: "Searched Slack", pastVerb: "Searched", beforeAsked: "Searched Slack for",
        manyVerb: "Ran", manyCalls: ("Slack search", "Slack searches"),
        atWork: "Searching Slack", atWorkOnAsked: "Searching Slack for", kind: .account),
    "read_slack": StepPhrase(
        doneOne: "Read Slack messages", pastVerb: "Read", manyVerb: "Made",
        manyCalls: ("read of Slack", "reads of Slack"), atWork: "Reading Slack messages",
        kind: .account),
    "saved_slack_draft": StepPhrase(
        doneOne: "Saved 1 Slack draft", pastVerb: "Saved", manyVerb: "Saved",
        manyCalls: ("Slack draft", "Slack drafts"), atWork: "Saving a Slack draft",
        changedWord: "saved", kind: .account),
    "sent_slack_message": StepPhrase(
        doneOne: "Sent 1 Slack message", pastVerb: "Sent", manyVerb: "Sent",
        manyCalls: ("Slack message", "Slack messages"), atWork: "Sending a Slack message",
        changedWord: "sent", kind: .account),
]
