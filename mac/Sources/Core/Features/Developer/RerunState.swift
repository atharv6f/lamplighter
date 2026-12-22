// "Run again from a step": two ways to see what a run would have done with
// one thing different. Asking the model again sends one saved call again and
// runs no tool. A re-run from a step carries on as a rehearsal, where every
// change and outward action is refused and saved as "would have". Both are
// long work the service keeps beside the first run.

import Foundation
import LinkRecords
import Words

/// What the page draws.
public struct RerunState: Sendable, Equatable {
    /// The run's name, once the run is read.
    public let run: DeveloperRunName?
    /// The model calls that can be picked, from 1. Empty while the run is
    /// not read.
    public let steps: [Int]
    /// The call picked.
    public let step: Int
    /// The model asked again.
    public let askAgain: DeveloperWork<RerunAskedAgain>
    /// The re-run in rehearsal.
    public let fromStep: DeveloperWork<RerunRehearsed>
}

/// What the model answered when the saved call was sent again, beside what
/// it answered the first time.
public struct RerunAskedAgain: Sendable, Equatable {
    /// What it answered the first time. Nil when no reply was saved for the
    /// call, as for a call stopped part way.
    public let first: RerunAnswer?
    /// What it answered this time. None of its calls ran.
    public let now: RerunAnswer
    /// Whether it asked for the same calls as the first time.
    public let same: AppWords
    /// What asking cost.
    public let cost: AppWords
}

/// One answer of the model at the step.
public struct RerunAnswer: Sendable, Equatable {
    /// What it wrote. Nil when it wrote no words, only calls.
    public let words: MarkedText?
    /// The tools it asked for, as the code names them.
    public let calls: [RecordText]
}

/// What the rehearsal did.
public struct RerunRehearsed: Sendable, Equatable {
    /// The rehearsal's run, to compare with the first.
    public let run: RunId
    /// How many changes and outward actions it would have made, each refused.
    public let refused: AppWords
    /// Whether it needed the web or an account, which a rehearsal cannot
    /// reach, so it saw nothing.
    public let sawNothing: Bool
}

/// The page, from the run's read and the work each act started.
@MainActor public func rerunState(
    step: Int, run: ReadState<RunGetReturns>, askAgain: LinkOperation?,
    fromStep: LinkOperation?, store: Store, now: Date, zone: DrawingZone
) -> RerunState {
    var name: DeveloperRunName?
    var steps: [Int] = []
    if case .loaded(let answer) = run {
        name = developerRunName(
            answer.run, sessions: store.sessions, now: now, zone: zone)
        steps = Array(1...max(1, answer.run.totals?.steps ?? 1))
    }
    let asked: DeveloperWork<AskedAgain> = developerWork(started: askAgain, store: store)
    let rehearsed: DeveloperWork<Rehearsal> = developerWork(started: fromStep, store: store)
    return RerunState(
        run: name, steps: steps, step: step, askAgain: asked.developerMapped(rerunAskedAgain),
        fromStep: rehearsed.developerMapped(rerunRehearsed))
}

private func rerunAskedAgain(_ asked: AskedAgain) -> RerunAskedAgain {
    RerunAskedAgain(
        first: asked.firstReply.map { rerunAnswer(words: $0, calls: asked.firstCalls ?? []) },
        now: rerunAnswer(words: asked.reply, calls: asked.calls),
        same: asked.same
            ? "It asked for the same calls as the first time"
            : "It asked for other calls than the first time",
        cost: moneyWords(asked.cost))
}

private func rerunAnswer(words: MarkedText, calls: [String]) -> RerunAnswer {
    RerunAnswer(
        words: words.text.isEmpty ? nil : words, calls: calls.map { RecordText($0, look: .mono) })
}

private func rerunRehearsed(_ rehearsal: Rehearsal) -> RerunRehearsed {
    RerunRehearsed(
        run: rehearsal.run.id,
        refused: countWords(rehearsal.refused)
            + (rehearsal.refused == 1
                ? " change or outward action was refused and saved as \"would have\""
                : " changes and outward actions were refused and saved as \"would have\""),
        sawNothing: rehearsal.sawNothing)
}
