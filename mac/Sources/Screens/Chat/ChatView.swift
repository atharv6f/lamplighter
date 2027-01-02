// A chat's page: its name and the one note beside it, the menu control, the
// rows of its timeline with the owner's sends on their way, and the
// composer, which stops the run while one works. Other areas plug in the
// head's menu, a side panel, lines above and under the composer, controls in it, and
// what they draw of the chat's items. "Chat", "ChatWorking" and
// "ChatWaiting" are this page in its chat's states. A search hit opens the
// page as the stretch read around the item found, with "Go to the newest",
// the word found marked and in view; a message sent from it shows at the
// newest, so the page goes there.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A chat's page.
struct ChatView: View {
    let context: ScreenContext
    let parts: [PartLine]
    @State private var chat: OpenChat
    @State private var menuOpen = false
    @State private var asks = QuestionAsks()
    /// "Later" and the presses beside it, on what the chat needs.
    @State private var needsYou: NeedsYouPresses
    /// The rows the service sent that are on screen now.
    @State private var sentOnScreen: SentRowsOnScreen

    /// How many times the page was told to go to the talk's end, besides for
    /// a message sent: when the owner went from a stretch to the newest items,
    /// which keeps the page and its place in the talk.
    @State private var toldToEnd = 0
    /// The first row made at once, kept from when the page, or its stretch,
    /// opened: a row that moved from one stack to the other would be made
    /// again, under the owner's eyes.
    @State private var firstMadeAtOnce: String?

    let panel: ChatPanelPlace?
    /// The artifact open beside the chat.
    let artifact: ArtifactId?
    /// The item a search found, when the page is the stretch read around it.
    let around: ItemId?
    /// The word the search found in that item.
    let word: String?

    /// The view lines of the chat and of the chat beside one of its panels.
    /// A new chat, or a new source, gets a page of its own, since its reads
    /// and its acts are another's; opening a panel, or going from a
    /// stretch to the newest, keeps the page.
    static let lines = [
        RouteName.chat, .chatAround, .chatDetails, .runDetails, .runStep, .undoPlan, .runChanges,
        .artifact,
    ].map { name in
        ViewLine(route: name) { route, parts, context in
            guard let session = chatSession(of: route) else { return AnyView(EmptyView()) }
            let found: (item: ItemId, word: String?)? =
                if case .chatAround(_, let item, let word) = route { (item, word) } else { nil }
            return AnyView(
                ChatView(
                    context: context, parts: parts, session: session,
                    panel: ChatPanelPlace(route), artifact: artifactShown(by: route),
                    around: found?.item, word: found?.word
                )
                .id(ChatPageKey(source: ObjectIdentifier(context.source), session: session)))
        }
    }

    init(
        context: ScreenContext, parts: [PartLine], session: SessionId, panel: ChatPanelPlace?,
        artifact: ArtifactId?, around: ItemId?, word: String?
    ) {
        self.context = context
        self.parts = parts
        self.panel = panel
        self.artifact = artifact
        self.around = around
        self.word = word
        _needsYou = State(initialValue: NeedsYouPresses(acts: context.acts))
        // Made here rather than when the page appears, so the first frame
        // already draws the chat. A picture's fixture may hold what the
        // owner had typed.
        let typed: String =
            if case .string(let text) = context.local["chat.typed"] { text } else { "" }
        let chat = OpenChat(
            session: session, source: context.source, acts: context.acts, typed: typed)
        // It may also hold a message open to be changed, or an earlier
        // version of the chat open to be read.
        if case .string(let message) = context.local["chat.changing"] {
            chat.change(ItemId(rawValue: message))
        }
        if case .string(let message) = context.local["chat.version"] {
            chat.show(version: ItemId(rawValue: message))
        }
        // Or a paid model picked for a chat on this Mac.
        if case .string(let model) = context.local["chat.sending_out"] {
            chat.model.ask(.named(model), standard: nil)
        }
        // Or the menu of "Try again" open: at its ways, at its models, or at
        // the question before this model answers.
        if case .string(let place) = context.local["chat.trying_again"],
            case .shown(let state) = chat.page
        {
            for case .runLine(let line) in state.rows { chat.openAgain(line) }
            chat.again?.picksModel = place == "models"
            if place != "ways", place != "models" { _ = chat.asksFirst(.by(place)) }
        }
        _chat = State(initialValue: chat)
        // A picture's fixture may also hold the head's menu open, so the
        // menu's entries, which other areas plug in, can be drawn.
        _menuOpen = State(initialValue: context.local["chat.menu_open"] == .bool(true))
        if context.local["chat.picking_model"] == .bool(true) { chat.model.isMenuOpen = true }
        _sentOnScreen = State(initialValue: SentRowsOnScreen(context: context))
    }

