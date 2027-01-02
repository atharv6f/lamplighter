// The step table: its names against the contract's, the argument list each
// step builds against one written out by hand, its forms and time limits,
// and each kind of argument with a value that fits and three that do not.

@testable import Core
import Testing

private let checkout = "/Users/made-up/Lamplighter"
private let context = ArgumentContext(userNumber: 501)
private let madeUpAccounts = ["made-up-mail", "made-up-mail2"]
private let secretNames = ["anthropic_key", "telegram_token", "made_up_secret", "phone_code"]

/// The contract's twenty-four steps, written out from its list of Mac steps,
/// which the public schema does not carry.
private let contractSteps = [
    "service_state", "service_install", "service_uninstall", "service_start", "service_stop",
    "service_restart", "service_update", "setup_settings", "secret_put", "secret_put_at",
    "secret_remove", "chatgpt_sign_in", "chatgpt_sign_out",
    "connector_sign_in", "site_sign_in", "model_start", "model_download", "model_add",
    "reader_start", "trial_start", "trial_stop", "app_update", "key_make", "key_anchor",
]

@Test func theStepsAreTheContractsButTheThreeThatAreNoCommand() {
    let commands = Step.allCases.map(\.rawValue)
    // `erase` is the installed app's own: the service has no part in it.
    #expect(
        Set(commands).union(["app_update", "key_make", "key_anchor"])
            == Set(contractSteps + ["erase"]))
    #expect(commands.count == 22)
}

@Test func eachStepBuildsTheArgumentListWrittenOutByHand() {
    let made = AppMadePath("/Users/made-up/Library/Lamplighter/reader.sock")
    let cases: [(Step, [StepArgument], [String])] = [
        (.serviceState, [], ["service", "status", "--json"]),
        (.serviceInstall, [], ["service", "install", "--json"]),
        (.serviceUninstall, [], ["service", "uninstall", "--json"]),
        (.erase, [], ["erase", "--delete-everything"]),
        (.serviceStart, [], ["service", "start", "--json"]),
        (.serviceStop, [], ["service", "stop", "--json"]),
        (.serviceRestart, [], ["service", "restart", "--json"]),
        (.serviceUpdate, [], ["service", "update", "--json"]),
        (
            .setupSettings, [.choice("this_mac_first"), .zone("Europe/London")],
            ["setup", "write", "--route", "this_mac_first", "--zone", "Europe/London"]
        ),
        (
            .secretPut, [.name("made_up_secret", from: secretNames)],
            ["secrets", "put", "made_up_secret"]
        ),
        (
            .secretPutAt, [.address("https://models.example/v1")],
            ["secrets", "put-at", "https://models.example/v1"]
        ),
        (
            .secretRemove, [.name("made_up_secret", from: secretNames)],
            ["secrets", "remove", "made_up_secret"]
        ),
        (.chatGptSignIn, [], ["chatgpt", "sign-in"]),
        (.chatGptSignOut, [], ["chatgpt", "sign-out"]),
        (
            .connectorSignIn, [.name("made-up-mail", from: ["made-up-mail"])],
            ["connectors", "sign-in", "made-up-mail", "--json"]
        ),
        (
            .connectorSignIn,
            [
                .name("made-up-mail2", from: madeUpAccounts),
                .name("made-up-mail", from: madeUpAccounts),
            ],
            ["connectors", "sign-in", "made-up-mail2", "--json", "--key-of", "made-up-mail"]
        ),
        (
            .siteSignIn, [.host("news.example.org", from: ["news.example.org"])],
            ["browser", "sign-in", "news.example.org", "--json"]
        ),
        (
            .modelStart, [.launchdLabel("org.made-up.model")],
            ["kickstart", "gui/501/org.made-up.model"]
        ),
        (
            .modelDownload, [.name("made-up-model", from: ["made-up-model"])],
            ["models", "fetch", "made-up-model"]
        ),
        (
            .modelAdd, [.pickedFile("/Volumes/Made Up/é model.gguf")],
            ["models", "add", "/Volumes/Made Up/é model.gguf"]
        ),
        (.readerStart, [.appPath(made)], ["reader", "--socket", made.path]),
        (
            .trialStart, [],
            ["--config", "/Users/made-up/Lamplighter/trial.toml", "service", "start", "--json"]
        ),
        (
            .trialStop, [],
            ["--config", "/Users/made-up/Lamplighter/trial.toml", "service", "stop", "--json"]
        ),
    ]
    #expect(Set(cases.map(\.0)) == Set(Step.allCases))
    for (step, arguments, expected) in cases {
        #expect(
            step.argumentList(arguments, checkoutFolder: checkout, context: context) == expected,
            "\(step)")
    }
}

