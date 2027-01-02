// Every number the app's design chose, written once. None was measured: each
// is a starting value that a measurement on the Mac may change. A number the
// link itself fixes is in the link's facts or here with a note that says so.

/// The app's own numbers. Times are in seconds.
public enum Limits {
    // Connecting.

    /// The longest line the client takes before `link.hello` has given the
    /// service's own limit.
    public static let lineBytesBeforeHello = 1_048_576
    /// How long `link.hello` may go unanswered.
    public static let helloAnswerSeconds = 5.0
    /// How long any other call may go unanswered.
    public static let callAnswerSeconds = 30.0
    /// Unanswered hellos in a row before the app says it cannot talk to the service.
    public static let unansweredHellos = 3
    /// Lines the client could not read in a row before the stream starts again
    /// from now, and as many again before the app says it cannot talk to it.
    public static let breachesInARow = 3
    /// How long "Connecting" is drawn as nothing, so a quick connection does not flash.
    public static let connectingQuietSeconds = 1.0
    /// The first wait after a try to connect failed. Each next wait is twice as long.
    public static let firstRetrySeconds = 0.25
    /// The longest wait between two tries to connect.
    public static let longestRetrySeconds = 5.0
    /// How often `service_state` may run while the socket does not open.
    public static let serviceStateEverySeconds = 2.0
    /// How often the app tries again while it cannot talk to the service.
    public static let cannotTalkRetrySeconds = 60.0
    /// How long after the set-up installed the service launchd may say that
    /// nothing runs before the app takes it that the service does not start.
    public static let firstStartSeconds = 30.0
    /// The longest socket path macOS takes, from the link's own page.
    public static let socketPathBytes = 103
    /// How long a reader or a trial copy may take to open its socket after
    /// it was started.
    public static let socketOpensSeconds = 10.0

    // Acts.

    /// How long after the owner's press an act may be sent once more by itself,
    /// after the link dropped.
    public static let actRepeatSeconds = 10.0
    /// How long "Try again" is offered after an act got no answer. The service
    /// knows a request id for at least 24 hours, from the link's own page.
    public static let tryAgainSeconds = 12.0 * 60 * 60
    /// How long a proof of presence is held after it arrived.
    public static let proofHeldSeconds = 10.0
    /// How long a yes to something that can't be taken back waits, with Undo in
    /// view, before it is sent.
    public static let sendWaitsSeconds = 5.0
    /// A yes whose wait ended this much later, as when the Mac slept, is not
    /// sent: the owner has long looked away.
    public static let sendTooLateSeconds = 15.0
    /// How long after an ask card, or a control in a row, last changed or moved
    /// it takes a press. A press that was on its way to something else has landed by then.
    public static let armedAfterSeconds = 1.0

    // Receipts.

    /// How long a row must be seen before its receipt is sent.
    public static let seenBeforeReceiptSeconds = 1.0
    /// How often a refused receipt may be sent again.
    public static let receiptRetrySeconds = 60.0

    // The store and reads.

    /// Timelines held besides the open one.
    public static let otherTimelinesHeld = 4
    /// How long before a read is tried again by itself, once, when the refusal
    /// gave no `retry_after_ms`.
    public static let readRetrySeconds = 1.0
    /// How often a read that a change feeds may be sent again.
    public static let fedReadEverySeconds = 1.0

    // Images and files.

    /// The most images one message holds. The service refuses more.
    public static let messageImages = 10
    /// The most files one message holds. The service refuses more.
    public static let messageFiles = 10
    /// The most things one message links. The service refuses more.
    public static let messageLinks = 10
    /// How many bytes of an image or a file go in one line. As base64 it is a third
    /// more, which stays inside the service's longest line.
    public static let attachmentPieceBytes = 600_000
    /// The most bytes of image files one source keeps to draw again.
    public static let imageBytesHeld = 64_000_000

    // Mac steps.

    /// The longest reason line of a Mac prompt, in characters.
    public static let promptReasonCharacters = 120
    /// The shortest and longest name passed to a command, in characters.
    public static let commandNameCharacters = 1...64
    /// The longest host passed to a command, in characters.
    public static let commandHostCharacters = 253
    /// The longest address of an account passed to a command, in characters.
    public static let commandAddressCharacters = 300
    /// The bytes macOS takes for a path, the one that ends it included.
    public static let commandPathBytes = 1024
    /// The most a step's output may be, and the longest line a long step's
    /// output may have.
    public static let stepOutputBytes = 1_048_576
    /// How long a program has to end after it was asked to, before it is killed.
    public static let killAfterSeconds = 2.0

    // Text.

    /// The longest reply whose formatting is read, in characters.
    public static let formattedCharacters = 262_144
    /// The longest reply that is drawn again with every piece the model writes,
    /// in bytes. Measured in a chat of 100 more rows: a piece takes about 20
    /// ms in a short reply, and 80 ms in one of 30,000 characters.
    public static let quicklyDrawnBytes = 10_000
    /// The deepest formatting that is read: lists in lists, quotes in quotes.
    public static let formattedLevels = 3
    /// The most columns a formatted table has.
    public static let formattedColumns = 12
    /// How many times the parser's steps may grow when its input doubles.
    public static let parserGrowth = 2.2

    // The window.

    /// The smallest the window may be, in points.
    public static let smallestWindowWidth = 1000.0
    /// The smallest the window may be, in points.
    public static let smallestWindowHeight = 640.0

    // Updates of the installed app.

    /// How often the list of versions is read.
    public static let updateLookSeconds = 24.0 * 60 * 60
    /// How often a version that waits looks for a quiet moment.
    public static let updateMomentSeconds = 60.0
    /// How long the window has been away from the front before an update may
    /// close the app.
    public static let updateAwaySeconds = 10.0 * 60
    /// How far off the next job must be for an update to start before it.
    public static let updateBeforeJobSeconds = 10.0 * 60
    /// How often the app reads whether a new version works.
    public static let versionRecordSeconds = 5.0

    // Notifications.

    /// The longest title of a notification, in characters. macOS shows one
    /// line of it.
    public static let notificationTitleCharacters = 80
    /// The longest text under it. macOS keeps what a notification says in its
    /// own list, so it is the start of a text and never a whole message.
    public static let notificationTextCharacters = 150
    /// How much of a text is read for what is said of it, so that a long one
    /// costs no more than a short one.
    public static let notificationReadCharacters = 1_000
}
