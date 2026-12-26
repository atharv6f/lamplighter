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
    /// The rows the service sent that are on screen now.
    @State private var sentOnScreen: SentRowsOnScreen

    /// How many times the page was told to go to the talk's end, besides for
    /// a message sent: for a question that began to wait, and when the owner
    /// went from a stretch to the newest items, which keeps the page and its
    /// place in the talk.
    @State private var toldToEnd = 0
    /// Whether the page goes to the message whose version was turned. A
    /// turn on this page sets it, and a search hit opened since ends it: the
    /// chat keeps the turned message after the owner moves on.
    @State private var versionAim = false

    let panel: ChatPanelPlace?
    /// The item a search found, when the page is the stretch read around it.
    let around: ItemId?
    /// The word the search found in that item.
    let word: String?

    /// The view lines of the chat and of the chat beside one of its panels.
    /// A new chat, or a new source, gets a page of its own, since its reads
    /// and its acts are another's; opening a panel, or going from a
    /// stretch to the newest, keeps the page.
    static let lines = [
        RouteName.chat, .chatAround, .runDetails, .runStep, .undoPlan, .runChanges,
    ].map { name in
        ViewLine(route: name) { route, parts, context in
            guard let session = chatSession(of: route) else { return AnyView(EmptyView()) }
            let found: (item: ItemId, word: String?)? =
                if case .chatAround(_, let item, let word) = route { (item, word) } else { nil }
            return AnyView(
                ChatView(
                    context: context, parts: parts, session: session,
                    panel: ChatPanelPlace(route), around: found?.item, word: found?.word
                )
                .id(ChatPageKey(source: ObjectIdentifier(context.source), session: session)))
        }
    }

    init(
        context: ScreenContext, parts: [PartLine], session: SessionId, panel: ChatPanelPlace?,
        around: ItemId?, word: String?
    ) {
        self.context = context
        self.parts = parts
        self.panel = panel
        self.around = around
        self.word = word
        // Made here rather than when the page appears, so the first frame
        // already draws the chat. A picture's fixture may hold what the
        // owner had typed.
        let typed: String =
            if case .string(let text) = context.local["chat.typed"] { text } else { "" }
        let chat = OpenChat(
            session: session, source: context.source, acts: context.acts, typed: typed)
        if context.local["chat.turning_private_off"] == .bool(true) {
            chat.privacy.askToTurnOff()
        }
        // It may also hold a message open to be changed, or an earlier
        // version of the chat open to be read.
        if case .string(let message) = context.local["chat.changing"] {
            chat.change(ItemId(rawValue: message))
        }
        if case .string(let message) = context.local["chat.version"] {
            chat.show(version: ItemId(rawValue: message))
        }
        _chat = State(initialValue: chat)
        _versionAim = State(initialValue: chat.turnedTo != nil)
        // A picture's fixture may also hold the head's menu open, so the
        // menu's entries, which other areas plug in, can be drawn.
        _menuOpen = State(initialValue: context.local["chat.menu_open"] == .bool(true))
        if context.local["chat.picking_model"] == .bool(true) { chat.model.openList() }
        _sentOnScreen = State(initialValue: SentRowsOnScreen(context: context))
    }

    var body: some View {
        content
            .holdingRead(
                Calls.sessionGet, SessionGetParams(session: chat.session),
                in: context.source.loader
            )
            .modifier(StretchRead(session: chat.session, around: around, context: context))
            .holdingModels(in: context.source.loader)
            .task { await chat.timeline.open() }
            .task(id: missesReplaced) { await chat.readToReplaced() }
            .onChange(of: chat.model.own.adding.isGiven) {
                Task { await chat.model.own.added() }
            }
            .onChange(of: around) {
                versionAim = false
                if around == nil { toldToEnd += 1 }
            }
            .onChange(of: chat.turnedTo) { versionAim = chat.turnedTo != nil }
            // Nothing is confirmed, or sent again, on a page the owner left.
            .onDisappear {
                chat.close()
                sentOnScreen.pageGone()
            }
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
        page(state)
            // A question that waits closes by itself, so its answers are
            // brought into view wherever the owner was: they are at the
            // talk's end, which then stays in view as the card grows. A card
            // that fits shows from its title too; a taller one keeps its
            // answers, with "Read all of it" above them.
            .onChange(of: state.openQuestion) { _, question in
                if question != nil, state.stretch == nil { toldToEnd += 1 }
            }
    }

    /// Where the page is told to go: the message whose version was turned,
    /// which stays in view whatever comes after it in that version, or in a
    /// stretch the word the search found, in the found row from its top
    /// until a long reply is in its forms and the part that holds the word
    /// can be brought into view.
    private func aim(_ state: ChatState) -> TalkAim? {
        if versionAim, let message = chat.turnedTo {
            return TalkAim(row: "message:" + message.rawValue, place: .middle)
        }
        switch chatFoundPlace(state, word: word, forms: chat.replyForms) {
        case .word(let row): return TalkAim(row: row, place: .markedPart)
        case .row(let row): return TalkAim(row: row, place: .top)
        case nil: return nil
        }
    }

    private func page(_ state: ChatState) -> some View {
        // A stretch shows the item found, so it never gives way to its end.
        ChatPage(
            rows: talkRows(state), toEnd: (chat.sends?.sends.count ?? 0) + toldToEnd,
            follows: state.stretch == nil && !state.isEarlierVersion, aim: aim(state),
            toEndWords: ChatWords.goToNewest, shown: rowsShown(state)
        ) {
            HStack(spacing: Space.related) {
                if state.isPrivate {
                    IconView(.lock, size: .size13)
                        .foregroundStyle(Palette.ink3)
                        .accessibilityElement()
                        .accessibilityLabel(Text(verbatim: ShellWords.privateChat.text))
                        // A mark with words is read as a picture: an element
                        // made here has no role of its own.
                        .accessibilityAddTraits(.isImage)
                }
                ChatTitle(name: state.title, session: state.session, context: context)
            }
        } note: {
            if let note = state.note {
                Text(verbatim: note.text)
            }
            PartsHost(kind: .chatHeadNote, plugged: parts, context: context)
        } controls: {
            IconButton(.more, ChatWords.more) { menuOpen.toggle() }
                .overlay(alignment: .topTrailing) {
                    if menuOpen {
                        ChatHeadMenu(chat: chat, parts: parts, context: context) {
                            menuOpen = false
                        }
                        .offset(y: 34)
                        .fixedSize()
                    }
                }
        } banner: {
            PartsHost(kind: .chatBand, plugged: parts, context: context)
        } above: {
            if state.stretch != nil, !state.isEarlierVersion {
                Button(ChatWords.goToNewest.text, action: goToNewest)
                    .buttonStyle(.canvas(.line, height: .small))
            }
            if let stuck = state.stuck, case .noAnswer(let ended)? = stuck.ending {
                NoAnswerCard(notice: stuck, ended: ended, chat: chat, context: context)
                    .onScreenOverTheBox(.notice(stuck), in: sentOnScreen)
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
            if let panel {
                ChatPanelView(
                    place: panel, session: state.session, context: context, parts: parts)
            } else {
                PartsHost(kind: .chatPanel, plugged: parts, context: context)
            }
        }
    }

    @ViewBuilder private func composer(_ state: ChatState) -> some View {
        ChatComposerView(
            chat: chat, composer: state.composer, isPrivate: state.isPrivate,
            context: context,
            afterSend: state.stretch == nil ? {} : goToNewest,
            pickModel: {
                chat.model.openList()
                menuOpen = true
            },
            plugged: { PartsHost(kind: .chatComposer, plugged: parts, context: context) }
        )
        .overlay(alignment: .topLeading) {
            PartsHost(kind: .chatComposerList, plugged: parts, context: context)
        }
        PartsHost(kind: .chatBelowComposer, plugged: parts, context: context)
    }
}

