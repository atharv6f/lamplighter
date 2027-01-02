// The only code that starts a program. It runs a step from the table, with
// arguments that fit their kinds, in a fixed environment, after the check of
// the command's path, and only when the source that drew the control may run
// that step.

import Ports

/// Which source drew the control that runs a step.
public enum StepSource: Sendable, Equatable {
    /// A screen of the main source, linked or not, other than set-up.
    case main
    /// A set-up screen, which belongs to the main source.
    case setUp
    /// The reader's shell.
    case reader
    /// The trial copy's shell.
    case trial
}

extension Step {
    /// Whether a control drawn from the source may run this step. `notSetUp`
    /// says whether the watcher's state is "Not set up": the first settings
    /// are written, and the service installed from a set-up screen, only then.
    func mayRun(from source: StepSource, notSetUp: Bool) -> Bool {
        switch source {
        case .reader: self == .serviceStart
        case .trial: self == .trialStop
        case .main: self != .trialStop && (self != .setupSettings || notSetUp)
        case .setUp:
            self != .trialStop && (![.setupSettings, .serviceInstall].contains(self) || notSetUp)
        }
    }
}

/// The steps that work on a checkout, which an installed app hasn't got.
private let checkoutOnly: Set<Step> = [.serviceUpdate, .trialStart, .trialStop, .siteSignIn]
/// The step that only an installed app has: a checkout's owner works on it, and
/// shares its data with the app.
private let installedOnly: Set<Step> = [.erase]

/// The program's whole environment but its home: the system's own folders
/// for the command's own use, and a language, since nothing of the app's own
/// passes through.
private let fixedEnvironment = [
    "LANG": "en_US.UTF-8",
    "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
]

/// macOS's own `launchctl`, on the system's sealed disk.
private let launchctl = "/bin/launchctl"

/// A command ready to run, or why nothing may run.
private enum Prepared {
    case ready(Command)
    case refused(StepRefusal)
}

/// Runs the Mac steps for the main source, the reader and the trial copy.
@MainActor public final class StepRunner {
    private let commandPath: String
    private let checkoutFolder: String
    private let commands: any CommandRunner
    private let files: any FileFacts
    private let log: any EventLog
    private let installed: InstalledService?
    private let notSetUp: @MainActor () -> Bool

    /// Makes the runner. The command's path and the checkout's folder are the
    /// ones the app was built with; in an installed app both are inside it.
    /// `installed` is the service that app carries, nil with a checkout.
    /// `notSetUp` gives whether the watcher's state is "Not set up" at the
    /// press.
    public init(
        commandPath: String, checkoutFolder: String, commands: any CommandRunner,
        files: any FileFacts, log: any EventLog, installed: InstalledService? = nil,
        notSetUp: @escaping @MainActor () -> Bool
    ) {
        self.commandPath = commandPath
        self.checkoutFolder = checkoutFolder
        self.commands = commands
        self.files = files
        self.log = log
        self.installed = installed
        self.notSetUp = notSetUp
    }

    /// What is wrong with the checkout's command now, or nil when it passes
    /// the check. The watcher asks at start: a failed check is "Not set up".
    public func commandProblem() -> PathProblem? {
        // Whoever can change a program inside the app can change this app too,
        // so there its folders say nothing more. macOS guards the whole app.
        installed == nil
            ? problem(withCommandAt: commandPath, files: files)
            : problem(withOwnProgramAt: commandPath, files: files)
    }

    /// Whether this app has the step at all.
    public func has(_ step: Step) -> Bool {
        !(installed == nil ? installedOnly : checkoutOnly).contains(step)
    }

    /// Runs a step that ends with one result. The secret, when one is given,
    /// goes to the program's standard input only, and the holder is cleared
    /// whether the step ran or not.
    public func run(
        _ step: Step, _ arguments: [StepArgument] = [], secret: SecretHolder? = nil,
        from source: StepSource
    ) async -> StepOutcome {
        defer { secret?.clear() }
        guard case .short(let seconds) = step.form else { return .notRun(.otherForm) }
        if let installed, step.mayRun(from: source, notSetUp: notSetUp()),
            let outcome = await installed.run(step)
        {
            return outcome
        }
        let command: Command
        // A holder with nothing typed in it is no secret.
        let hasSecret = secret.map { !$0.isEmpty } ?? false
        switch makeCommand(for: step, arguments, hasSecret: hasSecret, from: source) {
        case .ready(let made): command = made
        case .refused(let refusal): return .notRun(refusal)
        }
        let run = await run(command, secret: secret, timeLimit: seconds)
        logEnding(of: step, run.ending, errorBytes: run.errorByteCount, in: log)
        // launchctl gives no result object: only how it ended says.
        return step.row.program == .launchctl ? outcome(ofLaunchctl: run) : outcome(of: run)
    }