    var body: some View {
        content
            .holdingRead(
                Calls.sessionGet, SessionGetParams(session: chat.session),
                in: context.source.loader
            )
            .modifier(CommentsRead(comments: chat.comments, context: context))
            .modifier(StretchRead(session: chat.session, around: around, context: context))
            .holdingModels(in: context.source.loader)
            .task { await chat.timeline.open() }
            .task(id: missesReplaced) { await chat.readToReplaced() }
            .onChange(of: chat.model.own.adding.isGiven) {
                Task { await chat.model.own.added() }
            }
            .onChange(of: waitsOn) { _, entry in
                // Its card is in the chat, which may be out of sight.
                if entry != nil { context.navigation.showChat() }
            }
            .onChange(of: around) { if around == nil { toldToEnd += 1 } }
            // Nothing is confirmed, or sent again, on a page the owner left.
            .onDisappear {
                chat.close()
                needsYou.leave()
                sentOnScreen.pageGone()
            }
            .environment(\.needsYouPresses, needsYou)
            .environment(
                \.chatPart,
                ChatPartContext(
                    session: chat.session, chat: chat, closeMenu: { menuOpen = false },
                    asks: asks)
            )
            .environment(\.chatParts, parts)
            .takesFiles(chat.attachments)
            .opensImages(from: context.source.imageFiles)
    }

    /// What this chat needs the owner for now.
    private var waitsOn: String? {
        guard
            case .waits(let entry)? = needsYouHere(
                .chat(chat.session), store: context.source.store, now: context.now())
        else { return nil }
        return entry.id
    }

    /// Whether older pages are needed to know what comes before a changed
    /// message.
    private var missesReplaced: Bool {
        guard around == nil, case .shown(let state) = chat.page else { return false }
        return state.missesReplaced
    }

    @ViewBuilder private var content: some View {
        switch around.map({ chat.stretch(around: $0) }) ?? chat.page {
        case .reading:
            // Words at once, so a read that is slow to answer never leaves a
            // blank page; it fails with "Try again" once its time runs out.
            ChatReading()
        case .failed:
            ChatNotRead(retry: { Task { await chat.timeline.readAgain() } })
        case .shown(let state):
            shown(state)
        }
    }

    private func shown(_ state: ChatState) -> some View {
        ScrollViewReader { proxy in
            page(state, scroll: proxy)
                // A stretch shows the word the search found: the found
                // row from its top, then, once a long reply is in its forms,
                // the part of it that holds the word.
                .onChange(
                    of: chatFoundPlace(state, word: word, forms: chat.replyForms), initial: true
                ) { _, place in
                    switch place {
                    case .word:
                        // The part is new in this same update, and the
                        // long reply around it grows as its forms come in:
                        // it is scrolled to once the page is laid out again.
                        Task { proxy.scrollTo(FoundWordPart(), anchor: .center) }
                    case .row(let row): proxy.scrollTo(row, anchor: .top)
                    case nil: break
                    }
                }
                // An older page goes in above the rows the owner was
                // reading, so the page stays on them rather than jumping to
                // the new top, which would ask for the next page at once.
                .onChange(of: state.rows.first?.id) { before, _ in
                    if let before, state.stretch == nil {
                        proxy.scrollTo(before, anchor: .top)
                    }
                }
                // The message whose version was turned stays in view, whatever
                // comes after it in that version.
                .onChange(of: chat.turnedTo) { _, message in
                    guard let message else { return }
                    Task { proxy.scrollTo("message:" + message.rawValue, anchor: .center) }
                }
                .onChange(of: state.stretch, initial: true) {
                    firstMadeAtOnce = state.firstRowMadeAtOnce(word: word)
                }
        }
    }

