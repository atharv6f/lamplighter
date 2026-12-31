// A tab while it is dragged along its row: the place it would take, and how
// the others make room for it.

/// A tab that is dragged along its row.
public struct TabDrag: Sendable, Equatable {
    /// Its place before, from 0.
    public let from: Int
    /// How wide each tab is, in their order.
    let widths: [Double]
    /// How far it was moved to the right. Less than 0 is to the left.
    public private(set) var moved: Double = 0

    /// A tab that isn't moved yet.
    public init(from: Int, widths: [Double]) {
        self.from = from
        self.widths = widths
    }

    /// The pointer went this far. The tab stays in its row.
    public mutating func moves(by distance: Double) {
        let left = widths[..<from].reduce(0, +), right = widths[(from + 1)...].reduce(0, +)
        moved = min(max(distance, -left), right)
    }

    /// The place it takes when it is let go: past each tab that it covers half
    /// of.
    public var place: Int {
        var place = from, passed = 0.0
        while moved > 0, place + 1 < widths.count, moved > passed + widths[place + 1] / 2 {
            place += 1
            passed += widths[place]
        }
        while moved < 0, place > 0, -moved > passed + widths[place - 1] / 2 {
            place -= 1
            passed += widths[place]
        }
        return place
    }

    /// How far the tab at a place stands from there now.
    public func shift(of tab: Int) -> Double {
        if tab == from { return moved }
        if tab > from, tab <= place { return -widths[from] }
        if tab < from, tab >= place { return widths[from] }
        return 0
    }

    /// It was let go, and stands in its new place until the row is read again.
    public mutating func settles() {
        let place = place
        moved =
            place > from
            ? widths[(from + 1)...place].reduce(0, +) : -widths[place..<from].reduce(0, +)
    }
}
