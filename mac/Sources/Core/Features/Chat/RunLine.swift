// The quiet line under a run that ended: how its check judged it, what it
// changed by the action ledger's count and never by the model's words, and
// what can be opened. Then what follows the line: the first evidence of a
// failed check, and, under a private run that wrote files, that other chats
// can read them.

import LinkRecords
import Words

/// How a verdict's dot looks, as the line draws it beside its words.
public enum VerdictLook: Sendable, Equatable {
    /// A pass that verifies the work.
    case pass
    /// A pass that only says nothing obvious is wrong.
    case light
    /// A fail.
    case fail
    /// Not checked.
    case unknown
    /// Nothing to judge: a read-only run that changed nothing.
    case idle
    /// Not judged yet: the run has not ended.
    case atWork
}

/// One fact on a run's line, perhaps set apart from the rest.
public struct RunFact: Sendable, Equatable {
    /// The fact.
    public let words: AppWords
    /// Drawn in the darker ink, since it says something the owner must not
    /// miss, such as a reply that does not match the record.
    public let standsOut: Bool
}

/// The line under a run that ended.
public struct RunLine: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// Its verdict's dot.
    public let look: VerdictLook
    /// The verdict's words.
    public let verdict: AppWords
    /// What it changed, and anything else the line says of it.
    public let facts: [RunFact]
    /// The reply does not match the record, and the record's own words need
    /// its action ledger read.
    public let differs: Bool
    /// The model that answered when the first one asked could not, by its
    /// name in the settings.
    public let tookOver: String?
    /// The skills the run used, each a link to the skill.
    public let skills: [SkillName]
    /// Whether "Undo" is offered: the ledger holds a change that can be put
    /// back. The gate still decides whether the undo's page can open.
    public let canUndo: Bool
    /// The run's last reply, which "Copy" on the line copies, or nil when
    /// the run gave none.
    public let reply: ReplyRow?
}

/// What follows the last item of a run.
func afterRun(_ run: Run, rows: [ChatRow], input: ChatRowsInput) -> [ChatRow] {
    var rows = rows
    let steps = input.items.compactMap { item -> StepItem? in
        guard case .step(let step) = item, step.run == run.id else { return nil }
        return step
    }
    guard run.state == .ended else {
        var atWork = stepsAtWork(steps)
        let replied = input.items.contains { item in
            guard case .reply(let reply) = item else { return false }
            return reply.run == run.id
        }
        atWork.working = workingNow(
            run, session: input.session, steps: steps, replied: replied, writing: input.writing)
        return rows + [.stepsAtWork(run.id, atWork)]
    }
    let ending = endingChoices(run, session: input.session, leftAlone: input.leftAlone)
    if let at = rows.lastIndex(where: { $0.isNotice(of: run.id, in: input.items) }) {
        if case .notice(var notice) = rows[at] {
            notice.ending = ending
            rows[at] = .notice(notice)
        }
    } else if run.reason != .done, let detail = run.detail {
        rows.append(
            .notice(NoticeRow(id: "ended:" + run.id.rawValue, text: detail, ending: ending)))
    }
    // A stopped run's choices offer its undo already, and one undo is
    // enough under one run.
    let undoInEnding = if case .stopped(_, undo: .some) = ending { true } else { false }
    rows.append(
        .runLine(
            runLine(
                run, steps: steps, session: input.session, undoInEnding: undoInEnding,
                reply: lastReply(of: run.id, in: rows))))
    if run.verdict?.outcome == .fail, let evidence = run.verdict?.evidence.first {
        rows.append(
            .notice(NoticeRow(id: "evidence:" + run.id.rawValue, text: evidence.text, ending: nil)))
    }
    if run.private, run.changes > 0 {
        rows.append(.privateWrote(run.id, ChatWords.privateWrote(run.changes)))
    }
    return rows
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
        // Only the day's cap starts again by itself; a run's own limit does
        // not, and has nothing to raise here.
        return .capReached(run.id)
    default:
        return noAnswer(run, session: session).map(EndingChoices.noAnswer)
    }
}

