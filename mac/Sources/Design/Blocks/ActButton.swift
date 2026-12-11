// The button for an act: a canvas button that also shows that its act is on
// its way. The canvas draws only the button at rest, so the design adds the
// sending look. While an act is not at an end the control takes no second
// press, so the sending button is off, with the working dot before its words.
// What a press does next, and the lines after a refusal or a lost answer, are
// the screen's, from the act's state in the app's core.

import SwiftUI
import Words

/// Where the button's act is.
public enum ActButtonState: Sendable {
    /// Nothing is on its way: a press starts the act.
    case ready
    /// The act is on its way: the button takes no press.
    case sending
}

/// The button for an act.
public struct ActButton: View {
    let words: AppWords
    let kind: ButtonKind
    let height: ButtonHeight
    let state: ActButtonState
    let action: () -> Void

    /// The button: its words, its look, where its act is, and what a press
    /// does.
    public init(
        _ words: AppWords, kind: ButtonKind, height: ButtonHeight = .regular,
        state: ActButtonState, action: @escaping () -> Void
    ) {
        self.words = words
        self.kind = kind
        self.height = height
        self.state = state
        self.action = action
    }

    /// The canvas's button, with the working dot while the act is sent.
    public var body: some View {
        Button(action: action) {
            if state == .sending {
                Dot(.work, size: .size7).accessibilityHidden(true)
            }
            Text(verbatim: words.text)
        }
        .buttonStyle(.canvas(kind, height: height))
        .disabled(state == .sending)
    }
}
