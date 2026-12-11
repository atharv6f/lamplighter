// Draws one of the canvas's icons. The canvas draws each on a 16-point square
// with a line 1.5 points wide, round at its ends and corners, in the colour of
// the text around it. A smaller or larger icon is that square scaled, line
// and all.

import SwiftUI

/// An icon's size, in points. The canvas draws its icons at these six.
public enum IconSize: CGFloat, Sendable, CaseIterable {
    case size12 = 12
    case size13 = 13
    case size14 = 14
    case size15 = 15
    case size16 = 16
    case size17 = 17
}

/// One of the canvas's icons, in the current foreground style. It is a mark
/// beside words, so the accessibility tree leaves it out.
public struct IconView: View {
    let icon: Icon
    let size: IconSize

    /// An icon at a size, 16 points unless another is given.
    public init(_ icon: Icon, size: IconSize = .size16) {
        self.icon = icon
        self.size = size
    }

    /// The icon, scaled from its square.
    public var body: some View {
        let scale = size.rawValue / 16
        let toSize = CGAffineTransform(scaleX: scale, y: scale)
        ZStack {
            icon.fills.applying(toSize).fill(.foreground)
            icon.lines.applying(toSize)
                .stroke(
                    .foreground,
                    style: StrokeStyle(lineWidth: 1.5 * scale, lineCap: .round, lineJoin: .round))
        }
        .frame(width: size.rawValue, height: size.rawValue)
        .accessibilityHidden(true)
    }
}
