// What the owner typed in a chat and did not send: it is there when they
// come back from another page, in its own chat only.

@testable import Core
import Foundation
import LinkRecords
import TestKit
import Testing

@MainActor private struct TwoChats {
    let source: Source
    let acts: ActRunner

    init() {
        let clock = HandClock(startingAt: .distantPast)
        source = Source(
            role: LinkRole(rawValue: "service"), transport: PipeTransport(listeningOn: []),
            clock: clock,
            log: LogList(), appVersion: "0.0.1")
        acts = ActRunner(
            client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
            presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
    }

    /// The chat as its page opens it, each time anew.
    func open(_ session: String, typed: String = "") -> OpenChat {
        OpenChat(session: SessionId(rawValue: session), source: source, acts: acts, typed: typed)
    }
}

@MainActor @Test func whatTheOwnerTypedIsThereWhenTheChatOpensAgain() {
    let chats = TwoChats()
    let left = chats.open("s1")
    left.pick(SkillName(rawValue: "made-up-skill"))
    left.draft = "A made-up message, half"
    left.close()

    let again = chats.open("s1")
    #expect(again.draft == "A made-up message, half")
    #expect(again.pickedSkill == SkillName(rawValue: "made-up-skill"))
    #expect(again.attachments != nil && again.attachments === left.attachments)
    // Another chat has a draft of its own.
    #expect(chats.open("s2").draft == "")
    #expect(chats.open("s2").pickedSkill == nil)
}

@MainActor @Test func aSkillPickedForAMessageNeverWrittenIsLetGoWithThePage() {
    let chats = TwoChats()
    let left = chats.open("s1", typed: " \n")
    left.pick(SkillName(rawValue: "made-up-skill"))
    left.close()
    #expect(chats.open("s1").pickedSkill == nil)
}

@MainActor @Test func whatWasTypedAtAPartIsThereWhenTheChatOpensAgain() {
    let chats = TwoChats()
    let left = chats.open("s1")
    left.comments.draft = "A made-up comment, half"
    left.close()
    #expect(chats.open("s1").comments.draft == "A made-up comment, half")
    #expect(chats.open("s2").comments.draft.isEmpty)
    #expect(chats.acts.holdsUnsent)
}

@MainActor @Test func aChatOpenedAgainDoesNotTakeBackWhatTheOwnerCleared() {
    let chats = TwoChats()
    let first = chats.open("s1", typed: "made-up words")
    #expect(first.draft == "made-up words")
    first.draft = ""
    #expect(chats.open("s1", typed: "made-up words").draft == "")
}

@MainActor @Test func aMessageNotSentIsKnownInAChatAndForANewOne() {
    let chats = TwoChats()
    #expect(!chats.acts.holdsUnsent)
    let chat = chats.open("s1", typed: " \n")
    #expect(!chats.acts.holdsUnsent)
    chat.draft = "A made-up message, half"
    chat.close()
    #expect(chats.acts.holdsUnsent)
    chats.open("s1").draft = ""
    #expect(!chats.acts.holdsUnsent)
    chats.acts.newChat.text = "A made-up start"
    #expect(chats.acts.holdsUnsent)
}

@MainActor @Test func aMessageBegunForTheOwnerKeepsWhatTheyTyped() {
    let chat = TwoChats().open("s1", typed: "dark green")
    chat.begin("Give it this look: ")
    #expect(chat.draft == "Give it this look: dark green")
    // Pressed again, there or on another thing, it stands there once.
    chat.begin("Give the other this look: ")
    #expect(chat.draft == "Give the other this look: dark green")
}

@MainActor @Test func aPagesWordsStandAfterWhatTheOwnerWrote() {
    let chat = TwoChats().open("s1", typed: " \n")
    chat.write("Plan my week.", fromAPage: log)
    #expect(chat.draft == "Plan my week.")
    chat.write("And the next.", fromAPage: log)
    #expect(chat.draft == "Plan my week.\n\nAnd the next.")
    // The page goes along, since its words may come from outside.
    #expect(chat.links.all.map(\.id) == ["lamplighter://artifact/a-00000000000a"])
}

@MainActor @Test func aPagesWordsStayOutWhenItsLinkHasNoRoom() {
    let chat = TwoChats().open("s1")
    for number in 0..<Limits.messageLinks {
        let thing = MessageLink(thingKind: .chat, id: "s\(number + 2)", title: "A chat")
        chat.links.add(DraftLink(sent: thing, now: nil))
    }
    chat.write("Plan my week.", fromAPage: log)
    #expect(chat.draft.isEmpty && chat.links.tooMany)
}

private let log = Artifact(
    id: ArtifactId(rawValue: "a-00000000000a"), type: .page, title: "Log", keptHere: false,
    outside: true, version: 1)

@MainActor @Test func aPagesWordsAreNoCommentOnThePartPressedBefore() throws {
    let chat = TwoChats().open("s1")
    let part = #"{"id":"p-000000000001","kind":"page","name":"","settings":{},"body":{}}"#
    chat.comments.press(
        SaidPress(part: nil, at: "main", label: "Log", words: "", before: "", after: ""),
        in: ShownArtifact(
            artifact: log, version: 1, look: boardLook,
            parts: [try JSONDecoder().decode(ArtifactPart.self, from: Data(part.utf8))]))
    #expect(chat.comments.pressed != nil)
    chat.write("Plan my week.", fromAPage: log)
    #expect(chat.comments.pressed == nil)
}
