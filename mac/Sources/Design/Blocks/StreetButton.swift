// The buttons of the set-up and of the tour, larger than a page's: the one
// thing to press in the lamps' light, and the others in the ground's dark.

import SwiftUI

/// The kinds of button there.
public enum StreetButtonKind: Sendable {
    /// The one thing to press.
    case main
    /// Any other, on the street.
    case other
    /// Any other, inside what the man says: words with no ground.
    case plain
}

/// Draws a button of the set-up.
public struct StreetButtonStyle: ButtonStyle {
    let kind: StreetButtonKind
    @Environment(\.isEnabled) private var isEnabled

    /// The look of a kind.
    public init(_ kind: StreetButtonKind) {
        self.kind = kind
    }

    /// The button's words on its ground.
    public func makeBody(configuration: Configuration) -> some View {
        StreetButtonFace(held: configuration.isPressed) {
            configuration.label
                .textStyle(.streetButton)
                .fixedSize()
                .foregroundStyle(words)
                .padding(.horizontal, side)
                .frame(minHeight: kind == .plain ? 54 : 58)
                .background(shape.fill(ground))
        }
        .contentShape(shape)
        .opacity(PressShade.labelOpacity(enabled: isEnabled))
    }

    private var shape: RoundedRectangle { RoundedRectangle(cornerRadius: StreetSpace.button) }

    private var side: CGFloat {
        switch kind {
        case .main: StreetSpace.inMainButton
        case .other: StreetSpace.inButton
        case .plain: Space.inCard
        }
    }

    /// The words' and the ground's colours. Not private, so the contrast test
    /// reads the colours the button draws.
    var words: Color {
        switch kind {
        case .main: StreetPalette.onLight
        case .other: StreetPalette.speech
        case .plain: StreetPalette.ink
        }
    }

    var ground: Color {
        switch kind {
        case .main: StreetPalette.light
        case .other: StreetPalette.ground
        case .plain: StreetPalette.speech
        }
    }
}

/// A button's face, a little darker while the pointer is over it.
private struct StreetButtonFace<Face: View>: View {
    let held: Bool
    @ViewBuilder let face: Face
    @Environment(\.isEnabled) private var isEnabled
    @State private var hovering = false

    var body: some View {
        face
            .brightness(
                isEnabled ? -PressShade.opacity(hovering: hovering, held: held) : 0
            )
            .onHover { hovering = $0 }
    }
}

extension ButtonStyle where Self == StreetButtonStyle {
    /// A button of the set-up, of a kind.
    public static func street(_ kind: StreetButtonKind) -> Self {
        StreetButtonStyle(kind)
    }
}
