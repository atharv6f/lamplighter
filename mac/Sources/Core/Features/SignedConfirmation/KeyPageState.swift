// The signed confirmation's page as one value: before a key is set up and
// during a set-up, the three steps, each with its mark; once a key is
// enrolled, every enrolled key, the notice of the last one set up, and the
// ways to replace and remove it. The canvas's three screens are this page in
// those states: "KeySetup", "KeySetupAdmin" and "KeyDone".

import Foundation
import LinkRecords
import Words

/// What the signed confirmation's page shows.
public enum KeyPageState: Sendable, Equatable {
    /// The three steps of a set-up, before it or during it.
    case steps(KeySteps)
    /// The keys the service takes a signature from.
    case done(KeysInUse)
    /// The keys are not read yet, so no "Set up" is offered that could make
    /// a key beside one already in use.
    case reading
    /// In place of the page on a source that is not the owner's own
    /// service: the key signs for that service alone.
    case notHere
}

/// The three steps and what stands under them.
public struct KeySteps: Sendable, Equatable {
    /// The mark at the right of "This Mac makes a key".
    public let made: KeyStepMark
    /// The mark at the right of "You register it as an administrator".
    public let registered: KeyStepMark
    /// The mark at the right of "You try it once".
    public let tried: KeyStepMark
    /// The new key's short name, with the id the port gave when it made the
    /// key, so the owner can tell it from any other. Nil before it is made.
    public let newKey: RecordText?
    /// While the key is offered or tried: the command that puts it into the
    /// anchor, for the owner to paste into Terminal.
    public let addCommand: String?
    /// When the anchor holds a key that was never tried: the way back to
    /// Touch ID alone. Nil otherwise.
    public let emptyAnchor: AnchorEmptying?
    /// Under the steps: the "Set up" button, or the words that this Mac
    /// cannot make a key. Nil once the key is made.
    public let start: KeyStart?
    /// Why the set-up stopped short, or how its last act ended.
    public let problem: KeyProblem?
}

/// The mark at the right of a step.
public enum KeyStepMark: Sendable, Equatable {
    /// Nothing: the step is still to come.
    case none
    /// The working dot: the step is under way.
    case working
    /// The key is made.
    case made
    /// The second step's mark while the owner runs the command in Terminal.
    case waitingForMacOS
    /// The control that tries the key.
    case next
}

/// The anchor holds a key that was never tried, so the service takes only a
/// signature and no key can give one: every yes that needs a key is stuck
/// until a key is set up or the anchor is emptied. A set-up cut short after
/// the owner ran the command leaves the anchor so.
public struct AnchorEmptying: Sendable, Equatable {
    /// The command that empties the anchor, for the owner to paste into
    /// Terminal.
    public let command: String
    /// Whether "I ran it" is on its way.
    public let sending: Bool
}

/// The control under the steps before the key is made.
public enum KeyStart: Sendable, Equatable {
    /// "Set up", or the button while the key is made and offered.
    case setUp(sending: Bool)
    /// In place of the button: this Mac cannot make such a key.
    case cannotMakeKey
}

/// The keys in use, and what the page offers for them.
public struct KeysInUse: Sendable, Equatable {
    /// Every enrolled key, so a key the owner did not set up here is seen.
    public let keys: [KeyRow]
    /// The notice of the last key set up, when the app has read it.
    public let notice: KeyNotice?
    /// Once "Remove" is pressed: whether "I ran it" is on its way. Nil
    /// before.
    public let removal: KeyRemoval?
    /// Why the last set-up of a new key, or the last removal, did not go
    /// through.
    public let problem: KeyProblem?
    /// The commands that take the enrolled keys out of the anchor, shown
    /// once "Remove" is pressed. A key whose id is malformed has none.
    public let removeCommands: [String]
}

/// One enrolled key.
public struct KeyRow: Sendable, Equatable {
    /// The key's short name: the first eight characters of its id, in two
    /// groups of four, as the service gave it.
    public let shortName: RecordText
    /// When it was set up and how much it was used.
    public let line: AppWords
    /// Whether this Mac holds it, so it signs here.
    public let onThisMac: Bool
}

/// The notice that a key was set up.
public struct KeyNotice: Sendable, Equatable {
    /// The service's words.
    public let text: MarkedText
    /// When it was saved, and where it shows.
    public let line: AppWords
}

