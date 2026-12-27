// Connecting an app in the card of what asked for it: which step the card
// shows for each state of the app's accounts, and the owner's other answers to
// a job that asked.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let clientSteps = [
    SetUpStep(title: "Create a key", say: "Name it.", page: "https://made-up.example/keys"),
    SetUpStep(title: "Paste it here"), SetUpStep(title: "Sign in"),
]

private func step(
    _ connectors: [Connector], offered: [OfferedConnector] = [madeUpOffer("slack")],
    made: String? = nil, got: ReadState<ConnectorGetReturns> = .notAsked
) -> ConnectHereStep {
    connectHereStep(
        "slack", made: made, listed: accountList(connectors, offered: offered), got: got,
        zone: memoryZone)
}

private func ways(_ step: ConnectHereStep) -> [NewAccountWay] {
    guard case .signIn(_, let ways) = step else { return [] }
    return ways
}

private func signsIn(_ step: ConnectHereStep) -> NewAccountWay? { ways(step).first }

private func chooses(_ step: ConnectHereStep) -> ChoosePage? {
    guard case .choose(let page) = step else { return nil }
    return page
}

@Test func anAppWithNoAccountIsSignedInTo() {
    let other = madeUpConnector("gmail", .notApproved, approved: nil)
    #expect(signsIn(step([other]))?.page.typed == .nothing)
    #expect(step([], offered: [madeUpOffer("gmail")]) == .notOffered)
    #expect(
        connectHereStep(
            "slack", made: nil, listed: .loading, got: .notAsked, zone: memoryZone) == .loading)
    #expect(
        connectHereStep(
            "slack", made: nil, listed: .failed(.noAnswer), got: .notAsked, zone: memoryZone)
            == .failed)
}

@Test func theOwnersOwnKeyIsUsedBeforeANewOne() {
    let first = madeUpConnector("slack")
    let offer = madeUpOffer("slack", keysOf: ["slack"], needs: .clientId, steps: clientSteps)
    let found = ways(step([first], offered: [offer]))
    // And another account's, whose key would be refused, has a way of its own.
    #expect(found.map(\.keyOf) == ["slack", nil])
    #expect(found.map(\.page.typed) == [.nothing, .clientId])
}

@Test func anAccountTheOwnerGotNoFurtherWithIsFinished() {
    // Signed in to earlier, with nothing said of its tools yet.
    let begun = madeUpConnector("slack2", .notApproved, of: "slack", approved: nil)
    let read = connectorRead(begun, [madeUpTool("slack2__search")])
    #expect(chooses(step([madeUpConnector("slack"), begun], got: read))?.head.server == "slack2")
    #expect(step([begun], got: .loading) == .loading)
}

@Test func theAccountMadeInTheCardGoesFromItsSignInToWhatItMayDoAndIsThenConnected() {
    let begun = madeUpConnector("slack", .notApproved, approved: nil)
    #expect(signsIn(step([begun], made: "slack2")) == nil, "another one is there to finish")
    // The list has it before its sign-in is taken, or not yet.
    let signedOut = madeUpConnector("slack2", .signInNeeded, of: "slack", approved: nil)
    #expect(signsIn(step([signedOut], made: "slack2")) != nil)
    #expect(signsIn(step([], made: "slack2")) != nil)
    let taken = madeUpConnector("slack2", .notApproved, of: "slack", approved: nil)
    let read = connectorRead(taken, [madeUpTool("slack2__search")])
    #expect(chooses(step([begun, taken], made: "slack2", got: read))?.head.server == "slack2")
    let works = madeUpConnector("slack2", of: "slack")
    let after = connectorRead(works, [madeUpTool("slack2__search")])
    #expect(step([works], made: "slack2", got: after) == .connected)
}

@Test func anAccountWhoseToolsChangedIsLookedAtOnItsOwnPage() {
    let held = madeUpConnector("slack", .heldBack)
    let read = connectorRead(held, [madeUpTool("slack__search", change: .changed)])
    #expect(step([held], got: read) == .look(server: "slack"))
}

@Test func onlyAFirstSignInThatNeedsSomethingMadeSaysSo() {
    func note(
        _ service: String, _ needs: SignInNeeds, _ accounts: [Connector] = [],
        keysOf: [String] = []
    ) -> String? {
        let offer = madeUpOffer(service, keysOf: keysOf, needs: needs, steps: clientSteps)
        return firstStepsNote(service, listed: accountList(accounts, offered: [offer]))?.text
    }
    #expect(
        note("slack", .clientId)
            == "The first time, Slack also asks you to make an app of your own. "
            + "It takes about five minutes.")
    #expect(
        note("gmail", .clientIdAndSecret)
            == "The first time, Google also asks you to make a key of your own. "
            + "It takes about five minutes.")
    #expect(note("github", .token) == nil)
    #expect(note("notion", .nothing) == nil)
    #expect(note("gmail", .clientIdAndSecret, [madeUpConnector("gmail")], keysOf: ["gmail"]) == nil)
    let begun = madeUpConnector("slack", .notApproved, approved: nil)
    #expect(note("slack", .clientId, [begun]) == nil)
}

// What the owner answers a job that asked.

private let slack = AppNeeded(service: "slack", title: "Slack")

@MainActor private func answers(_ rig: ActRig) -> JobAppActs {
    JobAppActs(job: JobId(rawValue: "digest"), acts: rig.runner)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aJobIsGivenTheAccountTheOwnerPicked() async throws {
    let rig = ActRig(capabilities: ["link", "jobs", "connectors"])
    let farEnd = await rig.link.connect()
    let acts = answers(rig)
    async let used: Void = acts.use("slack2")
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.use_account"))
    #expect(memoryParams(line)["job"] == .string("digest"))
    #expect(memoryParams(line)["server"] == .string("slack2"))
    await farEnd.write(resultLine(callNumber(line), JobUseAccountReturns(atPos: 4)))
    await used
    #expect(acts.useAccount?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aJobIsToldWhichAppToGoOnWithout() async throws {
    let rig = ActRig(capabilities: ["link", "jobs", "connectors"])
    let farEnd = await rig.link.connect()
    let acts = answers(rig)
    async let told: Void = acts.goOnWithout(slack)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.go_without"))
    #expect(memoryParams(line)["job"] == .string("digest"))
    #expect(memoryParams(line)["service"] == .string("slack"))
    await farEnd.write(resultLine(callNumber(line), JobGoWithoutReturns(atPos: 4)))
    await told
    #expect(acts.goWithout?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anApprovalNamesTheJobThatAskedAndElseNone()
    async throws
{
    let rig = ActRig(capabilities: ["link", "jobs", "connectors"])
    let farEnd = await rig.link.connect()
    for job in [JobId(rawValue: "digest"), nil] {
        let acts = ConnectorActs(
            server: "slack", loader: rig.link.loader, acts: rig.runner, steps: nil, source: .main,
            job: job)
        async let approved: Void = acts.allow(
            shown: Hash(rawValue: "tools-shown"), answers: [], name: nil)
        let line = await sentCall(farEnd)
        #expect(memoryParams(line)["job"] == job.map { .string($0.rawValue) })
        await farEnd.write(resultLine(callNumber(line), ConnectorApproveReturns(atPos: 4)))
        await approved
    }
}
