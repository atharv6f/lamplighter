// Where everything on a whiteboard stands. Code places it all, so no box
// lies on another and no arrow runs through one.

/// A whiteboard with a place for each of its pieces.
///
/// The middle of the first box, where it stands by itself, is the point 0, 0.
/// So a box you dragged stays where you put it when others come or go.
public struct BoardLayout: Sendable {
    struct PlacedBox: Sendable {
        let box: Board.Box
        let lines: [String]
        var rect: BoardRect
    }

    struct PlacedGroup: Sendable {
        let group: Board.Group
        let rect: BoardRect
        /// The group's name, above its boxes.
        let name: BoardRect
    }

    struct PlacedArrow: Sendable {
        let arrow: Board.Arrow
        /// Where it leaves the first box, turns, and meets the second.
        let points: [BoardPoint]
        let lines: [String]
        /// Where its words stand, if it has any.
        let words: BoardRect?
    }

    let board: Board
    public let arrangement: Board.Arrangement
    private(set) var boxes: [PlacedBox]
    private(set) var groups: [PlacedGroup] = []
    private(set) var arrows: [PlacedArrow] = []
    /// How many times one thing lies on another.
    private(set) var faults = 0
    /// The rectangle round it all.
    private(set) var frame: BoardRect

    let text: BoardText
    let small: BoardText

    static let gap = 34.0
    static let groupRoom = 20.0

    /// Lays the board out for a place this wide. `textSize` is the size of
    /// the words in the boxes.
    ///
    /// The way the board itself names comes first. When it doesn't fit, the
    /// others are tried, and the first that fits is taken, or else the
    /// narrowest. A board with a box you dragged stays as it was then.
    public init(_ board: Board, width: Double, textSize: Double = 14) {
        if let spot = board.boxes.lazy.compactMap(\.spot).first {
            self.init(board, spot.arrangement, textSize)
            return
        }
        var best: BoardLayout?
        for arrangement in Self.arrangements(of: board) {
            let layout = BoardLayout(board, arrangement, textSize)
            // A little too wide is drawn a little smaller.
            if layout.faults == 0, layout.frame.width <= width * 1.1 {
                self = layout
                return
            }
            if let found = best,
                (found.faults, found.frame.width) <= (layout.faults, layout.frame.width)
            {
                continue
            }
            best = layout
        }
        self =
            best
            ?? BoardLayout(board, Board.Arrangement(way: board.way, sideBySide: false), textSize)
    }

    private static func arrangements(of board: Board) -> [Board.Arrangement] {
        // Groups whose steps go right read best below each other, and those
        // whose steps go down side by side.
        [board.way, board.way.other].flatMap { way in
            board.groups.isEmpty
                ? [Board.Arrangement(way: way, sideBySide: false)]
                : [way == .down, way == .right].map {
                    Board.Arrangement(way: way, sideBySide: $0)
                }
        }
    }

    /// Lays the board out in one arrangement, with the least room between the
    /// boxes in which nothing lies on anything else.
    private init(_ board: Board, _ arrangement: Board.Arrangement, _ textSize: Double) {
        var best: BoardLayout?
        for room in [1, 1.3, 1.7, 2.2, 3] {
            let layout = BoardLayout(board, arrangement, textSize, room: room)
            if best.map({ layout.faults < $0.faults }) ?? true { best = layout }
            if layout.faults == 0 { break }
        }
        self = best ?? BoardLayout(board, arrangement, textSize, room: 1)
        if board.boxes.contains(where: { $0.spot != nil }) { moveToSpots() }
    }

    private init(
        _ board: Board, _ arrangement: Board.Arrangement, _ textSize: Double, room: Double
    ) {
        self.board = board
        self.arrangement = arrangement
        text = BoardText(size: textSize)
        small = BoardText(size: (textSize * 0.86).rounded())
        frame = BoardRect(left: 0, top: 0, right: 0, bottom: 0)
        let text = text
        boxes = board.boxes.map { box in
            let lines = text.lines(box.text, most: textSize * 12)
            let inner = text.room(for: lines)
            // The ends of a question are round, so its words need more room.
            let sides = box.shape == .question ? 44.0 : 28.0
            let size = BoardSize(
                width: max(90, inner.width + sides).rounded(), height: inner.height + 24)
            return PlacedBox(
                box: box, lines: lines,
                rect: BoardRect(middle: BoardPoint(x: 0, y: 0), size: size))
        }
        let chains = placeBoxes(room: room)
        toFirstBox(chains)
    }

