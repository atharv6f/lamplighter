// The owner's messages on their way from this Mac. Each press of Return is
// one act with a control of its own, so a second message can go while the
// first waits for its answer. A message's row is drawn from its act until
// the service's own record of it arrives, and never twice: the id the
// service gives ties them together, and the typed text does when no answer
// came.

import LinkRecords
import Observation

/// The sends of one open chat.
@MainActor @Observable public final class ChatSends {
    /// The sends, in the order they were pressed.
    public private(set) var sends: [ChatSend] = []
    /// A text given back to the composer, once, after a send that saved
    /// nothing.
    public private(set) var givenBack: GivenBack?
    /// The last send's refusal, drawn above the composer until the next
    /// press.
    public private(set) var refused: ChatRefusedSend?

    /// The rows of the sends the service's record does not draw yet.
    public var rows: [MessageRow] {
        sendRows(sends, held: heldMessages(in: store, of: session))
    }

    @ObservationIgnored private let session: SessionId
    @ObservationIgnored private let acts: ActRunner
    @ObservationIgnored private let store: Store
    @ObservationIgnored private let readAgain: @MainActor () async -> Void
    @ObservationIgnored private var pressed = 0
    /// What the owner marked and typed on a question's card. It is kept here since
    /// the card goes while the answer is on its way, and comes back when nothing
    /// was saved.
    @ObservationIgnored private var answering: [ItemId: ChoiceAnswer] = [:]

    /// Makes the sends of a chat. `readAgain` reads the chat's newest page
    /// again, for a send whose end only the service's record can settle.
    public init(
        session: SessionId, acts: ActRunner, store: Store,
        readAgain: @escaping @MainActor () async -> Void
    ) {
        self.session = session
        self.acts = acts
        self.store = store
        self.readAgain = readAgain
    }

    /// The owner pressed Return with this text. `sendOut` says that the page
    /// told them which linked things go to a paid model, and `lettingOut` names
    /// the picked skill when it was one of them. It returns once the send has an
    /// answer, or none.
    public func send(
        _ text: String, skill: SkillName? = nil, attachments: [Attachment] = [],
        links: [DraftLink] = [], sendOut: Bool = false, lettingOut: SkillName? = nil
    ) async {
        refused = nil
        await press(
            text, skill: skill, attachments: attachments, links: links, sendOut: sendOut,
            lettingOut: lettingOut, replaces: nil)
    }

    /// The owner pressed a ready answer of what Lamplighter asked, or Skip. The
    /// words are Lamplighter's, so none come back to the composer: when nothing
    /// was saved, the question still stands over it.
    public func send(_ answer: String, to choice: ItemId) async {
        guard !isAnswered(choice) else { return }
        refused = nil
        let send = await press(
            answer, skill: nil, attachments: [], links: [], sendOut: false, replaces: nil,
            answers: choice)
        if givenBack?.send == send.number { givenBack = nil }
    }

    /// The owner typed an answer of their own on the card of what Lamplighter
    /// asked. It goes as any message they type, and closes the question. The card
    /// holds it until the service saved it.
    public func send(typed answer: String, instead choice: ItemId) async {
        guard !isAnswered(choice) else { return }
        refused = nil
        let send = await press(
            answer, skill: nil, attachments: [], links: [], sendOut: false, replaces: nil,
            closes: choice)
        if givenBack?.send == send.number { givenBack = nil }
    }

    /// The owner sent the answers they marked, with what they typed beside them.
    /// The card holds both until the service saved them.
    func send(picked: [String], typed: String, to choice: ItemId) async {
        guard !isAnswered(choice) else { return }
        refused = nil
        let send = await press(
            typed, skill: nil, attachments: [], links: [], sendOut: false, replaces: nil,
            answers: choice, picked: picked)
        if givenBack?.send == send.number { givenBack = nil }
    }

    /// What the owner has marked and typed on the card of the choice.
    public func answer(to choice: ChoiceItem) -> ChoiceAnswer {
        if let held = answering[choice.id] { return held }
        let made = ChoiceAnswer(choice, sends: self)
        answering[choice.id] = made
        return made
    }

    /// Whether an answer to the choice is on its way. Once the service's record of
    /// it is here, that record says whether the choice is answered: an answer
    /// taken back leaves it open.
    public func isAnswered(_ choice: ItemId) -> Bool {
        let held = messageIds(in: store, of: session)
        return sends.contains { send in
            guard send.closes == choice, send.mayBeSaved else { return false }
            return send.control.result.map { !held.contains($0.message.rawValue) } ?? true
        }
    }

