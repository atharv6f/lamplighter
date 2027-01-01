// The canvas's buttons. A button is drawn in one of seven kinds, at the full
// height or the small one. A button that cannot be pressed is drawn in the
// canvas's "off" look, whatever its kind, so the look and the state cannot
// disagree. A button that can be pressed takes a shade while the pointer is
// over it and a deeper one while it is held down, as Mac buttons do, and
// keeps the arrow pointer.

import SwiftUI

/// The canvas's kinds of button.
public enum ButtonKind: Sendable {
    /// The one thing to do on a page: white words on the app's colour.
    case ink
    /// Anything else: ink words in a thin border.
    case line
    /// The quiet way out beside another button, and an act on a card: words
    /// alone.
    case soft
    /// On the dark ground.
    case night
    /// The one thing to do on the dark ground.
    case nightInk
    /// Something that removes or ends what cannot be had back: fail-coloured
    /// words in a thin border.
    case remove
    /// The yes to such a thing, on the card that asks for it: white words on the
    /// colour of a failure.
    case delete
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
        let colours = isEnabled ? kindColours : offColours
        return CanvasButtonFace(shade: shade, held: configuration.isPressed) {
            face(configuration, colours)
        }
    }

    private func face(
        _ configuration: Configuration, _ colours: (words: Color, ground: Color, border: Color)
    ) -> some View {
        HStack(spacing: Space.related) { configuration.label }
            .textStyle(.body)
            .fixedSize()
            .foregroundStyle(colours.words)
            .padding(.vertical, height == .regular ? Space.related : Space.inControl)
            .padding(.horizontal, height == .regular ? Space.inCard : Space.blocks)
            .frame(minHeight: height == .regular ? 38 : 34)
            .background(
                RoundedRectangle(cornerRadius: Radius.control).fill(colours.ground)
            )
            .overlay(
                RoundedRectangle(cornerRadius: Radius.control).strokeBorder(colours.border)
            )
            .contentShape(RoundedRectangle(cornerRadius: Radius.control))
    }

    /// The "off" look. Words alone stay words alone.
    private var offColours: (words: Color, ground: Color, border: Color) {
        kind == .soft
            ? (Palette.ink3, .clear, .clear) : (Palette.ink3, Palette.fill, Palette.fill)
    }

    /// The words', the ground's and the border's colours of each kind. Not
    /// private, so the contrast test reads the colours the button draws.
    var kindColours: (words: Color, ground: Color, border: Color) {
        switch kind {
        case .ink: (Palette.white, Palette.teal, Palette.teal)
        case .line: (Palette.ink, Palette.sheet, Palette.line)
        case .soft: (Palette.ink2, .clear, .clear)
        case .night: (Palette.ntext, Palette.night2, Palette.nline)
        case .nightInk: (Palette.night, Palette.ntext, Palette.ntext)
        case .remove: (Palette.fail, Palette.sheet, Palette.failLine)
        case .delete: (Palette.white, Palette.fail, Palette.fail)
        }
    }

    /// The colour of the shade over the button: ink over a light ground,
    /// white over a dark one, so the shade shows on both.
    var shade: Color {
        switch kind {
        case .line, .soft, .nightInk, .remove: Palette.ink
        case .ink, .night, .delete: Palette.white
        }
    }
}

/// A canvas button's face under its shade, which follows the pointer.
private struct CanvasButtonFace<Face: View>: View {
    let shade: Color
    let held: Bool
    let face: Face
    @Environment(\.isEnabled) private var isEnabled
    @State private var hovering = false

    init(shade: Color, held: Bool, @ViewBuilder face: () -> Face) {
        self.shade = shade
        self.held = held
        self.face = face()
    }

    var body: some View {
        face
            .overlay(
                RoundedRectangle(cornerRadius: Radius.control)
                    .fill(
                        shade.opacity(
                            isEnabled
                                ? PressShade.opacity(hovering: hovering, held: held) * 2 : 0)
                    )
                    .allowsHitTesting(false)
            )
            .onHover { hovering = $0 }
    }
}

extension ButtonStyle where Self == CanvasButtonStyle {
    /// A button of the canvas, of a kind and at a height.
    public static func canvas(_ kind: ButtonKind, height: ButtonHeight = .regular) -> Self {
        CanvasButtonStyle(kind, height: height)
    }
}
