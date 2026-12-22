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
                    OpenedTextView(text: StepText(exact: given.value), readWhole: readWhole)
                }
            }
            if !opened.edit.isEmpty { OpenedEditView(edit: opened.edit) }
            if !opened.images.isEmpty {
                MessageImages(
                    images: opened.images, box: CGSize(width: 640, height: 360), files: files)
            }
            if !opened.sites.isEmpty { FoundSitesView(sites: opened.sites) }
            if let result = opened.result { OpenedTextView(text: result, readWhole: readWhole) }
            if opened.failed { Phrase(ChatWords.toolFailed, .chatQuiet) }
            if let blocked = opened.blocked {
                MarkedTextView(blocked, role: .chatQuiet, outsideLabel: ShellWords.fromOutside)
            }
            HStack(spacing: Space.blocks) {
                if let took = opened.took { Phrase(took, .chatQuiet) }
                ChatLink(ChatWords.fullRecord, role: .chatRunLink, action: openRecord)
            }
        }
    }
}

/// A text in a box: its first lines, without its hidden characters.
private struct OpenedTextView: View {
    let text: StepText
    let readWhole: @MainActor (MarkedText) async -> MarkedText?
    /// The whole text, once the owner asked for the rest of a cut one.
    @State private var whole: StepText?
    @State private var showsAll = false
    @State private var showsHidden = false

    var body: some View {
        let shown = openedText(whole ?? text, all: showsAll, withHidden: showsHidden)
        VStack(alignment: .leading, spacing: Space.related) {
            if text.isPage {
                WebBox(from: ChatWords.fromTheWeb) {
                    // As it was saved, it is no longer only words.
                    MarkedTextView(
                        inBox: shown.text, role: showsHidden ? .chatCode : .chatPageWords)
                }
            } else if MarkedTextView.isOwnersOrAgents(text.saved.source) {
                CodeBox { exact(shown.text) }
            } else {
                // It draws the box for outside text itself.
                exact(shown.text)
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

    private func exact(_ text: MarkedText) -> some View {
        MarkedTextView(text, role: .chatCode, outsideLabel: ShellWords.fromOutside)
    }

    private func showAll() async {
        if text.saved.cut, whole == nil, let read = await readWhole(text.saved) {
            // A whole page takes long enough to read for its words to hold
            // the window up.
            let start = text
            whole = await Task.detached { start.ofWhole(read) }.value
        }
        showsAll = true
    }
}

/// The sites a search found. Their titles are the pages' own words, so they
/// stand in the box for what the web gave.
private struct FoundSitesView: View {
    let sites: [FoundSite]

    var body: some View {
        WebBox(from: ChatWords.fromTheWeb) {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(sites.enumerated()), id: \.offset) { _, site in
                    FoundSiteRow(site: site)
                }
            }
        }
    }
}

/// One site: its title, then its host. A press shows the card a reply's link
/// shows, with the whole address.
private struct FoundSiteRow: View {
    let site: FoundSite
    @State private var showsCard = false
    @Environment(\.webPageOpener) private var opener

    var body: some View {
        Button {
            showsCard = true
        } label: {
            HStack(spacing: Space.related) {
                RecordTextView(site.title, role: .chatStep).truncationMode(.tail)
                Spacer(minLength: 0)
                RecordTextView(RecordText(site.address.host, look: .host), role: .chatQuiet)
                    .layoutPriority(1)
            }
            .lineLimit(1)
            .frame(minHeight: StepLayout.lineHeight)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .popover(isPresented: $showsCard, arrowEdge: .bottom) {
            LinkCard(host: site.address.host, address: site.address.text, opener: opener) {
                showsCard = false
            }
        }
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
