// One step of a run in full, as the chat's side panel shows it: the call as
// it was saved, whether the owner was asked, the result as it was saved, and
// the model's own words beside it, kept apart since nothing checked them.

import Foundation
import LinkRecords
import Words

/// One step in full.
public struct ChatStepPanel: Sendable, Equatable {
    /// The panel's title: "Step 1 of 4".
    public let title: AppWords
    /// What the call did: "Searched files".
    public let what: StepName
    /// When it ran and how long it took: "At 14:01. It took under a second."
    public let when: AppWords
    /// The tool, as the code names it.
    public let tool: RecordText
    /// Each argument of the call, by its name.
    public let arguments: [ChatArgument]
    /// Whether the owner was asked.
    public let asked: ShownValue
    /// The rule's reason, in the harness's words.
    public let rule: MarkedText
    /// What the tool gave back.
    public let result: MarkedText?
    /// The tool reported a failure.
    public let resultFailed: Bool
    /// What the model wrote beside the call, shown closed.
    public let modelWords: MarkedText?
    /// Said beside the model's words: its own words, or a summary of its
    /// thinking.
    public let modelWordsAre: AppWords
    /// The next call of the run, if there is one.
    public let next: ChatNextStep?
}

/// One argument of a call.
public struct ChatArgument: Sendable, Equatable {
    /// Its name.
    public let name: RecordText
    /// Its value.
    public let value: MarkedText
}

/// The call after this one, and the words on the control that opens it.
public struct ChatNextStep: Sendable, Equatable {
    /// The call.
    public let item: ItemId
    /// "Step 2", or "Next call" within the same model call.
    public let words: AppWords
}

/// What the panel needs besides the read's answer.
struct ChatStepInput {
    /// The run's step items the chat holds, oldest first.
    let steps: [StepItem]
    /// The run's model calls, by its totals. Nil when it has none yet.
    let modelCalls: Int?
    /// The zone times are drawn in.
    let zone: DrawingZone
}

/// One step in full, from `run.step`'s answer.
func chatStepPanel(_ answer: RunStepReturns, input: ChatStepInput) -> ChatStepPanel {
    let step = answer.step
    let total = max(input.modelCalls ?? 0, modelCalls(of: input.steps).count, step.step)
    return ChatStepPanel(
        title: ChatWords.stepOf(step.step, total),
        what: StepWords.done(label: step.label, tool: step.tool),
        when: ChatWords.ranAt(
            clockTime(step.at.date, in: input.zone),
            seconds: step.endedAt.map { $0.date.timeIntervalSince(step.at.date) }),
        tool: RecordText(step.tool, look: .mono),
        arguments: answer.arguments.map {
            ChatArgument(name: RecordText($0.name, look: .mono), value: $0.value)
        },
        asked: ChatWords.decision.shown(step.decision),
        rule: step.ruleReason,
        result: answer.result, resultFailed: answer.resultFailed,
        modelWords: answer.modelWords,
        modelWordsAre: answer.wordsAreSummary
            ? ChatWords.summaryNotChecked : ChatWords.ownWordsNotChecked,
        next: nextStep(after: step, in: input.steps))
}

/// The call saved after this one: in the same model call it is the "Next
/// call", else the next step by its number.
private func nextStep(after step: StepItem, in steps: [StepItem]) -> ChatNextStep? {
    guard let at = steps.firstIndex(where: { $0.id == step.id }), at + 1 < steps.count else {
        return nil
    }
    let next = steps[at + 1]
    let words = next.step == step.step ? ChatWords.nextCall : ChatWords.stepNumbered(next.step)
    return ChatNextStep(item: next.id, words: words)
}
