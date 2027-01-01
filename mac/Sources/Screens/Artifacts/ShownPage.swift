// A page a model wrote, in the app: the version on the screen, the newest one
// while it is tried out of sight, and the line that says what went wrong.

import Core
import Design
import LinkRecords
import Observation
import SwiftUI
import Words

/// A page while its artifact is open.
@MainActor @Observable final class ShownPage {
    /// The version on the screen.
    private(set) var page: LoadedPage?
    /// A newer version that doesn't work, which the one on the screen stands
    /// in for.
    private(set) var failing: LoadedPage?
    /// Whether the chat was asked to mend the version on the screen.
    private(set) var asked = false

    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let other: PageScript?
    @ObservationIgnored private let writes: (@MainActor (String) -> Void)?
    @ObservationIgnored private let proposes: Proposes?

    /// Asks the owner about what a version of the page in a tab proposes.
    typealias Proposes = @MainActor (SendPlace, String, PartId?, Int) async -> PageAnswer

    /// `beside` is another script of the app's own, for every version, `writes`
    /// puts words in the message box beside the page, and `proposes` asks the
    /// owner about what it would do in an account.
    init(
        loader: ReadLoader, acts: ActRunner?, beside other: PageScript? = nil,
        writes: (@MainActor (String) -> Void)? = nil, proposes: Proposes? = nil
    ) {
        self.writes = writes
        self.proposes = proposes
        self.loader = loader
        self.acts = acts
        self.other = other
    }

    /// Whether the version on the screen broke, and nobody was asked yet.
    var broke: Bool { !asked && page?.breaks.found.isEmpty == false }

    /// Shows a version. The first goes on the screen as it is. A later one is
    /// opened out of sight, and takes the place of the one before it only when
    /// nothing goes wrong in it.
    func show(_ shown: ShownArtifact) async {
        guard let html = ArtifactPages.text(of: shown) else { return }
        // A page of another tab doesn't stand in for this one.
        guard let now = page, now.tab == shown.tab else { return turn(to: load(html, shown)) }
        guard html != now.html else {
            // It was given another title, or went back to what is shown.
            failing = nil
            return
        }
        guard shown.version != failing?.version else { return }
        let next = load(html, shown)
        let size = now.walled.view?.frame.size ?? CGSize(width: 900, height: 800)
        let opened = await next.opensOutOfSight(size: size)
        // An even newer one is there by now, or the page was closed.
        guard !Task.isCancelled else { return next.walled.close() }
        // Without its rows no page can be told to work.
        if opened, next.breaks.found.isEmpty || next.rows.sheet.trouble != nil {
            return turn(to: next)
        }
        next.walled.close()
        failing = next
    }

    /// The owner wants to see the newest version all the same.
    func openNewest(of artifact: ArtifactId) {
        guard let failing else { return }
        turn(to: load(failing, of: artifact))
    }

    /// The page's rows can be read again. A page that stopped for want of them is
    /// begun anew.
    func openAgain(of artifact: ArtifactId) {
        guard let page else { return }
        turn(to: load(page, of: artifact))
    }

    /// The owner pressed "Fix it": the service is told what broke, and the
    /// chat is asked to mend it.
    func mend(_ artifact: ArtifactId, asking ask: @MainActor (AppWords) async -> Void) async {
        guard let page, let acts, !asked else { return }
        asked = true
        await page.breaks.tell(
            of: artifact, tab: page.tab, version: page.version, through: acts)
        await ask(MadePageWords.pleaseFix)
    }

    private func load(_ old: LoadedPage, of artifact: ArtifactId) -> LoadedPage {
        LoadedPage(
            old.html, of: artifact, tab: old.tab, version: old.version, in: old.sheet,
            loader: loader, acts: acts, beside: other, writes: writes,
            proposes: proposing(old.tab, old.version))
    }

    private func load(_ html: String, _ shown: ShownArtifact) -> LoadedPage {
        LoadedPage(
            html, of: shown.artifact.id, tab: shown.tab, version: shown.version,
            in: shown.rowsSheet, loader: loader, acts: acts, beside: other, writes: writes,
            proposes: proposing(shown.tab, shown.version))
    }

    private func proposing(_ tab: PartId?, _ version: Int) -> PageProposes? {
        guard let proposes else { return nil }
        return { place, form in await proposes(place, form, tab, version) }
    }

    private func turn(to next: LoadedPage) {
        page?.walled.close()
        page = next
        failing = nil
        asked = false
    }
}

