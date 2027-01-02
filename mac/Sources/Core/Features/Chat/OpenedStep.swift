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

/// The arguments an edit's lines stand for, by the call's label: the texts it
/// takes out and puts in, and what its heading or its reason says already.
/// Nil for a call that is no edit.
func argumentsInEdit(label: String?) -> Set<String>? {
    switch label {
    case "edited_file": ["old_text", "new_text"]
    // The service puts the last ones in. The question's own line says why it
    // asks. An older step says `private` for `kept_here`.
    case changedSkillLabel: ["changes", "skill", "outside", "kept_here", "private"]
    default: nil
    }
}

/// An edit's lines. For each text it changes: the lines it took out, then
/// those it put in, with the lines both begin and end with drawn once as
/// kept. Empty for any other call.
func editedLines(label: String?, arguments: [Argument]) -> [DiffLine] {
    func argument(_ name: String) -> MarkedText? {
        arguments.first { $0.name == name }?.value
    }
    switch label {
    case "edited_file":
        guard let new = argument("new_text") else { return [] }
        return editedLines(old: argument("old_text"), new: new)
    case changedSkillLabel:
        guard let changes = argument("changes").flatMap(skillChanges) else { return [] }
        return changes.flatMap { editedLines(old: $0.old, new: $0.new) }
    default: return []
    }
}

/// The texts a call to change a skill takes out and puts in, read from the
/// one argument that lists them. Nil when the list does not read, so its
/// text is then drawn as it came.
private func skillChanges(_ list: MarkedText) -> [(old: MarkedText, new: MarkedText)]? {
    guard
        case .array(let changes) = try? JSONDecoder().decode(Json.self, from: Data(list.text.utf8))
    else { return nil }
    var read: [(old: MarkedText, new: MarkedText)] = []
    for change in changes {
        guard case .object(let texts) = change, texts.count == 2,
            case .string(let old) = texts["old"], case .string(let new) = texts["new"]
        else { return nil }
        // The service marks the list as it was written, where a hidden
        // character may stand as its code. The app's own table marks each
        // text as it is saved.
        read.append(
            (
                old: markedText(ofPlain: old, source: list.source),
                new: markedText(ofPlain: new, source: list.source)
            ))
    }
    return read
}

/// One text's lines. An edit with no old text only puts lines in.
private func editedLines(old: MarkedText?, new: MarkedText) -> [DiffLine] {
    // A tab is drawn as space. Any other hidden character stays named in
    // its line, since nothing here counts it.
    func drawn(_ text: MarkedText) -> [[TextPiece]] {
        let clean = cleaned(text)
        return text.text.isEmpty ? [] : linesOfPieces(of: clean.takenOut == 0 ? clean.text : text)
    }
    let before = old.map(drawn) ?? []
    let after = drawn(new)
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
