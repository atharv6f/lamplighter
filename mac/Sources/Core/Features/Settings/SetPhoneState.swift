// The phone settings page as one value: the pairing, with "Unpair" when a
// phone is paired and "Pair" when none is, the code to send while a pairing
// is open, and the service's switch that copies what needs the owner to the
// phone. The canvas draws only the paired page; the page before a phone is
// paired is built from the same row.

import Foundation
import LinkRecords
import Words

/// The phone settings page.
public struct SetPhoneState: Sendable, Equatable {
    /// The pairing's row.
    public let pairing: SetPhonePairing
    /// "Pair", while no phone is paired and no pairing is open.
    public let pair: SetPhoneControl
    /// "Unpair", while a phone is paired.
    public let unpair: SetPhoneControl
    /// The switch "Send my phone what needs me": nil while the settings are
    /// not read.
    public let sendsNotices: Bool?
    /// Whether the switch may be flipped now.
    public let noticesSwitch: MaySend
    /// Where the switch's last act is.
    public let noticesAct: ActState
    /// The note under the card, with where the stronger confirmation can be
    /// given once the service has said.
    public let note: AppWords
}

/// Where the pairing is.
public enum SetPhonePairing: Sendable, Equatable {
    /// The pairing is on its way.
    case loading
    /// The pairing could not be read.
    case couldNotRead
    /// A phone is paired.
    case paired
    /// No phone is paired. With no token for the bot in the Keychain, the
    /// page says where to add it.
    case notPaired(tokenSet: Bool)
    /// A pairing is open: the owner sends this code to the bot from the
    /// phone, before the time left runs out.
    case open(code: RecordText, timeLeft: AppWords)
}

extension SetPhonePairing {
    /// Whether no phone is paired and no pairing is open.
    var isNotPaired: Bool {
        if case .notPaired = self { return true }
        return false
    }
}

/// A control for an act on the pairing: whether it is drawn and may be
/// pressed, and where its act is.
public struct SetPhoneControl: Sendable, Equatable {
    /// Whether it may be pressed now. Left out where the page has no such
    /// control.
    public let may: MaySend
    /// Where its last act is.
    public let act: ActState
}

/// What the phone page is built from beyond its presses.
public struct SetPhoneInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The pairing, as the page's read holds it.
    public let phone: ReadState<PhoneGetReturns>
    /// The owner's settings, as the base read holds them.
    public let settings: ReadState<SettingsGetReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The time now.
    public let now: Date

    /// Gathers the inputs.
    public init(
        state: WatcherState, phone: ReadState<PhoneGetReturns>,
        settings: ReadState<SettingsGetReturns>, facts: LinkFacts?, now: Date
    ) {
        self.state = state
        self.phone = phone
        self.settings = settings
        self.facts = facts
        self.now = now
    }
}

/// The phone page from its inputs and its presses.
@MainActor public func setPhoneState(_ inputs: SetPhoneInputs, presses: SetPhonePresses)
    -> SetPhoneState
{
    let pairing = pairingRow(inputs, opened: presses.pair?.result?.phone)
    let sends: Bool?
    let switchMay: MaySend
    if case .loaded(let answer) = inputs.settings {
        sends = answer.settings.noticesToPhone
        switchMay = inputs.state.maySend(Calls.settingsSet.row, offered: inputs.facts)
    } else {
        sends = nil
        switchMay = .leftOut
    }
    return SetPhoneState(
        pairing: pairing,
        pair: control(
            Calls.phonePair.row, drawn: pairing.isNotPaired, inputs, presses.pair?.state),
        unpair: control(
            Calls.phoneUnpair.row, drawn: pairing == .paired, inputs, presses.unpair?.state),
        sendsNotices: sends, noticesSwitch: switchMay,
        noticesAct: presses.notices?.state ?? .ready,
        note: phoneNote(inputs.facts))
}

/// The note, and the stronger confirmation's place on the phone: the code
/// it once took stopped counting when a signing key was anchored.
private func phoneNote(_ facts: LinkFacts?) -> AppWords {
    switch phoneGivesStrongerYes(facts) {
    case nil: SetPhoneWords.note
    case true?: SetPhoneWords.note + " " + SetPhoneWords.strongerByCode
    case false?: SetPhoneWords.note + " " + SetPhoneWords.strongerOnThisMacOnly
    }
}

/// The pairing's row from the read, or from the pairing the owner just
/// opened when the read does not show it yet.
private func pairingRow(_ inputs: SetPhoneInputs, opened: Phone?) -> SetPhonePairing {
    switch inputs.phone {
    case .notAsked, .loading: return .loading
    case .failed: return .couldNotRead
    case .loaded(let answer):
        let phone = answer.phone
        if phone.paired { return .paired }
        for candidate in [phone, opened].compactMap({ $0 }) {
            if let code = candidate.pairingCode, let ends = candidate.pairingEnds,
                ends.date > inputs.now
            {
                return .open(
                    code: RecordText(code, look: .mono),
                    timeLeft: timeLeft(until: ends.date, now: inputs.now))
            }
        }
        return .notPaired(tokenSet: phone.tokenSet)
    }
}

private func control(
    _ act: CallRow, drawn: Bool, _ inputs: SetPhoneInputs, _ state: ActState?
) -> SetPhoneControl {
    SetPhoneControl(
        may: drawn ? inputs.state.maySend(act, offered: inputs.facts) : .leftOut,
        act: state ?? .ready)
}