/// A page beside its chat.
struct PageView: View {
    let artifact: ShownArtifact
    let shown: ShownPage
    /// Says something in the chat beside the page. Nil when nothing can be.
    let ask: (@MainActor (AppWords) async -> Void)?
    let comments: CommentedArtifact
    let context: ScreenContext

    var body: some View {
        VStack(spacing: 0) {
            if shown.page?.rows.sheet.trouble != nil {
                EmptyView()
            } else if shown.failing != nil {
                PageLine(MadePageWords.newestFails, MadePageWords.openNewest) {
                    shown.openNewest(of: artifact.artifact.id)
                }
            } else if shown.broke, let ask {
                PageLine(MadePageWords.broke, MadePageWords.fixIt) {
                    Task { await shown.mend(artifact.artifact.id, asking: ask) }
                }
            }
            if let page = shown.page, page.tab == artifact.tab {
                // Another version is another view.
                WalledPageView(html: page.html, page: page.walled)
                    .onChange(of: page.rows.sheet.trouble == nil) { _, hasRows in
                        if hasRows { shown.openAgain(of: artifact.artifact.id) }
                    }
                    .id(ObjectIdentifier(page))
                    .overlay { CommentsOverPage(beside: comments, context: context) }
                    .overlay {
                        NumberCardView(
                            numbers: page.numbers, session: comments.comments.session,
                            context: context)
                    }
                    .overlay { NoRowsView(rows: page.rows) }
            } else {
                Color.clear
            }
        }
        .task(id: artifact.version) { await shown.show(artifact) }
    }
}

/// Over the whole page, while the owner is asked about what it proposed. What the
/// page writes then is no part of the question, and no press reaches it.
struct HeldPage: View {
    var body: some View {
        Palette.bg.opacity(0.75)
            .contentShape(Rectangle())
            .onTapGesture {}
            .accessibilityHidden(true)
    }
}

/// Over the whole page, while its sheet gives no rows. The page would show
/// nothing, or a zero that looks like a real one.
struct NoRowsView: View {
    let rows: PageRows

    var body: some View {
        if let trouble = rows.sheet.trouble {
            VStack(spacing: Space.inCard) {
                switch trouble {
                case .gone:
                    Phrase(MadePageWords.sheetIsGone, .chatDetailText)
                    BringSheetBack(rows: rows)
                case .notWorkedOut(let why):
                    Phrase(MadePageWords.couldNotRead, .chatDetailText)
                    MarkedTextView(why, role: .note, outsideLabel: JobsWords.fromTheService)
                    tryAgain
                case .notRead:
                    Phrase(MadePageWords.couldNotRead, .chatDetailText)
                    tryAgain
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Palette.bg)
            .contentShape(Rectangle())
        }
    }

    private var tryAgain: some View {
        TextLink(ReadWords.tryAgain, icon: .tryAgain) { Task { await rows.artifactsChanged() } }
    }
}

/// The button that brings a page's deleted sheet back, when it can come back.
private struct BringSheetBack: View {
    let rows: PageRows

    var body: some View {
        let sheet = rows.sheet
        VStack(spacing: Space.inCard) {
            if sheet.canComeBack {
                let state = sheet.bringingBack?.state ?? .ready
                ActButton(
                    DeletedWords.bringBack, kind: .line, height: .small,
                    state: state == .sending ? .sending : .ready
                ) {
                    Task {
                        await sheet.bringBack()
                        await rows.artifactsChanged()
                    }
                }
                .disabled(!state.isAtAnEnd)
            }
            if let control = sheet.bringingBack {
                PageActAfter(control: control, pressAgain: nil)
            }
        }
        .task { await sheet.look() }
    }
}

/// The line over a page that says what went wrong, with what to do about it.
private struct PageLine: View {
    let words: AppWords
    let button: AppWords
    let action: () -> Void

    init(_ words: AppWords, _ button: AppWords, action: @escaping () -> Void) {
        self.words = words
        self.button = button
        self.action = action
    }

    var body: some View {
        HStack(spacing: Space.inCard) {
            Phrase(words, .chatDetailText)
            Spacer(minLength: 0)
            Button(button.text, action: action).buttonStyle(.canvas(.line, height: .small))
        }
        .padding(.vertical, Space.related)
        .padding(.leading, Space.parts)
        .padding(.trailing, Space.cards)
        .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
    }
}
