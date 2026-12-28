// The box at the foot of a job's page: a message goes into the chat of the
// result shown, or starts one about the job, and its chat opens only once the
// service saved it.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let night = SessionId(rawValue: "made-up-night")

/// The box of a made-up job's page, on a link of its own.
@MainActor private final class BoxRig {
    let acts = ActRig()
    let navigation = Navigation()
    let chat: JobPageChat

    init() {
        chat = JobPageChat(
            job: JobId(rawValue: "tea-notes"), acts: acts.runner, navigation: navigation)
        chat.start.draft = "Which one is cheaper?"
    }

    /// Sends the draft, and answers the call with the line. It gives back the
    /// call.
    func send(
        to place: JobPageChatPlace, sendOut: Bool = false,
        answer: @escaping @Sendable (Int) -> [UInt8]
    ) async -> [String: Json] {
        let farEnd = await acts.link.connect()
        async let sent: Void = chat.send(to: place, sendOut: sendOut)
        let line = await sentCall(farEnd)
        await farEnd.write(answer(callNumber(line)))
        await sent
        return line
    }
}

private func text(_ field: String, of line: [String: Json]) -> Json? {
    guard case .object(let params) = line["params"] else { return nil }
    return params[field]
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageUnderAResultGoesIntoItsChatAndOpensIt()
    async
{
    let rig = BoxRig()
    let saved = SessionSendReturns(message: ItemId(rawValue: "m1"), kept: false, atPos: 4)
    let line = await rig.send(to: .result(night)) { resultLine($0, saved) }
    #expect(line["method"] == .string("session.send"))
    #expect(text("session", of: line) == .string("made-up-night"))
    #expect(text("text", of: line) == .string("Which one is cheaper?"))
    #expect(rig.navigation.current == .chat(night))
    #expect(rig.chat.start.draft.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageWithNoResultShownStartsAChatAboutTheJob()
    async
{
    let rig = BoxRig()
    let started = SessionStartReturns(
        session: MadeUp.session("made-up-new"), message: ItemId(rawValue: "m1"), kept: false,
        atPos: 4)
    let line = await rig.send(to: .new) { resultLine($0, started) }
    #expect(line["method"] == .string("session.start"))
    #expect(
        text("about", of: line)
            == .object(["about_kind": .string("job"), "id": .string("tea-notes")]))
    #expect(rig.navigation.current == .chat(SessionId(rawValue: "made-up-new")))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedMessageStaysInTheBoxOnThePage() async {
    let rig = BoxRig()
    let page = rig.navigation.current
    _ = await rig.send(to: .result(night)) {
        refusalLine($0, madeUpRefusal("no_such", kind: .invalidInput))
    }
    #expect(rig.chat.start.draft == "Which one is cheaper?")
    #expect(rig.navigation.current == page)
    #expect(rig.chat.sentTo == .result(night))
    #expect(rig.chat.maySend)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageSavedThoughItsRunEndedAtOnceIsNotKeptToo()
    async
{
    let rig = BoxRig()
    _ = await rig.send(to: .result(night)) {
        refusalLine($0, madeUpRefusal("day_cap", kind: .invalidInput, effect: .done))
    }
    #expect(rig.chat.start.draft.isEmpty)
    #expect(rig.navigation.current == .chat(night))
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func aNewChatOnAJobGoesWithTheYesThePageAskedFor(said: Bool) async {
    let rig = BoxRig()
    let line = await rig.send(to: .new, sendOut: said) {
        refusalLine($0, madeUpRefusal("cap_reached", kind: .denied))
    }
    #expect((text("send_out", of: line) ?? .null) == (said ? .bool(true) : .null))
}

@MainActor @Test func aBoxWithNothingTypedOrOnTheReaderSendsNothing() {
    let rig = BoxRig()
    rig.chat.start.draft = " \n"
    #expect(!rig.chat.maySend)
    let reader = JobPageChat(
        job: JobId(rawValue: "tea-notes"), acts: nil, navigation: Navigation())
    reader.start.draft = "Which one is cheaper?"
    #expect(!reader.maySend)
}
