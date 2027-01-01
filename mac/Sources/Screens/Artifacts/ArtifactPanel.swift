// An artifact beside its chat: its title, Close, and its page behind the
// walls, or the words in its place.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What an artifact's panel can do in the chat beside it.
struct ChatBeside {
    /// Says something in the chat.
    let ask: @MainActor (AppWords) async -> Void
    /// Starts a message there that the owner ends.
    let begin: @MainActor (String) -> Void
    /// Puts words of the page shown in its message box.
    let write: @MainActor (String, Artifact) -> Void
    /// Asks for another kind of artifact made from the one shown.
    let make: @MainActor (ArtifactType, ShownArtifact) async -> Void
}

/// What stands at the end of an artifact's bar.
enum ArtifactBarEnd {
    /// Closes the artifact.
    case close(() -> Void)
    /// Opens it whole, from a page that shows it among other things.
    case open(() -> Void)
}

/// An artifact beside its chat.
struct ArtifactPanel: View {
    /// The most the chat takes beside an artifact, which has the rest.
    static let chatWidth: CGFloat = 420
    /// Narrower than this, too little of a page shows, and none of its title.
    static let leastWidth: CGFloat = 400

    let end: ArtifactBarEnd
    @State private var tabs: ArtifactTabs
    @State private var beside: CommentedArtifact
    @State private var versions: EarlierVersions
    @State private var updating: UpdateNow
    @State private var rename: ArtifactRename
    /// Nil on a source that only reads.
    @State private var sending: ArtifactSending?
    @State private var back: ComingBack?
    @State private var opensIn: [SendOffer] = []
    /// The page of the open tab, which brings its own, unless it is one that a
    /// model wrote.
    @State private var document = WalledPage()
    @State private var slides = SlidesShown()
    @State private var page: ShownPage
    /// The panel is made anew each time the window is drawn, and only what the
    /// first one made is kept. So the script is kept too: a later one would
    /// tell what it hears to comments that are gone.
    @State private var commentScript: PageScript
    private let chat: ChatBeside?
    private let isBesideAChat: Bool
    private let context: ScreenContext
    private let loader: ReadLoader
    private let acts: ActRunner?

    /// `chat` is nil when the artifact stands on a page of its own.
    init(
        artifact: ArtifactId, comments: ChatComments, context: ScreenContext,
        chat: ChatBeside?, end: ArtifactBarEnd
    ) {
        self.end = end
        isBesideAChat = chat != nil
        // On the reader of a stopped service nothing can be said either.
        let chat = context.acts == nil ? nil : chat
        self.chat = chat
        self.context = context
        loader = context.source.loader
        acts = context.acts
        let tabs = ArtifactTabs(artifact, loader: context.source.loader, acts: context.acts)
        let beside = CommentedArtifact(
            of: tabs, beside: comments, loader: context.source.loader)
        _tabs = State(initialValue: tabs)
        let writes = chat.map { chat -> @MainActor (String) -> Void in
            { [weak tabs] words in
                if let shown = tabs?.newest { chat.write(words, shown.artifact) }
            }
        }
        _beside = State(initialValue: beside)
        let versions = EarlierVersions(
            of: artifact, loader: context.source.loader, acts: context.acts,
            tab: { tabs.chosen }
        ) { await tabs.open.tryAgain() }
        if case .int(let version) = context.local["artifact.version"],
            case .listed(let rows) = versions.list(now: context.now(), in: context.zone),
            let row = rows.first(where: { $0.id == version })
        {
            versions.show(row)
        }
        _versions = State(initialValue: versions)
        _updating = State(
            initialValue: UpdateNow(
                of: artifact, loader: context.source.loader, acts: context.acts))
        _rename = State(initialValue: ArtifactRename(artifact, acts: context.acts))
        let sending = context.acts.map {
            ArtifactSending(
                of: tabs, loader: context.source.loader, acts: $0, apps: context.documents)
        }
        _sending = State(initialValue: sending)
        let proposes = sending.map { sending -> ShownPage.Proposes in
            { [weak sending] place, form, tab, version in
                await sending?.propose(place, form, in: tab, version: version)
                    ?? .done("false")
            }
        }
        _back = State(
            initialValue: context.acts.map {
                ComingBack(
                    loader: context.source.loader, acts: $0, apps: context.documents,
                    ids: context.ids)
            })
        // The page holds its script, and the script what hears it, so that
        // one is held only weakly.
        let script = PageScript(name: CommentScript.name, source: CommentScript.source) {
            [weak beside] in beside?.heard($0)
        }
        _commentScript = State(initialValue: script)
        _page = State(
            initialValue: ShownPage(
                loader: context.source.loader, acts: context.acts, beside: script,
                writes: writes, proposes: proposes))
    }

