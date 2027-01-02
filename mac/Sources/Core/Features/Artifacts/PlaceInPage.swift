// Where something in an artifact's page is on the screen, and where the app
// puts the cards and the marks that belong to it.

/// A box in the part of the page that is in view, from its top left corner.
public struct PlaceInPage: Sendable, Equatable, Decodable {
    /// Its left edge.
    public let left: Double
    /// Its top edge, which is under 0 once it is scrolled out at the top.
    public let top: Double
    /// Its size.
    public let width, height: Double

    /// The right edge.
    public var right: Double { left + width }
    /// The bottom edge.
    public var bottom: Double { top + height }

    init(left: Double, top: Double, width: Double, height: Double) {
        self.left = left
        self.top = top
        self.width = width
        self.height = height
    }

    /// Reads the four numbers the script in the page gives.
    public init(from decoder: any Decoder) throws {
        let numbers = try [Double](from: decoder)
        guard numbers.count == 4, numbers.allSatisfy(\.isFinite) else {
            throw DecodingError.dataCorrupted(
                .init(codingPath: decoder.codingPath, debugDescription: "not four numbers"))
        }
        self.init(left: numbers[0], top: numbers[1], width: numbers[2], height: numbers[3])
    }

    /// Where a card for this place has its top left corner: right under it,
    /// or over it when there is more room there, and never past an edge.
    public func card(width: Double, height: Double, in room: (width: Double, height: Double))
        -> (left: Double, top: Double)
    {
        let gap = 10.0
        let under = bottom + gap
        let over = top - gap - height
        let wanted = under + height <= room.height || over < 0 ? under : over
        return (
            min(max(left, 0), max(room.width - width, 0)),
            min(max(wanted, 0), max(room.height - height, 0))
        )
    }

    /// Where a round button on this place's upper right corner has its own top
    /// left corner. Half of it is on the place, so that the pointer gets to it
    /// from inside, and crosses nothing else that would take the button away.
    func buttonOnCorner(side: Double, in room: (width: Double, height: Double))
        -> (left: Double, top: Double)
    {
        (
            min(max(right - side / 2, 0), max(room.width - side, 0)),
            min(max(top - side / 2, 0), max(room.height - side, 0))
        )
    }

    /// Where the button has its top left corner when this is the place of marked
    /// words. It covers none of them: it stands beside their first line, or over
    /// or under them where there is no room beside them. Only words with no room
    /// on any side of them have it on their first line.
    func buttonBesideWords(side: Double, in room: (width: Double, height: Double))
        -> (left: Double, top: Double)
    {
        let lowest = max(room.height - side, 0)
        if right + side <= room.width {
            // Level with a line that is lower than the button.
            let level = top + min(height - side, 0) / 2
            return (max(right, 0), min(max(level, 0), lowest))
        }
        let left = max(min(right, room.width) - side, 0)
        if top >= side { return (left, min(top - side, lowest)) }
        if bottom <= lowest { return (left, max(bottom, 0)) }
        return (left, min(max(top, 0), lowest))
    }
}

/// Where the folded comments stand along the page's edge.
public enum FoldedPlaces {
    /// The top of each, in the order of `places`: level with what it is on, and
    /// lower when another one is there already, or higher when there is no more
    /// room under it. One whose place isn't in the page stands at the top. Nil for one that is scrolled out of view.
    public static func tops(_ places: [PlaceInPage?], each height: Double, in room: Double)
        -> [Double?]
    {
        var tops: [Double?] = Array(repeating: nil, count: places.count)
        var free = 0.0
        let order = places.indices.sorted {
            (places[$0]?.top ?? -.infinity, $0) < (places[$1]?.top ?? -.infinity, $1)
        }
        for index in order {
            if let place = places[index], place.bottom < 0 || place.top > room { continue }
            let top = max(places[index]?.top ?? 0, free)
            tops[index] = top
            free = top + height
        }
        // Those that stand past the bottom push the ones over them up.
        var bottom = room
        for index in order.reversed() {
            guard let top = tops[index] else { continue }
            tops[index] = max(min(top, bottom - height), 0)
            bottom = min(top, bottom - height)
        }
        return tops
    }
}
