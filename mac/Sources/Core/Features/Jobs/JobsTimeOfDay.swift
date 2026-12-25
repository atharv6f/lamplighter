// A job's own times. The jobs file writes a time of day as "07:30" and a job
// that runs once as "2026-12-20 09:00". The pages show both as every other
// time, "7:30 AM", and the form takes what the owner types and gives the
// service what it reads.

import LinkRecords
import Words

/// Whether the text is a time of day as the service reads one: two digits
/// for the hour, 00 to 23, a colon, and two for the minute, 00 to 59.
public func jobsTimeExists(_ text: String) -> Bool {
    jobsHourAndMinute(text) != nil
}

/// A time of day from the jobs file, as the pages show it: "7:30 AM". Text
/// that is no time of day is shown as it came.
public func jobsTimeShown(_ written: String) -> JobsLine {
    guard let time = jobsHourAndMinute(written) else {
        return JobsLine([.record(RecordText(written))])
    }
    return JobsLine(clockTime(hour: time.hour, minute: time.minute))
}

/// The day and time of a job that runs once: "Dec 20, 2026 at 9:00 AM". It
/// has its year, since the job may be set for any. Text that is no day and
/// time is shown as it came.
func jobsOnceShown(_ written: String) -> JobsLine {
    let parts = written.split(separator: " ", omittingEmptySubsequences: false).map(String.init)
    guard parts.count == 2, let time = jobsHourAndMinute(parts[1]),
        let year = Int(parts[0].prefix(4)),
        case .words(let day) = dayWords(Day(rawValue: parts[0]))
    else { return JobsLine([.record(RecordText(written))]) }
    return JobsLine("\(day), \(year) at \(clockTime(hour: time.hour, minute: time.minute))")
}

/// What the owner typed, as the service reads a time: "07:30" for "7:30 AM",
/// "7:30am" or "7:30", "19:00" for "7 PM" or "19:00". Nil when no clock shows
/// it. A time with neither AM nor PM is read on a clock of 24 hours, and the
/// form then shows which half of the day it took.
public func jobsTimeTyped(_ typed: String) -> String? {
    var text = typed.lowercased().filter { !$0.isWhitespace && $0 != "." }
    let half = ["am", "pm"].first { text.hasSuffix($0) }
    if half != nil {
        text.removeLast(2)
        // "7 PM" names an hour alone. Without its half, "7" could be either.
        if !text.contains(":") { text += ":00" }
    }
    if text.dropFirst().first == ":" {
        text = "0" + text
    }
    guard let time = jobsHourAndMinute(text) else { return nil }
    guard let half else { return text }
    guard (1...12).contains(time.hour) else { return nil }
    let hour = time.hour % 12 + (half == "pm" ? 12 : 0)
    return (hour < 10 ? "0" : "") + "\(hour)" + text.suffix(3)
}

/// The hour, 0 to 23, and the minute of a time written as "07:30".
private func jobsHourAndMinute(_ text: String) -> (hour: Int, minute: Int)? {
    let parts = text.split(separator: ":", omittingEmptySubsequences: false)
    guard parts.count == 2,
        parts.allSatisfy({ $0.count == 2 && $0.allSatisfy { $0.isASCII && $0.isNumber } }),
        let hour = Int(parts[0]), let minute = Int(parts[1]), hour < 24, minute < 60
    else { return nil }
    return (hour, minute)
}
