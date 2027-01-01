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

@MainActor @Test func aPictureStartsWithSomeChatsPicked() {
    let picture = ChatsInOrderWindow.of(
        Navigation(), local: ["chats.picking": .array([.string("ses_made_up_1")])])
    #expect(picture.picking.isOn)
    #expect(picture.picking.isTicked(SessionId(rawValue: "ses_made_up_1")))
    #expect(!ChatsInOrderWindow.of(Navigation(), local: [:]).picking.isOn)
}

@MainActor @Test func aPictureStartsWithAChatsFoldersOrItsPanelOpen() {
    let moving = ChatsInOrderWindow.of(Navigation(), local: ["chats.moving": .bool(true)])
    #expect(moving.movingChat)
    let exporting = ChatsInOrderWindow.of(
        Navigation(), local: ["chats.exporting": .string("ses_made_up_2")])
    #expect(exporting.exporting == SessionId(rawValue: "ses_made_up_2"))
    let plain = ChatsInOrderWindow.of(Navigation(), local: [:])
    #expect(!plain.movingChat)
    #expect(plain.exporting == nil)
}

@MainActor @Test func pickingAndNamingAFolderShowTheChats() {
    let window = ChatsInOrderWindow.of(Navigation(), local: ["side.list": .string("needs_you")])
    #expect(window.list == .needsYou)
    window.nameAFolder()
    #expect(window.list == .chats)
    #expect(window.namingFolder)
    window.list = .needsYou
    let chat = SessionId(rawValue: "ses_made_up_1")
    window.pick([chat])
    #expect(window.list == .chats)
    #expect(!window.namingFolder)
    #expect(window.picking.isTicked(chat))
    #expect(ChatsInOrderWindow.of(Navigation(), local: [:]).list == .chats)
}
