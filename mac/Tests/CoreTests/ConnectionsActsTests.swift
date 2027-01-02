// The connections pages' presses and sign-ins: an approval carries the
// tools' hash as they were shown and the owner's answers, adding an account
// makes it before its sign-in, a site's
// sign-in takes its host from `site.list` only, and after a sign-in the
// service is told, or the page says it has not been told yet.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let capabilities = ["link", "sessions", "connectors", "sites"]

@MainActor private func connectorActs(_ rig: ActRig, steps: StepRunner? = nil) -> ConnectorActs {
    ConnectorActs(
        server: "Notion", loader: rig.link.loader, acts: rig.runner, steps: steps, source: .main)
}

private let twoAnswers = [
    ToolAnswer(tool: "a", answer: .never), ToolAnswer(tool: "b", answer: .ask),
]

/// The same as they go to the service.
private let sentAnswers = Json.array([
    .object(["tool": .string("a"), "answer": .string("never")]),
    .object(["tool": .string("b"), "answer": .string("ask")]),
])

@MainActor @Test(.timeLimit(.minutes(1))) func anApprovalCarriesTheToolsAsShownAndTheAnswers()
    async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    async let approved: Void = acts.allow(
        shown: Hash(rawValue: "tools-shown"), answers: twoAnswers, name: "Work")
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("connector.approve"))
    #expect(memoryParams(line)["server"] == .string("Notion"))
    #expect(memoryParams(line)["tools_hash"] == .string("tools-shown"))
    #expect(memoryParams(line)["answers"] == sentAnswers)
    #expect(memoryParams(line)["name"] == .string("Work"))
    await farEnd.write(resultLine(callNumber(line), ConnectorApproveReturns(atPos: 4)))
    await approved
    #expect(acts.approve?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func anApprovalTheServiceChallengesGoesOnceTheOwnerConfirms()
    async throws
{
    // Approving adds standing power, so the service asks for the strong yes.
    let strong = Challenge(
        id: ChallengeId(rawValue: "made-up-approval"), level: .strong, why: .addsPower,
        statement: [
            MarkedText(text: "Approve Notion's tools", source: .harness, unseen: [], cut: false)
        ],
        accepts: [.presence], expiresAt: Time(Date(timeIntervalSince1970: 1_796_854_564)))
    let rig = ActRig(
        capabilities: capabilities, presence: ScriptedPresence(answers: [.confirmedByTouchID]))
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    async let approved: Void = acts.allow(
        shown: Hash(rawValue: "tools-shown"), answers: twoAnswers, name: "Work")
    let first = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(first),
            madeUpRefusal("confirmation_needed", kind: .needsUser, challenge: strong)))
    await approved
    let approve = try #require(acts.approve)
    // The page draws the challenge's card under the button, waiting on it.
    #expect(approve.state == .confirming(strong))
    let card = try #require(approve.card)
    while card.pick == nil, !Task.isCancelled {
        await Task.yield()
    }
    await rig.arm(card)
    async let confirmed: Void = acts.confirm(approve)
    let second = await sentCall(farEnd)
    guard case .object(let params) = second["params"],
        case .object(let confirm)? = params["confirm"]
    else {
        Issue.record("no confirmation")
        return
    }
    #expect(confirm["proof"] == .object(["kind": .string("presence"), "by": .string("touch_id")]))
    #expect(params["tools_hash"] == .string("tools-shown"))
    await farEnd.write(resultLine(callNumber(second), ConnectorApproveReturns(atPos: 4)))
    await confirmed
    #expect(approve.state == .done)
    #expect(approve.card == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerIsSentForEveryToolBehindItsRowAtOnce()
    async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    let row = accountTools(
        [madeUpTool("notion__search"), madeUpTool("notion__fetch")],
        of: AccountHead(madeUpConnector("notion"))
    ).lookUps[0]
    // The answer it has already asks for nothing.
    await acts.answer(.allow, for: row)
    async let answered: Void = acts.answer(.never, for: row)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("connector.set_answers"))
    #expect(
        memoryParams(line)["answers"]
            == .array([
                .object(["tool": .string("notion__search"), "answer": .string("never")]),
                .object(["tool": .string("notion__fetch"), "answer": .string("never")]),
            ]))
    await farEnd.write(resultLine(callNumber(line), ConnectorSetAnswersReturns(atPos: 4)))
    await answered
    #expect(acts.setAnswers?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAccountsNameUseAndMainAreEachChangedAlone()
    async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    func answered() async -> [String: Json] {
        let line = await sentCall(farEnd)
        #expect(line["method"] == .string("connector.change"))
        await farEnd.write(resultLine(callNumber(line), ConnectorChangeReturns(atPos: 4)))
        return memoryParams(line).filter { $0.key != "request_id" }
    }
    // Nothing typed, or the same name, is no change.
    #expect(await acts.rename(to: "  ", from: "Work"))
    #expect(await acts.rename(to: "Work ", from: "Work"))
    async let renamed = acts.rename(to: " Office ", from: "Work")
    #expect(await answered() == ["server": .string("Notion"), "name": .string("Office")])
    #expect(await renamed)
    async let used: Void = acts.use(.private)
    #expect(await answered() == ["server": .string("Notion"), "use": .string("private")])
    await used
    async let main: Void = acts.makeMain()
    #expect(await answered() == ["server": .string("Notion"), "main": .bool(true)])
    await main
    async let pictured: Void = acts.mark(with: .briefcase)
    #expect(await answered() == ["server": .string("Notion"), "symbol": .string("briefcase")])
    await pictured
    async let coloured: Void = acts.mark(in: .teal)
    #expect(await answered() == ["server": .string("Notion"), "colour": .string("teal")])
    await coloured
}

