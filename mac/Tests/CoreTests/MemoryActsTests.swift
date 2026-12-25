// The memory page's presses: "Keep" carries the mark its card drew, a fact
// that changed since is read again, and an add sends what the owner typed
// and nothing when nothing was typed.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let capabilities = ["link", "sessions", "memory"]

/// Opens the memory page's list and answers it with the page given.
@MainActor private func openList(
    _ rig: ActRig, _ farEnd: PipeFarEnd, _ page: MemoryListReturns
) async {
    async let opened: Void = rig.link.loader.openList(Calls.memoryList, MemoryPage.list)
    let line = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(line), page))
    await opened
}

private let heldFact = memoryFact(
    "m-held", "The landlord's new account ends 4471.", status: .quarantined, saidBy: "agent",
    readOutside: true, rev: "rev-held")

@MainActor @Test(.timeLimit(.minutes(1))) func keepSendsTheFactWithTheMarkItsCardDrew() async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let page = MemoryPage(loader: rig.link.loader, acts: rig.runner)
    await openList(rig, farEnd, memoryPage([heldFact]))
    let card = try #require(
        memoryState(
            rig.link.loader.list(Calls.memoryList, MemoryPage.list), by: .subject, store: Store(),
            now: memoryNow, zone: memoryZone
        ).held.first)
    async let decided: Void = page.decide(card, keep: true)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("memory.decide"))
    #expect(memoryParams(line)["memory"] == .string("m-held"))
    #expect(memoryParams(line)["keep"] == .bool(true))
    #expect(memoryParams(line)["fact_rev"] == .string("rev-held"))
    await farEnd.write(
        resultLine(callNumber(line), MemoryDecideReturns(fact: heldFact, atPos: 4)))
    await decided
    #expect(page.decision(for: card.id)?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFactThatChangedSinceItsCardIsReadAgain()
    async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let page = MemoryPage(loader: rig.link.loader, acts: rig.runner)
    await openList(rig, farEnd, memoryPage([heldFact]))
    let card = try #require(
        memoryState(
            rig.link.loader.list(Calls.memoryList, MemoryPage.list), by: .subject, store: Store(),
            now: memoryNow, zone: memoryZone
        ).held.first)
    async let decided: Void = page.decide(card, keep: false)
    let line = await sentCall(farEnd)
    #expect(memoryParams(line)["keep"] == .bool(false))
    await farEnd.write(
        refusalLine(
            callNumber(line), madeUpRefusal("changed_since_shown", kind: .conflict)))
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("memory.list"))
    await farEnd.write(resultLine(callNumber(again), memoryPage([])))
    await decided
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAddSendsTheFactAsTypedWithItsKindAndPrivacy() async
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let adding = MemoryAdding(acts: rig.runner)
    adding.open()
    adding.text = "The flat's shared channel is called flat."
    adding.kind = .reference
    adding.isPrivate = true
    async let added: Void = adding.add()
    let line = await sentCall(farEnd)
    #expect(memoryParams(line)["text"] == .string("The flat's shared channel is called flat."))
    #expect(memoryParams(line)["memory_type"] == .string("reference"))
    #expect(memoryParams(line)["private"] == .bool(true))
    await farEnd.write(
        resultLine(callNumber(line), MemoryAddReturns(fact: memoryFact("m-new"), atPos: 4)))
    await added
    #expect(!adding.isOpen)
    #expect(adding.text.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anEmptyFactIsNotAddedAndTheReaderAddsNothing() async
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let adding = MemoryAdding(acts: rig.runner)
    adding.open()
    adding.text = "  \n"
    await adding.add()
    #expect(adding.control?.state == .ready)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    #expect(MemoryAdding(acts: nil).control == nil)
}
