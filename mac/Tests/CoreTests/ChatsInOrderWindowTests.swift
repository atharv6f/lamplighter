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
