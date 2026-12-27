// A whiteboard as the app draws it: boxes, the groups they stand in, and the
// arrows between them.

/// A whiteboard. Nothing in it says where a box stands, but for the boxes
/// you have dragged.
struct Board: Equatable, Sendable {
    /// Where the arrows mostly go.
    enum Way: String, Sendable {
        case down, right

        var other: Way { self == .down ? .right : .down }
    }

    /// What a box is, which its form and color show.
    enum Shape: String, Sendable {
        case box, question, note
    }

    /// How far a dragged box is from where it would stand by itself, and the
    /// arrangement it was dragged in. So it keeps its place among its
    /// neighbours when boxes before it come or go.
    struct Spot: Equatable, Sendable {
        let x: Double
        let y: Double
        let arrangement: Arrangement
        /// The way the board itself named then. A board that was turned since
        /// is laid out anew, and the place means nothing there.
        let boardWay: Way
    }

    /// One way to lay a board out: where its arrows go, and whether its
    /// groups stand side by side or below each other.
    struct Arrangement: Equatable, Sendable {
        let way: Way
        let sideBySide: Bool

        init(way: Way, sideBySide: Bool) {
            self.way = way
            self.sideBySide = sideBySide
        }
    }

    struct Box: Equatable, Sendable {
        /// The part it is saved in, and the name its arrows call it by.
        let part: String
        let key: String
        let text: String
        let shape: Shape
        /// The part of the group it stands in.
        let group: String?
        let spot: Spot?

        init(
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

        /// The same box with another place.
        func at(_ spot: Spot?) -> Box {
            Box(part: part, key: key, text: text, shape: shape, group: group, spot: spot)
        }
    }

    struct Group: Equatable, Sendable {
        let part: String
        let name: String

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
        let text: String

        init(part: String, from: String, to: String, text: String = "") {
            self.part = part
            self.from = from
            self.to = to
            self.text = text
        }
    }

    let title: String
    let way: Way
    let boxes: [Box]
    let groups: [Group]
    let arrows: [Arrow]

    /// A box under a key that is taken, and an arrow with a box missing at
    /// one end, are left out: they can't be drawn. So is a place from before
    /// the board was turned.
    init(title: String, way: Way, boxes: [Box], groups: [Group] = [], arrows: [Arrow] = []) {
        self.title = title
        self.way = way
        var keys: Set<String> = []
        self.boxes = boxes.filter { keys.insert($0.key).inserted }.map { box in
            box.spot.map { $0.boardWay == way } ?? true ? box : box.at(nil)
        }
        self.groups = groups
        self.arrows = arrows.filter {
            $0.from != $0.to && keys.contains($0.from) && keys.contains($0.to)
        }
    }
}
