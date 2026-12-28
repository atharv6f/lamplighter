// What the owner presses on the general settings page: opening at login, the
// app's own switches, the one that keeps this Mac awake, the one choice of
// time zone, and the two steps behind their cards. The page's state is built
// from these and from the reads.

import LinkRecords
import Observation
import Ports

/// The general page's presses, kept while the page is open.
@MainActor @Observable public final class SetGeneralPresses {
    /// What macOS last said of opening at login. None before it was asked.
    public private(set) var opensAtLogin: LoginItemState?
    /// The act that sets the zone. None on a source that takes no act.
    public let zone: ActControl<SettingsSetParams, SettingsSetReturns>?
    /// The act that keeps this Mac from sleeping on power, or lets it.
    public let stayAwake: ActControl<SettingsSetParams, SettingsSetReturns>?
    /// "Check now": the update, after its card.
    public let update: SettingsStepPress
    /// "Uninstall", after its card.
    public let uninstall: SettingsStepPress
    @ObservationIgnored private let switches: AppSwitches
    @ObservationIgnored private let loginItem: (any LoginItem)?

    /// The presses of a page drawn from a source with this act runner and
    /// this step runner. `loginItem` is there only in the owner's own app,
    /// and `update` is the app's one update, where the source has it.
    public init(
        acts: ActRunner?, steps: StepRunner?, source: StepSource, switches: AppSwitches,
        loginItem: (any LoginItem)?, update: SettingsStepPress? = nil
    ) {
        zone = acts?.control(for: Calls.settingsSet)
        stayAwake = acts?.control(for: Calls.settingsSet)
        self.update =
            update ?? SettingsStepPress(.serviceUpdate, steps: steps, from: source)
        uninstall = SettingsStepPress(.serviceUninstall, steps: steps, from: source)
        self.switches = switches
        self.loginItem = loginItem
    }

    /// The owner flipped "Show in the menu bar".
    public func showInMenuBar(_ on: Bool) {
        switches.set(.showInMenuBar, to: on)
    }

    /// The owner picked the look.
    public func draw(in look: AppLook) {
        switches.set(look: look)
    }

    /// The owner picked whether Option-Space opens the app from any app.
    public func openFromAnyApp(_ on: Bool) {
        switches.set(.openFromAnyApp, to: on)
    }

    /// Asks macOS whether the app opens at login. The owner may have changed
    /// it in System Settings since the page was drawn.
    public func readLoginItem() async {
        opensAtLogin = await loginItem?.state()
    }

    /// The owner flipped "Open at login".
    public func openAtLogin(_ on: Bool) async {
        opensAtLogin = await loginItem?.set(on)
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
