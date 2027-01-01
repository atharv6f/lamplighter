// Where everything on a whiteboard stands. Code places it all, so no box
// lies on another and no arrow runs through one.

/// A whiteboard with a place for each of its pieces.
struct BoardLayout: Sendable {
    struct PlacedBox: Sendable {
        let box: Board.Box
        let lines: [String]
        let text: BoardText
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
        fileprivate(set) var words: BoardRect?
    }

    /// One way to lay a board out: where its arrows go, and whether its
    /// groups stand side by side or below each other.
    struct Arrangement: Equatable, Sendable {
        let way: Board.Way
        let sideBySide: Bool
    }

    let board: Board
    let arrangement: Arrangement
    private(set) var boxes: [PlacedBox]
    private(set) var groups: [PlacedGroup] = []
    private(set) var arrows: [PlacedArrow] = []
    /// The lines drawn by hand, each moved to where it is shown.
    private(set) var drawings: [Board.Drawing] = []
    /// The boxes without a place of their own that have been given one.
    private var placed: Set<String> = []
    /// How many times one thing lies on another.
    private(set) var faults = 0
    /// The rectangle round it all.
    private(set) var frame: BoardRect

    let text: BoardText
    let small: BoardText

    static let gap = 34.0
    static let groupRoom = 20.0
    /// The room round it all.
    private static let frameRoom = 12.0
    /// The room between what you placed and what code puts beside it.
    private static let aside = 24.0

    /// Lays the board out for a place this wide. `textSize` is the size of
    /// the words in the boxes.
    ///
    /// The way the board itself names comes first. When it doesn't fit, the
    /// others are tried, and the first that fits is taken, or else the
    /// narrowest. On a board changed by hand every box stands where you put it.
    init(_ board: Board, width: Double, textSize: Double = 14) {
        self =
            board.isByHand
            ? BoardLayout(byHand: board, width, textSize)
            : BoardLayout(byCode: board, width, textSize)
        placeDrawings()
    }

