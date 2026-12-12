// The body of a question that asks to push a change: the changed files, each
// one that can run code marked, and the change itself. The question carries
// only the start of a long change, so the yes waits until "See all of it" has
// read the rest of this question's own change with `record.blob` and the
// whole of it is on the card. A push cannot be undone and leaves this Mac,
// and a model steered by outside text could put harmless lines first and the
// harm after the cut.

import LinkRecords
import Observation
import Words

/// The push's body on its question's card.
@MainActor @Observable public final class QuestionsPushBody: CardPart {
    /// The files the push changes.
    public private(set) var files: [ChangedFile]
    /// The change: its start, or once read, the whole of it.
    public private(set) var change: MarkedText?
    /// Whether the rest of the change could not be read.
    public private(set) var cannotReadWhole = false
    /// Whether the rest is being read now.
    public private(set) var isReading = false

    @ObservationIgnored private var shown: Hash
    @ObservationIgnored private let client: LinkClient

    /// The body for a question, which reads through the client.
    public init(question: Question, client: LinkClient) {
        files = question.changedFiles ?? []
        change = question.change
        shown = question.shown
        self.client = client
    }

    /// Whether the whole change is on the card.
    public var isWhole: Bool { change?.cut != true }

    /// The question was replaced: its change is drawn from its start again.
    public func recordChanged(to question: Question) {
        files = question.changedFiles ?? []
        change = question.change
        shown = question.shown
        cannotReadWhole = false
    }

    /// "See all of it": reads the rest of the change and draws it whole. A
    /// read that ends after the question was replaced counts for nothing.
    public func seeAllOfIt() async {
        guard let start = change, start.cut, !isReading else { return }
        let readFor = shown
        isReading = true
        defer { isReading = false }
        let whole = await readWhole(start, client: client)
        guard shown == readFor else { return }
        if let whole {
            change = whole
        } else {
            cannotReadWhole = true
        }
    }
}

/// One line of a change as drawn: what kind of line it is, and its pieces
/// with the sign at its start taken off.
public struct QuestionsChangeLine: Sendable, Equatable {
    /// The kind, which gives its sign and its colour.
    public let kind: QuestionsChangeLineKind
    /// The line, each unseen character spelled out by name.
    public let pieces: [TextPiece]
}

/// The kinds of a change's lines.
public enum QuestionsChangeLineKind: Sendable, Equatable {
    /// A line the change adds.
    case added
    /// A line the change removes.
    case removed
    /// A line around them that stays.
    case kept
    /// A line that heads a file or a part of one, drawn as it is.
    case head
}

/// The lines of a change in the unified form `git diff` writes. A file's
/// head, from its `diff` line to its first `@@`, is drawn as it is, so its
/// `+++` and `---` lines are not read as lines added or removed.
public func questionsChangeLines(_ change: MarkedText) -> [QuestionsChangeLine] {
    var inFileHead = false
    return linesOfPieces(of: change).map { line in
        let first = firstCharacters(line)
        if first.hasPrefix("diff ") { inFileHead = true }
        if first.hasPrefix("@@") { inFileHead = false }
        let sign = inFileHead || first.hasPrefix("@@") ? nil : first.first
        let kind: QuestionsChangeLineKind
        switch sign {
        case "+"?: kind = .added
        case "-"?: kind = .removed
        case " "?: kind = .kept
        default: kind = .head
        }
        return QuestionsChangeLine(kind: kind, pieces: kind == .head ? line : signTakenOff(line))
    }
}

/// How many lines the change's start or whole has.
public func questionsChangeLineCount(_ change: MarkedText) -> Int {
    linesOfPieces(of: change).count
}

/// The characters a line starts with, before any unseen piece.
private func firstCharacters(_ line: [TextPiece]) -> String {
    guard case .shown(let characters) = line.first else { return "" }
    return characters
}

/// The line without its first character, the sign.
private func signTakenOff(_ line: [TextPiece]) -> [TextPiece] {
    guard case .shown(let characters) = line.first else { return line }
    let rest = String(characters.dropFirst())
    return (rest.isEmpty ? [] : [.shown(rest)]) + line.dropFirst()
}

/// The words of a push's body.
public enum QuestionsPushWords {
    /// Beside the start of a change that is cut.
    public static func startShown(lines: Int) -> AppWords {
        lines == 1
            ? "The start of the change: its first line."
            : "The start of the change: its first \(countWords(lines)) lines."
    }
    /// The control that reads the rest of the change onto the card.
    public static let seeAll: AppWords = "See all of it"
    /// Where "See all of it" was, when the rest could not be read. The
    /// line under the answers says what that means for the yes.
    public static let cannotRead: AppWords = "The rest of the change could not be read."
    /// While the rest is read.
    public static let reading: AppWords = "Reading the rest of the change"
    /// Beside a file that can run code.
    public static let canRunCode: AppWords = "can run code"
    /// Beside a file that changes how GitHub shows the change.
    public static let changesHowShown: AppWords = "changes how GitHub shows it"
    /// The lines a file adds and removes: "+12  -3", "+4".
    public static func lineCounts(added: Int, removed: Int) -> AppWords {
        let plus: AppWords = added > 0 || removed == 0 ? "+\(countWords(added))" : ""
        let minus: AppWords = removed > 0 ? "-\(countWords(removed))" : ""
        return AppWords.joined([plus, minus].filter { !$0.text.isEmpty }, separator: "  ")
    }
    /// What a file that is not text changes: its size.
    public static func notText(bytes: Int) -> AppWords {
        "not text, \(sizeWords(bytes: bytes))"
    }
    /// What happens to a file, when it is not changed in place.
    public static func status(_ status: String) -> ShownValue? {
        switch status {
        case "modified": nil
        case "added": .words("new")
        case "deleted": .words("deleted")
        case "type_changed": .words("type changed")
        default: .notKnown(RecordText(status, look: .mono))
        }
    }
}