/// The run's last reply among the rows: the reply row nearest above the
/// run's line, of this run. A notice is not a reply.
private func lastReply(of run: RunId, in rows: [ChatRow]) -> ReplyRow? {
    for row in rows.reversed() {
        if case .reply(let reply) = row, reply.run == run { return reply }
    }
    return nil
}

/// The run's line: its verdict and what it changed, "Undo" unless the run's
/// ending choices above it offer the undo, and the reply its "Copy" copies.
func runLine(
    _ run: Run, steps: [StepItem], session: Session, undoInEnding: Bool, reply: ReplyRow?
) -> RunLine {
    let (look, verdict) = verdictWords(run, kind: session.sessionKind)
    let changing = steps.filter { $0.actionClass != .read }
    let labels = Set(changing.map(\.label))
    var facts: [RunFact] = []
    let failed = changing.filter { $0.state == .failed }.count
    let refused = changing.filter { $0.state == .refused }.count
    // A read-only run's verdict, and a review's, already say that nothing
    // changed, so the line does not say it twice.
    let verdictSaysNothingChanged =
        look == .idle || (session.sessionKind == .review && run.changes == 0)
    if failed > 0 {
        facts.append(
            RunFact(
                words: StepWords.failed(failed, of: changing.count, labels: labels),
                standsOut: false))
    } else if refused > 0, run.changes == 0 {
        facts.append(RunFact(words: StepWords.refused(refused, labels: labels), standsOut: false))
    } else if run.differs {
        facts.append(RunFact(words: ChatWords.recordDiffers, standsOut: true))
    } else if !verdictSaysNothingChanged {
        facts.append(
            RunFact(words: StepWords.changed(run.changes, labels: labels), standsOut: false))
    }
    // Put back by an undo: the steps of its changes say so one by one.
    let undone = changing.filter { $0.state == .undone }.count
    if undone > 0 {
        facts.append(
            RunFact(words: ChatWords.undone(undone, of: run.changes), standsOut: false))
    }
    return RunLine(
        run: run.id, look: look, verdict: verdict, facts: facts, differs: run.differs,
        tookOver: run.totals?.tookOver, skills: run.totals?.skills ?? [],
        canUndo: runOffersUndo(run) && !undoInEnding,
        reply: reply)
}

/// Whether an undo of the run is offered: the ledger holds a change of it
/// that can still be put back, as the service says. Once an undo put every
/// change back, nothing is left to offer.
public func runOffersUndo(_ run: Run) -> Bool {
    run.canUndo && run.changes > 0
}

/// The verdict in a dot and words, from how the run ended and what its
/// check said.
func verdictWords(_ run: Run, kind: SessionKind) -> (VerdictLook, AppWords) {
    // A run still at work has no verdict yet. Its details open from the
    // board while it works, where "Not checked" would read as a result.
    if run.state == .working { return (.atWork, "Working, not checked yet") }
    if run.state == .asking { return (.atWork, "Waiting for an answer, not checked yet") }
    let outcome = run.verdict?.outcome ?? .unknown
    if outcome == .fail { return (.fail, "Failed") }
    switch run.reason {
    case .done?:
        if kind == .review { return (.light, "A review changes nothing") }
        if run.mode == .readOnly, run.changes == 0 { return (.idle, "Read only. Nothing changed") }
        guard outcome == .pass else { return (.unknown, "Done, not checked") }
        return run.verdict?.strength == .verifies
            ? (.pass, "Done, verified") : (.light, "Done, not verified")
    case .cancelled?, .limit?:
        return outcome == .pass
            ? (.light, "Stopped, not verified") : (.unknown, "Stopped, not checked")
    case .failed?:
        return (.fail, "Did not finish")
    default:
        return (.unknown, "Not checked")
    }
}

extension ChatRow {
    /// Whether the row is a notice the service sent in the run's own items.
    fileprivate func isNotice(of run: RunId, in items: [Item]) -> Bool {
        guard case .notice(let notice) = self else { return false }
        return items.contains { item in
            guard case .reply(let reply) = item else { return false }
            return reply.id.rawValue == notice.id && reply.run == run
        }
    }
}
