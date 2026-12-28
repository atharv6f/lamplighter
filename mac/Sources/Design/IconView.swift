// Draws one of the app's icons, an SF Symbol, in the colour of the text
// around it. Its size is the square it sits in, as the canvas gave its own
// icons; the symbol is drawn at the type size that fills that square the way
// the canvas's drawings did, and centred in it, so rows keep their line.

import SwiftUI

/// An icon's size, in points: the square it sits in.
public enum IconSize: CGFloat, Sendable, CaseIterable {
    case size12 = 12
    case size13 = 13
    case size14 = 14
    case size15 = 15
    case size16 = 16
    case size17 = 17
    /// In the tile of a row's account.
    case size18 = 18
    /// In the tile beside a page's title.
    case size24 = 24
    /// The fingerprint the set-up asks for.
    case size64 = 64
}

/// One of the app's icons, in the current foreground style. It is a mark
/// beside words, so the accessibility tree leaves it out.
public struct IconView: View {
    let icon: Icon
    let size: IconSize

    /// An icon at a size, 16 points unless another is given.
    public init(_ icon: Icon, size: IconSize = .size16) {
        self.icon = icon
        self.size = size
    }

    /// The symbol, in its square.
    public var body: some View {
        Image(systemName: icon.symbol)
            .font(.system(size: size.rawValue * Self.symbolToSquare))
            .frame(width: size.rawValue, height: size.rawValue)
            .accessibilityHidden(true)
    }

    /// The type size of a symbol for each point of its square. The canvas
    /// drew its icons across 12 of a square's 16 points; a symbol at 13
    /// points spans about as much.
    static let symbolToSquare: CGFloat = 13 / 16
}
