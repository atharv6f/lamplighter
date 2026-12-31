// An earlier version of an artifact in the place of the newest: a line that
// says so with what can be done about it, and its page. It is only looked at:
// nothing can be typed, moved or pressed into it that would be saved.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// An earlier version of an artifact, in the place of the newest.
struct EarlierVersionView: View {
    let versions: EarlierVersions
    let earlier: EarlierVersions.Shown
    let context: ScreenContext
    @State private var slides = SlidesShown()

    var body: some View {
        let loader = context.source.loader
        VStack(spacing: 0) {
            bar.zIndex(1)
            TabRow(tabs: earlier.tabs, show: earlier.tabs.show)
            content.id(ObjectIdentifier(earlier.tabs.open))
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .overlay { SumsBeingWorkedOut(isOn: worksOut) }
        }
        .holdingRead(Calls.artifactVersions, versions.read, in: loader)
        .holdingRead(Calls.artifactGet, earlier.tabs.open.read, in: loader)
        .task(id: ReadOfTab(earlier.tabs.open)) { await earlier.tabs.open.follow() }
        .onChange(of: earlier.goingBack?.state) { _, state in
            // However it was done: at once, or after "Try again".
            guard let state else { return }
            Task { await versions.came(to: state) }
        }
    }

    private var bar: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            FoldingBar {
                Phrase(
                    VersionWords.from(
                        earlier.version.at.date, now: context.now(), in: context.zone),
                    .chatDetailText
                )
                .lineLimit(1)
                buttons
            }
            if let goingBack = earlier.goingBack {
                PageActAfter(control: goingBack, zone: context.zone, pressAgain: nil)
                if goingBack.state == .ended(.notSent) {
                    Phrase(ActWords.notRunning, .chatDetailText)
                }
            }
        }
        .padding(.vertical, Space.related)
        .padding(.leading, Space.parts)
        .padding(.trailing, Space.cards)
        .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
    }

    private var buttons: some View {
        HStack(spacing: Space.inCard) {
            if let html = slidesText { SlidesHead(html: html, shown: slides) }
            Button(VersionWords.backToLatest.text, action: versions.showNewest)
                .buttonStyle(.canvas(.line, height: .small))
            if let goingBack = earlier.goingBack {
                ActButton(
                    VersionWords.use, kind: .ink, height: .small,
                    state: goingBack.state == .sending || versions.isComingBack ? .sending : .ready
                ) {
                    Task { await versions.useShown() }
                }
                .disabled(!goingBack.state.isAtAnEnd || versions.isComingBack)
            }
        }
        .fixedSize()
    }

    /// Whether the sums of this version, or of the one put back, are on their way.
    private var worksOut: Bool {
        if case .shown(let shown) = earlier.tabs.open.state, shown.type == .sheet {
            return versions.isComingBack
        }
        return earlier.tabs.open.isWorkingOut
    }

    /// The text of the page, when the artifact is slides.
    private var slidesText: String? {
        guard case .shown(let shown) = earlier.tabs.open.state, shown.type == .slides else {
            return nil
        }
        return ArtifactPages.text(of: shown).map { PageFonts.added(to: $0, look: shown.look) }
    }

    @ViewBuilder private var content: some View {
        switch earlier.tabs.open.state {
        case .reading: Color.clear
        case .gone: Phrase(ArtifactWords.gone, .chatDetailText)
        case .couldNotRead:
            VStack(spacing: Space.related) {
                Phrase(ArtifactWords.couldNotRead, .chatDetailText)
                TextLink(ReadWords.tryAgain, icon: .tryAgain) {
                    Task { await earlier.tabs.open.tryAgain() }
                }
            }
        case .shown(let shown): page(of: shown)
        }
    }

    /// With no act runner, no page of it can save.
    @ViewBuilder private func page(of shown: ShownArtifact) -> some View {
        let loader = context.source.loader
        if shown.type == .sheet {
            ScriptedPageView(
                shown: shown, onPage: SheetOnPage(shown, loader: loader, acts: nil) {})
        } else if shown.type == .whiteboard {
            BoardView(shown: shown, board: BoardOnPage(shown, acts: nil) { nil })
        } else if slidesText != nil {
            ScriptedPageView(
                shown: shown, onPage: SlidesOnPage(shown, acts: nil) { nil },
                beside: slides.scripts, appears: { slides.begin(in: $0, of: shown.tab) })
        } else if let html = ArtifactPages.text(of: shown) {
            if shown.type == .page {
                EarlierPageView(artifact: shown, loader: loader, zone: context.zone)
            } else {
                WalledPageView(
                    html: PageFonts.added(to: html, look: shown.look),
                    page: WalledPage(
                        scripts: shown.type == .document ? [CodeCopyScript.script()] : []))
            }
        } else {
            Phrase(ArtifactWords.cannotShowYet, .chatDetailText)
        }
    }
}

/// An earlier version of a page a model wrote. It works, and saves nothing.
private struct EarlierPageView: View {
    let artifact: ShownArtifact
    let zone: DrawingZone
    @State private var shown: ShownPage

    init(artifact: ShownArtifact, loader: ReadLoader, zone: DrawingZone) {
        self.zone = zone
        self.artifact = artifact
        _shown = State(initialValue: ShownPage(loader: loader, acts: nil))
    }

    var body: some View {
        Group {
            if let page = shown.page {
                WalledPageView(html: page.html, page: page.walled)
                    .overlay { NoRowsView(rows: page.rows, zone: zone) }
            } else {
                Color.clear
            }
        }
        .task { await shown.show(artifact) }
    }
}
