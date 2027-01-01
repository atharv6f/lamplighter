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
    /// What they typed in the field at a part of an artifact.
    var comment = ""
    /// The skill the owner picked for it.
    var skill: SkillName?
    /// The images and files added to it. Nil where no act can go.
    let attachments: Attachments?
    /// The chats, jobs and saved facts linked in it.
    let links = DraftLinks()

    init(text: String, attachments: Attachments?) {
        self.text = text
        self.attachments = attachments
    }

    /// Whether the owner wrote, added or linked anything.
    var isWritten: Bool {
        attachments?.all.isEmpty == false || !links.all.isEmpty
            || (text + comment).contains { !$0.isWhitespace }
    }
}
