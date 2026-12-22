// A step opened under its line in a chat: what it was given or changed, what
// came back, how long it took and why it was blocked. A long text shows
// its first lines, and hidden characters are left out and counted, with a
// press that shows each.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// An opened step.
struct OpenedStepView: View {
    let step: ItemId
    let place: StepPlace

    var body: some View {
        StepRecord(step: step, place: place) { answer in
            let client = place.context.source.client
            OpenedStepContent(
                opened: openedStep(answer), files: place.context.source.imageFiles
            ) {
                await chatWholeText($0, client: client)
            } openRecord: {
                place.openRecord(of: step)
            }
        }
    }
}

/// What the model wrote before a step, opened.
struct OpenedThoughtView: View {
    let step: ItemId
    let place: StepPlace

    var body: some View {
        StepRecord(step: step, place: place) { answer in
            if let words = answer.modelWords {
                MarkedTextView(
                    words, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
            } else {
                Phrase(WorkWords.noThought, .chatQuiet)
            }
        }
    }
}

/// A step's record under its line. It holds the read while it is open.
private struct StepRecord<Content: View>: View {
    let step: ItemId
    let place: StepPlace
    @ViewBuilder let content: (RunStepReturns) -> Content

    var body: some View {
        let loader = place.context.source.loader
        let params = RunStepParams(session: place.session, step: step)
        VStack(alignment: .leading, spacing: Space.related) {
            switch loader.state(Calls.runStep, params) {
            case .notAsked, .loading:
                EmptyView()
            case .failed:
                Phrase(ReadWords.couldNotRead, .chatDetailText)
                TextLink(ReadWords.tryAgain, icon: .tryAgain) {
                    Task { await loader.tryAgain(Calls.runStep, params) }
                }
            case .loaded(let answer):
                content(answer)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.top, Space.inControl)
        .padding(.bottom, Space.blocks)
        .holdingRead(Calls.runStep, params, in: loader)
    }
}

/// What an opened step says.
struct OpenedStepContent: View {
    let opened: OpenedStep
    let files: ImageFiles
    /// Reads the whole of a text that was sent cut, or nil when it cannot.
    let readWhole: @MainActor (MarkedText) async -> MarkedText?
    let openRecord: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ForEach(Array(opened.given.enumerated()), id: \.offset) { _, given in
                VStack(alignment: .leading, spacing: Space.inControl) {
                    RecordTextView(given.name, role: .chatQuiet)
                    OpenedTextView(saved: given.value, readWhole: readWhole)
                }
            }
            if !opened.edit.isEmpty { OpenedEditView(edit: opened.edit) }
            if !opened.images.isEmpty {
                MessageImages(
                    images: opened.images, box: CGSize(width: 640, height: 360), files: files)
            }
            if let result = opened.result { OpenedTextView(saved: result, readWhole: readWhole) }
            if opened.failed { Phrase(ChatWords.toolFailed, .chatQuiet) }
            VStack(alignment: .leading, spacing: Space.inControl) {
                if let took = opened.took { Phrase(took, .chatQuiet) }
                if let blocked = opened.blocked {
                    MarkedTextView(blocked, role: .chatQuiet, outsideLabel: ShellWords.fromOutside)
                }
                TextLink(ChatWords.fullRecord, action: openRecord)
            }
        }
    }
}

/// A saved text in a box: its first lines, without its hidden characters.
private struct OpenedTextView: View {
    let saved: MarkedText
    let readWhole: @MainActor (MarkedText) async -> MarkedText?
    /// The whole text, once the owner asked for the rest of a cut one.
    @State private var whole: MarkedText?
    @State private var showsAll = false
    @State private var showsHidden = false

    var body: some View {
        let shown = openedText(whole ?? saved, all: showsAll, withHidden: showsHidden)
        VStack(alignment: .leading, spacing: Space.related) {
            if MarkedTextView.isOwnersOrAgents(saved.source) {
                CodeBox { text(shown.text) }
            } else {
                // It draws the box for outside text itself.
                text(shown.text)
            }
            if let words = shown.showAll { TextLink(words) { Task { await showAll() } } }
            if shown.hidden > 0 {
                HStack(spacing: Space.related) {
                    Phrase(ChatWords.hiddenLeftOut(shown.hidden), .chatQuiet)
                    TextLink(showsHidden ? ChatWords.leaveHiddenOut : ChatWords.showHidden) {
                        showsHidden.toggle()
                    }
                }
            }
        }
    }

    private func text(_ text: MarkedText) -> some View {
        MarkedTextView(text, role: .chatCode, outsideLabel: ShellWords.fromOutside)
    }

    private func showAll() async {
        if saved.cut, whole == nil { whole = await readWhole(saved) }
        showsAll = true
    }
}

/// An edit's lines, the first of them until all are asked for.
private struct OpenedEditView: View {
    let edit: [DiffLine]
    @State private var showsAll = false

    var body: some View {
        let shown = openedEdit(edit, all: showsAll)
        CodeBox { DiffLinesView(lines: shown.lines) }
        if let words = shown.showAll { TextLink(words) { showsAll = true } }
    }
}
