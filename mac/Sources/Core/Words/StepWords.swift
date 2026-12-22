// The app's own fixed words for a step of a run, from the label the service
// built from the saved call, never from anything the model said. A label
// this app does not know is shown by the tool's plain name, as the contract
// asks it be named by its tool. The chat, a job's live run and the activity board all use these.

import LinkRecords
import Words

/// What one step, or a group of steps of one label, is called.
public enum StepName: Sendable, Equatable {
    /// The app's words for a label it knows.
    case words(AppWords)
    /// The tool's name read as words, for a label this app does not know.
    case tool(RecordText)
}

/// The kind of work a step is, which chooses its icon.
public enum StepKind: Sendable, Equatable {
    /// Looking for something in files, or into a question.
    case search
    /// Reading something on this Mac.
    case read
    /// Changing a file.
    case edit
    /// Running a command.
    case run
    /// Reading the web.
    case web
    /// Keeping, finding or dropping a fact.
    case memory
    /// Anything else, such as a connector's tool.
    case other
}

/// The words of a run's steps.
public enum StepWords {
    /// The kind of work a label is.
    public static func kind(label: String) -> StepKind {
        phrases[label]?.kind ?? .other
    }

    /// The words before what one done call asked for: "Searched for" before
    /// the words searched for. Nil for a label this app does not know.
    public static func beforeAsked(label: String) -> AppWords? {
        phrases[label]?.beforeAsked
    }

    /// The same words while the call is at work, or when it did not do what
    /// it set out to: "Searching for".
    public static func atWorkOnAsked(label: String) -> AppWords? {
        phrases[label]?.atWorkOnAsked
    }

    /// What calls of one label are called once done, by the label's words or
    /// else by the tool's name.
    public static func done(label: String, tool: String, calls: Int = 1) -> StepName {
        doneWords(label: label, calls: calls).map(StepName.words) ?? byToolName(tool)
    }

    /// The label's words for done calls: "Searched files", "Read 12 files",
    /// "Ran 3 searches". Several calls are counted as what is known of them:
    /// three edits may be of one file, so they are "Made 3 edits". Nil for a
    /// label this app does not know.
    static func doneWords(label: String, calls: Int) -> AppWords? {
        guard let phrase = phrases[label] else { return nil }
        return calls > 1
            ? phrase.manyVerb + " " + counted(calls, phrase.manyCalls) : phrase.doneOne
    }

    /// Steps left out of a line that names the others: "8 more steps".
    static func moreSteps(_ steps: Int) -> AppWords {
        counted(steps, ("more step", "more steps"))
    }

    /// Acts counted before a word on how they went: "3 edits", or "3 steps"
    /// for labels that differ or that this app does not know.
    static func several(_ count: Int, labels: Set<String>) -> AppWords {
        let one = labels.count == 1 ? labels.first.flatMap { phrases[$0]?.act } : nil
        return counted(count, one ?? ("step", "steps"))
    }

    /// Calls of tools the app has no words for: "Made 3 tool calls".
    public static func toolCalls(_ calls: Int) -> AppWords {
        "Made " + counted(calls, ("tool call", "tool calls"))
    }

    /// What a call at work is called, before its target: "Editing".
    public static func atWork(label: String, tool: String) -> StepName {
        guard let phrase = phrases[label] else { return byToolName(tool) }
        return .words(phrase.atWork)
    }

    /// The verb before a done call's target, "Searched" in "Searched
    /// work/invoices: 12 files", for a label this app knows.
    public static func verb(label: String) -> AppWords? {
        phrases[label]?.pastVerb
    }

    /// A call's result size in what its label counts: "12 files".
    public static func size(label: String, size: Int) -> AppWords? {
        phrases[label].map { counted(size, $0.thing) }
    }

    /// The size beside a search in the list of a run's steps: "12 found".
    /// Other labels say their count in their name.
    public static func found(label: String, size: Int?) -> AppWords? {
        guard label == "searched_files", let size else { return nil }
        return "\(countWords(size)) found"
    }

