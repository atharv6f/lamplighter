// The signed confirmation page's fixtures drawn into its state, as the
// gallery draws them: before a key, with the new key made and offered, and
// with a key in use.

import Core
import Foundation
import TestKit
import Testing

private let screensFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

@MainActor private func keyPage(_ screen: String) throws -> KeyPageState {
    let fixture = try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json"))
    let frame = fixture.pictureFrame()
    #expect(frame.navigation.current == .settings(.signedConfirmation))
    return keyPageState(
        role: frame.source.role, store: frame.source.store,
        setUp: KeySetUpFacts(pictured: frame.local), zone: frame.zone, now: frame.now())
}

@MainActor @Test func keySetupIsTheStepsBeforeAnyKey() throws {
    guard case .steps(let steps) = try keyPage("KeySetup") else {
        Issue.record("Not the steps")
        return
    }
    #expect(steps.start == .setUp(sending: false))
    #expect(steps.made == KeyStepMark.none)
}

@MainActor @Test func keySetupAdminIsTheNewKeyMadeAndOffered() throws {
    guard case .steps(let steps) = try keyPage("KeySetupAdmin") else {
        Issue.record("Not the steps")
        return
    }
    #expect(steps.newKey == RecordText("4f2a 91c7"))
    #expect(steps.made == .made)
    #expect(steps.registered == .waitingForMacOS)
    #expect(steps.addCommand?.hasPrefix("sudo /bin/sh -c 'umask 022 && ") == true)
    #expect(steps.tried == .next)
}

@MainActor @Test func keyDoneIsTheKeyInUseWithItsNotice() throws {
    guard case .done(let done) = try keyPage("KeyDone") else {
        Issue.record("Not the keys in use")
        return
    }
    #expect(done.keys.map(\.shortName) == [RecordText("4f2a 91c7")])
    #expect(done.keys.map(\.onThisMac) == [true])
    #expect(done.notice?.line == "At 2:15 PM. It shows here.")
}
