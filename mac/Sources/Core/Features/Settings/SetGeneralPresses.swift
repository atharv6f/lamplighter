// What the owner presses on the general settings page: the app's two
// switches, the one that keeps this Mac awake, the one choice of time zone, and the two steps behind their
// cards. The page's state is built from these and from the reads.

import LinkRecords
import Observation
import Ports

/// The general page's presses, kept while the page is open.
@MainActor @Observable public final class SetGeneralPresses {
    /// What macOS said the last time the owner turned notifications on.
    public private(set) var notifyAnswer: NotificationPermission?
    /// Whether macOS is asking the owner now, after the switch was turned on.
    public private(set) var askingMacOS = false
    /// The act that sets the zone. None on a source that takes no act.
    public let zone: ActControl<SettingsSetParams, SettingsSetReturns>?
    /// The act that keeps this Mac from sleeping on power, or lets it.
    public let stayAwake: ActControl<SettingsSetParams, SettingsSetReturns>?
    /// "Check now": the update, after its card.
    public let update: SettingsStepPress
    /// "Uninstall", after its card.
    public let uninstall: SettingsStepPress
    @ObservationIgnored private let switches: AppSwitches
    @ObservationIgnored private let alerting: Alerting?

    /// The presses of a page drawn from a source with this act runner and
    /// this step runner. `alerting` is the main source's, when the app
    /// raises notifications at all, and `update` the app's one update, where
    /// the source has it.
    public init(
        acts: ActRunner?, steps: StepRunner?, source: StepSource, switches: AppSwitches,
        alerting: Alerting?, update: SettingsStepPress? = nil
    ) {
        zone = acts?.control(for: Calls.settingsSet)
        stayAwake = acts?.control(for: Calls.settingsSet)
        self.update =
            update ?? SettingsStepPress(.serviceUpdate, steps: steps, from: source)
        uninstall = SettingsStepPress(.serviceUninstall, steps: steps, from: source)
        self.switches = switches
        self.alerting = alerting
    }

    /// The owner flipped "Show in the menu bar".
    public func showInMenuBar(_ on: Bool) {
        switches.set(.showInMenuBar, to: on)
    }

    /// The owner flipped "Notify me when something needs me". Turning it on
    /// asks macOS first, and the switch stays off unless macOS allows them.
    public func notifyMe(_ on: Bool) async {
        guard on else {
            alerting?.turnOff()
            notifyAnswer = nil
            return
        }
        guard let alerting else {
            notifyAnswer = .notPossible
            return
        }
        askingMacOS = true
        notifyAnswer = await alerting.turnOn()
        askingMacOS = false
    }

    /// The owner flipped "Keep working while plugged in". It is sent with the
    /// settings' mark as the page drew it, as the zone is.
    public func keepAwake(
        _ on: Bool, shownRev: Rev, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await stayAwake?.press(
            SettingsSetParams(stayAwake: on, rev: shownRev), stillAsShown: stillAsShown)
    }

    /// The owner picked "Same as this Mac": the zone this Mac is in now is
    /// sent once, by its name, with the settings' mark as the page drew it.
    /// `stillAsShown` says whether the settings still have that mark.
    public func pickZone(
        _ macZone: String, shownRev: Rev, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await zone?.press(
            SettingsSetParams(zone: macZone, rev: shownRev), stillAsShown: stillAsShown)
    }
}
