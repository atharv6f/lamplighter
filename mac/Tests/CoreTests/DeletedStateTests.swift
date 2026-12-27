// The page of deleted things: a row for each with what it is and when it went,
// "Bring back" sending what the row shows, a thing brought back staying in its
// place while the page is open, and one yes emptying the list the owner saw.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let now = Time(Date(timeIntervalSince1970: 1_796_854_504))
private let day: TimeInterval = 86_400

private func thing(
    _ kind: DeletedKind, _ id: String, _ title: String, daysAgo: Double = 0
) -> DeletedThing {
    DeletedThing(
        thingKind: kind, id: id, title: title,
        deletedAt: Time(now.date.addingTimeInterval(-daysAgo * day)))
}

private let paint = thing(.chat, "ses_made_up_1", "Paint colors")
private let garden = thing(.folder, "fld_made_up_1", "Garden", daysAgo: 1)
private let picnic = thing(.artifact, "a-0000000000aa", "Picnic plan", daysAgo: 2)
private let tone = thing(.skill, "email-tone", "email-tone", daysAgo: 10)

private func answer(_ things: [DeletedThing], rev: String = "rev-1") -> DeletedListReturns {
    DeletedListReturns(things: things, rev: Rev(rawValue: rev), atPos: 42)
}

@MainActor private func page(
    _ list: ReadState<DeletedListReturns>, presses: DeletedPresses = DeletedPresses(acts: nil),
    offers: [String] = ["link", "deleted"]
) -> DeletedState {
    deletedState(
        DeletedInputs(
            state: .serving, list: list, facts: LinkFacts(hello: MadeUp.hello(offers)),
            now: now.date, zone: DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")),
        presses: presses)
}

private func rows(_ state: DeletedState) -> [DeletedRow] {
    guard case .listed(let rows) = state.rows else { return [] }
    return rows
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test func eachRowSaysWhatItIsAndWhenItWent() {
    let state = page(.loaded(answer([paint, garden, picnic, tone])))
    #expect(
        rows(state).map(\.line.text) == [
            "Chat, deleted today", "Folder, deleted yesterday", "Artifact, deleted December 7",
            "Skill, deleted November 29",
        ])
    #expect(
        rows(state).map(\.name) == [
            RecordText("Paint colors"), RecordText("Garden"), RecordText("Picnic plan"),
            RecordText("Email tone"),
        ])
    #expect(rows(state).allSatisfy { !$0.isBack && $0.bringBack == .yes })
    #expect(state.empty == .yes)
}

@MainActor @Test func aChatWithNoWordsHasNoName() {
    #expect(rows(page(.loaded(answer([thing(.chat, "ses_1", "")])))).first?.name == nil)
}

@MainActor @Test func aKindThisAppDoesNotKnowIsListedWithoutItsName() {
    let later = thing(DeletedKind(rawValue: "made_up"), "x-1", "Something newer")
    #expect(rows(page(.loaded(answer([later])))).map(\.line.text) == ["Deleted today"])
}

@MainActor @Test func eachKindHasItsWord() {
    #expect(Set(DeletedWords.kind.words.keys) == Set(DeletedKind.known))
}

@MainActor @Test func withNothingDeletedThereIsNothingToEmpty() {
    let state = page(.loaded(answer([])))
    #expect(state.rows == .listed([]))
    #expect(state.empty == .leftOut)
    #expect(page(.loading).rows == .loading)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aThingBroughtBackStaysInItsPlaceWhileThePageIsOpen() async {
    let rig = ActRig(capabilities: ["link", "deleted"])
    let farEnd = await rig.link.connect()
    let presses = DeletedPresses(acts: rig.runner)
    async let pressed: Void = presses.bringBack(garden)
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("deleted.bring_back"))
    #expect(params(sent)["thing_kind"] == .string("folder"))
    #expect(params(sent)["id"] == .string("fld_made_up_1"))
    let waiting = rows(page(.loaded(answer([paint, garden, tone])), presses: presses))
    #expect(waiting.map(\.act) == [.ready, .sending, .ready])
    await farEnd.write(resultLine(callNumber(sent), DeletedBringBackReturns(atPos: 43)))
    await pressed
    // The list was read again, and holds it no more.
    let after = rows(page(.loaded(answer([paint, tone], rev: "rev-2")), presses: presses))
    #expect(after.map(\.thing) == [paint, garden, tone])
    #expect(after.map(\.isBack) == [false, true, false])
    // Deleted once more, it is a row of its own that can come back again.
    let again = thing(.folder, "fld_made_up_1", "Garden")
    let twice = rows(page(.loaded(answer([again], rev: "rev-3")), presses: presses))
    #expect(twice.map(\.thing) == [again, garden])
    #expect(twice.map(\.isBack) == [false, true])
}

@MainActor @Test(.timeLimit(.minutes(1))) func oneYesEmptiesTheListTheOwnerSaw() async {
    let rig = ActRig(capabilities: ["link", "deleted"])
    let farEnd = await rig.link.connect()
    let emptying = EmptyDeleted(answer([paint, garden]), acts: rig.runner) {
        answer([paint, garden, tone], rev: "rev-2")
    }
    #expect(emptying.thing == .everythingDeleted)
    #expect(emptying.name == .words("2 things"))
    async let first: Void = emptying.delete()
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("deleted.empty"))
    #expect(params(sent)["expect"] == .string("rev-1"))
    await farEnd.write(
        refusalLine(callNumber(sent), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await first
    // Told that the list changed, the owner is asked about it as it is now.
    #expect(emptying.name == .words("3 things"))
    async let second: Void = emptying.delete()
    let last = await sentCall(farEnd)
    #expect(params(last)["expect"] == .string("rev-2"))
    await farEnd.write(
        resultLine(callNumber(last), DeletedEmptyReturns(emptied: 3, atPos: 44)))
    await second
    #expect(emptying.control.state == .done)
}
