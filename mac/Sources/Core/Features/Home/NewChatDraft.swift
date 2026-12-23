// The first message of a new chat before it is sent, with what the owner
// chose for the chat. The home page goes when the owner opens another, and
// is made anew when they come back, so the source's act runner holds this
// for it. What was chosen stays with the words: a message written for a
// private chat must not come back with the switch off. It is held in memory
// only.

import LinkRecords
import Observation

/// A first message the owner has not sent.
@MainActor @Observable public final class NewChatDraft {
    var text = ""
    var isPrivate = false
    var model: String?
    var mode: PermissionMode?
    var skill: SkillName?
    var repos: [String] = []
    /// Whether it is on its way to the service. A home page opened
    /// meanwhile shows it too, and must not send it a second time.
    var isGoing = false
    /// Nil where no act can go.
    let images: AddedImages?

    init(images: AddedImages?) {
        self.images = images
    }

    /// Whether the owner wrote or added anything.
    var isWritten: Bool {
        images?.images.isEmpty == false || text.contains { !$0.isWhitespace }
    }

    /// Goes back to a new chat with nothing written and nothing chosen.
    func empty() {
        text = ""
        _ = images?.take()
        isPrivate = false
        model = nil
        mode = nil
        skill = nil
        repos = []
    }
}
