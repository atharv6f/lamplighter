// A refused step, as a chat draws it. In Read only every step that is not a
// read is refused at once, so a run there can hold many; "ChatReadOnly"
// draws them as one box under the run's first one: how many were refused,
// and what each would have changed, from the record and never from the
// model's account. A step that was asked about and not given a yes ran
// because of its answer, which the question's own ended line says just
// above it ("You said no."); the rule's reason there would say only why it
// was asked. So it is drawn as not run, with what it would have touched. A
// step refused for any other reason is drawn on its own line with the
// rule's reason.

import LinkRecords
import Words

/// How a chat draws one refused step.
public enum QuestionsRefused: Sendable, Equatable {
    /// The run's first step that Read only refused: the box for all of
    /// them, in the order they were saved.
    case readOnly([StepItem])
    /// A later step that Read only refused: the first one's box holds it.
    case inTheBox
    /// A step whose question in the chat ended with no yes: not run, for
    /// the reason the question's ended line gives.
    case notRun(StepItem)
    /// A step refused for another reason, on its own line.
    case alone(StepItem)
}

/// The id the service gives the rule that refuses every change in Read only.
let questionsReadOnlyRule = "mode_read_only"

/// How a chat draws `step`, from the chat's items, or nil when the step was
/// not refused.
public func questionsRefused(_ step: StepItem, in items: [Item]) -> QuestionsRefused? {
    guard step.state == .refused else { return nil }
    guard step.rule == questionsReadOnlyRule else {
        return wasAsked(step, in: items) ? .notRun(step) : .alone(step)
    }
    // The service gives this rule only to a step it refused, so the rule
    // alone picks the run's other refusals.
    let inRun = items.compactMap { item -> StepItem? in
        guard case .step(let other) = item, other.run == step.run,
            other.rule == questionsReadOnlyRule
        else { return nil }
        return other
    }
    return inRun.first?.id == step.id ? .readOnly(inRun) : .inTheBox
}

/// Whether the chat holds a question that was put for the step. A child's
/// call that would have asked is refused with the asking rule and no
/// question, and keeps the rule's reason.
private func wasAsked(_ step: StepItem, in items: [Item]) -> Bool {
    items.contains { item in
        if case .question(let question) = item { question.step == step.id } else { false }
    }
}

/// The steps a Read only box lists before "Show the other N".
public let questionsReadOnlyShownFirst = 3

/// The words of a refused step.
public enum QuestionsRefusedWords {
    /// The box's first line, with how many were refused.
    public static func readOnly(_ count: Int) -> AppWords {
        let refused: AppWords =
            count == 1 ? "One change was refused" : "\(countWords(count)) changes were refused"
        return refused
            + ", because this chat is in Read only. This is what it would have changed, from the record."
    }
    /// The link under the first steps, when there are more.
    public static func showOthers(_ count: Int) -> AppWords {
        count == 1 ? "Show the other one" : "Show the other \(countWords(count))"
    }
    /// Over a step refused for another reason.
    public static let refused: AppWords = "Refused"
    /// Over a step whose question ended with no yes.
    public static let notRun: AppWords = "Not run"
    /// Where a step has no target: its tool's name follows.
    public static let tool: AppWords = "Tool"
}
