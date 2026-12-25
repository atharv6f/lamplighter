// The trial app's core: a fixture played by the scripted link, or the trial
// copy on its socket. Only the trial app holds it, so the owner's app has no
// way to read a launch argument or a fixture.

import Core
import Foundation
import LinkRecords
import Ports

/// How the trial app was started.
public enum TrialLaunch: Sendable, Equatable {
    /// On the fixture in this file, played by the scripted link.
    case fixture(path: String)
    /// On every fixture in this folder, one at a time, stepped through from
    /// the trial app's Fixture menu.
    case fixtures(folder: String)
    /// On the trial copy, walking the routes of the walk in this file.
    case walk(path: String)
    /// On the trial copy, whose socket is in the owner's home folder.
    case trialCopy
}

/// Reads the trial app's launch arguments: `--fixture` and a file,
/// `--fixtures` and a folder, `--walk` and a file, or none for the trial
/// copy. Anything else is not the trial app's and changes nothing, since
/// macOS hands every app arguments of its own.
public func trialLaunch(_ arguments: [String]) -> TrialLaunch {
    if let path = value(after: "--fixture", in: arguments) {
        return .fixture(path: path)
    }
    if let folder = value(after: "--fixtures", in: arguments) {
        return .fixtures(folder: folder)
    }
    if let path = value(after: "--walk", in: arguments) {
        return .walk(path: path)
    }
    return .trialCopy
}

/// Whether the trial app on a fixture asks the Mac's own Touch ID prompt,
/// started with `--touch-id`, so the owner can read the prompt and answer
/// it. Without it a fixture's yes is answered by a stand-in, as in the
/// pictures and the UI tests, where no one is at the Mac.
public func trialAsksTouchID(_ arguments: [String]) -> Bool {
    arguments.contains("--touch-id")
}

/// The argument after a flag, if the flag has one.
private func value(after flag: String, in arguments: [String]) -> String? {
    guard let at = arguments.firstIndex(of: flag), arguments.indices.contains(at + 1) else {
        return nil
    }
    return arguments[at + 1]
}

/// The trial copy's socket, in the owner's home folder.
public func trialCopySocket(files: any FileFacts) -> String {
    (files.homeFolder() ?? "") + "/.lamplighter-trial/service.sock"
}

/// The trial app's core: one source with the role `trial`, its act runner,
/// and the shell's place.
@MainActor public final class TrialShell {
    /// The trial copy, or the fixture's service.
    public let source: Source
    /// The source's act runner.
    public let acts: ActRunner
    /// Where the shell is in the window.
    public let navigation = Navigation()
    /// The fixture, when the app plays one.
    public let fixture: Fixture?
    /// The trial app's own switches, kept in memory: the owner's are the
    /// owner's app's. Developer starts shown, since the trial app is where
    /// its pages are tried, and its switch hides it.
    public let switches: AppSwitches = {
        let table = SettingsTable()
        table.set(.showDeveloper, to: true)
        return AppSwitches(settings: table)
    }()
    private let clock: any Clock
    private let ids: any IdSource
    /// The owner's home folder, on the trial copy only: a fixture knows none.
    private let homeFolder: String?
    /// The tries to link again, from the first `open` on.
    private var relinking: Task<Void, Never>?
    /// When each reply or notice row the trial copy's pages draw counts as
    /// seen, which sends its receipt to the copy, as the owner's app does
    /// for its service. Without it a reply stays unsent in the copy's
    /// outbox, and its chat can never be deleted. A fixture's pages are
    /// given none, so a picture sends no receipt.
    public private(set) lazy var seen: SeenTracker = SeenTracker(clock: clock) {
        [weak self] outId, source in
        guard let self, source === self.source else { return }
        receipts.seen(outId)
    }
    /// The trial copy's receipts.
    private lazy var receipts: Receipts = Receipts(runner: acts) { [weak self] outId in
        guard let self else { return false }
        return seen.isSeen(outId, from: source)
    }

    /// The trial app on a fixture, on a clock that starts at the fixture's
    /// time. Every port that would reach the Mac is a fake, but for the
    /// presence check when one is given: the Mac's own, for the owner to
    /// read its prompt. With a file to record into, every line to and from
    /// the fixture's link is written there. The owner's home folder, when
    /// given, makes a folder typed as `~/...` a whole path, as in the
    /// owner's app, so a recorded request is one the app would send.
    public convenience init(
        fixture: Fixture, clock: any Clock, presence: any PresenceCheck = ScriptedPresence(),
        recordingInto file: String? = nil, homeFolder: String? = nil
    ) {
        let link = ScriptedLink(fixture: fixture)
        let transport: any LineTransport =
            if let file { RecordingTransport(wrapping: link, path: file) } else { link }
        self.init(
            transport: transport, clock: clock, ids: CountingIds(),
            log: LogList(), presence: presence, signer: KeysInMemory(),
            fixture: fixture, homeFolder: homeFolder)
        navigation.openTop(fixture.route.route)
    }

