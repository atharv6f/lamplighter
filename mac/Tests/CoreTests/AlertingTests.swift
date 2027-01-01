// The main source's notifications through the notifier: nothing before the
// stream has caught up, the owner's switch, clicks, and taking back.

import Core
import Foundation
import LinkRecords
import Observation
import Ports
import TestKit
import Testing

private let socket = "/made-up/service.sock"

private func json(_ value: some Encodable) -> String {
    String(decoding: (try? JSONEncoder().encode(value)) ?? Data(), as: UTF8.self)
}

private func answer(_ id: Int, _ result: some Encodable) -> [UInt8] {
    Array(#"{"jsonrpc":"2.0","id":\#(id),"result":\#(json(result))}"#.utf8) + [10]
}

private func message(_ method: String, _ params: some Encodable) -> [UInt8] {
    Array(#"{"jsonrpc":"2.0","method":"\#(method)","params":\#(json(params))}"#.utf8) + [10]
}

private func asked(_ pos: Pos, _ id: String, ending: String? = nil) -> WatchChangesParams {
    WatchChangesParams(
        pos: pos, at: Time(Date(timeIntervalSince1970: 1_796_854_504)),
        changes: [
            .item(
                ItemChange(
                    session: SessionId(rawValue: "s1"),
                    item: .question(MadeUp.question(id, session: "s1", ending: ending))))
        ])
}

/// Waits until the condition holds, for five seconds at most.
@MainActor private func waitUntil(_ condition: @MainActor () async -> Bool) async {
    for _ in 0..<1000 where await !condition() {
        try? await Task.sleep(for: .milliseconds(5))
    }
}

/// The owner's settings, as the read of them stands.
@MainActor @Observable private final class SettingsHeld {
    var read: ReadState<SettingsGetReturns> = .loading

    func say(tellQuestions: Bool) {
        read = .loaded(
            SettingsGetReturns(
                settings: OwnerSettings(
                    defaultMode: .auto, defaultThinking: .normal, defaultAnswers: .normal,
                    noticesToPhone: true, traceViewerUp: false, dayFollowsZone: false,
                    tellQuestions: tellQuestions),
                rev: Rev(rawValue: "made-up-rev"), atPos: 3))
    }
}

/// The places the window was opened at, in order.
@MainActor private final class OpenedPlaces {
    var routes: [Route] = []
}

/// The main source's client on a pipe, with the alerts of its store running.
@MainActor private final class AlertRig {
    let store = Store()
    let transport = PipeTransport(listeningOn: [socket])
    let client: LinkClient
    let loader: ReadLoader
    let notifier = NotificationList()
    let switches = AppSwitches(settings: SettingsTable())
    let settings = SettingsHeld()
    let alerting: Alerting
    let openedPlaces: OpenedPlaces
    var opened: [Route] { openedPlaces.routes }
    private var running: Task<Void, Never>?
    /// The jobs the service answers with.
    var jobs: [Job] = []

    init(switchedOn: Bool = true) {
        client = LinkClient(
            store: store, transport: transport,
            clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
            log: LogList(), role: .service, appVersion: "0.0.1")
        switches.set(.notifyMe, to: switchedOn)
        settings.say(tellQuestions: true)
        let opened = OpenedPlaces()
        self.openedPlaces = opened
        loader = ReadLoader(
            client: client, store: store,
            clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)))
        let settings = settings
        alerting = Alerting(
            loader: loader, notifier: notifier, switches: switches,
            settings: { settings.read }, ids: CountingIds(),
            open: { opened.routes.append($0) })
        let alerting = alerting
        running = Task { await alerting.run() }
    }

    func stop() {
        running?.cancel()
    }

    /// The next call but the alerts' own read of the jobs, which is answered here.
    private func sentId(_ farEnd: PipeFarEnd) async -> Int? {
        while let line = await farEnd.readLine() {
            guard let object = try? JSONDecoder().decode([String: Json].self, from: Data(line)),
                case .int(let id) = object["id"]
            else { return nil }
            guard object["method"] == .string("job.list") else { return id }
            await farEnd.write(
                answer(
                    id,
                    JobListReturns(
                        jobs: jobs, drafts: [], rev: Rev(rawValue: "made-up"), atPos: 1)))
        }
        return nil
    }

    /// Connects, answering the hello and `watch.open` with an empty snapshot.
    func connect() async -> PipeFarEnd {
        async let connecting = client.connect(path: socket)
        let farEnd = await transport.nextFarEnd()
        if let id = await sentId(farEnd) {
            await farEnd.write(
                answer(
                    id,
                    LinkHelloReturns(
                        protocol: 1, minor: 0, role: .service, capabilities: ["link", "watch"],
                        limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
                        owner: OwnerFacts(phonePaired: false), proofs: [],
                        codeRevision: "made-up")))
        }
        if let id = await sentId(farEnd) {
            await farEnd.write(answer(id, MadeUp.snapshot(head: 10)))
        }
        _ = await connecting
        return farEnd
    }

    /// Writes a line, then waits until the client has taken every line before
    /// it, by a read whose answer comes after.
    func write(_ line: [UInt8], to farEnd: PipeFarEnd) async {
        await farEnd.write(line)
        async let read = client.read(Calls.statusGet, StatusGetParams()) { _ in }
        if let id = await sentId(farEnd) {
            await farEnd.write(
                answer(id, StatusGetReturns(status: MadeUp.status(), revs: [:], atPos: 0)))
        }
        _ = await read
    }

    /// The kinds shown, after a short time for one that should not be there
    /// to come.
    func shownNow() async -> [String] {
        try? await Task.sleep(for: .milliseconds(100))
        return await notifier.shown.map(\.text.whenHidden)
    }

    /// The kinds shown, once at least `count` are, or what is shown when the
    /// wait runs out.
    func shown(atLeast count: Int) async -> [String] {
        await waitUntil { await self.notifier.shown.count >= count }
        // A notification that should not be there would come in this time.
        try? await Task.sleep(for: .milliseconds(50))
        return await notifier.shown.map(\.text.whenHidden)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aQuestionInTheCatchUpRaisesNothing() async {
    let rig = AlertRig()
    let farEnd = await rig.connect()
    await rig.write(message("watch.changes", asked(11, "q1")), to: farEnd)
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 11)), to: farEnd)
    await rig.write(message("watch.changes", asked(12, "q2")), to: farEnd)
    // Only the question after the catch-up is raised.
    #expect(await rig.shown(atLeast: 1) == ["A question is waiting"])
    #expect(await rig.notifier.shown.map(\.token) == ["made-up-id-1"])
    rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func theSameQuestionAfterTheCatchUpRaisesOne() async {
    let rig = AlertRig()
    let farEnd = await rig.connect()
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 10)), to: farEnd)
    await rig.write(message("watch.changes", asked(11, "q1")), to: farEnd)
    #expect(await rig.shown(atLeast: 1) == ["A question is waiting"])
    await rig.write(message("watch.changes", asked(12, "q1", ending: "answered")), to: farEnd)
    await waitUntil { await rig.notifier.shown.isEmpty }
    #expect(await rig.notifier.shown.isEmpty)
    rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func nothingIsShownWhileTheSwitchIsOff() async {
    let rig = AlertRig(switchedOn: false)
    let farEnd = await rig.connect()
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 10)), to: farEnd)
    await rig.write(message("watch.changes", asked(11, "q1")), to: farEnd)
    #expect(await rig.shownNow().isEmpty)
    #expect(await rig.alerting.turnOn() == .allowed)
    #expect(rig.switches.value(of: .notifyMe))
    // What came while it was off raises nothing once it is on.
    await rig.write(message("watch.changes", asked(12, "q2")), to: farEnd)
    #expect(await rig.shown(atLeast: 1).count == 1)
    #expect(await rig.notifier.shown.map(\.token) == ["made-up-id-2"])
    rig.alerting.turnOff()
    #expect(rig.switches.value(of: .notifyMe) == false)
    await rig.write(message("watch.changes", asked(13, "q3")), to: farEnd)
    #expect(await rig.shownNow().count == 1)
    rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatACheckFoundIsSaidWhateverPageIsOpen() async {
    let rig = AlertRig()
    let farEnd = await rig.connect()
    let caughtUp = message("watch.caught_up", WatchCaughtUpParams(pos: 10))
    await rig.write(caughtUp, to: farEnd)
    // The first read of the jobs says what was there already.
    await rig.write(caughtUp, to: farEnd)
    rig.jobs = [ChecksMadeUp.check("lease", found: [("f1", true)])]
    // As the loader does when the service says that the jobs moved.
    async let again: Void = rig.loader.tryAgain(Calls.jobList, JobListParams())
    await rig.write(caughtUp, to: farEnd)
    await rig.write(caughtUp, to: farEnd)
    await again
    #expect(await rig.shown(atLeast: 1) == ["A check found something"])
    rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aKindTheOwnerTurnedOffIsNotShown() async {
    let rig = AlertRig()
    rig.settings.say(tellQuestions: false)
    let farEnd = await rig.connect()
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 10)), to: farEnd)
    await rig.write(message("watch.changes", asked(11, "q1")), to: farEnd)
    #expect(await rig.shownNow().isEmpty)
    rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aQuestionWaitsForTheSettingsAndIsThenShown() async {
    let rig = AlertRig()
    rig.settings.read = .loading
    let farEnd = await rig.connect()
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 10)), to: farEnd)
    #expect(await rig.shownNow().isEmpty)
    await rig.write(message("watch.changes", asked(11, "q1")), to: farEnd)
    #expect(await rig.shownNow().isEmpty)
    // Settings that can't be read turn nothing off.
    rig.settings.read = .failed(.noAnswer)
    #expect(await rig.shown(atLeast: 1) == ["A question is waiting"])
    rig.stop()
}

