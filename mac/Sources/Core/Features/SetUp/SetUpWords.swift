// The set-up area's own words: the headings, leads, presses and lines of
// the set-up screens, as the canvas writes them.

import LinkRecords
import Words

/// The set-up area's words.
public enum SetUpWords {
    /// The welcome.
    public static let welcome: AppWords = "Welcome to Lamplighter"
    /// The welcome's lead.
    public static let welcomeLead: AppWords =
        "Lamplighter does the work you hand it, in chats and in jobs that run on a schedule. It runs here, on this Mac, and asks you before anything that cannot be undone."
    /// The press that goes on.
    public static let continuePress: AppWords = "Continue"
    /// Over the trail, on a service that has run: back out of the set-up.
    public static let backToSettings: AppWords = "Back to Settings"

    /// Keeping it running.
    public static let service: AppWords = "Lamplighter keeps working when this window is closed"
    /// What keeping it running means.
    public static let serviceLead: AppWords =
        "It starts when you log in and comes back after a crash. macOS lists it under System Settings, General, Login Items, where you can see it and switch it off."
    /// The press that installs the service.
    public static let letItRun: AppWords = "Let it run in the background"
    /// Under the press.
    public static let serviceNote: AppWords =
        "macOS tells you that a background item was added. Closing this window never stops Lamplighter. Quitting it from the menu bar does."
    /// In place of the note on a service that has run.
    public static let serviceRuns: AppWords = "Lamplighter already runs in the background."

    /// The model on this Mac.
    public static let model: AppWords = "The model on this Mac"
    /// Its lead.
    public static let modelLead: AppWords =
        "Optional. With it, your work can stay on this Mac. Nothing downloads until you say so."
    /// Under the model's name.
    public static let runsHere: AppWords =
        "Runs on this Mac. Costs nothing per use and keeps the work here."
    /// The row for what would download.
    public static let downloadRow: AppWords = "Download"
    /// Before the plan names what would download.
    public static let readingPlan: AppWords = "Finding out what would download."
    /// When finding out takes more than a few seconds.
    public static let readingPlanSlow: AppWords =
        "Still finding out. This can take up to half a minute."
    /// When the plan could not be read.
    public static let planNotRead: AppWords =
        "Lamplighter could not find out what would download."
    /// Before where the model comes from, which the settings name.
    public static let from: AppWords = "From"
    /// The press that downloads it.
    public static let downloadIt: AppWords = "Download it"
    /// The press that goes on without it.
    public static let notNow: AppWords = "Not now"
    /// The press that ends the download.
    public static let stop: AppWords = "Stop"
    /// Under the presses.
    public static let notNowNote: AppWords =
        "Without it, private chats and private jobs cannot run, and all other work needs a paid model."

    /// How big the download is, in whole gigabytes of 1,000,000,000 bytes,
    /// rounded, and that it is checked before it runs.
    public static func downloadSize(bytes: Int) -> AppWords {
        let gigabytes = Int((Double(bytes) / 1_000_000_000).rounded())
        let size: AppWords = gigabytes < 1 ? "Under 1 GB" : "About \(gigabytes) GB"
        return size + ". It is checked against its hash before it is ever started."
    }

    /// The updates.
    public static let updates: AppWords = "Check for new versions?"
    /// Why it asks.
    public static let updatesLead: AppWords =
        "Lamplighter contacts no server you did not choose. So it asks once, now."
    /// The choice that checks nothing.
    public static let updatesNo: AppWords = "No"
    /// Under "No".
    public static let updatesNoDetail: AppWords =
        "Nothing is checked. You can update by hand, or change this in Settings, General."
    /// The choice that checks.
    public static let updatesYes: AppWords = "Yes"
    /// Under "Yes" in this copy, which has no updater.
    public static let builtHere: AppWords = "This copy was built on this Mac"

    /// The first run.
    public static let firstRun: AppWords = "Set up Lamplighter"
    /// What the first run asks.
    public static let firstRunLead: AppWords = "Two choices, both yours to make now or later."
    /// The first run's row for the model on this Mac.
    public static let modelRow: AppWords = "The model on this Mac"
    /// Under it once the model was downloaded in this run.
    public static let modelReady: AppWords = "It is on this Mac."
    /// Under it otherwise.
    public static let modelNotHere: AppWords =
        "Not on this Mac. Private chats and private jobs need it."
    /// The row for the service.
    public static let runningRow: AppWords = "Keep Lamplighter running"
    /// Under it.
    public static let runningDetail: AppWords =
        "It starts when you log in. Your time zone is taken from this Mac."
    /// The row for the paid model's key.
    public static let keyRow: AppWords = "A paid model, if you want one"
    /// Under it.
    public static let keyDetail: AppWords =
        "Harder work can move up to it. The key goes straight into your Keychain and is never shown again."
    /// Its press.
    public static let addAKey: AppWords = "Add a key"
    /// At its right once a key was saved in this run.
    public static let keyAdded: AppWords = "Added"
    /// The row for the phone.
    public static let phoneRow: AppWords = "Your phone, if you want it"
    /// Under it.
    public static let phoneDetail: AppWords =
        "Answer questions and stop work from Telegram while you are away. What is sent to your phone passes through Telegram's servers."
    /// Its press.
    public static let pair: AppWords = "Pair"
    /// Under the phone's row while the service does not run yet.
    public static let pairWhenRunning: AppWords = "Pairing needs Lamplighter running."
    /// At the right of a row that is done.
    public static let done: AppWords = "Done"
    /// The press that ends the set-up.
    public static let startFirstChat: AppWords = "Start your first chat"
    /// Under it.
    public static let startNote: AppWords =
        "Without a key, set-up writes settings that use only the model on this Mac. Everything works, no model call leaves this Mac, and nothing asks for a key later. Adding one is a choice in Settings, Models."
    /// When a step did not end well.
    public static let stepFailed: AppWords =
        "That did not work. Press it again to try once more."

    /// Which model does the work.
    public static let models: AppWords = "Which model does the work?"
    /// Why it asks.
    public static let modelsLead: AppWords =
        "You have both now. Private chats and private jobs always stay on this Mac, whatever you choose."
    /// Each choice, with the line under it.
    public static let routes: [(route: RouteChoice, title: AppWords, detail: AppWords)] = [
        (
            .thisMacFirst, "This Mac first, then paid",
            "Starts on the model on this Mac and moves up only when it struggles. On 30 easy and moderate tasks it passed 29 and never moved up. On 15 hard tasks it passed 8, against 15 for the paid model alone."
        ),
        (
            .paidOnly, "Paid only",
            "The best results on hard work. All work that is not private leaves this Mac. On 15 very hard tasks both choices passed 12."
        ),
        (
            .thisMacOnly, "This Mac only",
            "Nothing leaves this Mac. The key stays in your Keychain, unused."
        ),
    ]
    /// Under the choices.
    public static let modelsNote: AppWords =
        "Measured on 4 December 2026, on the bench's practice tasks. You can change this in Settings, Models."
}
