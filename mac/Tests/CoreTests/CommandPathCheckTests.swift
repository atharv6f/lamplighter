// The check of the command's path: each part that can fail, how far up the
// folders it walks, and that it runs before every run, not once.

@testable import Core
import Foundation
import Ports
import TestKit
import Testing

private let home = "/Users/made-up"
private let command = "/Users/made-up/Lamplighter/bin/lamplighter"
private let bin = "/Users/made-up/Lamplighter/bin"

private func entry(
    _ path: String, _ kind: PathKind = .folder, owner: Int = 501, mode: Int = 0o755,
    accessList: Bool = false
) -> PathFacts {
    PathFacts(
        path: path, kind: kind, ownerNumber: owner, permissions: mode,
        accessListAllowsWriting: accessList)
}

/// A tree whose command under the home folder passes the check.
private func safeTree() -> MadeUpTree {
    let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
    tree.add(entry("/Users/made-up/Lamplighter"))
    tree.add(entry(bin))
    tree.add(entry(command, .file))
    return tree
}

@Test func aCommandOnlyItsOwnerCanChangePasses() {
    #expect(problem(withCommandAt: command, files: safeTree()) == nil)
}

@Test func eachPartOfTheCommandItselfIsChecked() {
    let cases: [(PathFacts?, PathProblem)] = [
        (nil, .commandMissing),
        (entry(command, .link), .commandNotAFile),
        (entry(command, .folder), .commandNotAFile),
        (entry(command, .other), .commandNotAFile),
        (entry(command, .file, owner: 502), .commandNotOwned),
        (entry(command, .file, owner: 0), .commandNotOwned),
        (entry(command, .file, mode: 0o775), .commandWritable),
        (entry(command, .file, mode: 0o757), .commandWritable),
        (entry(command, .file, accessList: true), .commandWritable),
    ]
    for (facts, expected) in cases {
        let tree = safeTree()
        if let facts {
            tree.add(facts)
        } else {
            _ = tree.removeFile(at: command)
        }
        #expect(problem(withCommandAt: command, files: tree) == expected, "\(expected)")
    }
}

@Test func eachFolderAboveUpToTheHomeFolderIsChecked() {
    let cases: [(PathFacts, PathProblem)] = [
        (entry(bin, .link), .folderNotAFolder(bin)),
        (entry(bin, .missing, owner: 0, mode: 0), .folderNotAFolder(bin)),
        (entry(bin, owner: 502), .folderNotOwned(bin)),
        (entry(bin, mode: 0o775), .folderWritable(bin)),
        (entry(bin, accessList: true), .folderWritable(bin)),
        (entry(home, mode: 0o777), .folderWritable(home)),
    ]
    for (facts, expected) in cases {
        let tree = safeTree()
        tree.add(facts)
        #expect(problem(withCommandAt: command, files: tree) == expected, "\(expected)")
    }
    // The system's own account may own a folder on the way.
    let tree = safeTree()
    tree.add(entry(bin, owner: 0))
    #expect(problem(withCommandAt: command, files: tree) == nil)
}

@Test func theWalkStopsAtTheHomeFolderWhenTheCommandIsUnderIt() {
    let tree = safeTree()
    tree.add(entry("/Users", owner: 0, mode: 0o777))
    #expect(problem(withCommandAt: command, files: tree) == nil)
}

@Test func aCommandOutsideTheHomeFolderIsWalkedUpToTheTop() {
    let outside = "/opt/made-up/bin/lamplighter"
    let tree = safeTree()
    tree.add(entry("/opt", owner: 0))
    tree.add(entry("/opt/made-up", owner: 0))
    tree.add(entry("/opt/made-up/bin"))
    tree.add(entry(outside, .file))
    #expect(problem(withCommandAt: outside, files: tree) == nil)
    tree.add(entry("/", owner: 0, mode: 0o777))
    #expect(problem(withCommandAt: outside, files: tree) == .folderWritable("/"))
}

@Test func aFolderNamedLikeTheHomeFolderIsNotUnderIt() {
    // `/Users/made-up-other` begins with the home folder's text but is not in it.
    let other = "/Users/made-up-other/lamplighter"
    let tree = safeTree()
    tree.add(entry("/Users/made-up-other"))
    tree.add(entry(other, .file))
    tree.add(entry("/Users", owner: 0, mode: 0o777))
    #expect(problem(withCommandAt: other, files: tree) == .folderWritable("/Users"))
}

@MainActor @Test func theCheckRunsBeforeEveryRun() async {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let tree = safeTree()
    let output = Array(#"{"ok": true}"#.utf8)
    let commands = ScriptedCommands(
        clock: clock, programs: [command: .exits(code: 0, output: output, errorBytes: 0)])
    let runner = StepRunner(
        commandPath: command, checkoutFolder: "/Users/made-up/Lamplighter", commands: commands,
        files: tree, log: LogList(), notSetUp: { false })
    #expect(await runner.run(.serviceStart, from: .main) == .done([:]))
    tree.add(entry(bin, mode: 0o777))
    #expect(
        await runner.run(.serviceStart, from: .main)
            == .notRun(.unsafeCommand(.folderWritable(bin))))
    #expect(await commands.starts.count == 1)
}
