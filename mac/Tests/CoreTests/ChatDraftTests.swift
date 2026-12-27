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

@MainActor @Test func aPagesWordsStandAfterWhatTheOwnerWrote() {
    let chat = TwoChats().open("s1", typed: " \n")
    chat.write(fromAPage: "Plan my week.")
    #expect(chat.draft == "Plan my week.")
    chat.write(fromAPage: "And the next.")
    #expect(chat.draft == "Plan my week.\n\nAnd the next.")
}

@MainActor @Test func aPagesWordsAreNoCommentOnThePartPressedBefore() {
    let chat = TwoChats().open("s1")
    let page = Artifact(
        id: ArtifactId(rawValue: "a-00000000000a"), type: .page, title: "Log", private: false,
        outside: false, version: 1)
    chat.comments.press(
        SaidPress(part: "p-000000000001", label: "Log", words: "", before: "", after: ""),
        in: ShownArtifact(artifact: page, version: 1, look: boardLook, parts: []))
    #expect(chat.comments.pressed != nil)
    chat.write(fromAPage: "Plan my week.")
    #expect(chat.comments.pressed == nil)
}
