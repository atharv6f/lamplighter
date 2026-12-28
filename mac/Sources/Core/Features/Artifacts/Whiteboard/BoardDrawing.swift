// Draws a whiteboard that has been laid out, as SVG inside a page. SVG is the
// web's form for drawings: its text can be selected, and it stays sharp at
// every size.

import LinkRecords

/// A whiteboard as the text of a page.
public struct BoardDrawing: Sendable {
    let layout: BoardLayout
    let style: BoardStyle
    let canMove: Bool
    /// Whether each piece is a part of its artifact, and says which one it is.
    /// A document's diagram is one part, with all that is in it.
    let namesParts: Bool

    /// The width a board is laid out for. It is one width everywhere, so a
    /// board keeps its form when its window gets another size, and its
    /// picture is what the app shows. A narrow place shows it smaller.
    static let width = 860.0

    /// Draws the board, with boxes that can be dragged or not.
    init(_ board: Board, style: BoardStyle, canMove: Bool = false) {
        layout = BoardLayout(board, width: Self.width, textSize: style.textSize)
        self.style = style
        self.canMove = canMove
        namesParts = true
    }

    /// Draws a diagram that stands in a text, for a column this wide.
    init(diagram board: Board, style: BoardStyle, width: Double) {
        layout = BoardLayout(board, width: width, textSize: style.textSize)
        self.style = style
        canMove = false
        namesParts = false
    }

    /// Draws a whiteboard that is only looked at.
    @concurrent public static func drawn(_ shown: ShownArtifact) async -> BoardDrawing {
        BoardDrawing(Board(shown), style: BoardStyle(shown.look))
    }

    /// Draws a board away from the screen's own work, which a very full one
    /// would hold up.
    @concurrent static func drawn(_ board: Board, style: BoardStyle, canMove: Bool) async
        -> BoardDrawing
    {
        BoardDrawing(board, style: style, canMove: canMove)
    }

    /// The whole page: the title and the drawing. Every text of the board is
    /// escaped, so none of it can be read as code.
    public var page: String {
        """
        <title>\(Self.escaped(layout.board.title))</title>
        <style>\(css)</style>
        <main><h1>\(Self.escaped(layout.board.title))</h1>\(svg)</main>
        """
    }

    /// The width at which the page shows the drawing in its full size.
    public var pageWidth: Double {
        max(layout.frame.width, 320) + Self.sides * 2
    }

    /// The room beside the drawing.
    private static let sides = 32.0

    /// The drawing alone.
    var svg: String {
        let frame = layout.frame
        let seen = [frame.left, frame.top, frame.width, frame.height].map(Self.short)
        return """
            <svg\(namesParts ? " id=\"board\"" : "") class="\(canMove ? "movable" : "")" \
            viewBox="\(seen.joined(separator: " "))" \
            style="width:\(Self.short(frame.width))px" role="group" \
            aria-label="\(Self.escaped(layout.board.title))">\
            <defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" \
            markerHeight="8" orient="auto"><path d="M1 1l6 3-6 3"/></marker></defs>\
            \(layout.groups.map(group).joined())\
            \(namesParts ? layout.arrows.map(near).joined() : "")\
            \(layout.arrows.map(arrow).joined())\
            \(layout.boxes.map(box).joined())</svg>
            """
    }

    private var css: String {
        let fallback = "-apple-system, system-ui, sans-serif"
        return """
            html { background: \(style.page.css); color: \(style.text.css) }
            body { margin: 0 }
            main { padding: 28px \(Self.short(Self.sides))px 40px }
            h1 { margin: 0 0 22px; font: 400 \(Self.short(style.headingSize))px/1.3 \
            "\(style.headingFont)", \(fallback) }
            \(Self.rules(style, in: "main"))
            .movable .box { cursor: grab }
            """
    }

    /// The rules for every drawing inside an element that `place` selects.
    static func rules(_ style: BoardStyle, in place: String) -> String {
        let quiet = style.quiet.css
        let small = BoardLayout.smallSize(style.textSize)
        // A note is a slip of paper: it has no line round it.
        return """
            \(place) svg { display: block; max-width: 100%; height: auto; overflow: visible; \
            font: \(short(style.textSize))px "\(style.textFont)", -apple-system, system-ui, sans-serif }
            \(place) text { font-size: \(short(style.textSize))px; fill: \(style.text.css); \
            text-anchor: middle }
            \(place) .group rect { fill: \(style.panel.css) }
            \(place) :is(.group, .arrow) { font-size: \(short(small))px }
            \(place) :is(.group, .arrow) text { fill: \(quiet); font-size: \(short(small))px }
            \(place) .group text { text-anchor: start }
            \(place) :is(.arrow, #tip) path { fill: none; stroke: \(quiet); stroke-width: 1.5 }
            \(place) .arrow path { marker-end: url(#tip) }
            \(place) .near { fill: none; stroke: transparent; stroke-width: 14; pointer-events: stroke }
            \(place) .arrow.about path { marker-end: none; stroke-dasharray: 3 4 }
            \(place) .arrow rect { fill: \(style.page.css) }
            \(place) .arrow.inside rect { fill: \(style.panel.css) }
            \(place) .box rect { fill: \(style.box.css); stroke: \(style.line.css); \
            stroke-width: 1.2 }
            \(place) .box.question rect { fill: \(style.question.css); \
            stroke: \(style.questionLine.css) }
            \(place) .box.note rect { fill: \(style.note.css); stroke: none }
            """
    }

