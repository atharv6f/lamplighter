// One fact's presses and the memory test's: a correction names the fact its
// words take the place of, and keeps what was typed when it was not saved; the
// test does not run again while one runs.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let capabilities = ["link", "sessions", "memory"]

@MainActor @Test(.timeLimit(.minutes(1))) func aCorrectionTakesTheFactsPlaceInOneAct() async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let fact = MemoryFactActs(
        fact: MemoryId(rawValue: "m-flights"), loader: rig.link.loader, acts: rig.runner)
    fact.correcting.open(
        on: try inUsePage(
            memoryFact("m-flights", "prefers the early flight", about: .feedback)))
    fact.correcting.text = "Prefers the early flight."
    async let saved = fact.saveCorrection()
    let add = await sentCall(farEnd)
    #expect(add["method"] == .string("memory.add"))
    #expect(memoryParams(add)["text"] == .string("Prefers the early flight."))
    // It is about the same thing as the fact it replaces.
    #expect(memoryParams(add)["memory_type"] == .string("feedback"))
    #expect(memoryParams(add)["replaces"] == .string("m-flights"))
    await farEnd.write(
        resultLine(
            callNumber(add),
            MemoryAddReturns(
                fact: memoryFact("m-new", "Prefers the early flight."), atPos: 4)))
    // The page opens the new fact in the old one's place.
    #expect(await saved == MemoryId(rawValue: "m-new"))
    #expect(!fact.correcting.isOpen)
    // The service took the old fact out of use: the app deletes nothing itself.
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCorrectionThatWasNotSavedKeepsWhatWasTyped()
    async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let fact = MemoryFactActs(
        fact: MemoryId(rawValue: "m-flights"), loader: rig.link.loader, acts: rig.runner)
    fact.correcting.open(on: try inUsePage(memoryFact("m-flights")))
    fact.correcting.text = "Prefers the first flight of the day."
    async let saved = fact.saveCorrection()
    let add = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(add), madeUpRefusal("bad_fact", kind: .invalidInput)))
    #expect(await saved == nil)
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
        acts.correcting.open(on: try inUsePage(fact))
        return acts
    }
    let whole = try acts(on: memoryFact("m-flights", "Prefers the early flight."))
    #expect(whole.correcting.text == "Prefers the early flight.")
    #expect(!whole.correcting.hasChange)
    whole.correcting.text = "Prefers the late flight."
    #expect(whole.correcting.hasChange)
    whole.correcting.text = "  \n"
    #expect(!whole.correcting.hasChange)
    // Saved in the fact's place, the start of it would lose the rest.
    let cut = try acts(on: memoryFact("m-flights", "Prefers the ear", cut: true))
    #expect(cut.correcting.text.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFactIsUsedInEveryChatAsItWasShown() async {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let id = MemoryId(rawValue: "m-flights")
    let fact = MemoryFactActs(fact: id, loader: rig.link.loader, acts: rig.runner)
    async let pressed: Void = fact.useInEveryChat(shown: Rev(rawValue: "made-up-rev"))
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("memory.use_in_every_chat"))
    #expect(memoryParams(line)["memory"] == .string("m-flights"))
    #expect(memoryParams(line)["fact_rev"] == .string("made-up-rev"))
    await farEnd.write(
        resultLine(
            callNumber(line),
            MemoryUseInEveryChatReturns(fact: memoryFact("m-flights"), atPos: 4)))
    await pressed
    #expect(fact.share?.state == .done)
}

private struct NotAFact: Error {}

/// The page of a fact in use.
private func inUsePage(_ fact: Fact) throws -> MemoryFactPage {
    let read = MemoryGetReturns(fact: fact, chatDeleted: false, usedIn: [], atPos: 1)
    let state = memoryFactState(
        .loaded(read), sessions: [:], hasPaidModel: false, now: memoryNow,
        zone: memoryZone)
    guard case .fact(let page) = state else { throw NotAFact() }
    return page
}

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