    /// The boxes that stand in one place together: a group's, those of none,
    /// and the notes no arrow joins to anything.
    private func fields() -> [[Int]] {
        let joined = Set(board.arrows.flatMap { [$0.from, $0.to] })
        let known = Set(board.groups.map(\.part))
        var order: [String] = []
        var fields: [String: [Int]] = [:]
        for (at, box) in board.boxes.enumerated() {
            let isLoose = box.shape == .note && box.group == nil && !joined.contains(box.key)
            // No part has a name such as these two.
            let field =
                isLoose ? " notes" : box.group.flatMap { known.contains($0) ? $0 : nil } ?? ""
            if fields[field] == nil { order.append(field) }
            fields[field, default: []].append(at)
        }
        // The notes stand under everything.
        let sorted = order.filter { $0 != " notes" } + order.filter { $0 == " notes" }
        return sorted.compactMap { fields[$0] }
    }

    /// Places each field by itself and then the fields beside each other.
    /// It gives the way of each arrow whose two boxes stand in one field.
    private mutating func placeBoxes(room: Double) -> [Int: [BoardPoint]] {
        var chains: [Int: [BoardPoint]] = [:]
        let places = Dictionary(uniqueKeysWithValues: board.boxes.enumerated().map { ($1.key, $0) })
        var edge = 0.0
        for field in fields() {
            let inside = Dictionary(uniqueKeysWithValues: field.enumerated().map { ($1, $0) })
            var arrows: [Int] = []
            var pairs: [(from: Int, to: Int)] = []
            for (at, arrow) in board.arrows.enumerated() {
                guard let from = places[arrow.from].flatMap({ inside[$0] }),
                    let to = places[arrow.to].flatMap({ inside[$0] })
                else { continue }
                arrows.append(at)
                // A note stands after the box it is about, whichever way its
                // arrow goes, so it moves no step from its row.
                let isNote = [from, to].map { boxes[field[$0]].box.shape == .note }
                pairs.append(isNote[0] && !isNote[1] ? (to, from) : (from, to))
            }
            let rows = BoardRows(
                sizes: field.map {
                    BoardSize(width: boxes[$0].rect.width, height: boxes[$0].rect.height)
                },
                arrows: pairs, way: arrangement.way, between: between(arrows) * room,
                beside: Self.gap * room)
            let rects = field.enumerated().map { at, box in
                BoardRect(
                    middle: rows.spots[at],
                    size: BoardSize(width: boxes[box].rect.width, height: boxes[box].rect.height))
            }
            guard let round = BoardRect.round(rects) else { continue }
            // Fields that lie below each other start at one line on the left.
            let isAlone = board.groups.isEmpty
            let shift =
                arrangement.sideBySide
                ? BoardPoint(x: edge - round.left, y: -round.top)
                : BoardPoint(x: isAlone ? 0 : -round.left, y: edge - round.top)
            for (at, box) in field.enumerated() {
                boxes[box].rect = BoardRect(
                    middle: rows.spots[at] + shift,
                    size: BoardSize(width: boxes[box].rect.width, height: boxes[box].rect.height))
            }
            for (at, arrow) in arrows.enumerated() {
                let chain = rows.chains[at].map { rows.spots[$0] + shift }
                let start = places[board.arrows[arrow].from].flatMap { inside[$0] }
                chains[arrow] = pairs[at].from == start ? chain : chain.reversed()
            }
            // Room for the two groups' own edges, a name, and arrows between.
            let apart = isAlone ? 56 : 110 * room
            edge += (arrangement.sideBySide ? round.width : round.height) + apart
        }
        return chains
    }

    /// The room between two rows: enough for the words of an arrow that runs
    /// along it, and for a second arrow that comes back.
    private func between(_ arrows: [Int]) -> Double {
        let words = arrows.map { small.room(for: lines(of: board.arrows[$0])).width }.max() ?? 0
        let ends = Set(arrows.map { [board.arrows[$0].from, board.arrows[$0].to] })
        let isBothWays = ends.contains { ends.contains($0.reversed()) }
        let room = arrangement.way == .right && words > 0 ? max(64, words + 48) : 66
        return isBothWays ? room * 1.4 : room
    }

    private func lines(of arrow: Board.Arrow) -> [String] {
        small.lines(arrow.text, most: small.size * 10)
    }

