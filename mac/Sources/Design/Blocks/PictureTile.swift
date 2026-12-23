// A company's own picture where a tile goes: GitHub's mark, which the app
// carries, or the icon of an app on the owner's Mac. The words beside it say
// the same, so VoiceOver leaves it out.

import AppKit
import SwiftUI

/// GitHub's mark in a tile's square, as GitHub draws it: black, whole and
/// unchanged. The file is `mark-github-24.svg` of `@primer/octicons` 19.44.0.
public struct GitHubTile: View {
    static let mark = Bundle.module.path(
        forResource: "mark-github-24", ofType: "svg", inDirectory: "Logos"
    ).flatMap(NSImage.init(contentsOfFile:))

    let size: TileSize

    /// The mark, as big as a row's tile unless told.
    public init(size: TileSize = .row) {
        self.size = size
    }

    /// The square, with the mark in its middle.
    public var body: some View {
        Image(nsImage: Self.mark ?? NSImage())
            .resizable()
            .frame(width: size.rawValue * 2 / 3, height: size.rawValue * 2 / 3)
            .frame(width: size.rawValue, height: size.rawValue)
            .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.githubTile))
            .accessibilityHidden(true)
    }
}

/// The icon of an app on the owner's Mac, as big as a tile's square.
public struct AppIconTile: View {
    /// A Mac icon's square is 824 of the 1024 points its picture is wide.
    /// The rest is empty, and may reach past the tile.
    private static let pictureToSquare: CGFloat = 1024 / 824

    let icon: NSImage
    let size: TileSize

    /// The icon, as big as a row's tile unless told.
    public init(_ icon: NSImage, size: TileSize = .row) {
        self.icon = icon
        self.size = size
    }

    /// The icon, its own square where the tile's would be.
    public var body: some View {
        let side = size.rawValue * Self.pictureToSquare
        Image(nsImage: icon)
            .resizable()
            .interpolation(.high)
            .frame(width: side, height: side)
            .frame(width: size.rawValue, height: size.rawValue)
            .accessibilityHidden(true)
    }
}
