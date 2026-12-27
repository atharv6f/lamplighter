// What the service asks of the small app for Reminders, and how it answers.
// Each is one JSON text: the request comes on the app's input, and the answer
// goes to its output.

import Foundation

/// One thing the service asks for.
public struct ReminderRequest: Decodable, Sendable, Equatable {
    /// What is to be done with the reminder of the key.
    public enum Act: String, Decodable, Sendable {
        case add, find, remove
    }

    /// The form of the request. There is one.
    let v: Int
    /// What is to be done.
    let act: Act
    /// When the service stops waiting, as a UTC time. Nothing is saved after it.
    let until: Date
    /// The service's folder for this request. Once it is gone the service has
    /// given the request up, and nothing is saved.
    let folder: String
    /// The reminder's own id, by which it is found again.
    let key: String
    /// The reminder to add. Nil for any other act.
    let reminder: NewReminder?

    private enum CodingKeys: String, CodingKey {
        case v, until, folder, key
        case act = "do"
    }

    /// Reads a request, and throws for one of any other form.
    public init(from decoder: any Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        v = try fields.decode(Int.self, forKey: .v)
        act = try fields.decode(Act.self, forKey: .act)
        folder = try fields.decode(String.self, forKey: .folder)
        key = try fields.decode(String.self, forKey: .key)
        let text = try fields.decode(String.self, forKey: .until)
        let form = Date.ISO8601FormatStyle(includingFractionalSeconds: true)
        guard v == 1, let time = try? form.parse(text), isKey(key) else {
            throw DecodingError.dataCorrupted(
                .init(codingPath: decoder.codingPath, debugDescription: "Not a request."))
        }
        until = time
        reminder = act == .add ? try NewReminder(from: decoder) : nil
    }
}

/// Whether the text may be a reminder's key. It goes into an address, so it
/// holds only what an address holds as it is.
private func isKey(_ text: String) -> Bool {
    !text.isEmpty && text.utf8.count <= 64
        && text.utf8.allSatisfy { byte in
            switch byte {
            case UInt8(ascii: "a")...UInt8(ascii: "z"), UInt8(ascii: "A")...UInt8(ascii: "Z"),
                UInt8(ascii: "0")...UInt8(ascii: "9"), UInt8(ascii: "-"), UInt8(ascii: "_"):
                true
            default: false
            }
        }
}

/// A reminder to add.
public struct NewReminder: Decodable, Sendable, Equatable {
    /// How often it comes again.
    public enum Repeat: String, Decodable, Sendable {
        case day, week, month, year
    }

    /// What it says.
    public let title: String
    /// When it is due, or nil for one with no time. With no hour it is for
    /// the whole day.
    public let due: DateComponents?
    /// How often it comes again, or nil for once.
    public let repeats: Repeat?
    /// It must go in a list that stays on this Mac.
    public let staysHere: Bool

    private enum CodingKeys: String, CodingKey {
        case title, day, time, zone, repeats
        case staysHere = "stays_here"
    }

    /// Reads a reminder, and throws for one whose day or time is none.
    public init(from decoder: any Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        title = try fields.decode(String.self, forKey: .title)
        repeats = try fields.decodeIfPresent(Repeat.self, forKey: .repeats)
        staysHere = try fields.decode(Bool.self, forKey: .staysHere)
        let day = try fields.decodeIfPresent(String.self, forKey: .day)
        let time = try fields.decodeIfPresent(String.self, forKey: .time)
        let zone = try fields.decode(String.self, forKey: .zone)
        guard let day else {
            due = nil
            return
        }
        guard let parts = dueParts(day: day, time: time, zone: zone) else {
            throw DecodingError.dataCorrupted(
                .init(codingPath: decoder.codingPath, debugDescription: "Not a day or a time."))
        }
        due = parts
    }

    /// The moment it rings, or nil for one that has no hour.
    public var rings: Date? {
        guard let due, due.hour != nil else { return nil }
        return due.date
    }
}

/// The parts of a day such as 2026-12-28 and a time such as 12:30, or nil when
/// they are none.
private func dueParts(day: String, time: String?, zone: String) -> DateComponents? {
    let days = day.split(separator: "-").compactMap { Int($0) }
    var parts = DateComponents()
    parts.calendar = Calendar(identifier: .gregorian)
    guard days.count == 3 else { return nil }
    (parts.year, parts.month, parts.day) = (days[0], days[1], days[2])
    if let time {
        let numbers = time.split(separator: ":").compactMap { Int($0) }
        guard numbers.count == 2, let place = TimeZone(identifier: zone) else { return nil }
        (parts.hour, parts.minute) = (numbers[0], numbers[1])
        parts.timeZone = place
    }
    // A day that the calendar does not have, such as 30 February, is refused.
    // The hour is left out of this: the clocks skip one once a year.
    var whole = DateComponents(year: parts.year, month: parts.month, day: parts.day)
    whole.calendar = parts.calendar
    let hourIsReal = (0..<24).contains(parts.hour ?? 0) && (0..<60).contains(parts.minute ?? 0)
    return whole.isValidDate && hourIsReal ? parts : nil
}

/// The one word the app answers with.
public enum ReminderAnswer: String, Sendable {
    case added, here, removed
    case notHere = "not_here"
    /// The owner said no to the Mac's question, now or earlier.
    case notAllowed = "not_allowed"
    /// The owner has not answered the Mac's question, or the time was over.
    case notAnswered = "not_answered"
    case noList = "no_list"
    case noListHere = "no_list_here"
    /// Reminders refused the change, and nothing was changed.
    case failed

    /// The answer as the text the service reads.
    public var text: String { #"{"answer": ""# + rawValue + #""}"# }
}
