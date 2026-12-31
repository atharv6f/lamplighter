// A diagram of a document: boxes and arrows, placed and drawn as those of a
// whiteboard are, on the page and for the Word file.

import Foundation
import LinkRecords

/// A diagram of a document, as a drawing in its page.
public enum DocumentDiagram {
    /// The width of a document's column on the page, or a little less.
    private static let width = 600.0

    /// The diagram, or the words in its place when it can't be drawn.
    static func text(of part: ArtifactPart, look: ArtifactLook) -> String {
        let key = part.id as NSString
        if let made = drawn.object(forKey: key), made.part == part, made.look == look {
            return made.text
        }
        let text = newText(of: part, look: look)
        drawn.setObject(Drawn(part: part, look: look, text: text), forKey: key)
        return text
    }

    /// Draws the diagrams away from the screen's own work, which many full
    /// ones would hold up. The page finds them drawn.
    @concurrent static func draw(in shown: ShownArtifact) async {
        for part in shown.parts where part.kind == "diagram" && !Task.isCancelled {
            _ = text(of: part, look: shown.look)
        }
    }

    /// Each diagram as it was last drawn, by its part. A page is written again
    /// each time something in it changes, and mostly it is another part.
    /// A cache may be used from several threads at once, as Apple says of it,
    /// though its type doesn't tell the compiler.
    private nonisolated(unsafe) static let drawn: NSCache<NSString, Drawn> = {
        let cache = NSCache<NSString, Drawn>()
        cache.countLimit = 300
        return cache
    }()

    private final class Drawn: Sendable {
        let part: ArtifactPart
        let look: ArtifactLook
        let text: String

        init(part: ArtifactPart, look: ArtifactLook, text: String) {
            self.part = part
            self.look = look
            self.text = text
        }
    }

    private static func newText(of part: ArtifactPart, look: ArtifactLook) -> String {
        let opening =
            "<figure class=\"diagram\" contenteditable=\"false\" \(DocumentPage.named(part))>"
        guard let board = Board(diagram: part) else {
            let written = DocumentPage.escaped(part.text("broken") ?? "")
            let why = DocumentPage.escaped(ArtifactWords.diagramCannotBeDrawn.text)
            return
                "\(opening)<p class=\"why\">\(why)</p><pre><code>\(written)</code></pre></figure>"
        }
        let title =
            board.title.isEmpty
            ? "" : "<figcaption>\(DocumentPage.escaped(board.title))</figcaption>"
        return "\(opening)\(title)\(drawing(board, look).svg)</figure>"
    }

    private static func drawing(_ board: Board, _ look: ArtifactLook) -> BoardDrawing {
        BoardDrawing(diagram: board, style: BoardStyle(look), width: width)
    }

    /// The diagrams for a Word file. Nil when it takes too long to place them.
    @concurrent public static func placed(
        in shown: ShownArtifact, within limit: Duration = .seconds(5)
    ) async -> PlacedDiagrams? {
        let end = ContinuousClock.now + limit
        var drawings: [(part: String, drawing: BoardDrawing)] = []
        for part in shown.parts where part.kind == "diagram" {
            guard ContinuousClock.now < end else { return nil }
            if let board = Board(diagram: part) {
                drawings.append((part.id, drawing(board, shown.look)))
            }
        }
        return PlacedDiagrams(drawings: drawings, ground: shown.look.pageColor)
    }
}

/// A document's diagrams, each with its place on a page that shows them one
/// under another, so a picture can be taken of each.
public struct PlacedDiagrams: Sendable {
    /// Where one diagram stands on the page. It starts at the left edge.
    public struct Place: Sendable {
        /// The diagram's part.
        public let part: String
        /// How far down it starts.
        public let top: Double
        /// Its size.
        public let width: Double
        /// Its size.
        public let height: Double
    }

    let drawings: [(part: String, drawing: BoardDrawing)]
    /// The color of the document's page, which a picture would else be white on.
    let ground: String

    /// Where each diagram stands, from the top.
    public var places: [Place] {
        var top = 0.0
        return drawings.map { part, drawing in
            let frame = drawing.layout.frame
            defer { top += frame.height.rounded(.up) }
            return Place(part: part, top: top, width: frame.width, height: frame.height)
        }
    }

    /// The page. Every text in it is escaped.
    public var page: String {
        let rules = drawings.first.map { BoardDrawing.rules($0.drawing.style, in: "div") } ?? ""
        let shown = drawings.map { _, drawing in
            let height = BoardDrawing.short(drawing.layout.frame.height.rounded(.up))
            return "<div style=\"height: \(height)px\">\(drawing.svg)</div>"
        }
        return "<title></title><style>body { margin: 0; background: \(ground) } \(rules)</style>"
            + shown.joined()
    }

    /// Where everything in each diagram stands, as JSON by the diagram's part,
    /// with a PNG of those that have one.
    public func text(pictures: [String: Data]) -> String? {
        let byPart = Dictionary(
            drawings.map { ($0.part, DrawnDiagram($0.drawing, picture: pictures[$0.part])) },
            uniquingKeysWith: { first, _ in first })
        let encoder = JSONEncoder()
        // A picture's base64 is full of them.
        encoder.outputFormatting = .withoutEscapingSlashes
        return (try? encoder.encode(byPart)).map { String(decoding: $0, as: UTF8.self) }
    }
}

