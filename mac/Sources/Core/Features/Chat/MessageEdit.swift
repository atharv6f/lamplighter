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
    /// The words as they were sent, which tells the new ones.
    private let sent: String
    /// What goes with it: the message's own images and files, less those taken
    /// out.
    public private(set) var attachments: [Attachment]
    /// The chats, jobs and saved facts the message links, less those taken out.
    public private(set) var links: [DraftLink]
    /// Why the service did not take it, in its words, until the next press.
    public private(set) var refusal: MarkedText?
    /// Whether it is on its way.
    public private(set) var isSending = false

    /// What was changed since the message, which can be undone with it. Nil
    /// when nothing was.
    public let since: ChangesSince?

    /// The skill the owner had picked for the message, which goes with it
    /// again.
    public let skill: SkillName?

    /// Opens the message with its own words, images, files and skill. `linked`
    /// is what the service says of the things the chat links.
    init(_ message: MessageItem, since: ChangesSince?, linked: LinkListReturns? = nil) {
        self.message = message.id
        self.since = since
        // What the owner marked is part of what they said, and a changed message
        // presses nothing: it is all their own words then.
        let words = ((message.picked ?? []).map(\.text) + [message.text.text])
            .filter { !$0.isEmpty }.joined(separator: "\n")
        text = words
        sent = words
        let images = (message.images ?? []).map {
            Attachment(id: $0.blob.id, name: nil, kind: .image, state: .image($0))
        }
        let files = (message.files ?? []).map {
            Attachment(
                id: $0.blob.id, name: RecordText($0.name), kind: .file, state: .file($0))
        }
        attachments = images + files
        links = (message.links ?? []).map { DraftLink(sent: $0, now: linked) }
        skill = message.skill
    }

    /// The words that were not in the message before, as ranges of UTF-16 units.
    public var added: [Range<Int>] { addedWords(in: text, since: sent) }

    /// Whether it holds anything to send, and is not on its way already.
    public var canSend: Bool {
        !isSending && (!attachments.isEmpty || !links.isEmpty || text.contains { !$0.isWhitespace })
    }

    /// The owner took one out.
    public func remove(_ id: Attachment.ID) {
        attachments.removeAll { $0.id == id }
    }

    /// The owner took a link out.
    public func remove(link id: DraftLink.ID) {
        links.removeAll { $0.id == id }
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
