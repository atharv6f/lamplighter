// The port for the app's own few switches. Another program running as the
// owner can change them, so each may only change how the app looks.

/// One of the app's own switches.
public enum AppSetting: Sendable, CaseIterable {
    /// Whether the lamp shows in the menu bar.
    case showInMenuBar
    /// Whether Option-Space opens the app from any other app.
    case openFromAnyApp
    /// Whether this Mac shows the app's notifications.
    case notifyMe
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
    /// asks its permission only when the owner turns them on.
    public var startingValue: Bool {
        switch self {
        case .showInMenuBar, .openFromAnyApp: true
        case .notifyMe, .showDeveloper, .sawPlanWelcome, .jobsAsWeek, .memoryByDate: false
        }
    }
}

/// Reads and keeps the app's own switches.
///
/// What a caller can rely on:
/// - A switch the owner never set reads as its `startingValue`.
/// - A switch reads as it was set last, also after the app starts again.
/// - Setting one switch changes no other.
public protocol AppSettings: Sendable {
    /// The switch's value.
    func value(of setting: AppSetting) -> Bool
    /// Sets the switch.
    func set(_ setting: AppSetting, to value: Bool)
}