    /// The owner sent a message they changed. It returns once the send has
    /// an answer, or none, and gives the text back when nothing was saved.
    /// `once` has it answered in another way than the chat is set to.
    func send(
        _ edit: MessageEdit, sendOut: Bool, lettingOut: SkillName? = nil, once: AnswerOnce? = nil
    ) async -> GivenBack? {
        let send = await press(
            edit.text, skill: edit.skill, attachments: edit.attachments, links: edit.links,
            sendOut: sendOut, lettingOut: lettingOut, replaces: edit.message, once: once)
        guard let back = givenBack, back.send == send.number else { return nil }
        givenBack = nil
        return back
    }

    /// The refusal is said elsewhere: in the box of the message the owner
    /// changed.
    func saidRefusal() {
        refused = nil
    }

    @discardableResult private func press(
        _ text: String, skill: SkillName?, attachments: [Attachment], links: [DraftLink],
        sendOut: Bool, lettingOut: SkillName? = nil, replaces: ItemId?, once: AnswerOnce? = nil,
        answers: ItemId? = nil, picked: [String] = [], closes: ItemId? = nil
    ) async -> ChatSend {
        pressed += 1
        let send = ChatSend(
            number: pressed, text: text, skill: skill, attachments: attachments, links: links,
            replaces: replaces, closes: answers ?? closes, picked: picked,
            control: acts.control(for: Calls.sessionSend),
            drawnAtPress: messageIds(in: store, of: session))
        sends.append(send)
        await acts.letOut(lettingOut)
        await send.control.press(
            SessionSendParams(
                session: session, text: text, skill: skill, images: imageIds(of: attachments),
                files: fileIds(of: attachments), links: linkIds(of: links), replaces: replaces,
                once: once, answers: answers, sendOut: sendOut ? true : nil,
                picked: picked.isEmpty ? nil : picked))
        await settle(send)
        return send
    }

    /// The owner pressed "Try again" on a message with no answer: the same
    /// act goes again, with the same request id.
    public func tryAgain(_ number: Int) async {
        guard let send = sends.first(where: { $0.number == number }) else { return }
        await send.control.tryAgain()
        await settle(send)
    }

    /// The owner pressed "See what was saved": the message's row goes, and
    /// the newest page is read again. The text is never put back, since it
    /// may be saved already.
    public func seeWhatWasSaved(_ number: Int) async {
        guard let send = sends.first(where: { $0.number == number }) else { return }
        send.control.seeWhatWasSaved()
        send.unknown = false
        await readAgain()
    }

    /// The composer took the text given back.
    public func tookGivenBack() {
        givenBack = nil
    }

    /// The owner left the chat. Nothing more is sent by itself.
    public func leave() {
        for send in sends {
            send.control.leave()
        }
    }

    /// What follows a send's answer, or the lack of one, by the table of how
    /// a send ends with no id.
    private func settle(_ send: ChatSend) async {
        guard case .refused(let refused) = send.control.state else {
            if send.control.state == .ended(.notSent) {
                givenBack = GivenBack(send, refusal: nil)
            }
            return
        }
        self.refused = chatRefusedSend(refused)
        switch refused.shows {
        case .doneThenFailed:
            // Saved, and its run ended at once, as at the day's cap: the
            // service's record draws it.
            await readAgain()
        case .notKnownWhetherDone:
            send.unknown = true
            await readAgain()
        default:
            givenBack = GivenBack(send, refusal: refused.refusal?.message)
        }
    }
}

/// One press of Return in a chat.
@MainActor public final class ChatSend {
    /// The press's number in its chat, the row's id until the service
    /// gives one.
    public let number: Int
    /// The text as typed.
    let text: String
    let skill: SkillName?
    /// The images and files that go with it.
    let attachments: [Attachment]
    /// The chats, jobs and saved facts it links.
    let links: [DraftLink]
    /// The message it stands in for, when the owner changed one.
    let replaces: ItemId?
    /// The choice it answers, by a press or in the owner's own words.
    let closes: ItemId?
    /// The answers the owner marked, which go with what they typed.
    let picked: [String]
    /// The act.
    public let control: ActControl<SessionSendParams, SessionSendReturns>
    /// The ids of the chat's messages drawn at the press. A message that
    /// arrives later with the same text may be this one; one drawn already
    /// cannot be.
    let drawnAtPress: Set<String>
    /// The service could not say whether it saved the message.
    var unknown = false

    init(
        number: Int, text: String, skill: SkillName?, attachments: [Attachment],
        links: [DraftLink], replaces: ItemId?, closes: ItemId?,
        picked: [String], control: ActControl<SessionSendParams, SessionSendReturns>,
        drawnAtPress: Set<String>
    ) {
        self.number = number
        self.text = text
        self.skill = skill
        self.attachments = attachments
        self.links = links
        self.replaces = replaces
        self.closes = closes
        self.picked = picked
        self.control = control
        self.drawnAtPress = drawnAtPress
    }

