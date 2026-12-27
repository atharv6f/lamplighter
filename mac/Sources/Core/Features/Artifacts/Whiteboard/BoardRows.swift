// Where the boxes of one group stand: in rows by how far they are from the
// start, each row in the order that crosses the fewest arrows.

/// The boxes of one group, or of a board with none, in their rows.
///
/// An arrow that passes rows gets a stand-in on each of them, which keeps a
/// lane free for it. A stand-in is a node like a box, after all the boxes.
struct BoardRows {
    /// The middle of each box, and then of each stand-in.
    private(set) var spots: [BoardPoint]
    /// The nodes each arrow passes, from its start to its end.
    let chains: [[Int]]

    /// `arrows` are pairs of places in `sizes`. `between` is the room from
    /// row to row, and `beside` the room in one row.
    init(
        sizes boxes: [BoardSize], arrows: [(from: Int, to: Int)], way: Board.Way, between: Double,
        beside: Double
    ) {
        let forward = Self.withoutCircles(boxes.count, arrows)
        var row = Self.rows(boxes.count, forward)
        var sizes = boxes
        var chains: [[Int]] = []
        for (from, to) in forward {
            var chain = [from]
            for passed in stride(from: row[from] + 1, to: row[to], by: 1) {
                chain.append(sizes.count)
                sizes.append(BoardSize(width: 14, height: 14))
                row.append(passed)
            }
            chains.append(chain + [to])
        }
        var links: [(Int, Int)] = []
        var known: Set<[Int]> = []
        for chain in chains {
            for link in zip(chain, chain.dropFirst()) where known.insert([link.0, link.1]).inserted
            {
                links.append(link)
            }
        }
        var rows = Array(repeating: [Int](), count: (row.max() ?? -1) + 1)
        for node in sizes.indices { rows[row[node]].append(node) }
        rows = Self.leastCrossed(rows, row: row, links: links)
        // Across a row and along the arrows, which `way` turns into x and y.
        let wide = sizes.map { way == .right ? $0.height : $0.width }
        let deep = sizes.map { way == .right ? $0.width : $0.height }
        let across = Self.across(rows, links: links, wide: wide, gap: beside)
        var spots = Array(repeating: BoardPoint(x: 0, y: 0), count: sizes.count)
        var along = 0.0
        for each in rows {
            let depth = each.map { deep[$0] }.max() ?? 0
            for node in each {
                let middle = along + depth / 2
                spots[node] =
                    way == .right
                    ? BoardPoint(x: middle, y: across[node])
                    : BoardPoint(x: across[node], y: middle)
            }
            along += depth + between
        }
        self.spots = spots
        // An arrow that was turned round for the rows runs its own way again.
        self.chains = zip(chains, arrows).map { chain, arrow in
            chain.first == arrow.from ? chain : chain.reversed()
        }
    }

    /// The arrows, with each one turned round that closes a circle.
    private static func withoutCircles(_ count: Int, _ arrows: [(from: Int, to: Int)]) -> [(
        Int, Int
    )] {
        var after = Array(repeating: [Int](), count: count)
        var isReached = Array(repeating: false, count: count)
        for (from, to) in arrows {
            after[from].append(to)
            isReached[to] = true
        }
        var isSeen = Array(repeating: false, count: count)
        var isOpen = isSeen
        var back: Set<[Int]> = []
        func walk(_ node: Int) {
            isSeen[node] = true
            isOpen[node] = true
            for next in after[node] {
                if isOpen[next] {
                    back.insert([node, next])
                } else if !isSeen[next] {
                    walk(next)
                }
            }
            isOpen[node] = false
        }
        let starts = (0..<count).filter { !isReached[$0] }
        for node in starts + Array(0..<count) where !isSeen[node] { walk(node) }
        return arrows.map { back.contains([$0.from, $0.to]) ? ($0.to, $0.from) : ($0.from, $0.to) }
    }

    /// The row of each box: one further than the furthest box before it.
    private static func rows(_ count: Int, _ arrows: [(Int, Int)]) -> [Int] {
        var row = Array(repeating: 0, count: count)
        for _ in 0..<count {
            for (from, to) in arrows { row[to] = max(row[to], row[from] + 1) }
        }
        return row
    }

