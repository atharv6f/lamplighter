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
    /// owner's app's.
    public let switches = AppSwitches(settings: SettingsTable())
    private let clock: any Clock
    private let ids: any IdSource

    /// The trial app on a fixture, on a clock that starts at the fixture's
    /// time. Every port that would reach the Mac is a fake, but for the
    /// presence check when one is given: the Mac's own, for the owner to
    /// read its prompt. With a file to record into, every line to and from
    /// the fixture's link is written there.
    public convenience init(
        fixture: Fixture, clock: any Clock, presence: any PresenceCheck = ScriptedPresence(),
        recordingInto file: String? = nil
    ) {
        let link = ScriptedLink(fixture: fixture)
        let transport: any LineTransport =
            if let file { RecordingTransport(wrapping: link, path: file) } else { link }
        self.init(
            transport: transport, clock: clock, ids: CountingIds(),
            log: LogList(), presence: presence, signer: KeysInMemory(),
            fixture: fixture)
        navigation.openTop(fixture.route.route)
    }

    /// The trial app on the trial copy, with the Mac's adapters.
    public convenience init(
        transport: any LineTransport, clock: any Clock, ids: any IdSource, log: any EventLog,
        presence: any PresenceCheck, signer: any KeySigner
    ) {
        self.init(
            transport: transport, clock: clock, ids: ids, log: log, presence: presence,
            signer: signer, fixture: nil)
    }

    private init(
        transport: any LineTransport, clock: any Clock, ids: any IdSource, log: any EventLog,
        presence: any PresenceCheck, signer: any KeySigner, fixture: Fixture?
    ) {
        log.record(LogEvent(testKitMarker))
        let source = Source(
            role: .trial, transport: transport, clock: clock, log: log, appVersion: "trial")
        self.source = source
        self.fixture = fixture
        self.clock = clock
        self.ids = ids
        let state = { [fixture] () -> WatcherState in
            fixture?.watcher.state ?? .linkedState(of: source.store)
        }
        acts = ActRunner(
            client: source.client, ids: ids, clock: clock, log: log, presence: presence,
            signer: signer,
            maySend: { act in state().maySend(act, offered: source.store.facts).sends })
        source.sessionDeleted = { [navigation] session in navigation.sessionDeleted(session) }
    }

    /// Links to the source once. A trial copy that is not there leaves the
    /// shell not linked, and the window says so.
    public func open(socket: String) async {
        guard await source.client.connect(path: socket) == .linked else { return }
        await source.linked()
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

    /// The trial app's services: none that reach the Mac, and no way into a
    /// trial copy, since the trial app is one.
    private func services(for shell: ShellSource) -> ShellServices {
        .reachingNothing(
            shell: shell, at: navigation.current, trial: nil, switches: switches,
            appVersion: "trial", ids: ids)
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
