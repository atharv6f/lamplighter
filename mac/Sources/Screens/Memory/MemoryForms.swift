// The two fields in place the memory pages open: adding a fact on the
// memory page, and correcting one on its own page. The canvas draws the
// controls and no form, so each is built from the canvas's settings rows,
// fields and buttons.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The form under "Add a fact": the fact, what it is about, and whether
/// only private chats see it.
struct MemoryAddForm: View {
    @Bindable var adding: MemoryAdding
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            SettingsGroup {
                // The field is the card's row itself. Set as a settings row's
                // title, a click on it did not give it the keyboard on the
                // Mac, so what the owner typed went to the field used before.
                MemoryFactField(words: MemoryWords.factField, text: $adding.text)
                SettingsRow {
                    Phrase(MemoryWords.kindLabel, .itemTitle)
                } control: {
                    HStack(spacing: Space.related) {
                        ForEach(MemoryType.known, id: \.self) { kind in
                            MemoryKindChoice(kind: kind, chosen: $adding.kind)
                        }
                    }
                }
                if context.source.loader.drawsPrivate(isOn: adding.isPrivate) {
                    SettingsRow {
                        Phrase(MemoryWords.onlyPrivate, .itemTitle)
                    } control: {
                        RowPrivateSwitch(
                            name: MemoryWords.onlyPrivate, isOn: $adding.isPrivate,
                            context: context)
                    }
                }
            }
            MemoryFormButtons(
                adding: adding, saveWords: MemoryWords.add,
                save: { Task { await adding.add() } },
                tryAgain: { Task { await adding.tryAgain() } })
        }
    }
}

/// The field under "Correct it": the fact as it should be. The new fact is
/// about the same thing as the old one, and as private.
struct MemoryCorrectionForm: View {
    let acts: MemoryFactActs

    var body: some View {
        // The form is a constant of the page's presses; its text is what
        // the field binds.
        @Bindable var correcting = acts.correcting
        VStack(alignment: .leading, spacing: Space.inCard) {
            MemoryFactField(words: MemoryWords.correctionField, text: $correcting.text)
            MemoryFormButtons(
                adding: acts.correcting, saveWords: MemoryWords.save,
                save: { Task { await acts.saveCorrection() } },
                tryAgain: { Task { await acts.tryCorrectionAgain() } })
        }
    }
}

/// The field the owner types a fact in. It takes the keyboard when it
/// opens: the press that opened it was to type a fact.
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
        .task { await askForTheKeyboard() }
        // A plain field on the Mac does not take its name from the label
        // view; VoiceOver and the UI test find it by this one.
        .accessibilityLabel(Text(verbatim: words.text))
        .fieldLook()
        .emptyWords(MemoryWords.factPrompt, isEmpty: text.isEmpty)
    }

    /// Opened by a press, the field asks for the keyboard for a short while,
    /// until it has it. Asked for once as it appeared, the keyboard stayed
    /// where it was on the Mac the UI test runs on: the window gives it only
    /// to a field it already holds, and the field may not be there yet.
    private func askForTheKeyboard() async {
        for _ in 0..<20 where !typing {
            typing = true
            // Cancelled, the field has left the window.
            do { try await Task.sleep(for: .milliseconds(50)) } catch { return }
        }
    }
}

/// One choice of what a fact is about: ink when it is the one chosen.
private struct MemoryKindChoice: View {
    let kind: MemoryType
    @Binding var chosen: MemoryType

    var body: some View {
        // Every value the form offers has words; one this app does not know
        // is never offered, since the choices are its own list.
        if case .words(let words) = MemoryWords.memoryType.shown(kind) {
            Button {
                chosen = kind
            } label: {
                Text(verbatim: words.text)
            }
            .buttonStyle(.canvas(chosen == kind ? .ink : .line, height: .small))
            .accessibilityAddTraits(chosen == kind ? .isSelected : [])
        }
    }
}

/// The form's save and "Cancel", and the lines after its act.
private struct MemoryFormButtons: View {
    let adding: MemoryAdding
    let saveWords: AppWords
    let save: () -> Void
    let tryAgain: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: Space.blocks) {
                // With no answer yet, a press would go nowhere: the lines
                // under the buttons offer to try the same act again.
                ActButton(
                    saveWords, kind: .ink,
                    state: memoryActIsOnItsWay(adding.control?.state) ? .sending : .ready,
                    action: save
                )
                .disabled(!adding.hasFact || !(adding.control?.state.isAtAnEnd ?? true))
                Button {
                    adding.cancel()
                } label: {
                    Text(verbatim: MemoryWords.cancel.text)
                }
                .buttonStyle(.canvas(.line))
            }
            if let control = adding.control,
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
            }
        }
    }
}
