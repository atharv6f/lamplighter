// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link/.
// Do not edit it by hand: change the area's file there and run `make records`.

import Foundation

/// Any JSON value: what the contract calls `Json`.
public enum Json: Codable, Sendable, Equatable {
    case null
    case bool(Bool)
    case int(Int)
    case double(Double)
    case string(String)
    case array([Json])
    case object([String: Json])

    /// Reads any JSON value. A whole number stays whole.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() {
            self = .null
        } else if let value = try? container.decode(Bool.self) {
            self = .bool(value)
        } else if let value = try? container.decode(Int.self) {
            self = .int(value)
        } else if let value = try? container.decode(Double.self) {
            self = .double(value)
        } else if let value = try? container.decode(String.self) {
            self = .string(value)
        } else if let value = try? container.decode([Json].self) {
            self = .array(value)
        } else {
            self = .object(try container.decode([String: Json].self))
        }
    }

    /// Writes the value as it was read.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .null: try container.encodeNil()
        case .bool(let value): try container.encode(value)
        case .int(let value): try container.encode(value)
        case .double(let value): try container.encode(value)
        case .string(let value): try container.encode(value)
        case .array(let value): try container.encode(value)
        case .object(let value): try container.encode(value)
        }
    }
}

/// A moment, in UTC, written as ISO 8601 with a Z: `2026-12-09T22:15:04Z`. The
/// service may add a fraction of a second, and always writes its own times
/// with milliseconds: `2026-12-09T22:15:04.000Z`.
///
/// The text is kept as the service wrote it, because some calls take a time
/// back "as shown" and the service compares it as text.
public struct Time: Codable, Sendable, Hashable, Comparable {
    /// The text, as the service wrote it or as `init(_:)` made it.
    public let text: String
    /// The moment it names.
    public let date: Date

    /// Makes the time of a moment, to the whole second, in the service's own
    /// form with milliseconds. A call that takes a time refuses one without
    /// them.
    public init(_ date: Date) {
        let seconds = date.timeIntervalSince1970.rounded(.down)
        let whole = Date(timeIntervalSince1970: seconds)
        let parts = Time.calendar.dateComponents(
            [.year, .month, .day, .hour, .minute, .second], from: whole)
        let numbers = [
            parts.year, parts.month, parts.day, parts.hour, parts.minute, parts.second,
        ]
        let digits = zip(numbers, [4, 2, 2, 2, 2, 2]).map { number, width in
            let text = String(number ?? 0)
            return String(repeating: "0", count: max(0, width - text.count)) + text
        }
        let day = digits[0...2].joined(separator: "-")
        let clock = digits[3...5].joined(separator: ":")
        self.text = "\(day)T\(clock).000Z"
        self.date = whole
    }

    /// Reads a time's text, or gives nil when it is not of that form.
    public init?(text: String) {
        guard let date = Time.date(of: text) else { return nil }
        self.text = text
        self.date = date
    }

