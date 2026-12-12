// The owner's app put together from the ports its `main` built: the main
// source and its watcher, the reader it starts while the service is not
// running, the trial copy the owner may open, the step runner, an act runner
// for each source that may send acts, and the shell's place in the window.

import LinkRecords
import Ports

/// The adapters a running app hands the core, one for each port it uses.
public struct AppPorts {
    /// Opens the link's socket.
    public let transport: any LineTransport
    /// The time, and waits on it.
    public let clock: any Clock
    /// New ids.
    public let ids: any IdSource
    /// The app's log of fixed events.
    public let log: any EventLog
    /// Starts the steps' programs.
    public let commands: any CommandRunner
    /// Facts about paths, and the owner's home folder.
    public let files: any FileFacts
    /// Touch ID or the Mac's password.
    public let presence: any PresenceCheck
    /// This Mac's signing keys.
    public let signer: any KeySigner
    /// The Mac's sleep and waking, and the window's.
    public let events: any MacEvents

    /// Gathers the adapters.
    public init(
        transport: any LineTransport, clock: any Clock, ids: any IdSource, log: any EventLog,
        commands: any CommandRunner, files: any FileFacts, presence: any PresenceCheck,
        signer: any KeySigner, events: any MacEvents
    ) {
        self.transport = transport
        self.clock = clock
        self.ids = ids
        self.log = log
        self.commands = commands
        self.files = files
        self.presence = presence
        self.signer = signer
        self.events = events
    }
}

/// What the app was built with. It is written into the app when it is
/// built, never read from a launch argument, the environment or a setting.
public struct BuiltWith: Sendable, Equatable {
    /// The full path of the checkout's folder.
    public let checkoutFolder: String
    /// The app's version, as it says it in its hello.
    public let appVersion: String

    /// The facts of one build.
    public init(checkoutFolder: String, appVersion: String) {
        self.checkoutFolder = checkoutFolder
        self.appVersion = appVersion
    }

    /// The checkout's `lamplighter` command, where `uv sync` puts it.
    public var commandPath: String { checkoutFolder + "/.venv/bin/lamplighter" }
}

/// The owner's app's core.
@MainActor public final class OwnersApp {
    /// The owner's own service.
    public let main: Source
    /// Watches the main source for the app's whole run.
    public let watcher: Watcher
    /// The reader, while the service is not running.
    public let reader: ReaderKeeper
    /// The trial copy, while the owner has it open.
    public let trial: TrialKeeper
    /// The one code that starts a program.
    public let steps: StepRunner
    /// The main source's act runner.
    public let acts: ActRunner
    /// Where the shell is in the window.
    public let navigation = Navigation()

    /// The ports `main` built; the frame reads the clock.
    let ports: AppPorts
    /// The trial copy's act runner, made for the source it was opened with.
    private var trialActs: (source: Source, runner: ActRunner)?

    /// Puts the app together. The main socket is in the owner's home folder,
    /// as the user's record gives it.
    public init(ports: AppPorts, built: BuiltWith) {
        self.ports = ports
        let main = Source(
            role: .service, transport: ports.transport, clock: ports.clock, log: ports.log,
            appVersion: built.appVersion)
        // The steps ask the watcher's state at each press; the watcher is made
        // after them, so they reach it through this box.
        let watching = WatcherBox()
        let steps = StepRunner(
            commandPath: built.commandPath, checkoutFolder: built.checkoutFolder,
            commands: ports.commands, files: ports.files, log: ports.log,
            notSetUp: { watching.isNotSetUp })
        let reader = ReaderKeeper(
            steps: steps, files: ports.files, ids: ports.ids, clock: ports.clock,
            makeSource: { Self.source(.reader, ports: ports, built: built) })
        let watcher = Watcher(
            source: main, steps: steps, files: ports.files, clock: ports.clock,
            socketPath: Self.mainSocket(files: ports.files), reader: reader)
        watching.watcher = watcher
        self.main = main
        self.steps = steps
        self.reader = reader
        self.watcher = watcher
        trial = TrialKeeper(
            steps: steps, files: ports.files, clock: ports.clock,
            makeSource: { Self.source(.trial, ports: ports, built: built) })
        acts = ActRunner(
            client: main.client, ids: ports.ids, clock: ports.clock, log: ports.log,
            presence: ports.presence, signer: ports.signer,
            maySend: { [watcher, main] act in
                watcher.state.maySend(act, offered: main.store.facts).sends
            })
    }

    /// The source the shell draws now, and which it is: the trial copy while
    /// it is open, the reader while the service is not running and the
    /// reader is linked, and the owner's own service otherwise.
    public var drawn: (source: Source, shell: ShellSource) {
        Self.drawn(
            main: main, trial: (trial.state, trial.source), watcher: watcher.state,
            reader: (reader.state, reader.source))
    }

    /// The rule of `drawn`, from the states it reads.
    static func drawn(
        main: Source, trial: (state: TrialState, source: Source?), watcher: WatcherState,
        reader: (state: ReaderState, source: Source?)
    ) -> (source: Source, shell: ShellSource) {
        if trial.state == .linked, let source = trial.source { return (source, .trial) }
        if case .notRunning(let since) = watcher, reader.state == .linked,
            let source = reader.source
        {
            return (source, .reader(lastAlive: since))
        }
        return (main, .main)
    }

    /// The path of the owner's service's socket. With no home folder in the
    /// user's record the path is one no service listens on, so the app
    /// stays not connected rather than guessing another folder.
    public static func mainSocket(files: any FileFacts) -> String {
        (files.homeFolder() ?? "") + "/.lamplighter/service.sock"
    }

    /// Passes the Mac's events on until they end: sleep and waking to the
    /// watcher, and sleep to the act runners, which drop any proof they hold.
    public func followMacEvents() async {
        while let event = await ports.events.next() {
            watcher.macEvent(event)
            guard event == .willSleep else { continue }
            acts.macWillSleep()
            trialActs?.runner.macWillSleep()
        }
    }

    /// The act runner of a source: the main one's, the trial copy's while it
    /// is open, and none for the reader, which takes no act.
    public func acts(for source: Source) -> ActRunner? {
        if source === main { return acts }
        guard source === trial.source else { return nil }
        if let trialActs, trialActs.source === source { return trialActs.runner }
        let runner = ActRunner(
            client: source.client, ids: ports.ids, clock: ports.clock, log: ports.log,
            presence: ports.presence, signer: ports.signer,
            maySend: { [source] act in
                WatcherState.linkedState(of: source.store).maySend(
                    act, offered: source.store.facts
                ).sends
            })
        trialActs = (source, runner)
        return runner
    }

    private static func source(_ role: LinkRole, ports: AppPorts, built: BuiltWith) -> Source {
        Source(
            role: role, transport: ports.transport, clock: ports.clock, log: ports.log,
            appVersion: built.appVersion)
    }
}

/// Holds the watcher for the step runner, which is made first.
@MainActor private final class WatcherBox {
    weak var watcher: Watcher?

    var isNotSetUp: Bool {
        if case .notSetUp = watcher?.state { return true }
        return false
    }
}
