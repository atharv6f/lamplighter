// The safety record: every allow, ask and deny with the rule that decided it,
// how each question ended, and every change of a mode, newest first. The
// rule, the tool and the kind of action are written as the code writes them,
// for a developer; what happened is in plain words.

import Foundation
import LinkRecords
import Words

/// What the safety record draws.
public struct SafetyRecordState: Sendable, Equatable {
    /// The decisions held, newest first.
    public let rows: [SafetyRecordRow]
    /// Whether more can be read after the last row.
    public let more: MorePages
    /// The rules that decided something in the period, for the filter.
    public let rules: [SafetyRecordRule]
}

/// A rule the record can be filtered by. The view draws its name and hands
/// the rule back; only the read's params take the name out.
public struct SafetyRecordRule: Sendable, Hashable {
    /// The rule's name as the code writes it, for the read.
    let name: String
    /// The name, as the filter draws it.
    public var shown: RecordText { RecordText(name, look: .mono) }
}

/// One decision, or one change of a mode.
public struct SafetyRecordRow: Sendable, Equatable {
    /// When, as a time of day today and with its day before.
    public let at: AppWords
    /// The mark beside it.
    public let mark: SafetyRecordMark
    /// What was decided about.
    public let what: SafetyRecordWhat
    /// Why, in the code's own terms: "rule web_reads: ask".
    public let why: RecordText
    /// What came of it: "Asked." and how its question ended.
    public let outcome: SafetyRecordOutcome
    /// Whether the detector flagged what the call read.
    public let flagged: Bool
    /// The step's own page, when the decision belongs to a step.
    public let opens: Route?
}

/// What came of a decision: "Allowed", or "Asked." and how the question
/// ended, in the words a closed question's card uses.
public struct SafetyRecordOutcome: Sendable, Equatable {
    /// What the rules did.
    public let said: AppWords
    /// How its question ended, when it asked and the question has ended.
    public let ending: ShownValue?
}

/// The mark beside a decision.
public enum SafetyRecordMark: Sendable, Equatable {
    /// Done with: allowed, answered or recorded.
    case quiet
    /// A question still waits for the owner.
    case waiting
    /// Refused.
    case refused
}

/// What a decision was about.
public enum SafetyRecordWhat: Sendable, Equatable {
    /// A tool's call, in a chat or a job when the store knows which.
    case call(tool: RecordText, place: SafetyRecordPlace?)
    /// A chat's mode was changed to this one.
    case modeChange(chat: RecordText?, to: ShownValue)
}

/// Where a call was made.
public enum SafetyRecordPlace: Sendable, Equatable {
    /// In a job's run.
    case job(RecordText)
    /// In a chat, private or not. A chat with no name yet is nil.
    case chat(RecordText?, isPrivate: Bool)
}

/// The safety record, from its list's pages and the chats the store holds.
@MainActor public func safetyRecordState(
    _ list: PagedList<RecordDecisionsReturns>, store: Store, now: Date, zone: DrawingZone
) -> SafetyRecordState {
    let rows = list.pages.flatMap(\.rows).map { row in
        safetyRecordRow(row, session: store.sessions[row.session], now: now, zone: zone)
    }
    let rules = Set(list.pages.flatMap { $0.byRule.keys })
    return SafetyRecordState(
        rows: rows, more: list.more, rules: rules.sorted().map { SafetyRecordRule(name: $0) })
}

/// One row, from the decision and its chat.
func safetyRecordRow(_ row: DecisionRow, session: Session?, now: Date, zone: DrawingZone)
    -> SafetyRecordRow
{
    SafetyRecordRow(
        at: safetyRecordTime(row.at.date, now: now, zone: zone),
        mark: safetyRecordMark(row), what: safetyRecordWhat(row, session: session),
        why: RecordText(safetyRecordWhy(row), look: .mono), outcome: safetyRecordOutcome(row),
        flagged: row.flagged, opens: stepRoute(row))
}

private func safetyRecordTime(_ at: Date, now: Date, zone: DrawingZone) -> AppWords {
    ownerDay(at, in: zone) == ownerDay(now, in: zone)
        ? clockTime(at, in: zone) : dayAndTime(at, in: zone)
}

private func safetyRecordMark(_ row: DecisionRow) -> SafetyRecordMark {
    if row.decision == .deny { return .refused }
    if row.decision == .ask, row.ending == nil { return .waiting }
    return .quiet
}

private func safetyRecordWhat(_ row: DecisionRow, session: Session?) -> SafetyRecordWhat {
    let name = session?.name.map { RecordText($0) }
    if let mode = row.modeTo {
        return .modeChange(chat: name, to: SharedWords.permissionMode.shown(mode))
    }
    return .call(tool: RecordText(row.tool ?? "", look: .mono), place: place(of: session))
}

private func place(of session: Session?) -> SafetyRecordPlace? {
    guard let session else { return nil }
    if let job = session.job {
        return .job(RecordText(job.job.rawValue))
    }
    return .chat(session.name.map { RecordText($0) }, isPrivate: session.private)
}

/// The decision in the code's own terms. A rule that decided names itself
/// and what it decided, with the kind of action it allowed; a question no
/// rule allowed says so; a yes that needs the stronger confirmation adds the
/// code's reason.
func safetyRecordWhy(_ row: DecisionRow) -> String {
    guard row.modeTo == nil else { return "mode change" }
    let decided = row.decision?.rawValue ?? ""
    var why: String
    if let rule = row.rule {
        why = "rule \(rule): \(decided)"
        if row.decision == .allow, let kind = row.actionClass {
            why += " \(kind.rawValue)"
        }
    } else {
        why = "no rule allows it: \(decided)"
    }
    if let strong = row.strong {
        why += ". \(strong.rawValue)"
    }
    return why
}

/// What came of the decision, in plain words.
func safetyRecordOutcome(_ row: DecisionRow) -> SafetyRecordOutcome {
    if row.modeTo != nil { return SafetyRecordOutcome(said: "Recorded", ending: nil) }
    switch row.decision {
    case .allow: return SafetyRecordOutcome(said: "Allowed", ending: nil)
    case .deny: return SafetyRecordOutcome(said: "Refused", ending: nil)
    case .skipped: return SafetyRecordOutcome(said: "Not reached", ending: nil)
    case .ask: return askedOutcome(row)
    // A decision value newer than this app.
    default: return SafetyRecordOutcome(said: "Not known to this app", ending: nil)
    }
}

private func askedOutcome(_ row: DecisionRow) -> SafetyRecordOutcome {
    let asked: AppWords = row.strong == nil ? "Asked." : "Asked, stronger confirmation."
    guard let ending = row.ending else {
        return SafetyRecordOutcome(said: asked + " Waiting", ending: nil)
    }
    return SafetyRecordOutcome(said: asked, ending: QuestionWords.ending.shown(ending))
}

/// The step's own page: the chat's page of one step of a run.
private func stepRoute(_ row: DecisionRow) -> Route? {
    guard let run = row.run, let step = row.step else { return nil }
    return .runStep(row.session, run, step)
}