    /// What a run's changes come to, from the action ledger's count and the
    /// labels of the steps that changed something: "9 files edited" when
    /// they were all of one label that edits or writes, "Ran 3 commands",
    /// "14 changes" otherwise, and "Nothing changed".
    public static func changed(_ changes: Int, labels: Set<String>) -> AppWords {
        guard changes > 0 else { return "Nothing changed" }
        if labels.count == 1, let label = labels.first, let phrase = phrases[label],
            let changed = phrase.changedWord
        {
            return counted(changes, phrase.thing) + " " + changed
        }
        if labels == ["ran_command"] {
            return "Ran " + counted(changes, ("command", "commands"))
        }
        return counted(changes, ("change", "changes"))
    }

    /// "6 of 40 edits did not happen", for a run some of whose changes
    /// failed.
    public static func failed(_ failed: Int, of total: Int, labels: Set<String>) -> AppWords {
        "\(countWords(failed)) of " + counted(total, act(labels)) + " did not happen"
    }

    /// "14 edits refused", for a run whose changes the mode refused.
    public static func refused(_ refused: Int, labels: Set<String>) -> AppWords {
        counted(refused, act(labels)) + " refused"
    }

    /// One act of the labels, one and many: "edit" and "edits" for one
    /// label the app knows, "change" and "changes" otherwise.
    private static func act(_ labels: Set<String>) -> (one: AppWords, many: AppWords) {
        guard labels.count == 1, let label = labels.first, let phrase = phrases[label] else {
            return ("change", "changes")
        }
        return phrase.act
    }

    /// The labels this app has words for. The contract names its labels by
    /// example only; any other is shown as its tool.
    private static let phrases: [String: StepPhrase] = [
        "searched_files": StepPhrase(
            doneOne: "Searched files", pastVerb: "Searched", beforeAsked: "Searched for",
            manyVerb: "Ran", manyCalls: ("search", "searches"), atWork: "Searching",
            atWorkOnAsked: "Searching for", thing: ("file", "files"),
            act: ("search", "searches"), kind: .search),
        "read_file": StepPhrase(
            doneOne: "Read 1 file", pastVerb: "Read", manyVerb: "Read",
            manyCalls: ("file", "files"), atWork: "Reading", act: ("read", "reads"), kind: .read),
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
            atWorkOnAsked: "Reading the skill", kind: .read),
        "loaded_tools": StepPhrase(
            doneOne: "Loaded a set of tools", pastVerb: "Loaded", manyVerb: "Loaded",
            manyCalls: ("set of tools", "sets of tools"), atWork: "Loading a set of tools",
            kind: .other),
        "remembered_fact": StepPhrase(
            doneOne: "Remembered a fact", pastVerb: "Remembered", beforeAsked: "Remembered:",
            manyVerb: "Remembered", manyCalls: ("fact", "facts"), atWork: "Remembering a fact",
            atWorkOnAsked: "Remembering:", kind: .memory),
        "recalled_facts": StepPhrase(
            doneOne: "Looked in memory", pastVerb: "Looked in",
            beforeAsked: "Looked in memory for", manyVerb: "Ran",
            manyCalls: ("memory search", "memory searches"), atWork: "Looking in memory",
            atWorkOnAsked: "Looking in memory for", kind: .memory),
        "forgot_fact": StepPhrase(
            doneOne: "Forgot a fact", pastVerb: "Forgot", manyVerb: "Forgot",
            manyCalls: ("fact", "facts"), atWork: "Forgetting a fact", kind: .memory),
    ]
}

/// "1 file", "12 files".
private func counted(_ count: Int, _ thing: (one: AppWords, many: AppWords)) -> AppWords {
    "\(countWords(count)) " + (count == 1 ? thing.one : thing.many)
}

/// The words of one label.
private struct StepPhrase: Sendable {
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

/// A step whose label this app does not know, named by its tool's plain
/// name.
private func byToolName(_ tool: String) -> StepName {
    switch ToolNames.name(tool) {
    case .words(let words): .words(words)
    case .named(let name): .tool(name)
    }
}
