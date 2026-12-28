// "Later": puts a thing that needs the owner off until nine the next morning.

import Foundation
import LinkRecords
import Words

/// When a thing put off now is back: tomorrow at 9:00, by the owner's clock.
public func needsYouLater(now: Date, zone: DrawingZone) -> Time {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    let tomorrow = calendar.date(byAdding: .day, value: 1, to: now) ?? now
    // A day whose clocks skip nine o'clock gives the next time there is.
    let nine = calendar.date(bySettingHour: 9, minute: 0, second: 0, of: tomorrow) ?? tomorrow
    return Time(nine)
}

/// Whether the thing can be put off now. A question that closes before it
/// would be back can't: it would be answered no without the owner seeing it
/// again.
public func canBePutOff(_ entry: AttentionEntry, now: Date, zone: DrawingZone) -> Bool {
    guard entry.kind == .question, let closes = entry.due else { return true }
    return closes.date > needsYouLater(now: now, zone: zone).date
}
