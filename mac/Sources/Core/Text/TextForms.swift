// The formatted form of one text Lamplighter wrote, worked out once. A short
// text is parsed at once, so its first frame is already formatted and a
// picture of it never depends on timing. A longer one is parsed off the main
// actor the first time it is drawn, and drawn plain until then. A text the
// parser leaves plain (not the model's words, or too long) stays plain.

import LinkRecords
import Observation

/// The parsed form of one text, parsed again when its words change.
@MainActor @Observable public final class TextForms {
    /// The text parsed off the main actor, with its blocks.
    private var parsed: Parsed?
    /// The text parsed while it was drawn. Not watched: storing it must not
    /// ask for the text to be drawn again.
    @ObservationIgnored private var parsedAtOnce: Parsed?

    /// The longest text, in characters, parsed on the main actor. The parser
    /// reads each character a few times, so this many take well under a
    /// frame.
    nonisolated public static let longestParsedAtOnce = 4_096

    /// Holds no text yet.
    public init() {}

    /// The text's blocks, or nil while it is drawn plain: a long text not
    /// yet parsed, or one the parser left plain. A short text is parsed
    /// here, the first time it is asked for.
    public func blocks(of text: MarkedText) -> [TextBlock]? {
        if let done = parsed, done.text == text { return done.blocks }
        if let done = parsedAtOnce, done.text == text { return done.blocks }
        guard Self.isShort(text) else { return nil }
        let blocks = formattedReply(text)
        parsedAtOnce = Parsed(text: text, blocks: blocks)
        return blocks
    }

    /// Parses a long text, unless it is parsed already. The work runs off
    /// the main actor, so a long text never holds up the window. A short
    /// one needs nothing here.
    public func parse(_ text: MarkedText) async {
        if Self.isShort(text) { return }
        if let done = parsed, done.text == text { return }
        let blocks = await Task.detached { formattedReply(text) }.value
        parsed = Parsed(text: text, blocks: blocks)
    }

    /// Whether the text is short enough to parse while it is drawn.
    private static func isShort(_ text: MarkedText) -> Bool {
        text.text.unicodeScalars.count <= longestParsedAtOnce
    }
}

/// One text's parsed form.
private struct Parsed {
    let text: MarkedText
    let blocks: [TextBlock]?
}
