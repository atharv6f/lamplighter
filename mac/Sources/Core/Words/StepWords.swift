// The app's own fixed words for a step of a run, from the label the service
// built from the saved call, never from anything the model said. A label
// this app does not know is shown by the tool's plain name, as the contract
// asks it be named by its tool. The chat and a job's live run use these.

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
    /// Looking closer at an image.
    case image
    /// Changing a file.
    case edit
    /// Running a command.
    case run
    /// Reading the web.
    case web
    /// Keeping, finding or dropping a fact.
    case memory
    /// Taking up a skill.
    case skill
    /// Finding, reading or writing email.
    case mail
    /// Looking at a calendar, or adding to it.
    case calendar
    /// Work in another account, such as notes or messages.
    case account
    /// Asking the owner, or leaving them what only they can finish.
    case question
    /// Anything else, such as a tool this app has no words for.
    case other
}

/// How many steps of one label a run did.
public struct StepCount: Sendable, Equatable {
    /// The label.
    public let label: String
    /// Its steps.
    public let count: Int
    /// How many different things they were done to, or nil when a step does
    /// not name what it was done to.
    public let things: Int?

    /// The count of a label's steps.
    public init(label: String, count: Int, things: Int? = nil) {
        self.label = label
        self.count = count
        self.things = things
    }
}

/// The words of a run's steps.
public enum StepWords {
    /// The kind of work a label is.
    public static func kind(label: String) -> StepKind {
        stepPhrases[label]?.kind ?? .other
    }

    /// The words before what one done call asked for: "Searched for" before
    /// the words searched for. Nil for a label this app does not know.
    public static func beforeAsked(label: String) -> AppWords? {
        stepPhrases[label]?.beforeAsked
    }

    /// The same words while the call is at work, or when it began and did not
    /// do what it set out to: "Searching for".
    public static func atWorkOnAsked(label: String) -> AppWords? {
        stepPhrases[label]?.atWorkOnAsked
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
        guard let phrase = stepPhrases[label] else { return nil }
        return calls > 1
            ? phrase.manyVerb + " " + counted(calls, phrase.manyCalls) : phrase.doneOne
    }

    /// Acts counted before a word on how they went: "3 edits", or "3 steps"
    /// for labels that differ or that this app does not know.
    static func several(_ count: Int, labels: Set<String>) -> AppWords {
        let one = labels.count == 1 ? labels.first.flatMap { stepPhrases[$0]?.act } : nil
        return counted(count, one ?? ("step", "steps"))
    }

    /// What a call at work is called, before its target: "Editing".
    public static func atWork(label: String, tool: String) -> StepName {
        guard let phrase = stepPhrases[label] else { return byToolName(tool) }
        return .words(phrase.atWork)
    }

    /// What a call that never began is called, before its target: "Didn't
    /// run". A label this app does not know is named by its tool.
    static func didNot(label: String, tool: String) -> StepName {
        stepPhrases[label].map { .words($0.didNot) } ?? byToolName(tool)
    }

    /// The same words before what the call asked for: "Didn't search for".
    static func didNotOnAsked(label: String) -> AppWords? {
        stepPhrases[label]?.didNotOnAsked
    }

    /// The verb before a done call's target, "Searched" in "Searched
    /// work/invoices: 12 files", for a label this app knows.
    public static func verb(label: String) -> AppWords? {
        stepPhrases[label]?.pastVerb
    }

    /// A call's result size in what its label counts: "12 files".
    public static func size(label: String, size: Int) -> AppWords? {
        stepPhrases[label].map { counted(size, $0.thing) }
    }

    /// How many different things calls of a label read: "4 emails". Nil for a
    /// label this app does not know.
    static func things(label: String, count: Int) -> AppWords? {
        stepPhrases[label].map { counted(count, $0.manyCalls) }
    }

    /// The size beside a search in the list of a run's steps: "12 found".
    /// Other labels say their count in their name.
    public static func found(label: String, size: Int?) -> AppWords? {
        guard label == "searched_files", let size else { return nil }
        return "\(countWords(size)) found"
    }

    /// What a run's changes come to: "9 files edited", "Made 9 edits", "1
    /// event added, 1 draft saved" or "14 changes".
    ///
    /// The action ledger's count is the one that is right, and the steps
    /// only say what kind each change was. So the kinds are named only when
    /// the app has words for each and the steps' counts add up to the
    /// ledger's.
    static func changed(
        _ changes: Int, kinds: [StepCount]
    ) -> [(kind: StepKind, words: AppWords)] {
        if kinds.count == 1, kinds[0].label == "ran_command" {
            return [(.run, "Ran " + counted(changes, ("command", "commands")))]
        }
        // One kind needs no adding up: every change was of it.
        let counts = kinds.count == 1 ? [changes] : kinds.map(\.count)
        let named = zip(kinds, counts).compactMap {
            kind, count -> (kind: StepKind, words: AppWords)? in
            guard let phrase = stepPhrases[kind.label], let word = phrase.changedWord else {
                return nil
            }
            // The ledger counts acts, and one file may be edited twice.
            let things = count == 1 ? 1 : kind.count == count ? kind.things : nil
            if let things { return (phrase.kind, counted(things, phrase.thing) + " " + word) }
            guard phrase.thing != phrase.manyCalls else {
                return (phrase.kind, counted(count, phrase.thing) + " " + word)
            }
            return (phrase.kind, phrase.manyVerb + " " + counted(count, phrase.manyCalls))
        }
        guard !named.isEmpty, named.count == kinds.count, counts.reduce(0, +) == changes else {
            return [(.edit, counted(changes, ("change", "changes")))]
        }
        return named
    }

    /// "6 of 40 edits didn't happen", for a run some of whose changes
    /// failed.
    public static func failed(_ failed: Int, of total: Int, labels: Set<String>) -> AppWords {
        "\(countWords(failed)) of " + counted(total, act(labels)) + " didn't happen"
    }

    /// Whether a step of the label changes an artifact or a fact. The service
    /// gives such a step the class of a read, since it is not in the action
    /// ledger: every version of an artifact is kept, and facts have a page.
    static func changesBesideTheLedger(_ label: String) -> Bool {
        changesAnArtifact(label) || factChanges.contains(label)
    }

    /// Whether a step of the label makes or changes an artifact.
    static func changesAnArtifact(_ label: String) -> Bool {
        artifactPhrases[label]?.kind == .edit
    }

    private static let factChanges: Set = ["remembered_fact", "held_fact", "forgot_fact"]

    /// One act of the labels, one and many: "edit" and "edits" for one
    /// label the app knows, "change" and "changes" otherwise. An artifact or a
    /// fact is no act, so a change to one is called a change.
    private static func act(_ labels: Set<String>) -> (one: AppWords, many: AppWords) {
        guard labels.count == 1, let label = labels.first, let phrase = stepPhrases[label],
            !changesBesideTheLedger(label)
        else { return ("change", "changes") }
        return phrase.act
    }
}

/// "1 file", "12 files".
private func counted(_ count: Int, _ thing: (one: AppWords, many: AppWords)) -> AppWords {
    "\(countWords(count)) " + (count == 1 ? thing.one : thing.many)
}

/// A step whose label this app does not know, named by its tool's plain
/// name.
private func byToolName(_ tool: String) -> StepName {
    switch ToolNames.name(tool) {
    case .words(let words): .words(words)
    case .named(let name): .tool(name)
    }
}
