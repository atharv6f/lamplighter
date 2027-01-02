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
    /// Where each mark in the page is now, by its key.
    private var places: [String: PlaceInPage] = [:]
    /// What the button for a comment stands beside.
    private var over: PartUnderPointer?
    /// What the page last said is under the pointer.
    @ObservationIgnored private var underPointer: PartUnderPointer?
    /// Whether the pointer is on that button, which stands over the page: what
    /// is under the button there is not what the owner means, until they leave
    /// it.
    @ObservationIgnored public var isOnButton = false {
        didSet { if !isOnButton { over = underPointer } }
    }
    /// Whether the pointer is on an open card or field. What lies under that
    /// in the page is not offered.
    public var isOnCard = false {
        didSet { leavePointer() }
    }
    /// How often the script began in a page, which then has no marks yet.
    public private(set) var began = 0
    /// Where the page is scrolled to, as its script wrote it, to go back
    /// there once a new version is drawn.
    public var scrolledTo: String? { scrolls[tabs.chosen] }
    @ObservationIgnored private var scrolls: [PartId?: String] = [:]

    @ObservationIgnored private let tabs: ArtifactTabs
    @ObservationIgnored private let loader: ReadLoader

    /// The comments of an open artifact, beside a chat.
    public init(of tabs: ArtifactTabs, beside comments: ChatComments, loader: ReadLoader) {
        self.tabs = tabs
        self.comments = comments
        self.loader = loader
        read = ArtifactCommentsParams(artifact: tabs.artifact)
    }

    /// The open comments of the tab that is shown. One whose tab is gone is
    /// beside every tab, or nobody would see its answer.
    public var cards: CommentCards {
        comments.cards(on: read.artifact, from: all) { [tabs] tab in
            tab.map { $0 == tabs.chosen || !tabs.has($0) } ?? true
        }
    }

    private var all: [Comment] {
        loader.newestAnswer(Calls.artifactComments, read)?.comments ?? []
    }

    /// The part pressed in this artifact.
    public var pressed: PressedPart? {
        comments.pressed.flatMap { $0.artifact == read.artifact ? $0 : nil }
    }

    /// Where a comment's place is now. Nil when it isn't in the page.
    public func place(of comment: CommentId) -> PlaceInPage? { places[comment.rawValue] }

    /// Where the field for a new comment belongs.
    public var placeToWrite: PlaceInPage? { places[PageMark.pressed] }

    /// Where the button for a new comment belongs: by what is under the pointer,
    /// or by the part pressed. Nil while the field is open.
    var placeOfButton: PlaceInPage? {
        guard comments.canWrite, !comments.isWriting else { return nil }
        return offered?.place ?? (pressed == nil ? nil : placeToWrite)
    }

    /// Where that button has its top left corner.
    public func button(side: Double, in room: (width: Double, height: Double))
        -> (left: Double, top: Double)?
    {
        guard let place = placeOfButton else { return nil }
        return pressed?.hasMarkedWords == true
            ? place.buttonBesideWords(side: side, in: room)
            : place.buttonOnCorner(side: side, in: room)
    }

    /// The owner pressed that button.
    public func write() {
        if let offered, case .shown(let shown) = tabs.open.state {
            comments.press(offered.press, in: shown)
        }
        leavePointer()
        comments.write()
    }

    private func leavePointer() {
        underPointer = nil
        isOnButton = false
    }

    /// What is under the pointer, when a comment can be on it.
    private var offered: PartUnderPointer? { hovers ? over : nil }

    /// What is marked in the page, as its script takes it.
    public var marks: String {
        let pressed = pressed?.mark
        guard !comments.areHidden else {
            return PageMarks(pressed: pressed, hovers: hovers).text
        }
        let cards = cards
        return PageMarks(
            pressed: pressed, comments: cards.cards.compactMap(\.mark), changed: cards.changed,
            hovers: hovers
        ).text
    }

    /// Whether what is under the pointer is offered. The other kinds have a mark
    /// of their own for what a press would choose. With words marked, a comment
    /// is on those, also when the pointer crosses other parts to the button.
    private var hovers: Bool {
        guard comments.canWrite, case .shown(let shown) = tabs.open.state,
            pressed?.hasMarkedWords != true, !isOnCard
        else { return false }
        return [.document, .page].contains(shown.type)
    }

    /// The tab of the comment the owner went to from the chat, while another
    /// one is shown.
    public var tabToShow: PartId? {
        guard let tab = commentToShow?.tab, tab != tabs.chosen, tabs.has(tab) else { return nil }
        return tab
    }

    /// The place of that comment, as the script takes it, until the page is there.
    public var placeToShow: String? {
        guard tabToShow == nil, let comment = commentToShow else { return nil }
        return comment.part.map {
            PageMark(key: comment.id.rawValue, part: $0.rawValue, marked: comment.marked).text
        }
    }

    private var commentToShow: Comment? {
        guard let shown = comments.shown, !shown.isInView else { return nil }
        return all.first { $0.id == shown.comment }
    }

    /// Takes in what the script in the page said.
    public func heard(_ text: String) {
        switch SaidByPage(text) {
        case .pressed(let press):
            guard case .shown(let shown) = tabs.open.state else { return }
            comments.press(press, in: shown)
        case .letGo: comments.escape()
        case .over(let now):
            underPointer = now
            if !isOnButton { over = now }
        case .places(let now): places = now
        case .scrolled(let to): scrolls[tabs.chosen] = to
        case .began:
            began += 1
            // What it said was of the page before.
            leavePointer()
        case nil: break
        }
    }
}
