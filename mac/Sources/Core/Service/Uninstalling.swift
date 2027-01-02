// Taking the installed app off this Mac: the service stops, the owner's data
// goes if they ticked it, and the app moves itself to the Trash.

import LinkRecords
import Observation
import Ports
import Words

/// "Uninstall Lamplighter" in an installed app. It is one for the run, since it
/// goes on when the owner leaves the page.
@MainActor @Observable public final class Uninstalling {
    /// Where it is.
    public private(set) var stage = SettingsStepStage.atRest
    /// The tick: whether everything Lamplighter keeps goes too.
    public var deletesEverything = false

    @ObservationIgnored private let steps: StepRunner
    @ObservationIgnored private let watcher: Watcher
    @ObservationIgnored private let presence: any PresenceCheck
    @ObservationIgnored private let loginItem: any LoginItem
    @ObservationIgnored private let settings: any AppSettings
    @ObservationIgnored private let place: any AppPlace

    init(
        steps: StepRunner, watcher: Watcher, presence: any PresenceCheck,
        loginItem: any LoginItem, settings: any AppSettings, place: any AppPlace
    ) {
        self.steps = steps
        self.watcher = watcher
        self.presence = presence
        self.loginItem = loginItem
        self.settings = settings
        self.place = place
    }

    /// The first press, which shows the card. The tick starts off each time.
    public func ask() {
        guard stage != .running, stage != .asking else { return }
        deletesEverything = false
        stage = .asking
    }

    /// The card's other control, or the owner leaving the page.
    public func cancel() {
        if stage == .asking { stage = .atRest }
    }

    /// The card's press.
    public func confirm() async {
        guard stage == .asking else { return }
        // Read once: nothing may change it after the owner showed who they are.
        let everything = deletesEverything
        stage = .running
        if everything, let refusal = await refusal() {
            stage = refusal
            return
        }
        // The reader holds the store while the service is out.
        await watcher.keepReaderOut()
        let outcome = await takeOut(everything: everything)
        stage = .ended(outcome)
        if case .done = outcome { return }
        watcher.letReaderIn()
    }

    /// Nil when the owner showed they are here. The card stays when they said
    /// no.
    private func refusal() async -> SettingsStepStage? {
        switch await presence.ask(reason: UninstallWords.presenceReason) {
        case .confirmedByTouchID, .confirmedByPassword: nil
        case .cancelled: .asking
        case .notPossible: .ended(Self.failed(StepReason.cannotCheckOwner))
        }
    }

    private func takeOut(everything: Bool) async -> StepOutcome {
        let stopped = await steps.run(.serviceUninstall, from: .main)
        guard case .done = stopped else { return stopped }
        if everything {
            let erased = await steps.run(.erase, from: .main)
            guard case .done = erased else { return erased }
            for setting in AppSetting.allCases {
                settings.set(setting, to: setting.startingValue)
            }
        }
        _ = await loginItem.set(false)
        return await place.moveToTrash() ? .done([:]) : Self.failed(StepReason.notInTrash)
    }

    private static func failed(_ reason: String) -> StepOutcome {
        .failed(StepFailure(reason: reason, message: nil, ending: .exited(code: 1)))
    }
}

/// What the app says as it is uninstalled.
public enum UninstallWords {
    /// The card.
    public static let card: AppWords =
        "Lamplighter stops and moves to the Trash. Your chats, jobs, memory and settings "
        + "stay on this Mac, in case you come back."
    /// The card once the tick is on.
    public static let cardForEverything: AppWords =
        "Lamplighter stops and moves to the Trash. Your chats, jobs, memory, settings, sign-ins "
        + "and the models it downloaded are deleted for good. Files it made in "
        + "lamplighter-work and lamplighter-code stay."
    /// The tick.
    public static let everything: AppWords = "Also delete my chats, jobs, memory and settings"
    /// The card's press with the tick on.
    public static let confirmEverything: AppWords = "Uninstall and delete"
    /// Inside the sentence macOS writes: "Lamplighter is trying to …".
    static let presenceReason = "delete everything it keeps on this Mac"
    /// This Mac has no password or Touch ID to ask for.
    static let cannotCheckOwner: AppWords =
        "Your Mac couldn't check that it's you, so nothing was deleted."
    /// The app could not move itself.
    static let notInTrash: AppWords =
        "Lamplighter no longer runs. Drag it from your Applications folder to the Trash."
}