    var body: some View {
        let marks = beside.marks, open = tabs.open
        VStack(spacing: 0) {
            // Its menus open over the page and the chat, so the line at the
            // left is drawn behind them.
            head.background(alignment: .leading) { edge }.zIndex(2)
            if versions.shown == nil, !isGone {
                VStack(spacing: 0) {
                    TabRow(tabs: tabs, show: press)
                    TabLines(tabs: tabs)
                }
                .background(alignment: .leading) { edge }
                .zIndex(1)
            }
            VStack(spacing: 0) {
                ArtifactRenameLines(rename: rename)
                if versions.shown == nil, let control = updating.control {
                    UpdateNowAfter(line: updating.line, control: control)
                }
                if let sending, let back, versions.shown == nil, case .shown(let shown) = open.state
                {
                    SendingStrip(
                        shown: shown, sending: sending, back: back, files: files(of: shown),
                        context: context, changed: { [open] in await open.tryAgain() })
                }
                if let earlier = versions.shown, !isGone {
                    // Another version is another view.
                    EarlierVersionView(versions: versions, earlier: earlier, context: context)
                        .id(earlier.version.version)
                } else {
                    content.id(TabShown(open: ObjectIdentifier(open), others: open.otherTabs))
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .overlay { SumsBeingWorkedOut(isOn: open.isWorkingOut) }
                }
            }
            .overlay(alignment: .leading) { edge }
        }
        .drawsOpenMenu()
        .background(Palette.bg)
        .accessibilityElement(children: .contain)
        .holdingRead(Calls.artifactGet, open.read, in: loader)
        .holdingRead(Calls.artifactComments, beside.read, in: loader)
        .task(id: ReadOfTab(open)) { await open.follow() }
        .task { opensIn = SendOffer.opening(await context.documents?.installed() ?? []) }
        .task(id: ReadOfTab(open)) { await page.page?.rows.artifactsChanged() }
        .task(id: Drawn(page: openPage, began: beside.began, text: marks)) {
            // Many changes close together are marked once. The page is told what
            // was drawn, not what is so by now: a change that is over before the
            // next drawing would stay marked, since nothing is drawn after it.
            guard openPage != nil, (try? await Task.sleep(for: .milliseconds(50))) != nil else {
                return
            }
            await call("mark", marks)
        }
        .task(id: Drawn(page: openPage, began: 0, text: beside.placeToShow ?? "")) {
            guard openPage != nil, let place = beside.placeToShow else { return }
            await call("show", place)
            beside.comments.cameIntoView()
        }
        .onChange(of: openPage) { _, openPage in
            // A new version is a new page, which starts at its top.
            if openPage != nil, let place = beside.scrolledTo { Task { await call("go", place) } }
        }
        .onChange(of: versions.shown?.version.version) { _, earlier in
            guard earlier != nil else { return }
            // What is written next is about the newest version, whose page is
            // made anew when the owner comes back to it.
            beside.comments.letGo()
            document = WalledPage()
        }
        .task(id: beside.tabToShow) {
            // The owner went to a comment in another tab.
            if let tab = beside.tabToShow { tabs.show(tab) }
        }
        .onChange(of: beside.comments.shown) { _, comment in
            // The owner went to a comment, which stands by the newest version.
            if comment != nil { versions.showNewest() }
        }
        .onChange(of: rename.act?.state) { _, state in
            // However it was done: at once, or after "Try again".
            guard let state else { return }
            Task {
                await rename.came(to: state) { [tabs] in
                    await tabs.open.tryAgain()
                    return tabs.newest?.artifact.title
                }
            }
        }
        .onAppear {
            if case .string(let comment) = context.local["artifact.comment_open"] {
                beside.comments.open(CommentId(rawValue: comment))
            }
        }
        .onDisappear {
            beside.comments.closed(beside.read.artifact)
            rename.cancel()
            updating.leave()
            sending?.pageClosed()
        }
    }

