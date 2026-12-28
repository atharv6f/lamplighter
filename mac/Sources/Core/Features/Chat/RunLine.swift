// The quiet line under a run that ended: how it came out when there is
// something to say of it, what it changed by the action ledger's count and
// never by the model's words, and what can be opened, with the reason under
// it when the owner should look.

import LinkRecords
import Words

/// The line under a run that ended.
public struct RunLine: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// How it came out, or nil when there is nothing to say, as under a
    /// plain answer.
    public let result: RunResult?
    /// What it changed, or tried to, by the record. Empty when it changed
    /// nothing.
    public let changed: [WorkPart]
    /// How much of that an undo put back, or nil when none of it.
    public let undone: AppWords?
    /// The model that answered when the first one asked could not, by its
    /// name in the settings.
    public let tookOver: String?
    /// The skills the run used, each a link to the skill.
    public let skills: [SkillName]
    /// Whether "Undo" is offered: the ledger holds a change that can be put
    /// back. The gate still decides whether the undo's page can open.
    public let canUndo: Bool
    /// Whether each of its changes may have a line of its own, with an Undo:
    /// under the chat's newest run, once it ended.
    public let listsUndo: Bool
    /// The run's last reply, which "Copy" on the line copies, or nil when
    /// the run gave none.
    public let reply: ReplyRow?

    /// Why the result reads as it does, said under the line only when
    /// something failed or needs a look. A good result needs no reason here,
    /// and its details hold it.
    public var note: ResultReason? {
        switch result?.look {
        case .fail?, .doubt?: result?.reason
        default: nil
        }
    }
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
            writing: input.writing)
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
    if let pages = ownPagesRow(run.id, steps: steps) { rows.append(.ownPages(pages)) }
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
/// model wrote before a step.
private func lastReply(of run: RunId, in rows: ArraySlice<ChatRow>) -> ReplyRow? {
    for row in rows.reversed() {
        if case .reply(let reply) = row, reply.run == run, !reply.beforeStep { return reply }
    }
    return nil
}

/// The run's line: how it came out unless the notice above it says so, what
/// it changed, "Undo" unless the run's ending choices above it offer the undo,
/// and the reply its "Copy" copies.
private func runLine(
    _ run: Run, of session: Session, result: RunResult?, steps: [StepItem], undoInEnding: Bool,
    reply: ReplyRow?
) -> RunLine {
    let undone = steps.filter { $0.actionClass != .read && $0.state == .undone }.count
    return RunLine(
        run: run.id, result: result, changed: whatChanged(run, steps: steps),
        undone: undone > 0 ? ChatWords.undone(undone, of: run.changes) : nil,
        tookOver: run.totals?.tookOver,
        skills: run.totals?.skills ?? [], canUndo: runOffersUndo(run) && !undoInEnding,
        listsUndo: (runOffersUndo(run) || changedItsOwnPages(steps)) && !undoInEnding
            && run.changes <= RunUndo.mostLines && session.run == run.id,
        reply: reply)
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

/// What the run changed, or how many of its changes failed. A run that
/// changed nothing gets no words: that is what an answer is. Blocked steps
/// are counted in the row of steps above the reply and not again here: a
/// step blocked with no question has no class saved, so changes and reads
/// can't be told apart among them.
private func whatChanged(_ run: Run, steps: [StepItem]) -> [WorkPart] {
    let changing = steps.filter { $0.actionClass != .read }
    let labels = Set(changing.map(\.label))
    let failed = changing.filter { $0.state == .failed }.count
    if failed > 0 {
        let words = StepWords.failed(failed, of: changing.count, labels: labels)
        return [WorkPart(mark: .notDone, words: words)]
    }
    guard run.changes > 0 else { return [] }
    return StepWords.changed(run.changes, kinds: kinds(changing.filter { didHappen($0.state) }))
        .map { WorkPart(mark: .did($0.kind), words: $0.words) }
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
