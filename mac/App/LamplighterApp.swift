// The app "Lamplighter": the owner's own. It builds the adapters, hands them
// to the core, opens the window and puts the lamp in the menu bar. It is the only place, with the trial
// app, where an adapter is built. It reads no launch argument and nothing
// from the environment: the checkout's folder is written into it when it is
// built.

import AppKit
import Core
import Foundation
import MacAdapters
import Screens
import SwiftUI

/// The owner's app.
@main
struct LamplighterApp: App {
    @NSApplicationDelegateAdaptor private var dockAndMenuBar: DockAndMenuBar
    @State private var app: OwnersApp
    /// The owner's text size from the View menu, kept between runs.
    @KeptTextScale private var textScale

    /// This Mac's signing keys, and the mark on a card whose touch signs with them.
    private static let signer = EnclaveKey()
    @MainActor private static let mark = makeMark(signer)
    @MainActor private static let markSource = FingerMarkSource { mark.view }

    init() {
        putBackNoKeptWindows()
        let app = Self.makeApp()
        // Before the window first opens, so it never opens in the other look.
        NSApplication.shared.draw(dark: app.switches.drawsDark)
        _app = State(initialValue: app)
    }

    var body: some Scene {
        Window("Lamplighter", id: "main") {
            MainWindow(app: app, dockAndMenuBar: dockAndMenuBar)
                .drawsText(atScale: textScale)
                .biggerOnCommandEquals($textScale)
                .environment(\.fingerMark, Self.markSource)
        }
        .commands {
            ShellCommands(
                navigation: { app.frame.navigation }, needsYouFirst: { app.frame.needsYouFirst },
                bringForward: { app.bringWindowForward() }, textScale: $textScale)
        }
        // At first, the canvas's size; the screen makes it smaller if need be.
        .defaultSize(width: 1440, height: 900)
        // What the window held is not saved between runs, so no chat is
        // written to disk to restore it. Its size and place are kept above.
        .restorationBehavior(.disabled)
    }

    /// Made in a function, since a start value may not use the signer, an actor.
    @MainActor private static func makeMark(_ signer: EnclaveKey) -> FingerMark {
        FingerMark(
            holdsKey: { await signer.heldKeys().contains($0) },
            sign: { await signer.sign($0, withKey: $1, confirmedIn: $2) })
    }

    @MainActor private static func makeApp() -> OwnersApp {
        let info = Bundle.main.infoDictionary ?? [:]
        // Written by the build from the project's own folder. An app built
        // without it finds no command, and says it is not set up.
        let given = info["LamplighterCheckout"] as? String ?? ""
        // Every build has the same version number, so the commit it was built
        // from is what tells two apps apart. A build from Xcode names none.
        let revision = (info["LamplighterRevision"] as? String ?? "").prefix(8)
        let version = info["CFBundleShortVersionString"] as? String ?? ""
        let built = BuiltWith(
            checkoutFolder: given.isEmpty
                ? "" : URL(fileURLWithPath: given).standardizedFileURL.path,
            appVersion: revision.isEmpty ? version : String(revision))
        let files = DiskFacts()
        let ports = AppPorts(
            transport: SocketTransport(), clock: SystemClock(), ids: SystemIds(),
            log: SystemLog(subsystem: "io.github.atharv6f.lamplighter"),
            commands: ProcessRunner(), files: files, presence: TouchPresence(),
            signer: signer, finger: mark, events: WorkspaceEvents.fromThisMac(),
            settings: DefaultsSettings(suite: nil),
            notifier: UserNotifier(whenHidden: AlertRules.whenHidden.map(\.text)),
            opener: WorkspaceOpener(settingsFile: built.settingsFile), icons: WorkspaceIcons(),
            copies: DiskCopies(under: files.temporaryFolder()),
            documents: OpenedDocuments.ofThisApp(), loginItem: ServiceLoginItem(),
            anywhereKey: OptionSpaceKey())
        return OwnersApp(ports: ports, built: built)
    }
}

/// The main window's content. It tells the Dock and the menu bar when the
/// window opens and closes, and hands them the way to open it again.
private struct MainWindow: View {
    let app: OwnersApp
    let dockAndMenuBar: DockAndMenuBar
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        ShellWindow(
            frame: app.frame,
            startService: startService, backToMine: backToMine,
            tryAgain: { app.watcher.tryAgain() }
        )
        .keepsItsWindowFrame(as: "Lamplighter main window", settingUp: app.isSettingUp)
        .onAppear {
            app.bringWindowForward = open
            dockAndMenuBar.windowOpened(
                app: app, showsLamp: app.switches.value(of: .showInMenuBar), openWindow: open)
        }
        .onChange(of: app.switches.value(of: .showInMenuBar)) { _, shows in
            dockAndMenuBar.lampSwitched(on: shows, app: app)
        }
        .onChange(of: app.switches.drawsDark) { _, dark in NSApp.draw(dark: dark) }
        .onDisappear { dockAndMenuBar.windowClosed() }
        .task { await checkPageWalls() }
    }

    /// Brings the window to the front, opening it if it is closed.
    private func open() {
        openWindow(id: "main")
        NSApp.activate()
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
}
