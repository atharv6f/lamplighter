// A fenced block of code in a reply: its lines, the language its fence
// names, and how much of a long block shows before the owner asks for the
// rest. A long block folds so that one reply's log does not push the rest
// of the chat out of sight.

import LinkRecords

/// A fenced block of code.
public struct CodeBlock: Sendable, Equatable {
    /// The language as the app names it, such as "Python", or nil when the
    /// fence names none.
    public let language: String?
    /// The lines, each as the reply wrote it.
    public let lines: [[TextPiece]]

    /// A block of lines in a language.
    public init(language: String?, lines: [[TextPiece]]) {
        self.language = language
        self.lines = lines
    }

    /// How many lines show while the block is folded, or nil when it shows
    /// whole: a block past 24 lines folds to its first 16.
    public var foldedCount: Int? {
        lines.count > 24 ? 16 : nil
    }

    /// Whether the block is a diagram's code, which the app draws as the
    /// diagram.
    public var isDiagram: Bool {
        language == "Mermaid"
    }

    /// Whether the diagram may be drawn: only when every character of its
    /// code shows as itself. A drawing would leave a hidden character out,
    /// or read its spelled-out name as part of the diagram.
    public var isDrawable: Bool {
        isDiagram
            && lines.allSatisfy { line in
                line.allSatisfy { piece in
                    if case .shown = piece { return true }
                    return false
                }
            }
    }

    /// The block as text, for its Copy: its lines one under another, and an
    /// unseen character spelled out as its name in brackets.
    public var text: String {
        lines.map(plainText(ofPieces:)).joined(separator: "\n")
    }
}

/// The language a fence's first word names, by the name the app shows: a
/// known short form by its full name, as "py" by "Python", and any other
/// word of the characters a language's name is written in as written. Nil
/// when there is no such word.
func codeLanguage(_ info: ArraySlice<TextUnit>) -> String? {
    var word = String.UnicodeScalarView()
    for unit in info.drop(while: { $0 == .scalar(" ") }) {
        // An unseen character is never part of a name.
        guard case .scalar(let scalar) = unit else { return nil }
        if scalar == " " { break }
        guard languageCharacters.contains(scalar), word.count < 24 else { return nil }
        word.append(scalar)
    }
    guard !word.isEmpty else { return nil }
    let written = String(word)
    return languageNames[written.lowercased()] ?? written
}

/// The characters a language's name is written in, as in "c++" or
/// "objective-c".
private let languageCharacters = Set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+#-._".unicodeScalars)

/// The names of the languages a reply most often holds, by the words a fence
/// writes them with.
private let languageNames: [String: String] = [
    "bash": "Shell", "c": "C", "c#": "C#", "c++": "C++", "cpp": "C++", "cs": "C#",
    "csharp": "C#", "css": "CSS", "diff": "Diff", "go": "Go", "golang": "Go", "html": "HTML",
    "java": "Java", "javascript": "JavaScript", "js": "JavaScript", "json": "JSON",
    "kotlin": "Kotlin", "kt": "Kotlin", "markdown": "Markdown", "md": "Markdown",
    "mermaid": "Mermaid",
    "patch": "Diff", "plaintext": "Text", "py": "Python", "python": "Python", "rb": "Ruby",
    "rs": "Rust", "ruby": "Ruby", "rust": "Rust", "sh": "Shell", "shell": "Shell",
    "sql": "SQL", "swift": "Swift", "text": "Text", "toml": "TOML", "ts": "TypeScript",
    "txt": "Text", "typescript": "TypeScript", "xml": "XML", "yaml": "YAML", "yml": "YAML",
    "zsh": "Shell",
]
