// The owner changes a message in an open chat: the box holds what they
// wrote, sending it stands in for the old message at once, a refusal leaves
// the old one with the box open, and the arrows show the version before. One
// that no run has read yet is taken back instead.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let photo = MessageImage(
    blob: BlobRef(id: "made-up-photo", bytes: 1_000), mediaType: "image/png", width: 280,
    height: 140)

private let paper = MessageFile(
    name: "made-up-milk.pdf", fileKind: .pdf, blob: BlobRef(id: "made-up-paper", bytes: 1_000),
    pages: 2, pictures: 0)

/// An open chat of two exchanges on a source whose service the test plays.
@MainActor private final class EditRig {
    let transport = PipeTransport(listeningOn: [loaderSocket])
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let source: Source
    let chat: OpenChat
    let runner: ActRunner

    init() throws {
        source = Source(
            role: LinkRole(rawValue: "service"), transport: transport, clock: clock,
            log: LogList(), appVersion: "0.0.1")
        runner = ActRunner(
            client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
            presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
        source.store.applyRead(
            SessionGetReturns(session: try chatRecord(sessionJSON(run: "r2")), atPos: 100))
        _ = source.store.openTimeline(of: SessionId(rawValue: "s1"))
        chat = OpenChat(session: SessionId(rawValue: "s1"), source: source, acts: runner)
        try holds(first, at: 100)
    }

    private let first = [
        messageJSON("m1", "Tea?"), replyJSON("y1"),
        messageJSON("m2", "Milk\u{a0}or oat?", run: "r2", images: [photo], files: [paper]),
        replyJSON("y2", run: "r2"),
    ]

    /// The newest page, with these items after the first two exchanges.
    func holds(_ more: [String], at place: Pos) throws {
        let items = place == 100 ? more : first + more
        source.store.applyNewestPage(
            SessionTimelineReturns(
                items: try items.map { try chatRecord($0) },
                runs: try ["r1", "r2", "r3"].map { try chatRecord(runJSON($0, fields: endedDone)) },
                earlier: nil, atPos: place),
            of: SessionId(rawValue: "s1"))
    }

    func connect(_ capabilities: [String] = ["link", "sessions"]) async -> PipeFarEnd {
        async let connecting = source.client.connect(path: loaderSocket)
        let farEnd = await transport.nextFarEnd()
        let hello = await sentCall(farEnd)
        await farEnd.write(
            resultLine(
                callNumber(hello),
                LinkHelloReturns(
                    protocol: 1, minor: 0, role: LinkRole(rawValue: "service"),
                    capabilities: capabilities,
                    limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
                    owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")))
        _ = await connecting
        return farEnd
    }

    var state: ChatState? {
        guard case .shown(let state) = chat.page else { return nil }
        return state
    }

    /// The ids of the messages and replies on the page.
    var shown: [String] {
        state?.rows.map(\.id).filter { !$0.hasPrefix("run:") } ?? []
    }

    func row(_ message: String) -> MessageRow? {
        for case .message(let row) in state?.rows ?? [] where row.id == message { return row }
        return nil
    }
}

private func id(_ message: String) -> ItemId { ItemId(rawValue: message) }

@MainActor @Test func theBoxHoldsTheMessageAsTheOwnerWroteIt() throws {
    let rig = try EditRig()
    #expect(rig.row("m2")?.canChange == true)
    rig.chat.change(id("m2"))
    let edit = try #require(rig.chat.edit)
    // The page draws the space as a plain one; the box keeps their own.
    #expect(edit.text == "Milk\u{a0}or oat?")
    #expect(edit.attachments.map(\.image) == [photo, nil])
    #expect(edit.attachments.map(\.file) == [nil, paper] && edit.canSend)
    edit.text = "  "
    #expect(edit.canSend)
    edit.remove(photo.blob.id)
    #expect(edit.canSend)
    edit.remove(paper.blob.id)
    #expect(!edit.canSend)
    rig.chat.cancelChange()
    #expect(rig.chat.edit == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChangedMessageStandsInForTheOldOneFromThePress()
    async throws
{
    let rig = try EditRig()
    let farEnd = await rig.connect()
    rig.chat.change(id("m1"))
    rig.chat.edit?.text = "Coffee?"
    async let sent: Void = rig.chat.sendChange()
    let call = await sentCall(farEnd)
    guard case .object(let params) = call["params"] else { return }
    #expect(params["text"] == .string("Coffee?") && params["replaces"] == .string("m1"))
    // All from the old message on is gone while the new one is on its way.
    #expect(rig.shown == ["message:sending:1"])
    // It goes once, and nothing else can be opened or shown under it.
    await rig.chat.sendChange()
    rig.chat.cancelChange()
    rig.chat.show(version: id("m1"))
    #expect(rig.chat.edit != nil && rig.chat.version == nil)
    await farEnd.write(
        resultLine(callNumber(call), SessionSendReturns(message: id("m3"), kept: false, atPos: 101))
    )
    await sent
    #expect(rig.chat.edit == nil && rig.shown == ["message:m3"])
    try rig.holds([messageJSON("m3", "Coffee?", run: "r3", replaces: "m1")], at: 102)
    #expect(rig.shown == ["message:m3"])
    #expect(
        rig.row("m3")?.versions
            == MessageVersions(number: 2, count: 2, earlier: id("m1"), later: nil))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageWaitsForTheUndoOfWhatCameSince()
    async throws
{
    let rig = try EditRig()
    let farEnd = await rig.connect(["link", "sessions", "undo"])
    let edited = stepJSON("s1", step: 1, label: "edited_file", actionClass: "reversible_write")
    try rig.holds([messageJSON("m3", "Tidy up", run: "r3"), edited], at: 101)
    rig.chat.change(id("m3"))
    let since = try #require(rig.chat.edit?.since)
    async let opened: Void = rig.source.loader.open(Calls.undoPlan, since.undo.plan)
    let plan =
        try chatRecord(
            #"""
            {"plan": {"session": "s1", "plan_hash": "h1", "lines": [
              {"effect": 1, "tool": "edit_file", "target": \#(madeUpWords("a.txt")),
               "heading": "will_undo", "paths": [{"path": "a.txt"}], "makes_up": false,
               "unsure": false}]}, "at_pos": 3}
            """#) as UndoPlanReturns
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), plan))
    await opened
    async let sent: Void = rig.chat.sendChange()
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), plan))
    let undo = await sentCall(farEnd)
    #expect(undo["method"] == .string("undo.apply"))
    #expect(rig.chat.edit?.isSending == true && rig.shown.contains("message:m3"))
    await farEnd.write(refusalLine(callNumber(undo), madeUpRefusal("run_open", kind: .conflict)))
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), plan))
    await sent
    // Nothing was sent, and the box is open with its words.
    #expect(rig.chat.edit?.canSend == true && rig.chat.sends?.sends.isEmpty == true)
    #expect(since.problem != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalLeavesTheChatAndTheBoxAsTheyWere()
    async throws
{
    let rig = try EditRig()
    let farEnd = await rig.connect()
    let before = rig.shown
    rig.chat.change(id("m1"))
    rig.chat.edit?.text = "Coffee?"
    async let sent: Void = rig.chat.sendChange()
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), madeUpRefusal("cap_reached", kind: .denied)))
    await sent
    #expect(rig.shown == before)
    #expect(rig.chat.edit?.text == "Coffee?" && rig.chat.edit?.canSend == true)
    #expect(rig.chat.edit?.refusal?.text == "made-up words")
    // It is said in the box alone, and the composer's own draft is as it was.
    #expect(rig.chat.sends?.refused == nil && rig.chat.draft == "")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChangeRefusedForWhatItSendsSaysItAndTheNextPressIsTheYes() async throws {
    let rig = try EditRig()
    let farEnd = await rig.connect(["link", "sessions", "models", "links"])
    let loader = rig.source.loader
    async let models: Void = loader.open(Calls.modelList, ModelListParams())
    await farEnd.write(
        resultLine(
            callNumber(await sentCall(farEnd)),
            ModelsMadeUp.models([ModelsMadeUp.paid, ModelsMadeUp.local], main: "paid")))
    await models
    let trip = MessageLink(thingKind: .chat, id: "trip", title: "Trip to Porto")
    try rig.holds([messageJSON("m3", "Look", run: "r3", links: [trip])], at: 101)
    rig.chat.change(id("m3"))
    await readLink(
        DraftLink(sent: trip, now: nil), isKept: false, loader, farEnd)
    #expect(rig.chat.changeSendsOut == nil)
    async let sent: Void = rig.chat.sendChange()
    let call = await sentCall(farEnd, "session.send")
    #expect(sendOut(call) == .null)
    await farEnd.write(refusalLine(callNumber(call), madeUpRefusal("goes_out", kind: .denied)))
    let asked = await sentCall(farEnd, "link.find")
    let kept = madeUpChoice("trip", "Trip to Porto", isKept: true)
    await farEnd.write(
        resultLine(callNumber(asked), LinkFindReturns(choices: [kept], atPos: 1)))
    await sent
    #expect(rig.chat.changeSendsOut != nil)
    async let again: Void = rig.chat.sendChange()
    let second = await sentCall(farEnd, "session.send")
    #expect(sendOut(second) == .bool(true))
    await farEnd.write(refusalLine(callNumber(second), madeUpRefusal("run_open", kind: .conflict)))
    await farEnd.write(
        resultLine(
            callNumber(await sentCall(farEnd, "link.find")),
            LinkFindReturns(choices: [kept], atPos: 1)))
    await again
}

private func sendOut(_ call: [String: Json]) -> Json? {
    guard case .object(let params) = call["params"] else { return nil }
    return params["send_out"] ?? .null
}

/// The next call of this name. Reads the page makes of its own are passed over.
private func sentCall(_ farEnd: PipeFarEnd, _ method: String) async -> [String: Json] {
    while true {
        let call = await sentCall(farEnd)
        if call["method"] == .string(method) || Task.isCancelled { return call }
    }
}

@MainActor
@Test(.timeLimit(.minutes(1)), arguments: [("", "Coffee?"), ("Half", "Half\n\nCoffee?")])
func wordsWhoseMessageIsGoneGoToTheComposer(typed: String, draft: String) async throws {
    let rig = try EditRig()
    let farEnd = await rig.connect()
    rig.chat.draft = typed
    rig.chat.change(id("m2"))
    rig.chat.edit?.text = "Coffee?"
    async let sent: Void = rig.chat.sendChange()
    let call = await sentCall(farEnd)
    // The chat went on from another message meanwhile, from another window.
    try rig.holds([messageJSON("m3", "Water?", run: "r3", replaces: "m1")], at: 101)
    await farEnd.write(
        refusalLine(callNumber(call), madeUpRefusal("changed_since_shown", kind: .invalidInput)))
    await sent
    #expect(rig.chat.edit == nil && rig.chat.draft == draft)
    #expect(rig.chat.sends?.refused != nil)
}

@MainActor @Test func theArrowsShowTheVersionBeforeAndTheNewestAgain() throws {
    let rig = try EditRig()
    try rig.holds(
        [
            messageJSON("m3", "Coffee?", run: "r3", replaces: "m1"), replyJSON("y3", run: "r3"),
        ], at: 101)
    #expect(rig.shown == ["message:m3", "reply:y3"])
    #expect(rig.state?.isEarlierVersion == false && rig.row("m3")?.canChange == true)

    rig.chat.show(version: id("m1"))
    #expect(rig.shown == ["message:m1", "reply:y1", "message:m2", "reply:y2"])
    #expect(rig.state?.isEarlierVersion == true)
    #expect(rig.row("m1")?.versions?.later == id("m3"))
    #expect(rig.row("m1")?.canChange == false && rig.row("m2")?.canChange == false)

    // The newest version is shown as one, so a later change moves on with it.
    rig.chat.show(version: id("m3"))
    #expect(rig.chat.version == nil && rig.shown == ["message:m3", "reply:y3"])
    rig.chat.show(version: id("m1"))
    rig.chat.showNewestVersion()
    #expect(rig.state?.isEarlierVersion == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func olderPagesAreReadUntilTheReplacedMessageIsHeld()
    async throws
{
    let rig = try EditRig()
    let farEnd = await rig.connect()
    let store = rig.source.store
    store.applyNewestPage(
        SessionTimelineReturns(
            items: [try chatRecord(messageJSON("m3", "Coffee?", run: "r3", replaces: "m1"))],
            runs: [], earlier: Cursor(rawValue: "page-two"), atPos: 101),
        of: SessionId(rawValue: "s1"))
    #expect(rig.state?.missesReplaced == true)
    async let reading: Void = rig.chat.readToReplaced()
    for (message, earlier) in [("m2", "page-three"), ("m1", "page-four")] {
        let read = await sentCall(farEnd)
        #expect(read["method"] == .string("session.timeline"))
        await farEnd.write(
            resultLine(
                callNumber(read),
                SessionTimelineReturns(
                    items: [try chatRecord(messageJSON(message, "made-up"))], runs: [],
                    earlier: Cursor(rawValue: earlier), atPos: 102)))
    }
    await reading
    #expect(rig.state?.missesReplaced == false && rig.state?.earlier == true)
    #expect(rig.chat.timeline.oldest == "m1")
    #expect(rig.row("m3")?.versions?.number == 2)
}

/// A message sent while the run works, which it has not read yet.
@MainActor private func waits(_ message: String, in rig: EditRig) throws {
    guard case .message(let item) = try chatRecord(message) as Item else { return }
    let working: Session = try chatRecord(sessionJSON(state: "working", run: "r2"))
    rig.source.store.applyRead(SessionGetReturns(session: working, atPos: 101))
    rig.source.store.waiting = [WaitingMessage(session: working, message: item)]
}

@MainActor
@Test(.timeLimit(.minutes(1)), arguments: [("", "Honey?"), ("Half", "Honey?\n\nHalf")])
func aWaitingMessageIsTakenBackIntoTheMessageBox(typed: String, draft: String) async throws {
    let rig = try EditRig()
    let farEnd = await rig.connect(["link", "sessions", "safe_mode_messages"])
    try waits(messageJSON("m3", "Honey?", run: nil, images: [photo]), in: rig)
    #expect(rig.row("m3")?.moment == .next(RunId(rawValue: "r2")))
    #expect(rig.row("m3")?.canTakeBack == true && rig.row("m2")?.canTakeBack == false)
    rig.chat.draft = typed
    let waiting = MessageTakeBack(id("m3"), in: rig.chat, acts: rig.runner)
    async let changed = waiting.change()
    let call = await sentCall(farEnd, "session.take_back")
    guard case .object(let params) = call["params"] else { return }
    #expect(params["message"] == .string("m3"))
    // The words are in one place at a time, or they could be sent twice.
    #expect(rig.chat.draft == typed)
    // A run that ends meanwhile takes the message out of the inbox's list.
    rig.source.store.waiting = []
    await farEnd.write(resultLine(callNumber(call), SessionTakeBackReturns(atPos: 102)))
    #expect(await changed)
    #expect(rig.chat.draft == draft)
    #expect(rig.chat.attachments?.all.map(\.image) == [photo])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageTheRunReadFirstStaysAndItsWordsToo()
    async throws
{
    let rig = try EditRig()
    let farEnd = await rig.connect(["link", "sessions", "safe_mode_messages"])
    try waits(messageJSON("m3", "Honey?", run: nil), in: rig)
    let waiting = MessageTakeBack(id("m3"), in: rig.chat, acts: rig.runner)
    async let changed = waiting.change()
    let call = await sentCall(farEnd, "session.take_back")
    await farEnd.write(
        refusalLine(callNumber(call), madeUpRefusal("already_running", kind: .invalidInput)))
    #expect(await changed == false)
    #expect(rig.chat.draft.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRemovedMessageGoesNowhereElse() async throws {
    let rig = try EditRig()
    let farEnd = await rig.connect(["link", "sessions", "safe_mode_messages"])
    try waits(messageJSON("m3", "Honey?", run: nil), in: rig)
    let waiting = MessageTakeBack(id("m3"), in: rig.chat, acts: rig.runner)
    async let removed: Void = waiting.remove()
    let call = await sentCall(farEnd, "session.take_back")
    await farEnd.write(resultLine(callNumber(call), SessionTakeBackReturns(atPos: 102)))
    await removed
    #expect(rig.chat.draft.isEmpty)
    // The record says that it was taken back, and the chat shows it no more.
    try rig.holds([messageJSON("m3", "Honey?", run: nil, takenBack: true)], at: 103)
    #expect(rig.row("m3") == nil)
}

@MainActor @Test func oneThatStandsInForAnotherIsNotTakenBack() throws {
    let rig = try EditRig()
    try waits(messageJSON("m3", "Honey?", run: nil, replaces: "m2"), in: rig)
    #expect(rig.row("m3")?.canTakeBack == false)
    #expect(rig.row("m3")?.moment == .waiting(nil))
}
