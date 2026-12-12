// A step runner for the settings pages' tests: a made-up tree whose
// command passes the check, and one made-up program at the command's path.

import Foundation
import Ports
import TestKit

@testable import Core

private let checkout = "/Users/made-up/Lamplighter"
private let commandPath = checkout + "/.venv/bin/lamplighter"

/// A step runner over a made-up tree whose command passes the check, with
/// one made-up program at the command's path.
@MainActor final class SettingsStepRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let tree = MadeUpTree(userNumber: 501, home: "/Users/made-up", temporary: "/private/tmp/x")
    let commands: ScriptedCommands
    lazy var runner = StepRunner(
        commandPath: commandPath, checkoutFolder: checkout, commands: commands, files: tree,
        log: LogList(), notSetUp: { false })

    init(_ program: ScriptedProgram) {
        commands = ScriptedCommands(clock: clock, programs: [commandPath: program])
        for folder in [checkout, checkout + "/.venv", checkout + "/.venv/bin"] {
            tree.add(made(folder, .folder))
        }
        tree.add(made(commandPath, .file))
    }

    private func made(_ path: String, _ kind: PathKind) -> PathFacts {
        PathFacts(
            path: path, kind: kind, ownerNumber: 501, permissions: 0o755,
            accessListAllowsWriting: false)
    }

    /// The fixed words of each command started, after the program.
    var argumentLists: [[String]] {
        get async { await commands.starts.map(\.command.arguments) }
    }

    /// What each command started was given on its standard input.
    var inputs: [[UInt8]] {
        get async { await commands.starts.map(\.input) }
    }
}

func output(_ text: String) -> ScriptedProgram {
    .exits(code: 0, output: Array(text.utf8), errorBytes: 0)
}
