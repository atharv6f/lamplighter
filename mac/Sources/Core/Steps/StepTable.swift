// The Mac steps the app runs as commands: for each, its program, its words,
// the kind of each argument, its form and its time limit. The contract gives
// each command as a sentence for a person, so this table is the app's own.

/// A step the app runs as a command, by its name in the contract.
///
/// The contract lists three more that are not commands the app runs:
/// `key_make` happens inside the app through the `KeySigner` port,
/// `key_anchor` the owner runs in Terminal, and `app_update` is not in the
/// owner's build, which has no updater. `erase` is of the installed app alone.
public enum Step: String, CaseIterable, Sendable {
    case serviceState = "service_state"
    case serviceInstall = "service_install"
    case serviceUninstall = "service_uninstall"
    case erase
    case serviceStart = "service_start"
    case serviceStop = "service_stop"
    case serviceRestart = "service_restart"
    case serviceUpdate = "service_update"
    case setupSettings = "setup_settings"
    case secretPut = "secret_put"
    case secretPutAt = "secret_put_at"
    case secretRemove = "secret_remove"
    case chatGptSignIn = "chatgpt_sign_in"
    case chatGptSignOut = "chatgpt_sign_out"
    case connectorSignIn = "connector_sign_in"
    case siteSignIn = "site_sign_in"
    case modelStart = "model_start"
    case modelDownload = "model_download"
    case modelAdd = "model_add"
    case readerStart = "reader_start"
    case trialStart = "trial_start"
    case trialStop = "trial_stop"
}

/// What one argument of a step may be.
public enum ArgumentKind: Sendable, Equatable {
    /// A name one of the app's own lists holds.
    case name
    /// A web site's host that `site.list` gave.
    case host
    /// The address of an account, as the owner typed it.
    case address
    /// A name in the Mac's own list of time zones.
    case zone
    /// One of these words.
    case choice([String])
    /// A path the app itself built in this run.
    case appPath
    /// A file the owner picked in the Mac's own file panel.
    case pickedFile
    /// launchd's name for a job of this user, made from a model's label.
    case launchdTarget
}

/// How a step runs, and how long it may take.
public enum StepForm: Sendable, Equatable {
    /// It ends and gives one result. It may take this many seconds.
    case short(seconds: Double)
    /// It gives a result on each line as it goes. It may take this many
    /// seconds, or runs until the app closes its input when there is no limit.
    case long(seconds: Double?)
}

/// The program a step runs.
enum StepProgram: Equatable {
    /// The `lamplighter` command at the path the app was built with.
    case lamplighter
    /// macOS's own `launchctl`.
    case launchctl
}

/// One word of a step's argument list.
enum StepWord: Equatable {
    /// A word that is always the same.
    case fixed(String)
    /// The next argument, of this kind.
    case argument(ArgumentKind)
    /// This word, then the last argument, of this kind. Both are left out when
    /// the argument is.
    case option(String, ArgumentKind)
    /// A file in the checkout's folder, given by its full path.
    case checkoutFile(String)
}

/// Whether a step reads a secret on its standard input.
enum StepSecret: Sendable, Equatable {
    case none
    /// It does nothing without one.
    case needed
    /// It reads the one it is given: a server of the owner's own may take no
    /// key, and a sign-in asks for a client the first time and not after.
    case optional

    /// Whether the step may run with a secret, or with none.
    func fits(hasSecret: Bool) -> Bool {
        switch self {
        case .none: !hasSecret
        case .needed: hasSecret
        case .optional: true
        }
    }
}

/// What the app knows of one step.
struct StepRow {
    let program: StepProgram
    let words: [StepWord]
    let form: StepForm
    /// Whether the step reads a secret on its standard input.
    let secret: StepSecret

    init(
        _ words: [StepWord], _ form: StepForm, program: StepProgram = .lamplighter,
        secret: StepSecret = .none
    ) {
        self.program = program
        self.words = words
        self.form = form
        self.secret = secret
    }

    /// The kinds of the arguments the step takes, in order.
    var kinds: [ArgumentKind] {
        words.compactMap { word in
            switch word {
            case .argument(let kind), .option(_, let kind): kind
            case .fixed, .checkoutFile: nil
            }
        }
    }

