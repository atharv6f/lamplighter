// "New chat" on a folder's page: the chat the home page starts is filed in
// the folder once the service saved it and before it opens, the window
// forgets the folder, and "Start it outside the folder" starts a plain chat.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let larkspur = FolderId(rawValue: "fld_made_up_1")

private let started = SessionStartReturns(
    session: MadeUp.session("made-up-new"), message: ItemId(rawValue: "made-up-message"),
    kept: false, atPos: 4)

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func theNewChatIsFiledInTheFolderBeforeItOpens() async {
    let rig = ActRig(capabilities: ["link", "sessions", "manage_sessions", "folders"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let window = ChatsInOrderWindow.of(navigation, local: [:])
    window.newChatIn = larkspur
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    folderFileOnceStarted(start, in: larkspur, acts: rig.runner, window: window)
    start.draft = "Plan the made-up release"
    async let sent: Void = start.send(sendOut: false)
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("session.start"))
    await farEnd.write(resultLine(callNumber(first), started))
    let filing = await sentCall(farEnd)
    #expect(filing["method"] == .string("session.file"))
    #expect(params(filing)["session"] == .string("made-up-new"))
    #expect(params(filing)["folder"] == .string("fld_made_up_1"))
    #expect(navigation.current == .home)
    await farEnd.write(resultLine(callNumber(filing), SessionFileReturns(atPos: 5)))
    await sent
    #expect(navigation.current == .chat(SessionId(rawValue: "made-up-new")))
    #expect(window.newChatIn == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func startingOutsideTheFolderStartsAPlainChat() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let window = ChatsInOrderWindow.of(navigation, local: [:])
    window.newChatIn = larkspur
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    folderFileOnceStarted(start, in: larkspur, acts: rig.runner, window: window)
    folderDropNewChat(start, window: window)
    #expect(window.newChatIn == nil)
    start.draft = "Plan the made-up release"
    async let sent: Void = start.send(sendOut: false)
    let first = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(first), started))
    await sent
    #expect(navigation.current == .chat(SessionId(rawValue: "made-up-new")))
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}
