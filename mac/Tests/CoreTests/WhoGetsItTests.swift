// Who a question's card says gets it: from the fields that hold people or a
// channel, one by one, and only when somebody else would see it.

import Core
import LinkRecords
import TestKit
import Testing

private func field(_ name: String, _ text: String, unseen: [Json] = []) -> Json {
    .object([
        "name": .string(name),
        "value": .object([
            "text": .string(text), "source": .string("model"), "unseen": .array(unseen),
            "cut": .bool(false),
        ]),
    ])
}

@MainActor private func whoGets(_ fields: [Json], why: String? = "others_see") -> WhoGetsIt? {
    let question = MadeUp.question(
        "made-up-question", session: "made-up-session",
        with: [
            "arguments": .array(fields), "level": .string("strong"),
            "why_strong": why.map(Json.string) ?? .null,
        ])
    let rig = ActRig()
    return QuestionCard(question: question, runner: rig.runner, clock: rig.clock).whoGetsIt
}

@MainActor @Test func eachPersonASendGoesToIsNamed() throws {
    let who = try #require(
        whoGets([
            field("to", #"["dana@example.org", "mira@example.org"]"#),
            field("subject", "Friday"),
            field("cc", "dana@example.org"),
        ]))
    #expect(who.names.map(\.text) == ["dana@example.org", "mira@example.org"])
    #expect(who.more == 0)
}

@MainActor @Test func aChannelAndTheGuestsOfAnEventAreNamed() {
    #expect(whoGets([field("channel_id", "C0MADEUP")])?.names.map(\.text) == ["C0MADEUP"])
    let guests = field("attendees", #"[{"email": "dana@example.org", "optional": true}]"#)
    #expect(whoGets([guests])?.names.map(\.text) == ["dana@example.org"])
}

@MainActor @Test func theNamesPastTheThirdAreCounted() throws {
    let who = try #require(
        whoGets([field("to", #"["a@b.c", "d@b.c", "e@b.c", "f@b.c", "g@b.c"]"#)]))
    #expect(who.names.map(\.text) == ["a@b.c", "d@b.c", "e@b.c"])
    #expect(who.more == 2)
}

@MainActor @Test func aHiddenCharacterKeepsItsMark() {
    // Written out in the list, where the service marks nothing.
    let written = #"["dana\u202e@example.org"]"#
    #expect(whoGets([field("to", written)])?.names.map(\.text) == [written])
    let hidden: Json = .object([
        "start": .int(6), "end": .int(7), "name": .string("ZERO WIDTH SPACE"),
    ])
    let marked = field("to", "[\"dana\u{200B}@example.org\"]", unseen: [hidden])
    #expect(whoGets([marked])?.names.map(\.unseen.count) == [1])
}

@MainActor @Test func nobodyIsNamedWhenOnlyTheOwnerWouldSeeIt() {
    let draft = field("to", #"["dana@example.org"]"#)
    #expect(whoGets([draft], why: "cannot_undo") == nil)
    #expect(whoGets([draft], why: nil) == nil)
    #expect(whoGets([draft], why: "outside_text") != nil)
    #expect(whoGets([field("subject", "Friday"), field("to", "[]")]) == nil)
}
