// The port for the app's own few switches. Another program running as the
// owner can change them, so each may only change how the app looks.

/// One of the app's own switches.
public enum AppSetting: Sendable, CaseIterable {
    /// Whether the lamp shows in the menu bar.
    case showInMenuBar
    /// Whether the app raises a notification when something needs the owner.
    case notifyMe
    /// Whether the side menu shows Developer.
    case showDeveloper
    /// Whether the owner has read that chats use their ChatGPT plan, which is
    /// said once.
    case sawPlanWelcome
    /// Whether the jobs page shows the week in place of the timeline.
    case jobsAsWeek
    /// Whether the memory page lists the facts by date in place of by subject.
    case memoryByDate
    /// Whether the first-time set-up is under way: begun, and not yet at its
    /// end.
    case settingUp
    /// Whether the set-up is past looking for a model on this Mac.
    case setUpPastCheck
    /// Whether the set-up is past choosing a model.
    case setUpPastModel
    /// Whether the set-up is past connecting apps.
    case setUpPastApps
    /// Whether the set-up is past the first try of Touch ID.
    case setUpPastTouch
    /// Whether the owner said "Skip" when asked for a model, so the app does
    /// not ask again by itself.
    case skippedModel

    /// The value before the owner sets it. Notifications start off, so macOS
    /// asks its permission only when the owner turns them on.
    public var startingValue: Bool {
        switch self {
        case .showInMenuBar: true
        case .notifyMe, .showDeveloper, .sawPlanWelcome, .jobsAsWeek, .memoryByDate,
            .settingUp, .setUpPastCheck, .setUpPastModel, .setUpPastApps, .setUpPastTouch,
            .skippedModel:
            false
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
