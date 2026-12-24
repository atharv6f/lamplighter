// How a control that is not a canvas button shows it can be pressed: a row,
// a card or a link answers the pointer while it is over it and while it is
// held down, as Mac controls do. A row or a card takes a light shade over
// its whole shape and the pointing hand; a link takes a line under its words
// and the pointing hand; a mark, such as an icon button, takes the shade
// only, as a button keeps the arrow. A control that cannot be pressed shows
// none of it, and its label is drawn at half strength, as the Mac's plain
// button draws one. While the keyboard is on the control, as Tab puts it
// there with Keyboard navigation on, the Mac's focus ring goes round it: a
// hand trial found SwiftUI drew none round these controls.

import SwiftUI

/// What a pressable control is, for how it answers the pointer.
public enum PressLook: Sendable, Equatable {
    /// A row that opens something, with the canvas's small corners.
    case row
    /// A card, or a row with larger corners, that opens something.
    case card(radius: CGFloat)
    /// Words that do something when pressed.
    case link
    /// A small control drawn as a mark, with its corners' radius.
    case mark(radius: CGFloat)
}

/// How much of the ink a shade over a control holds.
enum PressShade {
    /// While the pointer is over the control.
    static let hover = 0.04
    /// While the control is held down.
    static let held = 0.08

    /// The shade at a moment: held wins over hover.
    static func opacity(hovering: Bool, held: Bool) -> Double {
        held ? Self.held : hovering ? hover : 0
    }

    /// How strongly the label is drawn: at half strength when the control
    /// cannot be pressed, as the Mac's plain button draws it.
    static func labelOpacity(enabled: Bool) -> Double {
        enabled ? 1 : 0.5
    }
}

/// The style of a pressable control that is not a canvas button.
public struct PressStyle: ButtonStyle {
    let look: PressLook

    /// The style of a control of this look.
    public init(_ look: PressLook) {
        self.look = look
    }

    /// The label, answering the pointer.
    public func makeBody(configuration: Configuration) -> some View {
        PressAnswer(look: look, held: configuration.isPressed) { configuration.label }
    }
}

extension ButtonStyle where Self == PressStyle {
    /// A pressable row, card, link or mark that answers the pointer.
    public static func press(_ look: PressLook) -> Self {
        PressStyle(look)
    }
}

/// The label with the hover and the held look of its kind.
private struct PressAnswer<Label: View>: View {
    let look: PressLook
    let held: Bool
    let label: Label
    @Environment(\.isEnabled) private var isEnabled
    @Environment(\.isFocused) private var isFocused
    @State private var hovering = false

    init(look: PressLook, held: Bool, @ViewBuilder label: () -> Label) {
        self.look = look
        self.held = held
        self.label = label()
    }

    var body: some View {
        answer
            .opacity(PressShade.labelOpacity(enabled: isEnabled))
            .overlay(
                RoundedRectangle(cornerRadius: ringRadius)
                    .strokeBorder(Palette.focusRing, lineWidth: 3)
                    .padding(-3)
                    .opacity(isFocused ? 0 : 0)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            )
    }

    /// The focus ring's corners, which follow the control's own, 3 points
    /// out.
    private var ringRadius: CGFloat {
        switch look {
        case .row, .link: Radius.small + 3
        case .card(let radius), .mark(let radius): radius + 3
        }
    }

    /// The label answering the pointer in the way of its look.
    @ViewBuilder private var answer: some View {
        let over = isEnabled && hovering
        let down = isEnabled && held
        switch look {
        case .row:
            shaded(radius: Radius.small, over: over, down: down)
                .pointerStyle(isEnabled ? .link : nil)
        case .card(let radius):
            shaded(radius: radius, over: over, down: down)
                .pointerStyle(isEnabled ? .link : nil)
        case .mark(let radius):
            shaded(radius: radius, over: over, down: down)
        case .link:
            label
                .underline(over)
                .opacity(down ? 0.6 : 1)
                .onHover { hovering = $0 }
                .pointerStyle(isEnabled ? .link : nil)
        }
    }

    /// The label under a shade of ink, in its own shape, which the pointer
    /// passes through.
    private func shaded(radius: CGFloat, over: Bool, down: Bool) -> some View {
        label
            .overlay(
                RoundedRectangle(cornerRadius: radius)
                    .fill(Palette.ink.opacity(PressShade.opacity(hovering: over, held: down)))
                    .allowsHitTesting(false)
            )
            .onHover { hovering = $0 }
    }
}
