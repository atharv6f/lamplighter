// Made-up connectors, tools, sites, repositories and copies for the
// connections pages' tests. Every name is invented.

import Foundation
import LinkRecords
import Ports
import TestKit

@testable import Core

/// A made-up account, ready unless a state is given, and the only one of its
/// app unless one is named.
func madeUpConnector(
    _ server: String, _ state: ConnectorState = .ready, of service: String? = nil,
    name: String = "Personal", address: String? = "jo@larkspur.example",
    use: AccountUse = .fits, main: Bool = true, tools: Int = 4,
    approved: Time? = memoryDaysAgo(30), signedIn: Time? = memoryDaysAgo(40),
    ends: Time? = nil, hash: String = "tools-1",
    symbol: AccountSymbol? = nil, colour: AccountColour? = nil
) -> Connector {
    Connector(
        server: server, service: service ?? server, title: "Made-up \(service ?? server)",
        name: name, address: address, use: use, main: main,
        symbol: symbol, colour: colour, state: state, signedInSince: signedIn,
        signInEnds: ends,
        approvedAt: approved, tools: tools, toolsHash: Hash(rawValue: hash))
}

/// A made-up tool, a read that nobody else sees unless told otherwise.
func madeUpTool(
    _ name: String, _ actionClass: ActionClass = .read, change: ToolChange = .same,
    answer: AccountAnswer = .allow, mayAllow: Bool = true, seenByOthers: Bool = false,
    canUndo: Bool = false, allows: String? = nil,
    description: String = "Made-up words from the server.", approved: String? = nil,
    otherChanges: String? = nil
) -> ConnectorTool {
    ConnectorTool(
        name: name, serverTool: name, actionClass: actionClass, seenByOthers: seenByOthers,
        canUndo: canUndo, answer: answer, mayAllow: mayAllow, change: change,
        allows: allows.map { memoryWords($0, source: .harness) },
        description: memoryWords(description, source: .outside),
        approvedDescription: approved.map { memoryWords($0, source: .outside) },
        otherChanges: otherChanges.map { memoryWords($0, source: .outside) })
}

/// A connector's read, answered with its tools.
func connectorRead(_ connector: Connector, _ tools: [ConnectorTool]) -> ReadState<
    ConnectorGetReturns
> {
    .loaded(ConnectorGetReturns(connector: connector, tools: tools, atPos: 3))
}

/// The accounts' read, answered.
func accountList(_ connectors: [Connector], offered: [OfferedConnector]? = nil) -> ReadState<
    ConnectorListReturns
> {
    .loaded(
        ConnectorListReturns(
            connectors: connectors, offered: offered, rev: Rev(rawValue: "c-1"), atPos: 3))
}

/// An app on offer, with one step unless others are given.
func madeUpOffer(
    _ service: String, keysOf: [String] = [], needs: SignInNeeds = .nothing,
    steps: [SetUpStep] = [SetUpStep(title: "Sign in", say: "Allow it.")],
    again: [SetUpStep] = [SetUpStep(title: "Sign in", say: "Allow it.")]
) -> OfferedConnector {
    OfferedConnector(
        service: service, title: "Made-up \(service)", keysOf: keysOf,
        needs: needs, steps: steps, again: again)
}

/// A made-up repository.
func madeUpRepo(_ name: String, private isPrivate: Bool = false) -> Repo {
    Repo(name: name, defaultBranch: "main", private: isPrivate)
}

/// The repositories' read, answered.
func repoList(_ repos: [Repo], connected: Bool = true, problem: MarkedText? = nil) -> ReadState<
    RepoListReturns
> {
    .loaded(RepoListReturns(connected: connected, repos: repos, problem: problem, atPos: 3))
}

/// A made-up working copy.
func madeUpCopy(
    _ id: String, repos: [String] = ["example/site-tools"], forReview: Bool = false,
    heldBy: String? = nil,
    made: Time? = memoryDaysAgo(2), readOutside: Bool = false, isPrivate: Bool = false,
    state: CopyState = .ready, job: String? = nil, sessions: [String] = []
) -> Copy {
    Copy(
        id: WorkspaceId(rawValue: id), repos: repos, state: state, forReview: forReview,
        base: "base-1", tip: "tip-1", createdAt: made, readOutside: readOutside,
        private: isPrivate, job: job.map { JobId(rawValue: $0) },
        heldBy: heldBy.map { SessionId(rawValue: $0) },
        sessions: sessions.map { SessionId(rawValue: $0) })
}

/// A made-up chat.
func madeUpChat(_ id: String, _ name: String, last: Time = memoryDaysAgo(1)) -> Session {
    Session(
        id: SessionId(rawValue: id), sessionKind: .coding, name: name, beganOn: .mac,
        replyPlace: .mac, private: false, thinking: .normal, answers: .normal, readOutside: false,
        mode: .auto,
        startedAt: memoryDaysAgo(3), lastAt: last, state: .idle)
}

private let stepHome = "/Users/made-up"
private let stepCheckout = "/Users/made-up/Lamplighter"
/// Where the made-up checkout's command is.
let stepCommand = "/Users/made-up/Lamplighter/bin/lamplighter"

/// A step runner whose command passes the check, running one made-up
/// program.
@MainActor func madeUpSteps(_ program: ScriptedProgram, clock: HandClock) -> (
    StepRunner, ScriptedCommands
) {
    let tree = MadeUpTree(userNumber: 501, home: stepHome, temporary: "/private/tmp/made-up")
    for folder in [stepCheckout, stepCheckout + "/bin"] {
        tree.add(
            PathFacts(
                path: folder, kind: .folder, ownerNumber: 501, permissions: 0o755,
                accessListAllowsWriting: false))
    }
    tree.add(
        PathFacts(
            path: stepCommand, kind: .file, ownerNumber: 501, permissions: 0o755,
            accessListAllowsWriting: false))
    let commands = ScriptedCommands(clock: clock, programs: [stepCommand: program])
    let runner = StepRunner(
        commandPath: stepCommand, checkoutFolder: stepCheckout, commands: commands, files: tree,
        log: LogList(), notSetUp: { false })
    return (runner, commands)
}

/// The output of a sign-in that went well.
let signedInOutput = Array("{\"ok\": true}\n".utf8)