@MainActor @Test func theSwitchStaysOffWhenTheOwnerDoesNotAllowThem() async {
    let notifier = NotificationList(ownerAnswers: .refused)
    let settings = SettingsTable()
    let switches = AppSwitches(settings: settings)
    let alerting = Alerting(
        loader: LoaderRig().loader, notifier: notifier, switches: switches, settings: { .loading },
        ids: CountingIds(),
        open: { _ in })
    #expect(await alerting.turnOn() == .refused)
    #expect(switches.value(of: .notifyMe) == false)
    #expect(settings.value(of: .notifyMe) == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aClickOpensTheWindowWhereItPoints() async {
    let rig = AlertRig()
    let farEnd = await rig.connect()
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 10)), to: farEnd)
    await rig.write(message("watch.changes", asked(11, "q1")), to: farEnd)
    _ = await rig.shown(atLeast: 1)
    await rig.notifier.click("made-up-id-1")
    await rig.notifier.click("a-token-of-an-earlier-run")
    await waitUntil { rig.opened.count >= 2 }
    #expect(rig.opened == [.chat(SessionId(rawValue: "s1")), .home])
    rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSeenKeyNoticeTakesItsNotificationBack() async {
    let rig = AlertRig()
    let farEnd = await rig.connect()
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 10)), to: farEnd)
    let notice = WatchChangesParams(
        pos: 11, at: Time(Date(timeIntervalSince1970: 1_796_854_504)),
        changes: [.notice(NoticeChange(notice: MadeUp.notice("n1", kind: "key_enrolled")))])
    await rig.write(message("watch.changes", notice), to: farEnd)
    #expect(await rig.shown(atLeast: 1) == ["A confirmation key was set up or removed"])
    rig.alerting.noticeSeen(ItemId(rawValue: "n1"))
    await waitUntil { await rig.notifier.shown.isEmpty }
    #expect(await rig.notifier.shown.isEmpty)
    rig.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func nothingIsRaisedForTheChatInFront() async {
    let rig = AlertRig()
    rig.alerting.front = .chat(SessionId(rawValue: "s1"))
    let farEnd = await rig.connect()
    await rig.write(message("watch.caught_up", WatchCaughtUpParams(pos: 10)), to: farEnd)
    await rig.write(message("watch.changes", asked(11, "q1")), to: farEnd)
    #expect(await rig.shownNow().isEmpty)
    rig.alerting.front = nil
    await rig.write(message("watch.changes", asked(12, "q2")), to: farEnd)
    #expect(await rig.shown(atLeast: 1) == ["A question is waiting"])
    rig.stop()
}

