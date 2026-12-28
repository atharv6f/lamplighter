// The parts before the last give way when a window is narrow, so that the
// last is never cut off.

import SwiftUI
import Testing

@testable import Design

/// How wide each part was drawn.
@MainActor private final class Drawn {
    var first: CGFloat = 0
    var last: CGFloat = 0
}

/// The widths of a chat's column and an artifact beside it, both made up.
@MainActor private func widths(in room: CGFloat) -> [CGFloat] {
    let drawn = Drawn()
    let row = GivesWayRow {
        Color.clear.frame(minWidth: 200, maxWidth: 420)
            .onGeometryChange(for: CGFloat.self) {
                $0.size.width
            } action: {
                drawn.first = $0
            }
        Color.clear.frame(minWidth: 500, maxWidth: .infinity)
            .onGeometryChange(for: CGFloat.self) {
                $0.size.width
            } action: {
                drawn.last = $0
            }
    }
    let host = NSHostingView(rootView: row.frame(width: room, height: 100))
    host.frame = CGRect(x: 0, y: 0, width: room, height: 100)
    host.layoutSubtreeIfNeeded()
    return [drawn.first, drawn.last]
}

@MainActor
@Test(arguments: [
    // All there is room for.
    (CGFloat(1_200), [CGFloat(420), 780]),
    // The first gives way.
    (800, [300, 500]),
    // As narrow as both can be.
    (700, [200, 500]),
])
func theFirstPartGivesWaySoTheLastHasWhatItNeeds(room: CGFloat, wanted: [CGFloat]) {
    #expect(widths(in: room) == wanted)
}

@MainActor @Test func aRowIsNoNarrowerThanItsPartsCanBe() {
    let host = NSHostingView(
        rootView: GivesWayRow {
            Color.clear.frame(minWidth: 200, maxWidth: 420)
            Color.clear.frame(minWidth: 500, maxWidth: .infinity)
        })
    #expect(host.minimumWidth == 700)
}

extension NSHostingView {
    /// What a window with this in it can be made no narrower than.
    fileprivate var minimumWidth: CGFloat {
        sizingOptions = [.minSize]
        layoutSubtreeIfNeeded()
        return fittingSize.width
    }
}
