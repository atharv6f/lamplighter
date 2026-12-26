// What a step shows when it opens under its line in a chat: what it wrote or
// was given, what came back, how long it took and why it was blocked. The
// record in full, exactly as it was saved, stays in the step's own panel.

import Foundation
import LinkRecords
import Words

/// A step, opened under its line.
public struct OpenedStep: Sendable, Equatable {
    /// What the call was given that its line does not say. Only for a call
    /// that changes something: a draft's words are worth reading before
    /// they are sent, and a search's settings are not.
    public let given: [OpenedArgument]
    /// For an edit of a file, the lines it took out and put in.
    public let edit: [DiffLine]
    /// What the tool gave back. Nil while it runs, for an edit that worked,
    /// which has nothing to say but that it did, and for a search whose
    /// sites are listed.
    public let result: StepText?
    /// The sites a search of the web found.
    public let sites: [FoundSite]
    /// The images the tool gave, in order.
    public let images: [MessageImage]
    /// The tool reported a failure.
    public let failed: Bool
    /// How long it took, once it is over.
    public let took: AppWords?
    /// Why the rules kept it from running, when they did. Why they let one
    /// run is in its full record.
    public let blocked: MarkedText?

    /// Makes the step from its parts.
    public init(
        given: [OpenedArgument], edit: [DiffLine], result: StepText?,
        sites: [FoundSite] = [], images: [MessageImage] = [], failed: Bool, took: AppWords?,
        blocked: MarkedText? = nil
    ) {
        self.given = given
        self.edit = edit
        self.result = result
        self.sites = sites
        self.images = images
        self.failed = failed
        self.took = took
        self.blocked = blocked
    }
}

/// One thing a call was given.
public struct OpenedArgument: Sendable, Equatable {
    /// Its name as words: "Subject".
    public let name: RecordText
    /// Its value.
    public let value: MarkedText

    /// Makes the argument from its name and its value.
    public init(name: RecordText, value: MarkedText) {
        self.name = name
        self.value = value
    }
}

/// A text of an opened step: as it was saved, and as it is read first.
public struct StepText: Sendable, Equatable {
    /// The text as it was saved.
    public let saved: MarkedText
    /// The text as it is read first: without its hidden characters, and for a
    /// web page only its words.
    let read: MarkedText
    /// How many hidden characters `read` leaves out.
    let hidden: Int
    /// Whether it is a web page, or a report on some.
    public let isPage: Bool

    /// A text read as it was saved, such as a command's output.
    public init(exact saved: MarkedText) {
        let clean = cleaned(saved)
        self.saved = saved
        read = clean.text
        hidden = clean.takenOut
        isPage = false
    }

    /// A web page, or a report on some, read for its words.
    public init(page saved: MarkedText) {
        let clean = cleaned(saved)
        self.saved = saved
        read = pageWords(clean.text)
        hidden = clean.takenOut
        isPage = true
    }

    /// The same kind of text from all of what was saved, in place of its
    /// start.
    public func ofWhole(_ whole: MarkedText) -> StepText {
        isPage ? StepText(page: whole) : StepText(exact: whole)
    }
}

/// The steps that give what a web page says, or a report on several.
private let pageLabels: Set<String> = ["read_web_page", "read_web_pages", "researched_web"]

/// How many lines, and how many characters, of a text are shown before
/// "Show all".
private let linesShown = 12
private let charactersShown = 1_200

/// The step opened, from `run.step`'s answer.
public func openedStep(_ answer: RunStepReturns) -> OpenedStep {
    let step = answer.step
    let edit = editedLines(label: step.label, arguments: answer.arguments)
    let sites = step.label == "searched_web" ? answer.result.map(foundSites) ?? [] : []
    let inItsLine = [step.askedFor?.text, step.target?.text]
    let given = answer.arguments.filter {
        step.actionClass != .read && edit.isEmpty && !inItsLine.contains($0.value.text)
    }
    let shown = (edit.isEmpty && sites.isEmpty) || answer.resultFailed ? answer.result : nil
    // Why a page could not be read is said in the tool's own lines.
    let isPage = pageLabels.contains(step.label) && !answer.resultFailed
    return OpenedStep(
        given: given.map {
            OpenedArgument(name: ToolNames.argument($0.name), value: $0.value)
        },
        edit: edit,
        result: shown.map { isPage ? StepText(page: $0) : StepText(exact: $0) },
        sites: sites,
        images: answer.images ?? [],
        failed: answer.resultFailed,
        took: step.endedAt.map {
            ChatWords.took(seconds: $0.date.timeIntervalSince(step.at.date))
        },
        blocked: step.decision == .deny || step.decision == .skipped ? step.ruleReason : nil)
}

