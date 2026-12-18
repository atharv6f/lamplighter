// The window sizes the trial app offers in its menu: the ones the deep UI
// test looks at every screen in, from the least size the window may have to
// a large display's. Each one says why it is there.

/// One window size, in points, with why it is tested.
public struct TrialWindowSize: Sendable, Equatable {
    /// The width, in points.
    public let width: Int
    /// The height, in points.
    public let height: Int
    /// Why this size is tested, as the menu shows it.
    public let reason: String

    /// The menu's words for it, such as "1000 × 640: the least size".
    public var title: String { "\(width) × \(height): \(reason)" }
}

/// The sizes, smallest first. "1100 × 500" is below the least height on
/// purpose: the window must refuse it.
public let trialWindowSizes: [TrialWindowSize] = [
    TrialWindowSize(width: 1100, height: 500, reason: "shorter than the least size"),
    TrialWindowSize(width: 1000, height: 640, reason: "the least size"),
    TrialWindowSize(width: 1024, height: 665, reason: "a 14 inch screen at Larger Text"),
    TrialWindowSize(width: 1280, height: 800, reason: "a common laptop window"),
    TrialWindowSize(width: 1440, height: 900, reason: "the design's size"),
    TrialWindowSize(width: 1512, height: 880, reason: "a 14 inch screen, zoomed"),
    TrialWindowSize(width: 1800, height: 1100, reason: "a 14 inch screen at More Space"),
    TrialWindowSize(width: 2560, height: 1400, reason: "a large display, zoomed"),
]
