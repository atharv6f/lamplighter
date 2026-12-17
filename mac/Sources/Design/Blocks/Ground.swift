// Which ground a block stands on. The app is on the page's white, the menu
// bar's panel included; a private chat is on the dark ground, and the canvas
// draws its chat parts there in the night colours. The page sets this once,
// and every block in it reads it, so no block takes a switch for it.

import SwiftUI

/// The ground under a block.
public enum Ground: Sendable {
    /// The page's white.
    case day
    /// The dark ground of a private chat.
    case night
}

extension EnvironmentValues {
    /// The ground the blocks here stand on.
    @Entry public var ground: Ground = .day
}
