// The points, sizes and rectangles a whiteboard is laid out with.

struct BoardPoint: Equatable, Sendable {
    var x: Double
    var y: Double

    static func + (one: BoardPoint, other: BoardPoint) -> BoardPoint {
        BoardPoint(x: one.x + other.x, y: one.y + other.y)
    }

    static func - (one: BoardPoint, other: BoardPoint) -> BoardPoint {
        BoardPoint(x: one.x - other.x, y: one.y - other.y)
    }

    static func * (one: BoardPoint, times: Double) -> BoardPoint {
        BoardPoint(x: one.x * times, y: one.y * times)
    }

    var length: Double { (x * x + y * y).squareRoot() }

    /// The point as it is saved: less than a tenth can't be seen.
    var saved: BoardPoint {
        BoardPoint(x: (x * 10).rounded() / 10, y: (y * 10).rounded() / 10)
    }
}

struct BoardSize: Equatable, Sendable {
    var width: Double
    var height: Double
}

struct BoardRect: Equatable, Sendable {
    var left: Double
    var top: Double
    var right: Double
    var bottom: Double

    init(left: Double, top: Double, right: Double, bottom: Double) {
        self.left = left
        self.top = top
        self.right = right
        self.bottom = bottom
    }

    init(middle: BoardPoint, size: BoardSize) {
        left = middle.x - size.width / 2
        right = middle.x + size.width / 2
        top = middle.y - size.height / 2
        bottom = middle.y + size.height / 2
    }

    var width: Double { right - left }
    var height: Double { bottom - top }
    var middle: BoardPoint { BoardPoint(x: (left + right) / 2, y: (top + bottom) / 2) }

    func grown(by room: Double) -> BoardRect {
        BoardRect(left: left - room, top: top - room, right: right + room, bottom: bottom + room)
    }

    func joined(with other: BoardRect) -> BoardRect {
        BoardRect(
            left: min(left, other.left), top: min(top, other.top), right: max(right, other.right),
            bottom: max(bottom, other.bottom))
    }

    func overlaps(_ other: BoardRect) -> Bool {
        left < other.right && other.left < right && top < other.bottom && other.top < bottom
    }

    func contains(_ point: BoardPoint) -> Bool {
        left <= point.x && point.x <= right && top <= point.y && point.y <= bottom
    }

    /// Whether the straight line between two points goes through it. Each
    /// side cuts off the piece of the line that lies outside it.
    func isCrossed(from start: BoardPoint, to end: BoardPoint) -> Bool {
        var entry = 0.0
        var exit = 1.0
        let step = end - start
        for (from, along, low, high) in [
            (start.x, step.x, left, right), (start.y, step.y, top, bottom),
        ] {
            if along == 0 {
                if from <= low || from >= high { return false }
            } else {
                let one = (low - from) / along
                let other = (high - from) / along
                entry = max(entry, min(one, other))
                exit = min(exit, max(one, other))
            }
        }
        return entry < exit
    }

    /// The rectangle round all of them, or nil when there are none.
    static func round(_ rects: some Sequence<BoardRect>) -> BoardRect? {
        rects.reduce(nil) { whole, rect in whole?.joined(with: rect) ?? rect }
    }
}