    /// The line between the chat and the artifact.
    private var edge: some View { Rectangle().fill(Palette.line).frame(width: 1) }

    /// Whether it was deleted, with every version of it.
    private var isGone: Bool { tabs.open.state == .gone }

    /// The owner goes to another tab. What was pressed in this one is let go,
    /// and the comment they came from the chat for was seen.
    private func press(_ tab: PartId) {
        beside.comments.letGo()
        beside.comments.cameIntoView()
        tabs.show(tab)
    }

    /// The page on the screen. Each version of a page a model wrote has its own.
    private var commented: WalledPage {
        if case .shown(let shown) = tabs.open.state, shown.type == .page,
            let version = page.page, version.tab == shown.tab
        {
            return version.walled
        }
        return document
    }

    /// Which page is there to be marked, once it is.
    private var openPage: ObjectIdentifier? {
        if case .open = commented.state { ObjectIdentifier(commented) } else { nil }
    }

    /// A page that gives no answer in time, as one that is too busy, goes
    /// without its marks. What the owner wrote is in the cards either way.
    private func call(_ function: String, _ text: String) async {
        _ = try? await commented.call(function, of: CommentScript.name, with: text)
    }

    /// The text of the page, when the open tab is slides.
    private var slidesText: String? {
        guard case .shown(let shown) = tabs.open.state, shown.type == .slides else {
            return nil
        }
        return ArtifactPages.text(of: shown).map { PageFonts.added(to: $0, look: shown.look) }
    }

    /// The files the app makes from a page as it is on the screen.
    private func pageFiles(_ shown: ShownArtifact) -> [ArtifactFileKind] {
        guard shown.type == .page else { return [] }
        return [
            ArtifactFileKind(MadePageWords.pdf, of: shown, ending: "pdf") { [page] in
                await page.page?.pdf()
            }
        ]
    }

    private var head: some View {
        FoldingBar {
            HStack(spacing: Space.inCard) {
                if !isGone, let shown = tabs.newest {
                    ArtifactTitle(title: shown.artifact.title, rename: rename)
                    if shown.tabs.count < 2, tabs.canChange, versions.shown == nil, !isInPart {
                        AddTabButton(tabs: tabs).fixedSize()
                    }
                    if context.takesLinks {
                        ArtifactLinksButton(
                            artifact: shown.artifact.id, session: beside.comments.session,
                            context: context
                        )
                        .fixedSize()
                    }
                }
            }
            HStack(spacing: Space.inCard) {
                if let shown = shownInHead { buttons(for: shown) }
            }
            .fixedSize()
            HStack(spacing: Space.related) {
                // A board that filled the window may give way to another tab.
                if isBesideAChat,
                    shownInHead?.type == .whiteboard || context.navigation.fillsWindow
                {
                    FullWindowButton(navigation: context.navigation)
                }
                switch end {
                case .close(let close):
                    IconButton(
                        .close, ChatWords.closePanel, tip: ChatWords.closePanelTip, action: close)
                case .open(let open): TextLink(ArtifactWords.open, action: open).fixedSize()
                }
            }
        }
        .padding(.vertical, Space.related)
        .frame(minHeight: 56)
        .padding(.leading, Space.parts)
        .padding(.trailing, Space.cards)
        .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
    }

