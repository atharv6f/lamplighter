// What the owner typed in one chat and has not sent. A chat's page goes
// when the owner opens another, and what they were writing must not go with
// it, so the source's act runner holds it for the next time the chat opens.
// It is held in memory only.

import LinkRecords
import Observation

/// A message the owner has not sent.
@MainActor @Observable final class ChatDraft {
    /// Its words.
    var text: String
    /// The skill the owner picked for it.
    var skill: SkillName?
    /// The images and files added to it. Nil where no act can go.
    let attachments: Attachments?

    init(text: String, attachments: Attachments?) {
        self.text = text
        self.attachments = attachments
    }

    /// Whether the owner wrote or added anything.
    var isWritten: Bool {
        attachments?.all.isEmpty == false || text.contains { !$0.isWhitespace }
    }
}
