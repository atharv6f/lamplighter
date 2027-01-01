// The form of each kind of box: the room its words need, and what lies inside it.

/// How a kind of box is formed.
struct BoardForm {
    /// The share of the box's width and height its words may take, before the
    /// room round them. The sides of an oval and a diamond come closer to the
    /// middle, so there it is less.
    private let share: Double
    private let across: Double
    private let down: Double
    private let least: Double
    private let shape: Board.Shape

    init(_ shape: Board.Shape) {
        self.shape = shape
        switch shape {
        case .box, .note: (share, across, down, least) = (1, 28, 24, 90)
        // The ends of a question are round.
        case .question: (share, across, down, least) = (1, 44, 24, 90)
        case .oval: (share, across, down, least) = (0.72, 12, 12, 100)
        case .diamond: (share, across, down, least) = (0.5, 12, 8, 110)
        case .text: (share, across, down, least) = (1, 8, 6, 24)
        }
    }

    /// The size of its words, on a board whose words have this size. Text
    /// without a box is a heading.
    func textSize(_ size: Double) -> Double { shape == .text ? (size * 1.4).rounded() : size }

    /// How wide words may be in a box this wide. A box made for its words was
    /// rounded to a whole point, which must not break its line.
    func wordsWidth(in width: Double) -> Double { max(width * share - across + 1, 12) }

    /// How wide a box is for words of this size.
    func width(for words: BoardSize) -> Double { max(least, (words.width + across) / share) }

    /// How high a box is for words of this size.
    func height(for words: BoardSize) -> Double { ((words.height + down) / share).rounded() }

    /// Whether a point of the rectangle round the box is inside the box.
    func contains(_ point: BoardPoint, in rect: BoardRect) -> Bool {
        let middle = rect.middle
        let x = abs(point.x - middle.x) / (rect.width / 2)
        let y = abs(point.y - middle.y) / (rect.height / 2)
        switch shape {
        case .box, .note, .text: return true
        case .oval: return x * x + y * y <= 1
        case .diamond: return x + y <= 1
        case .question:
            let radius = min(rect.width, rect.height) / 2
            let nearest = BoardPoint(
                x: min(max(point.x, rect.left + radius), rect.right - radius),
                y: min(max(point.y, rect.top + radius), rect.bottom - radius))
            return (point - nearest).length <= radius
        }
    }
}
