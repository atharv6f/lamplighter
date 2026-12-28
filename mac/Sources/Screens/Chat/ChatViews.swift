// The chat area's view lines: the view of each of its route lines, and of
// each of its part lines.

import SwiftUI

/// The chat area's view lines.
enum ChatViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = ChatView.lines + [ArtifactPage.line]
    /// The views of its part lines.
    @MainActor static let parts = [
        privateSwitch, privateModel, planInUse, privateCard, modelWait, homePrivate,
        homeModel, modelMenu, modelCard, detailsMenu,
    ]
}
