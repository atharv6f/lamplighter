// The calls of one connection: their numbers, and which answer is whose. A
// new connection starts a new book, numbered from 1 again.

import LinkRecords

/// Numbers calls, matches answers to them, and says which ran out of time.
public struct CallBook: Sendable {
    private var nextNumber = 1
    private var waiting: [Int: WaitingCall] = [:]
    /// Calls whose time ran out. Their answer may still come, and is then
    /// applied to the store like any other.
    private var late: [Int: String] = [:]

    /// Makes a book with no calls.
    public init() {}

    /// Gives the next call its number, and notes when its answer is due:
    /// 5 seconds for `link.hello`, 30 for any other.
    public mutating func begin(_ method: String, at now: Double) -> Int {
        let number = nextNumber
        nextNumber += 1
        let allowed =
            method == Calls.linkHello.row.name
            ? Limits.helloAnswerSeconds : Limits.callAnswerSeconds
        waiting[number] = WaitingCall(method: method, due: now + allowed)
        return number
    }

    /// Says whose answer this is.
    public mutating func answer(_ number: Int) -> AnswerMatch {
        if let call = waiting.removeValue(forKey: number) {
            return .waited(call.method)
        }
        if let method = late.removeValue(forKey: number) {
            return .late(method)
        }
        return (1..<nextNumber).contains(number) ? .answeredBefore : .neverSent
    }

    /// Takes out every call whose answer is overdue, and gives their numbers
    /// and methods, the earliest due first.
    public mutating func overdue(at now: Double) -> [OverdueCall] {
        let due = waiting.filter { $0.value.due <= now }
            .sorted { ($0.value.due, $0.key) < ($1.value.due, $1.key) }
        for (number, call) in due {
            waiting[number] = nil
            late[number] = call.method
        }
        return due.map { OverdueCall(number: $0.key, method: $0.value.method) }
    }

    /// When the next waiting call becomes overdue, or nil when none waits.
    public var nextDue: Double? {
        waiting.values.map(\.due).min()
    }
}

private struct WaitingCall: Sendable {
    let method: String
    let due: Double
}

/// Whose an answer is.
public enum AnswerMatch: Sendable, Equatable {
    /// The call of this method was waiting for it.
    case waited(String)
    /// The call of this method had run out of time. The answer is applied,
    /// and nobody waits for it.
    case late(String)
    /// The call was answered already. The second answer is ignored.
    case answeredBefore
    /// No call on this connection had the number: a breach.
    case neverSent
}

/// A call whose answer did not come in time.
public struct OverdueCall: Sendable, Equatable {
    /// Its number.
    public let number: Int
    /// Its method.
    public let method: String

    /// Gathers a call's number and method.
    public init(number: Int, method: String) {
        self.number = number
        self.method = method
    }
}
