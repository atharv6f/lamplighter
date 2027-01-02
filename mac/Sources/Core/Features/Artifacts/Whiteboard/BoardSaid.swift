// What the app's own script in a whiteboard's page says you did, and how it
// names the things on the board.

import Foundation

/// A thing on a whiteboard, by a name it keeps when it is saved. A new thing
/// is no part of the artifact yet, so its part's id would not do.
enum BoardRef: Hashable, Sendable {
    /// A box, by its key.
    case box(String)
    /// An arrow, by the keys of its two boxes.
    case arrow(String, String)
    /// A group and a drawing, by their parts. One that isn't saved yet has a
    /// made-up part, which `Board` finds the saved one by later.
    case group(String)
    case drawing(String)

    /// Reads what `text` wrote. Nil for anything else.
    init?(_ text: String) {
        guard let end = text.firstIndex(of: ":") else { return nil }
        let name = String(text[text.index(after: end)...])
        switch text[..<end] {
        case "box": self = .box(name)
        case "group": self = .group(name)
        case "drawing": self = .drawing(name)
        case "arrow":
            // No key of a box has this sign.
            guard let sign = name.firstIndex(of: ">") else { return nil }
            self = .arrow(
                String(name[..<sign]), String(name[name.index(after: sign)...]))
        default: return nil
        }
    }

    /// The key of a box. Nil for anything else.
    var boxKey: String? {
        if case .box(let key) = self { key } else { nil }
    }

    var text: String {
        switch self {
        case .box(let key): "box:" + key
        case .arrow(let from, let to): "arrow:\(from)>\(to)"
        case .group(let part): "group:" + part
        case .drawing(let part): "drawing:" + part
        }
    }
}

extension Board.Arrow {
    var ref: BoardRef { .arrow(from, to) }
}

/// The words you typed on a box, an arrow or a group.
struct TypedWords: Equatable, Sendable {
    let ref: BoardRef
    /// The words that stood there when you began.
    let was: String
    /// Without any, a box goes and an arrow has no words.
    let text: String
    /// Whether somebody else wrote other words there after you began.
    var changedMeanwhile = false
}

/// What the app's own script in a whiteboard's page says.
indirect enum BoardSaid: Equatable, Sendable {
    /// A box you made: its form, its words, where it stands, and the box an
    /// arrow to it starts at.
    struct NewBox: Equatable, Sendable {
        let shape: Board.Shape
        let text: String
        let place: BoardRect
        var from: BoardRef?
    }

    /// Nothing changes: you pressed Escape, typed the same words again, or let
    /// something go where nothing can stand.
    case calledOff
    /// You moved these, or gave a box another size. A drawing's place says
    /// how far it stands from where it was drawn.
    case placed([BoardRef: BoardRect], drawings: [BoardRef: BoardPoint])
    case colored([BoardRef], Board.Color)
    case added(NewBox)
    case joined(BoardRef, BoardRef)
    case drew([BoardPoint])
    case removed([BoardRef])
    case grouped([BoardRef])
    case ungrouped([BoardRef])
    /// "Duplicate": another of each, beside it.
    case copied([BoardRef])
    /// "Copy", and "Paste" of what was copied.
    case held([BoardRef])
    case pasted
    case linedUp([BoardRef])
    case tidied
    case undid
    case redid
    /// You are done typing on something that was there.
    case typed(TypedWords)
    /// You are still typing, and this is what it would be if you stopped now.
    case draft(BoardSaid)

    /// Reads the script's JSON. Nil for what is no JSON of the script's: what
    /// comes from a page is not trusted to be right.
    init?(_ text: String) {
        let data = Data(text.utf8)
        guard let said = try? JSONDecoder().decode(Said.self, from: data) else { return nil }
        if said.do == "draft" {
            guard let inner = try? JSONDecoder().decode(Draft.self, from: data).draft.meaning
            else { return nil }
            self = .draft(inner)
            return
        }
        // The page waits for an answer, whatever it said.
        self = said.meaning ?? .calledOff
    }

    private struct Draft: Decodable { let draft: Said }

    private struct Said: Decodable {
        let `do`: String?
        let refs: [String]?
        let at: [String: [Double]]?
        let color: String?
        let shape: String?
        let place: [Double]?
        let from: String?
        let to: String?
        let points: [[Double]]?
        let was: String?
        let text: String?

        private var known: [BoardRef] { (refs ?? []).compactMap(BoardRef.init) }
        private var ends: [BoardRef?] { [from, to].map { $0.flatMap(BoardRef.init) } }

        var meaning: BoardSaid? {
            switch self.do {
            case "place": placed
            case "add": added
            case "draw": drew
            case "typed": typed
            case "color": color.flatMap(Board.Color.init).map { .colored(known, $0) }
            case "join": ends[0].flatMap { from in ends[1].map { .joined(from, $0) } }
            default: plain
            }
        }

        /// What needs no more than the things it is done to.
        private var plain: BoardSaid? {
            switch self.do {
            case "remove": .removed(known)
            case "group": .grouped(known)
            case "ungroup": .ungrouped(known)
            case "copy": .copied(known)
            case "hold": .held(known)
            case "paste": .pasted
            case "line": .linedUp(known)
            case "tidy": .tidied
            case "undo": .undid
            case "redo": .redid
            default: nil
            }
        }

        private var placed: BoardSaid? {
            var boxes: [BoardRef: BoardRect] = [:]
            var drawings: [BoardRef: BoardPoint] = [:]
            for (name, numbers) in at ?? [:] {
                switch BoardRef(name) {
                case .box(let key)?:
                    guard let place = BoardRect(numbers) else { return nil }
                    boxes[.box(key)] = place
                case .drawing(let part)?:
                    guard let shift = BoardPoint(numbers) else { return nil }
                    drawings[.drawing(part)] = shift
                default: return nil
                }
            }
            return .placed(boxes, drawings: drawings)
        }

        private var added: BoardSaid? {
            guard let shape = shape.flatMap(Board.Shape.init), let text,
                let place = place.flatMap(BoardRect.init)
            else { return nil }
            // Of a text with no words there is nothing to see.
            if text.isEmpty, shape == .text { return nil }
            return .added(NewBox(shape: shape, text: text, place: place, from: ends[0]))
        }

        private var drew: BoardSaid? {
            guard let points, points.count > 1 else { return nil }
            let read = points.compactMap(BoardPoint.init)
            return read.count == points.count ? .drew(read) : nil
        }

        private var typed: BoardSaid? {
            guard let ref = known.first, let was, let text else { return nil }
            return .typed(TypedWords(ref: ref, was: was, text: text))
        }
    }
}

extension BoardPoint {
    /// A pair of the script's, to a tenth of a point: less can't be seen.
    fileprivate init?(_ numbers: [Double]) {
        guard numbers.count == 2 else { return nil }
        self.init(x: numbers[0].inTenths, y: numbers[1].inTenths)
        guard isOnBoard else { return nil }
    }
}

extension BoardRect {
    /// The left, the top, the width and the height, as the script says them.
    fileprivate init?(_ numbers: [Double]) {
        guard numbers.count == 4 else { return nil }
        self.init(
            x: numbers[0].inTenths, y: numbers[1].inTenths, width: numbers[2].inTenths,
            height: numbers[3].inTenths)
    }
}

extension Double {
    fileprivate var inTenths: Double { (self * 10).rounded() / 10 }
}
