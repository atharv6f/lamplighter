// The set-up area's own words, said by the man on the street or written on its
// buttons and signs. A sentence that starts a line of its own there is put on
// one here. The words of the key's form and of an app's sign-in are
// those of their own pages.

import Words

/// The set-up area's words.
public enum SetUpWords {
    // The welcome.

    /// What he says first.
    public static let hello: AppWords = "Hi, I'm Lamplighter."
    /// And what he does.
    public static let whatIDo: AppWords = "I do the stuff you keep putting off."
    /// The press that sets it up.
    public static let getStarted: AppWords = "Get started"
    /// When a step did not end well.
    public static let stepFailed: AppWords = "Couldn't set up Lamplighter"

    // Looking for a model.

    /// Asks to look.
    public static let mayICheck: AppWords =
        "I need an AI model to work.\nCan I check if you have one?"
    /// Looks.
    public static let check: AppWords = "Check"
    /// Leaves a step undone.
    public static let skip: AppWords = "Skip"
    /// What is looked at, before anything is.
    public static let whatIsChecked: AppWords =
        "I'll check these three apps and this Mac's memory. Nothing leaves this Mac."
    /// While it looks.
    public static let looking: AppWords = "Let me look…"
    /// A model was found.
    public static func alreadyHave(_ model: RecordText) -> [MemoryPiece] {
        [.words("You already have "), .record(model), .words(".\nWe can use that.")]
    }
    /// Goes on with what is there.
    public static let goOn: AppWords = "Continue"
    /// Passes over the model that was found.
    public static let useAnother: AppWords = "Use another"
    /// No model is here.
    public static let foundNone: AppWords = "You don't have one yet.\nLet's get you one."
    /// An app is here and does not say what it has.
    public static func unseen(_ app: AppWords, _ why: WhyUnseen) -> AppWords {
        switch why {
        case .closed: app + " isn't open.\nOpen it and I'll look again."
        case .starting: app + " is still starting.\nI'll look again in a moment."
        case .needsToken: app + " wants a token,\nso I can't see its models."
        case .notReadable: "I can't tell which models\n" + app + " has."
        }
    }
    /// Under an app's sign: it is not on this Mac.
    public static let notInstalled: AppWords = "Not installed"
    /// The same under its sign.
    static func unseenShort(_ why: WhyUnseen) -> AppWords {
        switch why {
        case .closed: "Not open"
        case .starting: "Starting"
        case .needsToken: "Needs a token"
        case .notReadable: "Can't be read"
        }
    }
    /// Under an app's sign: it is open and has no model.
    public static let noModels: AppWords = "No models"
    /// At the foot, once this Mac's memory is known.
    static func hasMemory(_ bytes: Int, isEnough: Bool) -> AppWords {
        "This Mac has " + memoryWords(bytes) + " of memory"
            + (isEnough ? ", which is enough to run it." : ".")
    }
    /// A read of this Mac got no answer.
    public static let couldNotLook: AppWords = "I couldn't look.\nWant me to try again?"
    /// Reads again.
    public static let tryAgain: AppWords = "Try again"

    // Choosing a model.