    /// What the buttons in the head are about. Those of the tab before stay
    /// while the next one is read, so that they don't come and go.
    private var shownInHead: ShownArtifact? {
        switch tabs.open.state {
        case .shown(let shown): shown
        case .gone: nil
        case .reading, .couldNotRead: tabs.newest
        }
    }

    @ViewBuilder private func buttons(for shown: ShownArtifact) -> some View {
        if versions.shown == nil {
            // They are about the newest version.
            if let html = slidesText { SlidesHead(html: html, shown: slides) }
            if UpdateNow.isFor(shown.type) { UpdateNowButton(updating, context) }
            if let acts, LookMenu.isFor(shown.type) {
                LookMenu(
                    shown: shown, acts: acts,
                    changed: { [tabs] in await tabs.open.tryAgain() }, begin: chat?.begin)
            }
            // A job's page has little room, and "Open" leads to all of it.
            if !isInPart { sendOrSave(shown) }
            CommentsMenu(beside: beside)
        }
        EarlierVersionsMenu(versions: versions, context: context)
        ArtifactMoreMenu(artifact: shown.artifact, rename: rename, context: context)
    }

    private func sendOrSave(_ shown: ShownArtifact) -> some View {
        SendOrSaveMenu(
            groups: groups(of: shown),
            offers: sending == nil ? [] : SendOffer.offers(for: shown.type),
            opened: context.local["artifact.send_open"] == .bool(true),
            apps: shown.type == .document ? opensIn : [],
            lookIn: SendOffer.offers(in: elsewhere, for: shown.type),
            look: { place in
                guard let copy = elsewhere.first(where: { $0.place == place }) else { return }
                sending?.goBack(to: copy)
                Task { await back?.look(into: copy) }
            },
            send: { place in
                Task { await sending?.start(place, version: shown.version) }
            },
            make: makes(from: shown))
    }

    /// Whether another page shows it among other things.
    private var isInPart: Bool { if case .open = end { true } else { false } }

    /// The copies whose changes come back, but for the one whose line is shown.
    private var elsewhere: [ArtifactSend] {
        guard let sending, let back else { return [] }
        return back.comingBack(of: sending.copies).filter { $0.id != sending.shownCopy?.id }
    }

    /// Asks the chat for slides or a whiteboard, which only a document has the
    /// words for.
    private func makes(from shown: ShownArtifact) -> ((ArtifactType) -> Void)? {
        guard shown.type == .document, let chat else { return nil }
        return { type in Task { await chat.make(type, shown) } }
    }

    /// The files of all tabs, and those of the open one.
    private func groups(of shown: ShownArtifact) -> [SendOrSaveMenu.Group] {
        guard let tab = shown.namedTab else {
            return [.init(heading: RecordText(ArtifactWords.saveAs.text), files: files(of: shown))]
        }
        let all = TabFiles.kinds(tabs, loader: loader) { [loader] in
            await ArtifactPdf.made(of: $0, loader: loader)
        }
        return [
            .init(heading: RecordText(TabWords.saveAll.text), files: all),
            .init(heading: RecordText(TabWords.only(tab.name)), files: files(of: shown)),
        ]
    }

    private func files(of shown: ShownArtifact) -> [ArtifactFileKind] {
        let others =
            pageFiles(shown) + ArtifactFileKind.fromService(shown, loader: loader)
            + BoardFiles.kinds(shown)
        guard [.document, .sheet, .slides].contains(shown.type) else { return others }
        let paper = ArtifactFileKind("PDF", of: shown, ending: "pdf") { [loader] in
            await ArtifactPdf.made(of: shown, loader: loader)
        }
        return others + [paper]
    }

