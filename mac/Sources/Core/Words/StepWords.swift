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

/// The words of a run's steps.
public enum StepWords {
    /// What calls of one label, made in one model call, are called once
    /// done: "Searched files", "Read 12 files", "Ran 3 searches". Several
    /// calls are counted as what is known of them: three edits may be of
    /// one file, so they are "Made 3 edits".
    public static func done(label: String, tool: String, calls: Int = 1) -> StepName {
        guard let phrase = phrases[label] else { return byToolName(tool) }
        guard calls > 1 else { return .words(phrase.doneOne) }
        return .words(phrase.manyVerb + " " + counted(calls, phrase.manyCalls))
    }

    /// Several calls of different labels in one model call: "Made 3 tool
    /// calls".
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
    /// example only, so these are the ones the canvas draws; any other is
    /// shown as its tool.
    private static let phrases: [String: StepPhrase] = [
        "searched_files": StepPhrase(
            doneOne: "Searched files", pastVerb: "Searched", manyVerb: "Ran",
            manyCalls: ("search", "searches"), atWork: "Searching",
            thing: ("file", "files"), changedWord: nil, act: ("search", "searches")),
        "read_file": StepPhrase(
            doneOne: "Read 1 file", pastVerb: "Read", manyVerb: "Read",
            manyCalls: ("file", "files"), atWork: "Reading",
            thing: ("file", "files"), changedWord: nil, act: ("read", "reads")),
        "edited_file": StepPhrase(
            doneOne: "Edited 1 file", pastVerb: "Edited", manyVerb: "Made",
            manyCalls: ("edit", "edits"), atWork: "Editing",
            thing: ("file", "files"), changedWord: "edited", act: ("edit", "edits")),
        "wrote_file": StepPhrase(
            doneOne: "Wrote 1 file", pastVerb: "Wrote", manyVerb: "Made",
            manyCalls: ("write", "writes"), atWork: "Writing",
            thing: ("file", "files"), changedWord: "written", act: ("write", "writes")),
        "ran_command": StepPhrase(
            doneOne: "Ran 1 command", pastVerb: "Ran", manyVerb: "Ran",
            manyCalls: ("command", "commands"), atWork: "Running",
            thing: ("command", "commands"), changedWord: nil, act: ("command", "commands")),
        "read_web_page": StepPhrase(
            doneOne: "Read 1 web page", pastVerb: "Read", manyVerb: "Read",
            manyCalls: ("web page", "web pages"), atWork: "Reading",
            thing: ("web page", "web pages"), changedWord: nil, act: ("read", "reads")),
    ]
}

/// "1 file", "12 files".
private func counted(_ count: Int, _ thing: (one: AppWords, many: AppWords)) -> AppWords {
    "\(countWords(count)) " + (count == 1 ? thing.one : thing.many)
}

/// The words of one label.
private struct StepPhrase: Sendable {
    /// What one call of it did, as the list of a run's steps says it.
    let doneOne: AppWords
    /// The verb in the past, before a target or a count of what was found.
    let pastVerb: AppWords
    /// The verb, and what is counted, for several calls in one model call.
    let manyVerb: AppWords
    let manyCalls: (one: AppWords, many: AppWords)
    /// The verb while it works, before its target.
    let atWork: AppWords
    /// What its result's size counts, one and many.
    let thing: (one: AppWords, many: AppWords)
    /// What a run that did it changed, after a count: "edited" in "9 files
    /// edited". Nil for a label that changes nothing.
    let changedWord: AppWords?
    /// One act of it, one and many.
    let act: (one: AppWords, many: AppWords)
}

/// A step whose label this app does not know, named by its tool's plain
/// name.
private func byToolName(_ tool: String) -> StepName {
    switch ToolNames.name(tool) {
    case .words(let words): .words(words)
    case .named(let name): .tool(name)
    }
}
