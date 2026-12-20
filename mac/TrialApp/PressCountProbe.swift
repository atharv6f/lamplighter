// The probe behind the trial app's window that counts its presses, started
// by `--press-count` and a file: every click and every key that moves or
// answers in the app is kept with its time, and the presses are written to
// the file each second and when the app quits.

import AppKit
import SwiftUI
import TestKit

/// Counts the presses the app takes while it runs.
struct PressCountProbe: NSViewRepresentable {
    let file: URL

    func makeNSView(context: Context) -> PressCountView {
        PressCountView(file: file)
    }

    func updateNSView(_ view: PressCountView, context: Context) {}
}

/// The view that watches the app's own events.
final class PressCountView: NSView {
    private let file: URL
    private var count = PressCount()
    private var watching: Any?
    private var writer: Timer?
    private var quitting: (any NSObjectProtocol)?

    init(file: URL) {
        self.file = file
        super.init(frame: .zero)
    }

    required init?(coder: NSCoder) {
        nil
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard window != nil, watching == nil else { return }
        // A local watch sees the app's own events only, never another
        // app's, and passes each on unchanged.
        watching = NSEvent.addLocalMonitorForEvents(
            matching: [.leftMouseDown, .rightMouseDown, .keyDown]
        ) { [weak self] event in
            MainActor.assumeIsolated { self?.took(event) }
            return event
        }
        let writer = Timer(timeInterval: 1, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.write() }
        }
        RunLoop.main.add(writer, forMode: .common)
        self.writer = writer
        quitting = NotificationCenter.default.addObserver(
            forName: NSApplication.willTerminateNotification, object: nil, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated { self?.write() }
        }
    }

    private func took(_ event: NSEvent) {
        let now = Date().timeIntervalSince1970
        if event.type == .keyDown {
            let held = event.modifierFlags.intersection([.command, .control])
            guard keyIsAPress(code: event.keyCode, withCommandOrControl: !held.isEmpty) else {
                return
            }
            count.pressed(.key, at: now)
        } else {
            count.pressed(.click, at: now)
        }
    }

    private func write() {
        do {
            try Data(count.text.utf8).write(to: file, options: .atomic)
        } catch {
            // Only a counting session names the file, and a count with no
            // file is that session's mistake.
            fatalError("The presses could not be written to the file of --press-count")
        }
    }
}