/// The arguments an edit's lines stand for, by the call's label: the text it
/// takes out, the text it puts in, and what its heading or its reason says
/// already.
struct EditArguments {
    let old: String
    let new: String
    var saidAlready: Set<String> = []

    /// The names of the edit of this label, or nil for a call that is none.
    static func of(label: String?) -> EditArguments? {
        switch label {
        case "edited_file": EditArguments(old: "old_text", new: "new_text")
        case changedSkillLabel:
            // The service puts the last two in. The question's own line says
            // why it asks, and a private chat has no such call.
            EditArguments(
                old: "old", new: "new", saidAlready: ["skill", "outside", "private"])
        default: nil
        }
    }

    /// Every argument that isn't drawn by its name.
    var all: Set<String> { saidAlready.union([old, new]) }
}

/// An edit's lines: those it took out, then those it put in, with the lines
/// both begin and end with drawn once as kept.
/// Empty for any other call. An edit with no old text only puts lines in.
func editedLines(label: String?, arguments: [Argument]) -> [DiffLine] {
    // A tab is drawn as space. Any other hidden character stays named in
    // its line, since nothing here counts it.
    func argument(_ name: String) -> MarkedText? {
        arguments.first { $0.name == name }.map { argument in
            let clean = cleaned(argument.value)
            return clean.takenOut == 0 ? clean.text : argument.value
        }
    }
    guard let names = EditArguments.of(label: label), let new = argument(names.new)
    else { return [] }
    let old = argument(names.old)
    let before = old.map { $0.text.isEmpty ? [] : linesOfPieces(of: $0) } ?? []
    let after = new.text.isEmpty ? [] : linesOfPieces(of: new)
    let start = zip(before, after).prefix { $0 == $1 }.count
    let end = zip(before.dropFirst(start).reversed(), after.dropFirst(start).reversed())
        .prefix { $0 == $1 }.count
    func lines(_ lines: some Sequence<[TextPiece]>, _ kind: DiffLineKind) -> [DiffLine] {
        lines.map { DiffLine(kind: kind, pieces: $0) }
    }
    return lines(before.prefix(start), .kept)
        + lines(before.dropFirst(start).dropLast(end), .removed)
        + lines(after.dropFirst(start).dropLast(end), .added)
        + lines(before.suffix(end), .kept)
}

/// The lines of an edit drawn before the owner asks for all of them.
public func openedEdit(_ lines: [DiffLine], all: Bool) -> (lines: [DiffLine], showAll: AppWords?) {
    guard !all, lines.count > linesShown else { return (lines, nil) }
    return (Array(lines.prefix(linesShown)), ChatWords.showAll(lines: lines.count))
}

/// A text of an opened step as it is drawn now.
public struct OpenedText: Sendable, Equatable {
    /// What is drawn.
    public let text: MarkedText
    /// The words on the control that shows the rest: "Show all 212 lines".
    /// Nil when all of it is drawn.
    public let showAll: AppWords?
    /// How many hidden characters the clean view leaves out.
    public let hidden: Int
}

/// The text as the owner asked to see it: its first lines without their
/// hidden characters, unless they asked for all of it, or for it exactly as
/// it was saved.
public func openedText(_ text: StepText, all: Bool, withHidden: Bool) -> OpenedText {
    let drawn = withHidden ? text.saved : text.read
    let start = opening(of: drawn, lines: linesShown, characters: charactersShown)
    // All that is held here may still be only the start of what is saved.
    let more = drawn.cut || (start.hasMore && !all)
    // A page's lines are as long as its paragraphs, so their count says
    // little of how much is left.
    let counted = drawn.cut || text.isPage ? nil : start.lines
    return OpenedText(
        text: all ? drawn : start.text,
        showAll: more ? ChatWords.showAll(lines: counted) : nil,
        hidden: text.hidden)
}
