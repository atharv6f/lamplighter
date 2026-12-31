// The developer settings page's words, as the canvas writes them, and the
// app's own for the tools the canvas leaves out, for a port that cannot be
// sent and for something that did not open.

import Words

/// The developer page's words.
public enum SetDeveloperWords {
    /// The page's title.
    public static let title: AppWords = DeveloperWords.title
    /// The row that opens the trace viewer in the browser.
    public static let traces: AppWords = "Traces"
    /// The settings hold no port, so traces are off.
    public static let tracesOff: AppWords = "Off"
    /// The viewer does not answer now.
    public static let notAnswering: AppWords = "Not running"
    /// The row that compares two runs.
    public static let compare: AppWords = "Compare two runs"
    /// The row that runs again from a step.
    public static let rerun: AppWords = "Run again from a step"
    /// The row of every allow, ask and deny.
    public static let safetyLog: AppWords = "Safety log"
    /// The row of the tests that kill the service part way.
    public static let crashTests: AppWords = "Crash tests"
    /// The row of the experiments.
    public static let experiments: AppWords = "Experiments"
    /// The row of the stored versions.
    public static let versions: AppWords = "Versions"
    /// The trial copy's row.
    public static let trialCopy: AppWords = "Trial copy"
    /// Said while the trial copy starts.
    public static let trialOpening: AppWords = "Starting"
    /// Said in an app that cannot start the trial copy.
    public static let trialNotFromHere: AppWords = "Open it from your own Lamplighter"
    /// Said when the start command did not start it, above why.
    public static let trialDidNotStart: AppWords = "The trial copy didn't start"
    /// Said when the socket's folder failed the safety check.
    public static let trialUnsafeFolder: AppWords =
        "Another account could change the trial copy's folder, so it wasn't opened"
    /// Said when the trial copy started and its link failed.
    public static let trialDidNotLink: AppWords = "The trial copy started and didn't answer"

    /// Said on the rows about one run when today has no run to open them on.
    public static let noRunYet: AppWords = "No run today yet"
    /// Said on those rows when today's runs could not be read.
    public static let runsNotRead: AppWords = "Couldn't read today's runs"

    /// The label of the tools the canvas leaves out.
    public static let moreTools: AppWords = "More tools"
    /// The row that opens what the model was sent.
    public static let sent: AppWords = "What the model was sent"
    /// The row of every question asked so far.
    public static let pastQuestions: AppWords = "Past questions"
    /// The row of the runs that passed, for a weekly check by hand.
    public static let weeklyCheck: AppWords = "Weekly check"
    /// The row of how fast and how well the service ran.
    public static let speed: AppWords = "Speed and saved text"
    /// The row of the changes Lamplighter suggests to itself.
    public static let improvement: AppWords = "Improvement"
    /// The row that measures how memory does.
    public static let memoryTest: AppWords = "Memory test"
    /// The row that measures another model.
    public static let modelTest: AppWords = "Try another model"
    /// The row that swaps a part.
    public static let parts: AppWords = "Swap a part"
    /// The row of the app's words beside the code's.
    public static let words: AppWords = "Words the app uses"

    /// The app's one switch on the page.
    public static let showInChats: AppWords = "Show tokens and traces in chats"
    /// The port's row.
    public static let port: AppWords = "Trace viewer port"
    /// A typed port that is not a port.
    public static let portRange: AppWords = "Use a number from 1 to 65535"
    /// The settings file's row.
    public static let settingsFile: AppWords = "Settings file"
    /// The control that shows the file in Finder.
    public static let open: AppWords = "Open"
    /// When macOS did not open what was pressed.
    public static let notOpened: AppWords = "macOS couldn't open it"
}
