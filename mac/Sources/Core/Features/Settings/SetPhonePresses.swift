// What the owner presses on the phone settings page: "Pair", with the
// card of the service's challenge, "Unpair", and the switch that copies
// what needs the owner to the phone.

import LinkRecords
import Observation

/// The phone page's presses, kept while the page is open. Each control is
/// none on a source that takes no act.
@MainActor @Observable public final class SetPhonePresses {
    /// The act that opens a pairing. The service asks for the stronger
    /// confirmation, so its card comes first.
    public let pair: ActControl<PhonePairParams, PhonePairReturns>?
    /// The act that unpairs the phone.
    public let unpair: ActControl<PhoneUnpairParams, PhoneUnpairReturns>?
    /// The act that flips the switch.
    public let notices: ActControl<SettingsSetParams, SettingsSetReturns>?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        pair = acts?.control(for: Calls.phonePair)
        unpair = acts?.control(for: Calls.phoneUnpair)
        notices = acts?.control(for: Calls.settingsSet)
    }

    /// The owner pressed "Pair".
    public func startPairing() async {
        await pair?.press(PhonePairParams())
    }

    /// The owner pressed the confirming control of the pairing's card.
    public func confirmPairing() async {
        await pair?.pressConfirming()
    }

    /// The owner pressed "Unpair".
    public func endPairing() async {
        await unpair?.press(PhoneUnpairParams())
    }

    /// The owner flipped "Send my phone what needs me", with the settings'
    /// mark as the page drew it.
    public func sendNotices(
        _ on: Bool, shownRev: Rev, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await notices?.press(
            SettingsSetParams(noticesToPhone: on, rev: shownRev), stillAsShown: stillAsShown)
    }
}
