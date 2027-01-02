// Picking several chats: the ticks, one question that deletes them one after
// another and stops at the first that does not go, and a move that leaves
// ticked only what was not moved.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let ids = ["ses_1", "ses_2", "ses_3"].map(SessionId.init(rawValue:))
private let home = FolderId(rawValue: "fld_home")

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func chat(
    _ id: SessionId, in folder: String? = nil, newest: Pos? = 42, state: SessionState = .idle
) -> Session {
    MadeUp.session(
        id.rawValue,
        with: [
            "name": .string("Chat \(id.rawValue)"), "newest_pos": newest.map { .int($0) } ?? .null,
            "folder": folder.map(Json.string) ?? .null, "state": .string(state.rawValue),
        ])
}

@MainActor private func store(_ sessions: [Session]) -> Store {
    let store = Store()
    store.applyRead(SessionListReturns(sessions: sessions, atPos: 42))
    return store
}

@MainActor private func deleting(_ sessions: [Session], _ rig: ActRig) throws -> PickedDelete {
    try #require(PickedDelete(of: sessions, in: store(sessions), acts: rig.runner))
}

private func rowOf(_ id: SessionId) -> SideChat {
    SideChat(id: id, name: .unnamed, asking: false)
}

private let deleted = SessionDeleteReturns(events: 1, atPos: 43)

@MainActor @Test func ticksComeAndGoAndOnlyChatsStillListedCount() {
    let picking = ChatPicking()
    #expect(!picking.isOn)
    picking.begin()
    #expect(picking.isOn)
    for id in [ids[2], ids[0], ids[1]] { picking.toggle(id) }
    picking.toggle(ids[1])
    #expect(picking.ticked(among: ids.map(rowOf)) == [ids[0], ids[2]])
    // The first was deleted on the phone meanwhile.
    #expect(picking.ticked(among: [rowOf(ids[1]), rowOf(ids[2])]) == [ids[2]])
    picking.end()
    #expect(!picking.isOn)
    picking.begin()
    #expect(picking.ticked(among: ids.map(rowOf)).isEmpty)
    // From a chat's own menu it starts with that chat.
    picking.begin(with: [ids[1]])
    #expect(picking.ticked(among: ids.map(rowOf)) == [ids[1]])
}

@MainActor @Test func aShiftClickTicksAllFromTheLastOneEitherWay() {
    let rows = ids.map(rowOf)
    let picking = ChatPicking()
    picking.begin()
    // Nothing was ticked before, so there is nothing to tick on from.
    picking.tick(through: ids[2], in: rows)
    #expect(picking.ticked(among: rows) == [ids[2]])
    picking.tick(through: ids[0], in: rows)
    #expect(picking.ticked(among: rows) == ids)
    picking.begin(with: [ids[0]])
    picking.tick(through: ids[1], in: rows)
    #expect(picking.ticked(among: rows) == [ids[0], ids[1]])
    picking.begin(with: [ids[0]])
    picking.tick(through: ids[2], in: rows)
    #expect(picking.ticked(among: rows) == ids)
}

@MainActor @Test func selectAllTicksEveryChatListed() {
    let picking = ChatPicking(ticked: [ids[1]])
    picking.tickAll(ids.map(rowOf))
    #expect(picking.ticked(among: ids.map(rowOf)) == ids)
}