/// The app on offer, and the way to sign in to it with this account's key.
private let notionApp = AppHead(service: "notion", title: "Notion")
private func way(keyOf: String? = nil) -> NewAccountWay {
    NewAccountWay(
        keyOf: keyOf, person: nil,
        page: signInPage(notionApp, ended: nil, needs: .nothing, steps: []))
}

@MainActor private func addActs(_ rig: ActRig, steps: StepRunner?) -> AddAccountActs {
    AddAccountActs(acts: rig.runner, steps: steps, source: .main)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func addingMakesTheAccountThenSignsInWithTheKeyThenAsksForItsTools() async throws {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, commands) = madeUpSteps(
        .exits(code: 0, output: signedInOutput, errorBytes: 0), clock: rig.clock)
    let acts = addActs(rig, steps: steps)
    #expect(acts.signIn.standing == .asking)
    async let connected: Void = acts.connect(
        notionApp, way(keyOf: "notion"), typed: nil, listed: ["notion"])
    let add = await sentCall(farEnd)
    #expect(add["method"] == .string("connector.add"))
    #expect(memoryParams(add)["service"] == .string("notion"))
    #expect(await commands.starts.isEmpty, "nothing runs before the account is there")
    await farEnd.write(
        resultLine(callNumber(add), ConnectorAddReturns(server: "notion2", atPos: 4)))
    let check = await sentCall(farEnd)
    #expect(check["method"] == .string("connector.check"))
    #expect(memoryParams(check)["server"] == .string("notion2"))
    #expect(
        await commands.starts.map(\.command.arguments) == [
            ["connectors", "sign-in", "notion2", "--json", "--key-of", "notion"]
        ])
    #expect(acts.signIn.standing == .reading && !acts.signIn.wasTaken)
    await farEnd.write(
        resultLine(
            callNumber(check),
            ConnectorCheckReturns(
                connector: madeUpConnector("notion2", .notApproved, of: "notion"),
                line: memoryWords("It works.", source: .harness), atPos: 5)))
    await connected
    #expect(acts.signIn.wasTaken && acts.server == "notion2")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSignInTheServiceDoesNotTakeSaysWhyUntilAPageAsksAgain() async throws {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, _) = madeUpSteps(
        .exits(code: 0, output: signedInOutput, errorBytes: 0), clock: rig.clock)
    let acts = connectorActs(rig, steps: steps)
    async let connected: Void = acts.connect(typed: nil, listed: ["Notion"])
    let check = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(check),
            ConnectorCheckReturns(
                connector: madeUpConnector("Notion", .signInNeeded),
                line: memoryWords("Notion refused it.", source: .harness), atPos: 5)))
    await connected
    let refused = memoryWords("Notion refused it.", source: .harness)
    #expect(acts.signIn.standing == .notWorking(refused))
    #expect(!acts.signIn.wasTaken)
    // A page that asks again starts clean of how this one ended.
    acts.signIn.pageAsks()
    #expect(acts.signIn.standing == .asking)
}

