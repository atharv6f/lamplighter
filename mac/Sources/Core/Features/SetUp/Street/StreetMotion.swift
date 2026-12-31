// How the street moves, as numbers for each moment since a step came on the
// screen: the man walks in, lifts his pole, the lamp catches, and the windows
// light. With motion reduced only the last of these moments is drawn.

import Foundation

/// The street at one moment.
public struct StreetMotion: Sendable, Equatable {
    /// How far to the left of his place the man still is.
    public let manAway: Double
    /// How far his front leg swings from straight down, in degrees. The other
    /// one swings the other way.
    public let legSwing: Double
    /// How far his pole leans, in degrees.
    public let poleLean: Double
    /// How bright the glow round the lamp is, from 0 to 1.
    public let glow: Double
    /// How far the glass of the lamp and its light on the ground have come,
    /// from 0 to 1.
    public let warmth: Double
    /// How far the lit windows have come, from 0 to 1.
    public let windows: Double

    /// The street once nothing moves any more.
    public static let still = StreetMotion(
        manAway: 0, legSwing: 0, poleLean: -2, glow: 1, warmth: 1, windows: 1)
}

/// When the parts of the scene happen, in seconds from the start.
private enum Cue {
    static let walkEnds = 2.0
    static let poleLifts = 1.9
    static let lampCatches = 2.4
    static let windowsLight = 3.2
}

extension StreetMotion {
    /// When nothing moves any more, in seconds from the start.
    public static let ends = 4.0
    /// Where a step begins whose man is there already: he lifts his pole and
    /// the lamp catches.
    public static let manIsThere = 2.2
    /// When the words of the welcome come up, once its lamp has caught.
    public static let wordsRise = 2.7

    /// The street this many seconds after the scene began.
    public init(at seconds: Double) {
        let walked = eased(share(seconds, from: 0, lasting: Cue.walkEnds))
        manAway = 260 * (1 - walked)
        legSwing = seconds < Cue.walkEnds ? 24 * cos(seconds / 0.25 * .pi) : 0
        let lifted = eased(share(seconds, from: Cue.poleLifts, lasting: 0.5))
        poleLean = 18 - 20 * lifted
        glow = flicker(share(seconds, from: Cue.lampCatches, lasting: 0.9))
        warmth = eased(share(seconds, from: Cue.lampCatches, lasting: 0.8))
        windows = eased(share(seconds, from: Cue.windowsLight, lasting: 0.8))
    }

    /// How far the cat's tail leans at this moment, in degrees: from one side
    /// to the other and back, without end.
    public static func tailLean(at seconds: Double) -> Double {
        1 - 15 * cos(seconds / 2.2 * .pi)
    }
}

/// How much of a part has passed, from 0 to 1.
private func share(_ seconds: Double, from start: Double, lasting: Double) -> Double {
    min(max((seconds - start) / lasting, 0), 1)
}

/// A start and an end that are slower than the middle.
private func eased(_ share: Double) -> Double {
    share * share * (3 - 2 * share)
}

/// A flame that catches, nearly goes out, and catches again.
private func flicker(_ share: Double) -> Double {
    let turns: [(at: Double, glow: Double)] = [
        (0, 0), (0.18, 0.9), (0.30, 0.25), (0.48, 1), (0.60, 0.6), (1, 1),
    ]
    guard let next = turns.firstIndex(where: { $0.at >= share }), next > 0 else {
        return turns[0].glow
    }
    let (before, after) = (turns[next - 1], turns[next])
    let passed = (share - before.at) / (after.at - before.at)
    return before.glow + (after.glow - before.glow) * passed
}