extension ChatView {
    /// The talk's rows: the line above them while older items can be read,
    /// then each row of the chat.
    fileprivate func talkRows(_ state: ChatState) -> [TalkRow] {
        let found = state.foundRow(word: word)
        // What goes once the message the owner changes is sent.
        let fading = chat.edit.map { state.rows(after: $0.message) } ?? []
        let earlier =
            state.earlier
            ? [
                TalkRow(
                    id: earlierRow, view: ChatEarlier(older: chat.timeline.older, read: readOlder))
            ]
            : []
        return earlier
            + zip(state.rows, state.rows.dropFirst().map(Optional.some) + [nil]).map { row, below in
                TalkRow(
                    id: row.id,
                    view: ChatRowView(
                        row: row, session: state.session, chat: chat, context: context
                    )
                    // The room between two rows is under the upper one, so
                    // a row that stands closer takes it from the row above.
                    .padding(.bottom, below?.tie(to: row).closer ?? 0)
                    .environment(\.foundWord, row.id == found ? word : nil)
                    .opacity(fading.contains(row.id) ? 0.4 : 1))
            }
    }

    /// The id of the line above the rows. A new one for each page read, so
    /// the next page is asked for only once the owner scrolls up to the new
    /// line.
    private var earlierRow: String {
        "earlier:\(chat.timeline.oldest ?? "")"
    }

