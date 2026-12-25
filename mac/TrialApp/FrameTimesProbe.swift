// The probe behind the trial app's window that measures its frames, started
// by `--frame-times` and a file: the view's display link tells each frame
// shown, and the intervals are written to the file each second and when the
// app quits, so a measuring test that ends the app still finds them.

import AppKit
import QuartzCore
import SwiftUI
import TestKit

/// Measures the frames of the window it is drawn in.
struct FrameTimesProbe: NSViewRepresentable {
    let file: URL

    func makeNSView(context: Context) -> FrameTimesView {
        FrameTimesView(file: file)
    }

    func updateNSView(_ view: FrameTimesView, context: Context) {}
}

/// The view whose display link follows the window's frames.
final class FrameTimesView: NSView {
    private let file: URL
    private var times = FrameTimes()
    private var link: CADisplayLink?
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
        guard window != nil, link == nil else { return }
        // The common modes include the one a scroll is tracked in, when the
        // default mode's timers and links wait.
        let link = displayLink(target: self, selector: #selector(frameShown(_:)))
        link.add(to: .main, forMode: .common)
        self.link = link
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

    @objc private func frameShown(_ link: CADisplayLink) {
        times.frameShown(at: link.timestamp)
    }

    private func write() {
        do {
            try Data(times.text.utf8).write(to: file, options: .atomic)
            // Throwaway: the wheel's turns with room beside the frames.
            try Data("\(WheelTurnerView.turnsWithRoom)".utf8).write(
                to: file.appendingPathExtension("moved"), options: .atomic)
        } catch {
            // Only a measuring test names the file, and a measure with no
            // file is that test's mistake.
            fatalError("The frame times could not be written to the file of --frame-times")
        }
    }
}