@MainActor @Test func aPageThatHasDoneItsWorkGivesItsPlaceToTheNext() {
    let navigation = Navigation(top: .connections)
    navigation.open(.addAccount(service: "gmail"))
    navigation.openInstead(.connector(server: "gmail"))
    #expect(navigation.current == .connector(server: "gmail"))
    navigation.back()
    #expect(navigation.current == .connections)
}

@MainActor @Test func anExampleOpensTheHomePageWithItsWordsInTheBoxOnce() {
    let navigation = Navigation(top: .connections)
    navigation.openHome(writing: "What did I miss?")
    #expect(navigation.current == .home)
    #expect(HomeStart(acts: nil, navigation: navigation).draft == "What did I miss?")
    #expect(HomeStart(acts: nil, navigation: navigation).draft.isEmpty)
    // The owner went elsewhere first, so the words are let go.
    navigation.openHome(writing: "What did I miss?")
    navigation.openTop(.home)
    #expect(HomeStart(acts: nil, navigation: navigation).draft.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aRefusedAccountStartsNoSignInAndLetsGoOfWhatWasTyped() async throws {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, commands) = madeUpSteps(
        .exits(code: 0, output: signedInOutput, errorBytes: 0), clock: rig.clock)
    let acts = addActs(rig, steps: steps)
    let typed = SecretHolder(Array("made up".utf8))
    async let connected: Void = acts.connect(
        notionApp, way(), typed: typed, listed: [])
    let add = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(add), madeUpRefusal("no_such", kind: .invalidInput)))
    await connected
    #expect(await commands.starts.isEmpty)
    #expect(typed.isEmpty)
    #expect(acts.signIn.standing == .asking && acts.server == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSignInThatFailedSaysWhyAndOneTheOwnerStoppedSaysNothing() async throws {
    let rig = ActRig(capabilities: capabilities)
    let said =
        "{\"ok\": false, \"reason\": \"not_signed_in\", \"message\": \"A made-up reason.\"}\n"
    let (failing, _) = madeUpSteps(
        .exits(code: 1, output: Array(said.utf8), errorBytes: 0), clock: rig.clock)
    let failed = connectorActs(rig, steps: failing)
    await failed.connect(typed: nil, listed: ["Notion"])
    #expect(failed.signIn.standing == .failed(.message(RecordText("A made-up reason."))))
    let (hanging, _) = madeUpSteps(.hangs, clock: rig.clock)
    let stopped = connectorActs(rig, steps: hanging)
    async let waited: Void = stopped.connect(typed: nil, listed: ["Notion"])
    while stopped.signIn.standing != .waiting, !Task.isCancelled { await Task.yield() }
    await stopped.signIn.step.stopWaiting()
    await waited
    #expect(stopped.signIn.standing == .asking)
}

@MainActor @Test func aSignInWhereNoStepCanRunSaysSo() async throws {
    let rig = ActRig(capabilities: capabilities)
    let acts = connectorActs(rig, steps: nil)
    let typed = SecretHolder(Array("made up".utf8))
    await acts.connect(typed: typed, listed: ["Notion"])
    #expect(typed.isEmpty)
    #expect(acts.signIn.standing == .failed(.words(AccountWords.notInTrial)))
    // A new account is not even made there.
    let adding = addActs(rig, steps: nil)
    let secret = SecretHolder(Array("made up".utf8))
    await adding.connect(notionApp, way(), typed: secret, listed: [])
    #expect(secret.isEmpty && adding.add?.state == .ready)
    #expect(adding.signIn.standing == .failed(.words(AccountWords.notInTrial)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func disconnectingSaysWhetherItIsDone() async {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    async let refused = acts.disconnect()
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("connector.remove"))
    #expect(memoryParams(first)["server"] == .string("Notion"))
    await farEnd.write(
        refusalLine(callNumber(first), madeUpRefusal("bad_request", kind: .invalidInput)))
    #expect(await refused == false)
    async let done = acts.disconnect()
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(second), ConnectorRemoveReturns(atPos: 4)))
    #expect(await done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func leavingWhileTheBrowserWaitsGivesTheSignInUp()
    async
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, _) = madeUpSteps(.hangs, clock: rig.clock)
    // "Disconnect" on the account's own page.
    let acts = connectorActs(rig, steps: steps)
    async let signedIn: Void = acts.connect(typed: nil, listed: ["Notion"])
    while acts.signIn.standing != .waiting, !Task.isCancelled { await Task.yield() }
    async let done = acts.disconnect()
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("connector.remove"))
    #expect(acts.signIn.standing == .asking)
    await farEnd.write(resultLine(callNumber(call), ConnectorRemoveReturns(atPos: 4)))
    #expect(await done)
    await signedIn
    // "Cancel" where a new one is added.
    let adding = addActs(rig, steps: steps)
    async let added: Void = adding.connect(
        notionApp, way(keyOf: nil), typed: nil, listed: ["Notion"])
    let add = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(add), ConnectorAddReturns(server: "notion2", atPos: 4)))
    while adding.signIn.standing != .waiting, !Task.isCancelled { await Task.yield() }
    await adding.cancelled()
    await added
    #expect(adding.signIn.standing == .asking)
}