@Test func theProgramIsLaunchctlOnlyForStartingTheModel() {
    for step in Step.allCases {
        #expect((step.row.program == .launchctl) == (step == .modelStart), "\(step)")
    }
}

@Test func eachCommandThatTalksToAPersonUnlessAskedIsAskedForItsJSON() {
    // These commands write words for a person on standard output unless
    // `--json` asks for the one line the app reads. Without it a step that
    // worked reads as an answer the app cannot read.
    let askedForJSON: Set<Step> = [
        .serviceState, .serviceInstall, .serviceUninstall, .serviceStart, .serviceStop,
        .serviceRestart, .serviceUpdate, .connectorSignIn, .siteSignIn, .trialStart, .trialStop,
    ]
    for step in Step.allCases {
        let words = step.row.words.compactMap { word -> String? in
            if case .fixed(let text) = word { return text }
            return nil
        }
        #expect(words.contains("--json") == askedForJSON.contains(step), "\(step)")
    }
}

@Test func eachStepHasTheFormAndTimeLimitOfTheTable() {
    let short5: Set<Step> = [.serviceState]
    let short30: Set<Step> = [
        .serviceInstall, .serviceUninstall, .serviceStart, .serviceStop, .serviceRestart,
        .modelStart, .trialStart, .trialStop,
    ]
    let short10: Set<Step> = [.setupSettings, .secretPut, .secretPutAt, .secretRemove]
    let long600: Set<Step> = [.connectorSignIn, .siteSignIn, .chatGptSignIn]
    for step in Step.allCases {
        let expected: StepForm =
            short5.contains(step)
            ? .short(seconds: 5)
            : short30.contains(step)
                ? .short(seconds: 30)
                : short10.contains(step)
                    ? .short(seconds: 10)
                    : step == .erase
                        ? .short(seconds: 120)
                        : step == .chatGptSignOut
                            ? .short(seconds: 60)
                            : long600.contains(step)
                                ? .long(seconds: 600)
                                : step == .modelDownload
                                    ? .long(seconds: 21_600)
                                    : step == .modelAdd
                                        ? .long(seconds: 3600)
                                        : step == .serviceUpdate
                                            ? .long(seconds: 2700) : .long(seconds: nil)
        #expect(step.form == expected, "\(step)")
    }
    #expect(Step.readerStart.form == .long(seconds: nil))
}

@Test func onlyPuttingASecretReadsOne() {
    #expect(Step.allCases.filter { $0.row.secret == .needed } == [.secretPut])
    let mayRead = Step.allCases.filter { $0.row.secret == .optional }
    #expect(mayRead == [.secretPutAt, .connectorSignIn])
}

/// Whether a value fits a kind of slot.
private func fits(_ argument: StepArgument, _ kind: ArgumentKind) -> Bool {
    argument.word(as: kind, in: context) != nil
}

@Test func aNameMustBeOnTheListAndPlain() {
    #expect(fits(.name("made_up:key.1-a", from: ["made_up:key.1-a"]), .name))
    #expect(!fits(.name("made_up_secret", from: ["other"]), .name))
    #expect(!fits(.name("-rf", from: ["-rf"]), .name))
    #expect(!fits(.name("two words", from: ["two words"]), .name))
    let long = String(repeating: "a", count: 65)
    #expect(!fits(.name(long, from: [long]), .name))
    #expect(!fits(.name("", from: [""]), .name))
}

