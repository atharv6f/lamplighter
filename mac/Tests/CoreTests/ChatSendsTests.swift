// The owner's messages on their way: a message's row at each moment from
// the press to the service's record, and each way a row ends with no id.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

// The test library has an `Attachment` of its own.
private typealias Attachment = Core.Attachment

private let chat = SessionId(rawValue: "s1")

/// A chat's sends on an act runner, with a count of the newest page's reads
/// again.
@MainActor private final class SendRig {
    let acts = ActRig()
    var readsAgain = 0
    var sends: ChatSends!

    init() throws {
        let store = acts.link.store
        store.applyRead(SessionGetReturns(session: try chatRecord(sessionJSON()), atPos: 1))
        _ = store.openTimeline(of: chat)
        store.applyNewestPage(MadeUp.timelinePage([], at: 1), of: chat)
        sends = ChatSends(session: chat, acts: acts.runner, store: store) { [weak self] in
            self?.readsAgain += 1
        }
    }

    /// The service saved these messages, as the newest page read again
    /// gives them.
    func serviceHolds(_ messages: [String], at place: Pos) throws {
        acts.link.store.applyNewestPage(
            SessionTimelineReturns(
                items: try messages.map { try chatRecord($0) }, runs: [], earlier: nil,
                atPos: place), of: chat)
    }

    /// Sends the text, and answers its act with the line given.
    func send(_ text: String, attachments: [Attachment] = [], answer: (Int) -> [UInt8]) async {
        let farEnd = await acts.link.connect()
        async let sent: Void = sends.send(text, attachments: attachments)
        let call = await sentCall(farEnd)
        #expect(sends.rows.map(\.moment) == [.sending])
        await farEnd.write(answer(callNumber(call)))
        await sent
    }

    /// Sends the text, and drops the link before any answer.
    func sendWithNoAnswer(_ text: String, attachments: [Attachment] = []) async {
        let farEnd = await acts.link.connect()
        async let sent: Void = sends.send(text, attachments: attachments)
        _ = await sentCall(farEnd)
        acts.sendSwitch.mayBeSent = false
        await farEnd.close()
        await sent
    }
}

private func answered(_ message: String, kept: Bool = false) -> (Int) -> [UInt8] {
    { resultLine($0, SessionSendReturns(message: ItemId(rawValue: message), kept: kept, atPos: 5)) }
}

