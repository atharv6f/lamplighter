// The ask card for a challenge: every line of its statement, whole, before
// the press that confirms it, and what its confirming control does now.

import LinkRecords
import Observation
import Ports

/// The state of one challenge's card.
@MainActor @Observable public final class ChallengeCard {
    /// The challenge the card shows.
    public let challenge: Challenge
    /// The statement's lines in order, each replaced by its whole once read.
    public private(set) var lines: [MarkedText]
    /// Whether a cut line could not be read whole, so the act cannot be
    /// confirmed in the app, and the card says so.
    public private(set) var cannotReadWhole = false
    /// Whether the card's controls take a press now.
    public let armed: Armed
    /// The proof the table picked, for a strong challenge, once it is found.
    public private(set) var pick: ProofPick?

    @ObservationIgnored private let client: LinkClient

    /// Makes the card for the challenge, read through the source's client.
    public init(challenge: Challenge, client: LinkClient, clock: any Clock) {
        self.challenge = challenge
        lines = challenge.statement
        armed = Armed(clock: clock)
        self.client = client
    }

    /// The proof the table picked for a strong challenge.
    func picked(_ pick: ProofPick) {
        self.pick = pick
    }

    /// Whether every line is on the card whole.
    public var everyLineWhole: Bool {
        !lines.contains(where: \.cut)
    }

    /// Reads the whole of a cut line and puts it in its place.
    public func showWhole(line index: Int) async {
        guard lines.indices.contains(index), lines[index].cut else { return }
        guard let whole = await readWhole(lines[index], client: client) else {
            cannotReadWhole = true
            return
        }
        lines[index] = whole
        // The card grew, so it is armed again from zero.
        armed.moved()
    }

    /// What the confirming control does, given the act's state, with the
    /// proof the card found. While a strong card is still finding it, the
    /// control waits, as it does for its second.
    public func confirming(_ act: ActState) -> ConfirmingControl {
        let control = confirming(act, pick: pick)
        let stillFinding = challenge.level == .strong && pick == nil
        return stillFinding && control == .cannotConfirmHere ? .notArmed : control
    }

    /// What the confirming control does, given the act's state and, for a
    /// strong challenge, the proof the table picked.
    public func confirming(_ act: ActState, pick: ProofPick?) -> ConfirmingControl {
        if act == .ended(.ranOut) { return .ranOut }
        guard case .confirming = act else { return .notAsking }
        if cannotReadWhole { return .cannotReadWhole }
        if !everyLineWhole { return .linesNotWhole }
        switch challenge.level {
        case .press:
            break
        case .strong:
            switch pick {
            case .signature, .presence: break
            case .needsThisMacsKey: return .needsThisMacsKey
            case .cannotConfirmHere, nil: return .cannotConfirmHere
            }
        default:
            return .needsNewerApp
        }
        return armed.isArmed ? .enabled : .notArmed
    }
}

/// What a card's confirming control does now.
public enum ConfirmingControl: Sendable, Equatable {
    /// It takes the press.
    case enabled
    /// Disabled until a second has passed since the card last appeared or
    /// changed.
    case notArmed
    /// Disabled while a line is cut and not read to its end.
    case linesNotWhole
    /// Disabled: a cut line could not be read, so this cannot be confirmed
    /// in the app.
    case cannotReadWhole
    /// The challenge ran out. "Start over" is a new press of the first
    /// control.
    case ranOut
    /// A level this app does not know: "This needs a newer app".
    case needsNewerApp
    /// Only this Mac's key is taken, and it holds none enrolled.
    case needsThisMacsKey
    /// The service takes no proof this app can give.
    case cannotConfirmHere
    /// The act is not waiting for a confirmation.
    case notAsking
}