    private func page(_ state: ChatState, scroll: ScrollViewProxy) -> some View {
        // A stretch shows the item found, so it never gives way to its end.
        ChatPage(
            scroll: scroll, toEnd: (chat.sends?.sends.count ?? 0) + toldToEnd,
            follows: state.stretch == nil && !state.isEarlierVersion,
            toEndWords: ChatWords.goToNewest,
            columnWidth: artifact == nil ? nil : ArtifactPanel.chatWidth,
            showsChat: !context.navigation.fillsWindow
        ) {
            ChatTitle(name: state.title, session: state.session, context: context)
        } note: {
            if let note = state.note {
                Text(verbatim: note.text)
            }
            PartsHost(kind: .chatHeadNote, plugged: parts, context: context)
        } controls: {
            HStack(spacing: Space.blocks) {
                if context.source.store.facts?.offers("artifacts") == true {
                    ChatArtifactsButton(
                        session: state.session, shown: artifact, context: context)
                }
                if context.takesLinks { ChatLinksButton(session: state.session, context: context) }
                IconButton(.more, ChatWords.more) { menuOpen.toggle() }
                    .overlay(alignment: .topTrailing) {
                        if menuOpen {
                            PageMenu(close: { menuOpen = false }) {
                                PartsHost(kind: .chatMenu, plugged: parts, context: context)
                            }
                            .offset(y: 34)
                            .fixedSize()
                        }
                    }
            }
        } banner: {
            PartsHost(kind: .chatBand, plugged: parts, context: context)
        } talk: {
            if state.earlier {
                // A new line for each page read, so the next page is asked
                // for only once the owner scrolls up to it again.
                ChatEarlier(older: chat.timeline.older) {
                    Task { await chat.timeline.readOlder() }
                }
                .id(chat.timeline.oldest)
            }
            let found = state.foundRow(word: word)
            let rows = Array(zip(state.rows, [nil] + state.rows))
            let first = madeAtOnce(state)
            // What goes once the message the owner changes is sent.
            let fading = chat.edit.map { state.rows(after: $0.message) } ?? []
            if first > 0 {
                LazyVStack(alignment: .leading, spacing: Space.cards) {
                    talkRows(
                        rows[..<first], session: state.session, found: found, fading: fading)
                }
                // A stack that makes its rows late is an element of its own,
                // which VoiceOver names.
                .accessibilityElement(children: .contain)
                .accessibilityLabel(Text(verbatim: ChatWords.earlierMessages.text))
            }
            talkRows(rows[first...], session: state.session, found: found, fading: fading)
            if state.stretch == nil, !state.isEarlierVersion {
                let jobs = context.source.loader.state(Calls.jobList, JobListParams())
                ForEach(
                    checksToAskAbout(state.rows, in: jobs, now: context.now(), zone: context.zone),
                    id: \.self
                ) { CheckRowView(check: $0, asks: true, context: context) }
            }
        } above: {
            if state.stretch != nil, !state.isEarlierVersion {
                Button(ChatWords.goToNewest.text, action: goToNewest)
                    .buttonStyle(.canvas(.line, height: .small))
            }
            let place = NeedsYouPlace.chat(state.session)
            let putOff = needsYouPutOff(place, store: context.source.store, now: context.now())
            if let stuck = state.stuck, case .noAnswer(let ended)? = stuck.ending, !putOff {
                NoAnswerCard(notice: stuck, ended: ended, chat: chat, context: context)
                    .onScreenOverTheBox(.notice(stuck), in: sentOnScreen)
                NeedsYouAfter()
            } else if !state.isEarlierVersion {
                NeedsYouHereView(place: place, context: context)
            }
            if !state.isEarlierVersion {
                ChatAbove(chat: chat, context: context)
                PartsHost(kind: .chatAboveComposer, plugged: parts, context: context)
            }
        } composer: {
            if state.isEarlierVersion {
                EarlierVersionBar(toLatest: state.stretch == nil ? showLatest : goToNewest)
            } else {
                composer(state)
            }
        } panel: {
            if let artifact {
                ArtifactPanel(
                    artifact: artifact, comments: chat.comments, context: context,
                    chat: ChatBeside(
                        ask: { await chat.ask($0) },
                        begin: {
                            showMessageBox(state)
                            chat.begin($0)
                        },
                        write: {
                            showMessageBox(state)
                            chat.write($0, fromAPage: $1)
                        },
                        make: {
                            showMessageBox(state)
                            await chat.make($0, from: $1)
                        }),
                    end: .close { context.navigation.closeChatPanel(of: state.session) }
                )
                .needs(width: ArtifactPanel.leastWidth)
                // Another artifact starts afresh.
                .id(artifact)
            } else if let panel {
                ChatPanelView(
                    place: panel, session: state.session, context: context, parts: parts)
            } else {
                PartsHost(kind: .chatPanel, plugged: parts, context: context)
            }
        }
    }

