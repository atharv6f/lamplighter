// The app's icons: each has something to draw, no two are the same, so two
// acts never look alike, and the app's own light up on the page that is open.

import AppKit
import SwiftUI
import Testing

@testable import Design

@MainActor @Test func everyIconHasSomethingToDraw() {
    for icon in Icon.allCases {
        switch icon.drawing {
        case .symbol(let name):
            #expect(
                NSImage(systemSymbolName: name, accessibilityDescription: nil) != nil,
                "\(icon) names \(name)")
        case .own(let name):
            #expect(OwnDrawing.named["\(name)-lines"] != nil, "\(icon) names \(name)")
            #expect(OwnDrawing.named["\(name)-lit"] != nil, "\(icon) names \(name)")
        }
    }
}

@Test func noTwoIconsShareADrawing() {
    let drawings = Icon.allCases.map(\.drawing)
    #expect(Set(drawings).count == drawings.count)
}

@MainActor @Test func oneOfTheAppsOwnIconsLightsUpOnItsOpenPage() throws {
    for icon in Icon.allCases {
        guard case .own = icon.drawing else { continue }
        let open = try pixels(of: IconView(icon, size: .size24, isLit: true))
        let closed = try pixels(of: IconView(icon, size: .size24))
        #expect(open.contains(where: isAmber), "\(icon)")
        #expect(!closed.contains(where: isAmber), "\(icon)")
        #expect(closed.contains { $0.alphaComponent > 0.9 }, "\(icon) has lines")
    }
}

/// Every pixel of a view, drawn in black at two pixels to a point.
@MainActor func pixels(of view: some View) throws -> [NSColor] {
    let renderer = ImageRenderer(content: view.foregroundStyle(.black))
    renderer.scale = 2
    let drawn = NSBitmapImageRep(cgImage: try #require(renderer.cgImage))
    return (0..<drawn.pixelsHigh).flatMap { y in
        (0..<drawn.pixelsWide).compactMap { x in
            drawn.colorAt(x: x, y: y)?.usingColorSpace(.sRGB)
        }
    }
}

func isAmber(_ colour: NSColor) -> Bool {
    colour.alphaComponent > 0.9 && colour.redComponent > 0.8 && colour.blueComponent < 0.45
}
