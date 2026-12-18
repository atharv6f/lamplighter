// The app "Lamplighter Trial": the one that holds made-up data. It plays a
// fixture on the scripted link when started with `--fixture` and a file, and
// otherwise links to the trial copy on its socket, walking the routes of a
// walk when started with `--walk` and a file. With `--frame-times` and a
// file it also writes the intervals between its window's frames there. It
// never links to the owner's own service.

import AppKit
import Core
import Foundation
import MacAdapters
import Screens
import SwiftUI
import TestKit

/// The trial app.
@main
struct TrialApp: App {
    private static let launch = trialLaunch(CommandLine.arguments)
    private static let frameTimes = frameTimesFile(CommandLine.arguments)
    @State private var shell = Self.makeShell()
    /// The text size from the View menu, kept between runs.
    @KeptTextScale private var textScale

    init() {
        // As the owner's app does, before its window first opens.
        ContrastSetting.follow { NSApplication.shared.contrastChanged(increased: $0) }
    }

    var body: some Scene {
        Window("Lamplighter Trial", id: "main") {
            ShellWindow(
                frame: shell.frame, showsDeveloper: true, startService: {}, backToMine: {},
                tryAgain: {}
            )
            .background {
                if let path = Self.frameTimes {
                    FrameTimesProbe(file: URL(fileURLWithPath: path))
                }
            }
            .task {
                await shell.open(socket: trialCopySocket(files: DiskFacts()))
                if case .walk(let path) = Self.launch {
                    await Walker(file: URL(fileURLWithPath: path), shell: shell).run()
                }
            }
            .drawsText(atScale: textScale)
        }
        .commands {
            ShellCommands(
                navigation: { shell.frame.navigation }, bringForward: {}, textScale: $textScale)
        }
        .restorationBehavior(.disabled)
        // Each start opens the window, whatever an earlier run left.
        .defaultLaunchBehavior(.presented)
    }

    @MainActor private static func makeShell() -> TrialShell {
        switch launch {
        case .fixture(let path):
            // A fixture that cannot be read is the test's mistake, and the
            // trial app has nothing else to draw.
            guard let fixture = try? Fixture(contentsOf: URL(fileURLWithPath: path)) else {
                fatalError("The fixture named by --fixture could not be read")
            }
            return TrialShell(
                fixture: fixture,
                clock: FixtureClock(startingAt: fixture.now.date, counting: SystemClock()))
        case .walk, .trialCopy:
            return TrialShell(
                transport: SocketTransport(), clock: SystemClock(), ids: SystemIds(),
                log: SystemLog(subsystem: "io.github.atharv6f.lamplighter.trial"),
                presence: TouchPresence(), signer: EnclaveKey())
        }
    }
}
