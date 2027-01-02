// What stands under the answer of a run that ended: how it came out when the
// owner should know, what it changed that can be put back, by the action
// ledger's count and never by the model's words, and the reply that "Copy"
// copies.

import Foundation
import LinkRecords
import Words

/// What stands under the answer of a run that ended.
public struct RunLine: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// How it came out, or nil when all is well: a good result is in the
    /// run's details, and nothing is said of it here.
    public let result: RunResult?
    /// How many of its changes failed: "6 of 40 edits didn't happen". Nil when
    /// none did.
    public let failed: AppWords?
    /// What it changed that can still be put back, on one card. Nil when
    /// there is nothing to undo.
    public let changed: RunChanges?
    /// The model that answered when the first one asked could not, by its
    /// name in the settings.
    public let tookOver: String?
    /// The skills the run used, each a link to the skill.
    public let skills: [SkillName]
    /// Whether each of its changes may have a card of its own, with an Undo:
    /// under the chat's newest run, once it ended.
    public let listsUndo: Bool
    /// The run's last reply, which "Copy" copies, or nil when the run gave
    /// none.
    public let reply: ReplyRow?
    /// The message to send again for another answer, or nil when it can't be.
    public internal(set) var tryAgain: ItemId?

    /// How long the answer took: "42s", "2m 05s". Nil when the service didn't
    /// say when the run ended.
    public let took: AppWords?

    /// Why the result reads as it does, said only when something failed or
    /// needs a look.
    public var note: ResultReason? {
        switch result?.look {
        case .fail?, .doubt?: result?.reason
        default: nil
        }
    }

    /// Whether anything is said before the presses under the answer.
    public var saysMore: Bool {
        result != nil || failed != nil || tookOver != nil || !skills.isEmpty
    }
}

/// What a run changed, on one card with one Undo.
public struct RunChanges: Sendable, Equatable {
    /// The kind of work, for the card's icon.
    public let kind: StepKind
    /// "9 files edited", or "1 event added, 1 draft saved".
    public let words: AppWords
    /// How much of that an undo put back, or nil when none of it.
    public let undone: AppWords?
}

/// What each run's items hold, read once for all of a chat's runs: a chat of
/// thousands of items read again for each of its runs took seconds.
struct RunItems {
    /// Each run's steps, oldest first.
    private(set) var steps: [RunId: [StepItem]] = [:]
    /// The runs with a reply among the items.
    private(set) var replied: Set<RunId> = []
    /// The run of each reply item, by the item's id, which a notice row
    /// carries as its own.
    private(set) var replyRuns: [String: RunId] = [:]

    /// Reads the items.
    init(_ items: [Item]) {
        for item in items {
            switch item {
            case .step(let step): steps[step.run, default: []].append(step)
            case .reply(let reply):
                guard let run = reply.run else { continue }
                replied.insert(run)
                replyRuns[reply.id.rawValue] = run
            default: continue
            }
        }
    }
}

/// Adds what follows the last item of a run to `rows`. The run's own rows
/// all stand from `first` on, so only those are looked through.
func afterRun(
    _ run: Run, rows: inout [ChatRow], from first: Int, items: RunItems, input: ChatRowsInput
) {
    let steps = items.steps[run.id] ?? []
    guard run.state == .ended else {
        guard !input.waitsForModel else { return }
        let working = workingNow(
            run, session: input.session, steps: steps, replied: items.replied.contains(run.id),
            writing: input.writing, thinking: input.thinking)
        if let working { rows.append(.working(working)) }
        return
    }
    var saysItStopped = run.reason == .cancelled
    let ending = endingChoices(run, session: input.session, leftAlone: input.leftAlone)
    if let at = rows[first...].lastIndex(where: { $0.isNotice(of: run.id, in: items) }) {
        if case .notice(var notice) = rows[at] {
            notice.ending = ending
            rows[at] = .notice(notice)
        }
    } else if run.reason != .done, let detail = run.detail {
        rows.append(
            .notice(NoticeRow(id: "ended:" + run.id.rawValue, text: detail, ending: ending)))
    } else if case .stopped = ending {
        // The run kept the words it had written, so its reply stands where a
        // notice would, and the choices need a line to stand under.
        let words = MarkedText(
            text: ChatWords.stopped.text, source: .harness, unseen: [], cut: false)
        rows.append(
            .notice(NoticeRow(id: "ended:" + run.id.rawValue, text: words, ending: ending)))
    } else {
        saysItStopped = false
    }
    let isLast =
        input.session.state == .idle && input.sends.isEmpty && input.waiting.isEmpty
        && input.items.last { $0.run != nil }?.run == run.id
    if let pages = ownPagesRow(run.id, steps: steps, isLast: isLast) {
        rows.append(.ownPages(pages))
    }
    // A stopped run's choices offer its undo already, and one undo is
    // enough under one run.
    let undoInEnding = if case .stopped(_, undo: .some) = ending { true } else { false }
    rows.append(
        .runLine(
            runLine(
                run, of: input.session, result: saysItStopped ? nil : runResult(run), steps: steps,
                undoInEnding: undoInEnding,
                reply: lastReply(of: run.id, in: rows[first...]))))
}

