// The port for the app's own few switches and its look. Another program running
// as the owner can change them, so each may only change how the app looks.

/// One of the app's own switches.
public enum AppSetting: Sendable, CaseIterable {
    /// Whether the lamp shows in the menu bar.
    case showInMenuBar
    /// Whether Option-Space opens the app from any other app.
    case openFromAnyApp
    /// Whether this Mac shows the app's notifications.
    case notifyMe
    /// Whether one is shown when something waits for the owner's answer.
    case tellQuestions
    /// Whether one is shown when a job can't do its work.
    case tellJobTrouble
    /// Whether one is shown when a job's run left something to read.
    case tellJobNews
    /// Whether one is shown when an answer that took long is ready.
    case tellLongAnswers
    /// Whether chats show the details a developer reads.
    case showDeveloper
    /// Whether the owner has read that chats use their ChatGPT plan, which is
    /// said once.
    case sawPlanWelcome
    /// Whether the jobs page shows the week in place of the timeline.
    case jobsAsWeek
    /// Whether the memory page lists the facts by date in place of by subject.
    case memoryByDate

    /// The value before the owner sets it. Notifications start off, so macOS
    /// asks its permission only when the owner turns them on; what they are
    /// about starts on, so that one switch is enough.
    public var startingValue: Bool {
        switch self {
        case .showInMenuBar, .openFromAnyApp, .tellQuestions, .tellJobTrouble, .tellJobNews,
            .tellLongAnswers:
            true
        case .notifyMe, .showDeveloper, .sawPlanWelcome, .jobsAsWeek, .memoryByDate: false
        }
    }
}

/// The look the app draws in. Each value is the name it is kept under, never
/// changed once shipped, or the owner's choice would be lost.
public enum AppLook: String, Sendable, CaseIterable {
    /// The look the Mac has now, as it changes.
    case sameAsTheMac = "mac"
    case light, dark
}

/// Reads and keeps the app's own switches, and its look.
///
/// What a caller can rely on:
/// - A switch the owner never set reads as its `startingValue`.
/// - A switch reads as it was set last, also after the app starts again.
/// - Setting one switch changes no other.
/// - The look reads as it was set last, and as the Mac's before that.
public protocol AppSettings: Sendable {
    /// The switch's value.
    func value(of setting: AppSetting) -> Bool
    /// Sets the switch.
    func set(_ setting: AppSetting, to value: Bool)
    /// The look the owner picked.
    func look() -> AppLook
    /// Sets the look.
    func set(look: AppLook)
}