    /// The rows in the order found with the fewest crossings. Each node goes
    /// to the middle of those it is joined to, row by row, down and up again.
    private static func leastCrossed(
        _ start: [[Int]], row: [Int], links: [(Int, Int)]
    ) -> [[Int]] {
        var before = Array(repeating: [Int](), count: row.count)
        var after = before
        for (from, to) in links {
            before[to].append(from)
            after[from].append(to)
        }
        // Only arrows between the same two rows can cross.
        var leaving = Array(repeating: [(Int, Int)](), count: start.count)
        for link in links { leaving[row[link.0]].append(link) }
        var rows = start
        var place = Array(repeating: 0, count: row.count)
        func number(_ each: [Int]) {
            for (at, node) in each.enumerated() { place[node] = at }
        }
        func crossings() -> Int {
            var count = 0
            for each in leaving {
                for (at, one) in each.enumerated() {
                    for other in each[(at + 1)...] {
                        let first = place[one.0] - place[other.0]
                        let second = place[one.1] - place[other.1]
                        if first * second < 0 { count += 1 }
                    }
                }
            }
            return count
        }
        rows.forEach(number)
        var best = (crossings(), rows)
        for turn in 0..<24 where best.0 > 0 {
            let isDown = turn.isMultiple(of: 2)
            for at in isDown ? Array(rows.indices) : rows.indices.reversed() {
                let pull = rows[at].map { node -> Double in
                    let near = isDown ? before[node] : after[node]
                    guard !near.isEmpty else { return Double(place[node]) }
                    return Double(near.reduce(0) { $0 + place[$1] }) / Double(near.count)
                }
                // The place it had decides between equals, so the order is
                // the same on every run.
                rows[at] = zip(pull, rows[at]).enumerated()
                    .sorted { ($0.element.0, $0.offset) < ($1.element.0, $1.offset) }
                    .map(\.element.1)
                number(rows[at])
            }
            let now = crossings()
            if now < best.0 { best = (now, rows) }
        }
        return best.1
    }

    /// Where each node stands across its row: as near as the room allows to
    /// the middle of those it is joined to.
    private static func across(
        _ rows: [[Int]], links: [(Int, Int)], wide: [Double], gap: Double
    ) -> [Double] {
        var near = Array(repeating: [Int](), count: wide.count)
        for (from, to) in links {
            near[to].append(from)
            near[from].append(to)
        }
        var across = Array(repeating: 0.0, count: wide.count)
        for each in rows {
            let whole = each.reduce(0) { $0 + wide[$1] + gap }
            var edge = -whole / 2
            for node in each {
                across[node] = edge + wide[node] / 2
                edge += wide[node] + gap
            }
        }
        // A long chain of boxes needs many rounds to come to stand straight.
        for _ in 0..<400 {
            var moved = 0.0
            for each in rows where !each.isEmpty {
                let aim = each.map { node in
                    near[node].isEmpty
                        ? across[node]
                        : near[node].reduce(0) { $0 + across[$1] } / Double(near[node].count)
                }
                let new = settled(
                    aim, weights: each.map { Double(near[$0].count) }, wide: each.map { wide[$0] },
                    gap: gap)
                for (at, node) in each.enumerated() {
                    moved = max(moved, abs(new[at] - across[node]))
                    across[node] = new[at]
                }
            }
            if moved < 0.05 { break }
        }
        return across
    }

    /// The places nearest to where each node of a row aims, with every gap
    /// kept. A node joined to more others counts for more, or else a branch
    /// would pull the rows above it aside without end.
    private static func settled(
        _ aim: [Double], weights: [Double], wide: [Double], gap: Double
    ) -> [Double] {
        // Nodes that would lie on each other stand side by side as one block,
        // whose place is the weighted middle of what they aim at.
        var blocks: [(place: Double, weight: Double, count: Int)] = []
        var offsets: [Double] = []
        for at in aim.indices {
            offsets.append(
                at == 0 ? 0 : offsets[at - 1] + (wide[at - 1] + wide[at]) / 2 + gap)
            var block = (place: aim[at] - offsets[at], weight: max(weights[at], 0.1), count: 1)
            while let last = blocks.last, last.place > block.place {
                blocks.removeLast()
                let weight = last.weight + block.weight
                block.place = (last.place * last.weight + block.place * block.weight) / weight
                block.weight = weight
                block.count += last.count
            }
            blocks.append(block)
        }
        let places = blocks.flatMap { Array(repeating: $0.place, count: $0.count) }
        return zip(places, offsets).map { $0 + $1 }
    }
}
