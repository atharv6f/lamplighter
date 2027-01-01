// One thing you did to a whiteboard by hand: the board as it then is, and the
// change that saves it.

import Foundation
import LinkRecords

/// One thing you did by hand, all of it at once: ten boxes you moved together
/// are saved together, and Undo takes them back together.
struct BoardDeed: Equatable, Sendable {
    /// Boxes put into a group. Without a name they stand in none any more.
    struct Grouping: Equatable, Sendable {
        let name: String
        let boxes: Set<String>
    }

    /// Where boxes stand from now on, by their keys.
    var places: [String: BoardRect] = [:]
    /// How far drawings are moved, by their parts.
    var shifts: [String: BoardPoint] = [:]
    var colors: [String: Board.Color] = [:]
    var boxes: [Board.Box] = []
    var arrows: [Board.Arrow] = []
    var drawings: [Board.Drawing] = []
    var removed: Set<BoardRef> = []
    var grouping: Grouping?
    /// Whether code lays the board out anew.
    var isTidied = false
    /// What the page marks once it is done.
    var picked: [BoardRef] = []
}

extension Board {
    /// What the made-up part of something that isn't saved yet begins with.
    static let unsaved = "new:"

    /// The made-up part of a new thing, which says what the thing is.
    static func newPart(_ name: String) -> String { unsaved + name }

    /// The part a thing is saved in, or its made-up one. Nil when it isn't on
    /// the board.
    func part(of ref: BoardRef) -> String? {
        switch ref {
        case .box(let key): boxes.first { $0.key == key }?.part
        case .arrow(let from, let to): arrows.first { $0.from == from && $0.to == to }?.part
        case .group(let part):
            groups.first { $0.part == part || Self.newPart($0.name) == part }?.part
        case .drawing(let part):
            drawings.first { $0.part == part || Self.newPart($0.points) == part }?.part
        }
    }

    /// The made-up part of a new drawing: two of them never have the same
    /// first point, last point and number of points.
    static func newPart(_ points: [BoardPoint]) -> String {
        let ends = [points.first, points.last].map { point in
            point.map { "\($0.x),\($0.y)" } ?? ""
        }
        return newPart((ends + ["\(points.count)"]).joined(separator: ","))
    }

    /// The board with this done to it. What isn't there any more is left out.
    func with(_ deed: BoardDeed) -> Board {
        var board = Board(
            title: title, way: way,
            boxes: boxes.filter { !deed.removed.contains(.box($0.key)) } + deed.boxes,
            groups: groups,
            arrows: arrows.filter { !deed.removed.contains(.arrow($0.from, $0.to)) }
                + deed.arrows.filter { part(of: .arrow($0.from, $0.to)) == nil },
            drawings: drawings + deed.drawings)
        let gone = Set(deed.removed.compactMap(part))
        board.drawings.removeAll { gone.contains($0.part) }
        for at in board.boxes.indices {
            let key = board.boxes[at].key
            if deed.isTidied { board.boxes[at].place = nil }
            if let place = deed.places[key] { board.boxes[at].place = place }
            if let color = deed.colors[key] { board.boxes[at].color = color }
        }
        for (part, shift) in deed.shifts {
            guard let part = board.part(of: .drawing(part)),
                let at = board.drawings.firstIndex(where: { $0.part == part })
            else { continue }
            board.drawings[at].shift = shift
        }
        if let grouping = deed.grouping { board.put(grouping) }
        // A group is there for its boxes.
        let held = Set(board.boxes.compactMap(\.group))
        board.groups.removeAll { !held.contains($0.part) }
        return board
    }

    private mutating func put(_ grouping: BoardDeed.Grouping) {
        var part: String?
        if !grouping.name.isEmpty {
            part = groups.first { $0.name == grouping.name }?.part
            if part == nil {
                part = Self.newPart(grouping.name)
                groups.append(Group(part: Self.newPart(grouping.name), name: grouping.name))
            }
        }
        for at in boxes.indices where grouping.boxes.contains(boxes[at].key) {
            boxes[at].group = part
        }
    }
}

extension BoardDeed {
    /// The settings that save it, asked of the board itself, as JSON. `board`
    /// is the board as it is saved now, so each thing goes by its part. Nil
    /// when nothing of it is left to save.
    func asked(on board: Board) -> String? {
        var asked: [String: Json] = [:]
        asked["boxes"] = looks(on: board).filledObject
        asked["add"] =
            [
                "boxes": boxes.map(\.json).filledArray, "arrows": arrows.map(\.json).filledArray,
                "drawings": drawings.map(\.json).filledArray,
            ].compactMapValues { $0 }.filledObject
        asked["remove"] = removed.compactMap(board.part).sorted().map(Json.string).filledArray
        if let grouping {
            let parts = grouping.boxes.compactMap { board.part(of: .box($0)) }
            if !parts.isEmpty {
                asked["group"] = .object([
                    "name": .string(grouping.name),
                    "boxes": .array(parts.sorted().map(Json.string)),
                ])
            }
        }
        if isTidied { asked["tidy"] = .bool(true) }
        guard !asked.isEmpty, let data = try? JSONEncoder().encode(asked) else { return nil }
        return String(decoding: data, as: UTF8.self)
    }

    /// The new places and colors of what is on the board already.
    private func looks(on board: Board) -> [String: Json] {
        var looks: [String: Json] = [:]
        for key in Set(places.keys).union(colors.keys) {
            guard let part = board.part(of: .box(key)) else { continue }
            looks[part] = look(at: places[key], colors[key])
        }
        for (name, shift) in shifts {
            guard let part = board.part(of: .drawing(name)) else { continue }
            looks[part] = .object(["at": .object(["x": .double(shift.x), "y": .double(shift.y)])])
        }
        return looks
    }
}

private func look(at place: BoardRect?, _ color: Board.Color?) -> Json {
    .object(
        ["at": place?.json, "color": color.map { .string($0.rawValue) }].compactMapValues { $0 })
}

extension BoardRect {
    fileprivate var json: Json {
        .object([
            "x": .double(left), "y": .double(top), "w": .double(width), "h": .double(height),
        ])
    }
}

extension Board.Box {
    fileprivate var json: Json {
        var fields: [String: Json] = [
            "id": .string(key), "text": .string(text), "shape": .string(shape.rawValue),
        ]
        if case .object(let look) = look(at: place, color) { fields.merge(look) { $1 } }
        return .object(fields)
    }
}

extension Board.Arrow {
    fileprivate var json: Json {
        .object(["from": .string(from), "to": .string(to), "text": .string(text)])
    }
}

extension Board.Drawing {
    fileprivate var json: Json {
        .object(["points": .array(points.map { .array([.double($0.x), .double($0.y)]) })])
    }
}

extension [String: Json] {
    /// Nil when there is nothing in it, so that it is left out.
    fileprivate var filledObject: Json? { isEmpty ? nil : .object(self) }
}

extension [Json] {
    /// Nil when there is nothing in it, so that it is left out.
    fileprivate var filledArray: Json? { isEmpty ? nil : .array(self) }
}
