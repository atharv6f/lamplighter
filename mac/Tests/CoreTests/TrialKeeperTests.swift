// The trial copy's keeper: started by its step, linked on the socket its
// result gives as a source of its own, left with "Back to mine", and each way
// it cannot open.

@testable import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let home = "/Users/made-up"
private let checkout = "/Users/made-up/Lamplighter"
private let commandPath = "/Users/made-up/Lamplighter/bin/lamplighter"
private let trialFolder = "/Users/made-up/.lamplighter-trial"
private let trialSocket = trialFolder + "/service.sock"
private let started = #"{"ok": true, "socket": "/Users/made-up/.lamplighter-trial/service.sock"}"#

private func entry(_ path: String, _ kind: PathKind = .folder, mode: Int = 0o755) -> PathFacts {
    PathFacts(
        path: path, kind: kind, ownerNumber: 501, permissions: mode,
        accessListAllowsWriting: false)
}

@MainActor private final class TrialRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let linkClock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
    let transport: PipeTransport
    let commands: ScriptedCommands
    let keeper: TrialKeeper

    init(output: String = started, code: Int = 0, listening: Set<String> = [trialSocket]) {
        tree.add(entry(checkout))
        tree.add(entry(checkout + "/bin"))
        tree.add(entry(commandPath, .file))
        tree.add(entry(trialFolder, mode: 0o700))
        let transport = PipeTransport(listeningOn: listening)
        self.transport = transport
        commands = ScriptedCommands(
            clock: clock,
            programs: [commandPath: .exits(code: code, output: Array(output.utf8), errorBytes: 0)])
        let steps = StepRunner(
            commandPath: commandPath, checkoutFolder: checkout, commands: commands, files: tree,
            log: LogList(), notSetUp: { false })
        let linkClock = linkClock
        keeper = TrialKeeper(
            steps: steps, files: tree, clock: clock,
            makeSource: {
                Source(
                    role: .trial, transport: transport, clock: linkClock, log: LogList(),
                    appVersion: "0.0.1")
            })
    }

    /// Answers the next hello as a service of the role given.
    func answerHello(as role: LinkRole = .trial) async {
        let farEnd = await transport.nextFarEnd()
        let call = await sentCall(farEnd)
        await farEnd.write(
            resultLine(
                callNumber(call),
                LinkHelloReturns(
                    protocol: 1, minor: 0, role: role, capabilities: ["link"],
                    limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
                    owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theTrialCopyOpensOnTheSocketItsStepGives() async {
    let rig = TrialRig()
    async let opened: Void = rig.keeper.open()
    await rig.answerHello()
    await opened
    #expect(rig.keeper.state == .linked)
    #expect(rig.keeper.source?.role == .trial)
    let start = await rig.commands.starts.first
    #expect(
        start?.command.arguments == [
            "--config", checkout + "/trial.toml", "service", "start", "--json",
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func backToMineClosesTheLinkStopsTheCopyAndDropsItsStore()
    async
{
    let rig = TrialRig()
    async let opened: Void = rig.keeper.open()
    await rig.answerHello()
    await opened
    let client = rig.keeper.source?.client
    _ = await rig.keeper.backToMine()
    #expect(rig.keeper.state == .off)
    #expect(rig.keeper.source == nil)
    #expect(client?.isConnected == false)
    let stop = await rig.commands.starts.last
    #expect(
        stop?.command.arguments == [
            "--config", checkout + "/trial.toml", "service", "stop", "--json",
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachWayTheStepCanFailOpensNothing() async {
    let cases: [(String, Int, TrialProblem)] = [
        (#"{"ok": true}"#, 0, .noSocket),
        (#"{"ok": true, "socket": 3}"#, 0, .noSocket),
        (
            #"{"ok": false, "reason": "made_up", "message": "Made up."}"#, 1,
            .step(
                .failed(
                    StepFailure(reason: "made_up", message: "Made up.", ending: .exited(code: 1)))
            )
        ),
    ]
    for (output, code, problem) in cases {
        let rig = TrialRig(output: output, code: code)
        await rig.keeper.open()
        #expect(rig.keeper.state == .couldNotOpen(problem))
        #expect(await rig.transport.tries == 0)
        #expect(rig.keeper.source == nil)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSocketFolderOthersCanWriteIsNotLinked() async {
    let rig = TrialRig()
    rig.tree.add(entry(trialFolder, mode: 0o777))
    await rig.keeper.open()
    #expect(rig.keeper.state == .couldNotOpen(.socketFolder(.writable)))
    #expect(await rig.transport.tries == 0)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theOwnersOwnServiceIsNeverTakenForATrialCopy() async
{
    let rig = TrialRig()
    async let opened: Void = rig.keeper.open()
    await rig.answerHello(as: .service)
    await opened
    #expect(rig.keeper.state == .couldNotOpen(.notLinked))
    #expect(rig.keeper.source == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSocketThatNeverOpensIsNotLinked() async {
    let rig = TrialRig(listening: [])
    async let opened: Void = rig.keeper.open()
    // The keeper may not have begun yet, so the loop waits for its end.
    while !Task.isCancelled, rig.keeper.state == .off || rig.keeper.state == .opening {
        if rig.clock.waitCount > 0 {
            rig.clock.advance(by: 5)
        }
        await Task.yield()
    }
    await opened
    #expect(rig.keeper.state == .couldNotOpen(.notLinked))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressWhileTheCopyOpensOrRunsStartsNoSecondCopy()
    async
{
    let rig = TrialRig()
    async let opened: Void = rig.keeper.open()
    // The first press is waiting for the copy's hello; a second press now
    // runs nothing.
    let farEnd = await rig.transport.nextFarEnd()
    await rig.keeper.open()
    #expect(rig.keeper.state == .opening)
    let call = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(call), MadeUp.hello(["link"], role: "trial")))
    await opened
    await rig.keeper.open()
    #expect(rig.keeper.state == .linked)
    #expect(await rig.commands.starts.count == 1)
}
