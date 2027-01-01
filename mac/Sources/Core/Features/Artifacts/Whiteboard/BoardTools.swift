// The tools on a whiteboard that can be changed: the page the app's script
// works on, with a button for each thing you can do.

import Words

/// What a whiteboard that can be changed has besides its drawing.
struct BoardTools: Equatable, Sendable {
    /// Whether there is something to undo, and to do again.
    var canUndo = false
    var canRedo = false
    /// What the page marks when it draws this.
    var picked: [BoardRef] = []

    /// The buttons. `data-do` says what a button does, and `data-tool` which
    /// tool it takes in hand. The script reads both.
    func html(isEmpty: Bool) -> String {
        """
        <p id="empty"\(isEmpty ? "" : " hidden") data-words="\(BoardWords.words.html)">\(BoardWords.empty.html)</p>\
        \(rail)\(shapes)\(foot)\(bar)
        """
    }

    private var rail: String {
        let tools: [(String, AppWords, String)] = [
            ("pick", BoardWords.select, Icon.pick), ("note", BoardWords.note, Icon.note),
            ("shape", BoardWords.shape, Icon.box), ("arrow", BoardWords.arrow, Icon.arrow),
            ("text", BoardWords.text, Icon.text), ("pen", BoardWords.draw, Icon.pen),
        ]
        let buttons = tools.map { name, words, icon in
            Self.button("data-tool=\"\(name)\" aria-pressed=\"\(name == "pick")\"", words, icon)
        }
        return """
            <div id="rail" class="tools" role="toolbar" aria-label="\(BoardWords.tools.html)">\
            \(buttons.joined())</div>
            """
    }

    /// The forms the tool "Shape" can draw.
    private var shapes: String {
        let shapes: [(Board.Shape, AppWords, String)] = [
            (.box, BoardWords.box, Icon.box), (.oval, BoardWords.oval, Icon.oval),
            (.diamond, BoardWords.diamond, Icon.diamond),
        ]
        let buttons = shapes.map { shape, words, icon in
            Self.button("data-shape=\"\(shape.rawValue)\"", words, icon)
        }
        return "<div id=\"shapes\" class=\"tools\" hidden>\(buttons.joined())</div>"
    }

    private var foot: String {
        """
        <div id="foot" class="tools"><button type="button" data-do="tidy">\
        \(BoardWords.tidyUp.html)</button><i></i>\
        \(Self.button("data-do=\"undo\"\(canUndo ? "" : " disabled")", BoardWords.undo, Icon.undo))\
        \(Self.button("data-do=\"redo\"\(canRedo ? "" : " disabled")", BoardWords.redo, Icon.redo))\
        <i></i><button type="button" data-zoom="out" aria-label="\(BoardWords.zoomOut.html)">−</button>\
        <button type="button" data-zoom="all" title="\(BoardWords.showAll.html)">100%</button>\
        <button type="button" data-zoom="in" aria-label="\(BoardWords.zoomIn.html)">+</button></div>
        """
    }

    /// The bar over what is picked. The script shows of it what fits that.
    private var bar: String {
        let colors = Board.Color.allCases.map { color in
            """
            <button type="button" data-color="\(color.rawValue)" title="\(BoardWords.color(color).html)" \
            aria-label="\(BoardWords.color(color).html)"><b class="c-\(color.rawValue)"></b></button>
            """
        }
        func words(_ name: String, _ words: AppWords) -> String {
            "<button type=\"button\" data-do=\"\(name)\">\(words.html)</button>"
        }
        return """
            <div id="bar" class="tools" role="toolbar" hidden>\
            <span data-for="boxes">\(colors.joined())<i></i></span>\
            <span data-for="several">\(words("line", BoardWords.lineUp))\
            \(words("group", BoardWords.group))</span>\
            <span data-for="grouped">\(words("ungroup", BoardWords.ungroup))</span>\
            <span data-for="copies">\
            \(Self.button("data-do=\"copy\"", BoardWords.duplicate, Icon.copy))</span>\
            \(Self.button("data-do=\"remove\"", BoardWords.delete, Icon.delete))</div>
            """
    }

    private static func button(_ does: String, _ words: AppWords, _ icon: String) -> String {
        """
        <button type="button" \(does) aria-label="\(words.html)" title="\(words.html)">\
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="\(icon)"/></svg></button>
        """
    }

