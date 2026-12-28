// The page of standing instructions: the words as saved, saved again as
// typed, and never when the page holds only a part of them.

import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "rules"]))
private let draft = Hash(rawValue: "made-up-draft")

private func read(_ text: String, cut: Bool = false) -> ReadState<InstructionsGetReturns> {
    .loaded(
        InstructionsGetReturns(
            text: MarkedText(text: text, source: .you, unseen: [], cut: cut), draftHash: draft,
            atPos: 3))
}

@Test func theInstructionsAreShownAsSaved() {
    #expect(
        setInstructionsState(read("Be brief"), state: .serving, facts: facts)
            == .shown(text: "Be brief", draftHash: draft, save: .yes))
    #expect(setInstructionsState(.notAsked, state: .serving, facts: facts) == .loading)
    #expect(
        setInstructionsState(.failed(.noAnswer), state: .serving, facts: facts) == .couldNotRead)
}

@Test func wordsCutOnTheWayAreNotSavedAgain() {
    #expect(
        setInstructionsState(read("Be br", cut: true), state: .serving, facts: facts)
            == .shown(text: "Be br", draftHash: draft, save: .leftOut))
}

@Test func wordsSavedElsewhereWhileTypingAreToldOf() {
    let first = SetInstructionsTyped("Be brief.", after: nil, saved: "Be brief")
    #expect(!first.replacesOthers(saved: "Be brief"))
    // The words typed next are still over what was saved at the start.
    let next = SetInstructionsTyped("Be brief. Say", after: first, saved: "Write in French")
    #expect(next.replacesOthers(saved: "Write in French"))
    // Once these are saved there is nothing of anyone else's to lose.
    #expect(!next.replacesOthers(saved: "Be brief. Say"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theInstructionsAreSavedAsTyped() async {
    let rig = ActRig(capabilities: ["link", "rules"])
    let farEnd = await rig.link.connect()
    let presses = SetInstructionsPresses(acts: rig.runner)
    async let saved: Void = presses.save(
        "Be brief. Say which file.", draftHash: draft, stillAsShown: { true })
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("instructions.save"))
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["text"] == .string("Be brief. Say which file."))
    #expect(params["draft_hash"] == .string("made-up-draft"))
    await farEnd.write(resultLine(callNumber(sent), InstructionsSaveReturns(atPos: 4)))
    await saved
    #expect(presses.saving?.state == .done)
}