extension Board {
    /// The boxes and arrows of a diagram's part, or nil when it has none. The
    /// service has checked them.
    fileprivate init?(diagram part: ArtifactPart) {
        let boxes = (part.body["boxes"]?.items ?? []).map(\.fields).compactMap { box in
            box["id"]?.string.map { key in
                Box(
                    part: "", key: key, text: box["text"]?.string ?? "",
                    shape: box["shape"]?.string.flatMap(Shape.init) ?? .box,
                    group: box["group"]?.string)
            }
        }
        guard !boxes.isEmpty else { return nil }
        var names: Set<String> = []
        self.init(
            title: part.text("title") ?? "", way: part.text("way").flatMap(Way.init) ?? .down,
            boxes: boxes,
            // A group has no part of its own here, so its name stands for it.
            groups: boxes.compactMap(\.group).filter { names.insert($0).inserted }
                .map { Group(part: $0, name: $0) },
            arrows: (part.body["arrows"]?.items ?? []).map(\.fields).map { arrow in
                Arrow(
                    part: "", from: arrow["from"]?.string ?? "", to: arrow["to"]?.string ?? "",
                    text: arrow["text"]?.string ?? "")
            })
    }
}

/// A diagram as the service takes it: every piece with its place and its
/// colors, from the back to the front.
private struct DrawnDiagram: Encodable {
    let width: Double
    let height: Double
    let items: [Item]
    /// Written as base64.
    let picture: Data?

    enum Item: Encodable {
        case box(DrawnBox)
        case arrow(DrawnArrow)

        func encode(to encoder: any Encoder) throws {
            switch self {
            case .box(let box): try box.encode(to: encoder)
            case .arrow(let arrow): try arrow.encode(to: encoder)
            }
        }
    }

    init(_ drawing: BoardDrawing, picture: Data?) {
        self.picture = picture
        let layout = drawing.layout
        let style = drawing.style
        let start = BoardPoint(x: layout.frame.left, y: layout.frame.top)
        let quiet = style.quiet.hex
        let small = layout.small.size
        width = layout.frame.width
        height = layout.frame.height
        let groups = layout.groups.flatMap { placed in
            [
                DrawnBox(
                    placed.rect, from: start, corner: style.corners * 1.5, fill: style.panel.hex),
                DrawnBox(
                    placed.name, from: start, lines: [placed.group.name], color: quiet,
                    size: small, atLeft: true),
            ].map(Item.box)
        }
        let arrows = layout.arrows.flatMap { placed in
            let line = DrawnArrow(
                points: placed.points.map { [$0.x - start.x, $0.y - start.y] }, color: quiet,
                dotted: layout.isAbout(placed))
            let ground = layout.hasWordsInGroup(placed) ? style.panel : style.page
            let words = placed.words.map {
                DrawnBox(
                    $0, from: start, corner: 4, fill: ground.hex, lines: placed.lines,
                    color: quiet, size: small)
            }
            // Between two boxes in one place there is no line to draw.
            return (line.points.count > 1 ? [Item.arrow(line)] : [])
                + (words.map { [Item.box($0)] } ?? [])
        }
        let boxes = layout.boxes.map { placed in
            let (fill, edge): (BoardColor, BoardColor?) =
                switch placed.box.shape {
                // The service lets a diagram have none of the other forms.
                case .box, .oval, .diamond, .text: (style.box, style.line)
                case .question: (style.question, style.questionLine)
                case .note: (style.note, nil)
                }
            let isRound = placed.box.shape == .question
            return Item.box(
                DrawnBox(
                    placed.rect, from: start,
                    corner: isRound ? placed.rect.height / 2 : style.corners, fill: fill.hex,
                    edge: edge?.hex, lines: placed.lines, color: style.text.hex,
                    size: layout.text.size))
        }
        items = groups + arrows + boxes
    }
}

private struct DrawnBox: Encodable {
    let x: Double
    let y: Double
    let width: Double
    let height: Double
    let corner: Double
    let fill: String?
    let edge: String?
    let lines: [String]
    let color: String
    let size: Double
    let atLeft: Bool

    enum CodingKeys: String, CodingKey {
        case x, y, width, height, corner, fill, edge, lines, color, size
        case atLeft = "at_left"
    }

    init(
        _ rect: BoardRect, from start: BoardPoint, corner: Double = 0, fill: String? = nil,
        edge: String? = nil, lines: [String] = [], color: String = "000000", size: Double = 0,
        atLeft: Bool = false
    ) {
        x = rect.left - start.x
        y = rect.top - start.y
        width = rect.width
        height = rect.height
        self.corner = corner
        self.fill = fill
        self.edge = edge
        self.lines = lines
        self.color = color
        self.size = size
        self.atLeft = atLeft
    }
}

private struct DrawnArrow: Encodable {
    /// Each is how far it is from the left and from the top.
    let points: [[Double]]
    let color: String
    let dotted: Bool
}
