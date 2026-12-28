// "Sent and changed": what left this Mac, by the day, with who said yes to
// each and the way back where there is one. Built from `sent.list`, and one
// row's own page from `sent.get` and the step that made it.

import Foundation
import LinkRecords
import Words

/// The page of what was sent and changed.
public struct SentState: Sendable, Equatable {
    /// One group for each day that has a row, the newest first.
    public let days: [SentDay]
    /// Whether more is still to read.
    public let more: MorePages
}

/// One day of the page.
public struct SentDay: Sendable, Equatable, Identifiable {
    /// "Today", "Yesterday", "Sunday", or its date.
    public let name: AppWords
    /// What went out that day, the newest first.
    public let rows: [SentRow]

    /// The newest row tells the days apart.
    public var id: EffectId? { rows.first?.id }
}

/// One thing that left this Mac.
public struct SentRow: Sendable, Equatable, Identifiable {
    /// Its row in the ledger, which its page and its undo name.
    public let id: EffectId
    /// The chat or job run that made it.
    public let session: SessionId
    /// The step that made it.
    public let step: ItemId
    /// "Emailed mira@fenwick.example".
    public let title: [MemoryPiece]
    /// "You said yes with Touch ID, 10:14 AM".
    public let how: [MemoryPiece]
    /// What the owner should know of it: that it was undone, or that it is not
    /// known whether it happened.
    public let note: AppWords?
    /// The icon beside it.
    public let icon: SentIcon
    /// Whether Undo is offered.
    public let canUndo: Bool
}

/// The icon of a thing that went out.
public enum SentIcon: Sendable, Equatable, CaseIterable {
    case mail, calendar, message, page, code, other
}

/// The page for what the list has read.
public func sentState(
    _ list: PagedList<SentListReturns>, now: Date, zone: DrawingZone
) -> SentState {
    var days: [(day: Int, changes: [SentChange])] = []
    for change in list.pages.flatMap(\.changes) {
        let day = daysFromToday(change.at.date, now: now, in: zone)
        if days.last?.day == day {
            days[days.count - 1].changes.append(change)
        } else {
            days.append((day, [change]))
        }
    }
    return SentState(
        days: days.map { day in
            SentDay(
                name: SentWords.day(day.changes[0].at.date, now: now, in: zone),
                rows: day.changes.map { sentRow($0, zone: zone) })
        },
        more: list.more)
}

/// One change as its row says it.
func sentRow(_ change: SentChange, zone: DrawingZone) -> SentRow {
    SentRow(
        id: change.effect, session: change.session, step: change.step,
        title: SentWords.title(change),
        how: SentWords.who(change) + [.words(", " + clockTime(change.at.date, in: zone))],
        note: SentWords.note(change, zone: zone), icon: icon(change),
        canUndo: change.canUndo && change.undoneAt == nil)
}

private func icon(_ change: SentChange) -> SentIcon {
    switch change.label {
    case "sent_email", "saved_email_draft", "starred_email": .mail
    case "added_event": .calendar
    case "sent_slack_message", "saved_slack_draft": .message
    case "added_notion_page": .page
    case "pushed_branch": .code
    default: .other
    }
}

/// The page of one thing that went out.
public struct SentOneState: Sendable, Equatable {
    /// Its row, as the list has it.
    public let row: SentRow
    /// "Monday at 10:14 AM".
    public let when: AppWords
    /// The account it was made in, when the accounts are read and have it.
    public let account: AccountHead?
    /// What was sent or made, an argument at a time. Empty until it is read.
    public let arguments: [Argument]
    /// What Lamplighter had asked to send, when the owner changed it before
    /// their yes. Empty when they did not.
    public let askedFirst: [Argument]
    /// How it went, in order.
    public let story: [SentMoment]
    /// Why there is no way back, when there is none.
    public let noWayBack: AppWords?
    /// The job it was made for, which its page opens instead of a chat.
    public let job: JobId?
}

/// One moment of how it went.
public struct SentMoment: Sendable, Equatable {
    /// "10:14 AM".
    public let time: AppWords
    /// "You said yes with Touch ID."
    public let words: AppWords
}

/// The page of one change, with the step that made it once that is read.
public func sentOneState(
    _ change: SentChange, step: RunStepReturns?, accounts: ReadState<ConnectorListReturns>,
    now: Date, zone: DrawingZone
) -> SentOneState {
    let row = sentRow(change, zone: zone)
    let moment = change.at.date
    return SentOneState(
        row: row,
        when: SentWords.day(moment, now: now, in: zone) + " at " + clockTime(moment, in: zone),
        account: account(change.account, in: accounts),
        arguments: (step?.arguments ?? []).map(\.withAddressesOnLines),
        askedFirst: (step?.askedArguments ?? []).map(\.withAddressesOnLines),
        story: story(change, zone: zone),
        noWayBack: row.canUndo || change.undoneAt != nil ? nil : SentWords.noWayBack(change),
        job: change.job?.job)
}

private func account(
    _ id: String?, in accounts: ReadState<ConnectorListReturns>
) -> AccountHead? {
    guard let id, case .loaded(let list) = accounts else { return nil }
    return list.connectors.first { $0.server == id }.map(AccountHead.init)
}

private func story(_ change: SentChange, zone: DrawingZone) -> [SentMoment] {
    var moments: [(at: Time, words: AppWords)] = []
    if let asked = change.askedAt { moments.append((asked, SentWords.asked)) }
    if let yes = change.yesAt {
        moments.append((yes, SentWords.saidYes(change.yes, changed: change.changed)))
    }
    moments.append((change.at, SentWords.outcome(change)))
    if let undone = change.undoneAt { moments.append((undone, SentWords.undone + ".")) }
    return moments.map { SentMoment(time: clockTime($0.at.date, in: zone), words: $0.words) }
}
