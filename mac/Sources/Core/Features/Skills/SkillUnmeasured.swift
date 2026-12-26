// "Put it in use now, without a trial" by the question that saves a skill.
// Putting a skill in use with no trial is `candidate.promote` with
// `not_measured`, which names a suggestion and the mark it was shown with.
// The question carries the skill's text and no suggestion: one exists only
// once the owner says yes. So on a live service nothing ties the control to
// a call the app can send, and it is drawn off with words that say where the
// suggestion is put in use once it is kept: on its own page. Only
// a fixture of the scripted link names a suggestion, and there the control
// sends the promote. The app sends no message of its own for it.

import LinkRecords
import Words

/// The control that puts a proposed skill in use with no trial.
@MainActor public final class SkillUnmeasured {
    /// The act. Nil on the reader, and where no suggestion is known.
    public let control: ActControl<CandidatePromoteParams, CandidatePromoteReturns>?
    private let suggestion: (id: ConfigId, rev: Rev)?

    /// The control for a chat, with the suggestion a scripted fixture names,
    /// or none on a live service.
    public init(acts: ActRunner?, suggestion: (id: ConfigId, rev: Rev)?) {
        self.suggestion = suggestion
        control = suggestion == nil ? nil : acts?.control(for: Calls.candidatePromote)
    }

    /// Why the control is off, or nil when it takes a press.
    public var offBecause: AppWords? {
        if suggestion == nil { return SkillsWords.keepItFirst }
        return nil
    }

    /// Puts the suggestion in use with no trial.
    public func press() async {
        guard let control, let suggestion else { return }
        await control.press(
            CandidatePromoteParams(
                candidate: suggestion.id, candidateRev: suggestion.rev, notMeasured: true))
    }
}
