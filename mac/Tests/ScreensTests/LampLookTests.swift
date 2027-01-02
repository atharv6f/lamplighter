// What each light of the lamp is drawn as, and which icon each type of
// artifact has.

import Core
import Design
import LinkRecords
import Testing

@testable import Screens

@Test func eachLightOfTheLampHasItsOwnLook() {
    #expect(LampLight.out.look == .notRunning)
    #expect(LampLight.lit.look == .running)
    #expect(LampLight.needs.look == .needsYou)
    #expect(LampLight.paused.look == .paused)
}

@Test func eachTypeOfArtifactHasItsOwnIcon() {
    let icons = TabKinds.all.map { Icon.of($0) }
    #expect(icons == [.document, .sheet, .slides, .webPage, .whiteboard])
    #expect(Icon.of(ArtifactType(rawValue: "a type from later")) == .artifacts)
}
