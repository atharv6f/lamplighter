// The app "Lamplighter Trial": the one that holds made-up data. It plays a
// fixture on the scripted link when started with `--fixture` and a file, or
// every fixture of a folder in turn when started with `--fixtures` and a
// folder, stepped through and drawn afresh from its Fixture menu. Otherwise
// it links to the trial copy on its socket, walking the routes of a walk when
// started with `--walk` and a file. With `--record` and a file it writes every
// line to and from the trial copy there; with `--book` and a folder, each
// fixture it draws writes its lines to a new file there. With `--frame-times`
// and a file it also writes the intervals between its window's frames there,
// and with `--press-count` and a file, each click and each key that moves or
// answers. Its Window Size menu sets the window to the sizes the UI test looks
// at. With `--touch-id`, a fixture's strong yes raises the Mac's own Touch ID
// prompt instead of a stand-in. It never links to the owner's own service.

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
    private static let pressCount = pressCountFile(CommandLine.arguments)
    private static let turnsTheWheel = CommandLine.arguments.contains("--turn-wheel")
    private static let firstStepper = makeStepper()
    @State private var stepper = Self.firstStepper
    @State private var shell = Self.makeShell()
    /// The text size from the View menu, kept between runs.
    @KeptTextScale private var textScale
    /// The Mac's events, made before the window opens so its first showing
    /// is told: a reply on the trial copy counts as seen only in a window
    /// that can be seen.
    private let macEvents = WorkspaceEvents.fromThisMac()

    init() {
        // As the owner's app does, before its window first opens.
        NSApplication.shared.takeTheLightAppearance()
        putBackNoKeptWindows()
        // Throwaway: sample this app 20 s in, beside the frame times.
        if Self.turnsTheWheel, let path = Self.frameTimes {
            let out = URL(fileURLWithPath: path).deletingLastPathComponent()
                .appendingPathComponent("sample.txt").path
            let pid = ProcessInfo.processInfo.processIdentifier
            let sampler = Process()
            sampler.executableURL = URL(fileURLWithPath: "/bin/sh")
            sampler.arguments = [
                "-c",
                "sleep 20; /usr/bin/sample \(pid) 10 -mayDie -file '\(out).part' > '\(out).log' 2>&1;"
                    + " echo exit $? >> '\(out).log'; cat '\(out).log' '\(out).part' > '\(out)'",
            ]
            try? sampler.run()
        }
    }

    var body: some Scene {
        Window("Lamplighter Trial", id: "main") {
            ShellWindow(
                frame: shell.frame, showsDeveloper: shell.switches.value(of: .showDeveloper),
                startService: {}, backToMine: nil, tryAgain: {}
            )
            // A new fixture is a new shell, so the window draws it afresh
            // and keeps nothing the last one's pages held.
            .id(ObjectIdentifier(shell))
            .navigationTitle(windowTitle)
            .background {
                if let path = Self.frameTimes {
                    FrameTimesProbe(file: URL(fileURLWithPath: path))
                }
                if let path = Self.pressCount {
                    PressCountProbe(file: URL(fileURLWithPath: path))
                }
                if Self.turnsTheWheel {
                    WheelTurner()
                }
            }
            .task(id: ObjectIdentifier(shell)) {
                await shell.followMacEvents(macEvents)
            }
            .task(id: ObjectIdentifier(shell)) {
                await shell.open(socket: trialCopySocket(files: DiskFacts()))
                if case .walk(let path) = Self.launch {
                    await Walker(file: URL(fileURLWithPath: path), shell: shell).run()
                }
            }
            .drawsText(atScale: textScale)
            .biggerOnCommandEquals($textScale)
        }
        .commands {
            ShellCommands(
                navigation: { shell.frame.navigation }, bringForward: {}, textScale: $textScale)
        }
        // At first, the owner's app's size, which the screen makes smaller if
        // need be. Left to itself the window took its content's ideal size,
        // which is narrower than the least size the Window Size menu tests.
        .defaultSize(width: 1440, height: 900)
        .restorationBehavior(.disabled)
        // Each start opens the window, whatever an earlier run left.
        .defaultLaunchBehavior(.presented)
        .commands {
            CommandMenu("Fixture") { fixtureMenu }
            CommandMenu("Window Size") { windowSizeMenu }
        }
    }

    /// The window's title names the fixture shown, so a picture of the
    /// window says which screen it is.
    private var windowTitle: String {
        guard let stepper else { return "Lamplighter Trial" }
        return "Lamplighter Trial: \(stepper.name)"
    }

    /// Next, Previous and every fixture by name, while the app steps
    /// through a folder.
    @ViewBuilder private var fixtureMenu: some View {
        if let stepper {
            Button("Next Fixture") { step { $0.next() } }
                .keyboardShortcut("]", modifiers: .command)
            Button("Previous Fixture") { step { $0.previous() } }
                .keyboardShortcut("[", modifiers: .command)
            // The same fixture drawn afresh: what a press or a typed word
            // changed is gone, as at the fixture's first drawing.
            Button("Reload Fixture") { step { _ in } }
                .keyboardShortcut("r", modifiers: .command)
            Divider()
            Menu("All Fixtures") {
                ForEach(stepper.files.indices, id: \.self) { place in
                    Button(fixtureName(path: stepper.files[place])) { step { $0.show(place) } }
                }
            }
        } else {
            Button("Start the app with --fixtures and a folder to step through it") {}
                .disabled(true)
        }
    }

    /// The sizes the UI test looks at, and the fixture's own size.
    @ViewBuilder private var windowSizeMenu: some View {
        ForEach(trialWindowSizes, id: \.title) { size in
            Button(size.title) { resizeWindow(width: size.width, height: size.height) }
        }
        Divider()
        Button("The fixture's own size") {
            guard let size = shell.fixture?.app else { return }
            resizeWindow(width: size.width, height: size.height)
        }
        .disabled(shell.fixture == nil)
    }

    /// Moves the stepper, and shows the fixture it moved to.
    private func step(_ move: (inout FixtureStepper) -> Void) {
        guard var moved = stepper else { return }
        move(&moved)
        stepper = moved
        shell = Self.fixtureShell(path: moved.current)
    }

    private static func makeStepper() -> FixtureStepper? {
        guard case .fixtures(let folder) = launch else { return nil }
        // A folder with no fixture is the person's mistake, and the trial
        // app would have nothing to draw.
        guard let stepper = FixtureStepper(files: fixtureFiles(inFolder: folder)) else {
            fatalError("The folder named by --fixtures holds no fixture")
        }
        return stepper
    }

    @MainActor private static func makeShell() -> TrialShell {
        switch launch {
        case .fixture(let path):
            return fixtureShell(path: path)
        case .fixtures:
            // makeStepper stops the app on a folder with no fixture, so a
            // stepper is always there on this launch.
            guard let first = firstStepper else { fatalError("No fixture to start on") }
            return fixtureShell(path: first.current)
        case .walk, .trialCopy:
            return TrialShell(
                transport: trialCopyTransport(CommandLine.arguments, socket: SocketTransport()),
                clock: SystemClock(), ids: SystemIds(),
                log: SystemLog(subsystem: "io.github.atharv6f.lamplighter.trial"),
                presence: TouchPresence(), signer: EnclaveKey(),
                homeFolder: DiskFacts().homeFolder())
        }
    }

    /// The trial app on one fixture's file, its clock starting at the
    /// fixture's time. With `--touch-id` a strong yes raises the Mac's own
    /// prompt, so the owner can read it; otherwise a stand-in answers.
    @MainActor private static func fixtureShell(path: String) -> TrialShell {
        // A fixture that cannot be read is the test's mistake, and the
        // trial app has nothing else to draw.
        guard let fixture = try? Fixture(contentsOf: URL(fileURLWithPath: path)) else {
            fatalError("A fixture the trial app was given could not be read")
        }
        let clock = FixtureClock(startingAt: fixture.now.date, counting: SystemClock())
        let book = requestBookFile(CommandLine.arguments, fixturePath: path, drawing: UUID())
        let home = DiskFacts().homeFolder()
        guard trialAsksTouchID(CommandLine.arguments) else {
            return TrialShell(fixture: fixture, clock: clock, recordingInto: book, homeFolder: home)
        }
        return TrialShell(
            fixture: fixture, clock: clock, presence: TouchPresence(), recordingInto: book,
            homeFolder: home)
    }
}

/// Sets the trial app's window to a size, in points, keeping its top left
/// corner where it is. Like a drag of the window's corner, it stops at the
/// window's least size, so the menu's size below it shows that the least
/// size holds.
@MainActor private func resizeWindow(width: Int, height: Int) {
    guard let window = NSApp.keyWindow ?? NSApp.windows.first(where: \.isVisible) else { return }
    let least = window.contentMinSize
    let content = NSRect(
        x: 0, y: 0, width: max(CGFloat(width), least.width),
        height: max(CGFloat(height), least.height))
    var frame = window.frameRect(forContentRect: content)
    frame.origin = NSPoint(x: window.frame.minX, y: window.frame.maxY - frame.height)
    window.setFrame(frame, display: true)
}
