// What the board has open over its right side: a drawer, which is the
// page's own state and not a route, as a menu is. A view keeps it; a picture
// takes it from its fixture's `activity.drawer`. The drawer is drawn only
// while the board's answer still has what it is about.

import LinkRecords

/// What the board has open over its right side. A view keeps it as its own
/// state; a picture takes it from its fixture's `activity.drawer`.
public enum ActivityOpened: Sendable, Hashable {
    /// The drawer of a job's due time in Up next.
    case upNext(job: JobId, at: Time)
}

/// What the fixture's `activity.drawer` opens: `{"up_next": {"job": ...,
/// "at": ...}}`. Anything else opens nothing.
public func activityOpened(_ local: Json?) -> ActivityOpened? {
    guard case .object(let fields) = local,
        case .object(let due) = fields["up_next"],
        case .string(let job) = due["job"],
        case .string(let at) = due["at"],
        let time = Time(text: at)
    else { return nil }
    return .upNext(job: JobId(rawValue: job), at: time)
}

/// A drawer the board draws, with what it is about from the board's answer.
public enum ActivityDrawer: Sendable, Equatable {
    /// A job's due time in Up next.
    case upNext(DueTime)
}

/// The drawer to draw, while the board still has what it is about. Once a
/// due time ran the board no longer lists it, and the drawer closes. A time
/// the owner skipped stays in Up next, so its drawer stays.
public func activityDrawer(_ opened: ActivityOpened, on board: ActivityBoardReturns)
    -> ActivityDrawer?
{
    switch opened {
    case .upNext(let job, let at):
        board.upNext.first { $0.job.job == job && $0.at.date == at.date }.map { .upNext($0) }
    }
}

/// The drawer to draw now. While the board is read again, or could not be
/// read, `board` is nil, and the drawer drawn last stays if it is still the
/// one open, so an act on its way keeps its card and can say a refusal.
public func activityDrawerShown(
    _ opened: ActivityOpened?, on board: ActivityBoardReturns?, last: ActivityDrawer?
) -> ActivityDrawer? {
    guard let opened else { return nil }
    guard let board else { return last.flatMap { $0.isOpen(opened) ? $0 : nil } }
    return activityDrawer(opened, on: board)
}

extension ActivityDrawer {
    /// Whether this is the drawer of what the board has open.
    func isOpen(_ opened: ActivityOpened) -> Bool {
        switch (self, opened) {
        case (.upNext(let due), .upNext(let job, let at)):
            due.job.job == job && due.at.date == at.date
        }
    }
}

/// Whether a card's drawer is the one open, so the card is drawn picked.
public func activityIsOpen(_ card: ActivityBoardCard, _ opened: ActivityOpened?) -> Bool {
    switch (card.opens, opened) {
    case (.dueTime(let due), .upNext(let job, let at)?):
        due.job.job == job && due.at.date == at.date
    default:
        false
    }
}
