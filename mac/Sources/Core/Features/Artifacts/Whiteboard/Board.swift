// A whiteboard as the app draws it: boxes, the groups they stand in, the
// arrows between them, and lines drawn with the pen.

/// A whiteboard. A box has a place once the board was changed by hand. Before
/// that nothing says where one stands, and code lays the board out.
struct Board: Equatable, Sendable {
    /// Where the arrows mostly go.
    enum Way: String, Sendable {
        case down, right

        var other: Way { self == .down ? .right : .down }
    }

    /// What a box is, which its form and color show. Text has no box at all.
    enum Shape: String, Sendable, CaseIterable {
        case box, question, note, oval, diamond, text
    }

    /// A color you gave a box.
    enum Color: String, Sendable, CaseIterable {
        case white, blue, sand, green, rose
    }

    struct Box: Equatable, Sendable {
        /// The part it is saved in, and the name its arrows call it by.
        let part: String
        let key: String
        var text: String
        let shape: Shape
        /// The part of the group it stands in.
        var group: String?
        /// Nil for the color of its shape.
        var color: Color?
        /// Where it stands, and in which size.
        var place: BoardRect?

        init(
            part: String, key: String, text: String, shape: Shape = .box, group: String? = nil,
            color: Color? = nil, place: BoardRect? = nil
        ) {
            self.part = part
            self.key = key
            self.text = text
            self.shape = shape
            self.group = group
            self.color = color
            self.place = place
        }
    }

    struct Group: Equatable, Sendable {
        let part: String
        var name: String

        init(part: String, name: String) {
            self.part = part
            self.name = name
        }
    }

    struct Arrow: Equatable, Sendable {
        let part: String
        /// The keys of the two boxes.
        let from: String
        let to: String
        var text: String

        init(part: String, from: String, to: String, text: String = "") {
            self.part = part
            self.from = from
            self.to = to
            self.text = text
        }
    }

    /// A line drawn with the pen.
    struct Drawing: Equatable, Sendable {
        let part: String
        /// As it was drawn.
        let points: [BoardPoint]
        /// How far it was moved since.
        var shift = BoardPoint(x: 0, y: 0)

        /// The rectangle round it, where it stands now.
        var rect: BoardRect? {
            BoardRect.round(
                points.map { BoardRect(left: $0.x, top: $0.y, right: $0.x, bottom: $0.y) })?
                .moved(by: shift)
        }
    }

    let title: String
    let way: Way
    var boxes: [Box]
    var groups: [Group]
    var arrows: [Arrow]
    var drawings: [Drawing]

    /// A box under a key that is taken, and an arrow with a box missing at
    /// one end, are left out: they can't be drawn.
    init(
        title: String, way: Way, boxes: [Box], groups: [Group] = [], arrows: [Arrow] = [],
        drawings: [Drawing] = []
    ) {
        self.title = title
        self.way = way
        var keys: Set<String> = []
        self.boxes = boxes.filter { keys.insert($0.key).inserted }
        self.groups = groups
        self.arrows = arrows.filter {
            $0.from != $0.to && keys.contains($0.from) && keys.contains($0.to)
        }
        self.drawings = drawings.filter { $0.points.count > 1 }
    }

    /// Whether it was changed by hand, so that what has a place stays there.
    var isByHand: Bool { boxes.contains { $0.place != nil } }
}
