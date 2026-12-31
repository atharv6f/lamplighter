// A small square with an icon in it, at the left of a row or of a page's
// title: an account in a colour of its own, and what a tool does in grey.
// The words beside it say the same, so VoiceOver leaves it out.

import SwiftUI

/// The colours a tile is drawn in.
public enum TileTint: Sendable, CaseIterable {
    /// Grey, for anything that is not an account.
    case plain
    /// The app's own colour, for what Lamplighter made or changed.
    case own
    case mail, calendar, page, messages

    /// The ground and the mark. Not private, so the contrast test reads the
    /// colours the tile draws.
    var colours: (ground: Color, mark: Color) {
        switch self {
        case .plain: (Palette.fill, Palette.ink2)
        case .own: (Palette.ownTile, Palette.teal)
        case .mail: (Palette.mailTile, Palette.mailMark)
        case .calendar: (Palette.calendarTile, Palette.calendarMark)
        case .page: (Palette.hover, Palette.ink)
        case .messages: (Palette.messagesTile, Palette.messagesMark)
        }
    }
}

/// How big a tile is.
public enum TileSize: CGFloat, Sendable, CaseIterable {
    /// At the left of a row.
    case row = 36
    /// Beside a page's title.
    case title = 48

    var icon: IconSize {
        switch self {
        case .row: .size18
        case .title: .size24
        }
    }
}

/// An icon in its square.
public struct Tile: View {
    let icon: Icon
    let tint: TileTint
    let size: TileSize

    /// The tile, grey and as big as a row's unless told.
    public init(_ icon: Icon, _ tint: TileTint = .plain, size: TileSize = .row) {
        self.icon = icon
        self.tint = tint
        self.size = size
    }

    /// The square, with the icon in its middle.
    public var body: some View {
        IconView(icon, size: size.icon)
            .foregroundStyle(tint.colours.mark)
            .frame(width: size.rawValue, height: size.rawValue)
            .background(
                RoundedRectangle(cornerRadius: Radius.control).fill(tint.colours.ground)
            )
            .accessibilityHidden(true)
    }
}