    /// The trial app on the trial copy, with the Mac's adapters. The
    /// owner's home folder, when read, makes a folder typed as `~/...` one
    /// the copy can write in, as in the owner's app.
    public convenience init(
        transport: any LineTransport, clock: any Clock, ids: any IdSource, log: any EventLog,
        presence: any PresenceCheck, signer: any KeySigner, homeFolder: String? = nil
    ) {
        self.init(
            transport: transport, clock: clock, ids: ids, log: log, presence: presence,
            signer: signer, fixture: nil, homeFolder: homeFolder)
    }

    private init(
        transport: any LineTransport, clock: any Clock, ids: any IdSource, log: any EventLog,
        presence: any PresenceCheck, signer: any KeySigner, fixture: Fixture?,
        homeFolder: String? = nil
    ) {
        log.record(LogEvent(testKitMarker))
        let source = Source(
            role: .trial, transport: transport, clock: clock, log: log, appVersion: "trial")
        self.source = source
        self.fixture = fixture
        self.clock = clock
        self.ids = ids
        self.homeFolder = homeFolder
        let state = { [fixture] () -> WatcherState in
            fixture?.watcher.state ?? .linkedState(of: source.store)
        }
        acts = ActRunner(
            client: source.client, ids: ids, clock: clock, log: log, presence: presence,
            signer: signer,
            maySend: { act in state().maySend(act, offered: source.store.facts).sends })
        // As the fixture's picture does, or its reads would be another view's.
        fixture?.setSwitches(in: switches)
        source.sessionDeleted = { [navigation] session in navigation.sessionDeleted(session) }
    }

    /// Links to the source, and keeps the trial copy linked for the app's
    /// whole run. It
    /// returns after the first try; a trial copy that is not there yet, or
    /// whose link drops, as when the copy is started again, is tried again
    /// a little later each time, from a quarter of a second up to five, as
    /// the owner's watcher does. Until it links the window says so.
    public func open(socket: String) async {
        let linkedNow = await link(to: socket)
        // A fixture's link never drops.
        guard fixture == nil else { return }
        relinking = Task { [weak self] in
            await self?.keepLinked(to: socket, linkedNow: linkedNow)
        }
    }

    /// Passes the Mac's events to the tracker of rows seen, and sleep to the
    /// act runner, which drops any proof it holds, until they end.
    public func followMacEvents(_ events: any MacEvents) async {
        while let event = await events.next() {
            seen.macEvent(event)
            if event == .willSleep {
                acts.macWillSleep()
            }
        }
    }

    /// Tries the socket once, and reads what the copy holds once linked.
    private func link(to socket: String) async -> Bool {
        switch await source.client.connect(path: socket) {
        case .linked, .alreadyConnected:
            await source.linked()
            return true
        default:
            return false
        }
    }

    /// Waits for the link to end, or a while after a try that failed, then
    /// tries again, until the app ends.
    private func keepLinked(to socket: String, linkedNow: Bool) async {
        var linked = linkedNow
        var failedTries = 0
        while !Task.isCancelled {
            if linked {
                _ = await source.client.waitForEnd()
                failedTries = 0
            } else {
                let wait = Limits.firstRetrySeconds * Double(1 << min(failedTries, 16))
                failedTries += 1
                guard await clock.wait(seconds: min(wait, Limits.longestRetrySeconds)) else {
                    return
                }
            }
            linked = await link(to: socket)
        }
    }

    /// The shell now. A fixture says which source it draws, the main
    /// source's state and what only the views hold, as its picture draws
    /// them; the trial copy is drawn as itself.
    public var frame: ShellFrame {
        guard let fixture else {
            // The hello's facts stay through a drop, and the store reads as
            // catching up again until the next connection catches up.
            let state: WatcherState =
                source.store.facts == nil ? .connecting : .linkedState(of: source.store)
            return ShellFrame(
                source: source, shell: .trial, state: state, main: source, acts: acts,
                navigation: navigation, clock: clock, services: services(for: .trial))
        }
        let shell = fixture.shellSource
        return ShellFrame(
            source: source, shell: shell, state: fixture.watcher.state, main: source,
            acts: fixture.source == .reader ? nil : acts, navigation: navigation, clock: clock,
            services: services(for: shell), local: fixture.local)
    }

    /// The trial app's services: none that reach the Mac but the receipts
    /// of rows seen on the trial copy and the owner's home folder, and no
    /// way into a trial copy, since the trial app is one.
    private func services(for shell: ShellSource) -> ShellServices {
        .reachingNothing(
            shell: shell, at: navigation.current, trial: nil, switches: switches,
            appVersion: "trial", ids: ids, seen: fixture == nil ? seen : nil,
            homeFolder: homeFolder)
    }

}

extension Fixture {
    /// Which source the fixture's shell is drawn as. A reader is drawn only
    /// while the service is not running, since a time.
    var shellSource: ShellSource {
        switch source {
        case .main: return .main
        case .trial: return .trial
        case .reader:
            guard case .notRunning(let since) = watcher.state else { return .main }
            return .reader(lastAlive: since)
        }
    }
}
