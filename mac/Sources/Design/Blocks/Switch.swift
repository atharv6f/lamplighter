// The canvas's switch: a small track with a knob that sits right when on. It
// is a style for SwiftUI's own toggle, so VoiceOver hears a switch with its
// label and its state. It is drawn on a button, so Tab reaches it and Space
// turns it, as with the Mac's own switch.

import SwiftUI

/// Draws a toggle as the canvas's switch.
public struct CanvasSwitchStyle: ToggleStyle {
    let onNight: Bool

    /// The track's colour, and the knob's.
    private func colours(on: Bool) -> (track: Color, knob: Color) {
        switch (on, onNight) {
        case (true, false): (Palette.teal, Palette.white)
        case (true, true): (Palette.ntext, Palette.night)
        case (false, _): (Palette.soft, Palette.white)
        }
    }

    /// The switch alone; its label is for VoiceOver only, as the canvas
    /// writes the row's words beside it.
    public func makeBody(configuration: Configuration) -> some View {
        let look = colours(on: configuration.isOn)
        return Button {
            configuration.isOn.toggle()
        } label: {
            Capsule()
                .fill(look.track)
                .frame(width: 44, height: 26)
                .overlay(alignment: configuration.isOn ? .trailing : .leading) {
                    Circle().fill(look.knob).frame(width: 20, height: 20).padding(3)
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
    public static var canvasSwitch: Self { CanvasSwitchStyle(onNight: false) }
    /// The canvas's switch on the dark ground.
    public static var canvasSwitchOnNight: Self { CanvasSwitchStyle(onNight: true) }
}
