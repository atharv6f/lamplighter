// A whiteboard read from its artifact's parts.

import LinkRecords

extension Board {
    /// The whiteboard an artifact holds. A part that isn't as a whiteboard's
    /// part should be is left out, so one bad part doesn't hide the rest.
    init(_ shown: ShownArtifact) {
        let parts = shown.parts
        let root = parts.first { $0.kind == "board" }
        self.init(
            title: shown.artifact.title,
            way: root?.settings["way"]?.text.flatMap(Way.init) ?? .down,
            boxes: parts.compactMap(Box.init),
            groups: parts.filter { $0.kind == "group" }.map { Group(part: $0.id, name: $0.name) },
            arrows: parts.compactMap(Arrow.init), drawings: parts.compactMap(Drawing.init))
    }
}

extension Board.Box {
    fileprivate init?(_ part: ArtifactPart) {
        guard part.kind == "box", let key = part.settings["key"]?.text,
            let text = part.body["text"]?.text,
            let shape = Board.Shape(rawValue: part.settings["shape"]?.text ?? "box")
        else { return nil }
        self.init(
            part: part.id, key: key, text: text, shape: shape, group: part.parent,
            color: part.settings["color"]?.text.flatMap(Board.Color.init),
            place: part.settings["at"].flatMap(BoardRect.init))
    }
}

extension Board.Arrow {
    fileprivate init?(_ part: ArtifactPart) {
        guard part.kind == "arrow", let from = part.settings["from"]?.text,
            let to = part.settings["to"]?.text
        else { return nil }
        self.init(part: part.id, from: from, to: to, text: part.body["text"]?.text ?? "")
    }
}

extension Board.Drawing {
    fileprivate init?(_ part: ArtifactPart) {
        guard part.kind == "drawing", case .array(let points)? = part.body["points"] else {
            return nil
        }
        self.init(
            part: part.id, points: points.compactMap(BoardPoint.init),
            shift: part.settings["at"].flatMap(BoardPoint.init) ?? BoardPoint(x: 0, y: 0))
    }
}

extension BoardPoint {
    /// The furthest anything may stand from the middle. Past it a board would
    /// be drawn too small to read.
    static let furthest = 20_000.0

    /// Whether something can stand here.
    var isOnBoard: Bool { abs(x) <= Self.furthest && abs(y) <= Self.furthest }

    /// A pair of numbers, or how far a drawing was moved.
    fileprivate init?(_ json: Json) {
        switch json {
        case .array(let pair) where pair.count == 2:
            guard let x = pair[0].number, let y = pair[1].number else { return nil }
            self.init(x: x, y: y)
        case .object(let fields):
            guard let x = fields["x"]?.number, let y = fields["y"]?.number else { return nil }
            self.init(x: x, y: y)
        default: return nil
        }
        guard isOnBoard else { return nil }
    }
}

extension BoardRect {
    /// The sizes the service keeps.
    static let sizes = 20.0...4_000.0

    /// The place of a box as it is saved. Nil for anything else.
    init?(_ json: Json) {
        guard case .object(let fields) = json, let x = fields["x"]?.number,
            let y = fields["y"]?.number, let width = fields["w"]?.number,
            let height = fields["h"]?.number
        else { return nil }
        self.init(x: x, y: y, width: width, height: height)
    }

    /// A place a box can have: near enough, and neither too small nor too
    /// large. Nil for one it can't.
    init?(x: Double, y: Double, width: Double, height: Double) {
        guard BoardPoint(x: x, y: y).isOnBoard, Self.sizes.contains(width),
            Self.sizes.contains(height)
        else { return nil }
        self.init(left: x, top: y, right: x + width, bottom: y + height)
    }
}

extension Json {
    fileprivate var text: String? {
        guard case .string(let text) = self else { return nil }
        return text
    }
}