@MainActor @Test(.timeLimit(.minutes(1))) func oneYesDeletesEveryChatPickedOneAfterAnother()
    async throws
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let deletion = try deleting(ids.map { chat($0) }, rig)
    #expect(deletion.thing.question == "Delete 3 chats?")
    #expect(deletion.thing.consequence == "You can bring them back for 30 days.")
    #expect(deletion.name == nil)
    #expect(deletion.state == .ready)
    async let pressed: Void = deletion.delete()
    for id in ids {
        let sent = await sentCall(farEnd)
        #expect(sent["method"] == .string("session.delete"))
        #expect(params(sent)["session"] == .string(id.rawValue))
        #expect(params(sent)["expect"] == .int(42))
        // The question stays, about all of them, until the last is gone.
        #expect(deletion.state == .sending)
        #expect(deletion.thing == .chats(3, .picked, staying: 0))
        await farEnd.write(resultLine(callNumber(sent), deleted))
    }
    await pressed
    #expect(deletion.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChatThatDoesNotGoStopsTheRestAndIsNamedAndTheNextYesGoesOnFromIt() async throws {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let deletion = try deleting(ids.map { chat($0) }, rig)
    async let first: Void = deletion.delete()
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), deleted))
    let refused = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(refused), madeUpRefusal("run_open", kind: .conflict)))
    await first
    #expect(deletion.thing == .chats(2, .picked, staying: 0))
    #expect(deletion.name == .chat(.named(RecordText("Chat ses_2"))))
    guard case .refused = deletion.state else {
        Issue.record("not refused: \(deletion.state)")
        return
    }
    async let second: Void = deletion.delete()
    for id in ids[1...] {
        let sent = await sentCall(farEnd)
        #expect(params(sent)["session"] == .string(id.rawValue))
        await farEnd.write(resultLine(callNumber(sent), deleted))
    }
    await second
    #expect(deletion.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func anAnswerThatCameLateLeavesTheRestForANewYes() async throws {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let deletion = try deleting(ids.map { chat($0) }, rig)
    async let first: Void = deletion.delete()
    _ = await sentCall(farEnd)
    rig.sendSwitch.mayBeSent = false
    await farEnd.close()
    await first
    #expect(deletion.state == .notConfirmed)
    #expect(deletion.thing == .chats(3, .picked, staying: 0))
    // The link is back, and the same act is sent again by itself.
    let back = await rig.linkBack()
    await back.write(resultLine(callNumber(await sentCall(back)), deleted))
    await rig.until { deletion.state == .ready }
    #expect(deletion.thing == .chats(2, .picked, staying: 0))
    async let second: Void = deletion.delete()
    for id in ids[1...] {
        let sent = await sentCall(back)
        #expect(params(sent)["session"] == .string(id.rawValue))
        await back.write(resultLine(callNumber(sent), deleted))
    }
    await second
    #expect(deletion.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func chatsThatAreNotFinishedStayAndTheQuestionSaysHowMany()
    async throws
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let working = chat(ids[0], state: .working)
    let unsaved = chat(ids[1], newest: nil)
    let deletion = try deleting([working, chat(ids[2]), unsaved], rig)
    #expect(deletion.thing == .chats(1, .picked, staying: 2))
    #expect(
        deletion.thing.consequence
            == "2 chats that aren't finished stay. You can bring it back for 30 days.")
    async let pressed: Void = deletion.delete()
    let sent = await sentCall(farEnd)
    #expect(params(sent)["session"] == .string(ids[2].rawValue))
    await farEnd.write(resultLine(callNumber(sent), deleted))
    await pressed
    #expect(deletion.state == .done)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func noneGoWhileNoneIsSavedYet() async throws {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let deletion = try deleting([chat(ids[1], newest: nil), chat(ids[2], newest: nil)], rig)
    #expect(deletion.notYet == "This chat can be deleted once its first message is saved.")
    #expect(deletion.name == .chat(.named(RecordText("Chat ses_2"))))
    await deletion.delete()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test func theQuestionSaysWhichChatsGo() throws {
    let rig = ActRig()
    let chats = ids.map { chat($0) }
    func asked(_ chats: [Session], _ group: ChatGroup, folder: Folder? = nil) throws -> PickedDelete
    {
        try #require(
            PickedDelete(of: chats, group, folder: folder, in: store(chats), acts: rig.runner))
    }
    let every = try asked(chats, .all)
    #expect(every.thing.question == "Delete all 3 chats?")
    #expect(every.thing.yes == "Delete 3 chats")
    #expect(
        every.thing.consequence
            == "Your jobs, artifacts and memory stay. You can bring chats back for 30 days.")
    #expect(every.name == nil)
    // One stays, so it isn't all of them.
    let most = try asked([chat(ids[0], state: .asking)] + chats[1...], .all)
    #expect(most.thing.question == "Delete 2 chats?")
    #expect(most.thing.consequence.text.hasPrefix("1 chat that isn't finished stays. Your jobs"))
    let trips = MadeUp.folder("trips", name: "Trips")
    let filed = try asked(chats, .inFolder, folder: trips)
    #expect(filed.thing.question == "Delete the 3 chats in this folder?")
    #expect(filed.name == .record(RecordText("Trips")))
    #expect(
        try asked([chats[0]], .inFolder, folder: trips).thing.question
            == "Delete the chat in this folder?")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatDeletedElsewhereIsPassedOver() async throws {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let chats = ids.map { chat($0) }
    let held = store(chats)
    let deletion = try #require(PickedDelete(of: chats, in: held, acts: rig.runner))
    let window = DeletionAsked.of(Navigation(), local: [:])
    window.ask(deletion, acts: rig.runner)
    held.sessions[ids[0]] = nil
    #expect(deletion.thing == .chats(2, .picked, staying: 0))
    async let pressed: Void = deletion.delete()
    for id in ids[1...] {
        let sent = await sentCall(farEnd)
        #expect(params(sent)["session"] == .string(id.rawValue))
        // The service's changes say so before its answer does.
        held.sessions[id] = nil
        #expect(window.shown(acts: rig.runner) != nil)
        await farEnd.write(resultLine(callNumber(sent), deleted))
    }
    await pressed
    #expect(deletion.state == .done)
    #expect(window.shown(acts: rig.runner) != nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theLastOnesDeletedElsewhereMeanwhileLeaveItDone() async throws {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let chats = ids.map { chat($0) }
    let held = store(chats)
    let deletion = try #require(PickedDelete(of: chats, in: held, acts: rig.runner))
    async let pressed: Void = deletion.delete()
    let sent = await sentCall(farEnd)
    held.sessions = [:]
    await farEnd.write(resultLine(callNumber(sent), deleted))
    await pressed
    #expect(deletion.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func anAnswerThatCameLateEndsItOnceTheRestWereDeletedElsewhere() async throws {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let chats = ids.map { chat($0) }
    let held = store(chats)
    let deletion = try #require(PickedDelete(of: chats, in: held, acts: rig.runner))
    async let pressed: Void = deletion.delete()
    _ = await sentCall(farEnd)
    rig.sendSwitch.mayBeSent = false
    await farEnd.close()
    await pressed
    for id in ids[1...] { held.sessions[id] = nil }
    let back = await rig.linkBack()
    await back.write(resultLine(callNumber(await sentCall(back)), deleted))
    await rig.until { deletion.control.state == .done }
    #expect(deletion.state == .done)
}

