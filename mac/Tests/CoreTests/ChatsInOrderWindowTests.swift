// The area's state for one window: each window has its own, the parts of
// one window share it, and a picture starts it from its fixture.

import LinkRecords
import Testing

@testable import Core

@MainActor @Test func thePartsOfOneWindowShareItsStateAndAnotherWindowHasItsOwn() {
    let window = Navigation()
    let other = Navigation()
    let mark = ChatsInOrderWindow.of(window, local: [:])
    mark.namingFolder = true
    #expect(ChatsInOrderWindow.of(window, local: [:]).namingFolder)
    #expect(!ChatsInOrderWindow.of(other, local: [:]).namingFolder)
}

@MainActor @Test func aPictureStartsNamingAFolderWhenItsFixtureSaysSo() {
    let picture = ChatsInOrderWindow.of(Navigation(), local: ["folders.naming": .bool(true)])
    #expect(picture.namingFolder)
}

@MainActor @Test func aPictureStartsWithTheFolderTheNextChatGoesIn() {
    let picture = ChatsInOrderWindow.of(
        Navigation(), local: ["folders.new_chat_in": .string("fld_made_up_1")])
    #expect(picture.newChatIn == FolderId(rawValue: "fld_made_up_1"))
    #expect(ChatsInOrderWindow.of(Navigation(), local: [:]).newChatIn == nil)
}

@MainActor @Test func aPictureStartsWithAChatsFoldersOrItsPanelOpen() {
    let moving = ChatsInOrderWindow.of(Navigation(), local: ["chats.moving": .bool(true)])
    #expect(moving.movingChat)
    let deleting = ChatsInOrderWindow.of(
        Navigation(), local: ["chats.panel": .object(["delete": .string("ses_made_up_1")])])
    #expect(deleting.chatPanel == .delete(SessionId(rawValue: "ses_made_up_1")))
    let exporting = ChatsInOrderWindow.of(
        Navigation(), local: ["chats.panel": .object(["export": .string("ses_made_up_2")])])
    #expect(exporting.chatPanel == .export(SessionId(rawValue: "ses_made_up_2")))
    #expect(exporting.chatPanel?.session == SessionId(rawValue: "ses_made_up_2"))
    let plain = ChatsInOrderWindow.of(Navigation(), local: [:])
    #expect(!plain.movingChat)
    #expect(plain.chatPanel == nil)
}
