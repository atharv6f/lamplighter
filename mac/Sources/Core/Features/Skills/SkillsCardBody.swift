// A new skill on the card of the question that makes it: the line that says
// when it is used, then its text, both as the call gives them. The text waits
// behind a press, since most are a page long. In a chat that has read text
// from outside it is shown at once, because somebody else's words may be in it.

import LinkRecords
import Observation

/// The body of a question that makes a skill.
@MainActor @Observable public final class SkillsCardBody: CardPart {
    /// The line that says what the skill is for and when it is used.
    public private(set) var usedWhen: MarkedText?
    /// The skill's text. Nil only for a question that was replaced by one
    /// that makes no skill.
    public private(set) var text: MarkedText?
    /// Whether the text is on the card, and not behind its press.
    public var showsText: Bool

    /// The body for a question.
    public init(question: Question) {
        usedWhen = argument("description", of: question)
        text = argument("body", of: question)
        showsText = readOutside(question)
    }

    /// Whether both texts came whole, as the contract sends them.
    public var isWhole: Bool {
        usedWhen?.cut != true && text?.cut != true
    }

    /// Whether a text came cut. Nothing here can read the rest.
    public var cannotReadWhole: Bool { !isWhole }

    /// What the body and the card's heading say.
    public var argumentsItShows: Set<String> {
        ["name", "description", "body"]
    }

    /// The question came again with a new mark: its skill replaces the old.
    public func recordChanged(to question: Question) {
        usedWhen = argument("description", of: question)
        text = argument("body", of: question)
        showsText = readOutside(question)
    }
}

private func argument(_ name: String, of question: Question) -> MarkedText? {
    question.arguments.first { $0.name == name }?.value
}

/// Whether the chat has read text from outside, which is then why it asks.
private func readOutside(_ question: Question) -> Bool {
    question.rule == "tainted_standing" || question.whyStrong == .outsideText
}
