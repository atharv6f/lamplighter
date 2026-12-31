// Finds a way for an arrow round everything that stands between its boxes.

/// The lines an arrow may run on when it can't go straight: beside each box
/// and through its middle. An arrow turns only where two of them meet.
struct BoardWalk {
    private let columns: [Double]
    private let lines: [Double]
    /// Whether the piece of a line from one crossing to the next, to the
    /// right and down, is blocked.
    private var isBlockedRight: [Bool]
    private var isBlockedDown: [Bool]
    /// How often a piece is used already. Arrows on one line look like one
    /// arrow, so a used piece costs more.
    private var usedRight: [Double]
    private var usedDown: [Double]

    /// The room an arrow keeps from a box it passes.
    static let clearance = 12.0
    /// What a turn costs, as a length. Few turns read better than a short way.
    private static let turnCost = 60.0
    /// What each arrow already on a piece adds, as a length. The last piece
    /// before a box is short, and there two arrows are told apart least.
    private static let sharedCost = 300.0
    private static let full = 30

    /// `walls` are what no arrow may cross.
    init(boxes: [BoardRect], walls: [BoardRect]) {
        var columns: Set<Double> = []
        var lines: Set<Double> = []
        // A second line beside each box keeps arrows apart. On a full board
        // there are lines enough, and more would only take time.
        let ways =
            boxes.count > Self.full ? [Self.clearance] : [Self.clearance, Self.clearance * 2]
        for box in boxes {
            for away in ways {
                columns.formUnion([box.left - away, box.right + away])
                lines.formUnion([box.top - away, box.bottom + away])
            }
            columns.insert(box.middle.x)
            lines.insert(box.middle.y)
        }
        self.columns = columns.sorted()
        self.lines = lines.sorted()
        let count = columns.count * lines.count
        isBlockedRight = Array(repeating: false, count: count)
        isBlockedDown = isBlockedRight
        usedRight = Array(repeating: 0, count: count)
        usedDown = usedRight
        // A box's own arrows leave it through its middle, so that is where
        // it is open.
        for box in boxes { block(box.grown(by: Self.clearance - 1), except: box.middle) }
        for wall in walls { block(wall.grown(by: 2), except: nil) }
    }

    private func at(_ column: Int, _ line: Int) -> Int { line * columns.count + column }

    private mutating func block(_ rect: BoardRect, except middle: BoardPoint?) {
        let inX = columns.indices.filter { columns[$0] > rect.left && columns[$0] < rect.right }
        let inY = lines.indices.filter { lines[$0] > rect.top && lines[$0] < rect.bottom }
        // A piece is in the way when it touches the inside at all. So the
        // piece that leads up to the first line inside counts too.
        let betweenX = columns.indices.dropLast().filter {
            columns[$0] < rect.right && columns[$0 + 1] > rect.left
        }
        let betweenY = lines.indices.dropLast().filter {
            lines[$0] < rect.bottom && lines[$0 + 1] > rect.top
        }
        for line in inY where lines[line] != middle?.y {
            for column in betweenX { isBlockedRight[at(column, line)] = true }
        }
        for column in inX where columns[column] != middle?.x {
            for line in betweenY { isBlockedDown[at(column, line)] = true }
        }
    }

    /// The way from the middle of one box to the middle of another with the
    /// least length and the fewest turns, or nil when there is none. It
    /// passes through no other box.
    mutating func way(from start: BoardRect, to end: BoardRect, past others: [BoardRect])
        -> [BoardPoint]?
    {
        guard let from = crossing(start.middle), let to = crossing(end.middle) else { return nil }
        // The middle of another box is open for that box's own arrows only.
        let closed = others.compactMap { crossing($0.middle) }
        var search = BoardSearch(crossings: columns.count * lines.count, closed: closed)
        search.begin(at: from, left: left(from, end.middle))
        while let (state, sum) = search.next() {
            let crossing = state / 2
            if crossing == to { return walked(back: state, search.before) }
            for step in Step.allCases {
                guard let (next, length) = take(step, from: crossing) else { continue }
                let isSideways = step == .left || step == .right
                let turn = isSideways == (state % 2 == 1) ? 0 : Self.turnCost
                search.reach(
                    next * 2 + (isSideways ? 1 : 0), from: state, for: sum + length + turn,
                    left: left(next, end.middle))
            }
        }
        return nil
    }

    /// Counts the pieces that an arrow drawn without this walk lies on as used,
    /// so another one keeps off them where it can.
    mutating func use(_ points: [BoardPoint]) {
        for (one, other) in zip(points, points.dropFirst()) {
            let (left, right) = (min(one.x, other.x), max(one.x, other.x))
            let (top, bottom) = (min(one.y, other.y), max(one.y, other.y))
            if let line = lines.firstIndex(of: one.y), one.y == other.y {
                for column in columns.indices.dropLast()
                where columns[column] < right && columns[column + 1] > left {
                    usedRight[at(column, line)] += 1
                }
            } else if let column = columns.firstIndex(of: one.x), one.x == other.x {
                for line in lines.indices.dropLast()
                where lines[line] < bottom && lines[line + 1] > top {
                    usedDown[at(column, line)] += 1
                }
            }
        }
    }

    private enum Step: CaseIterable { case left, right, up, down }