    /// The lines of each icon.
    private enum Icon {
        static let pick = "M5 3l6 17 2.5-7L20 10.5z"
        static let note = "M5 4h14v10l-5 6H5zM19 14h-5v6"
        static let box =
            "M6.5 5.5h11A2.5 2.5 0 0 1 20 8v8a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 16V8a2.5 2.5 0 0 1 2.5-2.5z"
        static let oval = "M12 5c5 0 9 3 9 7s-4 7-9 7-9-3-9-7 4-7 9-7z"
        static let diamond = "M12 3l9 9-9 9-9-9z"
        static let arrow = "M5 19L19 5M10 5h9v9"
        static let text = "M5 7V5h14v2M12 5v14M9 19h6"
        static let pen = "M4 20l1-4L16.5 4.5l3 3L8 19zM14 7l3 3"
        static let undo = "M8.5 5l-4 4 4 4M4.5 9h9a5.5 5.5 0 0 1 0 11H9"
        static let redo = "M15.5 5l4 4-4 4M19.5 9h-9a5.5 5.5 0 0 0 0 11H15"
        static let copy =
            "M10.5 7.5h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2zM5.5 16.500a1.5 1.5 0 0 1-1-1.400V6A2.5 2.5 0 0 1 7 3.500h7.200a1.5 1.5 0 0 1 1.4 1"
        static let delete = "M4.5 7h15M9 7V4.5h6V7M6.3 7l.9 12.500h9.600L17.7 7"
    }

    /// How the page looks round the drawing. The tools are the app's own, so
    /// they have its colors and not those of the board's look.
    static func rules(_ style: BoardStyle) -> String {
        """
        html, body, .editor { height: 100%; overflow: hidden }
        .editor { position: relative; padding: 0; user-select: none; -webkit-user-select: none }
        .editor #board { width: 100% !important; height: 100%; max-width: none; overflow: hidden; \
        background-image: radial-gradient(\(style.page.mixed(with: style.text, 0.16).css) 1px, transparent 1.2px) }
        .editor .box, .editor .drawn { cursor: grab }
        .editor.draws #board, .editor.draws #board * { cursor: crosshair }
        .editor .typed text { visibility: hidden }
        .editor :is(.arrow, .drawn).picked path:not(.near) { stroke: #3f6672; stroke-width: 2.4 }
        #over { fill: none; stroke: #3f6672; pointer-events: none }
        #over .mark { stroke-width: 1.5 }
        #over .area { fill: rgb(63 102 114 / .08); stroke-width: 1 }
        #over .line { stroke-width: 2.4; stroke-linecap: round; stroke-linejoin: round }
        #over [data-dot], #over [data-size] { fill: #fff; stroke-width: 2; pointer-events: all }
        #over [data-dot] { cursor: crosshair }
        #over [data-size] { cursor: nwse-resize }
        .tools { position: absolute; display: flex; align-items: center; gap: 2px; padding: 5px; \
        border-radius: 14px; background: #fff; color: #46494b; font: 13.5px -apple-system, system-ui, \
        sans-serif; box-shadow: 0 0 0 1px rgb(43 45 46 / .08), 0 12px 34px -14px rgb(43 45 46 / .3) }
        .tools[hidden], .tools [hidden], #empty[hidden] { display: none }
        .tools span { display: contents }
        .tools button { display: inline-flex; align-items: center; justify-content: center; \
        height: 34px; min-width: 34px; padding: 0 8px; border: 0; border-radius: 10px; \
        background: none; color: inherit; font: inherit; white-space: nowrap }
        .tools button:hover { background: #f4f2ee }
        .tools button:disabled { color: #b9b7b1; background: none }
        .tools button[aria-pressed=true] { background: #dfe9eb; color: #2f5561 }
        .tools i { width: 1px; height: 20px; margin: 0 3px; background: #e9e6e0 }
        .tools b { width: 18px; height: 18px; border-radius: 9px; \
        box-shadow: inset 0 0 0 1px rgb(43 45 46 / .18) }
        \(Board.Color.allCases.map { ".tools .c-\($0.rawValue) { background: \(style.ground($0).css) }" }.joined(separator: "\n"))
        .tools svg { width: 18px; height: 18px; fill: none; stroke: currentColor; \
        stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round }
        #rail { left: 16px; top: 50%; transform: translateY(-50%); flex-direction: column }
        #rail button { width: 40px; height: 40px }
        #shapes { left: 76px; top: 50%; transform: translateY(-50%) }
        #foot { right: 16px; bottom: 16px }
        #foot [data-zoom=all] { min-width: 54px; font-variant-numeric: tabular-nums }
        #empty { position: absolute; left: 0; right: 0; top: 46%; margin: 0; text-align: center; \
        color: \(style.quiet.css); font: 15px -apple-system, system-ui, sans-serif; pointer-events: none }
        """
    }
}

extension AppWords {
    /// The words as they stand in a page.
    fileprivate var html: String { BoardDrawing.escaped(text) }
}
