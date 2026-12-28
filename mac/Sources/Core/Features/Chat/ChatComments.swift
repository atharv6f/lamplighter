// The owner's comments on the artifacts of one chat: the part they pressed,
// the comments on their way, and what each press on a card came to. The
// service's record of the comments is a read the chat's page holds.

import LinkRecords
import Observation

/// The comments of one open chat.
@MainActor @Observable public final class ChatComments {
    /// The part the next message goes to. Nil while it goes to the chat.
    public private(set) var pressed: PressedPart?
    /// The comment the owner went to from the chat.
    public private(set) var shown: ShownComment?
    /// The refusal of the last comment sent, drawn above the composer until
    /// the next press.
    public private(set) var refused: ActAfter?
    /// The comments with a press on its way.
    public private(set) var busy: Set<CommentId> = []
    /// What the last press on a card came to, when it did not work.
    public private(set) var problems: [CommentId: ActAfter] = [:]
    /// The Undo that would lose a later change too, until the owner says.
    public private(set) var question: LaterChange?

    /// What the owner typed under each answer and has not sent.
    public var replies: [CommentId: String] = [:]

    /// The comments on their way, in the order they were written.
    private var sends: [CommentSend] = []

    /// The chat.
    @ObservationIgnored public let session: SessionId
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let loader: ReadLoader
    /// Takes back the text of a comment that saved nothing, and says whether
    /// it did: a composer with other words in it doesn't.
    @ObservationIgnored var takeBack: @MainActor (String) -> Bool = { _ in false }

    init(session: SessionId, acts: ActRunner?, loader: ReadLoader) {
        self.session = session
        self.acts = acts
        self.loader = loader
    }

    /// For an artifact whose chat is deleted. Its cards can be read, and no
    /// press is taken, since there is no chat to answer in. The session has no
    /// name, and nothing asks for it: only a chat's page holds `read`.
    public convenience init(ofNoChat loader: ReadLoader) {
        self.init(session: SessionId(rawValue: ""), acts: nil, loader: loader)
    }

    /// The read of the chat's comments, which its page holds.
    public var read: SessionCommentsParams { SessionCommentsParams(session: session) }

    /// Whether the owner can write one: not on the reader of a stopped
    /// service.
    public var canWrite: Bool { acts != nil }

    /// The rows of the chat's comments, oldest first.
    var rows: [CommentRow] {
        let saved = loader.newestAnswer(Calls.sessionComments, read)?.comments ?? []
        let held = Set(saved.map(\.id))
        let rows = saved.flatMap(commentRows).sorted {
            ($0.at?.date ?? .distantFuture) < ($1.at?.date ?? .distantFuture)
        }
        // A list asked for after a comment was saved says itself what became
        // of it.
        let number = loader.answerNumber(Calls.sessionComments, read)
        let notHeld = sends.filter { !held.contains($0.id) && ($0.savedBefore ?? .max) >= number }
        return rows + notHeld.flatMap(\.rows)
    }

    /// The owner pressed something in the page of an artifact. A press on
    /// what the artifact does not hold lets the part go.
    func press(_ said: SaidPress, in artifact: ShownArtifact) {
        guard canWrite else { return }
        pressed = PressedPart(said, in: artifact)
    }

    /// The owner lets the part go: the next message goes to the chat.
    public func letGo() {
        pressed = nil
    }

    /// The artifact's page closed, or another one took its place.
    public func closed(_ artifact: ArtifactId) {
        if pressed?.artifact == artifact { pressed = nil }
        // The owner may be on the way to a comment on another one.
        if shown?.artifact == artifact { shown = nil }
        question = nil
    }

    /// The owner went to a comment from the chat.
    public func show(_ comment: CommentId, on artifact: ArtifactId) {
        shown = ShownComment(comment: comment, artifact: artifact, isInView: false)
    }

    /// The page went to it. A later version of the page stays where the owner
    /// scrolled to since.
    public func cameIntoView() {
        shown?.isInView = true
    }

    /// Sends a comment on the part pressed. A text that saved nothing goes
    /// back into the composer, with the part pressed again.
    func send(_ text: String) async {
        guard let acts, let part = pressed else { return }
        let send = CommentSend(
            ArtifactCommentParams(
                comment: acts.newComment(), artifact: part.artifact, part: part.part,
                version: part.version, marked: part.marked, text: text, session: session),
            on: part, control: acts.control(for: Calls.artifactComment))
        refused = nil
        pressed = nil
        sends.append(send)
        await send.control.press(send.params)
        settle(send)
    }

    /// The owner pressed "Try again" on a comment that has no answer, or was
    /// not taken. The same comment goes again, and the service saves it once.
    public func tryAgain(_ comment: CommentId) async {
        guard let send = sends.first(where: { $0.id == comment }) else { return }
        refused = nil
        if send.control.state == .notConfirmed {
            await send.control.tryAgain()
        } else {
            await send.control.press(send.params)
        }
        settle(send)
    }

    /// The owner said more under an answer. It gives whether that was saved.
    @discardableResult public func reply(_ card: CommentCard) async -> Bool {
        guard let text = replies[card.id], text.contains(where: { !$0.isWhitespace }) else {
            return false
        }
        let saved = await press(
            Calls.artifactCommentReply,
            ArtifactCommentReplyParams(comment: card.id, after: card.last, text: text), on: card)
        // A reply that was not saved stays in its field, and so does what
        // was typed meanwhile.
        if saved != nil, replies[card.id] == text { replies[card.id] = nil }
        return saved != nil
    }