@MainActor @Test(.timeLimit(.minutes(1))) func leavingBeforeTheAccountIsMadeOpensNoBrowser()
    async
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, commands) = madeUpSteps(.hangs, clock: rig.clock)
    let acts = addActs(rig, steps: steps)
    async let added: Void = acts.connect(
        notionApp, way(keyOf: nil), typed: nil, listed: ["Notion"])
    let add = await sentCall(farEnd)
    await acts.cancelled()
    await farEnd.write(
        resultLine(callNumber(add), ConnectorAddReturns(server: "notion2", atPos: 4)))
    await added
    #expect(await commands.starts.isEmpty)
    #expect(acts.signIn.standing == .asking)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anApprovalRefusedAsChangedReadsTheConnectorAgain()
    async
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    async let opened: Void = rig.link.loader.open(Calls.connectorGet, acts.params)
    let read = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(read),
            ConnectorGetReturns(
                connector: madeUpConnector("Notion", .heldBack), tools: [], atPos: 3)))
    await opened
    async let approved: Void = acts.allow(
        shown: Hash(rawValue: "tools-shown"), answers: twoAnswers, name: "Work")
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("changed_since_shown", kind: .conflict)))
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("connector.get"))
    await farEnd.write(
        resultLine(
            callNumber(again),
            ConnectorGetReturns(
                connector: madeUpConnector("Notion", .heldBack), tools: [], atPos: 4)))
    await approved
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSitesSignInTakesItsHostFromTheSiteListOnly()
    async
{
    let rig = ActRig(capabilities: capabilities)
    let (steps, commands) = madeUpSteps(
        .exits(code: 0, output: signedInOutput, errorBytes: 0), clock: rig.clock)
    let sites = SitesActs(acts: rig.runner, steps: steps, source: .main)
    await sites.signIn("evil.example.org", listed: ["github.com"])
    #expect(sites.signInStep("evil.example.org").stage == .ended(.notRun(.argumentDoesNotFit)))
    #expect(await commands.starts.isEmpty, "a host not listed starts nothing")
    await sites.signIn("github.com", listed: [])
    #expect(sites.signInStep("github.com").stage == .ended(.notRun(.argumentDoesNotFit)))
    #expect(await commands.starts.isEmpty, "with no list read, no host may run")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSignInThatEndedWellTellsTheService() async {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, commands) = madeUpSteps(
        .exits(code: 0, output: signedInOutput, errorBytes: 0), clock: rig.clock)
    let sites = SitesActs(acts: rig.runner, steps: steps, source: .main)
    async let signedIn: Void = sites.signIn(
        "larkspur.example.org", listed: ["github.com", "larkspur.example.org"])
    let told = await sentCall(farEnd)
    #expect(told["method"] == .string("site.took_sign_in"))
    #expect(memoryParams(told)["host"] == .string("larkspur.example.org"))
    await farEnd.write(resultLine(callNumber(told), SiteTookSignInReturns(atPos: 4)))
    await signedIn
    let step = sites.signInStep("larkspur.example.org")
    #expect(step.stage == .ended(.done([:])))
    #expect(step.telling?.act.state == .done)
    #expect(step.telling?.notToldYet == false)
    #expect(
        await commands.starts.map(\.command.arguments) == [
            ["browser", "sign-in", "larkspur.example.org", "--json"]
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSignInEndingWithTheLinkDownIsNotToldYet() async {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, _) = madeUpSteps(
        .exits(code: 0, output: signedInOutput, errorBytes: 0), clock: rig.clock)
    let acts = connectorActs(rig, steps: steps)
    rig.sendSwitch.mayBeSent = false
    await acts.connect(typed: nil, listed: ["Notion"])
    #expect(acts.signIn.step.telling?.notToldYet == true)
    rig.sendSwitch.mayBeSent = true
    #expect(await rig.link.nextIsOnlyARead(farEnd), "nothing is told by itself")
    async let told: Void = acts.signIn.step.telling!.tellNow()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("connector.check"))
    #expect(memoryParams(line)["server"] == .string("Notion"))
    await farEnd.write(
        resultLine(
            callNumber(line),
            ConnectorCheckReturns(
                connector: madeUpConnector("Notion"),
                line: memoryWords("It works.", source: .harness), atPos: 4)))
    await told
    #expect(acts.signIn.step.telling?.notToldYet == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSignInThatFailedTellsNothing() async {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, _) = madeUpSteps(
        .exits(
            code: 1, output: Array("{\"ok\": false, \"reason\": \"cancelled\"}\n".utf8),
            errorBytes: 0),
        clock: rig.clock)
    let acts = connectorActs(rig, steps: steps)
    await acts.connect(typed: nil, listed: ["Notion"])
    guard case .ended(.failed) = acts.signIn.step.stage else {
        Issue.record("The sign-in ended as failed")
        return
    }
    #expect(acts.signIn.step.telling?.act.state == .ready)
    #expect(await rig.link.nextIsOnlyARead(farEnd), "a failed sign-in tells nothing")
}

