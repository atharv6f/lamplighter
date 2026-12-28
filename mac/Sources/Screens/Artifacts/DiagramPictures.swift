// Pictures of a document's diagrams, for its Word file. Word draws a diagram
// from shapes, and programs that can't read those show the picture.

import AppKit
import Core

/// Takes pictures of a document's diagrams.
enum DiagramPictures {
    /// The diagrams' places as the service takes them, with a picture of each.
    /// Many pictures may not fit in one answer. Then they are less sharp, or
    /// left out, and the shapes go alone.
    @MainActor static func measured(_ shown: ShownArtifact, within limit: Duration) async -> String?
    {
        guard let placed = await DocumentDiagram.placed(in: shown, within: limit) else {
            return nil
        }
        let drawn = await drawn(placed)
        for dots in [2.0, 1] {
            let pictures = drawn.compactMapValues { BoardFiles.picture(of: $0, dots: dots) }
            if let text = placed.text(pictures: pictures), PageLayoutDesk.fits(text) {
                return text
            }
        }
        return placed.text(pictures: [:])
    }

    /// Each diagram as a PDF, by its part. One page shows them all.
    @MainActor private static func drawn(_ placed: PlacedDiagrams) async -> [String: Data] {
        let places = placed.places
        let page = WalledPage()
        defer { page.close() }
        guard let width = places.map(\.width).max(),
            await BoardFiles.height(of: placed.page, width: width.rounded(.up), in: page) != nil
        else { return [:] }
        var drawn: [String: Data] = [:]
        for place in places {
            drawn[place.part] = await BoardFiles.pdf(
                of: page,
                CGRect(x: 0, y: place.top, width: place.width, height: place.height))
        }
        return drawn
    }
}
