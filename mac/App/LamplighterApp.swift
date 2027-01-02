// The app "Lamplighter": the owner's own. It builds the adapters, hands them
// to the core, opens the window and puts the lamp in the menu bar. It is the
// only place, with the trial app, where an adapter is built. It reads nothing
// from the environment, and one launch argument, which ends it. The checkout's
// folder is written into it when it is built. An installed app has none, and
// carries the service inside it.

import AppKit
import AppUpdating
import Core
import Foundation
import MacAdapters
import Screens
import SwiftUI

/// Where the app starts.
@main
enum Start {
    /// Opens the app, or ends at once when it was started only to see that it can be.
    ///
    /// macOS loads every library of the app before this runs, and ends an app that
    /// has one it refuses. So an update tries the new app with `--only-load`, which
    /// opens nothing and reads nothing of the owner's, before it replaces this one.
    @MainActor static func main() {
        if CommandLine.arguments.dropFirst() == ["--only-load"] { return }
        LamplighterApp.main()
    }
}

/// The owner's app.
struct LamplighterApp: App {
    @NSApplicationDelegateAdaptor private var dockAndMenuBar: DockAndMenuBar
    @State private var app: OwnersApp
    /// The owner's text size from the View menu, kept between runs.
    @KeptTextScale private var textScale

    /// Worked out once: a later size is the window's own to keep.
    private let firstSize: CGSize

    init() {
        let app = Self.makeApp()
        _app = State(initialValue: app)
        firstSize = app.isSettingUp ? setUpWindowSize : firstWindowSize
        putBackNoKeptWindows()
    }

    var body: some Scene {
        Window("Lamplighter", id: "main") {
            content
                .drawsText(atScale: textScale)
                .biggerOnCommandEquals($textScale)
        }
        .commands {
            ShellCommands(
                navigation: { app.frame.navigation }, needsYouFirst: { app.frame.needsYouFirst },
                bringForward: { app.bringWindowForward() }, textScale: $textScale)
        }
        // At first, the canvas's size, or the set-up's on a Mac that needs it;
        // the screen makes it smaller if need be.
        .defaultSize(firstSize)
        // What the window held is not saved between runs, so no chat is
        // written to disk to restore it. Its size and place are kept above.
        .restorationBehavior(.disabled)
    }

    /// The app, or the one page it shows until it is in the Applications folder.
    @ViewBuilder private var content: some View {
        if let movingIn = app.movingIn {
            MovingInPage(moving: movingIn)
        } else {
            MainWindow(app: app, dockAndMenuBar: dockAndMenuBar)
        }
    }

    @MainActor private static func makeApp() -> OwnersApp {
        let info = Bundle.main.infoDictionary ?? [:]
        // Written by the build from the project's own folder, and taken out of
        // an app that is packed with the service.
        let checkout = (info["LamplighterCheckout"] as? String)
            .map { URL(fileURLWithPath: $0).standardizedFileURL.path }
        // Every build has the same version number, so the commit it was built
        // from is what tells two apps apart. A build from Xcode names none.
        let revision = (info["LamplighterRevision"] as? String ?? "").prefix(8)
        let version = info["CFBundleShortVersionString"] as? String ?? ""
        let built = BuiltWith(
            code: checkout.map(ServiceCode.checkout) ?? .app(Bundle.main.bundlePath),
            appVersion: checkout == nil || revision.isEmpty ? version : String(revision))
        let files = DiskFacts()
        let ports = AppPorts(
            transport: SocketTransport(), clock: SystemClock(), ids: SystemIds(),
            log: SystemLog(subsystem: "io.github.atharv6f.lamplighter"),
            commands: ProcessRunner(), files: files, presence: TouchPresence(),
            signer: EnclaveKey(), events: WorkspaceEvents.fromThisMac(),
            settings: DefaultsSettings(suite: nil),
            notifier: UserNotifier(whenHidden: AlertRules.whenHidden.map(\.text)),
            opener: WorkspaceOpener(
                settingsFile: built.settingsFile(home: files.homeFolder() ?? "")),
            icons: WorkspaceIcons(),
            copies: DiskCopies(under: files.temporaryFolder()),
            documents: OpenedDocuments.ofThisApp(), loginItem: ServiceLoginItem(),
            anywhereKey: OptionSpaceKey(),
            installed: checkout == nil ? installedPorts(info) : nil)
        return OwnersApp(ports: ports, built: built)
    }

    /// The adapters of an app that carries the service.
    @MainActor private static func installedPorts(_ info: [String: Any]) -> InstalledPorts {
        let number = (info["CFBundleVersion"] as? String).flatMap { Int($0) } ?? 0
        return InstalledPorts(
            number: number,
            agent: AgentInApp(
                plistName: "io.github.atharv6f.lamplighter.service.plist", version: number),
            updater: SparkleUpdater.ofThisApp(), kept: KeptVersionOnDisk(number: number),
            place: AppPlaceOnDisk())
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
