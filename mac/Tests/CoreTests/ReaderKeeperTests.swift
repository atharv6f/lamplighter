// The reader's keeper: the socket's folder made for the owner alone, a
// temporary folder when the path is too long, the old socket removed, the
// reader started and linked as a source of its own, and each way it cannot
// read.

@testable import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let home = "/Users/made-up"
private let commandPath = "/Users/made-up/Lamplighter/bin/lamplighter"
private let readerFolder = "/Users/made-up/Library/Application Support/Lamplighter"
private let readerSocketPath = readerFolder + "/reader.sock"

private func entry(_ path: String, _ kind: PathKind = .folder, mode: Int = 0o755) -> PathFacts {
    PathFacts(
        path: path, kind: kind, ownerNumber: 501, permissions: mode,
        accessListAllowsWriting: false)
}

@MainActor private final class ReaderRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    /// The reader's link has a clock of its own, so a read's time limit is
    /// not counted among the keeper's waits.
    let linkClock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let tree: MadeUpTree
    let transport: PipeTransport
    let commands: ScriptedCommands
    let keeper: ReaderKeeper

    init(
        home: String = home, program: ScriptedProgram = .echoes,
        listening: Set<String> = [readerSocketPath]
    ) {
        tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
        // The checkout stays in the first home folder, so its command is
        // walked up to the top when the home folder is another.
        if home != "/Users/made-up" {
            tree.add(entry("/Users/made-up"))
        }
        for folder in ["/Users/made-up/Lamplighter", "/Users/made-up/Lamplighter/bin"] {
            tree.add(entry(folder))
        }
        tree.add(entry(commandPath, .file))
        tree.add(entry(home + "/Library", mode: 0o700))
        tree.add(entry(home + "/Library/Application Support", mode: 0o700))
        let transport = PipeTransport(listeningOn: listening)
        self.transport = transport
        commands = ScriptedCommands(clock: clock, programs: [commandPath: program])
        let steps = StepRunner(
            commandPath: commandPath, checkoutFolder: "/Users/made-up/Lamplighter",
            commands: commands, files: tree, log: LogList(), notSetUp: { false })
        let linkClock = linkClock
        keeper = ReaderKeeper(
            steps: steps, files: tree, ids: CountingIds(), clock: clock,
            makeSource: {
                Source(
                    role: .reader, transport: transport, clock: linkClock, log: LogList(),
                    appVersion: "0.0.1")
            })
    }

    /// Waits until the condition holds. A time limit cancels the test, and a
    /// loop that never asks would hold it for ever.
    func until(_ condition: () async -> Bool) async {
        while !(await condition()), !Task.isCancelled {
            await Task.yield()
        }
    }

    /// Answers the reader's hello.
    func answerHello() async -> PipeFarEnd {
        let farEnd = await transport.nextFarEnd()
        let call = await sentCall(farEnd)
        await farEnd.write(
            resultLine(
                callNumber(call),
                LinkHelloReturns(
                    protocol: 1, minor: 0, role: .reader, capabilities: ["link"],
                    limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
                    owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")))
        return farEnd
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theReaderStartsOnItsOwnSocketAndLinks() async {
    let rig = ReaderRig()
    rig.keeper.start()
    #expect(rig.keeper.state == .starting)
    _ = await rig.answerHello()
    await rig.until { rig.keeper.state == .linked }
    let start = await rig.commands.starts.first
    #expect(start?.command.arguments == ["reader", "--socket", readerSocketPath])
    #expect(rig.tree.facts(of: readerFolder).first == entry(readerFolder, mode: 0o700))
    #expect(rig.keeper.source?.role == .reader)
    #expect(rig.keeper.source?.store.facts != nil)
    await rig.keeper.stop()
    #expect(rig.keeper.state == .off)
    #expect(rig.keeper.source == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachStartReadsIntoANewStore() async {
    let rig = ReaderRig()
    rig.keeper.start()
    _ = await rig.answerHello()
    await rig.until { rig.keeper.state == .linked }
    let first = rig.keeper.source?.store
    await rig.keeper.stop()
    rig.keeper.start()
    _ = await rig.answerHello()
    await rig.until { rig.keeper.state == .linked }
    #expect(rig.keeper.source?.store !== first)
    await rig.keeper.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLongHomeFolderPutsTheSocketInATemporaryFolder()
    async
{
    let longHome = "/Users/" + String(repeating: "m", count: 60)
    let temporary = "/private/tmp/made-up/lamplighter-made-up-id-1"
    let rig = ReaderRig(home: longHome, listening: [temporary + "/reader.sock"])
    rig.keeper.start()
    _ = await rig.answerHello()
    await rig.until { rig.keeper.state == .linked }
    let start = await rig.commands.starts.first
    #expect(start?.command.arguments == ["reader", "--socket", temporary + "/reader.sock"])
    #expect(rig.tree.facts(of: temporary).first?.permissions == 0o700)
    await rig.keeper.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func anOldSocketIsRemovedFirst() async {
    let rig = ReaderRig()
    rig.tree.add(entry(readerFolder, mode: 0o700))
    rig.tree.add(entry(readerSocketPath, .other))
    rig.keeper.start()
    _ = await rig.answerHello()
    await rig.until { rig.keeper.state == .linked }
    #expect(rig.tree.facts(of: readerSocketPath).first?.kind == .missing)
    await rig.keeper.stop()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFolderOthersCanEnterStartsNoReader() async {
    for mode in [0o755, 0o710, 0o720, 0o701] {
        let rig = ReaderRig()
        rig.tree.add(entry(readerFolder, mode: mode))
        rig.keeper.start()
        await rig.until { rig.keeper.state == .couldNotRead }
        #expect(await rig.commands.starts.isEmpty, "\(String(mode, radix: 8))")
    }
    let link = ReaderRig()
    link.tree.add(entry(readerFolder, .link, mode: 0o700))
    link.keeper.start()
    await link.until { link.keeper.state == .couldNotRead }
    #expect(await link.commands.starts.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReaderThatNeverOpensItsSocketCannotRead() async {
    let rig = ReaderRig(program: .hangs, listening: [])
    rig.keeper.start()
    await rig.until { await rig.transport.tries == 1 }
    // Tries after 0.25, 0.5, 1, 2 and 4 seconds, then no more after ten.
    for (wait, tries) in [(0.25, 2), (0.5, 3), (1.0, 4), (2.0, 5), (4.0, 6), (5.0, 7)] {
        await rig.until { rig.clock.waitCount > 0 }
        rig.clock.advance(by: wait)
        await rig.until { await rig.transport.tries == tries }
    }
    await rig.until { rig.keeper.state == .couldNotRead }
    #expect(rig.clock.waitCount == 0)
    #expect(await rig.transport.tries == 7)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReaderThatEndsCannotReadAnyMore() async {
    let rig = ReaderRig(program: .exits(code: 1, output: [], errorBytes: 0))
    rig.keeper.start()
    _ = await rig.answerHello()
    await rig.until { rig.keeper.state == .couldNotRead }
    #expect(rig.keeper.source?.client.isConnected == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReaderThatCannotStartCannotRead() async {
    let rig = ReaderRig()
    _ = rig.tree.removeFile(at: commandPath)
    rig.keeper.start()
    await rig.until { rig.keeper.state == .couldNotRead }
    #expect(await rig.transport.tries == 0)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReaderThatIgnoresItsClosedInputIsStopped() async {
    let rig = ReaderRig(program: .hangs)
    rig.keeper.start()
    _ = await rig.answerHello()
    await rig.until { rig.keeper.state == .linked }
    // Not awaited: a keeper that never stops the reader would hold the test
    // past its time limit.
    let stopping = Task { await rig.keeper.stop() }
    await rig.until { rig.clock.waitCount > 0 }
    rig.clock.advance(by: 1.9)
    #expect(rig.clock.waitCount == 1)
    rig.clock.advance(by: 0.1)
    await rig.until { rig.keeper.state == .off }
    _ = stopping
}

/// Ids that would name a folder inside another.
private struct NestingIds: IdSource {
    func newId() -> String { "made/up" }
}

@Test func aTemporaryFolderNameMustBePlain() {
    let longHome = "/Users/" + String(repeating: "m", count: 60)
    let tree = MadeUpTree(userNumber: 501, home: longHome, temporary: "/private/tmp/made-up")
    // The folder such a name would go into is there, so only the name's own
    // check refuses it.
    tree.add(entry("/private/tmp/made-up/lamplighter-made", mode: 0o700))
    #expect(readerSocket(files: tree, ids: NestingIds()) == nil)
    #expect(
        readerSocket(files: tree, ids: CountingIds())
            == "/private/tmp/made-up/lamplighter-made-up-id-1/reader.sock")
}