@MainActor @Test func theQuestionGoesOnceEveryChatWasDeletedElsewhere() throws {
    let rig = ActRig()
    let chats = ids.map { chat($0) }
    let held = store(chats)
    let deletion = try #require(PickedDelete(of: chats, in: held, acts: rig.runner))
    let window = DeletionAsked.of(Navigation(), local: [:])
    window.ask(deletion, acts: rig.runner)
    held.sessions = [:]
    #expect(window.shown(acts: rig.runner) == nil)
    // Nor is it asked again once one of them was brought back.
    held.sessions[ids[0]] = chats[0]
    #expect(window.shown(acts: rig.runner) == nil)
}

@MainActor @Test func oneChatPickedIsNamedAndNoneAsksNothing() throws {
    let rig = ActRig()
    let one = try deleting([chat(ids[0])], rig)
    #expect(one.thing.question == "Delete 1 chat?")
    #expect(one.name == .chat(.named(RecordText("Chat ses_1"))))
    #expect(PickedDelete(of: [], in: Store(), acts: rig.runner) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theQuestionCannotBeTakenBackBetweenTwoChats()
    async throws
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let chats = ids.map { chat($0) }
    let held = store(chats)
    let deletion = try #require(PickedDelete(of: chats, in: held, acts: rig.runner))
    let window = DeletionAsked.of(Navigation(), local: [:])
    window.ask(deletion, acts: rig.runner)
    async let pressed: Void = deletion.delete()
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), deleted))
    let second = await sentCall(farEnd)
    window.cancel()
    #expect(window.shown(acts: rig.runner) != nil)
    await farEnd.write(resultLine(callNumber(second), deleted))
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), deleted))
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMoveFilesEachChatAndEndsThePicking() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let held = store([chat(ids[0]), chat(ids[1], in: home.rawValue), chat(ids[2])])
    let picking = ChatPicking(ticked: ids)
    let move = PickedMove(in: held, acts: rig.runner)
    async let pressed: Void = move.file(ids, in: home, picked: picking)
    // The second is there already.
    for id in [ids[0], ids[2]] {
        let sent = await sentCall(farEnd)
        #expect(sent["method"] == .string("session.file"))
        #expect(params(sent)["session"] == .string(id.rawValue))
        #expect(params(sent)["folder"] == .string(home.rawValue))
        #expect(move.isGoing)
        await farEnd.write(resultLine(callNumber(sent), SessionFileReturns(atPos: 43)))
    }
    await pressed
    #expect(!move.isGoing)
    #expect(!picking.isOn)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMoveThatStopsLeavesTheRestTicked() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let picking = ChatPicking(ticked: ids)
    let move = PickedMove(in: store(ids.map { chat($0) }), acts: rig.runner)
    async let pressed: Void = move.file(ids, in: home, picked: picking)
    await farEnd.write(
        resultLine(callNumber(await sentCall(farEnd)), SessionFileReturns(atPos: 43)))
    let refused = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(refused), madeUpRefusal("no_such", kind: .conflict)))
    await pressed
    #expect(picking.isOn)
    #expect(picking.ticked(among: ids.map(rowOf)) == [ids[1], ids[2]])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMoveGoesOnOnceALostAnswerComes() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let picking = ChatPicking(ticked: ids)
    let move = PickedMove(in: store(ids.map { chat($0) }), acts: rig.runner)
    async let pressed: Void = move.file(ids, in: home, picked: picking)
    _ = await sentCall(farEnd)
    rig.sendSwitch.mayBeSent = false
    await farEnd.close()
    await pressed
    #expect(picking.ticked(among: ids.map(rowOf)) == ids)
    await move.came(picked: picking)
    #expect(picking.ticked(among: ids.map(rowOf)) == ids)
    // The link is back, and the same act is sent again by itself.
    let back = await rig.linkBack()
    let moved = SessionFileReturns(atPos: 43)
    await back.write(resultLine(callNumber(await sentCall(back)), moved))
    await rig.until { move.control.state == .done }
    // The owner keeps the second where it is.
    picking.toggle(ids[1])
    async let rest: Void = move.came(picked: picking)
    let sent = await sentCall(back)
    #expect(params(sent)["session"] == .string(ids[2].rawValue))
    #expect(params(sent)["folder"] == .string(home.rawValue))
    await back.write(resultLine(callNumber(sent), moved))
    await rest
    #expect(!picking.isOn)
}
