// The connections pages' presses and sign-ins: an approval carries the
// tools' hash as they were shown and the ones left off, a first sign-in
// makes the connector first, a site's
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

@MainActor @Test(.timeLimit(.minutes(1))) func anApprovalCarriesTheToolsAsShownAndTheOnesLeftOff()
    async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    async let approved: Void = acts.allow(shown: Hash(rawValue: "tools-shown"), off: ["b", "a"])
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("connector.approve"))
    #expect(memoryParams(line)["server"] == .string("Notion"))
    #expect(memoryParams(line)["tools_hash"] == .string("tools-shown"))
    #expect(memoryParams(line)["off"] == .array([.string("a"), .string("b")]))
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
    async let approved: Void = acts.allow(shown: Hash(rawValue: "tools-shown"), off: ["b", "a"])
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

/// The page of a made-up connected account with the tools given.
private func connectedPage(_ tools: [ConnectorTool]) throws -> ConnectedPage {
    let connector = madeUpConnector("Notion", hash: "tools-shown")
    guard
        case .connected(let page) = connectorPageState(
            "Notion", listed: accountList([connector]), got: connectorRead(connector, tools),
            zone: memoryZone)
    else {
        Issue.record("A ready connector shows as connected")
        throw CancellationError()
    }
    return page
}

@MainActor @Test(.timeLimit(.minutes(1))) func switchingARowOffTurnsItsToolOffAtOnce() async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    let page = try connectedPage([
        madeUpTool("notion_search"), madeUpTool("notion_share", .irreversible),
    ])
    async let switched: Void = acts.setLine(page.tools.changes[0], on: false, page: page)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("connector.set_tool"))
    #expect(memoryParams(line)["tool"] == .string("notion_share"))
    #expect(memoryParams(line)["on"] == .bool(false))
    await farEnd.write(resultLine(callNumber(line), ConnectorSetToolReturns(atPos: 4)))
    await switched
    #expect(acts.switches["notion_share"]?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func switchingARowOnIsOneApprovalThatKeepsTheOtherRowsOff() async throws {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    let page = try connectedPage([
        madeUpTool("notion_search", on: false),
        madeUpTool("notion_share", .irreversible, on: false),
        madeUpTool("notion_fetch"),
    ])
    async let switched: Void = acts.setLine(page.tools.lookUps[0], on: true, page: page)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("connector.approve"))
    #expect(memoryParams(line)["tools_hash"] == .string("tools-shown"))
    #expect(memoryParams(line)["off"] == .array([.string("notion_share")]))
    await farEnd.write(resultLine(callNumber(line), ConnectorApproveReturns(atPos: 4)))
    await switched
}

/// The sign-in page of a made-up account on offer, added or not.
private func offeredPage(added: Bool) throws -> SignInPage {
    let connectors =
        added ? [madeUpConnector("Notion", .signInNeeded, approved: nil, signedIn: nil)] : []
    guard
        case .signIn(let page) = connectorPageState(
            "Notion",
            listed: accountList(connectors, offered: [madeUpOffer("Notion", added: added)]),
            got: .notAsked, zone: memoryZone)
    else {
        Issue.record("An account on offer shows how to sign in")
        throw CancellationError()
    }
    return page
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aFirstSignInMakesTheConnectorThenSignsInThenAsksForItsTools() async throws {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, commands) = madeUpSteps(
        .exits(code: 0, output: signedInOutput, errorBytes: 0), clock: rig.clock)
    let acts = connectorActs(rig, steps: steps)
    let page = try offeredPage(added: false)
    #expect(acts.standing == .asking)
    async let connected: Void = acts.connect(page, typed: nil, listed: ["Notion"])
    let add = await sentCall(farEnd)
    #expect(add["method"] == .string("connector.add"))
    #expect(await commands.starts.isEmpty, "nothing runs before the connector is there")
    await farEnd.write(resultLine(callNumber(add), ConnectorAddReturns(atPos: 4)))
    let check = await sentCall(farEnd)
    #expect(check["method"] == .string("connector.check"))
    #expect(acts.standing == .reading)
    await farEnd.write(
        resultLine(
            callNumber(check),
            ConnectorCheckReturns(
                connector: madeUpConnector("Notion", .signInNeeded),
                line: memoryWords("Notion refused it.", source: .harness), atPos: 5)))
    await connected
    #expect(acts.standing == .notWorking(memoryWords("Notion refused it.", source: .harness)))
    #expect(!acts.tookSignIn)
    // A page that asks again starts clean of how this one ended.
    acts.pageAsks()
    #expect(acts.standing == .asking)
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
func aRefusedConnectorStartsNoSignInAndLetsGoOfWhatWasTyped() async throws {
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let (steps, commands) = madeUpSteps(
        .exits(code: 0, output: signedInOutput, errorBytes: 0), clock: rig.clock)
    let acts = connectorActs(rig, steps: steps)
    let page = try offeredPage(added: false)
    let typed = SecretHolder(Array("made up".utf8))
    async let connected: Void = acts.connect(page, typed: typed, listed: ["Notion"])
    let add = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(add), madeUpRefusal("no_such", kind: .invalidInput)))
    await connected
    #expect(await commands.starts.isEmpty)
    #expect(typed.isEmpty)
    #expect(acts.standing == .asking)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSignInThatFailedSaysWhyAndOneTheOwnerStoppedSaysNothing() async throws {
    let rig = ActRig(capabilities: capabilities)
    let page = try offeredPage(added: true)
    let said =
        "{\"ok\": false, \"reason\": \"not_signed_in\", \"message\": \"A made-up reason.\"}\n"
    let (failing, _) = madeUpSteps(
        .exits(code: 1, output: Array(said.utf8), errorBytes: 0), clock: rig.clock)
    let failed = connectorActs(rig, steps: failing)
    await failed.connect(page, typed: nil, listed: ["Notion"])
    #expect(failed.standing == .failed(.message(RecordText("A made-up reason."))))
    let (hanging, _) = madeUpSteps(.hangs, clock: rig.clock)
    let stopped = connectorActs(rig, steps: hanging)
    async let waited: Void = stopped.connect(page, typed: nil, listed: ["Notion"])
    while stopped.standing != .waiting, !Task.isCancelled { await Task.yield() }
    await stopped.signIn.stopWaiting()
    await waited
    #expect(stopped.standing == .asking)
}

