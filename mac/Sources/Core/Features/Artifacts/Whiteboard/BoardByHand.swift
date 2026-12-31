// A whiteboard changed by hand: what the page says you dragged and typed, and
// the board as it then is, before that is saved.

import Foundation
import LinkRecords

/// What the app's own script in a whiteboard's page says.
enum BoardSaid: Equatable, Sendable {
    /// Nothing changes: you pressed Escape, typed the same words again, or let
    /// a box go where none can stand.
    case calledOff
    /// You let go of a box this far from where it stood.
    case moved(part: String, x: Double, y: Double)
    /// You are still typing, and these are the words so far.
    case draft(TypedWords)
    /// You are done typing.
    case typed(TypedWords)

    /// Reads the script's JSON. Nil for anything else: what comes from a
    /// page is not trusted to be right.
    init?(_ text: String) {
        guard let said = try? JSONDecoder().decode(Said.self, from: Data(text.utf8)) else {
            return nil
        }
        if let words = said.words {
            self = said.draft == nil ? .typed(words) : .draft(words)
            return
        }
        guard let part = said.moved, let x = said.x, let y = said.y,
            abs(x) <= Board.Spot.furthest, abs(y) <= Board.Spot.furthest
        else {
            self = .calledOff
            return
        }
        // A part of a point can't be seen.
        self = .moved(part: part, x: x.rounded(), y: y.rounded())
    }

    private struct Said: Decodable {
        let moved: String?
        let x: Double?
        let y: Double?
        let draft: String?
        let typed: String?
        let was: String?
        let text: String?

        var words: TypedWords? {
            guard let part = draft ?? typed, let was, let text else { return nil }
            return TypedWords(part: part, was: was, text: text)
        }
    }
}

/// The words you typed on a box, an arrow or a group.
struct TypedWords: Equatable, Sendable {
    let part: String
    /// The words that stood there when you began.
    let was: String
    /// Without any, a box goes and an arrow has no words.
    let text: String
    /// Whether somebody else wrote other words there after you began.
    var changedMeanwhile = false
}

extension Board {
    /// The words on a part. Nil for one that isn't on the board.
    func words(on part: String) -> String? {
        boxes.first { $0.part == part }?.text ?? arrows.first { $0.part == part }?.text
            ?? groups.first { $0.part == part }?.name
    }

    /// Whether the part is a box.
    func hasBox(_ part: String) -> Bool { boxes.contains { $0.part == part } }

    /// The board as you have just changed it: some boxes where you put them,
    /// and the words you typed, both by their parts.
    func with(_ spots: [String: Spot], words: [String: String]) -> Board {
        Board(
            title: title, way: way,
            boxes: boxes.compactMap { box in
                let typed = words[box.part]
                if typed == "" { return nil }
                return Box(
                    part: box.part, key: box.key, text: typed ?? box.text, shape: box.shape,
                    group: box.group, spot: spots[box.part] ?? box.spot)
            },
            groups: groups.map { Group(part: $0.part, name: words[$0.part] ?? $0.name) },
            arrows: arrows.map {
                Arrow(part: $0.part, from: $0.from, to: $0.to, text: words[$0.part] ?? $0.text)
            })
    }
}

extension TypedWords {
    /// The change that saves them.
    func asked(on board: Board) -> ArtifactChangeAsked? {
        if text.isEmpty, board.hasBox(part) {
            return ArtifactChangeAsked(kind: .remove, part: part)
        }
        guard let data = try? JSONEncoder().encode(["text": text]) else { return nil }
        return ArtifactChangeAsked(
            kind: .arrange, part: part, settings: String(decoding: data, as: UTF8.self))
    }
}

extension Board.Spot {
    /// The settings that keep a box here, as the JSON a change takes.
    var settings: String? {
        (try? JSONEncoder().encode(["at": json])).map { String(decoding: $0, as: UTF8.self) }
    }
}