private func refused(
    _ reason: String, effect: FailureEffect, kind: FailureKind = .unavailable
) -> (Int) -> [UInt8] {
    { refusalLine($0, madeUpRefusal(reason, kind: kind, effect: effect)) }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessagesRowIsSentUntilItsRecordArrives()
    async throws
{
    let rig = try SendRig()
    await rig.send("Plan a made-up trip", answer: answered("m9"))
    #expect(rig.sends.rows.map(\.moment) == [.sent])
    #expect(rig.sends.rows.map(\.id) == ["m9"])
    try rig.serviceHolds([messageJSON("m9", "Plan a made-up trip")], at: 6)
    #expect(rig.sends.rows.isEmpty)
    #expect(rig.readsAgain == 0)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageSafeModeKeepsSaysSo() async throws {
    let rig = try SendRig()
    await rig.send("Plan a made-up trip", answer: answered("m9", kept: true))
    #expect(rig.sends.rows.map(\.moment) == [.kept])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageWithNoAnswerIsTheFirstLikeItThatArrives()
    async throws
{
    let rig = try SendRig()
    await rig.sendWithNoAnswer("Plan a made-up trip")
    // The time for the first send's repeat by itself passes, so the second
    // press finds only its own act on the link.
    await rig.acts.runnerWaits()
    rig.acts.clock.advance(by: Limits.actRepeatSeconds)
    await rig.acts.until { rig.acts.clock.waitCount == 1 }
    rig.acts.sendSwitch.mayBeSent = true
    await rig.sendWithNoAnswer("Plan a made-up trip")
    #expect(rig.sends.rows.map(\.moment) == [.notConfirmed, .notConfirmed])
    // One message with that text arrives: it is the first send's, and only
    // the first's.
    try rig.serviceHolds([messageJSON("m9", "Plan a made-up trip")], at: 6)
    #expect(rig.sends.rows.map(\.moment) == [.notConfirmed])
    // A message with another text is no send's.
    try rig.serviceHolds(
        [messageJSON("m9", "Plan a made-up trip"), messageJSON("m10", "Another made-up text")],
        at: 7)
    #expect(rig.sends.rows.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalThatSavedNothingGivesTheTextBack()
    async throws
{
    let rig = try SendRig()
    await rig.send("Plan a made-up trip", answer: refused("local_model_down", effect: .none))
    #expect(rig.sends.rows.isEmpty)
    #expect(rig.sends.givenBack?.text == "Plan a made-up trip")
    #expect(rig.sends.givenBack?.refusal?.text == "made-up words")
    #expect(rig.readsAgain == 0)
    rig.sends.tookGivenBack()
    #expect(rig.sends.givenBack == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSendTheCapEndedDrawsTheSavedMessageOnceAndPutsNoTextBack()
    async throws
{
    let rig = try SendRig()
    await rig.send("Plan a made-up trip", answer: refused("cap_reached", effect: .done))
    #expect(rig.sends.rows.isEmpty)
    #expect(rig.readsAgain == 1)
    #expect(rig.sends.givenBack == nil)
    #expect(rig.sends.refused?.after.message?.text == "made-up words")
    // The run's ending offers the cap; the composer does not offer it twice.
    #expect(rig.sends.refused?.offersTheCap == false)
    try rig.serviceHolds([messageJSON("m9", "Plan a made-up trip")], at: 6)
    let messages = shownRows(rig.acts.link.store, sends: rig.sends.rows).filter {
        if case .message = $0 { return true }
        return false
    }
    #expect(messages.map(\.id) == ["message:m9"])
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSendRefusedByAFaultSaysLamplighterHitOneAndOffersNoCap() async throws {
    let rig = try SendRig()
    await rig.send(
        "Plan a made-up trip", answer: refused("service_fault", effect: .none, kind: .fatal))
    #expect(rig.sends.refused?.after.fault == true)
    #expect(rig.sends.refused?.after.message?.text == "made-up words")
    #expect(rig.sends.refused?.offersTheCap == false)
    #expect(rig.sends.givenBack?.text == "Plan a made-up trip")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSendRefusedAtTheCapThatSavedNothingOffersTheCap() async throws {
    let rig = try SendRig()
    await rig.send("Plan a made-up trip", answer: refused("cap_reached", effect: .none))
    #expect(rig.sends.refused?.offersTheCap == true)
    #expect(rig.sends.refused?.after.fault == false)
    #expect(rig.sends.givenBack?.text == "Plan a made-up trip")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSendBeforeAModelIsChosenGivesTheTextBackAndOffersTheModels() async throws {
    let rig = try SendRig()
    await rig.send(
        "Plan a made-up trip", answer: refused("no_model", effect: .none, kind: .invalidInput))
    #expect(rig.sends.rows.isEmpty)
    #expect(rig.sends.refused?.after.message?.text == "made-up words")
    #expect(rig.sends.refused?.after.needsModel == true)
    #expect(rig.sends.givenBack?.text == "Plan a made-up trip")
}

@MainActor @Test(.timeLimit(.minutes(1))) func theNextPressTakesTheLastRefusalAway() async throws {
    let rig = try SendRig()
    await rig.send("Plan a made-up trip", answer: refused("cap_reached", effect: .none))
    rig.acts.sendSwitch.mayBeSent = false
    await rig.sends.send("Plan a made-up trip")
    #expect(rig.sends.refused == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSendNotKnownToBeSavedStaysUntilTheOwnerLooks()
    async throws
{
    let rig = try SendRig()
    await rig.send("Plan a made-up trip", answer: refused("made_up_reason", effect: .unknown))
    #expect(rig.readsAgain == 1)
    #expect(rig.sends.rows.map(\.moment) == [.notKnown])
    #expect(rig.sends.givenBack == nil)
    await rig.sends.seeWhatWasSaved(1)
    #expect(rig.sends.rows.isEmpty)
    #expect(rig.readsAgain == 2)
    #expect(rig.sends.givenBack == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSendNotKnownToBeSavedGoesWhenTheServiceHoldsIt()
    async throws
{
    let rig = try SendRig()
    await rig.send("Plan a made-up trip", answer: refused("made_up_reason", effect: .unknown))
    try rig.serviceHolds([messageJSON("m9", "Plan a made-up trip")], at: 6)
    #expect(rig.sends.rows.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSendThatCannotGoGivesTheTextBack() async throws {
    let rig = try SendRig()
    rig.acts.sendSwitch.mayBeSent = false
    await rig.sends.send("Plan a made-up trip")
    #expect(rig.sends.rows.isEmpty)
    #expect(rig.sends.givenBack?.text == "Plan a made-up trip")
    #expect(rig.sends.givenBack?.refusal == nil)
}

private func added(_ id: String) -> Attachment {
    Attachment(id: "upload-\(id)", name: nil, kind: .image, state: .image(madeUpImage(id)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessagesImagesAreDrawnWhileItIsOnItsWay()
    async throws
{
    let rig = try SendRig()
    await rig.send("", attachments: [added("b1"), added("b2")], answer: answered("m9"))
    #expect(rig.sends.rows.map(\.images) == [[madeUpImage("b1"), madeUpImage("b2")]])
    #expect(rig.sends.rows.map(\.hasWords) == [false])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedMessageGivesItsImagesBack() async throws {
    let rig = try SendRig()
    await rig.send(
        "What is this?", attachments: [added("b1")], answer: refused("made-up", effect: .none))
    #expect(rig.sends.givenBack?.attachments == [added("b1")])
}

@MainActor @Test(.timeLimit(.minutes(1))) func twoMessagesOfImagesAloneAreToldApartByThem()
    async throws
{
    let rig = try SendRig()
    await rig.sendWithNoAnswer("", attachments: [added("b1")])
    #expect(rig.sends.rows.count == 1)
    try rig.serviceHolds([messageJSON("m9", "", images: [madeUpImage("b2")])], at: 6)
    #expect(rig.sends.rows.count == 1)
    try rig.serviceHolds(
        [
            messageJSON("m9", "", images: [madeUpImage("b2")]),
            messageJSON("m10", "", images: [madeUpImage("b1")]),
        ], at: 7)
    #expect(rig.sends.rows.isEmpty)
}

private func added(_ file: MessageFile) -> Attachment {
    Attachment(
        id: "upload-\(file.blob.id)", name: RecordText(file.name), kind: .file, state: .file(file))
}

@MainActor @Test(.timeLimit(.minutes(1))) func twoMessagesOfFilesAloneAreToldApartByThem()
    async throws
{
    let rig = try SendRig()
    await rig.sendWithNoAnswer("", attachments: [added(madeUpFile("f1"))])
    #expect(rig.sends.rows.map(\.files) == [[madeUpFile("f1")]])
    try rig.serviceHolds([messageJSON("m9", "", files: [madeUpFile("f2")])], at: 6)
    #expect(rig.sends.rows.count == 1)
    try rig.serviceHolds(
        [
            messageJSON("m9", "", files: [madeUpFile("f2")]),
            messageJSON("m10", "", files: [madeUpFile("f1")]),
        ], at: 7)
    #expect(rig.sends.rows.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func twoMessagesOfMarkedAnswersAreToldApartByThem()
    async throws
{
    let rig = try SendRig()
    let choice = ItemId(rawValue: "c1")
    let farEnd = await rig.acts.link.connect()
    async let sent: Void = rig.sends.send(picked: ["Tuesday"], typed: "", to: choice)
    _ = await sentCall(farEnd)
    rig.acts.sendSwitch.mayBeSent = false
    await farEnd.close()
    await sent
    let saved = { (id: String, answer: String) in
        messageJSON(id, "").replacingOccurrences(
            of: #""kept""#,
            with: #""picked": [\#(madeUpWords(answer, source: "model"))], "kept""#)
    }
    try rig.serviceHolds([saved("m9", "Wednesday")], at: 6)
    #expect(rig.sends.rows.count == 1)
    try rig.serviceHolds([saved("m9", "Wednesday"), saved("m10", "Tuesday")], at: 7)
    #expect(rig.sends.rows.isEmpty)
}
