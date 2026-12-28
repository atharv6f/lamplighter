// The canvas's switch: a small track with a knob that sits right when on. It
// is a style for SwiftUI's own toggle, so VoiceOver hears a switch with its
// label and its state. It is drawn on a button, so Tab reaches it and Space
// turns it, as with the Mac's own switch.

import SwiftUI

/// Draws a toggle as the canvas's switch.
public struct CanvasSwitchStyle: ToggleStyle {
    /// The switch alone; its label is for VoiceOver only, as the canvas
    /// writes the row's words beside it.
    public func makeBody(configuration: Configuration) -> some View {
        let knob = configuration.isOn ? Palette.onStrong : Palette.white
        return Button {
            configuration.isOn.toggle()
        } label: {
            Capsule()
                .fill(configuration.isOn ? Palette.teal : Palette.soft)
                .frame(width: 44, height: 26)
                .overlay(alignment: configuration.isOn ? .trailing : .leading) {
                    Circle().fill(knob).frame(width: 20, height: 20).padding(3)
                }
                .contentShape(Capsule())
        }
        .buttonStyle(SwitchPressStyle())
        .accessibilityRepresentation {
            Toggle(isOn: configuration.$isOn) { configuration.label }
        }
    }
}

/// Draws the switch's own look and nothing round it: the knob's move is how a
/// switch answers a press.
private struct SwitchPressStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
    }
}

extension ToggleStyle where Self == CanvasSwitchStyle {
    /// The canvas's switch on the page's white.
    public static var canvasSwitch: Self { CanvasSwitchStyle() }
}