@MainActor @Test func aSignInWhereNoStepCanRunSaysSo() async throws {
    let rig = ActRig(capabilities: capabilities)
    let acts = connectorActs(rig, steps: nil)
    let typed = SecretHolder(Array("made up".utf8))
    await acts.connect(try offeredPage(added: true), typed: typed, listed: ["Notion"])
    #expect(typed.isEmpty)
    #expect(acts.standing == .failed(.words(AccountWords.notInTrial)))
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
    async let approved: Void = acts.allow(shown: Hash(rawValue: "tools-shown"), off: ["b", "a"])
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
    let listed = listedHosts(
        .loaded(
            SiteListReturns(
                sites: [Site(host: "github.com", signedIn: false)], rev: Rev(rawValue: "s-1"),
                atPos: 3)))
    #expect(listed == ["github.com"])
    await sites.signIn("evil.example.org", listed: listed)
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
    await acts.signInAgain(listed: ["Notion"])
    #expect(acts.signIn.telling?.notToldYet == true)
    rig.sendSwitch.mayBeSent = true
    #expect(await rig.link.nextIsOnlyARead(farEnd), "nothing is told by itself")
    async let told: Void = acts.signIn.telling!.tellNow()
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
    #expect(acts.signIn.telling?.notToldYet == false)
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
    await acts.signInAgain(listed: ["Notion"])
    guard case .ended(.failed) = acts.signIn.stage else {
        Issue.record("The sign-in ended as failed")
        return
    }
    #expect(acts.signIn.telling?.act.state == .ready)
    #expect(await rig.link.nextIsOnlyARead(farEnd), "a failed sign-in tells nothing")
}

@MainActor @Test(.timeLimit(.minutes(1))) func stopWaitingEndsTheWindowsCommand() async {
    let rig = ActRig(capabilities: capabilities)
    let (steps, _) = madeUpSteps(.hangs, clock: rig.clock)
    let acts = connectorActs(rig, steps: steps)
    async let signedIn: Void = acts.signInAgain(listed: ["Notion"])
    while acts.signIn.stage != .waiting, !Task.isCancelled { await Task.yield() }
    await acts.signIn.stopWaiting()
    await signedIn
    guard case .ended(.failed(let failure)) = acts.signIn.stage else {
        Issue.record("A stopped sign-in ends as failed")
        return
    }
    #expect(failure.ending == .stopped)
    #expect(acts.signIn.telling?.act.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func whatIsTypedIsClearedAlsoWhenThePressStartsNothing() async {
    let rig = ActRig(capabilities: capabilities)
    let acts = connectorActs(rig, steps: nil)
    let holder = SecretHolder(Array("made up".utf8))
    await acts.signIn.signIn(
        .connectorSignIn, .name("Notion", from: ["Notion"]), typed: holder,
        tell: ConnectorCheckParams(server: "Notion"))
    #expect(holder.isEmpty)
    #expect(acts.signIn.stage == .idle)
}

@MainActor @Test(.timeLimit(.minutes(1))) func twoPressesAtOnceStartOneSignIn() async {
    let rig = ActRig(capabilities: capabilities)
    let (steps, commands) = madeUpSteps(.hangs, clock: rig.clock)
    let acts = connectorActs(rig, steps: steps)
    async let first: Void = acts.signInAgain(listed: ["Notion"])
    async let second: Void = acts.signInAgain(listed: ["Notion"])
    while acts.signIn.stage != .waiting, !Task.isCancelled { await Task.yield() }
    // Lets a second start, if there is one, reach the made-up runner.
    for _ in 0..<50 { await Task.yield() }
    #expect(await commands.starts.count == 1)
    await acts.signIn.stopWaiting()
    _ = await (first, second)
}