    /// How many arguments the step may be given.
    var counts: ClosedRange<Int> {
        let options = words.count { word in
            if case .option = word { true } else { false }
        }
        return kinds.count - options...kinds.count
    }
}

/// The routes `setup_settings` may write, as the contract's command lists them.
public let setupRoutes = ["this_mac_only", "this_mac_first", "paid_only"]

/// The trial copy's settings file, in the checkout's folder.
private let trialSettings = StepWord.checkoutFile("trial.toml")

private let tenMinutes = 600.0

extension Step {
    /// The step's row of the table.
    var row: StepRow {
        // `--json` asks a command that writes words for a person for the one
        // line of JSON the app reads instead. The others write JSON always.
        switch self {
        case .serviceState: StepRow(words("service", "status", "--json"), .short(seconds: 5))
        case .serviceInstall: StepRow(words("service", "install", "--json"), .short(seconds: 30))
        case .serviceUninstall:
            StepRow(words("service", "uninstall", "--json"), .short(seconds: 30))
        case .erase:
            // Downloaded models may be a hundred GB in many files.
            StepRow(words("erase", "--delete-everything"), .short(seconds: 120))
        case .serviceStart: StepRow(words("service", "start", "--json"), .short(seconds: 30))
        case .serviceStop: StepRow(words("service", "stop", "--json"), .short(seconds: 30))
        case .serviceRestart: StepRow(words("service", "restart", "--json"), .short(seconds: 30))
        case .serviceUpdate:
            // It builds the app, which takes minutes, and far longer the first
            // time on a slow Mac.
            StepRow(words("service", "update", "--json"), .long(seconds: 45 * 60))
        case .setupSettings:
            StepRow(
                words("setup", "write", "--route") + [.argument(.choice(setupRoutes))]
                    + words("--zone") + [.argument(.zone)], .short(seconds: 10))
        case .secretPut:
            StepRow(
                words("secrets", "put") + [.argument(.name)], .short(seconds: 10),
                secret: .needed)
        case .secretPutAt:
            StepRow(
                words("secrets", "put-at") + [.argument(.address)], .short(seconds: 10),
                secret: .optional)
        case .secretRemove:
            StepRow(words("secrets", "remove") + [.argument(.name)], .short(seconds: 10))
        case .chatGptSignIn: StepRow(words("chatgpt", "sign-in"), .long(seconds: tenMinutes))
        case .chatGptSignOut:
            // It may wait for a renewal of the sign-in to end, then for OpenAI.
            StepRow(words("chatgpt", "sign-out"), .short(seconds: 60))
        case .connectorSignIn:
            StepRow(
                words("connectors", "sign-in") + [.argument(.name)] + words("--json")
                    + [.option("--key-of", .name)],
                .long(seconds: tenMinutes), secret: .optional)
        case .siteSignIn:
            StepRow(
                words("browser", "sign-in") + [.argument(.host)] + words("--json"),
                .long(seconds: tenMinutes))
        case .modelStart:
            StepRow(
                words("kickstart") + [.argument(.launchdTarget)], .short(seconds: 30),
                program: .launchctl)
        case .modelDownload:
            StepRow(words("models", "fetch") + [.argument(.name)], .long(seconds: 6 * 3600))
        case .modelAdd:
            // A file on another disk is copied, and may be 40 GB on a slow one.
            StepRow(words("models", "add") + [.argument(.pickedFile)], .long(seconds: 3600))
        case .readerStart:
            StepRow(words("reader", "--socket") + [.argument(.appPath)], .long(seconds: nil))
        case .trialStart:
            StepRow(
                words("--config") + [trialSettings] + words("service", "start", "--json"),
                .short(seconds: 30)
            )
        case .trialStop:
            StepRow(
                words("--config") + [trialSettings] + words("service", "stop", "--json"),
                .short(seconds: 30))
        }
    }

    /// The step's form and time limit.
    public var form: StepForm { row.form }

    /// The kinds of the arguments the step takes, in order.
    public var argumentKinds: [ArgumentKind] { row.kinds }
}

private func words(_ fixed: String...) -> [StepWord] {
    fixed.map { .fixed($0) }
}
