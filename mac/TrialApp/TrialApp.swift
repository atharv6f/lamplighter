// The app "Lamplighter Trial": the one that holds made-up data. It plays a
// fixture on the scripted link when started with `--fixture` and a file, and
// otherwise links to the trial copy on its socket. It never links to the
// owner's own service.

import Core
import Foundation
import MacAdapters
import Screens
import SwiftUI
import TestKit

/// The trial app.
@main
struct TrialApp: App {
    @State private var shell = Self.makeShell()

    var body: some Scene {
        Window("Lamplighter Trial", id: "main") {
            ShellWindow(
                frame: shell.frame, showsDeveloper: true, startService: {}, backToMine: {},
                tryAgain: {}
            )
            .task { await shell.open(socket: trialCopySocket(files: DiskFacts())) }
        }
        .restorationBehavior(.disabled)
    }

    @MainActor private static func makeShell() -> TrialShell {
        switch trialLaunch(CommandLine.arguments) {
        case .fixture(let path):
            // A fixture that cannot be read is the test's mistake, and the
            // trial app has nothing else to draw.
            guard let fixture = try? Fixture(contentsOf: URL(fileURLWithPath: path)) else {
                fatalError("The fixture named by --fixture could not be read")
            }
            return TrialShell(
                fixture: fixture,
                clock: FixtureClock(startingAt: fixture.now.date, counting: SystemClock()))
        case .trialCopy:
            return TrialShell(
                transport: SocketTransport(), clock: SystemClock(), ids: SystemIds(),
                log: SystemLog(subsystem: "io.github.atharv6f.lamplighter.trial"),
                presence: TouchPresence(), signer: EnclaveKey())
        }
    }
}
