// The safety record's two filters: the days it covers, and one rule or every
// decision. Each period starts at a midnight of the owner's day, so the read
// keeps the same params all day and is not sent again as the clock moves.

import Foundation
import LinkRecords
import Words

/// The days the safety record covers.
public enum SafetyRecordPeriod: Sendable, CaseIterable {
    case today, lastSevenDays, lastThirtyDays

    /// The period's words in its menu.
    public var words: AppWords {
        switch self {
        case .today: "Today"
        case .lastSevenDays: "The last 7 days"
        case .lastThirtyDays: "The last 30 days"
        }
    }

    /// How many of the owner's days the period holds, today included.
    var days: Int {
        switch self {
        case .today: 1
        case .lastSevenDays: 7
        case .lastThirtyDays: 30
        }
    }
}

/// The params of the safety record's read for a period and a rule. A nil
/// rule is every decision.
public func safetyRecordParams(
    _ period: SafetyRecordPeriod, rule: SafetyRecordRule?, now: Date, zone: DrawingZone
) -> RecordDecisionsParams {
    RecordDecisionsParams(
        from: Time(periodStart(period, now: now, zone: zone)), rule: rule?.name)
}

/// The midnight of the owner's day that begins the period.
private func periodStart(_ period: SafetyRecordPeriod, now: Date, zone: DrawingZone) -> Date {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    let today = calendar.startOfDay(for: now)
    return calendar.date(byAdding: .day, value: 1 - period.days, to: today) ?? today
}
