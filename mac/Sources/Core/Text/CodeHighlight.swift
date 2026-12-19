// What the code highlighter's grammars make of a code block, read into this
// app's own kinds of code. The highlighter gives its result as HTML: the
// code's characters, escaped, inside spans whose classes name what each
// part is. Only that shape is read. Anything else in it means the result is
// not the code, and the block stays plain.

/// What a part of a line of code is, for its colour.
public enum CodeKind: Sendable, Equatable {
    case keyword, title, type, string, number, comment, addition, deletion
}

/// A run of a code block's characters, and what they are, or nil for
/// characters drawn in the code's own colour.
public struct CodeRun: Sendable, Equatable {
    /// The characters.
    public let text: String
    /// What they are, or nil for the code's own colour.
    public let kind: CodeKind?

    /// Characters of a kind.
    public init(_ text: String, _ kind: CodeKind?) {
        self.text = text
        self.kind = kind
    }
}

/// The grammar that colours a language the app names, by the highlighter's
/// own name for it, or nil when the block stays plain: a language without
/// a grammar the app carries, and plain text.
public func codeGrammar(of language: String) -> String? {
    grammars[language]
}

/// The grammars of the languages `codeLanguage` names, by that name.
private let grammars: [String: String] = [
    "C": "c", "C#": "csharp", "C++": "cpp", "CSS": "css", "Diff": "diff", "Go": "go",
    "HTML": "xml", "Java": "java", "JavaScript": "javascript", "JSON": "json",
    "Kotlin": "kotlin", "Markdown": "markdown", "Python": "python", "Ruby": "ruby",
    "Rust": "rust", "Shell": "bash", "SQL": "sql", "Swift": "swift", "TOML": "ini",
    "TypeScript": "typescript", "XML": "xml", "YAML": "yaml",
]

/// The highlighter's HTML as runs of characters, each with its kind: an
/// inner span's kind where it has one, else the kind of the span around it.
/// Nil when the HTML holds anything but spans and the escapes the
/// highlighter writes.
public func codeRuns(ofHighlighted html: String) -> [CodeRun]? {
    var reader = HighlightReader(html)
    return reader.read()
}

private struct HighlightReader {
    private var rest: Substring
    /// The kind of each open span, inner last.
    private var open: [CodeKind?] = []
    private var runs: [CodeRun] = []
    private var text = ""

    init(_ html: String) {
        rest = html[...]
    }

    mutating func read() -> [CodeRun]? {
        while let next = rest.first {
            if next == "<" {
                guard readTag() else { return nil }
            } else if next == "&" {
                guard let character = readEscape() else { return nil }
                text.append(character)
            } else {
                text.append(next)
                rest.removeFirst()
            }
        }
        endRun()
        return open.isEmpty ? runs : nil
    }

    /// An opening span with its class, or a closing one.
    private mutating func readTag() -> Bool {
        let opening = "<span class=\""
        if rest.hasPrefix(opening) {
            let afterOpening = rest.dropFirst(opening.count)
            guard let end = afterOpening.range(of: "\">") else { return false }
            endRun()
            open.append(kind(ofClass: afterOpening[..<end.lowerBound]) ?? open.last ?? nil)
            rest = afterOpening[end.upperBound...]
            return true
        }
        guard rest.hasPrefix("</span>"), !open.isEmpty else { return false }
        endRun()
        open.removeLast()
        rest = rest.dropFirst("</span>".count)
        return true
    }

    /// One of the escapes the highlighter writes for characters HTML gives a
    /// meaning to.
    private mutating func readEscape() -> Character? {
        for (escape, character) in escapes where rest.hasPrefix(escape) {
            rest = rest.dropFirst(escape.count)
            return character
        }
        return nil
    }

    private mutating func endRun() {
        guard !text.isEmpty else { return }
        runs.append(CodeRun(text, open.last ?? nil))
        text = ""
    }
}

private let escapes: [(String, Character)] = [
    ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", "\""), ("&#x27;", "'"),
]

/// The kind a span's class names, by its first word, such as `hljs-title`
/// of `hljs-title function_`. Nil for a part drawn in the code's own colour.
private func kind(ofClass names: Substring) -> CodeKind? {
    guard let first = names.split(separator: " ").first, first.hasPrefix("hljs-") else {
        return nil
    }
    return kinds[String(first.dropFirst("hljs-".count))]
}

/// The highlighter's classes that are given a colour.
private let kinds: [String: CodeKind] = [
    "keyword": .keyword, "literal": .keyword, "meta": .keyword, "name": .keyword,
    "selector-tag": .keyword, "doctag": .keyword,
    "title": .title, "section": .title, "attr": .title, "attribute": .title,
    "property": .title, "selector-class": .title, "selector-id": .title,
    "type": .type, "built_in": .type, "class": .type,
    "string": .string, "regexp": .string, "symbol": .string, "char": .string,
    "number": .number,
    "comment": .comment, "quote": .comment,
    "addition": .addition, "deletion": .deletion,
]
