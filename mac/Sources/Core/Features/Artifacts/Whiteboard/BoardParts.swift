// A whiteboard read from its artifact's parts, and the settings that keep
// where you put a box.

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
            arrows: parts.compactMap(Arrow.init))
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
            spot: part.settings["at"].flatMap(Board.Spot.init))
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

extension Board.Spot {
    /// The furthest a box may be dragged. Past it a board would be drawn too
    /// small to read.
    static let furthest = 20_000.0

    init?(_ json: Json) {
        guard case .object(let fields) = json, let x = fields["x"]?.number,
            let y = fields["y"]?.number, abs(x) <= Self.furthest, abs(y) <= Self.furthest,
            let way = fields["way"]?.text.flatMap(Board.Way.init),
            case .bool(let sideBySide) = fields["side_by_side"],
            let boardWay = fields["board_way"]?.text.flatMap(Board.Way.init)
        else { return nil }
        self.init(
            x: x, y: y, arrangement: .init(way: way, sideBySide: sideBySide), boardWay: boardWay)
    }

    var json: Json {
        .object([
            "x": .double(x), "y": .double(y), "way": .string(arrangement.way.rawValue),
            "side_by_side": .bool(arrangement.sideBySide), "board_way": .string(boardWay.rawValue),
        ])
    }
}

extension Json {
    fileprivate var text: String? {
        guard case .string(let text) = self else { return nil }
        return text
    }

    fileprivate var number: Double? {
        switch self {
        case .int(let number): Double(number)
        case .double(let number): number
        default: nil
        }
    }
}
