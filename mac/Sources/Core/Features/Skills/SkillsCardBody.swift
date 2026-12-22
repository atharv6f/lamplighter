// A skill's body on the card of the question that saves it: the skill's
// text, as the question carries it. The contract sends that text whole, so
// the body reads nothing more. A text that came cut all the same cannot be
// shown whole, so the card takes no yes for it.

import LinkRecords
import Observation

/// The body of a question that saves a skill.
@MainActor @Observable public final class SkillsCardBody: CardPart {
    /// The skill's text as it came. Nil only for a question that was
    /// replaced by one that saves no skill.
    public private(set) var text: MarkedText?

    /// The body for a question.
    public init(question: Question) {
        text = question.proposesSkill
    }

    /// Whether the text is on the card whole: always, unless it came cut.
    public var isWhole: Bool {
        text?.cut != true
    }

    /// Whether the text came cut, which nothing can read whole.
    public var cannotReadWhole: Bool {
        text?.cut == true
    }

    /// The question came again with a new mark: its text replaces the old.
    public func recordChanged(to question: Question) {
        text = question.proposesSkill
    }
}
