// The window's handler for opening an address, which throws every address
// away. A text the app did not write may hold a link SwiftUI would make
// pressable; with this handler a press on it opens nothing. What the app does
// open outside itself goes through the opener alone.

import SwiftUI

/// The handler for opening an address inside the window.
enum DeadLinks {
    /// Throws every address away.
    @MainActor static let handler = OpenURLAction { _ in .discarded }
}

extension View {
    /// Throws away every address a view inside this one asks to open.
    func deadLinks() -> some View {
        environment(\.openURL, DeadLinks.handler)
    }
}
