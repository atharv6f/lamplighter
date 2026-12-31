// The versions of a whiteboard that Undo and Redo go between while it is open.

/// The versions of an open whiteboard, and which of them it is like now.
///
/// Undo puts an earlier version back as the next one, so what was undone is
/// kept, and Redo puts that back again. A change asked for in the chat is one
/// step too.
struct BoardSteps: Equatable, Sendable {
    private var versions: [Int]
    private var at = 0
    private var known: Set<Int>

    /// Starts at the version that is opened, which has nothing before it here.
    init(_ version: Int) {
        versions = [version]
        known = [version]
    }

    /// The version Undo goes to.
    var back: Int? { at > 0 ? versions[at - 1] : nil }
    /// The version Redo goes to.
    var forward: Int? { at + 1 < versions.count ? versions[at + 1] : nil }

    /// The newest version known here.
    var newest: Int { known.max() ?? 0 }

    /// A version was read or saved. One that is new here is the next step, and
    /// what was undone before it can't be done again.
    mutating func came(_ version: Int) {
        guard version > newest else { return }
        versions = Array(versions[...at]) + [version]
        at += 1
        known.insert(version)
    }

    /// A version was saved from here. If somebody else saved one before it
    /// that wasn't read yet, that is a step of its own, or Undo would take
    /// both back.
    mutating func saved(_ version: Int) {
        came(version - 1)
        came(version)
    }

    /// Undo was done, and this version says what the one before did.
    mutating func wentBack(as version: Int) {
        guard at > 0 else { return }
        at -= 1
        known.insert(version)
    }

    /// Redo was done, and this version says what the one after did.
    mutating func wentForward(as version: Int) {
        guard forward != nil else { return }
        at += 1
        known.insert(version)
    }
}
