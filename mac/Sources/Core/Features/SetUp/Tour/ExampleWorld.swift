// What the made-up app of the tour is built on in place of the Mac: a link
// that never opens, a time that stands still, and nothing that can be asked,
// kept or signed. So nothing the tour shows can reach the owner's own service.

import Foundation
import Ports

/// A link with nothing at its other end.
struct NoLink: LineTransport {
    func open(path: String) async -> TransportOpening { .notOpened }
}

/// A clock that stands at the time the example was written for. Nothing the
/// tour shows changes, so a wait on it ends at once, as one that was given up.
struct StandingClock: Clock {
    let time: Date

    func now() -> Date { time }
    func elapsed() -> Double { 0 }
    func wait(seconds: Double) async -> Bool { false }
    // The zone the example's own settings name.
    func zone() -> String { "Europe/London" }
}

/// A log that keeps nothing.
struct NoLog: EventLog {
    func record(_ event: LogEvent) {}
}

/// Ids for acts that are never sent.
struct NoIds: IdSource {
    func newId() -> String { "example" }
}

/// A Mac that can ask for no proof and holds no key.
struct NoProofs: PresenceCheck, KeySigner, FingerWait {
    func canWait() async -> Bool { false }
    func waitForOwner(reason: String) async -> PresenceAnswer { .notPossible }
    func waitAndSign(
        _ bytes: [UInt8], withKey id: String, reason: String
    ) async -> Signing { .notPossible }
    func ask(reason: String) async -> PresenceAnswer { .notPossible }
    func heldKeys() async -> [String] { [] }
    func makeKey() async -> KeyMaking { .notPossible }
    func sign(_ bytes: [UInt8], withKey id: String, reason: String) async -> Signing {
        .notPossible
    }
    func stopAsking() async {}
    func forget(key id: String) async {}
}

/// Switches and a look that stay as they start.
struct UnsetSwitches: AppSettings {
    func value(of setting: AppSetting) -> Bool { setting.startingValue }
    func set(_ setting: AppSetting, to value: Bool) {}
    func look() -> AppLook { .sameAsTheMac }
    func set(look: AppLook) {}
}
