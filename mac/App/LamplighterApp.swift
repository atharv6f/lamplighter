// The app "Lamplighter": the owner's own. It builds the adapters, hands them
// to the core and opens the window. It is the only place, with the trial
// app, where an adapter is built. It reads no launch argument and nothing
// from the environment: the checkout's folder is written into it when it is
// built.

import Core
import Foundation
import MacAdapters
import Screens
import SwiftUI

/// The owner's app.
@main
struct LamplighterApp: App {
    @State private var app = Self.makeApp()
    private let settings = DefaultsSettings(suite: nil)

    var body: some Scene {
        Window("Lamplighter", id: "main") {
            ShellWindow(
                frame: app.frame, showsDeveloper: settings.value(of: .showDeveloper),
                startService: startService, backToMine: backToMine
            )
            .task { await app.watcher.run() }
        }
        // The window's place is not saved between runs.
        .restorationBehavior(.disabled)
    }

    /// The reader's "Start Lamplighter": the step, then the watcher looks
    /// again at once.
    private func startService() {
        Task {
            _ = await app.steps.run(.serviceStart, from: .reader)
            app.watcher.tryAgain()
        }
    }

    /// Leaves the trial copy for the owner's own shell.
    private func backToMine() {
        Task { _ = await app.trial.backToMine() }
    }

    @MainActor private static func makeApp() -> OwnersApp {
        let info = Bundle.main.infoDictionary ?? [:]
        // Written by the build from the project's own folder. An app built
        // without it finds no command, and says it is not set up.
        let given = info["LamplighterCheckout"] as? String ?? ""
        let built = BuiltWith(
            checkoutFolder: given.isEmpty
                ? "" : URL(fileURLWithPath: given).standardizedFileURL.path,
            appVersion: info["CFBundleShortVersionString"] as? String ?? "")
        let ports = AppPorts(
            transport: SocketTransport(), clock: SystemClock(), ids: SystemIds(),
            log: SystemLog(subsystem: "io.github.atharv6f.lamplighter"),
            commands: ProcessRunner(), files: DiskFacts(), presence: TouchPresence(),
            signer: EnclaveKey())
        return OwnersApp(ports: ports, built: built)
    }
}
