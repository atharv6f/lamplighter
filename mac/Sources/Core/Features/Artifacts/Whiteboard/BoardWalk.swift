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
    /// arrow, so a used piece counts as longer.
    private var usedRight: [Double]
    private var usedDown: [Double]

    /// The room an arrow keeps from a box it passes.
    static let clearance = 12.0
    /// What a turn costs, as a length. Few turns read better than a short way.
    private static let turnCost = 60.0
    private static let sharedCost = 3.0

    /// `walls` are what no arrow may cross.
    init(boxes: [BoardRect], walls: [BoardRect]) {
        var columns: Set<Double> = []
        var lines: Set<Double> = []
        for box in boxes {
            for away in [Self.clearance, Self.clearance * 2] {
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
        let goal = end.middle
        // The middle of another box is open for that box's own arrows only.
        let closed = Set(others.compactMap { crossing($0.middle) }.map { at($0.column, $0.line) })
        // A state is a crossing and whether the arrow came to it sideways.
        let count = columns.count * lines.count
        var cost = Array(repeating: Double.infinity, count: count * 2)
        var before = Array(repeating: -1, count: count * 2)
        var open = BoardQueue()
        func left(_ crossing: Int) -> Double {
            abs(columns[crossing % columns.count] - goal.x)
                + abs(lines[crossing / columns.count] - goal.y)
        }
        let first = at(from.column, from.line)
        for state in [first * 2, first * 2 + 1] {
            cost[state] = 0
            open.add(state, left(first))
        }
        let last = at(to.column, to.line)
        while let (state, reached) = open.next() {
            let crossing = state / 2
            if crossing == last { return walked(back: state, before) }
            if reached > cost[state] + left(crossing) + 1e-6 { continue }
            for step in steps(from: crossing) where !closed.contains(step.to) {
                let turn = step.isSideways == (state % 2 == 1) ? 0 : Self.turnCost
                let next = step.to * 2 + (step.isSideways ? 1 : 0)
                let sum = cost[state] + step.length + turn
                if sum < cost[next] {
                    cost[next] = sum
                    before[next] = state
                    open.add(next, sum + left(step.to))
                }
            }
        }
        return nil
    }

    private func crossing(_ point: BoardPoint) -> (column: Int, line: Int)? {
        guard let column = columns.firstIndex(of: point.x), let line = lines.firstIndex(of: point.y)
        else { return nil }
        return (column, line)
    }

    private func steps(from crossing: Int) -> [(to: Int, length: Double, isSideways: Bool)] {
        let column = crossing % columns.count
        let line = crossing / columns.count
        var steps: [(to: Int, length: Double, isSideways: Bool)] = []
        for piece in [column - 1, column] where piece >= 0 && piece + 1 < columns.count {
            let place = at(piece, line)
            guard !isBlockedRight[place] else { continue }
            let length = columns[piece + 1] - columns[piece]
            let to = piece == column ? crossing + 1 : crossing - 1
            steps.append((to, length * (1 + usedRight[place] * Self.sharedCost), true))
        }
        for piece in [line - 1, line] where piece >= 0 && piece + 1 < lines.count {
            let place = at(column, piece)
            guard !isBlockedDown[place] else { continue }
            let length = lines[piece + 1] - lines[piece]
            let to = piece == line ? crossing + columns.count : crossing - columns.count
            steps.append((to, length * (1 + usedDown[place] * Self.sharedCost), false))
        }
        return steps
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
            for child in [2 * at + 1, 2 * at + 2]
            where child < heap.count && heap[child].cost < heap[least].cost {
                least = child
            }
            if least == at { return (first.state, first.cost) }
            heap.swapAt(at, least)
            at = least
        }
    }
}