    /// Moves everything so that the first box stands at 0, 0, and draws the rest.
    private mutating func toFirstBox(_ chains: [Int: [BoardPoint]]) {
        let shift = (boxes.first?.rect.middle ?? BoardPoint(x: 0, y: 0)) * -1
        for at in boxes.indices { boxes[at].rect = boxes[at].rect.moved(by: shift) }
        finish(chains.mapValues { $0.map { $0 + shift } })
    }

    /// Puts each dragged box where you left it. One that stands by itself and
    /// is now under it goes aside.
    private mutating func moveToSpots() {
        for (at, box) in board.boxes.enumerated() {
            guard let spot = box.spot else { continue }
            let rect = boxes[at].rect
            boxes[at].rect = BoardRect(
                middle: BoardPoint(x: spot.x, y: spot.y),
                size: BoardSize(width: rect.width, height: rect.height))
        }
        for _ in 0..<200 {
            var isClear = true
            for at in boxes.indices {
                for other in boxes.indices where other < at {
                    let moving = boxes[at].box.spot == nil ? at : other
                    let staying = moving == at ? other : at
                    guard boxes[moving].box.spot == nil else { continue }
                    let room = boxes[staying].rect.grown(by: 16)
                    guard room.overlaps(boxes[moving].rect) else { continue }
                    boxes[moving].rect = boxes[moving].rect.moved(outOf: room)
                    isClear = false
                }
            }
            if isClear { break }
        }
        finish([:])
    }

    // The groups, the arrows and their words, once the boxes stand.

    private mutating func finish(_ chains: [Int: [BoardPoint]]) {
        groups = board.groups.compactMap { group in
            let own = boxes.filter { $0.box.group == group.part }.map(\.rect)
            guard let round = BoardRect.round(own)?.grown(by: Self.groupRoom) else { return nil }
            let size = small.room(for: [group.name])
            return PlacedGroup(
                group: group, rect: round,
                name: BoardRect(
                    left: round.left + 2, top: round.top - size.height - 6,
                    right: round.left + 2 + size.width, bottom: round.top - 6))
        }
        let rects = boxes.map(\.rect)
        faults = 0
        for (at, rect) in rects.enumerated() {
            faults += rects[(at + 1)...].filter(rect.overlaps).count
        }
        drawArrows(chains)
        let names = groups.flatMap { [$0.rect, $0.name] }
        let words = arrows.compactMap(\.words)
        let ends = arrows.flatMap(\.points).map {
            BoardRect(left: $0.x, top: $0.y, right: $0.x, bottom: $0.y)
        }
        frame = BoardRect.round(rects + names + words + ends)?.grown(by: 12) ?? frame
    }

    private mutating func drawArrows(_ chains: [Int: [BoardPoint]]) {
        let rects = boxes.map(\.rect)
        let names = groups.map(\.name)
        let places = Dictionary(uniqueKeysWithValues: board.boxes.enumerated().map { ($1.key, $0) })
        let pairs = Set(board.arrows.map { [$0.from, $0.to] })
        var walk: BoardWalk?
        var words: [BoardRect] = []
        arrows = []
        for (at, arrow) in board.arrows.enumerated() {
            guard let from = places[arrow.from], let to = places[arrow.to] else { continue }
            let others = rects.indices.filter { $0 != from && $0 != to }.map { rects[$0] }
            let isInOneGroup = boxes[from].box.group == boxes[to].box.group
            var middles =
                chains[at] ?? (isInOneGroup ? [rects[from].middle, rects[to].middle] : [])
            if pairs.contains([arrow.to, arrow.from]) { middles = Self.beside(middles) }
            var points = clipped(middles, from, to)
            if points.isEmpty || Self.isBlocked(points, by: others + names) {
                if walk == nil { walk = BoardWalk(boxes: rects, walls: names) }
                let way = walk?.way(from: rects[from], to: rects[to], past: others)
                if let way {
                    points = clipped(way, from, to)
                } else {
                    // Boxes you dragged can shut one in. The arrow is drawn
                    // all the same, since it says what leads to what.
                    if points.isEmpty {
                        points = clipped([rects[from].middle, rects[to].middle], from, to)
                    }
                    faults += 1
                }
            }
            let lines = lines(of: arrow)
            var place: BoardRect?
            if !lines.isEmpty {
                let (found, isFree) = self.place(
                    for: lines, along: points, past: rects + names + words)
                place = found
                words.append(found)
                if !isFree { faults += 1 }
            }
            arrows.append(PlacedArrow(arrow: arrow, points: points, lines: lines, words: place))
        }
    }