@MainActor @Test(.timeLimit(.minutes(1))) func stopWaitingEndsTheWindowsCommand() async {
    let rig = ActRig(capabilities: capabilities)
    let (steps, _) = madeUpSteps(.hangs, clock: rig.clock)
    let acts = connectorActs(rig, steps: steps)
    async let signedIn: Void = acts.connect(typed: nil, listed: ["Notion"])
    while acts.signIn.step.stage != .waiting, !Task.isCancelled { await Task.yield() }
    await acts.signIn.step.stopWaiting()
    await signedIn
    guard case .ended(.failed(let failure)) = acts.signIn.step.stage else {
        Issue.record("A stopped sign-in ends as failed")
        return
    }
    #expect(failure.ending == .stopped)
    #expect(acts.signIn.step.telling?.act.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func whatIsTypedIsClearedAlsoWhenThePressStartsNothing() async {
    let rig = ActRig(capabilities: capabilities)
    let acts = connectorActs(rig, steps: nil)
    let holder = SecretHolder(Array("made up".utf8))
    await acts.signIn.step.signIn(
        .connectorSignIn, [.name("Notion", from: ["Notion"])], typed: holder,
        tell: ConnectorCheckParams(server: "Notion"))
    #expect(holder.isEmpty)
    #expect(acts.signIn.step.stage == .idle)
}

@MainActor @Test(.timeLimit(.minutes(1))) func twoPressesAtOnceStartOneSignIn() async {
    let rig = ActRig(capabilities: capabilities)
    let (steps, commands) = madeUpSteps(.hangs, clock: rig.clock)
    let acts = connectorActs(rig, steps: steps)
    async let first: Void = acts.connect(typed: nil, listed: ["Notion"])
    async let second: Void = acts.connect(typed: nil, listed: ["Notion"])
    while acts.signIn.step.stage != .waiting, !Task.isCancelled { await Task.yield() }
    // Lets a second start, if there is one, reach the made-up runner.
    for _ in 0..<50 { await Task.yield() }
    #expect(await commands.starts.count == 1)
    await acts.signIn.step.stopWaiting()
    _ = await (first, second)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSignInTheServiceCouldNotBeToldOfSaysThatItHasNotBeenToldYet() async {
    let rig = ActRig(capabilities: capabilities)
    let (steps, _) = madeUpSteps(
        .exits(code: 0, output: signedInOutput, errorBytes: 0), clock: rig.clock)
    // The link is down, so the check of the new sign-in can't be sent.
    let acts = connectorActs(rig, steps: steps)
    await acts.connect(typed: nil, listed: ["Notion"])
    #expect(acts.signIn.standing == .notTold)
}
