// Where a run's time went, one row after another: the model thinking, the
// tools it called, and its response. Every time is worked out from the
// moments the service saved: the model works from the end of one tool call
// to the start of the next.

import Foundation
import LinkRecords
import Words

/// A run's time.
public enum RunTimeline: Sendable, Equatable {
    /// One row for each stretch of it, oldest first.
    case shown([TimelineRow])
    /// The run's steps are older than the chat has read: only its counts.
    case counted(AppWords)
}

/// One stretch of a run.
public struct TimelineRow: Sendable, Equatable {
    /// "Thinking", "Read 12 files" or "Response".
    public let name: StepName
    /// Who worked in it.
    public let worker: TimelineWorker
    /// Where it starts, as a share of the whole run from 0 to 1.
    public let start: Double
    /// How long it is, as a share of the whole run.
    public let length: Double
    /// How long it took: "0.4 s".
    public let took: AppWords
    /// Whether that holds the time the owner took to answer a question.
    public let waitedForYou: Bool
    /// The step its row opens. Nil for the model's own stretches.
    public let opens: ItemId?
    /// What its row opens in Phoenix.
    public let trace: TracePlace
}

/// Who worked in a stretch of a run.
public enum TimelineWorker: Sendable, Equatable {
    /// The model, thinking about what to do next.
    case thinking
    /// The model, writing its response.
    case response
    /// A tool, by its kind of work.
    case tool(StepKind)
    /// Lamplighter's check of the result.
    case check
}

/// A stretch shorter than this is left out unless a tool worked in it: it is
/// the time between two saved records and no one's work.
private let leastSeconds = 0.05

/// The run's timeline, or its counts when its steps are not held here. A run
/// still at work has it up to the last step that ended, and nil before the
/// first: the service counts a run's steps only at its end.
func runTimeline(_ run: Run, steps held: [StepItem], repliedAt: Time?) -> RunTimeline? {
    let begun = run.startedAt.date
    let steps = run.endedAt == nil ? held.filter { $0.endedAt != nil } : held
    guard let ended = (run.endedAt ?? steps.compactMap(\.endedAt).last)?.date, ended > begun,
        !steps.isEmpty || repliedAt != nil
    else {
        return run.totals.map {
            .counted(ChatWords.stepsCounted(steps: $0.steps, calls: $0.toolCalls))
        }
    }
    let whole = ended.timeIntervalSince(begun)
    var rows: [TimelineRow] = []
    var reached = begun
    func add(
        _ name: StepName, _ worker: TimelineWorker, from: Date, to end: Date,
        trace: TracePlace, calls: [StepItem] = []
    ) {
        let seconds = max(end.timeIntervalSince(from), 0)
        if calls.isEmpty, seconds < leastSeconds { return }
        rows.append(
            TimelineRow(
                name: name, worker: worker, start: from.timeIntervalSince(begun) / whole,
                length: seconds / whole, took: ChatWords.shortTime(seconds: seconds),
                waitedForYou: calls.contains { $0.decision == .ask }, opens: calls.first?.id,
                trace: trace))
    }
    for call in modelCalls(of: steps) {
        for calls in besideEachOther(call.calls) {
            let first = calls[0]
            add(
                .words(ChatWords.thinking), .thinking, from: reached, to: first.at.date,
                trace: .modelCall(call.number))
            let end = calls.map { ($0.endedAt ?? $0.at).date }.max() ?? first.at.date
            add(
                stepName(calls), .tool(StepWords.kind(label: first.label)), from: first.at.date,
                to: end, trace: .toolCall(first.id), calls: calls)
            reached = max(reached, end)
        }
    }
    if let replied = repliedAt?.date {
        // The last model call wrote the response.
        add(
            .words(ChatWords.response), .response, from: reached, to: replied,
            trace: run.totals.map { .modelCall($0.steps) } ?? .run)
        reached = max(reached, replied)
    }
    if run.verdict != nil {
        add(.words(ChatWords.checkedTheResult), .check, from: reached, to: ended, trace: .run)
    }
    return .shown(rows)
}

/// One model call's tool calls, with those beside each other of one label
/// together.
private func besideEachOther(_ calls: [StepItem]) -> [[StepItem]] {
    calls.reduce(into: []) { groups, call in
        if groups.last?.last?.label == call.label {
            groups[groups.count - 1].append(call)
        } else {
            groups.append([call])
        }
    }
}

/// What these tool calls did, by their record: a call that the mode
/// refused, or that failed, is never named as done.
private func stepName(_ calls: [StepItem]) -> StepName {
    let first = calls[0]
    let labels = Set(calls.map(\.label))
    let refused = calls.filter { $0.state == .refused }.count
    let failed = calls.filter { $0.state == .failed }.count
    if refused == calls.count {
        return .words(StepWords.refused(refused, labels: labels))
    }
    if failed > 0 {
        return .words(StepWords.failed(failed, of: calls.count, labels: labels))
    }
    return StepWords.done(label: first.label, tool: first.tool, calls: calls.count)
}
