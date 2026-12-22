// The sheet that downloads a model to this Mac: one field that searches
// Hugging Face or takes a link to a model there, and what it found. With
// nothing typed it lists a few models that fit this Mac.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Add a model".
struct ModelSheet: View {
    let presses: ModelAddPresses
    let context: ScreenContext
    let started: () -> Void
    let close: () -> Void

    var body: some View {
        PageSheet(ModelAddWords.title, cancel: ModelAddWords.cancel, action: close) {
            ModelSearch(presses: presses, context: context, started: started)
        }
    }
}

/// The field and what it found. The set-up draws it on a page of its own.
struct ModelSearch: View {
    @Bindable var presses: ModelAddPresses
    let context: ScreenContext
    /// A download started.
    let started: () -> Void
    @FocusState private var searching: Bool

    var body: some View {
        let loader = context.source.loader
        let params = ModelSearchParams(words: presses.asked)
        let state = modelAddState(
            loader.state(Calls.modelSearch, params),
            downloads: loader.state(Calls.modelDownloads, ModelDownloadsParams()),
            state: context.state, facts: context.source.store.facts)
        VStack(alignment: .leading, spacing: Space.blocks) {
            TextField(text: $presses.typed, prompt: Text(verbatim: "")) {
                Text(verbatim: ModelAddWords.search.text)
            }
            .accessibilityLabel(Text(verbatim: ModelAddWords.search.text))
            .fieldLook()
            .emptyWords(ModelAddWords.search, isEmpty: presses.typed.isEmpty)
            .focused($searching)
            found(state) {
                Task { await loader.tryAgain(Calls.modelSearch, params) }
            }
            if let control = presses.download {
                SettingsActAfter(
                    control: control, zone: context.zone,
                    confirm: {
                        await control.pressConfirming()
                        if control.state == .done { started() }
                    })
            }
        }
        .holdingRead(Calls.modelSearch, params, in: loader)
        .task { searching = true }
        .task(id: presses.typed) {
            // The words go to Hugging Face, so only once typing stops.
            guard (try? await Task.sleep(for: .milliseconds(400))) != nil else { return }
            presses.stoppedTyping()
        }
        .onDisappear { presses.download?.leave() }
    }

    @ViewBuilder private func found(_ state: ModelAddState, tryAgain: @escaping () -> Void)
        -> some View
    {
        switch state.found {
        case .looking:
            Phrase(ModelAddWords.looking, .note)
        case .couldNotLook:
            HStack(spacing: Space.blocks) {
                Phrase(ModelAddWords.couldNotLook, .note)
                TextLink(ModelAddWords.tryAgain, icon: .tryAgain, action: tryAgain)
            }
        case .listed(let rows) where rows.isEmpty:
            Phrase(ModelAddWords.nothing, .note)
        case .listed(let rows):
            ScrollView {
                SettingsCard {
                    ForEach(rows.indices, id: \.self) { index in
                        row(rows[index], mayDownload: state.mayDownload)
                    }
                }
            }
            .frame(height: min(CGFloat(rows.count) * Self.rowHeight, Self.tallest))
        }
    }

    private func row(_ model: ModelAddRow, mayDownload: Bool) -> some View {
        HStack(spacing: Space.inCard) {
            RecordTextView(model.name, role: .itemTitle)
                .lineLimit(1)
                .frame(maxWidth: .infinity, alignment: .leading)
            Phrase(model.why ?? model.size, .said)
            if model.why == nil {
                Button(ModelAddWords.download.text) {
                    Task { if await presses.get(model) { started() } }
                }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(!mayDownload || presses.download?.state == .sending)
            }
        }
        .frame(height: Self.rowHeight - Space.inCard * 2)
    }

    /// One row with the card's space above and below it.
    private static let rowHeight: CGFloat = 66
    private static let tallest: CGFloat = 396
}
