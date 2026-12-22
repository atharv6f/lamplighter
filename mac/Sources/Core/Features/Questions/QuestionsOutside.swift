// A step whose result is outside text, as a chat draws it on "ChatOutside":
// a box that says what was read from outside, the start of the text itself,
// whether the detector flagged it as reading like an instruction to
// Lamplighter, and how many characters in it a reader cannot see, with the
// way to the step's text spelled out. The start and the count come from the
// step's own result, read with `run.step`; until it is read, or where the
// service does not list that read, the box says nothing of either.

import LinkRecords
import Words

/// What the box for a step that read outside text says.
public struct QuestionsOutsideNote: Sendable, Equatable {
    /// What the step read, as the service names it.
    public let target: MarkedText?
    /// Whether the detector flagged the text as reading like an instruction.
    public let flagged: Bool
    /// How many characters in the text a reader cannot see, once the step's
    /// result is read. Nil while it is not.
    public let unseen: Int?
    /// The start of the text, once the step's result is read. Nil while it
    /// is not, and when the step read nothing.
    public let opening: QuestionsOutsideOpening?

    /// A box with these parts; the gallery draws one alone.
    public init(
        target: MarkedText?, flagged: Bool, unseen: Int?, opening: QuestionsOutsideOpening? = nil
    ) {
        self.target = target
        self.flagged = flagged
        self.unseen = unseen
        self.opening = opening
    }
}

/// The start of a text read from outside, as the box shows it: its first
/// lines, so a step that printed a few lines shows them all and a long page
/// shows where it begins. It stays a marked text, with the ranges of its
/// unseen characters cut to it, so it is drawn as any outside text is.
public struct QuestionsOutsideOpening: Sendable, Equatable {
    /// The most lines the box shows.
    public static let mostLines = 6
    /// The most characters the box shows, counted in code points, so one
    /// very long line cannot fill the chat.
    public static let mostCharacters = 480

    /// The start shown.
    public let text: MarkedText
    /// True when the text goes on past it.
    public let more: Bool

    /// The start of a text. Nil when it holds nothing but line ends.
    public init?(of whole: MarkedText) {
        let scalars = Array(whole.text.unicodeScalars)
        var end = min(scalars.count, Self.mostCharacters)
        var lineEnds = 0
        for place in 0..<end where scalars[place] == "\n" {
            lineEnds += 1
            if lineEnds == Self.mostLines {
                end = place
                break
            }
        }
        // A start that ends with line ends shows no empty line under it.
        var shown = end
        while shown > 0, Self.endsALine(scalars[shown - 1]) { shown -= 1 }
        guard shown > 0 else { return nil }
        text = MarkedText(
            text: String(String.UnicodeScalarView(scalars[..<shown])), source: whole.source,
            unseen: whole.unseen.compactMap { range in
                range.start < shown
                    ? Unseen(start: range.start, end: min(range.end, shown), name: range.name) : nil
            }, cut: false)
        more = whole.cut || !scalars[end...].allSatisfy(Self.endsALine)
    }

    private static func endsALine(_ scalar: Unicode.Scalar) -> Bool {
        scalar == "\n" || scalar == "\r"
    }
}

/// The step of a chat's item that a chat draws this box for: one that read
/// outside text, or whose text the detector flagged. A refused step did not
/// run, so it read nothing; its own line says why it was refused.
public func questionsReadOutside(_ item: Item) -> StepItem? {
    guard case .step(let step) = item, step.state != .refused,
        step.readOutside || step.flagged
    else { return nil }
    return step
}

/// The box for a step, with its result once read.
public func questionsOutsideNote(_ step: StepItem, result: MarkedText?) -> QuestionsOutsideNote {
    QuestionsOutsideNote(
        target: step.target, flagged: step.flagged, unseen: result.map { unseenCount(in: $0) },
        opening: result.flatMap { QuestionsOutsideOpening(of: $0) })
}

/// The words of the box.
public enum QuestionsOutsideWords {
    /// Over the box.
    public static let label: AppWords = "From outside"
    /// Under what was read, when the detector flagged it.
    public static let flagged: AppWords =
        "Part of this text reads like an instruction to Lamplighter. It was treated as text to read, and nothing in it was obeyed."
    /// How many characters in it cannot be seen. Nil when none.
    public static func unseen(_ count: Int) -> AppWords? {
        switch count {
        case ..<1: nil
        case 1: "It also holds one character you cannot see."
        default: "It also holds \(countWords(count)) characters you cannot see."
        }
    }
    /// Under the start of the text, when it goes on.
    public static let goesOn: AppWords = "The text goes on."
    /// The way to the step's text, each hidden character named.
    public static let spelledOut: AppWords = "See the text, spelled out"
}
