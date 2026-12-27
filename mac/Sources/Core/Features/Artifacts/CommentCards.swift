// The cards beside an artifact's page, and the marks in it, worked out from
// its comments.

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
        lines = comment.lines.filter { [.waiting, .asks, .done].contains($0.state) }
    }
}

/// The open comments of one artifact.
public struct CommentCards: Sendable, Equatable {
    /// Their cards: those that ask first, then those that are done, then
    /// those being worked on, each group as it was written.
    public let cards: [CommentCard]
    /// The parts to mark, each once.
    let working: [String]
    let changed: [String]

    /// The cards of an artifact's comments.
    public init(_ comments: [Comment]) {
        let open = comments.compactMap { comment in
            CommentCard(comment).map { (comment, $0) }
        }
        let order: [CommentCard.State] = [.asks, .done, .working]
        cards = order.flatMap { state in open.map(\.1).filter { $0.state == state } }
        working = open.filter { $0.1.state == .working }.compactMap { $0.0.part?.rawValue }
        // While a reply is worked on, what the comment changed before stays
        // marked too.
        changed = open.flatMap { $0.0.parts.map(\.rawValue) }
    }

    /// Those that are done.
    public var done: [CommentCard] { cards.filter { $0.state == .done } }
}

/// What the app's script marks in the page. It names parts by their ids only.
struct PageMarks: Encodable, Equatable {
    /// The part the owner pressed.
    var pressed: String?
    /// The parts a helper works on.
    var working: [String] = []
    /// The parts that read as a comment left them.
    var changed: [String] = []
    /// The part whose place the script tells of.
    var follow: String?

    /// The marks as the script takes them.
    var text: String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        return (try? encoder.encode(self)).map { String(decoding: $0, as: UTF8.self) } ?? "{}"
    }
}
