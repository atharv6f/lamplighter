// A step whose result is outside text, as a chat draws it on "ChatOutside":
// a box that says what was read from outside, whether the detector flagged
// it as reading like an instruction to Lamplighter, and how many characters
// in it a reader cannot see, with the way to the step's text spelled out.
// The count comes from the step's own result, read with `run.step`; until
// it is read, or where the service does not list that read, the box says
// nothing about it.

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

    /// A box with these parts; the gallery draws one alone.
    public init(target: MarkedText?, flagged: Bool, unseen: Int?) {
        self.target = target
        self.flagged = flagged
        self.unseen = unseen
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
        target: step.target, flagged: step.flagged, unseen: result.map { unseenCount(in: $0) })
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
    /// The way to the step's text, each hidden character named.
    public static let spelledOut: AppWords = "See the text, spelled out"
}
