// The field a fact is changed in, in the fact's place under "Change".

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The field under "Change": the fact as it should be. The new fact is
/// about the same thing as the old one, and kept on this Mac if that was.
struct MemoryCorrectionForm: View {
    let acts: MemoryFactActs
    /// What the page does once the new fact is saved.
    let saved: (MemoryId) -> Void

    init(acts: MemoryFactActs, saved: @escaping (MemoryId) -> Void) {
        self.acts = acts
        self.saved = saved
    }

    var body: some View {
        // The form is a constant of the page's presses; its text is what
        // the field binds.
        @Bindable var correcting = acts.correcting
        VStack(alignment: .leading, spacing: Space.inCard) {
            MemoryFactField(words: MemoryWords.correctionField, text: $correcting.text)
            MemoryFormButtons(
                correcting: acts.correcting,
                save: { Task { await tell(acts.saveCorrection()) } },
                tryAgain: { Task { await tell(acts.tryCorrectionAgain()) } })
        }
        // Escape does what Cancel does, as it does in a Mac form.
        .onExitCommand { acts.correcting.cancel() }
        .comesClearOfTheFoot()
    }

    private func tell(_ fact: MemoryId?) {
        if let fact { saved(fact) }
    }
}

/// The field the owner types the fact in. It takes the keyboard when it
/// opens: the press that opened it was to type.
private struct MemoryFactField: View {
    let words: AppWords
    @Binding var text: String
    @FocusState private var typing: Bool

    var body: some View {
        TextField(text: $text, prompt: Text(verbatim: "")) {
            Text(verbatim: words.text)
        }
        .focused($typing)
        // Open with the window, the field is its first focus.
        .defaultFocus($typing, true)
        .takesTheKeyboard($typing)
        // A plain field on the Mac does not take its name from the label
        // view; VoiceOver and the UI test find it by this one.
        .accessibilityLabel(Text(verbatim: words.text))
        .fieldLook()
    }
}

/// The form's save and "Cancel", and the lines after its act.
private struct MemoryFormButtons: View {
    let correcting: MemoryCorrecting
    let save: () -> Void
    let tryAgain: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: Space.blocks) {
                // With no answer yet, a press would go nowhere: the lines
                // under the buttons offer to try the same act again.
                ActButton(
                    MemoryWords.save, kind: .ink,
                    state: memoryActIsOnItsWay(correcting.control?.state) ? .sending : .ready,
                    action: save
                )
                .disabled(!correcting.hasChange || !(correcting.control?.state.isAtAnEnd ?? true))
                Button {
                    correcting.cancel()
                } label: {
                    Text(verbatim: MemoryWords.cancel.text)
                }
                .buttonStyle(.canvas(.line))
            }
            if let control = correcting.control,
                let after = actAfter(
                    control.state, canTryAgain: control.canTryAgain,
                    proofNotPossible: control.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) {
                    offer in
                    switch offer {
                    case .pressAgain: save()
                    case .tryAgain: tryAgain()
                    case .seeWhatWasSaved: control.seeWhatWasSaved()
                    case .openWorkingChat: break
                    }
                }
                .comesClearOfTheFoot()
            }
        }
    }
}
