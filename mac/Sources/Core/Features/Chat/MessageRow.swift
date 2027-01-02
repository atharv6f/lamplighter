// A message the owner wrote, as the chat draws it: saved and drawn from the
// service's item, waiting in the inbox, or still on its way from this Mac.

import LinkRecords
import Words

/// A message of the owner's, as its row draws it.
public struct MessageRow: Sendable, Equatable {
    /// The row's id: the message's id once the service gave one, or the
    /// send's own number while it has none.
    public let id: String
    /// The message.
    public let text: MessageText
    /// The ready answers the owner marked, over what they typed beside them.
    public let picked: [MessageText]
    /// Its images, in order.
    public let images: [MessageImage]
    /// Its files, in order.
    public let files: [MessageFile]
    /// The chats, jobs and saved facts it links, as they were named when it was
    /// sent.
    public let links: [MessageLink]
    /// Where it is.
    public let moment: MessageMoment
    /// The skill it names, which the owner picked or its job works by.
    public let skill: SkillName?
    /// The job or the saved fact that was open where the owner typed it. Nil
    /// too for a kind of thing this app does not know.
    public let about: PageThing?
    /// The number of the send it is on its way in, until the service's
    /// record draws it.
    public let send: Int?
    /// The message it stands in for, when the owner changed one.
    var replaces: ItemId? = nil
    /// What Lamplighter asked, when the owner's message answers it.
    public internal(set) var asked: MarkedText? = nil
    /// Its versions, once the owner changed it.
    public internal(set) var versions: MessageVersions? = nil
    /// Whether the owner can change it.
    public internal(set) var canChange = false
    /// Whether the owner can take it back, to change it or to leave it out.
    /// Only one that no run has read.
    public private(set) var canTakeBack = false
}

/// The words of a message.
public enum MessageText: Sendable, Equatable {
    /// As the service saved it.
    case saved(MarkedText)
    /// As the owner typed it on this Mac, before the service gave it back.
    case typed(RecordText)
}

/// Where a message is, from the press to its run.
public enum MessageMoment: Sendable, Equatable {
    /// Saved, and its run started or joined.
    case saved
    /// Saved and waiting for a worker, with the work ahead of it when
    /// another session is ahead in the line.
    case waiting(WorkAhead?)
    /// Sent while a run works, which reads it before it asks its model again.
    case next(RunId)
    /// Held by safe mode. Nothing has run.
    case kept
    /// On its way, with no answer yet.
    case sending
    /// The service answered with its id, and nothing more has come.
    case sent
    /// No answer came. "Try again" and "See what was saved" are offered.
    case notConfirmed
    /// The service could not say whether it was saved, and the newest page
    /// read again does not hold it. Only "See what was saved" is offered.
    case notKnown
}

extension MessageRow {
    /// Whether it has any words to draw. One of images or files alone has none.
    public var hasWords: Bool { !picked.isEmpty || hasTyped }

    /// What the owner said, a line for each: the answers they marked, then what
    /// they typed.
    public var said: [MessageText] { picked + (hasTyped ? [text] : []) }

    /// Whether the owner typed any of them.
    public var hasTyped: Bool {
        switch text {
        case .saved(let saved): !saved.text.isEmpty
        case .typed(let typed): !typed.drawnPieces.isEmpty
        }
    }

    /// The row of a message item. One with no run is waiting, unless safe
    /// mode holds it: for the open run, if there is one, or for a worker.
    init(saved message: MessageItem, ahead: WorkAhead?, openRun: RunId? = nil) {
        let moment: MessageMoment =
            if message.kept {
                .kept
            } else if message.run != nil {
                .saved
            } else if let openRun, message.standsInFor == nil {
                .next(openRun)
            } else {
                .waiting(ahead)
            }
        self.init(
            id: message.id.rawValue, text: .saved(asChatText(message.text)),
            picked: (message.picked ?? []).map { .saved(asChatText($0)) },
            images: message.images ?? [], files: message.files ?? [],
            links: message.links ?? [],
            moment: moment, skill: message.skill, about: message.about.flatMap(PageThing.init),
            send: nil, replaces: message.standsInFor)
        // A press on an answer, a message about a thing on a page, and one in
        // place of another can't be written again in the message box.
        canTakeBack =
            message.run == nil && !message.kept && message.answers == nil
            && message.about == nil && message.replaces == nil
    }
}

/// The work a waiting message waits behind.
public enum WorkAhead: Sendable, Equatable {
    /// A job's run, by the job's name.
    case job(RecordText)
    /// Another chat's work.
    case otherWork
}
