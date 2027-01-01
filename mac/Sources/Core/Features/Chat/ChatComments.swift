// The owner's comments on the artifacts of one chat: the part they pressed,
// what they write there, the comments on their way, and what each press on a
// card came to. The service's record of the comments is a read the chat's page
// holds.

import LinkRecords
import Observation

/// The comments of one open chat.
@MainActor @Observable public final class ChatComments {
    /// The part the next message goes to. Nil while it goes to the chat.
    public private(set) var pressed: PressedPart?
    /// How often the field at a part was opened: each time it is a new one, which
    /// takes the keyboard back from the page.
    public private(set) var timesOpened = 0
    /// Whether the field at that part is open.
    public private(set) var isWriting = false
    /// What the owner typed in that field and has not sent. It stays when the
    /// field closes or the owner goes to another page, and is there again at
    /// the next part.
    public var draft: String {
        get { unsent.comment }
        set { unsent.comment = newValue }
    }
    /// The answer the next message in the chat replies to.
    public private(set) var answering: CommentCard?
    /// The one comment whose card is open. The others are folded.
    public private(set) var opened: CommentId?
    /// Whether the comments and their marks are out of the page's way.
    public private(set) var areHidden = false
    /// The comment the owner went to from the chat.
    public private(set) var shown: ShownComment?
    /// The refusal of the last comment written in the chat, drawn above the
    /// composer until the next press.
    public private(set) var refused: ActAfter?
    /// The refusal of the last one written at a part, drawn there.
    public private(set) var refusedThere: ActAfter?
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
    @ObservationIgnored private let unsent: ChatDraft
    /// Takes back the text of a comment that saved nothing, and says whether
    /// it did: a composer with other words in it doesn't.
    @ObservationIgnored var takeBack: @MainActor (String) -> Bool = { _ in false }

    init(session: SessionId, acts: ActRunner?, loader: ReadLoader, unsent: ChatDraft) {
        self.session = session
        self.acts = acts
        self.loader = loader
        self.unsent = unsent
    }

    /// For an artifact whose chat is deleted. Its cards can be read, and no
    /// press is taken, since there is no chat to answer in. The session has no
    /// name, and nothing asks for it: only a chat's page holds `read`.
    public convenience init(ofNoChat loader: ReadLoader) {
        self.init(
            session: SessionId(rawValue: ""), acts: nil, loader: loader,
            unsent: ChatDraft(text: "", attachments: nil))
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
        return rows + notInTheList(held).flatMap(\.rows)
    }

    private func notInTheList(_ held: Set<CommentId>) -> [CommentSend] {
        // A list asked for after a comment was saved says itself what became
        // of it.
        let number = loader.answerNumber(Calls.sessionComments, read)
        return sends.filter { !held.contains($0.id) && ($0.savedBefore ?? .max) >= number }
    }

    /// The open comments on an artifact, from its own list, `saved`, and from
    /// what the chat knows of already: those whose tab `isHere`.
    func cards(
        on artifact: ArtifactId, from saved: [Comment], isHere: (PartId?) -> Bool
    ) -> CommentCards {
        let ofChat = loader.newestAnswer(Calls.sessionComments, read)?.comments ?? []
        let held = Set(saved.map(\.id))
        // One of the two lists comes first, and a card would blink between them.
        let sooner = ofChat.filter { $0.artifact == artifact && !held.contains($0.id) }
        let sent = notInTheList(held.union(ofChat.map(\.id)))
            .filter { $0.params.artifact == artifact && isHere($0.part.tab) }
        return CommentCards(
            (saved + sooner).filter { isHere($0.tab) }, onTheirWay: sent.compactMap(\.card))
    }

    /// The owner pressed something in the page of an artifact. A press on
    /// what the artifact does not hold lets the part go.
    func press(_ said: SaidPress, in artifact: ShownArtifact) {
        guard canWrite else { return }
        letGo()
        opened = nil
        pressed = PressedPart(said, in: artifact)
        // Nobody types in a page, and on slides a press on its own button says
        // it. Elsewhere a press may be the start of typing, and words are marked
        // to copy them too: there a button beside the part opens the field.
        let isForAComment = [.page, .slides].contains(artifact.type) && said.words.isEmpty
        if pressed != nil, isForAComment { write() }
    }

    /// The owner opened the field at the part pressed.
    public func write() {
        guard pressed != nil else { return }
        isWriting = true
        timesOpened += 1
        opened = nil
        areHidden = false
        refusedThere = nil
    }

    /// The owner replies in the chat to the answer there.
    public func answer(_ card: CommentCard) {
        guard canWrite else { return }
        letGo()
        answering = card
    }

    /// The owner lets the part go: the next message goes to the chat.
    public func letGo() {
        pressed = nil
        isWriting = false
        answering = nil
    }

    /// Whether the next message goes to a comment, and not to the chat.
    public var takeTheNext: Bool { pressed != nil || answering != nil }

    /// The owner pressed Escape in the page: what was opened last closes.
    func escape() {
        if pressed == nil { fold() }
        letGo()
    }

    /// Opens a comment's card. It is the only one open.
    public func open(_ comment: CommentId) {
        letGo()
        opened = comment
        areHidden = false
    }

    /// Folds the open card. What was typed in it stays.
    public func fold() {
        opened = nil
        question = nil
    }

