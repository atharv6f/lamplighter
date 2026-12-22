// The formatted form of each reply an open chat draws, worked out once, each
// as one text's forms are: a short reply at once, a long one off the main
// actor and plain until then.

import LinkRecords
import Observation

/// The parsed replies of one open chat.
@MainActor @Observable public final class ReplyForms {
    /// Each reply's forms. Not watched: adding one while a row is drawn must
    /// not ask for the row to be drawn again. A row watches its own forms.
    @ObservationIgnored private var forms: [ItemId: TextForms] = [:]

    /// Holds no reply yet.
    public init() {}

    /// The reply's blocks, or nil while it is drawn plain: a long reply not
    /// yet parsed, or one the parser left plain. A short reply is parsed
    /// here, the first time it is asked for.
    public func blocks(of reply: ReplyRow) -> [TextBlock]? {
        forms(of: reply.id).blocks(of: reply.text)
    }

    /// Parses a long reply, unless it is parsed already. A reply drawn again
    /// under the same id with other words is parsed again.
    public func parse(_ reply: ReplyRow) async {
        await forms(of: reply.id).parse(reply.text)
    }

    /// The forms of the reply with this id, made the first time it is asked.
    private func forms(of id: ItemId) -> TextForms {
        if let made = forms[id] { return made }
        let made = TextForms()
        forms[id] = made
        return made
    }
}
