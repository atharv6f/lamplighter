// The switch of "Pause everything", as the status page and the menu bar's
// panel both draw it.

import Core
import Design
import SwiftUI
import Words

/// The switch alone. It shows what the status says, so a press that did not
/// go through leaves it as it was.
struct PauseToggle: View {
    let shown: PauseShown
    let pauseSwitch: PauseSwitch

    var body: some View {
        Toggle(
            isOn: Binding(
                get: { shown.on }, set: { on in Task { await pauseSwitch.flipped(to: on) } })
        ) {
            Text(verbatim: PauseWords.title.text)
        }
        .toggleStyle(.canvasSwitch)
        .labelsHidden()
        .disabled(!shown.press.sends || !pauseSwitch.takesPress)
    }
}
