// The parts one area plugs into a page another area draws, or into the side
// menu: the view of each part line, in the file of the area that owns the
// part, and the host a page puts where it has room for parts of one kind.

import Core
import SwiftUI

/// The view of a part line.
struct PartViewLine {
    /// The part line it draws.
    let line: PartLine
    /// Draws it.
    let draw: @MainActor (ScreenContext) -> AnyView
}

/// Where a page has room for parts of one kind. It draws, in the order of
/// their view lines, each part of that kind the gate plugged in.
struct PartsHost: View {
    let kind: PartKind
    let plugged: [PartLine]
    let context: ScreenContext

    var body: some View {
        let drawn = Self.drawn(kind, plugged: plugged, views: context.partViews)
        ForEach(drawn.indices, id: \.self) { index in
            drawn[index].draw(context)
        }
    }

    /// The view lines of the parts of the kind that were plugged in. A part
    /// line with no view in this build is left out, as an unplugged part is.
    static func drawn(_ kind: PartKind, plugged: [PartLine], views: [PartViewLine])
        -> [PartViewLine]
    {
        views.filter { $0.line.kind == kind && plugged.contains($0.line) }
    }
}

extension RouteLines {
    /// The side menu's parts the service lists the capability of. The side
    /// menu is on every page, so its parts are plugged in whatever route
    /// their line names.
    func sideMenuParts(offered: Set<String>) -> [PartLine] {
        parts.filter { [.sideChats, .sideFolders].contains($0.kind) && offered.contains($0.needs) }
    }
}