    /// Starts a step that runs long. The secret goes where `run` sends one,
    /// and the holder is cleared once the program has started or could not.
    /// The input of a step that may read a secret is closed after it, given
    /// or not, so the program never waits for more. The input of any other
    /// step stays open until `closeInput`.
    public func start(
        _ step: Step, _ arguments: [StepArgument] = [], secret: SecretHolder? = nil,
        from source: StepSource
    ) async -> LongStepStart {
        defer { secret?.clear() }
        guard case .long(let seconds) = step.form else { return .notRun(.otherForm) }
        let command: Command
        let hasSecret = secret.map { !$0.isEmpty } ?? false
        switch makeCommand(for: step, arguments, hasSecret: hasSecret, from: source) {
        case .ready(let made): command = made
        case .refused(let refusal): return .notRun(refusal)
        }
        switch await commands.start(
            command, input: secret?.bytes ?? [], timeLimit: seconds,
            lineCap: Limits.stepOutputBytes)
        {
        case .started(let run):
            if step.row.secret != .none { await run.closeInput() }
            return .running(LongStep(step, run: run, log: log))
        case .couldNotStart: return .notRun(.couldNotStart)
        }
    }

    /// The command for a press, or why nothing may run. The path is checked
    /// last, right before the run, so a change to the disk since the app
    /// started is seen.
    private func makeCommand(
        for step: Step, _ arguments: [StepArgument], hasSecret: Bool, from source: StepSource
    ) -> Prepared {
        guard has(step), step.mayRun(from: source, notSetUp: notSetUp()) else {
            return .refused(.notFromThisSource)
        }
        guard step.row.secret.fits(hasSecret: hasSecret) else { return .refused(.secretDoesNotFit) }
        let context = ArgumentContext(userNumber: files.userNumber())
        guard
            let list = step.argumentList(
                arguments, checkoutFolder: checkoutFolder, context: context)
        else { return .refused(.argumentDoesNotFit) }
        guard let home = files.homeFolder() else { return .refused(.noHomeFolder) }
        let program: String
        switch step.row.program {
        case .launchctl:
            program = launchctl
        case .lamplighter:
            if let problem = commandProblem() {
                return .refused(.unsafeCommand(problem))
            }
            program = commandPath
        }
        var environment = fixedEnvironment
        environment["HOME"] = home
        return .ready(
            Command(
                program: program, arguments: list, folder: checkoutFolder,
                environment: environment))
    }

    /// Runs the command, lending it the secret's bytes when there is one.
    private func run(_ command: Command, secret: SecretHolder?, timeLimit: Double) async
        -> ShortRun
    {
        let commands = commands
        let send = { (input: [UInt8]) in
            await commands.run(
                command, input: input, timeLimit: timeLimit, outputCap: Limits.stepOutputBytes)
        }
        guard let secret, !secret.isEmpty else { return await send([]) }
        return await secret.spend(send)
    }
}

/// Logs how a step's run ended and how many bytes came on standard error,
/// never the bytes: a tool's error text can hold a path, a name or a piece of
/// what was typed.
func logEnding(of step: Step, _ ending: RunEnding, errorBytes: Int, in log: any EventLog) {
    log.record(
        LogEvent(
            "step_ended",
            [
                LogField("step", .word(step.rawValue)),
                LogField("ending", .word(ending.word)),
                LogField("error_bytes", .count(errorBytes)),
            ]))
}

extension RunEnding {
    /// The ending as a word for the log.
    var word: String {
        switch self {
        case .exited(let code): "exited_\(code)"
        case .signalled(let signal): "signalled_\(signal)"
        case .tookTooLong: "took_too_long"
        case .stopped: "stopped"
        case .couldNotStart: "could_not_start"
        }
    }
}
