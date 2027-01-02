// Draws one of the app's icons in the colour of the text around it. Its size
// is the square it sits in, and either family is drawn so that it fills that
// square about as much as the other, so rows keep their line.

import AppKit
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
}

/// One of the app's icons, in the current foreground style. It is a mark
/// beside words, so the accessibility tree leaves it out.
public struct IconView: View {
    let icon: Icon
    let size: IconSize
    let isLit: Bool

    /// An icon at a size, 16 points unless another is given, and whether its
    /// page is open. Only the app's own icons have a part that lights up.
    public init(_ icon: Icon, size: IconSize = .size16, isLit: Bool = false) {
        self.icon = icon
        self.size = size
        self.isLit = isLit
    }

    /// The icon, in its square.
    public var body: some View {
        drawn
            .frame(width: size.rawValue, height: size.rawValue)
            .accessibilityHidden(true)
    }

    @ViewBuilder private var drawn: some View {
        switch icon.drawing {
        case .symbol(let name):
            Image(systemName: name).font(.system(size: size.rawValue * Self.symbolToSquare))
        case .own(let name):
            let side = size.rawValue * Self.ownToSquare
            ZStack {
                if isLit {
                    OwnDrawing("\(name)-lit", side: side).foregroundStyle(Palette.light)
                } else {
                    OwnDrawing("\(name)-lit", side: side).opacity(Self.unlit)
                }
                OwnDrawing("\(name)-lines", side: side)
            }
        }
    }

    /// The type size of a symbol for each point of its square. The canvas
    /// drew its icons across 12 of a square's 16 points; a symbol at 13
    /// points spans about as much.
    static let symbolToSquare: CGFloat = 13 / 16

    /// How wide one of the app's own drawings is for each point of its
    /// square. It leaves about a seventh of its width empty at each side, so
    /// it reaches a little past the square with nothing but that.
    static let ownToSquare: CGFloat = 18 / 16

    /// How much of the icon's colour the part that can light up has until
    /// then.
    static let unlit = 0.14
}

/// One of the app's own drawings, in the current foreground style.
struct OwnDrawing: View {
    let name: String
    let side: CGFloat

    init(_ name: String, side: CGFloat) {
        self.name = name
        self.side = side
    }

    var body: some View {
        Image(nsImage: Self.named[name] ?? NSImage())
            .renderingMode(.template)
            .resizable()
            .frame(width: side, height: side)
    }

    /// Every drawing the app carries, by its file's name. They are read once,
    /// since a row is drawn again at each change.
    static let named: [String: NSImage] = {
        let files = Bundle.module.paths(forResourcesOfType: "svg", inDirectory: "Icons")
        let drawings = files.compactMap { file in
            NSImage(contentsOfFile: file).map { drawing in
                (URL(filePath: file).deletingPathExtension().lastPathComponent, drawing)
            }
        }
        return Dictionary(uniqueKeysWithValues: drawings)
    }()
}
