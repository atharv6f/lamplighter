// Draws a whiteboard that has been laid out, as SVG inside a page. SVG is the
// web's form for drawings: its text can be selected, and it stays sharp at
// every size.

import LinkRecords

/// A whiteboard as the text of a page.
public struct BoardDrawing: Sendable {
    let layout: BoardLayout
    let style: BoardStyle
    /// The tools round a board that can be changed. Nil for one that is only
    /// looked at.
    let tools: BoardTools?
    /// Whether each piece is a part of its artifact, and says which one it is.
    /// A document's diagram is one part, with all that is in it.
    let namesParts: Bool

    /// The width a board is laid out for. It is one width everywhere, so a
    /// board keeps its form when its window gets another size, and its
    /// picture is what the app shows. A narrow place shows it smaller.
    static let width = 860.0

    /// Draws the board, with the tools to change it or without.
    init(_ board: Board, style: BoardStyle, tools: BoardTools? = nil) {
        layout = BoardLayout(board, width: Self.width, textSize: style.textSize)
        self.style = style
        self.tools = tools
        namesParts = true
    }

    /// Draws a diagram that stands in a text, for a column this wide.
    init(diagram board: Board, style: BoardStyle, width: Double) {
        layout = BoardLayout(board, width: width, textSize: style.textSize)
        self.style = style
        tools = nil
        namesParts = false
    }

    /// Draws a whiteboard that is only looked at.
    @concurrent public static func drawn(_ shown: ShownArtifact) async -> BoardDrawing {
        BoardDrawing(Board(shown), style: BoardStyle(shown.look))
    }

    /// Draws a board away from the screen's own work, which a very full one
    /// would hold up.
    @concurrent static func drawn(_ board: Board, style: BoardStyle, tools: BoardTools?) async
        -> BoardDrawing
    {
        BoardDrawing(board, style: style, tools: tools)
    }

    /// The whole page: the title and the drawing. Every text of the board is
    /// escaped, so none of it can be read as code. A board that can be changed
    /// fills its window, which has its title already.
    public var page: String {
        let title = Self.escaped(layout.board.title)
        let isEmpty = layout.boxes.isEmpty && layout.drawings.isEmpty
        let main =
            tools.map { "<main class=\"editor\">\(svg)\($0.html(isEmpty: isEmpty))</main>" }
            ?? "<main><h1>\(title)</h1>\(svg)</main>"
        return """
            <title>\(title)</title>
            <style>\(css)</style>
            \(main)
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
            .joined(separator: " ")
        // The script of a board that can be changed shows what you look at.
        let place =
            tools == nil
            ? " viewBox=\"\(seen)\" style=\"width:\(Self.short(frame.width))px\"" : ""
        let picked = (tools?.picked ?? []).map { Self.escaped($0.text) }.joined(separator: " ")
        let open =
            tools == nil ? "" : "<g id=\"view\" data-frame=\"\(seen)\" data-picked=\"\(picked)\">"
        return """
            <svg\(namesParts ? " id=\"board\"" : "")\(place) role="group" \
            aria-label="\(Self.escaped(layout.board.title))">\
            <defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" \
            markerHeight="8" orient="auto"><path d="M1 1l6 3-6 3"/></marker></defs>\(open)\
            \(layout.groups.map(group).joined())\
            \(namesParts ? layout.arrows.map(near).joined() : "")\
            \(layout.arrows.map(arrow).joined())\
            \(layout.boxes.map(box).joined())\
            \(layout.drawings.map(drawn).joined())\(tools == nil ? "" : "</g>")</svg>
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
            \(tools == nil ? "" : BoardTools.rules(style))
            """
    }

    /// The rules for every drawing inside an element that `place` selects.
    static func rules(_ style: BoardStyle, in place: String) -> String {
        let quiet = style.quiet.css
        let small = BoardLayout.smallSize(style.textSize)
        let colors = Board.Color.allCases.map { color in
            "\(place) .c-\(color.rawValue) .form { fill: \(style.ground(color).css) }"
        }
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
            \(place) .near.near { fill: none; stroke: transparent; stroke-width: 14; pointer-events: stroke }
            \(place) .arrow.about path { marker-end: none; stroke-dasharray: 3 4 }
            \(place) .arrow rect { fill: \(style.page.css) }
            \(place) .arrow.inside rect { fill: \(style.panel.css) }
            \(place) .form { fill: \(style.box.css); stroke: \(style.line.css); \
            stroke-width: 1.2 }
            \(place) .question .form { fill: \(style.question.css); \
            stroke: \(style.questionLine.css) }
            \(place) .note .form { fill: \(style.note.css); stroke: none }
            \(colors.joined(separator: "\n"))
            \(place) .text .form { fill: transparent; stroke: none }
            \(place) .text text { font: \(short(BoardForm(.text).textSize(style.textSize)))px \
            "\(style.headingFont)", -apple-system, system-ui, sans-serif }
            \(place) .drawn path { fill: none; stroke: \(style.pen.css); stroke-width: 2.4; \
            stroke-linecap: round; stroke-linejoin: round }
            """
    }

    // The pieces. Each says which part it is, so it can be pressed, and has its
    // words whole, so they can be typed anew: they are drawn line by line.