    @ViewBuilder private func composer(_ state: ChatState) -> some View {
        ChatComposerView(
            chat: chat, composer: state.composer,
            isBesideArtifact: artifact != nil, context: context,
            afterSend: state.stretch == nil ? {} : goToNewest,
            plugged: { PartsHost(kind: .chatComposer, plugged: parts, context: context) }
        )
        .overlay(alignment: .topLeading) {
            PartsHost(kind: .chatComposerList, plugged: parts, context: context)
        }
        if chat.comments.takeTheNext {
            let part = chat.comments.pressed
            PressedPartLine(
                label: part?.label ?? chat.comments.answering?.label, marked: part?.shownMarked
            ) { chat.comments.letGo() }
        }
        PartsHost(kind: .chatBelowComposer, plugged: parts, context: context)
    }
}

extension ChatView {
    /// The rows from `rows`, each with the row above it.
    fileprivate func talkRows(
        _ rows: ArraySlice<(ChatRow, ChatRow?)>, session: SessionId, found: String?,
        fading: Set<String>
    ) -> some View {
        ForEach(rows, id: \.0.id) { row, above in
            ChatRowView(
                row: row, above: above, session: session, chat: chat, context: context
            )
            .padding(.top, row.tie(to: above).closer)
            .onScreenWhenSent(row, in: sentOnScreen)
            .environment(\.foundWord, row.id == found ? word : nil)
            .opacity(fading.contains(row.id) ? 0.8 : 1)
        }
    }

    /// Where the rows made at once start: at the first one kept, while the
    /// rows still hold it. Rows read again from the start, as after the
    /// stream was lost, may not hold it; the rule then picks again.
    fileprivate func madeAtOnce(_ state: ChatState) -> Int {
        if let kept = state.rows.firstIndex(where: { $0.id == firstMadeAtOnce }) { return kept }
        let picked = state.firstRowMadeAtOnce(word: word)
        return state.rows.firstIndex { $0.id == picked } ?? 0
    }

    /// Goes back from an earlier version to the chat as it is now.
    fileprivate func showLatest() {
        chat.showNewestVersion()
        toldToEnd += 1
    }

    /// An earlier version of the chat has no message box, so words put there
    /// by a panel would not be seen.
    fileprivate func showMessageBox(_ state: ChatState) {
        context.navigation.showChat()
        guard state.isEarlierVersion else { return }
        state.stretch == nil ? showLatest() : goToNewest()
    }

    /// Leaves the stretch for the chat's newest items. "Back" comes back to
    /// the stretch.
    fileprivate func goToNewest() {
        context.navigation.open(.chat(chat.session))
    }
}

/// Holds the read of the chat's comments on artifacts, where the service has
/// artifacts.
private struct CommentsRead: ViewModifier {
    let comments: ChatComments
    let context: ScreenContext

    func body(content: Content) -> some View {
        let offered = context.source.store.facts?.offers("artifacts") == true
        content.task(id: offered) {
            guard offered else { return }
            await context.source.loader.holdUntilCancelled(Calls.sessionComments, comments.read)
        }
    }
}

/// Holds the read of the stretch around a search hit while the page shows
/// it.
private struct StretchRead: ViewModifier {
    let session: SessionId
    let around: ItemId?
    let context: ScreenContext