    // The pieces. Each says which part it is, so it can be pressed, and has its
    // words whole, so they can be typed anew: they are drawn line by line.

    private func named(_ part: String, _ words: String) -> String {
        guard namesParts else { return "" }
        return " data-part=\"\(Self.escaped(part))\" data-words=\"\(Self.escaped(words))\""
    }

    private func group(_ placed: BoardLayout.PlacedGroup) -> String {
        """
        <g class="group"\(named(placed.group.part, placed.group.name))>\
        \(Self.rect(placed.rect, round: style.corners * 1.5))\
        <text x="\(Self.short(placed.name.left))" y="\(Self.short(placed.name.bottom - 5))">\
        \(Self.escaped(placed.group.name))</text></g>
        """
    }

    private func box(_ placed: BoardLayout.PlacedBox) -> String {
        let round = placed.box.shape == .question ? placed.rect.height / 2 : style.corners
        return """
            <g class="box \(placed.box.shape.rawValue)"\(named(placed.box.part, placed.box.text)) \
            data-key="\(Self.escaped(placed.box.key))">\(Self.rect(placed.rect, round: round))\
            \(lines(placed.lines, in: placed.rect, layout.text))</g>
            """
    }

    /// The line of an arrow is thin. A wider one that nobody sees takes the
    /// presses beside it. All of these lie under every arrow, so that none
    /// takes a press on another's words.
    private func near(_ placed: BoardLayout.PlacedArrow) -> String {
        """
        <path class="near" data-part="\(Self.escaped(placed.arrow.part))" \
        aria-label="\(Self.escaped(name(of: placed)))" aria-hidden="true" d="\(Self.path(placed.points))"/>
        """
    }

    /// What an arrow says, or the boxes it joins when it says nothing.
    private func name(of placed: BoardLayout.PlacedArrow) -> String {
        placed.lines.isEmpty ? joins(placed) : placed.lines.joined(separator: " ")
    }

    private func joins(_ placed: BoardLayout.PlacedArrow) -> String {
        layout.ends(of: placed).map { $0?.box.text ?? "" }.joined(separator: " → ")
    }

    private func arrow(_ placed: BoardLayout.PlacedArrow) -> String {
        let isAbout = layout.isAbout(placed)
        let isInside = layout.hasWordsInGroup(placed)
        let label = Self.escaped(joins(placed))
        let words = placed.words.map {
            Self.rect($0, round: 4) + lines(placed.lines, in: $0, layout.small)
        }
        return """
            <g class="arrow\(isAbout ? " about" : "")\(isInside ? " inside" : "")"\
            \(named(placed.arrow.part, placed.arrow.text)) data-from="\(Self.escaped(placed.arrow.from))" \
            data-to="\(Self.escaped(placed.arrow.to))" role="img" aria-label="\(label)">\
            <path d="\(Self.path(placed.points))"/>\(words ?? "")</g>
            """
    }

    private func lines(_ lines: [String], in rect: BoardRect, _ text: BoardText) -> String {
        let middle = rect.middle
        let first = middle.y - Double(lines.count - 1) * text.lineHeight / 2 + text.size * 0.35
        return lines.enumerated().map { at, line in
            """
            <text x="\(Self.short(middle.x))" \
            y="\(Self.short(first + Double(at) * text.lineHeight))">\(Self.escaped(line))</text>
            """
        }.joined()
    }

    private static func rect(_ rect: BoardRect, round: Double) -> String {
        """
        <rect x="\(short(rect.left))" y="\(short(rect.top))" width="\(short(rect.width))" \
        height="\(short(rect.height))" rx="\(short(round))"/>
        """
    }

    /// The line through the points, with its turns made round.
    static func path(_ points: [BoardPoint]) -> String {
        guard let first = points.first, let last = points.last else { return "" }
        var path = "M\(short(first.x)) \(short(first.y))"
        for at in points.indices.dropFirst().dropLast() {
            let turn = points[at]
            let before = points[at - 1] - turn
            let after = points[at + 1] - turn
            let round = min(10, before.length / 2, after.length / 2)
            let start = turn + before * (round / max(before.length, 0.001))
            let end = turn + after * (round / max(after.length, 0.001))
            path += "L\(short(start.x)) \(short(start.y))"
            path += "Q\(short(turn.x)) \(short(turn.y)) \(short(end.x)) \(short(end.y))"
        }
        return path + "L\(short(last.x)) \(short(last.y))"
    }

    /// A number with at most one digit after the point.
    static func short(_ number: Double) -> String {
        let tenths = Int((number * 10).rounded())
        let whole = "\(tenths < 0 ? "-" : "")\(abs(tenths) / 10)"
        return tenths.isMultiple(of: 10) ? whole : whole + ".\(abs(tenths) % 10)"
    }

    static func escaped(_ text: String) -> String {
        var escaped = ""
        for scalar in text.unicodeScalars {
            switch scalar {
            case "&": escaped += "&amp;"
            case "<": escaped += "&lt;"
            case ">": escaped += "&gt;"
            case "\"": escaped += "&quot;"
            case "'": escaped += "&#39;"
            default: escaped.unicodeScalars.append(scalar)
            }
        }
        return escaped
    }
}