    private init(byCode board: Board, _ width: Double, _ textSize: Double) {
        // The arrows take nearly all the time, and only add to the width. So
        // the boxes alone say which arrangements can't fit.
        let all = Self.arrangements(of: board).map { arrangement in
            (arrangement, width: BoardLayout(boxesOf: board, arrangement, textSize).boxesWidth)
        }
        let least = all.map(\.width).min() ?? 0
        var best: BoardLayout?
        for (arrangement, boxesWidth) in all where boxesWidth <= max(width * 1.1, least) {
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
            ?? BoardLayout(board, Arrangement(way: board.way, sideBySide: false), textSize)
    }

    private static func arrangements(of board: Board) -> [Arrangement] {
        // Groups whose steps go right read best below each other, and those
        // whose steps go down side by side.
        [board.way, board.way.other].flatMap { way in
            board.groups.isEmpty
                ? [Arrangement(way: way, sideBySide: false)]
                : [way == .down, way == .right].map {
                    Arrangement(way: way, sideBySide: $0)
                }
        }
    }

    /// Lays the board out in one arrangement, with the least room between the
    /// boxes in which nothing lies on anything else.
    private init(_ board: Board, _ arrangement: Arrangement, _ textSize: Double) {
        var best: BoardLayout?
        for room in [1, 1.3, 1.7, 2.2, 3] {
            let layout = BoardLayout(board, arrangement, textSize, room: room)
            if best.map({ layout.faults < $0.faults }) ?? true { best = layout }
            if layout.faults == 0 { break }
        }
        self = best ?? BoardLayout(board, arrangement, textSize, room: 1)
    }

    private init(
        _ board: Board, _ arrangement: Arrangement, _ textSize: Double, room: Double
    ) {
        self.init(boxesOf: board, arrangement, textSize)
        let chains = placeBoxes(room: room)
        finish(chains)
    }

    /// The boxes in their sizes, all in one place still.
    private init(boxesOf board: Board, _ arrangement: Arrangement, _ textSize: Double) {
        self.board = board
        self.arrangement = arrangement
        text = BoardText(size: textSize)
        small = BoardText(size: Self.smallSize(textSize))
        frame = BoardRect(left: 0, top: 0, right: 0, bottom: 0)
        boxes = board.boxes.map { box in
            let form = BoardForm(box.shape)
            let text = BoardText(size: form.textSize(textSize))
            let place = box.place
            let lines = text.lines(
                box.text, most: place.map { form.wordsWidth(in: $0.width) } ?? text.size * 12)
            let inner = text.room(for: lines)
            // A box grows for its words, and never hides one.
            let size = BoardSize(
                width: place?.width ?? form.width(for: inner).rounded(),
                height: max(place?.height ?? 0, form.height(for: inner)))
            let rect = place.map {
                BoardRect(
                    left: $0.left, top: $0.top, right: $0.right, bottom: $0.top + size.height)
            }
            return PlacedBox(
                box: box, lines: lines, text: text,
                rect: rect ?? BoardRect(middle: BoardPoint(x: 0, y: 0), size: size))
        }
    }

    /// The size of a group's name and of an arrow's words.
    static func smallSize(_ textSize: Double) -> Double { (textSize * 0.86).rounded() }

    /// How wide the boxes stand with the least room between them.
    private var boxesWidth: Double {
        var placed = self
        _ = placed.placeBoxes(room: 1)
        return BoardRect.round(placed.boxes.map(\.rect))?.width ?? 0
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
        // The notes come last.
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
            let name = board.groups.first { $0.part == boxes[field[0]].box.group }?.name ?? ""
            let width = max(round.width, small.width(name))
            edge += (arrangement.sideBySide ? width : round.height) + apart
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

    // A board changed by hand.

    /// Lays out what is new on a board where the rest has its place: what the
    /// chat added goes near what it belongs to, and moves nothing.
    private init(byHand board: Board, _ width: Double, _ textSize: Double) {
        self.init(
            boxesOf: board, Arrangement(way: board.way, sideBySide: false), textSize)
        for piece in loosePieces() { place(piece, width, textSize) }
        finish([:])
    }

    /// The boxes without a place, those joined by an arrow or a group together.
    private func loosePieces() -> [Set<String>] {
        var pieces = board.boxes.filter { $0.place == nil }.map { Set([$0.key]) }
        let groups = board.groups.map { group in
            Set(board.boxes.filter { $0.group == group.part }.map(\.key))
        }
        for joined in board.arrows.map({ [$0.from, $0.to] }) + groups.map(Array.init) {
            let held = pieces.filter { !$0.isDisjoint(with: joined) }
            guard held.count > 1 else { continue }
            let first = pieces.firstIndex { !$0.isDisjoint(with: joined) } ?? 0
            pieces.removeAll { !$0.isDisjoint(with: joined) }
            pieces.insert(held.reduce(into: []) { $0.formUnion($1) }, at: first)
        }
        return pieces
    }

    /// Lays one piece out by itself, and puts it as a whole where it is free.
    private mutating func place(_ piece: Set<String>, _ width: Double, _ textSize: Double) {
        let layout = BoardLayout(
            byCode: Board(
                title: "", way: board.way, boxes: board.boxes.filter { piece.contains($0.key) },
                groups: board.groups, arrows: board.arrows), width, textSize)
        // The frame has room for the names of its groups, and a little more.
        let at = layout.frame.moved(by: start(of: piece) - layout.frame.corner)
        let own = Set(board.boxes.filter { piece.contains($0.key) }.compactMap(\.group))
        let standing = boxes.filter { !isWaiting($0.box) || placed.contains($0.box.key) }
        let grounds = board.groups.filter { !own.contains($0.part) }.compactMap { group in
            BoardRect.round(standing.filter { $0.box.group == group.part }.map(\.rect))?
                .grown(by: Self.groupRoom)
        }
        let taken = (standing.map(\.rect) + grounds + board.drawings.compactMap(\.rect)).map {
            $0.grown(by: Self.aside - Self.frameRoom)
        }
        let step = at.nearestFree(of: taken).corner - layout.frame.corner
        for one in layout.boxes {
            guard let index = boxes.firstIndex(where: { $0.box.key == one.box.key }) else {
                continue
            }
            boxes[index].rect = one.rect.moved(by: step)
            placed.insert(one.box.key)
        }
    }

    private func isWaiting(_ box: Board.Box) -> Bool { box.place == nil }

    /// Where a piece would best start: after the box it is joined to, below
    /// the others of its group, or else below everything.
    private func start(of piece: Set<String>) -> BoardPoint {
        let standing = boxes.filter { !isWaiting($0.box) || placed.contains($0.box.key) }
        let joined = board.arrows.compactMap { arrow in
            piece.contains(arrow.from) == piece.contains(arrow.to)
                ? nil : piece.contains(arrow.from) ? arrow.to : arrow.from
        }
        let groups = Set(board.boxes.filter { piece.contains($0.key) }.compactMap(\.group))
        let group = standing.filter { $0.box.group.map(groups.contains) ?? false }.map(\.rect)
        if let round = BoardRect.round(group) {
            return BoardPoint(x: round.left, y: round.bottom + Self.gap)
        }
        if let near = standing.first(where: { joined.contains($0.box.key) })?.rect {
            return board.way == .down
                ? BoardPoint(x: near.left, y: near.bottom + Self.gap)
                : BoardPoint(x: near.right + Self.gap, y: near.top)
        }
        let all = BoardRect.round(standing.map(\.rect) + board.drawings.compactMap(\.rect))
        return BoardPoint(x: all?.left ?? 0, y: (all?.bottom ?? 0) + Self.gap)
    }

    /// The lines you drew stay where they are while the boxes do. Once code
    /// lays the boxes out anew they go below them, or they would lie across.
    private mutating func placeDrawings() {
        drawings = board.drawings
        guard let round = BoardRect.round(drawings.compactMap(\.rect)) else { return }
        if !board.isByHand, !boxes.isEmpty {
            let step = BoardPoint(
                x: frame.left - round.left, y: frame.bottom + Self.gap - round.top)
            for at in drawings.indices { drawings[at].shift = drawings[at].shift + step.saved }
        }
        let shown = BoardRect.round(drawings.compactMap(\.rect))?.grown(by: Self.frameRoom)
        frame = boxes.isEmpty ? shown ?? frame : shown.map(frame.joined) ?? frame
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
        placeWords()
        let names = groups.flatMap { [$0.rect, $0.name] }
        let words = arrows.compactMap(\.words)
        let ends = arrows.flatMap(\.points).map {
            BoardRect(left: $0.x, top: $0.y, right: $0.x, bottom: $0.y)
        }
        frame = BoardRect.round(rects + names + words + ends)?.grown(by: Self.frameRoom) ?? frame
    }

    /// Draws every arrow that can go straight first, so that those that go
    /// round something keep off their lines too.
    private mutating func drawArrows(_ chains: [Int: [BoardPoint]]) {
        let rects = boxes.map(\.rect)
        let names = groups.map(\.name)
        let places = Dictionary(uniqueKeysWithValues: board.boxes.enumerated().map { ($1.key, $0) })
        let ends = board.arrows.map { arrow in
            places[arrow.from].flatMap { from in places[arrow.to].map { (from: from, to: $0) } }
        }
        let others = ends.map { ends in
            rects.indices.filter { $0 != ends?.from && $0 != ends?.to }.map { rects[$0] }
        }
        let pairs = Set(board.arrows.map { [$0.from, $0.to] })
        var drawn: [Int: [BoardPoint]] = [:]
        for (at, ends) in ends.enumerated() {
            guard let (from, to) = ends else { continue }
            let isInOneGroup = boxes[from].box.group == boxes[to].box.group
            var middles =
                chains[at] ?? (isInOneGroup ? [rects[from].middle, rects[to].middle] : [])
            let arrow = board.arrows[at]
            if pairs.contains([arrow.to, arrow.from]) { middles = Self.beside(middles) }
            let points = clipped(middles, from, to)
            if !points.isEmpty, !Self.isBlocked(points, by: others[at] + names) {
                drawn[at] = points
            }
        }
        if drawn.count < ends.count { goRound(ends, others, names, &drawn) }
        arrows = board.arrows.indices.compactMap { at in
            drawn[at].map {
                PlacedArrow(
                    arrow: board.arrows[at], points: $0, lines: lines(of: board.arrows[at]),
                    words: nil)
            }
        }
    }

    /// Finds a way for each arrow that isn't drawn yet.
    private mutating func goRound(
        _ ends: [(from: Int, to: Int)?], _ others: [[BoardRect]], _ names: [BoardRect],
        _ drawn: inout [Int: [BoardPoint]]
    ) {
        let rects = boxes.map(\.rect)
        var walk = BoardWalk(boxes: rects, walls: names)
        for points in drawn.values { walk.use(points) }
        for (at, ends) in ends.enumerated() where drawn[at] == nil {
            guard let (from, to) = ends else { continue }
            if let way = walk.way(from: rects[from], to: rects[to], past: others[at]) {
                drawn[at] = clipped(way, from, to)
            } else {
                // Boxes you placed can shut one in. The arrow is drawn all
                // the same, since it says what leads to what.
                drawn[at] = clipped([rects[from].middle, rects[to].middle], from, to)
                faults += 1
            }
        }
    }

    /// Puts each arrow's words where they hide nothing. All the lines are
    /// drawn by now, so words keep clear of the arrows after theirs too.
    private mutating func placeWords() {
        var taken = boxes.map(\.rect) + groups.map(\.name)
        for at in arrows.indices where !arrows[at].lines.isEmpty {
            // Between two boxes in one place there is no line to stand on.
            let points = arrows[at].points
            guard zip(points, points.dropFirst()).contains(where: { ($0 - $1).length > 1 }) else {
                continue
            }
            let others = arrows.indices.filter { $0 != at }.map { arrows[$0].points }
            let (place, isFree) = place(
                for: arrows[at].lines, along: points, past: taken, others)
            arrows[at].words = place
            taken.append(place)
            if !isFree { faults += 1 }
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

    /// The first place along the arrow where its words hide nothing, or else
    /// the first beside it.
    private func place(
        for lines: [String], along points: [BoardPoint], past rects: [BoardRect],
        _ others: [[BoardPoint]]
    ) -> (BoardRect, isFree: Bool) {
        let room = small.room(for: lines)
        let size = BoardSize(width: room.width + 10, height: room.height + 4)
        // The longest piece has the most room, so it is looked at first.
        let pieces = zip(points, points.dropFirst()).enumerated().sorted {
            let one = ($0.element.1 - $0.element.0).length
            let other = ($1.element.1 - $1.element.0).length
            return (-one, $0.offset) < (-other, $1.offset)
        }.map(\.element)
        let shares = [0.5, 0.4, 0.6, 0.3, 0.7, 0.22, 0.78]
        let along = pieces.flatMap { start, end in
            shares.map { BoardRect(middle: start + (end - start) * $0, size: size) }
        }
        func isClear(_ place: BoardRect, of lines: [[BoardPoint]]) -> Bool {
            !rects.contains(where: place.overlaps)
                && !lines.contains { Self.isBlocked($0, by: [place]) }
        }
        if let place = along.first(where: { isClear($0, of: others) }) { return (place, true) }
        let beside = pieces.flatMap { start, end in
            shares.flatMap { share in
                [1.0, -1.0].map { side in
                    BoardRect.beside(start + (end - start) * share, end - start, side, size: size)
                }
            }
        }
        if let place = beside.first(where: { isClear($0, of: others + [points]) }) {
            return (place, true)
        }
        // Words over another arrow can still be read.
        let place = along.first { isClear($0, of: []) }
        return (place ?? along[0], false)
    }
}

extension BoardLayout {
    /// The boxes an arrow leaves and meets.
    func ends(of placed: PlacedArrow) -> [PlacedBox?] {
        [placed.arrow.from, placed.arrow.to].map { key in boxes.first { $0.box.key == key } }
    }

    /// Whether an arrow only says which box a note is about. It leads nowhere.
    func isAbout(_ placed: PlacedArrow) -> Bool {
        ends(of: placed).contains { $0?.box.shape == .note }
    }

    /// Whether an arrow's words stand on the ground of a group.
    func hasWordsInGroup(_ placed: PlacedArrow) -> Bool {
        guard let middle = placed.words?.middle else { return false }
        return groups.contains { $0.rect.contains(middle) }
    }
}

extension BoardLayout.PlacedBox {
    /// Whether the point is inside the box as it is drawn.
    func contains(_ point: BoardPoint) -> Bool {
        rect.contains(point) && BoardForm(box.shape).contains(point, in: rect)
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

    /// A rectangle just beside a line that runs through a point this way.
    static func beside(_ point: BoardPoint, _ way: BoardPoint, _ side: Double, size: BoardSize)
        -> BoardRect
    {
        let aside = BoardPoint(x: way.y, y: -way.x) * (side / max(way.length, 1))
        // How far the rectangle reaches towards the line, and a little room.
        let reach = abs(aside.x) * size.width / 2 + abs(aside.y) * size.height / 2 + 5
        return BoardRect(middle: point + aside * reach, size: size)
    }

    var corner: BoardPoint { BoardPoint(x: left, y: top) }

    /// The same rectangle where it lies on none of the others, moved as
    /// little as can be. There is always such a place, past the last of them.
    func nearestFree(of others: [BoardRect]) -> BoardRect {
        // The nearest one touches others, or stands level with where it was.
        let across = [0.0] + others.flatMap { other in [other.left - right, other.right - left] }
        let down = [0.0] + others.flatMap { other in [other.top - bottom, other.bottom - top] }
        let shifts = across.flatMap { x in down.map { BoardPoint(x: x, y: $0) } }
            .map { (shift: $0, length: $0.length) }.sorted { $0.length < $1.length }
        for (shift, _) in shifts {
            let place = moved(by: shift)
            if !others.contains(where: place.overlaps) { return place }
        }
        return self
    }
}
