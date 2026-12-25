// One fact's presses and the memory test's: a correction adds the new fact
// before it forgets the old one, and forgets nothing when the add was not
// saved; the test does not run again while one runs.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let capabilities = ["link", "sessions", "memory"]

@MainActor @Test(.timeLimit(.minutes(1))) func aCorrectionAddsTheNewFactThenForgetsTheOld() async {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let fact = MemoryFactActs(
        fact: MemoryId(rawValue: "m-flights"), loader: rig.link.loader, acts: rig.runner)
    fact.correcting.open()
    fact.correcting.text = "Prefers the first flight of the day."
    async let saved: Void = fact.saveCorrection()
    let add = await sentCall(farEnd)
    #expect(add["method"] == .string("memory.add"))
    #expect(memoryParams(add)["text"] == .string("Prefers the first flight of the day."))
    await farEnd.write(
        resultLine(
            callNumber(add),
            MemoryAddReturns(
                fact: memoryFact("m-new", "Prefers the first flight of the day."), atPos: 4)))
    let forget = await sentCall(farEnd)
    #expect(forget["method"] == .string("memory.forget"))
    #expect(memoryParams(forget)["memory"] == .string("m-flights"))
    await farEnd.write(
        resultLine(
            callNumber(forget),
            MemoryForgetReturns(forgotten: [MemoryId(rawValue: "m-flights")], atPos: 5)))
    await saved
    #expect(!fact.correcting.isOpen)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCorrectionThatWasNotSavedForgetsNothing() async {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let fact = MemoryFactActs(
        fact: MemoryId(rawValue: "m-flights"), loader: rig.link.loader, acts: rig.runner)
    fact.correcting.open()
    fact.correcting.text = "Prefers the first flight of the day."
    async let saved: Void = fact.saveCorrection()
    let add = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(add), madeUpRefusal("bad_fact", kind: .invalidInput)))
    await saved
    #expect(fact.forget?.state == .ready)
    // What the owner typed stays, so a second try needs no retyping.
    #expect(fact.correcting.isOpen)
    #expect(fact.correcting.text == "Prefers the first flight of the day.")
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test func aCorrectionStartsFromTheFactAndIsSavedOnceItDiffers() throws {
    let rig = ActRig(capabilities: capabilities)
    func acts(on fact: Fact) throws -> MemoryFactActs {
        let acts = MemoryFactActs(
            fact: MemoryId(rawValue: "m-flights"), loader: rig.link.loader, acts: rig.runner)
        let read = MemoryGetReturns(fact: fact, usedIn: [], atPos: 1)
        let state = memoryFactState(
            .loaded(read), sessions: [:], now: memoryNow, zone: memoryZone)
        guard case .fact(let page) = state else { throw NotAFact() }
        acts.startCorrecting(page)
        return acts
    }
    let whole = try acts(on: memoryFact("m-flights", "Prefers the early flight."))
    #expect(whole.correcting.text == "Prefers the early flight.")
    #expect(!whole.correcting.hasFact)
    whole.correcting.text = "Prefers the late flight."
    #expect(whole.correcting.hasFact)
    // Saved in the fact's place, the start of it would lose the rest.
    let cut = try acts(on: memoryFact("m-flights", "Prefers the ear", cut: true))
    #expect(cut.correcting.text.isEmpty)
}

private struct NotAFact: Error {}

@MainActor @Test(.timeLimit(.minutes(1))) func theTestDoesNotRunAgainWhileOneRuns() async {
    let rig = ActRig(capabilities: capabilities + ["memory_test", "operations"])
    let farEnd = await rig.link.connect()
    let acts = MemoryTestActs(acts: rig.runner)
    let running = memoryTestState(
        last: .loading, operations: memoryTestRuns([("op-1", "running", nil)]), today: nil,
        now: memoryNow, zone: memoryZone)
    await acts.runTest(running)
    #expect(acts.run?.state == .ready)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}
