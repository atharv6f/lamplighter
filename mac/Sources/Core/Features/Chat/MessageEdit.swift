// A message of the owner's opened to be changed, in the place where it
// stands. Sent, it goes on from there: what came after the message becomes
// an earlier version of the chat.

import LinkRecords
import Observation

/// A message as the owner changes it.
@MainActor @Observable public final class MessageEdit {
    /// The message it will stand in for.
    public let message: ItemId
    /// Its words.
    public var text: String
    /// The images that go with it: the message's own, less those taken out.
    public private(set) var images: [AddedImage]
    /// Why the service did not take it, in its words, until the next press.
    public private(set) var refusal: MarkedText?
    /// Whether it is on its way.
    public private(set) var isSending = false

    /// What was changed since the message, which can be undone with it. Nil
    /// when nothing was.
    public let since: ChangesSince?

    /// The skill the owner had picked for the message, which goes with it
    /// again.
    let skill: SkillName?

    /// Opens the message with its own words, images and skill.
    init(_ message: MessageItem, since: ChangesSince?) {
        self.message = message.id
        self.since = since
        text = message.text.text
        images = (message.images ?? []).map {
            AddedImage(id: $0.blob.id, name: nil, state: .ready($0))
        }
        skill = message.skill
    }

    /// Whether it holds anything to send, and is not on its way already.
    public var canSend: Bool {
        !isSending && (!images.isEmpty || text.contains { !$0.isWhitespace })
    }

    /// The owner took an image out.
    public func remove(_ image: AddedImage.ID) {
        images.removeAll { $0.id == image }
    }

    /// It goes to the service.
    func isSent() {
        isSending = true
        refusal = nil
    }

    /// The service saved nothing, so it is open again with its words.
    func isBack(_ refusal: MarkedText?) {
        isSending = false
        self.refusal = refusal
    }
}
