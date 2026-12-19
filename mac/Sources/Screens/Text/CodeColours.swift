// A reply's code coloured by what each part is, from the grammars of the
// highlight.js the app carries. It runs in the Mac's own JavaScript engine,
// in a context of its own that holds the highlighter and nothing else: it
// has no page, no network and no file to reach. The code is handed to it as
// a value and never written into a script, so no code can run as script.
// Its answer is read by the core, and any answer that is not the code's own
// characters leaves the block plain.

import AppKit
import Core
import Design
import JavaScriptCore
import SwiftUI

/// The highlighter, made the first time a block of a known language is drawn.
@MainActor final class CodeHighlighter {
    static let shared = CodeHighlighter()

    /// The highlighter's `hljs` object, or nil when it could not be loaded.
    private lazy var highlighter: JSValue? = Self.load()
    /// Runs already read, by grammar and code, so a view drawn again does not
    /// colour its code again. Emptied when it grows past its limit.
    private var kept: [KeptKey: [CodeRun]] = [:]

    private struct KeptKey: Hashable {
        let grammar: String
        let code: String
    }

    /// The runs of the code in a grammar, or nil when it stays plain.
    func runs(of code: String, grammar: String) -> [CodeRun]? {
        let key = KeptKey(grammar: grammar, code: code)
        if let runs = kept[key] { return runs }
        guard let runs = highlighted(code, grammar: grammar) else { return nil }
        if kept.count >= Self.keptLimit { kept.removeAll() }
        kept[key] = runs
        return runs
    }

    private func highlighted(_ code: String, grammar: String) -> [CodeRun]? {
        guard let highlighter, let context = highlighter.context else { return nil }
        let options: [String: Any] = ["language": grammar, "ignoreIllegals": true]
        let result = highlighter.invokeMethod("highlight", withArguments: [code, options])
        // A grammar that throws leaves its error in the context: the block
        // stays plain, and the next block starts clean.
        guard context.exception == nil, let html = result?.forProperty("value"), html.isString
        else {
            context.exception = nil
            return nil
        }
        guard let runs = codeRuns(ofHighlighted: html.toString()),
            runs.map(\.text).joined() == code
        else { return nil }
        return runs
    }

    private static func load() -> JSValue? {
        // Read by its path in the app, never by an address, which could
        // reach the network.
        guard
            let path = Bundle.module.path(
                forResource: "highlight.min", ofType: "js", inDirectory: "Highlight"),
            let bytes = FileManager.default.contents(atPath: path),
            let context = JSContext()
        else { return nil }
        context.evaluateScript(String(decoding: bytes, as: UTF8.self))
        guard context.exception == nil, let hljs = context.objectForKeyedSubscript("hljs"),
            hljs.isObject
        else { return nil }
        return hljs
    }

    /// How many coloured blocks are kept.
    private static let keptLimit = 64
}

extension NSMutableAttributedString {
    /// Colours drawn code by its grammar, where the code's runs match its
    /// characters. A mark, such as an unseen character's name, keeps its own
    /// look. A comment is set in the italic face.
    @MainActor func colourCode(grammar: String, ground: Ground) {
        guard length <= Self.colouredLength,
            let runs = CodeHighlighter.shared.runs(of: string, grammar: grammar)
        else { return }
        var start = 0
        for run in runs {
            let range = NSRange(location: start, length: (run.text as NSString).length)
            start += range.length
            guard let kind = run.kind else { continue }
            colour(range, as: kind, ground: ground)
        }
    }

    /// The most characters a block is coloured with. A longer one stays
    /// plain: colouring it would hold up the page.
    private static let colouredLength = 20_000

    private func colour(_ range: NSRange, as kind: CodeKind, ground: Ground) {
        enumerateAttribute(.copiedAs, in: range) { mark, part, _ in
            guard mark == nil else { return }
            if kind == .comment {
                replaceCharacters(in: part, with: attributedSubstring(from: part).italicized())
            }
            setColour(codeColour(kind, ground: ground), in: part)
        }
    }
}

/// The colour of a kind of code on a ground.
private func codeColour(_ kind: CodeKind, ground: Ground) -> Color {
    let night = ground == .night
    return switch kind {
    case .keyword: night ? Palette.ncodeKeyword : Palette.codeKeyword
    case .title: night ? Palette.ncodeTitle : Palette.codeTitle
    case .type: night ? Palette.ncodeType : Palette.codeType
    case .string, .addition: night ? Palette.ncodeString : Palette.codeString
    case .number: night ? Palette.ncodeNumber : Palette.codeNumber
    case .deletion: night ? Palette.ncodeRemoved : Palette.codeRemoved
    case .comment: night ? Palette.ntext2 : Palette.ink3
    }
}
