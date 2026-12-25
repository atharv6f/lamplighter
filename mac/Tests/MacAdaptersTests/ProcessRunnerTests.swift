// The Mac's command runner against its port's checks, with real programs of
// the Mac's own, and the parts the checks leave to the Mac: every program of
// the group ends with it, one that will not end is killed, and the lines are
// cut as the port says.

import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

private let folder = FileManager.default.temporaryDirectory.path
private let environment = ["PATH": "/usr/bin:/bin"]
/// For a program that ends by itself. It is this long because a busy machine
/// has taken more than ten seconds to run one, beside every other test.
private let unreached = 50.0

private func shell(_ script: String) -> Command {
    Command(
        program: "/bin/sh", arguments: ["-c", script], folder: folder, environment: environment)
}

@Test(.timeLimit(.minutes(1))) func theProcessRunnerPassesTheRunnerChecks() async {
    await checkCommandRunner(
        CommandRunnerSetup(
            runner: ProcessRunner(),
            echo: Command(
                program: "/bin/cat", arguments: [], folder: folder, environment: environment),
            fail: shell("printf out; printf error >&2; exit 3"),
            hang: Command(
                program: "/bin/sleep", arguments: ["3600"], folder: folder, environment: environment
            ),
            missing: Command(
                program: "/made/up/program", arguments: [], folder: folder, environment: environment
            ),
            passTime: { _ in }))
}

@Test(.timeLimit(.minutes(1))) func aProgramEndedByASignalSaysWhich() async {
    let run = await ProcessRunner().run(
        shell("kill -9 $$"), input: [], timeLimit: unreached, outputCap: 10)
    #expect(run.ending == .signalled(9))
}

@Test(.timeLimit(.minutes(1))) func theProgramGetsOnlyItsOwnEnvironmentAndFolder() async {
    let command = Command(
        program: "/bin/sh", arguments: ["-c", "pwd -P; /usr/bin/env | /usr/bin/sort"],
        folder: "/usr/bin",
        environment: ["MADE_UP": "a value with spaces"])
    let run = await ProcessRunner().run(command, input: [], timeLimit: unreached, outputCap: 1000)
    let lines = String(decoding: run.output, as: UTF8.self).split(separator: "\n")
    #expect(lines.first == "/usr/bin")
    #expect(lines.contains("MADE_UP=a value with spaces"))
    #expect(!lines.contains { $0.hasPrefix("HOME=") })
}

@Test(.timeLimit(.minutes(1))) func aFolderThatIsNotThereDoesNotStart() async {
    let command = Command(
        program: "/bin/cat", arguments: [], folder: "/made/up/folder", environment: [:])
    let run = await ProcessRunner().run(command, input: [], timeLimit: unreached, outputCap: 10)
    #expect(run.ending == .couldNotStart)
}

@Test(.timeLimit(.minutes(1))) func stoppingEndsEveryProgramOfTheGroup() async throws {
    // The program it starts holds standard output open, so the run can end
    // only when that program has ended too.
    let started = await ProcessRunner().start(
        shell("sleep 3600 & sleep 3600"), input: [], timeLimit: nil, lineCap: 100)
    guard case .started(let run) = started else { throw Unstarted() }
    await run.stop()
    #expect(await run.next() == .ended(.stopped, errorByteCount: 0))
}

@Test(.timeLimit(.minutes(1))) func aProgramThatWillNotEndIsKilled() async throws {
    let started = await ProcessRunner().start(
        shell("trap '' TERM; echo ready; while :; do sleep 1; done"), input: [], timeLimit: nil,
        lineCap: 100)
    guard case .started(let run) = started else { throw Unstarted() }
    #expect(await run.next() == .line(Array("ready".utf8)))
    await run.stop()
    #expect(await run.next() == .ended(.stopped, errorByteCount: 0))
}

@Test(.timeLimit(.minutes(1))) func whatAProgramLeavesBehindDoesNotKeepTheRunOpen() async {
    let run = await ProcessRunner().run(
        shell("sleep 3600 & echo done"), input: [], timeLimit: 30, outputCap: 100)
    #expect(
        run
            == ShortRun(
                ending: .exited(code: 0), output: Array("done\n".utf8), outputCut: false,
                errorByteCount: 0))
}

private struct Unstarted: Error {}

@Test func linesAreCutAtLineFeedsAndALongOneOnce() {
    var cutter = LineCutter(cap: 4)
    #expect(cutter.take(Array("ab\ncdefgh".utf8)) == [.line(Array("ab".utf8)), .lineCut])
    #expect(cutter.take(Array("ij\nk".utf8)) == [])
    #expect(cutter.take(Array("l\n\n".utf8)) == [.line(Array("kl".utf8)), .line([])])
    #expect(cutter.take(Array("last".utf8)) == [])
    #expect(cutter.finish() == [.line(Array("last".utf8))])
    #expect(cutter.finish() == [])
}
