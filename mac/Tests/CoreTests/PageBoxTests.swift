// Which pages get a message box at their foot, and what the chat started from
// a folder's box carries.

import LinkRecords
import TestKit
import Testing

@testable import Core

@Test func everyPageThatIsNoFormAndHasNoBoxOfItsOwnGetsOne() {
    let boxed: [Route] = [
        .connections, .connector(server: "gmail"), .status, .notices,
        .folder(FolderId(rawValue: "f")),
        .settings(.general), .settings(.deleted), .settings(.usage), .questionHistory,
        .settings(.developer), .settings(.permissions),
    ]
    for route in boxed { #expect(pageBoxPrompt(route) != nil, "\(route)") }
    let without: [Route] = [
        // A box of their own.
        .home, .chat(SessionId(rawValue: "s")), .jobs, .job(JobId(rawValue: "j")), .memory,
        .skills,
        // Something else to fill in, or a yes to give.
        .jobForm(draft: nil), .addSkill, .settings(.secretAdd(name: nil)), .settings(.instructions),
        .keepHere,
        .leaveSafeMode, .setUp(.welcome), .tour(.jobs),
    ]
    for route in without { #expect(pageBoxPrompt(route) == nil, "\(route)") }
}

@Test(
    arguments: [
        (Route.sentAndChanged, BoxPage.sentAndChanged),
        (.sentOne(EffectId(rawValue: 1)), .sentAndChanged),
        (.connections, .connections), (.connector(server: "gmail"), .connections),
        (.settings(.deleted), .deleted), (.settings(.models), .settings),
        (.settings(.permissions), .settings), (.status, nil),
        (.folder(FolderId(rawValue: "f")), nil),
    ] as [(Route, BoxPage?)])
func aBoxKnowsWhichPageItIsOn(route: Route, page: BoxPage?) {
    #expect(BoxPage(route) == page)
}

@Test func theBoxesOfItsOwnPagesSayWhatCanBeAsked() {
    #expect(pageBoxPrompt(.connections) == "Ask, or connect something")
    #expect(pageBoxPrompt(.settings(.models)) == "Ask, or change a setting")
    #expect(pageBoxPrompt(.settings(.deleted)) == "Ask Lamplighter")
    #expect(pageBoxPrompt(.sentAndChanged) == "Ask about anything it did")
    #expect(pageBoxPrompt(.sentOne(EffectId(rawValue: 1))) == "Ask about this")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatStartedOnAFoldersPageIsFiledThere()
    async throws
{
    let rig = ActRig()
    let start = PageChatStart(
        on: nil, in: FolderId(rawValue: "house"), acts: rig.runner, navigation: Navigation())
    start.draft = "What did the plumber cost?"
    let farEnd = await rig.link.connect()
    let sending = Task { await start.send(sendOut: false) }
    let line = await sentCall(farEnd)
    guard case .object(let params) = line["params"] else {
        Issue.record("The start has no params")
        return
    }
    #expect(params["folder"] == .string("house"))
    #expect(params["text"] == .string("What did the plumber cost?"))
    sending.cancel()
}