    /// The shortest that is left from a crossing to a point.
    private func left(_ crossing: Int, _ goal: BoardPoint) -> Double {
        abs(columns[crossing % columns.count] - goal.x)
            + abs(lines[crossing / columns.count] - goal.y)
    }

    /// The next crossing one step on and what the step costs, or nil when
    /// it is blocked or there is none.
    private func take(_ step: Step, from crossing: Int) -> (to: Int, cost: Double)? {
        let column = crossing % columns.count
        let line = crossing / columns.count
        let wide = columns.count
        switch step {
        case .left: return column == 0 ? nil : across(crossing - 1).map { (crossing - 1, $0) }
        case .right: return column + 1 == wide ? nil : across(crossing).map { (crossing + 1, $0) }
        case .up: return line == 0 ? nil : down(crossing - wide).map { (crossing - wide, $0) }
        case .down:
            return line + 1 == lines.count ? nil : down(crossing).map { (crossing + wide, $0) }
        }
    }

    /// What the piece from a crossing to the one on its right costs.
    private func across(_ piece: Int) -> Double? {
        if isBlockedRight[piece] { return nil }
        let column = piece % columns.count
        return columns[column + 1] - columns[column] + usedRight[piece] * Self.sharedCost
    }

    /// What the piece from a crossing to the one below it costs.
    private func down(_ piece: Int) -> Double? {
        if isBlockedDown[piece] { return nil }
        let line = piece / columns.count
        return lines[line + 1] - lines[line] + usedDown[piece] * Self.sharedCost
    }

    private func crossing(_ point: BoardPoint) -> Int? {
        guard let column = columns.firstIndex(of: point.x), let line = lines.firstIndex(of: point.y)
        else { return nil }
        return at(column, line)
    }

    /// The points where the way turns, with both ends. It marks the pieces
    /// between them as used.
    private mutating func walked(back last: Int, _ before: [Int]) -> [BoardPoint] {
        var crossings: [Int] = []
        var state = last
        while state >= 0 {
            if crossings.last != state / 2 { crossings.append(state / 2) }
            state = before[state]
        }
        crossings.reverse()
        for (one, other) in zip(crossings, crossings.dropFirst()) {
            let piece = min(one, other)
            if abs(one - other) == 1 { usedRight[piece] += 1 } else { usedDown[piece] += 1 }
        }
        let points = crossings.map {
            BoardPoint(x: columns[$0 % columns.count], y: lines[$0 / columns.count])
        }
        return points.enumerated().filter { at, point in
            guard at > 0, at < points.count - 1 else { return true }
            let isLevel = points[at - 1].y == point.y && point.y == points[at + 1].y
            let isUpright = points[at - 1].x == point.x && point.x == points[at + 1].x
            return !isLevel && !isUpright
        }.map(\.element)
    }
}

/// How far the search for one way has come.
///
/// A state is a crossing and whether the arrow came to it sideways: twice
/// the crossing, and one more for sideways.
private struct BoardSearch {
    /// The state each one is best reached from, or -1.
    private(set) var before: [Int]
    private var cost: [Double]
    private var isDone: [Bool]
    private var open = BoardQueue()

    /// `closed` are the crossings no way may pass.
    init(crossings: Int, closed: [Int]) {
        before = Array(repeating: -1, count: crossings * 2)
        cost = Array(repeating: .infinity, count: crossings * 2)
        isDone = Array(repeating: false, count: crossings * 2)
        // Nothing is cheaper than this, so they are never reached.
        for state in closed.flatMap({ [$0 * 2, $0 * 2 + 1] }) { cost[state] = -1 }
    }

    mutating func begin(at crossing: Int, left: Double) {
        for state in [crossing * 2, crossing * 2 + 1] {
            cost[state] = 0
            open.add(state, left)
        }
    }

    /// Keeps this way to a state when it is the cheapest so far. `left` is
    /// the least it still costs from there to the end.
    mutating func reach(_ state: Int, from last: Int, for sum: Double, left: Double) {
        guard sum < cost[state] else { return }
        cost[state] = sum
        before[state] = last
        open.add(state, sum + left)
    }

    /// The most promising state and what it costs to come there.
    mutating func next() -> (state: Int, cost: Double)? {
        while let state = open.next()?.0 {
            // One found again on a cheaper way is in the queue twice.
            guard !isDone[state] else { continue }
            isDone[state] = true
            return (state, cost[state])
        }
        return nil
    }
}

/// What is still to be looked at, the cheapest first.
struct BoardQueue {
    private var heap: [(state: Int, cost: Double)] = []

    mutating func add(_ state: Int, _ cost: Double) {
        heap.append((state, cost))
        var at = heap.count - 1
        while at > 0, heap[at].cost < heap[(at - 1) / 2].cost {
            heap.swapAt(at, (at - 1) / 2)
            at = (at - 1) / 2
        }
    }

    mutating func next() -> (Int, Double)? {
        guard let first = heap.first else { return nil }
        let last = heap.removeLast()
        guard !heap.isEmpty else { return (first.state, first.cost) }
        heap[0] = last
        var at = 0
        while true {
            var least = at
            for child in (2 * at + 1)...(2 * at + 2)
            where child < heap.count && heap[child].cost < heap[least].cost {
                least = child
            }
            if least == at { return (first.state, first.cost) }
            heap.swapAt(at, least)
            at = least
        }
    }
}
