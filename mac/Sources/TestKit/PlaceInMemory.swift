// Where the app lies, kept in memory.

import Ports

/// A fake `AppPlace` that notes each move and moves nothing.
public actor PlaceInMemory: AppPlace {
    /// What was asked of it, in order.
    public private(set) var moves: [String] = []
    private let inApplications: Bool
    private var works: Bool

    /// An app that lies in Applications or not, and whose moves work or not.
    public init(inApplications: Bool = true, works: Bool = true) {
        self.inApplications = inApplications
        self.works = works
    }

    /// As it was made.
    public nonisolated func isInApplications() -> Bool { inApplications }

    /// Notes it.
    public func moveToApplications() -> Bool {
        moves.append("applications")
        return works
    }

    /// Notes it.
    public func moveToTrash() -> Bool {
        moves.append("trash")
        return works
    }

    /// Whether the moves after this one work.
    public func letMovesWork(_ work: Bool) { works = work }
}
