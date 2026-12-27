// A whiteboard as the app draws it: boxes, the groups they stand in, and the
// arrows between them.

/// A whiteboard. Nothing in it says where a box stands, but for the boxes
/// you have dragged.
public struct Board: Equatable, Sendable {
    /// Where the arrows mostly go.
    public enum Way: String, Sendable {
        case down, right

        var other: Way { self == .down ? .right : .down }
    }

    /// What a box is, which its form and color show.
    public enum Shape: String, Sendable {
        case box, question, note
    }

    /// Where the middle of a dragged box stands, from where the board's first
    /// box stands by itself, and the arrangement it was dragged in.
    public struct Spot: Equatable, Sendable {
        public let x: Double
        public let y: Double
        public let arrangement: Arrangement

        public init(x: Double, y: Double, arrangement: Arrangement) {
            self.x = x
            self.y = y
            self.arrangement = arrangement
        }
    }

    /// One way to lay a board out: where its arrows go, and whether its
    /// groups stand side by side or below each other.
    public struct Arrangement: Equatable, Sendable {
        public let way: Way
        public let sideBySide: Bool

        public init(way: Way, sideBySide: Bool) {
            self.way = way
            self.sideBySide = sideBySide
        }
    }

    public struct Box: Equatable, Sendable {
        /// The part it is saved in, and the name its arrows call it by.
        public let part: String
        public let key: String
        public let text: String
        public let shape: Shape
        /// The part of the group it stands in.
        public let group: String?
        public let spot: Spot?

        public init(
            part: String, key: String, text: String, shape: Shape = .box, group: String? = nil,
            spot: Spot? = nil
        ) {
            self.part = part
            self.key = key
            self.text = text
            self.shape = shape
            self.group = group
            self.spot = spot
        }
    }

    public struct Group: Equatable, Sendable {
        public let part: String
        public let name: String

        public init(part: String, name: String) {
            self.part = part
            self.name = name
        }
    }

    public struct Arrow: Equatable, Sendable {
        public let part: String
        /// The keys of the two boxes.
        public let from: String
        public let to: String
        public let text: String

        public init(part: String, from: String, to: String, text: String = "") {
            self.part = part
            self.from = from
            self.to = to
            self.text = text
        }
    }

    public let title: String
    public let way: Way
    public let boxes: [Box]
    public let groups: [Group]
    public let arrows: [Arrow]

    /// A box under a key that is taken, and an arrow with a box missing at
    /// one end, are left out: they can't be drawn.
    public init(title: String, way: Way, boxes: [Box], groups: [Group] = [], arrows: [Arrow] = []) {
        self.title = title
        self.way = way
        var keys: Set<String> = []
        self.boxes = boxes.filter { keys.insert($0.key).inserted }
        self.groups = groups
        self.arrows = arrows.filter {
            $0.from != $0.to && keys.contains($0.from) && keys.contains($0.to)
        }
    }
}
