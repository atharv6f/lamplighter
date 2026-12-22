// The connections pages' presses and sign-ins: an approval carries the
// tools' hash as the review showed them, a switch names its tool, a site's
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

@MainActor @Test(.timeLimit(.minutes(1))) func anApprovalCarriesTheToolsAsTheReviewShowedThem()
    async throws
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    guard
        case .review(let review) = connectorPageState(
            connectorRead(madeUpConnector("Notion", .heldBack, hash: "tools-shown"), []),
            zone: memoryZone)
    else {
        Issue.record("A held back connector shows its review")
        return
    }
    async let approved: Void = acts.approveTools(review)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("connector.approve"))
    #expect(memoryParams(line)["server"] == .string("Notion"))
    #expect(memoryParams(line)["tools_hash"] == .string("tools-shown"))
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
    guard
        case .review(let review) = connectorPageState(
            connectorRead(madeUpConnector("Notion", .heldBack, hash: "tools-shown"), []),
            zone: memoryZone)
    else {
        Issue.record("A held back connector shows its review")
        return
    }
    async let approved: Void = acts.approveTools(review)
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

@MainActor @Test(.timeLimit(.minutes(1))) func aToolsSwitchNamesItsToolAndWhetherItIsOn()
    async
{
    let rig = ActRig(capabilities: capabilities)
    let farEnd = await rig.link.connect()
    let acts = connectorActs(rig)
    async let switched: Void = acts.setTool("notion_share", on: true)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("connector.set_tool"))
    #expect(memoryParams(line)["tool"] == .string("notion_share"))
    #expect(memoryParams(line)["on"] == .bool(true))
    await farEnd.write(resultLine(callNumber(line), ConnectorSetToolReturns(atPos: 4)))
    await switched
    #expect(acts.toolSwitch("notion_share")?.state == .done)
    #expect(acts.toolSwitch("notion_search")?.state == .ready)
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
    guard case .review(let review) = connectorPageState(acts.read, zone: memoryZone) else {
        Issue.record("A held back connector shows its review")
        return
    }
    async let approved: Void = acts.approveTools(review)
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
    await acts.signInNow(listed: ["Notion"])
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
    await acts.signInNow(listed: ["Notion"])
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
    async let signedIn: Void = acts.signInNow(listed: ["Notion"])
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
    async let first: Void = acts.signInNow(listed: ["Notion"])
    async let second: Void = acts.signInNow(listed: ["Notion"])
    while acts.signIn.stage != .waiting, !Task.isCancelled { await Task.yield() }
    // Lets a second start, if there is one, reach the made-up runner.
    for _ in 0..<50 { await Task.yield() }
    #expect(await commands.starts.count == 1)
    await acts.signIn.stopWaiting()
    _ = await (first, second)
}
