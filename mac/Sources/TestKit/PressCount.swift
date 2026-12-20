// The presses the trial app takes while a task is done, for the count of how
// many a task needs: each click, and each key that moves or answers (Return,
// Escape, Tab, the arrows, a shortcut), but not the letters typed. Kept
// while the app runs and written one press a line, with its time, so the
// presses between a task's start and its end can be counted.

import Foundation

/// The file named by `--press-count` in the trial app's arguments, or nil
/// when the app is not counting presses.
public func pressCountFile(_ arguments: [String]) -> String? {
    guard let at = arguments.firstIndex(of: "--press-count"), arguments.indices.contains(at + 1)
    else { return nil }
    return arguments[at + 1]
}

/// One kind of press.
public enum PressKind: String, Sendable, Equatable {
    /// A click of the pointer.
    case click
    /// A key that moves or answers, or a shortcut.
    case key
}

/// The Mac's codes of the keys that move or answer, as `NSEvent.keyCode`
/// gives them: Return, Tab, Escape, the keypad's Enter and the four arrows.
private let movingKeys: Set<UInt16> = [36, 48, 53, 76, 123, 124, 125, 126]

/// Whether a key counts as a press: one that moves or answers, or any key
/// held with Command or Control. A letter, a space or a delete is typing.
public func keyIsAPress(code: UInt16, withCommandOrControl: Bool) -> Bool {
    withCommandOrControl || movingKeys.contains(code)
}

/// One press, and its time in seconds since 1970.
public struct Press: Sendable, Equatable {
    /// When it was taken.
    public let seconds: Double
    /// What it was.
    public let kind: PressKind
}

/// The presses taken, each with its time.
public struct PressCount: Sendable, Equatable {
    /// Each press, in order.
    public private(set) var presses: [Press] = []

    /// No press yet.
    public init() {}

    /// A press was taken at this time.
    public mutating func pressed(_ kind: PressKind, at seconds: Double) {
        presses.append(Press(seconds: seconds, kind: kind))
    }

    /// The file's text: one press a line, its time in seconds since 1970
    /// with three decimals, a point whatever the Mac's language, then its
    /// kind.
    public var text: String {
        presses.map { String(format: "%.3f", $0.seconds) + " " + $0.kind.rawValue + "\n" }
            .joined()
    }
}