    func body(content: Content) -> some View {
        if let around {
            content.holdingRead(
                Calls.sessionTimeline, SessionTimelineParams(session: session, around: around),
                in: context.source.loader)
        } else {
            content
        }
    }
}

/// What tells one chat's page from another's.
private struct ChatPageKey: Hashable {
    let source: ObjectIdentifier
    let session: SessionId
}

extension EnvironmentValues {
    /// The parts the gate plugged into the chat, for a row's host and for a
    /// part that draws a question's card.
    @Entry var chatParts: [PartLine] = []
}

/// The chat's name, which a press turns into a field to rename the chat in.
private struct ChatTitle: View {
    let name: SideChatName
    let session: SessionId
    let context: ScreenContext

    /// How far the shade under the pointer, and the field's box, reach past
    /// the name at each side. The name itself stays where it is.
    private let reach = Space.related

    var body: some View {
        if context.managesChats {
            if let rename = context.rename(inTitleOf: session) {
                ChatRenameField(rename: rename, style: .body.semibold, context: context)
                    .frame(maxWidth: 400)
                    .padding(.leading, -reach)
            } else {
                Button {
                    context.beginRenaming(session, in: .title)
                } label: {
                    ChatTitleWords(name: name)
                        .padding(.vertical, Space.inControl)
                        .padding(.horizontal, reach)
                        .contentShape(RoundedRectangle(cornerRadius: Radius.small))
                }
                .buttonStyle(.press(.mark(radius: Radius.small)))
                .help(Text(verbatim: ChatsInOrderWords.rename.text))
                .padding(.horizontal, -reach)
            }
        } else {
            ChatTitleWords(name: name)
        }
    }
}

/// The words of a chat's name: the one the owner gave it, its first words,
/// or the app's own words for a chat with neither.
private struct ChatTitleWords: View {
    let name: SideChatName
    @Environment(\.ground) private var ground

    var body: some View {
        let role = TextRole.chatTitle.on(ground)
        switch name {
        case .named(let name): RecordTextView(name, role: role)
        case .firstWords(let words):
            MarkedTextView(inRow: words, role: role, outsideLabel: ShellWords.fromOutside)
        case .unnamed: Phrase(ShellWords.newChat, role)
        }
    }
}