@Test func aHostMustBeOnTheListAndPlain() {
    #expect(fits(.host("news.example.org", from: ["news.example.org"]), .host))
    #expect(!fits(.host("news.example.org", from: []), .host))
    #expect(!fits(.host("News.Example.org", from: ["News.Example.org"]), .host))
    #expect(!fits(.host(".example.org", from: [".example.org"]), .host))
    #expect(!fits(.host("-x.org", from: ["-x.org"]), .host))
    let long = String(repeating: "a", count: 254)
    #expect(!fits(.host(long, from: [long]), .host))
}

@Test func anAddressIsOneWordThatShowsAndIsNoOption() {
    #expect(fits(.address("http://localhost:8080/v1"), .address))
    #expect(!fits(.address("--name"), .address))
    #expect(!fits(.address("https://a.example /v1"), .address))
    #expect(!fits(.address("https://\u{0430}.example"), .address))
    #expect(!fits(.address("https://a.example\n"), .address))
    #expect(!fits(.address(""), .address))
    let start = "https://a.example/"
    let most = Limits.commandAddressCharacters
    let longest = start.padding(toLength: most, withPad: "a", startingAt: 0)
    #expect(fits(.address(longest), .address))
    #expect(!fits(.address(longest + "a"), .address))
}

@Test func aPickedFileIsAFullPathWhateverItsName() {
    #expect(fits(.pickedFile("/Volumes/Made Up/-é\nmodel.gguf"), .pickedFile))
    #expect(!fits(.pickedFile("model.gguf"), .pickedFile))
    #expect(!fits(.pickedFile("--settings"), .pickedFile))
    #expect(!fits(.pickedFile(""), .pickedFile))
    #expect(!fits(.pickedFile("/made\0up"), .pickedFile))
    // A letter of two bytes counts as two.
    let longest = "/" + String(repeating: "é", count: 511)
    #expect(fits(.pickedFile(longest), .pickedFile))
    #expect(!fits(.pickedFile(longest + "a"), .pickedFile))
}

@Test func aZoneMustBeTheMacs() {
    #expect(fits(.zone("America/New_York"), .zone))
    #expect(!fits(.zone("Mars/Olympus"), .zone))
    #expect(!fits(.zone("--zone"), .zone))
    #expect(!fits(.zone(""), .zone))
}

@Test func aChoiceMustBeOneOfTheWordsListed() {
    #expect(fits(.choice("paid_only"), .choice(setupRoutes)))
    #expect(!fits(.choice("cheapest"), .choice(setupRoutes)))
    #expect(!fits(.choice("Paid_only"), .choice(setupRoutes)))
    #expect(!fits(.choice(""), .choice(setupRoutes)))
}

@Test func aLaunchdLabelIsMadeIntoThisUsersTarget() {
    #expect(
        StepArgument.launchdLabel("org.made-up.model").word(as: .launchdTarget, in: context)
            == "gui/501/org.made-up.model")
    #expect(!fits(.launchdLabel("../other"), .launchdTarget))
    #expect(!fits(.launchdLabel("-x"), .launchdTarget))
    #expect(!fits(.launchdLabel(""), .launchdTarget))
}

@Test func aValueOfAnotherKindOrTheWrongCountRunsNothing() {
    // Each kind of value in a slot of another kind.
    #expect(!fits(.zone("made_up_secret"), .name))
    #expect(!fits(.name("Europe/London", from: ["Europe/London"]), .zone))
    #expect(!fits(.choice("org.made-up.model"), .launchdTarget))
    #expect(!fits(.launchdLabel("x"), .appPath))
    #expect(!fits(.pickedFile("/made/up.gguf"), .appPath))
    #expect(!fits(.address("made_up_secret"), .name))
    #expect(
        Step.secretPut.argumentList([], checkoutFolder: checkout, context: context) == nil)
    #expect(
        Step.serviceStart.argumentList(
            [.choice("paid_only")], checkoutFolder: checkout, context: context) == nil)
}
