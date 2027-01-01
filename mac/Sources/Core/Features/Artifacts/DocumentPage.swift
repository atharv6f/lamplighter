// The text of a document's page: its headings, paragraphs, lists, tables,
// charts and diagrams. Every part carries its id in `data-part`.

import LinkRecords

/// The text of a document's page.
public enum DocumentPage {
    /// The whole page.
    public static func text(of parts: [ArtifactPart], look: ArtifactLook, version: Int) -> String {
        page(content(of: parts, look: look), look: look, version: version)
    }

    /// The whole page as it is printed. A picture stands in one block with the
    /// headings right above it, so that both come on the same sheet. `tab` is
    /// the name of its tab, when other tabs are printed with it.
    public static func paper(
        of parts: [ArtifactPart], look: ArtifactLook, version: Int, tab: String? = nil
    ) -> String {
        var text = tab.map { "<p class=\"tab\">\(escaped($0))</p>" } ?? ""
        var plain: [ArtifactPart] = []
        for part in parts {
            guard ["chart", "diagram"].contains(part.kind) else {
                plain.append(part)
                continue
            }
            let headings = Array(plain.reversed().prefix { $0.kind == "heading" }.reversed())
            text += content(of: Array(plain.dropLast(headings.count)), look: look)
            text += "<section>\(content(of: headings + [part], look: look))</section>"
            plain = []
        }
        text += content(of: plain, look: look)
        return page(text, look: look, version: version)
    }

    private static func page(_ content: String, look: ArtifactLook, version: Int) -> String {
        "<title></title>" + LookScript.element(DocumentStyle.text(look))
            + "<main data-version=\"\(version)\">\(content)</main>"
    }

    /// What stands in the page, to put into it when the document has changed.
    public static func content(of parts: [ArtifactPart], look: ArtifactLook) -> String {
        var text = ""
        var lists: [String] = []
        for (at, part) in parts.enumerated() {
            let isItem = part.kind == "item"
            // An item stays open until the next one, which may stand under it.
            let depth = isItem ? min(part.count("depth") ?? 0, lists.count) : -1
            while lists.count > depth + 1 { text += "</li></\(lists.removeLast())>" }
            guard isItem else {
                text +=
                    part.kind == "diagram"
                    ? DocumentDiagram.text(of: part, look: look)
                    : block(part, isTitle: isTitle(at, of: parts))
                continue
            }
            let tag = part.word("mark") == "number" ? "ol" : "ul"
            if lists.count == depth + 1, lists[depth] == tag, part.count("start") == nil {
                text += "</li>"
            } else {
                if lists.count == depth + 1 { text += "</li></\(lists.removeLast())>" }
                let start = part.count("start").map { " start=\"\($0)\"" } ?? ""
                text += "<\(tag)\(start)>"
                lists.append(tag)
            }
            text += item(part)
        }
        while let tag = lists.popLast() { text += "</li></\(tag)>" }
        return text
    }

    /// The first heading, when it is the only one of the highest level.
    private static func isTitle(_ at: Int, of parts: [ArtifactPart]) -> Bool {
        let headings = parts.indices.filter { parts[$0].kind == "heading" }
        let tops = headings.filter { parts[$0].count("level") == 1 }
        return headings.first == at && tops == [at]
    }

    private static func item(_ part: ArtifactPart) -> String {
        let id = "data-item=\"\(escaped(part.id))\""
        guard part.word("mark") == "box" else {
            return "<li \(id)><span \(named(part))>\(words(part.body["runs"]))</span>"
        }
        let done = part.body["done"] == .bool(true)
        return
            "<li class=\"box\" \(id)><button class=\"tick\" contenteditable=\"false\" role=\"checkbox\" "
            + "aria-checked=\"\(done)\" "
            + "aria-label=\"\(escaped(plain(part.body["runs"])))\"></button>"
            + "<span \(named(part))>\(words(part.body["runs"]))</span>"
    }

