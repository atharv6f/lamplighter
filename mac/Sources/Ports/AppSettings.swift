// The port for the app's own few switches. Another program running as the
// owner can change them, so none may matter for safety.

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
    /// Whether the owner said "Skip" when asked for a model, so the app does
    /// not ask again by itself.
    case skippedModel
    /// Whether the service inside the app should run: it was set up, and the
    /// owner did not stop it.
    case serviceRuns
    /// Whether new versions of an installed app are put in by themselves.
    case updatesByItself

    /// The value before the owner sets it. Notifications start off, so macOS
    /// asks its permission only when the owner turns them on.
    public var startingValue: Bool {
        switch self {
        case .showInMenuBar, .openFromAnyApp, .updatesByItself: true
        case .notifyMe, .showDeveloper, .sawPlanWelcome, .memoryByDate,
            .settingUp, .setUpPastCheck, .setUpPastModel, .setUpPastApps, .skippedModel,
            .serviceRuns:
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