    private func named(_ part: String, _ ref: BoardRef, _ words: String) -> String {
        guard namesParts else { return "" }
        return named(part, ref) + " data-words=\"\(Self.escaped(words))\""
    }

    /// `data-part` is for the comments, and `data-ref` for a change by hand.
    /// What isn't saved yet is no part, and can't have a comment.
    private func named(_ part: String, _ ref: BoardRef) -> String {
        let saved =
            part.hasPrefix(Board.unsaved) ? "" : " data-part=\"\(Self.escaped(part))\""
        return saved + " data-ref=\"\(Self.escaped(ref.text))\""
    }

    private func group(_ placed: BoardLayout.PlacedGroup) -> String {
        """
        <g class="group"\(named(placed.group.part, .group(placed.group.part), placed.group.name))>\
        \(Self.rect(placed.rect, round: style.corners * 1.5))\
        <text x="\(Self.short(placed.name.left))" y="\(Self.short(placed.name.bottom - 5))">\
        \(Self.escaped(placed.group.name))</text></g>
        """
    }

    private func box(_ placed: BoardLayout.PlacedBox) -> String {
        let box = placed.box
        let color = box.color.map { " c-\($0.rawValue)" } ?? ""
        let group = box.group.map { " data-group=\"\(Self.escaped($0))\"" } ?? ""
        let place = [
            placed.rect.left, placed.rect.top, placed.rect.width, placed.rect.height,
        ].map(Self.short).joined(separator: " ")
        // The script needs the place of a box whatever its form.
        let forScript = tools == nil ? "" : " data-place=\"\(place)\"\(group)"
        return """
            <g class="box \(box.shape.rawValue)\(color)"\(named(box.part, .box(box.key), box.text))\
            \(forScript)>\(form(of: placed))\(lines(placed.lines, in: placed.rect, placed.text))</g>
            """
    }

    /// The outline of a box.
    private func form(of placed: BoardLayout.PlacedBox) -> String {
        let rect = placed.rect
        let middle = rect.middle
        switch placed.box.shape {
        case .oval:
            return """
                <ellipse class="form" cx="\(Self.short(middle.x))" cy="\(Self.short(middle.y))" \
                rx="\(Self.short(rect.width / 2))" ry="\(Self.short(rect.height / 2))"/>
                """
        case .diamond:
            let corners = [
                BoardPoint(x: middle.x, y: rect.top), BoardPoint(x: rect.right, y: middle.y),
                BoardPoint(x: middle.x, y: rect.bottom), BoardPoint(x: rect.left, y: middle.y),
            ].map { "\(Self.short($0.x)) \(Self.short($0.y))" }
            return "<path class=\"form\" d=\"M\(corners.joined(separator: "L"))Z\"/>"
        case .question: return Self.rect(rect, round: rect.height / 2, "form")
        case .box, .note, .text: return Self.rect(rect, round: style.corners, "form")
        }
    }

    private func drawn(_ drawing: Board.Drawing) -> String {
        let shift = drawing.shift
        let path = Self.path(drawing.points.map { $0 + shift })
        let place = "data-shift=\"\(Self.short(shift.x)) \(Self.short(shift.y))\""
        // As with an arrow, a wider line that nobody sees takes the presses.
        let near = tools == nil ? "" : "<path class=\"near\" d=\"\(path)\"/>"
        return """
            <g class="drawn"\(named(drawing.part, .drawing(drawing.part))) \(place) role="img" \
            aria-label="\(Self.escaped(BoardWords.drawing.text))">\(near)<path d="\(path)"/></g>
            """
    }

    /// The line of an arrow is thin. A wider one that nobody sees takes the
    /// presses beside it. All of these lie under every arrow, so that none
    /// takes a press on another's words.
    private func near(_ placed: BoardLayout.PlacedArrow) -> String {
        """
        <path class="near"\(named(placed.arrow.part, placed.arrow.ref)) \
        aria-label="\(Self.escaped(name(of: placed)))" aria-hidden="true" d="\(Self.path(placed.points))"/>
        """
    }

    /// What an arrow says, or the boxes it joins when it says nothing.
    private func name(of placed: BoardLayout.PlacedArrow) -> String {
        placed.lines.isEmpty ? joins(placed) : placed.lines.joined(separator: " ")
    }

    private func joins(_ placed: BoardLayout.PlacedArrow) -> String {
        layout.ends(of: placed).compactMap { $0?.box.text }
            .map { $0.isEmpty ? BoardWords.box.text : $0 }.joined(separator: " → ")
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
            \(named(placed.arrow.part, placed.arrow.ref, placed.arrow.text)) \
            data-from="\(Self.escaped(BoardRef.box(placed.arrow.from).text))" \
            data-to="\(Self.escaped(BoardRef.box(placed.arrow.to).text))" role="img" aria-label="\(label)">\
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

    private static func rect(_ rect: BoardRect, round: Double, _ name: String = "") -> String {
        """
        <rect\(name.isEmpty ? "" : " class=\"\(name)\"") x="\(short(rect.left))" y="\(short(rect.top))" width="\(short(rect.width))" \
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