    @ViewBuilder private var content: some View {
        let open = tabs.open
        switch open.state {
        case .reading: Color.clear
        case .gone: Phrase(ArtifactWords.gone, .chatDetailText)
        case .couldNotRead:
            VStack(spacing: Space.related) {
                Phrase(ArtifactWords.couldNotRead, .chatDetailText)
                TextLink(ReadWords.tryAgain, icon: .tryAgain) { Task { await open.tryAgain() } }
            }
        case .shown(let shown):
            if shown.type == .sheet {
                ScriptedPageView(
                    shown: shown,
                    onPage: SheetOnPage(shown, loader: loader, acts: acts, openTab: press) {
                        [open] in
                        await open.tryAgain()
                    }, beside: [commentScript], appears: { document = $0 }
                )
                .overlay { CommentsOverPage(beside: beside, context: context) }
            } else if shown.type == .document, let acts {
                ScriptedPageView(
                    shown: shown,
                    onPage: DocumentOnPage(shown, loader: loader, acts: acts, openTab: press) {
                        [open] in
                        await open.tryAgain()
                        return if case .shown(let now) = open.state { now } else { nil }
                    }, beside: [commentScript, CodeCopyScript.script()],
                    appears: { document = $0 }
                )
                .overlay { CommentsOverPage(beside: beside, context: context) }
            } else if slidesText != nil {
                ScriptedPageView(
                    shown: shown,
                    onPage: SlidesOnPage(shown, acts: acts, hasChat: chat != nil) { [open] in
                        await open.tryAgain()
                        return if case .shown(let now) = open.state { now } else { nil }
                    }, beside: slides.scripts + [commentScript],
                    appears: {
                        document = $0
                        slides.begin(in: $0, of: shown.tab)
                    }
                )
                .overlay { CommentsOverPage(beside: beside, context: context) }
            } else if shown.type == .page, ArtifactPages.text(of: shown) != nil {
                PageView(
                    artifact: shown, shown: page, ask: chat?.ask, comments: beside, context: context
                )
                .overlay { if sending?.isAskingForThePage == true { HeldPage() } }
            } else if shown.type == .whiteboard {
                BoardView(
                    shown: shown,
                    board: BoardOnPage(shown, acts: acts) { [open] in
                        await open.tryAgain()
                        return if case .shown(let now) = open.state { now } else { nil }
                    },
                    beside: [commentScript], appears: { document = $0 }
                )
                .overlay { CommentsOverPage(beside: beside, context: context) }
            } else if let html = ArtifactPages.text(of: shown) {
                OnlyReadPageView(
                    html: PageFonts.added(to: html, look: shown.look),
                    scripts: [commentScript, CodeCopyScript.script()], appears: { document = $0 }
                )
                .overlay { CommentsOverPage(beside: beside, context: context) }
            } else {
                Phrase(ArtifactWords.cannotShowYet, .chatDetailText)
            }
        }
    }
}

/// The page of an artifact that can't be typed in.
private struct OnlyReadPageView: View {
    let html: String
    let appears: (WalledPage) -> Void
    @State private var page: WalledPage

    init(html: String, scripts: [PageScript], appears: @escaping (WalledPage) -> Void) {
        self.html = html
        self.appears = appears
        _page = State(initialValue: WalledPage(scripts: scripts))
    }

    var body: some View {
        WalledPageView(html: html, page: page).onAppear { appears(page) }
    }
}

/// What came of the read of a tab. Two tabs may have been read equally often.
struct ReadOfTab: Equatable {
    private let open: ObjectIdentifier
    private let moment: OpenArtifact.Moment

    @MainActor init(_ open: OpenArtifact) {
        self.open = ObjectIdentifier(open)
        moment = open.moment
    }
}

/// Which tab's page is shown. Another one is another view.
private struct TabShown: Hashable {
    let open: ObjectIdentifier
    let others: Int
}

/// Gives a board the whole window, and brings the chat back.
private struct FullWindowButton: View {
    let navigation: Navigation

    var body: some View {
        if navigation.fillsWindow {
            IconButton(.besideChat, BoardWords.showChat) { navigation.showChat() }
        } else {
            IconButton(.fullWindow, BoardWords.fullWindow) { navigation.fillWindow() }
        }
    }
}

/// What the page is told, once it is there: a page drawn anew is told anew.
private struct Drawn: Equatable {
    let page: ObjectIdentifier?
    let began: Int
    let text: String
}
