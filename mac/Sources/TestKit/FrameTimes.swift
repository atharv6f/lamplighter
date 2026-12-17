// The intervals between the trial app's displayed frames, for the measure of
// how smoothly a long chat scrolls on the owner's Mac: kept while the app runs
// and written as milliseconds, one per line.

import Foundation

/// The file named by `--frame-times` in the trial app's arguments, or nil
/// when the app is not measuring its frames.
public func frameTimesFile(_ arguments: [String]) -> String? {
    guard let at = arguments.firstIndex(of: "--frame-times"), arguments.indices.contains(at + 1)
    else { return nil }
    return arguments[at + 1]
}

/// The intervals between frames, from the time each was displayed.
public struct FrameTimes: Sendable, Equatable {
    private var lastFrame: Double?
    /// Each interval, in milliseconds, in order.
    public private(set) var intervals: [Double] = []

    /// No frame yet.
    public init() {}

    /// A frame was displayed at this time, in seconds on any one clock.
    public mutating func frameShown(at seconds: Double) {
        if let lastFrame {
            intervals.append((seconds - lastFrame) * 1000)
        }
        lastFrame = seconds
    }

    /// The file's text: one interval a line, in milliseconds with three
    /// decimals, and a point whatever the Mac's language.
    public var text: String {
        intervals.map { String(format: "%.3f\n", $0) }.joined()
    }
}