/// Builds the page from the source's role, its store, the set-up's facts,
/// and the zone and the time to draw.
@MainActor public func keyPageState(
    role: LinkRole, store: Store, setUp: KeySetUpFacts, zone: DrawingZone, now: Date
) -> KeyPageState {
    guard role == .service else { return .notHere }
    guard let enrolled = store.enrolledKeys else { return .reading }
    let atRest = setUp.step == .notStarted || setUp.step == .enrolled
    guard atRest, !enrolled.isEmpty else {
        let stranded = enrolled.isEmpty && store.keyProofs.map(takesOnlyASignature) == true
        return .steps(keySteps(setUp, anchorStranded: stranded))
    }
    return .done(
        KeysInUse(
            keys: enrolled.map { keyRow($0, held: setUp.held, zone: zone, now: now) },
            notice: keyNotice(store.notices.values, zone: zone),
            removal: setUp.removal, problem: setUp.problem,
            removeCommands: enrolled.compactMap { anchorRemoveCommand(keyId: $0.id) }))
}

/// Whether the service takes a signature and nothing weaker, which with no
/// key enrolled means the anchor holds a key that was never tried.
private func takesOnlyASignature(_ proofs: [ProofKind]) -> Bool {
    proofs.contains(.signature) && !proofs.contains(.presence)
}

/// The steps as the set-up stands. With the anchor stranded, the way to
/// empty it stands beside "Set up".
private func keySteps(_ setUp: KeySetUpFacts, anchorStranded: Bool) -> KeySteps {
    let newKey = setUp.newKey.map { shortName(of: $0.id) }
    let command = setUp.newKey.flatMap { anchorAddCommand(keyId: $0.id, publicKey: $0.publicKey) }
    switch setUp.step {
    case .notStarted, .enrolled:
        let cannot = setUp.problem == .setUp(.cannotMakeKey)
        let emptying =
            anchorStranded
            ? AnchorEmptying(
                command: anchorEmptyCommand, sending: setUp.removal?.sending ?? false) : nil
        return KeySteps(
            made: .none, registered: .none, tried: .none, newKey: nil, addCommand: nil,
            emptyAnchor: emptying, start: cannot ? .cannotMakeKey : .setUp(sending: false),
            problem: cannot ? nil : setUp.problem)
    case .making:
        return KeySteps(
            made: .working, registered: .none, tried: .none, newKey: nil, addCommand: nil,
            emptyAnchor: nil, start: .setUp(sending: true), problem: nil)
    case .offered:
        return KeySteps(
            made: .made, registered: .waitingForMacOS, tried: .next, newKey: newKey,
            addCommand: command, emptyAnchor: nil, start: nil, problem: setUp.problem)
    case .trying:
        return KeySteps(
            made: .made, registered: .none, tried: .working, newKey: newKey,
            addCommand: command, emptyAnchor: nil, start: nil, problem: nil)
    }
}

/// A key's short name: the first eight characters of its id, in two groups
/// of four, as the canvas draws "4f2a 91c7".
private func shortName(of id: String) -> RecordText {
    RecordText(String(id.prefix(4)) + " " + String(id.dropFirst(4).prefix(4)))
}

/// A key's row: its short name, and when it was set up and last used.
private func keyRow(_ key: SigningKey, held: [String], zone: DrawingZone, now: Date) -> KeyRow {
    let setUp: AppWords =
        "Set up \(when(key.enrolledAt.date, zone: zone, now: now)), and tried once."
    return KeyRow(
        shortName: shortName(of: key.id), line: setUp + " " + used(key, zone: zone, now: now),
        onThisMac: held.contains(key.id))
}

/// How much the key has signed, and when it last did.
private func used(_ key: SigningKey, zone: DrawingZone, now: Date) -> AppWords {
    guard key.uses > 0, let last = key.lastUsedAt else { return SignedConfirmationWords.notUsedYet }
    let questions: AppWords = key.uses == 1 ? "question" : "questions"
    return
        "Used for \(countWords(key.uses)) \(questions), the last \(when(last.date, zone: zone, now: now))."
}

/// The newest notice that a key was set up, with when it was saved and
/// whether a copy went to the phone.
private func keyNotice(_ notices: some Sequence<Notice>, zone: DrawingZone) -> KeyNotice? {
    guard let newest = notices.filter({ $0.noticeKind == .keyEnrolled }).max(by: { $0.at < $1.at })
    else { return nil }
    let shows =
        newest.toPhone
        ? SignedConfirmationWords.showsHereAndOnPhone : SignedConfirmationWords.showsHere
    return KeyNotice(text: newest.text, line: "At \(clockTime(newest.at.date, in: zone)). " + shows)
}

/// "today at 2:15 PM" on the owner's day, otherwise "on Dec 9, 2:15 PM".
private func when(_ date: Date, zone: DrawingZone, now: Date) -> AppWords {
    ownerDay(date, in: zone) == ownerDay(now, in: zone)
        ? "today at \(clockTime(date, in: zone))" : "on \(dayAndTime(date, in: zone))"
}
