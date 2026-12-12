// The formatted form of each reply an open chat draws, worked out once, off
// the main actor, the first time its row is drawn. Until it is in, the row is
// drawn plain. A reply the parser leaves plain (not the model's words, or too
// long) stays plain.

import LinkRecords
import Observation

/// The parsed replies of one open chat.
@MainActor @Observable public final class ReplyForms {
    /// Each reply parsed, with the text it was parsed from: a reply drawn
    /// again under the same id with other words is parsed again.
    private var parsed: [ItemId: Parsed] = [:]

    /// Holds no reply yet.
    public init() {}

    /// The reply's blocks, or nil while it is drawn plain: not yet parsed,
    /// or left plain by the parser.
    public func blocks(of reply: ReplyRow) -> [TextBlock]? {
        guard let done = parsed[reply.id], done.text == reply.text else { return nil }
        return done.blocks
    }

    /// Parses the reply, unless it is parsed already. The work runs off the
    /// main actor, so a long reply never holds up the window.
    public func parse(_ reply: ReplyRow) async {
        if let done = parsed[reply.id], done.text == reply.text { return }
        let text = reply.text
        let blocks = await Task.detached { formattedReply(text) }.value
        parsed[reply.id] = Parsed(text: text, blocks: blocks)
    }
}

/// One reply's parsed form.
private struct Parsed {
    let text: MarkedText
    let blocks: [TextBlock]?
}