/// What the owner can do about how the run ended: only for the chat's
/// newest run, only while the chat is idle, and not once the owner left it.
private func endingChoices(_ run: Run, session: Session, leftAlone: Set<RunId>) -> EndingChoices? {
    guard session.run == run.id, session.state == .idle, !leftAlone.contains(run.id) else {
        return nil
    }
    switch run.reason {
    case .cancelled?:
        return .stopped(run.id, undo: run.canUndo && run.changes > 0 ? run.changes : nil)
    case .limit? where run.limit?.resetsAt != nil:
        // Only the day's limit starts again by itself.
        return .capReached(run.id)
    case .limit? where session.sessionKind != .job:
        // A job may have a limit of its own, which its page changes.
        return .runLimitReached
    default:
        return noAnswer(run, session: session).map(EndingChoices.noAnswer)
    }
}

/// The run's last reply among the rows: the reply row nearest above the
/// run's line, of this run. A notice is not a reply, and neither is what the
/// model wrote before a step, unless that was the answer and the reply only
/// a word after it.
private func lastReply(of run: RunId, in rows: ArraySlice<ChatRow>) -> ReplyRow? {
    let words = rows.reversed().compactMap { row -> ReplyRow? in
        if case .reply(let reply) = row, reply.run == run { reply } else { nil }
    }
    guard let last = words.first(where: { !$0.beforeStep }) else { return nil }
    return words.first(where: \.beforeStep) ?? last
}

/// What stands under the run's answer: how it came out unless the notice above
/// it says so, its changes unless the run's ending choices above it offer
/// their undo, and the reply its "Copy" copies.
private func runLine(
    _ run: Run, of session: Session, result: RunResult?, steps: [StepItem], undoInEnding: Bool,
    reply: ReplyRow?
) -> RunLine {
    let offersUndo = runOffersUndo(run) && !undoInEnding
    return RunLine(
        run: run.id, result: result.flatMap { $0.isGood ? nil : $0 }, failed: failedChanges(steps),
        changed: offersUndo ? changesOf(run, steps: steps) : nil,
        tookOver: run.totals?.tookOver, skills: run.totals?.skills ?? [],
        listsUndo: (offersUndo || changedItsOwnPages(steps)) && !undoInEnding
            && run.changes <= RunUndo.mostLines && session.run == run.id,
        reply: reply,
        took: run.endedAt.map {
            // Never "0s": something was done, however quick.
            WorkingWords.elapsed(
                seconds: max(1, Int($0.date.timeIntervalSince(run.workSince.date))))
        })
}

/// Whether an undo of the run is offered: the ledger holds a change of it
/// that can still be put back, as the service says. Once an undo put every
/// change back, nothing is left to offer.
public func runOffersUndo(_ run: Run) -> Bool {
    run.canUndo && run.changes > 0
}

/// Whether a step changed something on one of Lamplighter's own pages. What is
/// so after it is said in its own sentence, also when no undo is left.
private func changedItsOwnPages(_ steps: [StepItem]) -> Bool {
    steps.contains { $0.label == "changed_lamplighter" && $0.state == .done }
}

/// How many of the run's changes failed, or nil when none did: those of the
/// action ledger, and those of artifacts and facts, which are kept beside it.
/// Blocked steps are not counted: a step blocked with no question has no class
/// saved, so changes and reads can't be told apart among them.
private func failedChanges(_ steps: [StepItem]) -> AppWords? {
    let changing = withoutThoseMadeGood(steps).filter {
        $0.actionClass != .read || StepWords.changesBesideTheLedger($0.label)
    }
    let failed = changing.filter { $0.state == .failed }.count
    guard failed > 0 else { return nil }
    return StepWords.failed(failed, of: changing.count, labels: Set(changing.map(\.label)))
}

/// The steps without each failed change of an artifact that a later one came
/// through after. The service answers a first try with how to write such a
/// thing, or with what the chat has already, so a try that failed on the way is
/// no news.
private func withoutThoseMadeGood(_ steps: [StepItem]) -> [StepItem] {
    let through = steps.lastIndex {
        StepWords.changesAnArtifact($0.label) && $0.state == .done
    }
    guard let through else { return steps }
    return steps[..<through].filter {
        !(StepWords.changesAnArtifact($0.label) && $0.state == .failed)
    } + steps[through...]
}

/// What the run changed, by the ledger's count.
private func changesOf(_ run: Run, steps: [StepItem]) -> RunChanges {
    let changing = steps.filter { $0.actionClass != .read }
    let parts = StepWords.changed(
        run.changes, kinds: kinds(changing.filter { didHappen($0.state) }))
    let undone = changing.filter { $0.state == .undone }.count
    return RunChanges(
        kind: parts.count == 1 ? parts[0].kind : .edit,
        words: .joined(parts.map(\.words), separator: ", "),
        undone: undone > 0 ? ChatWords.undone(undone, of: run.changes) : nil)
}

/// The steps counted by label, in the order each label first came.
private func kinds(_ steps: [StepItem]) -> [StepCount] {
    var labels: [String] = []
    for step in steps where !labels.contains(step.label) { labels.append(step.label) }
    return labels.map { label in
        let ofLabel = steps.filter { $0.label == label }
        let targets = ofLabel.compactMap { touched($0.target, by: $0.tool)?.text }
        return StepCount(
            label: label, count: ofLabel.count,
            things: targets.count == ofLabel.count ? Set(targets).count : nil)
    }
}

extension ChatRow {
    /// Whether the row is a notice the service sent in the run's own items.
    fileprivate func isNotice(of run: RunId, in items: RunItems) -> Bool {
        guard case .notice(let notice) = self else { return false }
        return items.replyRuns[notice.id] == run
    }
}