    /// The owner pressed "Keep", or "Close" on an answer with no change.
    public func keep(_ card: CommentCard) async {
        _ = await press(
            Calls.artifactCommentKeep,
            ArtifactCommentKeepParams(comment: card.id, after: card.last), on: card)
    }

    /// The owner pressed "Undo". When something in the same place changed
    /// later, nothing is taken back and the card asks.
    public func undo(_ card: CommentCard) async {
        await undo(card, upTo: nil)
    }

    /// The owner said yes to losing the later change too.
    public func undoBoth() async {
        guard let asked = question else { return }
        question = nil
        await undo(asked.card, upTo: asked.upTo)
    }

    /// The owner said no.
    public func leaveIt() {
        question = nil
    }

    /// The owner pressed "Keep all".
    public func keepAll(_ cards: [CommentCard]) async {
        for card in cards { await keep(card) }
    }

    /// The owner pressed "Undo all". The newest change goes first, since a
    /// later one may stand on an earlier one, and the first that asks stops
    /// the rest: what the owner says to it decides what is left.
    public func undoAll(_ cards: [CommentCard]) async {
        question = nil
        for card in cards.sorted(by: { $0.landedIn > $1.landedIn }) {
            guard card.changed else {
                await keep(card)
                continue
            }
            await undo(card, upTo: nil)
            if question != nil || problems[card.id] != nil { return }
        }
    }

    /// The owner left the chat.
    func leave() {
        for send in sends { send.control.leave() }
    }

    private func undo(_ card: CommentCard, upTo: Int?) async {
        let result = await press(
            Calls.artifactCommentUndo,
            ArtifactCommentUndoParams(comment: card.id, after: card.last, upTo: upTo), on: card)
        if let later = result?.changedUpTo {
            question = LaterChange(card: card, upTo: later)
        }
    }

    /// One press on a card. A card takes one at a time. Each names the last
    /// line the owner was shown, so one that is sent twice, or comes late,
    /// does nothing.
    private func press<Params, Returns>(
        _ call: Call<Params, Returns>, _ params: Params, on card: CommentCard
    ) async -> Returns? {
        guard let acts, busy.insert(card.id).inserted else { return nil }
        defer { busy.remove(card.id) }
        problems[card.id] = nil
        let control = acts.control(for: call)
        await control.press(params)
        problems[card.id] = actAfter(control.state, canTryAgain: false, proofNotPossible: false)
            .map { ActAfter(lead: $0.lead, message: $0.message, fault: $0.fault) }
        // The act is over for the card: nothing goes again by itself.
        control.leave()
        return control.result
    }

    private func settle(_ send: CommentSend) {
        guard sends.contains(where: { $0 === send }) else { return }
        switch send.control.state {
        case .done:
            send.savedBefore = loader.sendNumber(Calls.sessionComments, read)
            return
        case .refused(let refusal): refused = refusedAfter(refusal)
        case .ended(.notSent): break
        default: return settleLater(send)
        }
        // With other words in the composer it stays a row of its own, which
        // says that it was not saved.
        guard takeBack(send.params.text) else { return }
        sends.removeAll { $0 === send }
        if pressed == nil { pressed = send.part }
    }

    /// A send with no answer goes once more by itself when the link is back
    /// soon, and what comes of that has to be settled too.
    private func settleLater(_ send: CommentSend) {
        withObservationTracking {
            _ = send.control.state
        } onChange: { [weak self] in
            // The change is told of just before it is made.
            Task { @MainActor in self?.settle(send) }
        }
    }
}

/// A comment the owner went to from the chat.
public struct ShownComment: Sendable, Equatable {
    /// The comment, whose card is drawn as the one meant.
    public let comment: CommentId
    /// The artifact it is on.
    let artifact: ArtifactId
    /// Whether the page went to its part already.
    var isInView: Bool
}

/// An Undo that waits for the owner: something in the same place changed
/// after the comment did.
public struct LaterChange: Sendable, Equatable {
    /// The comment's card, as it was pressed.
    public let card: CommentCard
    /// The version up to which later changes would be lost. What is typed
    /// after the question is asked stays.
    let upTo: Int
}

/// One comment on its way.
@MainActor @Observable private final class CommentSend {
    let params: ArtifactCommentParams
    let part: PressedPart
    let control: ActControl<ArtifactCommentParams, ArtifactCommentReturns>

    init(
        _ params: ArtifactCommentParams, on part: PressedPart,
        control: ActControl<ArtifactCommentParams, ArtifactCommentReturns>
    ) {
        self.params = params
        self.part = part
        self.control = control
    }

    var id: CommentId { params.comment }

    /// The number of the newest read of the list when it was saved. Nil until
    /// then.
    var savedBefore: Int?

    /// Its rows until the service's list holds it: as the service gave it
    /// once it is saved, and as it was typed before that.
    var rows: [CommentRow] {
        if let saved = control.result?.comment { return commentRows(saved) }
        let onItsWay: CommentOnItsWay =
            switch control.state {
            case .refused, .ended(.notSent): .notSaved
            case .notConfirmed, .ended: .notConfirmed
            default: .sending
            }
        let row = CommentRow(
            comment: id, line: 1, artifact: params.artifact, label: part.label,
            words: .typed(RecordText(params.text)), first: nil, onItsWay: onItsWay, answer: nil,
            undone: false, at: nil)
        return [row]
    }
}
