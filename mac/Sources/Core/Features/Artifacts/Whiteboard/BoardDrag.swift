// A box dragged on a whiteboard: what the page says of it, and the board
// with the box in its new place before that is saved.

import Foundation
import LinkRecords

/// What the app's own script in a whiteboard's page says.
public enum BoardSaid: Equatable, Sendable {
    /// The page is there and shows the text it was opened with, or a drag
    /// was called off.
    case drawAgain
    /// You let go of a box, with its middle here.
    case moved(part: String, x: Double, y: Double)

    /// Reads the script's JSON. Nil for anything else: what comes from a
    /// page is not trusted to be right.
    public init?(_ text: String) {
        guard let said = try? JSONDecoder().decode(Said.self, from: Data(text.utf8)) else {
            return nil
        }
        guard let part = said.moved else {
            self = .drawAgain
            return
        }
        guard let x = said.x, let y = said.y, abs(x) <= Board.Spot.furthest,
            abs(y) <= Board.Spot.furthest
        else { return nil }
        // A tenth of a point can't be seen, and a long number fills the store.
        self = .moved(part: part, x: x.rounded(), y: y.rounded())
    }

    private struct Said: Decodable {
        let moved: String?
        let x: Double?
        let y: Double?
    }
}

extension Board {
    /// The board with some boxes, by their parts, where you have just put them.
    public func with(_ spots: [String: Spot]) -> Board {
        Board(
            title: title, way: way,
            boxes: boxes.map { box in
                guard let spot = spots[box.part] else { return box }
                return Box(
                    part: box.part, key: box.key, text: box.text, shape: box.shape,
                    group: box.group, spot: spot)
            }, groups: groups, arrows: arrows)
    }
}

extension ArtifactPart {
    /// The settings that keep this box where you put it.
    public func settings(at spot: Board.Spot) -> [String: Json] {
        settings.merging(["at": spot.json]) { _, new in new }
    }
}
