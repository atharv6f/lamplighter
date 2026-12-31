// The page of standing instructions: the owner's own words, which the model
// reads in every chat and job, in a box, with "Save" while they differ from
// what is saved.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of standing instructions.
struct SetInstructionsPage: View {
    let context: ScreenContext
    @State private var presses: SetInstructionsPresses
    /// What the owner typed. Nil until they change something, so what is
    /// saved shows as it comes.
    @State private var typed: SetInstructionsTyped?

    /// The route's view line.
    static let line = ViewLine(route: .settingsInstructions) { _, _, context in
        AnyView(SetInstructionsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(initialValue: SetInstructionsPresses(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        PlacePage(
            SetInstructionsWords.title, width: .settings,
            back: { SettingsBack(page: .instructions, navigation: context.navigation) }
        ) {
            switch setInstructionsState(
                loader.state(Calls.instructionsGet, InstructionsGetParams()),
                state: context.state, facts: context.source.store.facts)
            {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task {
                        await loader.tryAgain(Calls.instructionsGet, InstructionsGetParams())
                    }
                }
            case .shown(let text, let draftHash, let save):
                box(saved: text, save: save)
                if typed?.replacesOthers(saved: text) == true {
                    Phrase(SetInstructionsWords.changedElsewhere, .note)
                }
                if save.drawn {
                    ActButton(
                        SetInstructionsWords.save, kind: .ink,
                        state: presses.saving?.state.button ?? .ready
                    ) { Task { await send(draftHash) } }
                    .disabled(!save.sends || typed == nil || typed?.text == text)
                }
                if case .disabled(let off) = save {
                    Phrase(off.controlsOffWords, .note)
                }
                if let control = presses.saving {
                    SettingsActAfter(
                        control: control, zone: context.zone,
                        confirm: { await control.pressConfirming() })
                }
            }
        }
        .holdingRead(Calls.instructionsGet, InstructionsGetParams(), in: loader)
        .onDisappear { presses.saving?.leave() }
    }

    private func box(saved: String, save: MaySend) -> some View {
        TextEditor(
            text: Binding(
                get: { typed?.text ?? saved },
                set: { typed = SetInstructionsTyped($0, after: typed, saved: saved) })
        )
        .textAreaLook(lines: 8)
        .overlay(alignment: .topLeading) {
            if (typed?.text ?? saved).isEmpty {
                Phrase(SetInstructionsWords.example, .note)
                    .padding(.vertical, Space.blocks)
                    .padding(.horizontal, Space.inCard)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
        .accessibilityLabel(Text(verbatim: SetInstructionsWords.title.text))
        .disabled(!save.sends || presses.saving?.state == .sending)
    }

    /// Sends what was typed. Once it is saved the box shows what is saved
    /// again, so another change made elsewhere shows too.
    private func send(_ draftHash: Hash) async {
        guard let sent = typed?.text else { return }
        let loader = context.source.loader
        await presses.save(sent, draftHash: draftHash) {
            loader.state(Calls.instructionsGet, InstructionsGetParams()).answer?.draftHash
                == draftHash
        }
        if presses.saving?.state == .done, typed?.text == sent { typed = nil }
    }
}
