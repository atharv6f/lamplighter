// The one way an act leaves the app. A control hands the runner a named act
// with the params it drew, and draws the state the runner gives back.

import Foundation
import LinkRecords
import Observation
import Ports

/// Sends the acts of one source. The reader has none: the service it reaches
/// takes no act.
@MainActor public final class ActRunner {
    let client: LinkClient
    let clock: any Clock
    private let ids: any IdSource
    private let log: any EventLog
    let presence: any PresenceCheck
    let signer: any KeySigner
    /// Whether an act may be sent now. The app reads it from the source's
    /// state, so with no link nothing is sent and nothing is kept to send.
    let maySend: @MainActor (CallRow) -> Bool
    /// The controls with an act, told when the Mac goes to sleep.
    private var controls: [WeakControl] = []
    /// What the owner typed in each chat and has not sent.
    private var drafts: [SessionId: ChatDraft] = [:]
    /// What the owner typed in the boxes of pages they left to choose a first
    /// model, by the page, so the words are there when they come back.
    var pageDrafts: [PageBoxPlace: String] = [:]
    /// What the owner wrote on the home page for a new chat and has not sent.
    public private(set) lazy var newChat = NewChatDraft(attachments: attachments())
    /// The yeses that wait a few seconds before they are sent. They are kept
    /// here, so one goes on waiting, with its Undo, when its card leaves the page.
    public let held: HeldSends

    /// Makes the runner of the source whose client this is.
    public init(
        client: LinkClient, ids: any IdSource, clock: any Clock, log: any EventLog,
        presence: any PresenceCheck, signer: any KeySigner,
        maySend: @escaping @MainActor (CallRow) -> Bool
    ) {
        self.client = client
        self.ids = ids
        self.clock = clock
        self.log = log
        self.presence = presence
        self.signer = signer
        self.maySend = maySend
        held = HeldSends(clock: clock)
    }

    /// The act of one control, which takes one act at a time.
    public func control<Params, Returns>(for act: Call<Params, Returns>)
        -> ActControl<Params, Returns>
    {
        let control = ActControl(act: act, runner: self)
        controls = controls.filter { $0.control != nil } + [WeakControl(control: control)]
        return control
    }

    /// The images and files beside a draft that goes through this runner.
    public func attachments() -> Attachments {
        Attachments(client: client, ids: ids)
    }

    /// What the owner typed in a chat and has not sent: the same one each
    /// time the chat opens, and at the first with these words in it.
    func draft(of session: SessionId, typed: String) -> ChatDraft {
        if let held = drafts[session] { return held }
        let draft = ChatDraft(text: typed, attachments: attachments())
        drafts[session] = draft
        return draft
    }

    /// Whether the owner wrote a message they have not sent, in a chat or for
    /// a new one, or said a yes that still waits. It is held in memory only,
    /// so it goes when the app closes.
    public var holdsUnsent: Bool {
        newChat.isWritten || held.isWaiting || !pageDrafts.isEmpty
            || drafts.values.contains { $0.isWritten }
    }

    /// The Mac is going to sleep. No act whose last press came before it is
    /// sent again by itself.
    public func macWillSleep() {
        held.stopAll()
        for weak in controls {
            weak.control?.macWillSleep()
        }
    }

    /// The proof the table picks for what the service takes. Only the main
    /// source asks this Mac which keys it holds, since only it signs.
    public func pick(accepts: [ProofKind]) async -> ProofPick {
        let held =
            accepts.contains(.signature) && client.role == .service ? await signer.heldKeys() : []
        return pickProof(
            accepts: accepts, source: client.role, enrolled: client.store.enrolledKeys,
            heldByThisMac: held)
    }

    /// A new request id, made at the press.
    func newRequest() -> RequestId {
        RequestId(rawValue: ids.newId())
    }

    /// The id of a new comment: `c-` and twelve hex digits.
    func newComment() -> CommentId {
        let digits = ids.newId().filter { "0123456789abcdef".contains($0) }
        return CommentId(
            rawValue: "c-" + String((String(repeating: "0", count: 12) + digits).suffix(12)))
    }

    /// Logs a refusal that means the app sent what it should not have, with
    /// the call's name and the reason, both words of the contract.
    func logFault(_ act: CallRow, reason: String) {
        log.record(
            LogEvent(
                "act_not_taken",
                [LogField("call", .word(act.name)), LogField("reason", .word(reason))]))
    }
}

/// A control the runner tells of the Mac's sleep.
@MainActor protocol SleepingMac: AnyObject {
    func macWillSleep()
}

