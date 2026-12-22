// The status area's view lines: the view of each of its route lines, and of
// each of its part lines.

import SwiftUI

/// The status area's view lines.
enum StatusViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [
        StatusPage.line, NoticesPage.line, KeepHerePage.line,
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
