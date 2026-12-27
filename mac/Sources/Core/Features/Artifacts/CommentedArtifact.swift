// The comments beside an artifact's page: their cards, what is marked in the
// page, and what the app's script in the page tells of.

import LinkRecords
import Observation

/// The comments of the artifact that is open beside a chat.
@MainActor @Observable public final class CommentedArtifact {
    /// The read of its comments, which its panel holds.
    public let read: ArtifactCommentsParams
    /// The comments of the chat, which hold the part pressed and take the
    /// presses on the cards.
    public let comments: ChatComments
    /// Where the part of the one card shown is: its top edge, from the top of
    /// the page as it is scrolled now. Nil when it isn't in the page.
    public private(set) var place: Double?
    /// How often the script began in a page, which then has no marks yet.
    public private(set) var began = 0
    /// Where the page is scrolled to, as its script wrote it, to go back
    /// there once a new version is drawn.
    @ObservationIgnored public private(set) var scrolledTo: String?

    @ObservationIgnored private let open: OpenArtifact
    @ObservationIgnored private let loader: ReadLoader

    /// The comments of an open artifact, beside a chat.
    public init(of open: OpenArtifact, beside comments: ChatComments, loader: ReadLoader) {
        self.open = open
        self.comments = comments
        self.loader = loader
        read = ArtifactCommentsParams(artifact: open.read.artifact)
    }

    /// The open comments.
    public var cards: CommentCards {
        guard case .loaded(let answer) = loader.state(Calls.artifactComments, read) else {
            return CommentCards([])
        }
        return CommentCards(answer.comments)
    }

    /// The card that stands beside its part: the only one, unless it is on
    /// all of the artifact.
    public var besideItsPart: CommentCard? {
        let cards = cards.cards
        guard cards.count == 1, cards[0].part != nil else { return nil }
        return cards[0]
    }

    /// What is marked in the page, as its script takes it.
    public var marks: String {
        let cards = cards
        let pressed = comments.pressed.flatMap { $0.artifact == read.artifact ? $0.part : nil }
        return PageMarks(
            pressed: pressed?.rawValue, working: cards.working, changed: cards.changed,
            follow: besideItsPart?.part?.rawValue
        ).text
    }

    /// The part of the comment the owner went to from the chat.
    public var partToShow: String? {
        guard case .loaded(let answer) = loader.state(Calls.artifactComments, read) else {
            return nil
        }
        return answer.comments.first { $0.id == comments.shown }?.part?.rawValue
    }

    /// Takes in what the script in the page said.
    public func heard(_ text: String) {
        switch SaidByPage(text) {
        case .pressed(let press):
            guard case .shown(let shown) = open.state else { return }
            comments.press(press, in: shown)
        case .letGo: comments.letGo()
        case .place(let top): place = top
        case .scrolled(let to): scrolledTo = to
        case .began: began += 1
        case nil: break
        }
    }
}