/// In place of a chat that could not be read, and the press that reads it
/// again.
/// In place of the chat while its first read is on its way.
struct ChatReading: View {
    var body: some View {
        Phrase(ChatWords.reading, .lead)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// In place of the chat when its first read failed, with "Try again".
struct ChatNotRead: View {
    let retry: () -> Void

    var body: some View {
        VStack(spacing: Space.blocks) {
            Phrase(ReadWords.couldNotRead, .lead)
            TextLink(ReadWords.tryAgain, icon: .tryAgain, action: retry)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// Above the composer: the lines of the last send the service refused, and
/// at the day's cap the way to raise it.
struct ChatAbove: View {
    let chat: OpenChat
    let context: ScreenContext

    var body: some View {
        if let refused = chat.sends?.refused {
            // A refused send offers no press of its own: the text is back in
            // the box, and Return sends it again.
            ActAfterLines(refused.after, drawing: [], openModels: context.openModels) { _ in }
            if refused.offersTheCap, context.opens(.settings(.usageLimits)) {
                Button(ChatWords.changeLimit.text) {
                    context.navigation.open(.settings(.usageLimits))
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
        }
        if let refused = chat.comments.refused {
            ActAfterLines(refused, drawing: []) { _ in }
        }
        if let again = chat.carryOnHere {
            // The card of an act the chat's own rows started sits at the end
            // of the list, above the composer.
            if let card = again.card {
                ChallengeCardView(
                    card: card, state: again.state,
                    confirm: { Task { await again.confirm() } }, cancel: { again.cancel() })
            }
            if let after = actAfter(
                again.state, canTryAgain: again.canTryAgain,
                proofNotPossible: again.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                    switch offer {
                    case .tryAgain: Task { await again.tryAgain() }
                    case .seeWhatWasSaved:
                        again.seeWhatWasSaved()
                        Task { await chat.timeline.readAgain() }
                    case .pressAgain, .openWorkingChat: break
                    }
                }
            }
        }
    }
}

/// The composer: the draft, the controls other areas plug in, and the
/// round button, which stops the run while one works. Return sends.
private struct ChatComposerView<Plugged: View>: View {
    @Bindable var chat: OpenChat
    let composer: ChatComposer
    /// Whether an artifact is open beside the chat, which a message can
    /// change.
    let isBesideArtifact: Bool
    let context: ScreenContext
    /// What follows the owner's send: from a stretch, the newest items.
    let afterSend: () -> Void
    @ViewBuilder let plugged: Plugged

    private var note: AttachmentsNote? {
        let session = context.source.store.sessions[chat.session]
        return context.attachmentsNote(
            chat.attachments, model: session?.model, isKept: session?.keptHere == true)
    }

    private var menu: AnswerMenu? {
        context.source.answerMenu(
            of: chat.session, picked: chat.answering.picked, typed: chat.model.typed)
    }

    /// What "Change model" does: the menu beside the send button, where one can
    /// be picked now, or else the settings. A chat with a model of its own does
    /// not go by the settings, so there is nothing to open for it while a run
    /// works.
    private var changeModel: (() -> Void)? {
        if let menu, menu.list != nil, menu.canPick, chat.model.set != nil {
            return { chat.model.isMenuOpen = true }
        }
        let own = context.source.store.sessions[chat.session]?.model
        return own == nil ? context.openModels : nil
    }

    /// What Escape does while the keyboard is in the box: lets go of the part
    /// pressed or the answer replied to, or stops the run at work. With
    /// neither, it folds an open comment, or is for whatever else takes it.
    private var escape: (() -> Void)? {
        if chat.comments.takeTheNext { return { chat.comments.letGo() } }
        guard let run = composer.stops, chat.stop?.state.isAtAnEnd != false else {
            return chat.comments.opened == nil ? nil : { chat.comments.fold() }
        }
        return { Task { await chat.stopRun(run) } }
    }

    private var prompt: AppWords {
        isBesideArtifact && composer.stops == nil ? CommentWords.prompt : composer.prompt
    }

    private var canSend: Bool {
        chat.canSend && note?.holdsMessage != true
    }

    var body: some View {
        Composer(
            ChatWords.message, prompt: prompt, text: $chat.draft, onReturn: send,
            added: {
                DraftLinksRow(links: chat.links, loader: context.source.loader)
                DraftAttachments(added: chat.attachments, context: context)
            },
            note: {
                if let note { AttachmentsNoteLine(note: note, changeModel: changeModel) }
                SentOutLine(line: chat.sendsOut)
                LinksTooManyLine(links: chat.links)
            },
            controls: {
                AddButton(added: chat.attachments, picking: context.takesLinks ? chat : nil)
                plugged
            },
            send: {
                if let menu { ChatAnswerMenu(menu: menu, chat: chat, context: context) }
                if let run = composer.stops, !chat.hasDraft, !chat.comments.takeTheNext {
                    SendButton(.stop, ChatWords.stop, tip: ActWords.stopTip) {
                        Task { await chat.stopRun(run) }
                    }
                    .disabled(chat.stop?.state.isAtAnEnd == false)
                } else {
                    SendButton(.send, ChatWords.send, tip: ActWords.sendTip, action: send)
                        .disabled(!canSend)
                }
            }
        )
        .composerTakesTheKeyboard()
        .linksThings(in: context.takesLinks ? chat : nil, asking: context.source.loader)
        .onExitCommand(perform: escape)
        .disabled(context.acts == nil)
        .overlay { DropHere() }
    }

    private func send() {
        guard canSend else { return }
        Task { await chat.send() }
        afterSend()
    }
}

extension RowTie {
    /// How much closer than two rows of a chat page the row stands to the
    /// one above it: 12 points within an answer, and 4 where the line under
    /// the steps reads as the next of them.
    fileprivate var closer: CGFloat {
        switch self {
        case .apart: 0
        case .sameAnswer: Space.blocks - Space.cards
        case .nextStep: Space.inControl - Space.cards
        }
    }
}
