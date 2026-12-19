// The formatted form of each reply an open chat draws, worked out once. A
// short reply is parsed at once, so its first frame is already formatted and
// a picture of it never depends on timing. A longer one is parsed off the
// main actor the first time its row is drawn, and drawn plain until then. A
// reply the parser leaves plain (not the model's words, or too long) stays
// plain.

import LinkRecords
import Observation

/// The parsed replies of one open chat.
@MainActor @Observable public final class ReplyForms {
    /// Each reply parsed, with the text it was parsed from: a reply drawn
    /// again under the same id with other words is parsed again.
    private var parsed: [ItemId: Parsed] = [:]
    /// Short replies parsed while their row was drawn. Not watched: storing
    /// one must not ask for the row to be drawn again.
    @ObservationIgnored private var parsedAtOnce: [ItemId: Parsed] = [:]

    /// The longest reply, in characters, parsed on the main actor. The
    /// parser reads each character a few times, so this many take well
    /// under a frame.
    nonisolated public static let longestParsedAtOnce = 4_096

    /// Holds no reply yet.
    public init() {}

    /// The reply's blocks, or nil while it is drawn plain: a long reply not
    /// yet parsed, or one the parser left plain. A short reply is parsed
    /// here, the first time it is asked for.
    public func blocks(of reply: ReplyRow) -> [TextBlock]? {
        if let done = parsed[reply.id], done.text == reply.text { return done.blocks }
        if let done = parsedAtOnce[reply.id], done.text == reply.text { return done.blocks }
        guard Self.isShort(reply.text) else { return nil }
        let blocks = formattedReply(reply.text)
        parsedAtOnce[reply.id] = Parsed(text: reply.text, blocks: blocks)
        return blocks
    }

    /// Parses a long reply, unless it is parsed already. The work runs off
    /// the main actor, so a long reply never holds up the window. A short
    /// one needs nothing here.
    public func parse(_ reply: ReplyRow) async {
        if Self.isShort(reply.text) { return }
        if let done = parsed[reply.id], done.text == reply.text { return }
        let text = reply.text
        let blocks = await Task.detached { formattedReply(text) }.value
        parsed[reply.id] = Parsed(text: text, blocks: blocks)
    }

    /// Whether the reply is short enough to parse while its row is drawn.
    private static func isShort(_ text: MarkedText) -> Bool {
        text.text.unicodeScalars.count <= longestParsedAtOnce
    }
}

/// One reply's parsed form.
private struct Parsed {
    let text: MarkedText
    let blocks: [TextBlock]?
}