    /// Reads the time, and fails on a text that is not of its form.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.singleValueContainer()
        let text = try container.decode(String.self)
        guard let time = Time(text: text) else {
            throw DecodingError.dataCorruptedError(
                in: container, debugDescription: "Not a time: \(text)")
        }
        self = time
    }

    /// Writes the text as it was read.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(text)
    }

    /// Orders two times by the moments they name.
    public static func < (left: Time, right: Time) -> Bool {
        left.date < right.date
    }

    /// Says whether two times name the same moment, whatever their text.
    public static func == (left: Time, right: Time) -> Bool {
        left.date == right.date
    }

    /// Hashes the moment, as `==` compares it.
    public func hash(into hasher: inout Hasher) {
        hasher.combine(date)
    }

    private static let calendar: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return calendar
    }()

    /// The moment a text names: `YYYY-MM-DDTHH:MM:SS`, perhaps a dot and digits,
    /// then `Z`. A day or an hour that does not exist is refused.
    private static func date(of text: String) -> Date? {
        let characters = Array(text.utf8)
        guard characters.count >= 20, characters.last == UInt8(ascii: "Z") else {
            return nil
        }
        let shape = Array("dddd-dd-ddTdd:dd:dd".utf8)
        for (place, expected) in shape.enumerated() {
            let found = characters[place]
            let isDigit = found >= UInt8(ascii: "0") && found <= UInt8(ascii: "9")
            let fits = expected == UInt8(ascii: "d") ? isDigit : found == expected
            guard fits else { return nil }
        }
        func number(_ start: Int, _ count: Int) -> Int {
            characters[start..<start + count].reduce(0) {
                $0 * 10 + Int($1 - UInt8(ascii: "0"))
            }
        }
        var fraction = 0.0
        let rest = characters[19..<characters.count - 1]
        if !rest.isEmpty {
            let digits = rest.dropFirst()
            let allDigits = digits.allSatisfy {
                $0 >= UInt8(ascii: "0") && $0 <= UInt8(ascii: "9")
            }
            let isFraction = rest.first == UInt8(ascii: ".") && !digits.isEmpty
            guard isFraction, allDigits else { return nil }
            fraction = Double("0." + String(decoding: digits, as: UTF8.self)) ?? 0
        }
        let parts = DateComponents(
            year: number(0, 4), month: number(5, 2), day: number(8, 2),
            hour: number(11, 2), minute: number(14, 2), second: number(17, 2))
        guard let date = calendar.date(from: parts) else { return nil }
        // The calendar moves 30 February to 2 March. Reading the parts back
        // shows whether that happened.
        let back = calendar.dateComponents(
            [.year, .month, .day, .hour, .minute, .second], from: date)
        guard back == parts else { return nil }
        return date.addingTimeInterval(fraction)
    }
}

/// The id of an artifact: a document, slides, a sheet, a page or a whiteboard.
public struct ArtifactId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The id of a part of an artifact, such as a paragraph or a box on a slide.
public struct PartId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The id of a comment on an artifact: `c-` and twelve small hex digits. The client makes it.
public struct CommentId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// A session's id, as the event log has it.
public struct SessionId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The id of one thing in a session's timeline. It never changes, so a client can replace what it
/// holds under that id.
public struct ItemId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The id of one message to you in the outbox.
public struct OutId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The id of one working copy of a repository.
public struct WorkspaceId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The id of a folder of chats.
public struct FolderId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// A stored config's id: the hash of its text.
public struct ConfigId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// A job's id, which it keeps for good.
public struct JobId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The key of one occurrence of a job in the run ledger.
public struct OccurrenceKey: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The id of one long piece of work the service does for the app, such as a memory test.
public struct OperationId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// A fact's id. Example: m-0a1b2c3d4e5f.
public struct MemoryId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The id of one page the service waits for the app to lay out.
public struct PageLayoutId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// A question's id: the `approval_id` the harness saved when it asked.
public struct QuestionId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// A run's id, as `run_started` saved it.
public struct RunId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The row of one action in the action ledger.
public struct EffectId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: Int

    /// Makes the value.
    public init(rawValue: Int) {
        self.rawValue = rawValue
    }
}

/// The id of a copy of an artifact that was sent out, or of what a page's button proposed.
public struct SendId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// An id the client makes for one act, new for each act and kept for its repeats. A UUID is right.
public struct RequestId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// The id of one challenge: the service's request that an act be confirmed.
public struct ChallengeId: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// A place in the event log. It only grows.
public typealias Pos = Int

/// A mark that changes whenever a collection or a record changes. A client compares it and never
/// reads meaning into it.
public struct Rev: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// Where the next page of a list starts. Only the service reads it.
public struct Cursor: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// A hash the service made. A client passes it back unchanged to say what it was shown.
public struct Hash: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// One day, written 2026-12-09. Each call that takes one says whose day it is.
public struct Day: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}

/// Millionths of a dollar. Where a cost has no price, the field is null, never 0.
public typealias Money = Int

/// A skill's name, which is also its folder's name.
public struct SkillName: RawRepresentable, Codable, Sendable, Hashable {
    /// The value, as the service wrote it.
    public let rawValue: String

    /// Makes the value.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }
}