    /// Whether the service may hold the message: not once it said that it
    /// saved nothing, or the act ended with nothing sent.
    var mayBeSaved: Bool {
        switch control.state {
        case .refused: unknown
        case .ended: false
        default: true
        }
    }
}

/// A text given back to the composer, with the refusal's message.
public struct GivenBack: Sendable, Equatable {
    /// The text the owner typed.
    public let text: String
    /// The skill the owner had picked for it.
    public let skill: SkillName?
    /// The images and files the owner had added to it.
    public let attachments: [Attachment]
    /// The chats, jobs and saved facts the owner had linked in it.
    public let links: [DraftLink]
    /// Why it was not saved, in the service's words.
    public let refusal: MarkedText?
    /// The number of the send it comes from.
    let send: Int

    @MainActor init(_ send: ChatSend, refusal: MarkedText?) {
        self.send = send.number
        text = send.text
        skill = send.skill
        attachments = send.attachments
        links = send.links
        self.refusal = refusal
    }
}

/// A message the service holds of a chat, as a send's row is matched
/// against: its id, its text, the ids of its images and files, its links, and
/// where it was typed.
struct HeldMessage: Equatable {
    let id: String
    let text: String
    let picked: [String]
    let images: [String]
    let files: [String]
    let links: [String]
    let sentFrom: Place
}

/// The chat's messages the store holds, from its timeline and the inbox,
/// oldest first.
@MainActor func heldMessages(in store: Store, of session: SessionId) -> [HeldMessage] {
    let items = store.timelines[session]?.items ?? []
    let saved = items.compactMap { item -> MessageItem? in
        guard case .message(let message) = item else { return nil }
        return message
    }
    let waiting = store.waiting.filter { $0.session.id == session }.map(\.message)
    return (saved + waiting).map {
        HeldMessage(
            id: $0.id.rawValue, text: $0.text.text, picked: ($0.picked ?? []).map(\.text),
            images: ($0.images ?? []).map(\.blob.id),
            files: ($0.files ?? []).map(\.blob.id),
            links: ($0.links ?? []).map { thingLink($0.thingKind, $0.id) }, sentFrom: $0.sentFrom)
    }
}

@MainActor private func messageIds(in store: Store, of session: SessionId) -> Set<String> {
    Set(heldMessages(in: store, of: session).map(\.id))
}

/// The rows of the sends not yet drawn from the service's record, in the
/// order they were pressed.
@MainActor func sendRows(_ sends: [ChatSend], held: [HeldMessage]) -> [MessageRow] {
    let heldIds = Set(held.map(\.id))
    // The ids the service gave, so a message matched by its text is never
    // one of these.
    var claimed = Set(sends.compactMap { $0.control.result?.message.rawValue })
    var rows: [MessageRow] = []
    for send in sends {
        let moment = sendMoment(send, heldIds: heldIds)
        guard let moment else { continue }
        if moment == .notConfirmed || moment == .notKnown,
            let match = firstMatch(of: send, in: held, claimed: claimed)
        {
            // The first such arrival is this message.
            claimed.insert(match)
            continue
        }
        let id = send.control.result?.message.rawValue ?? "sending:\(send.number)"
        rows.append(
            MessageRow(
                id: id, text: .typed(RecordText(send.text)),
                picked: send.picked.map { .typed(RecordText($0)) },
                images: send.attachments.compactMap(\.image),
                files: send.attachments.compactMap(\.file), links: send.links.map(\.thing),
                moment: moment, skill: send.skill, about: nil,
                send: send.number, replaces: send.replaces))
    }
    return rows
}

/// Where a send is, or nil once its row is no longer drawn: the record
/// drew it, or the send ended with nothing to show.
@MainActor private func sendMoment(_ send: ChatSend, heldIds: Set<String>) -> MessageMoment? {
    switch send.control.state {
    case .ready, .sending, .confirming, .proving, .held:
        return .sending
    case .done:
        guard let result = send.control.result, !heldIds.contains(result.message.rawValue) else {
            return nil
        }
        return result.kept ? .kept : .sent
    case .notConfirmed:
        return .notConfirmed
    case .refused:
        return send.unknown ? .notKnown : nil
    case .ended:
        return nil
    }
}

/// The first message typed on this Mac with the send's text, images, files and
/// links that arrived after the press and is no other send's.
private func firstMatch(of send: ChatSend, in held: [HeldMessage], claimed: Set<String>)
    -> String?
{
    held.first { message in
        message.sentFrom == .mac && message.text == send.text && message.picked == send.picked
            && message.images == imageIds(of: send.attachments) ?? []
            && message.files == fileIds(of: send.attachments) ?? []
            && message.links == linkIds(of: send.links) ?? []
            && !send.drawnAtPress.contains(message.id) && !claimed.contains(message.id)
    }?.id
}
