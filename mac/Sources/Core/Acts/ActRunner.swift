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
    /// Whether an act may be sent now. The app reads it from the source's
    /// state, so with no link nothing is sent and nothing is kept to send.
    let maySend: @MainActor (CallRow) -> Bool
    /// The controls with an act, told when the Mac goes to sleep.
    private var controls: [WeakControl] = []

    /// Makes the runner of the source whose client this is.
    public init(
        client: LinkClient, ids: any IdSource, clock: any Clock, log: any EventLog,
        maySend: @escaping @MainActor (CallRow) -> Bool
    ) {
        self.client = client
        self.ids = ids
        self.clock = clock
        self.log = log
        self.maySend = maySend
    }

    /// The act of one control, which takes one act at a time.
    public func control<Params, Returns>(for act: Call<Params, Returns>)
        -> ActControl<Params, Returns>
    {
        let control = ActControl(act: act, runner: self)
        controls = controls.filter { $0.control != nil } + [WeakControl(control: control)]
        return control
    }

    /// The Mac is going to sleep. No act whose last press came before it is
    /// sent again by itself.
    public func macWillSleep() {
        for weak in controls {
            weak.control?.macWillSleep()
        }
    }

    /// A new request id, made at the press.
    func newRequest() -> RequestId {
        RequestId(rawValue: ids.newId())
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
    @ObservationIgnored private var sleptSincePress = false
    /// Whether the act was sent again by itself since the owner last pressed.
    @ObservationIgnored private var repeatedSincePress = false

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
        ownerPressed()
        firstSentAt = lastPressAt
        await sendOnItsOwn()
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

    /// The owner pressed "Try again" on an act with no answer. The same act
    /// goes again with the same request id: if the first send was saved, the
    /// service gives its result.
    public func tryAgain() async {
        guard state == .notConfirmed, runner.maySend(act.row) else { return }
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
        enter(.ended(.left))
    }

    func macWillSleep() {
        sleptSincePress = true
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
        let before = state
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
        switch next {
        case .confirming(let challenge):
            waiting = Task { [weak self] in await self?.runOut(challenge) }
        case .notConfirmed:
            waiting = Task { [weak self] in await self?.waitWithNoAnswer() }
        default:
            break
        }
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
        return back && !sleptSincePress && state == .notConfirmed && stillAsShown()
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