/// A notifier whose owner answers macOS's question only when the test says,
/// so a second press can come while the first ask waits. Every ask waiting
/// gets the answer, so a second ask cannot leave the first one waiting.
private actor OwnerAnswersLater: Notifier {
    private var waiting: [CheckedContinuation<NotificationPermission, Never>] = []
    /// How many times permission was asked.
    private(set) var permissionAsks = 0

    func askPermission() async -> NotificationPermission {
        permissionAsks += 1
        return await withCheckedContinuation { waiting.append($0) }
    }

    func answer(_ permission: NotificationPermission) {
        for ask in waiting {
            ask.resume(returning: permission)
        }
        waiting = []
    }

    func show(_ text: NotificationText, token: String) -> NotificationShowing { .notAllowed }
    func takeBack(token: String) {}
    func nextClick() async -> String? { nil }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressWhileMacOSAsksWaitsForTheSameAnswer() async {
    let notifier = OwnerAnswersLater()
    let switches = AppSwitches(settings: SettingsTable())
    let alerting = Alerting(
        loader: LoaderRig().loader, notifier: notifier, switches: switches, settings: { .loading },
        ids: CountingIds(),
        open: { _ in })
    async let first = alerting.turnOn()
    await waitUntil { await notifier.permissionAsks == 1 }
    async let second = alerting.turnOn()
    // The second press reaches the app before the owner answers.
    try? await Task.sleep(for: .milliseconds(50))
    await notifier.answer(.allowed)
    #expect(await first == .allowed)
    #expect(await second == .allowed)
    #expect(await notifier.permissionAsks == 1)
    #expect(switches.value(of: .notifyMe))
}
