// The sheet that downloads a model to this Mac: one field that searches
// Hugging Face or takes a link to a model there, and what it found. With
// nothing typed it lists a few models that fit this Mac. Under it, the Mac's
// own file panel, for a model file the owner has already.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import UniformTypeIdentifiers
import Words

/// "Add a model".
struct ModelSheet: View {
    let presses: ModelAddPresses
    let context: ScreenContext
    let started: () -> Void
    let added: () -> Void
    let close: () -> Void

    var body: some View {
        PageSheet(ModelAddWords.title, cancel: ModelAddWords.cancel, action: close) {
            ModelSearch(
                presses: presses, context: context, started: started, added: added)
        }
    }
}

/// The field and what it found. The set-up draws it on a page of its own.
struct ModelSearch: View {
    @Bindable var presses: ModelAddPresses
    let context: ScreenContext
    /// A download started.
    let started: () -> Void
    /// A file the owner picked is among the models.
    let added: () -> Void
    @FocusState private var searching: Bool

    var body: some View {
        let loader = context.source.loader
        let params = ModelSearchParams(words: presses.asked)
        let state = modelAddState(
            loader.state(Calls.modelSearch, params),
            downloads: loader.state(Calls.modelDownloads, ModelDownloadsParams()),
            file: presses.fileStage(context.state), state: context.state,
            facts: context.source.store.facts)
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
            ownFile(state.file)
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
        .onDisappear {
            presses.download?.leave()
            Task { await presses.cancelFile() }
        }
    }

    @ViewBuilder private func ownFile(_ stage: ModelFileStage) -> some View {
        switch stage {
        case .leftOut: EmptyView()
        case .ready: chooseFile
        case .adding:
            HStack(spacing: Space.blocks) {
                Phrase(ModelAddWords.adding, .note)
                TextLink(ModelAddWords.cancel) { Task { await presses.cancelFile() } }
            }
        case .failed(.words(let words)):
            Outcome(.fail, words)
            chooseFile
        case .failed(.message(let message)):
            RecordTextView(message, role: .note)
            chooseFile
        }
    }

    private var chooseFile: some View {
        TextLink(ModelAddWords.chooseFile) {
            pickModelFile { path in
                Task { if await presses.add(file: path) { added() } }
            }
        }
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

/// The Mac's own file panel, for one model file.
@MainActor private func pickModelFile(_ picked: @escaping @MainActor (String) -> Void) {
    let panel = NSOpenPanel()
    panel.canChooseDirectories = false
    panel.allowsMultipleSelection = false
    // Every type may be picked where macOS knows none by that name.
    panel.allowedContentTypes = UTType(filenameExtension: "gguf").map { [$0] } ?? []
    panel.begin { response in
        guard response == .OK, let url = panel.url else { return }
        picked(url.path(percentEncoded: false))
    }
}
