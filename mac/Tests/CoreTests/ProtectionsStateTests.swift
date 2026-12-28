// "How Lamplighter protects you", which claims no more than is so, and "What
// this doesn't stop", the threat model's list in its own words.

import LinkRecords
import Testing

@testable import Core

private func line(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .harness, unseen: [], cut: false)
}

@Test func theLimitsAreTheThreatModelsOwnList() {
    let read = ReadState<ProtectionListReturns>.loaded(
        ProtectionListReturns(
            protections: [
                Protection(id: "made-up-sandbox", wall: true, line: line("The sandbox"))
            ],
            notStopped: [line("A yes given without reading"), line("Text you paste")],
            signedConfirmation: false, atPos: 3))
    #expect(
        limitsState(read)
            == .listed([line("A yes given without reading"), line("Text you paste")]))
    #expect(limitsState(.failed(.noAnswer)) == .couldNotRead)
    #expect(limitsState(.notAsked) == .loading)
}

@Test func thePageOfProtectionsPromisesNothingAbsolute() {
    #expect(ProtectionsWords.parts.count == 4)
    for part in ProtectionsWords.parts {
        for promise in ["never", "always", "100%", "guarantee"] {
            #expect(!part.text.text.lowercased().contains(promise), "\(part.text)")
        }
    }
}