    /// Tells the receipts' tracker which of the rows the service sent are on
    /// screen, each time the talk tells which rows are.
    fileprivate func rowsShown(_ state: ChatState) -> (Set<String>) -> Void {
        let sent = Dictionary(
            state.rows.compactMap { row in row.outId.map { (row.id, $0) } }
        ) { first, _ in first }
        return { [sentOnScreen] shown in
            sentOnScreen.rowsInTheTalk(shown.compactMap { id in sent[id].map { (id, $0) } })
        }
    }

    /// Reads the page before the first row.
    private var readOlder: () -> Void {
        { [chat] in Task { await chat.timeline.readOlder() } }
    }

    /// Goes back from an earlier version to the chat as it is now.
    fileprivate func showLatest() {
        chat.showNewestVersion()
        toldToEnd += 1
    }

    /// Leaves the stretch for the chat's newest items. "Back" comes back to
    /// the stretch.
    fileprivate func goToNewest() {
        context.navigation.open(.chat(chat.session))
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
private struct ChatAbove: View {
    let chat: OpenChat
    let context: ScreenContext

    var body: some View {
        if let refused = chat.sends?.refused {
            // A refused send offers no press of its own: the text is back in
            // the box, and Return sends it again.
            ActAfterLines(refused.after, drawing: []) { _ in }
            if refused.offersTheCap, context.opens(.settings(.usage)) {
                Button(ChatWords.raiseTheCap.text) {
                    context.navigation.open(.settings(.usage))
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
        }
        if let again = chat.carryOnHere {
            // The card of an act the chat's own rows started sits at the end
            // of the list, above the composer.
            if let card = again.card {
                ChallengeCardView(
                    card: card, state: again.state, zone: context.source.loader.ownerZone,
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
    let isPrivate: Bool
    let context: ScreenContext
    /// What follows the owner's send: from a stretch, the newest items.
    let afterSend: () -> Void
    /// Opens the list in the chat's menu that its model is picked from.
    let pickModel: () -> Void
    @ViewBuilder let plugged: Plugged

    private var note: AttachmentsNote? {
        context.attachmentsNote(
            chat.attachments, model: context.source.store.sessions[chat.session]?.model,
            isPrivate: isPrivate)
    }

    /// What "Change model" does: the chat's own list, where one can be picked
    /// now, or else the settings. A chat with a model of its own does not go
    /// by the settings, so there is nothing to open for it while a run works.
    private var changeModel: (() -> Void)? {
        let menu = context.source.chatModelMenu(of: chat.session)
        if menu?.canChange == true, chat.model.set != nil { return pickModel }
        return menu?.own == nil ? context.openModels : nil
    }

    private var canSend: Bool {
        chat.canSend && note?.holdsMessage != true
    }

    var body: some View {
        Composer(
            ChatWords.message, prompt: composer.prompt, text: $chat.draft, onReturn: send,
            added: { DraftAttachments(added: chat.attachments, context: context) },
            note: { if let note { AttachmentsNoteLine(note: note, changeModel: changeModel) } },
            controls: {
                AddFilesButton(added: chat.attachments)
                plugged
            },
            send: {
                if let run = composer.stops, !chat.hasDraft {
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
