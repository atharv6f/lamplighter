// A fixture's records put straight into a store, with no link: what the
// gallery and the screens' state tests draw from. Each table goes in through
// the store's own functions for an arrival, so a store filled from a fixture
// is one the link could have filled.

import Core
import Foundation
import LinkRecords

extension FixtureRecords {
    /// Puts the records into an empty store, with the hello they came under.
    /// The store counts as caught up when `caughtUp` says so.
    @MainActor public func fill(_ store: Store, hello: LinkHelloReturns, caughtUp: Bool) {
        // Every table is written at one place, the snapshot's, so no change
        // counts as newer than another and nothing closes a question.
        let place: Pos = 1
        store.applyHello(hello)
        if let status {
            store.applySnapshot(
                WatchOpenReturns(
                    headPos: place, startOver: false, status: status, questions: questions,
                    attention: attention, waiting: waiting, revs: [:]))
        }
        let changes: [Change] =
            sessions.map { .session(SessionChange(session: $0)) }
            + runs.map { .run(RunChange(run: $0)) }
            + notices.map { .notice(NoticeChange(notice: $0)) }
        store.applyChanges(
            WatchChangesParams(
                pos: place, at: Time(Date(timeIntervalSince1970: 0)), changes: changes))
        store.applyRead(
            FolderListReturns(folders: folders, rev: Rev(rawValue: "fixture"), atPos: place))
        store.applyRead(
            OperationListReturns(
                operations: operations, rev: Rev(rawValue: "fixture"), atPos: place))
        if let keys {
            store.applyRead(KeyListReturns(keys: keys, anchors: [], proofs: [], atPos: place))
        }
        for (session, items) in timelines.sorted(by: { $0.key < $1.key }) {
            let id = SessionId(rawValue: session)
            _ = store.openTimeline(of: id)
            store.applyNewestPage(
                SessionTimelineReturns(items: items, runs: [], earlier: nil, atPos: place), of: id)
        }
        if caughtUp {
            store.applyCaughtUp(WatchCaughtUpParams(pos: place))
        }
    }
}

extension Fixture {
    /// The source's store, filled from the fixture as its watcher says.
    @MainActor public func filledStore() -> Store {
        let store = Store()
        records.fill(store, hello: hello, caughtUp: watcher.caughtUp)
        return store
    }
}

extension Fixture {
    /// The shell's frame for a picture: the fixture's records straight in the
    /// store of a source with no link, its reads held as their answers, its
    /// route open, what only the views hold, the clock at its time, and
    /// services that reach nothing. The act runner is there, as in the app,
    /// so the controls draw as the canvas draws them, and none on the
    /// reader's pages. Nothing is sent: the source's link is never opened, so
    /// a read the fixture does not answer stays as it is, and no act can go.
    @MainActor public func pictureFrame() -> ShellFrame {
        let clock = HandClock(startingAt: now.date, zone: FixtureClock.zoneName)
        let source = Source(
            role: hello.role, transport: PipeTransport(listeningOn: []), clock: clock,
            log: LogList(), appVersion: "fixture")
        records.fill(source.store, hello: hello, caughtUp: watcher.caughtUp)
        source.loader.holdAnswers(reads.map(\.held))
        let switches = AppSwitches(settings: SettingsTable())
        setSwitches(in: switches)
        // A picture draws the trial copy's entry as the owner first sees it,
        // and its switches as they start, but for the one its `local` names.
        let services = ShellServices.reachingNothing(
            shell: shellSource, at: route.route, trial: TrialEntry(state: .off, open: {}),
            switches: switches, appVersion: "fixture",
            ids: CountingIds())
        let state = watcher.state
        let acts =
            self.source == .reader
            ? nil
            : ActRunner(
                client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
                presence: ScriptedPresence(), signer: KeysInMemory(),
                maySend: { act in state.maySend(act, offered: source.store.facts).sends })
        return ShellFrame(
            source: source, shell: shellSource, state: state, main: source, acts: acts,
            navigation: navigation, clock: clock, services: services, local: local)
    }

    /// Sets the switches the owner left as the fixture's `local` says. A jobs
    /// page shows the week by `jobs.week`, and a memory page its facts by date
    /// by `memory.byDate`.
    @MainActor func setSwitches(in switches: AppSwitches) {
        if case .bool(let asWeek) = local["jobs.week"] { switches.set(.jobsAsWeek, to: asWeek) }
        if case .bool(let byDate) = local["memory.byDate"] {
            switches.set(.memoryByDate, to: byDate)
        }
        // A fixture of a set-up's step is part way through it, so its presses
        // go on to the next one.
        if case .setUp = route.route { switches.set(.settingUp, to: true) }
    }

    /// The fixture's route open. A home page whose `local` names a start in
    /// `home.start` opens with that start chosen, as if the
    /// owner had pressed it there.
    @MainActor private var navigation: Navigation {
        let navigation = Navigation(top: route.route)
        if route.route == .home, case .string(let start) = local["home.start"] {
            navigation.openHome(choosing: start)
        }
        return navigation
    }
}

extension FixtureRead {
    /// The read's answer, held for a picture.
    var held: HeldAnswer {
        HeldAnswer(method: method, params: params ?? [:], answer: answer.held)
    }
}

extension FixtureAnswer {
    var held: HeldAnswer.Answer {
        switch self {
        case .result(let result): .result(result)
        case .refused(let refusal): .refused(refusal)
        case .never: .never
        }
    }
}
