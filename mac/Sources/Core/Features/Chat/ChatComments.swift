// The owner's comments on the artifacts of one chat: the part they pressed,
// the comments on their way, and what each press on a card came to. The
// service's record of the comments is a read the chat's page holds.

import LinkRecords
import Observation

/// The comments of one open chat.
@MainActor @Observable public final class ChatComments {
    /// The part the next message goes to. Nil while it goes to the chat.
    public private(set) var pressed: PressedPart?
    /// The comment whose card and part are brought into view.
    public private(set) var shown: CommentId?
    /// The refusal of the last comment sent, drawn above the composer until
    /// the next press.
    public private(set) var refused: ActAfter?
    /// The comments with a press on its way.
    public private(set) var busy: Set<CommentId> = []
    /// What the last press on a card came to, when it did not work.
    public private(set) var problems: [CommentId: ActAfter] = [:]
    /// The Undo that would lose a later change too, until the owner says.
    public private(set) var question: LaterChange?

    /// The comments on their way, in the order they were written.
    private var sends: [CommentSend] = []

    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let loader: ReadLoader

    init(session: SessionId, acts: ActRunner?, loader: ReadLoader) {
        self.session = session
        self.acts = acts
        self.loader = loader
    }

    /// The read of the chat's comments, which its page holds.
    public var read: SessionCommentsParams { SessionCommentsParams(session: session) }

    /// Whether the owner can write one: not on the reader of a stopped
    /// service.
    public var canWrite: Bool { acts != nil }

    /// The rows of the chat's comments, oldest first.
    var rows: [CommentRow] {
        let saved: [Comment] =
            if case .loaded(let answer) = loader.state(Calls.sessionComments, read) {
                answer.comments
            } else { [] }
        let held = Set(saved.map(\.id))
        let rows = saved.flatMap(commentRows).sorted {
            ($0.at?.date ?? .distantFuture) < ($1.at?.date ?? .distantFuture)
        }
        return rows + sends.filter { !held.contains($0.id) }.map(\.row)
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
        shown = nil
        question = nil
    }

    /// The owner went to a comment from the chat.
    public func show(_ comment: CommentId) {
        shown = comment
    }

    /// Sends a comment on the part pressed. It gives the text back when
    /// nothing was saved, with the part still pressed.
    func send(_ text: String) async -> String? {
        guard let acts, let part = pressed else { return text }
        let send = CommentSend(
            ArtifactCommentParams(
                comment: acts.newComment(), artifact: part.artifact, part: part.part,
                version: part.version, marked: part.marked, text: text, session: session),
            on: part, control: acts.control(for: Calls.artifactComment))
        refused = nil
        pressed = nil
        sends.append(send)
        await send.control.press(send.params)
        return settle(send)
    }

    /// The owner pressed "Try again" on a comment with no answer. The same
    /// comment goes again, and the service saves it once.
    public func tryAgain(_ comment: CommentId) async {
        guard let send = sends.first(where: { $0.id == comment }) else { return }
        if send.control.state == .notConfirmed {
            await send.control.tryAgain()
        } else {
            await send.control.press(send.params)
        }
        _ = settle(send)
    }

    /// The owner said more under an answer. It gives whether that was saved.
    public func reply(_ card: CommentCard, _ text: String) async -> Bool {
        await press(
            Calls.artifactCommentReply,
            ArtifactCommentReplyParams(comment: card.id, after: card.last, text: text), on: card
        ) != nil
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

    /// The owner pressed "Undo all". The newest goes first, since a later
    /// one may stand on an earlier one, and the first that asks stops the
    /// rest: what the owner says to it decides what is left.
    public func undoAll(_ cards: [CommentCard]) async {
        question = nil
        for card in cards.reversed() {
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

    private func settle(_ send: CommentSend) -> String? {
        switch send.control.state {
        case .refused(let refusal): refused = refusedAfter(refusal)
        case .ended(.notSent): break
        default: return nil
        }
        sends.removeAll { $0 === send }
        if pressed == nil { pressed = send.part }
        return send.params.text
    }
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
@MainActor private final class CommentSend {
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

    var row: CommentRow {
        let onItsWay: CommentOnItsWay? =
            switch control.state {
            case .notConfirmed, .ended: .notConfirmed
            case .done: nil
            default: .sending
            }
        return CommentRow(
            comment: id, line: 1, artifact: params.artifact, label: part.label,
            words: .typed(RecordText(params.text)), onItsWay: onItsWay, answer: nil,
            undone: false, at: nil)
    }
}
