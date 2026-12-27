// The memory page's presses: "Keep" carries the mark its card drew, a fact
// that changed since is read again, a forgotten one keeps its place until it is
// brought back, and a search closes the open fact.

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
            rig.link.loader.list(Calls.memoryList, MemoryPage.list), page.shown(by: .subject),
            store: Store(), now: memoryNow, zone: memoryZone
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
            rig.link.loader.list(Calls.memoryList, MemoryPage.list), page.shown(by: .subject),
            store: Store(), now: memoryNow, zone: memoryZone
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

private let boat = memoryFact("m-boat", "The boat is blue.")
private let boatId = MemoryId(rawValue: "m-boat")

/// The memory page over one fact in use, which is open, with its link.
@MainActor private func pageOverTheBoat() async -> (ActRig, PipeFarEnd, MemoryPage) {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let page = MemoryPage(loader: rig.link.loader, acts: rig.runner, openedAt: boatId)
    await openList(rig, farEnd, memoryPage([boat]))
    return (rig, farEnd, page)
}

/// Forgets the boat, and answers that it was.
@MainActor private func forgetTheBoat(_ page: MemoryPage, _ farEnd: PipeFarEnd) async {
    async let forgot: Void = page.forget(boatId)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("memory.forget"))
    #expect(memoryParams(line)["memory"] == .string("m-boat"))
    #expect(memoryParams(line)["session"] == nil)
    await farEnd.write(
        resultLine(callNumber(line), MemoryForgetReturns(forgotten: [boatId], atPos: 4)))
    await forgot
}

@MainActor @Test(.timeLimit(.minutes(1))) func aForgottenFactClosesAndIsKeptForItsUndo() async {
    let (_, farEnd, page) = await pageOverTheBoat()
    #expect(page.asksAbout == .fact(boatId))
    await forgetTheBoat(page, farEnd)
    #expect(page.open == nil)
    #expect(page.asksAbout == nil)
    #expect(page.forgotten == [boat])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aForgetThatIsRefusedLeavesTheFactOpen() async {
    let (_, farEnd, page) = await pageOverTheBoat()
    async let forgot: Void = page.forget(boatId)
    let line = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(line), madeUpRefusal("not_found", kind: .conflict)))
    await forgot
    #expect(page.open == boatId)
    #expect(page.forgotten.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aForgetWithNoAnswerKeepsTheFactInItsPlaceAndItsUndo() async {
    let (rig, farEnd, page) = await pageOverTheBoat()
    let shown = MemoryShown(by: .subject, openedAt: boatId, leaving: [boat])
    async let forgot: Void = page.forget(boatId)
    _ = await sentCall(farEnd)
    #expect(page.shown(by: .subject) == shown)
    await farEnd.close()
    await forgot
    #expect(page.forgets[boatId]?.state == .notConfirmed)
    // The service had saved it, so the list read again is empty.
    let newEnd = await rig.link.connect()
    async let read: Void = rig.link.loader.reconnected()
    await newEnd.write(resultLine(callNumber(await sentCall(newEnd)), memoryPage([])))
    await read
    #expect(page.shown(by: .subject) == shown)
    async let again: Void = page.tryForgetAgain(boatId)
    let line = await sentCall(newEnd)
    #expect(line["method"] == .string("memory.forget"))
    await newEnd.write(
        resultLine(callNumber(line), MemoryForgetReturns(forgotten: [boatId], atPos: 4)))
    await again
    #expect(page.forgotten == [boat])
}

@MainActor @Test(.timeLimit(.minutes(1)))
func undoBringsTheFactBackAndReadsTheListBeforeItsPlaceGoes()
    async
{
    let (_, farEnd, page) = await pageOverTheBoat()
    await forgetTheBoat(page, farEnd)
    async let back: Void = page.bringBack(boatId)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("memory.bring_back"))
    #expect(memoryParams(line)["memory"] == .string("m-boat"))
    await farEnd.write(
        resultLine(callNumber(line), MemoryBringBackReturns(fact: boat, atPos: 5)))
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("memory.list"))
    #expect(page.forgotten == [boat])
    await farEnd.write(resultLine(callNumber(again), memoryPage([boat])))
    await back
    #expect(page.forgotten.isEmpty)
    // Forgotten a second time, it can be brought back a second time.
    await forgetTheBoat(page, farEnd)
    #expect(page.forgotten == [boat])
    #expect(page.undos[boatId] == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anUndoThatIsRefusedKeepsItsPlace() async {
    let (_, farEnd, page) = await pageOverTheBoat()
    await forgetTheBoat(page, farEnd)
    async let back: Void = page.bringBack(boatId)
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await back
    #expect(page.forgotten == [boat])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSearchClosesTheOpenFact() async {
    let (_, _, page) = await pageOverTheBoat()
    page.search = ""
    #expect(page.open == boatId)
    page.search = "blue"
    #expect(page.open == nil)
    #expect(page.isSearching)
    page.search = "  "
    #expect(!page.isSearching)
}

@MainActor @Test func theReadersPageSendsNothing() async {
    let rig = ActRig(capabilities: capabilities)
    let page = MemoryPage(loader: rig.link.loader, acts: nil)
    await page.forget(boatId)
    await page.bringBack(boatId)
    #expect(page.forgets.isEmpty && page.undos.isEmpty)
}