    /// The line moved a little to its own left, for one of two arrows
    /// between the same two boxes.
    private static func beside(_ points: [BoardPoint]) -> [BoardPoint] {
        guard let first = points.first, let last = points.last else { return [] }
        let step = last - first
        let aside = BoardPoint(x: step.y, y: -step.x) * (13 / max(step.length, 1))
        return points.map { $0 + aside }
    }

    private static func isBlocked(_ points: [BoardPoint], by rects: [BoardRect]) -> Bool {
        zip(points, points.dropFirst()).contains { one, other in
            rects.contains { $0.grown(by: 3).isCrossed(from: one, to: other) }
        }
    }

    /// The line from where it leaves the first box to where it meets the
    /// second. Empty when nothing of it is outside them.
    private func clipped(_ points: [BoardPoint], _ from: Int, _ to: Int) -> [BoardPoint] {
        let start = boxes[from]
        let end = boxes[to]
        guard let leaves = points.firstIndex(where: { !start.contains($0) }) ?? points.indices.last,
            let meets = points.lastIndex(where: { !end.contains($0) }) ?? points.indices.first,
            leaves > 0, meets < points.count - 1, leaves <= meets + 1
        else { return [] }
        let first = start.edge(from: points[leaves - 1], to: points[leaves])
        let last = end.edge(from: points[meets + 1], to: points[meets])
        return [first] + points[leaves..<max(leaves, meets + 1)] + [last]
    }

    /// The first place along the arrow where its words hide nothing.
    private func place(
        for lines: [String], along points: [BoardPoint], past others: [BoardRect]
    ) -> (BoardRect, isFree: Bool) {
        let room = small.room(for: lines)
        let size = BoardSize(width: room.width + 10, height: room.height + 4)
        // The longest piece has the most room, so it is looked at first.
        let pieces = zip(points, points.dropFirst()).enumerated().sorted {
            let one = ($0.element.1 - $0.element.0).length
            let other = ($1.element.1 - $1.element.0).length
            return (-one, $0.offset) < (-other, $1.offset)
        }
        var first: BoardRect?
        for (_, (start, end)) in pieces {
            for share in [0.5, 0.4, 0.6, 0.3, 0.7, 0.22, 0.78] {
                let place = BoardRect(middle: start + (end - start) * share, size: size)
                if !others.contains(where: place.overlaps) { return (place, true) }
                first = first ?? place
            }
        }
        let middle = points.first ?? BoardPoint(x: 0, y: 0)
        return (first ?? BoardRect(middle: middle, size: size), false)
    }
}

extension BoardLayout.PlacedBox {
    /// Whether the point is inside the box as it is drawn: the ends of a
    /// question are round.
    func contains(_ point: BoardPoint) -> Bool {
        guard rect.contains(point) else { return false }
        guard box.shape == .question else { return true }
        let radius = min(rect.width, rect.height) / 2
        let nearest = BoardPoint(
            x: min(max(point.x, rect.left + radius), rect.right - radius),
            y: min(max(point.y, rect.top + radius), rect.bottom - radius))
        return (point - nearest).length <= radius
    }

    /// Where the line from a point inside to one outside meets the edge.
    func edge(from inside: BoardPoint, to outside: BoardPoint) -> BoardPoint {
        var low = inside
        var high = outside
        for _ in 0..<24 {
            let middle = (low + high) * 0.5
            if contains(middle) { low = middle } else { high = middle }
        }
        return high
    }
}

extension BoardRect {
    func moved(by shift: BoardPoint) -> BoardRect {
        BoardRect(
            left: left + shift.x, top: top + shift.y, right: right + shift.x,
            bottom: bottom + shift.y)
    }

    /// The same rectangle moved the shortest way out of another.
    func moved(outOf other: BoardRect) -> BoardRect {
        let ways = [
            BoardPoint(x: other.left - right, y: 0), BoardPoint(x: other.right - left, y: 0),
            BoardPoint(x: 0, y: other.top - bottom), BoardPoint(x: 0, y: other.bottom - top),
        ]
        return moved(by: ways.min { $0.length < $1.length } ?? BoardPoint(x: 0, y: 0))
    }
}