    /// Suggests the model for a large Mac.
    public static func iWouldUse(_ model: RecordText) -> [MemoryPiece] {
        [
            .words("I'd use "), .record(model),
            .words(". It's free, and your chats stay on this Mac."),
        ]
    }
    /// How large the download is.
    static func isADownload(_ size: AppWords) -> AppWords { "It's a " + size + " download." }
    /// The model is here from an earlier download.
    static let isHere: AppWords = "It's already on this Mac."
    /// A Mac with little memory.
    static func adorable(_ memory: Int) -> AppWords {
        memoryWords(memory) + " of memory?\nThat's adorable."
    }
    /// The model that fits a small Mac, and what would answer better.
    static func fits(_ model: RecordText, size: AppWords) -> [MemoryPiece] {
        [
            .record(model),
            .words(
                " fits, and it's a " + size
                    + " download.\nChatGPT or an API key would be smarter."),
        ]
    }
    /// The same, for one that is here already.
    static func fitsAndIsHere(_ model: RecordText) -> [MemoryPiece] {
        [
            .record(model),
            .words(" fits, and it's already here.\nChatGPT or an API key would be smarter."),
        ]
    }
    /// A Mac with too little memory for any model.
    static let sitThisOut: AppWords = "I think your Mac should\nsit this one out."
    /// How much it has, and how much a model needs.
    static func tooLittle(_ memory: Int, least: Int) -> AppWords {
        "It has " + memoryWords(memory) + " of memory, and a good model needs "
            + memoryNumber(least) + ". Use ChatGPT or an API key instead."
    }
    /// The account is there, and giving its model did not work.
    public static let couldNotUseIt: AppWords =
        "You're signed in, but I can't use it yet.\nWant me to try again?"
    /// Where nothing can be downloaded.
    static let needAModel: AppWords = "I need an AI model to work.\nWhich one should I use?"
    /// Downloads the model.
    public static func download(_ model: RecordText) -> [MemoryPiece] {
        [.words("Download "), .record(model)]
    }
    /// Uses the model that is here.
    public static func use(_ model: RecordText) -> [MemoryPiece] {
        [.words("Use "), .record(model)]
    }
    /// At the foot: what pressing "Continue with ChatGPT" agrees to.
    public static let planIsUsed: AppWords =
        "If you continue with ChatGPT, chats and jobs use your Plus or Pro plan."
    /// Opens the form that takes a key.
    public static let useAKey: AppWords = "Use an API key"
    /// Over that form.
    public static let whoseKey: AppWords = "Whose key do you have?"
    /// Closes it.
    public static let back: AppWords = "Back"

    // Connecting apps.

    /// Asks for a first one.
    static let pickAnApp: AppWords = "Pick an app to start with.\nYou can connect others later."
    /// What a press on an app's sign does, for VoiceOver.
    public static func connect(_ app: SetUpApp) -> AppWords { "Connect " + app.sign }
    /// A lit sign, for VoiceOver.
    public static func isConnected(_ app: SetUpApp) -> AppWords { "Connected: " + app.sign }
    /// One is connected.
    static func connected(_ app: AppWords) -> AppWords {
        app + "'s connected.\nWant to add another?"
    }
    /// The last one is connected.
    static func lastConnected(_ app: AppWords) -> AppWords {
        app + "'s connected.\nThat's all of them."
    }
    /// At the foot of the step, and under the try of Touch ID.
    public static let asksFirst: AppWords = "I'll ask before I send anything."

    // The try of Touch ID.

    /// Asks for a finger.
    public static let tryFinger: AppWords = "Try your fingerprint."
    /// Asks for the password, on a Mac with no Touch ID.
    public static let tryPassword: AppWords = "Try your password."
    /// This Mac can ask for neither.
    public static let noPassword: AppWords = "This Mac has no password, so I'll skip this part."
    /// When it will be asked for.
    public static let whenAsked: AppWords = "I'll ask for it before I send anything."
    /// Asks for the password in place of the finger.
    public static let usePassword: AppWords = "Use my password"
    /// It worked.
    public static let worked: AppWords = "That worked."
    /// The end of macOS's own sentence, "Lamplighter is trying to …".
    static let touchReason: AppWords = "check that it's you"

    // The end.

    /// Everything is done.
    public static let allSet: AppWords = "You're all set.\nWant me to show you around?"
    /// Opens the tour.
    public static let showMeAround: AppWords = "Show me around"
}

/// Memory as a person says it: "16 GB". It is sold by the binary gigabyte.
private func memoryWords(_ bytes: Int) -> AppWords {
    memoryNumber(bytes) + " GB"
}

private func memoryNumber(_ bytes: Int) -> AppWords {
    let gigabyte = 1024 * 1024 * 1024
    return countWords((bytes + gigabyte / 2) / gigabyte)
}