/// A control, held so that the runner does not keep it.
private struct WeakControl {
    weak var control: (any SleepingMac)?
}

/// One control's act: what the owner pressed, and where it is.
///
/// While its act is not at an end, the control takes no second press. A new
/// press is a new act with a new request id. "Try again" after no answer is
/// not a new press: it sends the same act with the same id.
@MainActor @Observable
public final class ActControl<
    Params: Codable & Sendable, Returns: Codable & Sendable
>: SleepingMac {
    /// Where the act is.
    public private(set) var state: ActState = .ready
    /// The service's result, once the act is done.
    public private(set) var result: Returns?
    /// Whether "Try again" is offered while the act is not confirmed. It is
    /// not once a proof that travelled in the act's own params is gone.
    public private(set) var canTryAgain = true
    /// Whether the last ask for a proof found this Mac cannot give it, so
    /// the card says so.
    public private(set) var proofNotPossible = false
    /// The card of the challenge the act waits on. It is made when the
    /// service asks, kept through the press that confirms and its answer,
    /// and dropped once the act is at an end.
    public private(set) var card: ChallengeCard?

    @ObservationIgnored private let act: Call<Params, Returns>
    @ObservationIgnored private let runner: ActRunner
    /// The act as it is sent each time: the params drawn at the press, its
    /// request id, and the confirmation once there is one.
    @ObservationIgnored private var pressed: PressedAct<Params>?
    /// Counts the sends of the act, so an answer to an earlier one cannot
    /// move the state on after the act has moved past it.
    @ObservationIgnored private var sends = 0
    /// The wait that belongs to the state, such as a challenge running out.
    @ObservationIgnored private var waiting: Task<Void, Never>?
    /// Whether the record the press was made on still has the mark of what
    /// was shown, as the page that drew it says.
    @ObservationIgnored private var stillAsShown: @MainActor () -> Bool = { true }
    /// When the act was first sent, and when the owner last pressed for it,
    /// on the clock that keeps running in sleep.
    @ObservationIgnored private var firstSentAt = 0.0
    @ObservationIgnored private var lastPressAt = 0.0
    /// Whether the Mac slept since the owner last pressed for the act.
    @ObservationIgnored private(set) var sleptSincePress = false
    /// Whether the act was sent again by itself since the owner last pressed.
    @ObservationIgnored private var repeatedSincePress = false
    /// Where the state goes back to if the proof is not given, and when the
    /// prompt is taken back because the challenge or question ran out.
    @ObservationIgnored private var beforeProving: ActState = .ready
    @ObservationIgnored private var provingUntil = Time(Date(timeIntervalSince1970: 0))
    /// Counts the asks for a proof, so an answer to one that was taken back
    /// is dropped unsent.
    @ObservationIgnored private var provings = 0
    /// Where the proof held for the act travels, while one is held.
    @ObservationIgnored private var proofIn: ProofPlace?
    @ObservationIgnored private var proofExpiry: Task<Void, Never>?

    init(act: Call<Params, Returns>, runner: ActRunner) {
        self.act = act
        self.runner = runner
    }

    /// The owner pressed, with the params as the page drew them, its marks
    /// of what was shown among them. `stillAsShown` says whether the record
    /// the press was made on still has those marks. It returns once the act
    /// has an answer, or none.
    public func press(
        _ params: Params, stillAsShown: @escaping @MainActor () -> Bool = { true }
    ) async {
        guard state.isAtAnEnd else { return }
        result = nil
        guard runner.maySend(act.row) else {
            enter(.ended(.notSent))
            return
        }
        pressed = PressedAct(params: params, request: runner.newRequest(), confirm: nil)
        self.stillAsShown = stillAsShown
        newAct()
        await sendOnItsOwn()
    }

    /// The owner pressed yes on a strong question: the proof comes first,
    /// then the act goes with the proof in its own params. `params` puts the
    /// proof into the params the page drew. `holding` waits before the act is
    /// sent, and gives false when it is not to be sent after all.
    public func press(
        proving ask: ProofAsk, until expiresAt: Time,
        holding: (@MainActor () async -> Bool)? = nil,
        _ params: @escaping @MainActor (Proof) -> Params,
        stillAsShown: @escaping @MainActor () -> Bool = { true }
    ) async {
        guard state.isAtAnEnd else { return }
        result = nil
        guard runner.maySend(act.row) else {
            enter(.ended(.notSent))
            return
        }
        let request = runner.newRequest()
        self.stillAsShown = stillAsShown
        newAct()
        guard let proof = await prove(ask, until: expiresAt, backTo: .ended(.cancelled)) else {
            return
        }
        await sendProved(params(proof), request: request, holding: holding)
    }

    /// The owner pressed an answer that needs no proof. `holding` is as above, and
    /// what it waits for ends at `expiresAt` too.
    public func press(
        _ params: Params, until expiresAt: Time, holding: (@MainActor () async -> Bool)?,
        stillAsShown: @escaping @MainActor () -> Bool = { true }
    ) async {
        guard let holding else {
            await press(params, stillAsShown: stillAsShown)
            return
        }
        guard state.isAtAnEnd else { return }
        result = nil
        guard runner.maySend(act.row) else {
            enter(.ended(.notSent))
            return
        }
        self.stillAsShown = stillAsShown
        beforeProving = .ended(.cancelled)
        provingUntil = expiresAt
        let request = runner.newRequest()
        newAct()
        guard await waitedOut(holding) else { return }
        pressed = PressedAct(params: params, request: request, confirm: nil)
        firstSentAt = runner.clock.elapsed()
        // The seconds it waited are no part of the time for a repeat by itself.
        lastPressAt = firstSentAt
        await sendOnItsOwn()
    }

    /// Sends an act with a new proof in its own params, once it has waited out
    /// the seconds in which the owner can take it back, if it has any.
    private func sendProved(
        _ params: Params, request: RequestId, holding: (@MainActor () async -> Bool)?
    ) async {
        if let holding {
            guard await waitedOut(holding) else { return }
        }
        pressed = PressedAct(params: params, request: request, confirm: nil)
        holdProof(in: .params)
        firstSentAt = runner.clock.elapsed()
        await sendOnItsOwn()
    }

    /// Waits before the act is sent. False when it is not to be sent after all,
    /// and the act has then ended.
    private func waitedOut(_ holding: @MainActor () async -> Bool) async -> Bool {
        enter(.held)
        let mayGo = await holding()
        // It ended meanwhile, as when the link dropped.
        guard state == .held else { return false }
        guard mayGo, stillAsShown() else {
            enter(.ended(mayGo ? .recordChanged : .cancelled))
            return false
        }
        return true
    }

    /// The owner pressed the confirming control of a challenge whose level
    /// is a press. The same act is sent again, with the same request id.
    public func confirm() async {
        guard case .confirming(let challenge) = state, challenge.level == .press,
            runner.maySend(act.row), let held = pressed
        else { return }
        pressed = PressedAct(
            params: held.params, request: held.request,
            confirm: Confirm(challenge: challenge.id))
        ownerPressed()
        await sendOnItsOwn()
    }

    /// The owner pressed the confirming control of a strong challenge. The
    /// Mac's check is asked for the proof the table picked, and the same act
    /// goes again with the same request id and the proof in `confirm`.
    public func confirm(proving ask: ProofAsk) async {
        guard case .confirming(let challenge) = state, challenge.level == .strong,
            runner.maySend(act.row), pressed != nil
        else { return }
        ownerPressed()
        let proof = await prove(
            ask, until: challenge.expiresAt, backTo: .confirming(challenge))
        guard let proof, let held = pressed else { return }
        pressed = PressedAct(
            params: held.params, request: held.request,
            confirm: Confirm(challenge: challenge.id, proof: proof))
        holdProof(in: .confirm)
        await sendOnItsOwn()
    }

    /// The owner pressed the card's confirming control. It goes only when
    /// the card takes the press: a press-level challenge goes again with the
    /// challenge, and a strong one asks for the proof the table picked first.
    public func pressConfirming() async {
        guard let card, card.confirming(state) == .enabled else { return }
        switch (card.challenge.level, card.pick) {
        case (.press, _):
            await confirm()
        case (.strong, let pick?):
            let reason = reasonLine(
                card.lines.first, otherwise: QuestionWords.promptReason,
                source: runner.client.role)
            await confirm(
                proving: ProofAsk(pick: pick, signing: card.challenge.sign, reason: reason))
        default:
            return
        }
    }

    /// The record under the card changed. A prompt that is up is taken
    /// back, or a yes that waits is dropped, and the act ends.
    public func recordChanged() {
        switch state {
        case .proving: takeBack(ending: .recordChanged)
        case .held: enter(.ended(.recordChanged))
        default: break
        }
    }

    /// The owner pressed "Try again" on an act with no answer. The same act
    /// goes again with the same request id: if the first send was saved, the
    /// service gives its result.
    public func tryAgain() async {
        guard state == .notConfirmed, canTryAgain, runner.maySend(act.row) else { return }
        ownerPressed()
        await sendOnItsOwn()
    }

    /// The owner pressed "See what was saved": the act is forgotten, and the
    /// screen reads its reads again.
    public func seeWhatWasSaved() {
        guard state == .notConfirmed else { return }
        enter(.ended(.forgotten))
    }

    /// The owner cancelled the challenge.
    public func cancel() {
        guard case .confirming = state else { return }
        enter(.ended(.cancelled))
    }

    /// The owner left the page. Nothing is confirmed, or sent again, on a
    /// page the owner is not looking at.
    public func leave() {
        guard !state.isAtAnEnd else { return }
        if state == .proving {
            takeBack(ending: .left)
        } else {
            enter(.ended(.left))
        }
    }

    /// The Mac is going to sleep: no repeat by itself, and a proof is
    /// dropped at once.
    func macWillSleep() {
        sleptSincePress = true
        dropProof()
    }

    private func newAct() {
        ownerPressed()
        firstSentAt = lastPressAt
        canTryAgain = true
        proofNotPossible = false
    }

    private func ownerPressed() {
        lastPressAt = runner.clock.elapsed()
        sleptSincePress = false
        repeatedSincePress = false
    }

    /// Sends, and waits for the answer. A caller whose task is cancelled
    /// stops waiting, and the send goes on: an answer on its way never turns
    /// into no answer because a view went away.
    private func sendOnItsOwn() async {
        let answered = OnceSignal()
        startSending { answered.fire() }
        await answered.wait()
    }

    /// Moves to sending in the same turn as the press, so a second press in
    /// that turn finds the act on its way, and sends in a task of its own.
    private func startSending(then: @escaping @MainActor () -> Void = {}) {
        // A send that never leaves after a proof goes back to where the
        // proof was asked from.
        let before = state == .proving || state == .held ? beforeProving : state
        enter(.sending)
        sends += 1
        let number = sends
        Task {
            await send(number, before: before)
            then()
        }
    }

    private func send(_ number: Int, before: ActState) async {
        guard let pressed, number == sends, state == .sending else { return }
        let answer = await runner.client.sendAct(
            act, pressed.params, request: pressed.request, confirm: pressed.confirm
        ) { [weak self] returns in
            self?.took(returns)
        }
        guard number == sends, state == .sending else { return }
        take(answer, before: before)
    }

    /// The result, also when it comes after the call's time ran out: any
    /// answer to the request id is the act's.
    private func took(_ returns: Returns) {
        guard state == .sending || state == .notConfirmed else { return }
        result = returns
        enter(.done)
    }

    private func take(_ answer: CallAnswer<Returns>, before: ActState) {
        switch answer {
        case .answered:
            break
        case .refused(let refused):
            if refused.reason == "confirmation_needed", let challenge = refused.challenge {
                enter(.confirming(challenge))
                return
            }
            let shown = refusal(refused)
            if shown.shows == .didNotWork {
                runner.logFault(act.row, reason: refused.reason)
            }
            enter(.refused(shown))
        case .notDecoded:
            enter(.refused(unreadableAnswer()))
        case .noAnswer:
            enter(.notConfirmed)
        case .notLinked:
            // Nothing left the app, so the act is where it was before. A
            // first press goes nowhere.
            enter(before.isAtAnEnd ? .ended(.notSent) : before)
        }
    }

    /// Moves to the state, ending the last state's wait and starting the
    /// new one's.
    private func enter(_ next: ActState) {
        waiting?.cancel()
        waiting = nil
        state = next
        if next.isAtAnEnd {
            dropProof()
            card = nil
        }
        switch next {
        case .confirming(let challenge):
            // Back from a proof that was not given, the card is the same one,
            // with the lines the owner already read whole.
            if card?.challenge.id != challenge.id {
                card = newCard(challenge)
            }
            waiting = Task { [weak self] in await self?.runOut(challenge) }
        case .proving, .held:
            let until = provingUntil
            waiting = Task { [weak self] in await self?.watchWhileProving(until) }
        case .notConfirmed:
            waiting = Task { [weak self] in await self?.waitWithNoAnswer() }
        default:
            break
        }
    }

    /// The card for a new challenge. A strong one finds its proof once, as
    /// the card is made.
    private func newCard(_ challenge: Challenge) -> ChallengeCard {
        let card = ChallengeCard(challenge: challenge, client: runner.client, clock: runner.clock)
        if challenge.level == .strong {
            Task { [runner] in card.picked(await runner.pick(accepts: challenge.accepts)) }
        }
        return card
    }

    /// Sends the act once more by itself if the link comes back in time,
    /// and forgets it once "Try again" has been offered for its whole time.
    private func waitWithNoAnswer() async {
        if await mayRepeat() {
            repeatedSincePress = true
            // Sending ends this task, which is the wait of the state it leaves.
            startSending()
            return
        }
        let left = firstSentAt + Limits.tryAgainSeconds - runner.clock.elapsed()
        guard await runner.clock.wait(seconds: left), state == .notConfirmed else { return }
        enter(.ended(.forgotten))
    }

    /// Whether the one repeat by itself may go: within 10 seconds of the
    /// owner's last press, with no sleep in between, the link back and the
    /// act allowed, and the record still as the owner saw it.
    private func mayRepeat() async -> Bool {
        guard !repeatedSincePress, !sleptSincePress else { return false }
        let left = lastPressAt + Limits.actRepeatSeconds - runner.clock.elapsed()
        let row = act.row
        let back = await holds(within: left, clock: runner.clock) { [runner] in
            // Whether the act may be sent is read first and always: it is the
            // observed part, whose change wakes the wait.
            let allowed = runner.maySend(row)
            return allowed && runner.client.isConnected
        }
        return back && !sleptSincePress && state == .notConfirmed && pressed != nil
            && stillAsShown()
    }

    /// Asks the Mac's check for the proof. It gives nil, and the state goes
    /// back, when the owner cancels or this Mac cannot give it. A proof that
    /// arrives after its prompt was taken back is dropped unsent.
    private func prove(_ ask: ProofAsk, until expiresAt: Time, backTo: ActState) async -> Proof? {
        beforeProving = backTo
        provingUntil = expiresAt
        proofNotPossible = false
        provings += 1
        let number = provings
        enter(.proving)
        let result = await obtainProof(ask, presence: runner.presence, signer: runner.signer)
        guard number == provings, state == .proving else { return nil }
        switch result {
        case .proof(let proof):
            return proof
        case .cancelled:
            enter(backTo)
        case .notPossible:
            proofNotPossible = true
            enter(backTo)
        }
        return nil
    }

    /// Takes the prompt back when the link drops or the time runs out. A yes
    /// that waits ends the same way, with no prompt to take back.
    private func watchWhileProving(_ until: Time) async {
        let left = until.date.timeIntervalSince(runner.clock.now())
        let row = act.row
        let dropped = await holds(within: left, clock: runner.clock) { [runner] in
            // The observed part is read first and always, so its change
            // wakes the wait.
            let allowed = runner.maySend(row)
            return !allowed || !runner.client.isConnected
        }
        guard !Task.isCancelled else { return }
        let ending: ActEnd = dropped ? .linkDropped : .ranOut
        switch state {
        case .proving: takeBack(ending: ending)
        case .held: enter(.ended(ending))
        default: break
        }
    }

    private func takeBack(ending: ActEnd) {
        enter(.ended(ending))
        let (presence, signer) = (runner.presence, runner.signer)
        Task { await takeBackPrompt(presence: presence, signer: signer) }
    }

    /// Holds the proof for the act's sends, for 10 seconds at most from its
    /// arrival.
    private func holdProof(in place: ProofPlace) {
        proofIn = place
        let clock = runner.clock
        proofExpiry = Task { [weak self] in
            guard await clock.wait(seconds: Limits.proofHeldSeconds), !Task.isCancelled else {
                return
            }
            self?.dropProof()
        }
    }

    /// Lets go of the proof. An act whose proof was in `confirm` can still go
    /// again without it; one whose proof was in its params cannot.
    private func dropProof() {
        proofExpiry?.cancel()
        proofExpiry = nil
        guard let place = proofIn else { return }
        proofIn = nil
        switch place {
        case .confirm:
            if let held = pressed {
                pressed = PressedAct(params: held.params, request: held.request, confirm: nil)
            }
        case .params:
            pressed = nil
            canTryAgain = false
        }
    }

    /// Ends the act when the challenge runs out by the app's clock.
    private func runOut(_ challenge: Challenge) async {
        let left = challenge.expiresAt.date.timeIntervalSince(runner.clock.now())
        guard await runner.clock.wait(seconds: left), state == .confirming(challenge) else {
            return
        }
        enter(.ended(.ranOut))
    }
}

/// An act as it is sent each time.
private struct PressedAct<Params: Sendable>: Sendable {
    let params: Params
    let request: RequestId
    let confirm: Confirm?
}
