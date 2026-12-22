// Which ground a block stands on: the page's white, which every page of the
// app has, or a dark one. The page sets this once, and every block in it
// reads it, so no block takes a switch for it.

import SwiftUI

/// The ground under a block.
public enum Ground: Sendable {
    /// The page's white.
    case day
    /// A dark ground, with light text.
    case night
}

extension EnvironmentValues {
    /// The ground the blocks here stand on.
    @Entry public var ground: Ground = .day
}
