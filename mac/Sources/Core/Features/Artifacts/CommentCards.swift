// The cards over an artifact's page, and the marks in it, worked out from its
// comments.

import Foundation
import LinkRecords
import Words

/// One comment that is still open, as its card shows it.
public struct CommentCard: Sendable, Equatable, Identifiable {
    /// Where the comment is.
    public enum State: Sendable, Equatable {
        /// It has no answer yet.
        case working
        /// Its answer asks the owner something.
        case asks
        /// It is done.
        case done
    }

    /// The comment.
    public let id: CommentId
    /// The part it is on. Nil for all of it.
    public let part: PartId?
    /// What was said, oldest first. An Undo before a reply is left out.
    public let lines: [CommentLine]
    /// Where it is.
    public let state: State
    /// Whether an Undo has something to take back.
    public let changed: Bool
    /// Whether it was written in the chat, where its answer is read.
    let isWrittenInChat: Bool
    /// The name of what it is on. Nil for all of the artifact.
    public let label: RecordText?
    /// Where it is on its way to the service. Nil once it is saved.
    public private(set) var onItsWay: CommentOnItsWay?
    /// The words it is about, or the thing in a page.
    let marked: MarkedWords?

    /// Where it is, in words.
    public var stands: AppWords {
        switch state {
        case .working: onItsWay == .notSaved ? CommentWords.notSaved : CommentWords.working
        case .asks: CommentWords.asksYou
        case .done: CommentWords.answered
        }
    }

    /// The number of the last line, which each press on the card names.
    public var last: Int { lines.last?.number ?? 0 }

    /// The newest version it made, or 0.
    var landedIn: Int { lines.compactMap(\.landedIn).max() ?? 0 }

    /// The card, or nil for a comment that was kept or undone.
    init?(_ comment: Comment) {
        guard let newest = comment.lines.last else { return nil }
        switch newest.state {
        case .waiting: state = .working
        case .asks: state = .asks
        case .done: state = .done
        default: return nil
        }
        id = comment.id
        part = comment.part
        changed = comment.changed
        label = comment.label.map { RecordText($0) }
        marked = comment.marked
        isWrittenInChat = comment.writtenInChat
        lines = comment.lines.filter { [.waiting, .asks, .done].contains($0.state) }
    }

    /// One that isn't saved yet, as it was typed.
    init(_ sent: ArtifactCommentParams, on part: PressedPart, _ way: CommentOnItsWay) {
        id = sent.comment
        self.part = part.part
        label = part.label
        marked = part.marked
        state = .working
        changed = false
        isWrittenInChat = sent.writtenInChat
        onItsWay = way
        let words = MarkedText(text: sent.text, source: .you, unseen: [], cut: false)
        // No card shows when a line was written, and this one wasn't yet.
        let never = Time(.distantPast)
        lines = [
            CommentLine(number: 1, at: never, by: .you, state: .waiting, text: words, landedIn: nil)
        ]
    }

    /// What is marked in the page for it. Nil for a comment on all of it.
    var mark: PageMark? {
        part.map {
            PageMark(
                key: id.rawValue, part: $0.rawValue, marked: marked, isWorking: state == .working)
        }
    }
}

/// The open comments of one artifact.
public struct CommentCards: Sendable, Equatable {
    /// Their cards: those that ask first, then those that are done, then
    /// those being worked on, each group as it was written.
    public let cards: [CommentCard]
    /// The parts that read as an open comment left them.
    let changed: [String]

    /// The cards of an artifact's comments, and of those not saved yet.
    init(_ comments: [Comment], onTheirWay: [CommentCard] = []) {
        let open = comments.compactMap { comment in
            CommentCard(comment).map { (comment, $0) }
        }
        let order: [CommentCard.State] = [.asks, .done, .working]
        let held = Set(comments.map(\.id))
        cards =
            order.flatMap { state in open.map(\.1).filter { $0.state == state } }
            + onTheirWay.filter { !held.contains($0.id) }
        // While a reply is worked on, what the comment changed before stays
        // marked too.
        changed = open.flatMap { $0.0.parts.map(\.rawValue) }
    }

    /// Those that are done.
    public var done: [CommentCard] { cards.filter { $0.state == .done } }
}

/// One mark in the page, whose place the script then tells of.
struct PageMark: Encodable, Equatable {
    /// The key of what the owner pressed.
    static let pressed = "pressed"

    /// The key its place comes back under: a comment's id, or `pressed`.
    let key: String
    /// The part it is on, or the cell of a sheet.
    let part: String
    /// The thing in a page it is on.
    let at: String?
    /// The words it is on, with those around them. Empty for the whole part.
    let words, before, after: String
    /// Whether an answer is being worked on.
    let isWorking: Bool

    init(key: String, part: String, marked: MarkedWords?, isWorking: Bool = false) {
        self.key = key
        self.part = part
        at = marked?.at
        words = marked?.words ?? ""
        before = marked?.before ?? ""
        after = marked?.after ?? ""
        self.isWorking = isWorking
    }

    /// The mark as the script takes it.
    var text: String { scriptText(self) }
}

/// What the app's script marks in the page.
struct PageMarks: Encodable, Equatable {
    /// What the owner pressed.
    var pressed: PageMark?
    /// What has a comment.
    var comments: [PageMark] = []
    /// The parts that read as a comment left them.
    var changed: [String] = []
    /// Whether what is under the pointer is told of.
    var hovers = false

    /// The marks as the script takes them.
    var text: String { scriptText(self) }
}

private func scriptText(_ value: some Encodable) -> String {
    let encoder = JSONEncoder()
    encoder.outputFormatting = .sortedKeys
    return (try? encoder.encode(value)).map { String(decoding: $0, as: UTF8.self) } ?? "{}"
}