    /// Takes the comments and their marks out of the page's way, or puts them
    /// back.
    public func hide(_ hides: Bool) {
        areHidden = hides
        if hides {
            letGo()
            fold()
        }
    }

    /// The artifact's page closed, or another one took its place.
    public func closed(_ artifact: ArtifactId) {
        if pressed?.artifact == artifact { letGo() }
        areHidden = false
        refusedThere = nil
        // The owner may be on the way to a comment on another one.
        if shown?.artifact == artifact { shown = nil }
        opened = shown?.comment
        question = nil
    }

    /// The owner went to a comment from the chat.
    public func show(_ comment: CommentId, on artifact: ArtifactId) {
        open(comment)
        shown = ShownComment(comment: comment, artifact: artifact, isInView: false)
    }

    /// The page went to it. A later version of the page stays where the owner
    /// scrolled to since.
    public func cameIntoView() {
        shown?.isInView = true
    }

    /// Sends what the owner typed at the part. Its card opens there at once, and
    /// the answer comes in it.
    public func sendFromThere() async {
        guard pressed != nil, draft.contains(where: { !$0.isWhitespace }) else { return }
        let text = draft
        draft = ""
        await send(text, writtenInChat: false)
    }

    /// Sends what the owner typed in the chat about the part pressed. A text
    /// that saved nothing goes back into the composer, with the part pressed
    /// again.
    func send(_ text: String) async {
        await send(text, writtenInChat: true)
    }

    /// Sends what the owner typed in the chat under an answer. It gives whether
    /// it was saved.
    func reply(_ text: String) async -> Bool {
        guard let asked = answering else { return false }
        answering = nil
        refused = nil
        // It may have been answered once more since.
        let card = answered(asked.id) ?? asked
        let typed = replies[card.id]
        replies[card.id] = text
        let saved = await reply(card)
        replies[card.id] = typed
        guard !saved, !takeTheNext else { return saved }
        answering = answered(asked.id)
        // It was kept, undone or deleted, or is being worked on. Its row has no
        // place to say why.
        if answering == nil { refused = problems.removeValue(forKey: card.id) }
        return saved
    }

    /// The card of a comment as it is now, or nil when it has no open answer.
    private func answered(_ comment: CommentId) -> CommentCard? {
        let card = loader.newestAnswer(Calls.sessionComments, read)?.comments
            .first { $0.id == comment }.flatMap { CommentCard($0) }
        return card?.state == .working ? nil : card
    }

    private func send(_ text: String, writtenInChat: Bool) async {
        guard let acts, let part = pressed else { return }
        let send = CommentSend(
            ArtifactCommentParams(
                comment: acts.newComment(), artifact: part.artifact, part: part.part,
                version: part.version, marked: part.marked, text: text, session: session,
                writtenInChat: writtenInChat),
            on: part, control: acts.control(for: Calls.artifactComment))
        refused = nil
        refusedThere = nil
        letGo()
        if !writtenInChat { opened = send.id }
        sends.append(send)
        await send.control.press(send.params)
        settle(send)
    }

    /// The owner pressed "Try again" on a comment that has no answer, or was
    /// not taken. The same comment goes again, and the service saves it once.
    public func tryAgain(_ comment: CommentId) async {
        guard let send = sends.first(where: { $0.id == comment }) else { return }
        refused = nil
        problems[comment] = nil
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
            // Its card says what came of it.
            if question != nil || problems[card.id] != nil { return open(card.id) }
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
            // Its card asks, or the chat under the answer when that is folded.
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
        case .refused(let refusal): takeBack(send, because: refusedAfter(refusal))
        case .ended(.notSent): takeBack(send, because: nil)
        default: settleLater(send)
        }
    }

    /// Puts a text that saved nothing back where it was typed, with its part
    /// pressed. When the owner is at something else by now, it stays by itself
    /// and says that it was not saved.
    private func takeBack(_ send: CommentSend, because why: ActAfter?) {
        if send.params.writtenInChat {
            refused = why
            guard !takeTheNext, takeBack(send.params.text) else { return }
        } else {
            // With its card still open, the owner is still there.
            guard !takeTheNext, opened == send.id, draft.isEmpty else {
                problems[send.id] = why
                return
            }
            draft = send.params.text
        }
        sends.removeAll { $0 === send }
        pressed = send.part
        guard !send.params.writtenInChat else { return }
        write()
        refusedThere = why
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

    private var way: CommentOnItsWay {
        switch control.state {
        case .refused, .ended(.notSent): .notSaved
        case .notConfirmed, .ended: .notConfirmed
        default: .sending
        }
    }

    /// Its rows until the service's list holds it: as the service gave it
    /// once it is saved, and as it was typed before that.
    var rows: [CommentRow] {
        if let saved = control.result?.comment { return commentRows(saved) }
        let row = CommentRow(
            comment: id, line: 1, artifact: params.artifact, label: part.label,
            isWrittenInChat: params.writtenInChat, words: .typed(RecordText(params.text)),
            first: nil, onItsWay: way, answer: nil, undone: false, landedIn: nil, card: nil,
            at: nil)
        return [row]
    }

    /// Its card until then. Nil once it was kept or undone meanwhile.
    var card: CommentCard? {
        if let saved = control.result?.comment { return CommentCard(saved) }
        return CommentCard(params, on: part, way)
    }
}