    private static func block(_ part: ArtifactPart, isTitle: Bool) -> String {
        switch part.kind {
        case "heading":
            let level = min(max(part.count("level") ?? 1, 1), 4)
            let mark = isTitle ? " class=\"title\"" : ""
            return "<h\(level)\(mark) \(named(part))>\(words(part.body["runs"]))</h\(level)>"
        case "paragraph": return "<p \(named(part))>\(words(part.body["runs"]))</p>"
        case "note":
            return "<p class=\"note\" \(named(part))>\(words(part.body["runs"]))</p>"
        case "quote":
            return "<blockquote \(named(part))>\(words(part.body["runs"]))</blockquote>"
        case "code":
            return "<pre \(named(part))><code>\(escaped(part.text("text") ?? ""))</code></pre>"
        case "rule": return "<hr contenteditable=\"false\" \(named(part))>"
        case "table": return table(part)
        case "chart": return DocumentChart.text(of: part)
        // A kind a later version of the service made. The rest is still shown.
        default: return ""
        }
    }

    private static func table(_ part: ArtifactPart) -> String {
        let sides = part.settings["align"]?.items.map { $0.string ?? "" } ?? []
        func line(_ cells: [Json], _ tag: String, _ row: Int) -> String {
            let made = cells.enumerated().map { at, cell in
                let side = at < sides.count ? sides[at] : ""
                let kept = ["left", "right", "center"].contains(side) ? " class=\"\(side)\"" : ""
                return "<\(tag)\(kept) data-cell=\"\(row).\(at)\">\(words(cell))</\(tag)>"
            }
            return "<tr>\(made.joined())</tr>"
        }
        let names = line(part.body["columns"]?.items ?? [], "th", 0)
        let rows = (part.body["rows"]?.items ?? []).enumerated()
            .map { line($1.items, "td", $0 + 1) }
        return "<div class=\"wide\"><table \(named(part))><thead>\(names)</thead>"
            + "<tbody>\(rows.joined())</tbody></table></div>"
    }

    static func named(_ part: ArtifactPart) -> String { "data-part=\"\(escaped(part.id))\"" }

    /// The words of a part with their marks. Each run is text and its marks.
    private static func words(_ runs: Json?) -> String {
        (runs?.items ?? []).map { run in
            let fields = run.fields
            var text = escaped(fields["text"]?.string ?? "")
                .split(separator: "\n", omittingEmptySubsequences: false)
                .joined(separator: "<br>")
            for (mark, tag) in [
                ("code", "code"), ("strike", "s"), ("italic", "em"), ("bold", "strong"),
            ] where fields[mark] == .bool(true) {
                text = "<\(tag)>\(text)</\(tag)>"
            }
            if let address = fields["link"]?.string, isWebOrMail(address) {
                text = "<a href=\"\(escaped(address))\">\(text)</a>"
            }
            if let number = fields["number"]?.string { text = following(number, text) }
            return text
        }.joined()
    }

    /// Words that follow a number of a sheet. The sheet says what they are, so
    /// nobody types in them, and pressing them says where they come from.
    private static func following(_ number: String, _ text: String) -> String {
        "<span class=\"number\" contenteditable=\"false\" role=\"button\" tabindex=\"0\" "
            + "data-number=\"\(escaped(number))\">\(text)</span>"
    }

    /// The service keeps no other link. It is looked at once more here, where
    /// it is written into a page.
    private static func isWebOrMail(_ address: String) -> Bool {
        let start = address.lowercased()
        return ["https://", "http://", "mailto:"].contains { start.hasPrefix($0) }
    }

    private static func plain(_ runs: Json?) -> String {
        (runs?.items ?? []).compactMap { $0.fields["text"]?.string }.joined()
    }

    static func escaped(_ text: String) -> String { SheetPage.escaped(text) }
}

extension Json {
    /// The text, or nil for any other value.
    var string: String? {
        if case .string(let text) = self { return text }
        return nil
    }

    /// The values of a list, or none for any other value.
    var items: [Json] {
        if case .array(let values) = self { return values }
        return []
    }

    /// The fields of an object, or none for any other value.
    var fields: [String: Json] {
        if case .object(let values) = self { return values }
        return [:]
    }

    /// The number, or nil for any other value.
    var number: Double? {
        switch self {
        case .int(let value): Double(value)
        case .double(let value): value
        default: nil
        }
    }
}

extension ArtifactPart {
    func text(_ name: String) -> String? { body[name]?.string }

    func word(_ name: String) -> String? { settings[name]?.string }

    func count(_ name: String) -> Int? {
        if case .int(let value) = settings[name] { return value }
        return nil
    }
}
