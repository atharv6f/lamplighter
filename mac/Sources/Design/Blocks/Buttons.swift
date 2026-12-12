// The canvas's buttons. A button is drawn in one of four kinds, at the full
// height or the small one. A button that cannot be pressed is drawn in the
// canvas's "off" look, whatever its kind, so the look and the state cannot
// disagree.

import SwiftUI

/// The canvas's kinds of button.
public enum ButtonKind: Sendable {
    /// The one thing to do on a page: white words on ink.
    case ink
    /// Anything else: ink words in a thin border.
    case line
    /// On the dark ground.
    case night
    /// The one thing to do on the dark ground.
    case nightInk
}

/// The canvas's two heights of button.
public enum ButtonHeight: Sendable {
    /// 38 points: a page's own buttons.
    case regular
    /// 34 points: a button inside a row or a card.
    case small
}

/// Draws a button as the canvas does.
public struct CanvasButtonStyle: ButtonStyle {
    let kind: ButtonKind
    let height: ButtonHeight
    @Environment(\.isEnabled) private var isEnabled

    /// The look of a kind at a height.
    public init(_ kind: ButtonKind, height: ButtonHeight = .regular) {
        self.kind = kind
        self.height = height
    }

    /// The button's label in its kind's colours.
    public func makeBody(configuration: Configuration) -> some View {
        let colours =
            isEnabled
            ? kindColours : (words: Palette.ink3, ground: Palette.fill, border: Palette.fill)
        return HStack(spacing: 8) { configuration.label }
            .textStyle(.ui(.size14, .medium, line: .line20))
            .fixedSize()
            .foregroundStyle(colours.words)
            .padding(.vertical, height == .regular ? 8 : 6)
            .padding(.horizontal, height == .regular ? 16 : 14)
            .frame(minHeight: height == .regular ? 38 : 34)
            .background(
                RoundedRectangle(cornerRadius: Radius.r10).fill(colours.ground)
            )
            .overlay(
                RoundedRectangle(cornerRadius: Radius.r10).strokeBorder(colours.border)
            )
            .contentShape(RoundedRectangle(cornerRadius: Radius.r10))
    }

    /// The words', the ground's and the border's colours of each kind. Not
    /// private, so the contrast test reads the colours the button draws.
    var kindColours: (words: Color, ground: Color, border: Color) {
        switch kind {
        case .ink: (Palette.white, Palette.ink, Palette.ink)
        case .line: (Palette.ink, Palette.bg, Palette.line)
        case .night: (Palette.ntext, Palette.night2, Palette.nline)
        case .nightInk: (Palette.night, Palette.ntext, Palette.ntext)
        }
    }
}

extension ButtonStyle where Self == CanvasButtonStyle {
    /// A button of the canvas, of a kind and at a height.
    public static func canvas(_ kind: ButtonKind, height: ButtonHeight = .regular) -> Self {
        CanvasButtonStyle(kind, height: height)
    }
}
