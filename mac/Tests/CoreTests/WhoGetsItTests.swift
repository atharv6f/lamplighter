// Who a question's card says gets it: from the fields that hold people or a
// channel, those it is for first, and only for changes somebody else would see.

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

/// One more change of the same question.
private func also(_ fields: [Json], seenByOthers: Bool) -> Json {
    .object([
        "step": .string("made-up-step-2"), "tool": .string("made_up_tool"),
        "action_class": .string("irreversible"), "arguments": .array(fields),
        "can_undo": .bool(false), "outward": .bool(true), "seen_by_others": .bool(seenByOthers),
    ])
}

@MainActor private func whoGets(
    _ fields: [Json], seenByOthers: Bool = true, kind: String = "external_message",
    also: [Json] = []
) -> WhoGetsIt? {
    let question = MadeUp.question(
        "made-up-question", session: "made-up-session",
        with: [
            "arguments": .array(fields), "action_class": .string(kind),
            "seen_by_others": .bool(seenByOthers), "also": .array(also),
        ])
    let rig = ActRig()
    return QuestionCard(question: question, runner: rig.runner, clock: rig.clock).whoGetsIt
}

extension WhoGetsIt {
    fileprivate var texts: [String] { names.map(\.text.text) }
}

@MainActor @Test func whoASendIsForStandsBeforeWhoGetsACopy() throws {
    // In the order of the alphabet, as the service sends them.
    let who = try #require(
        whoGets([
            field("bcc", "oren@example.org"),
            field("cc", #"["a@example.org", "b@example.org", "mira@example.org"]"#),
            field("subject", "Friday"),
            field("to", #"["dana@example.org", "mira@example.org"]"#),
        ]))
    #expect(who.texts == ["dana@example.org", "mira@example.org", "a@example.org"])
    #expect(who.more == 2)
    #expect(!who.leavesSomeOut)
}

@MainActor @Test func aChannelsIDIsSaidToBeOne() {
    let who = whoGets([field("channel_id", "C0MADEUP")])
    #expect(who?.texts == ["C0MADEUP"])
    #expect(who?.names.map(\.isChannelID) == [true])
    #expect(whoGets([field("to", "dana@example.org")])?.names.map(\.isChannelID) == [false])
}

@MainActor @Test func theGuestsOfAnEventAreNamed() {
    let guests = field("attendees", #"[{"email": "dana@example.org", "optional": true}]"#)
    let who = whoGets([guests, field("guestPermissions", #"{"modify": true}"#)])
    #expect(who?.texts == ["dana@example.org"])
}

@MainActor @Test func aHiddenCharacterKeepsItsMark() {
    // Written out in the list, where the service marks nothing.
    let written = #"["dana\u202e@example.org"]"#
    #expect(whoGets([field("to", written)])?.texts == [written])
    let hidden: Json = .object([
        "start": .int(6), "end": .int(7), "name": .string("ZERO WIDTH SPACE"),
    ])
    let marked = field("to", "[\"dana\u{200B}@example.org\"]", unseen: [hidden])
    #expect(whoGets([marked])?.names.map(\.text.unseen.count) == [1])
}

@MainActor @Test func onlyChangesOthersSeeNameAnyone() {
    let toDana = [field("to", #"["dana@example.org"]"#)]
    #expect(whoGets(toDana, seenByOthers: false) == nil)
    // A page that is only read shows others no more than its address.
    #expect(whoGets(toDana, kind: "read") == nil)
    let draftBeside = whoGets(
        [field("to", "mira@example.org")], also: [also(toDana, seenByOthers: false)])
    #expect(draftBeside?.texts == ["mira@example.org"])
    let sendBeside = whoGets(
        toDana, seenByOthers: false,
        also: [also([field("to", "mira@example.org")], seenByOthers: true)])
    #expect(sendBeside?.texts == ["mira@example.org"])
}

@MainActor @Test func aCardSaysWhenItCannotNameWhoSeesIt() throws {
    for fields in [
        [field("repo", "larkspur")], [field("to", "null")], [field("to", #"[""]"#)],
        [field("message", #"{"to": ["dana@example.org"]}"#)],
        [field("to", String(repeating: "dana@example.org, ", count: 5))],
    ] {
        let who = try #require(whoGets(fields))
        #expect(who.texts.isEmpty)
        #expect(who.leavesSomeOut)
    }
    let both = whoGets(
        [field("to", "dana@example.org")],
        also: [also([field("repo", "larkspur")], seenByOthers: true)])
    #expect(both?.texts == ["dana@example.org"])
    #expect(both?.leavesSomeOut == true)
}
